"""Filesystem-backed session store with atomic writes.

Every project lives in ``<data_dir>/<session_id>/``. Session ids are validated
before any path is constructed, and all file operations are bounded to the
session directory.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import uuid
from collections.abc import Iterable
from pathlib import Path
from typing import Any, ClassVar, TypeVar

from pydantic import BaseModel, ValidationError

from ..config import new_id, utc_now
from .schemas import (
    ChapterDraft,
    CharacterBundle,
    ChatMessage,
    JobRecord,
    OutlineBundle,
    ProjectState,
    ProjectSummary,
    ProofreadResult,
    StoryOverview,
    UsageRecord,
    WritingGuidance,
)
from .stages import ensure_stages, new_stage_states, stage_label

T = TypeVar("T", bound=BaseModel)

SESSION_ID_RE = re.compile(r"^s-\d{8}-\d{6}-[a-f0-9]{6}$")
EXPORT_NAME_RE = re.compile(
    r"^[A-Za-z0-9\u3400-\u9fff][A-Za-z0-9._\u3400-\u9fff\-]{0,120}$"
)


class StoreError(RuntimeError):
    """Raised when a session or artifact cannot be read/written safely."""

    def __init__(self, message: str, *, code: str = "STORE_ERROR") -> None:
        super().__init__(message)
        self.code = code


class SessionStore:
    """Manage all session data beneath one root directory."""

    ARTIFACT_MODELS: ClassVar[dict[str, type[BaseModel]]] = {
        "overview": StoryOverview,
        "characters": CharacterBundle,
        "outline": OutlineBundle,
        "guidance": WritingGuidance,
    }

    def __init__(self, root: Path) -> None:
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    # -- paths ------------------------------------------------------------
    def _safe_session_dir(self, session_id: str) -> Path:
        if not SESSION_ID_RE.match(session_id or ""):
            raise StoreError("无效的项目 ID。", code="INVALID_SESSION_ID")
        path = (self.root / session_id).resolve()
        if path.parent != self.root:
            raise StoreError("项目路径越界。", code="INVALID_SESSION_ID")
        return path

    def session_dir(self, session_id: str) -> Path:
        path = self._safe_session_dir(session_id)
        if not path.is_dir():
            raise StoreError("项目不存在。", code="SESSION_NOT_FOUND")
        return path

    def exists(self, session_id: str) -> bool:
        try:
            return (self.root / session_id).is_dir() and SESSION_ID_RE.match(
                session_id
            ) is not None
        except OSError:
            return False

    def _path(self, session_id: str, *parts: str) -> Path:
        base = self.session_dir(session_id)
        path = base.joinpath(*parts)
        # ``parts`` are code constants; still verify containment.
        resolved = path.resolve()
        if resolved != base and base not in resolved.parents:
            raise StoreError("项目内路径越界。", code="INVALID_PATH")
        return resolved

    # -- serialization ----------------------------------------------------
    @staticmethod
    def _dump(value: Any) -> str:
        if isinstance(value, BaseModel):
            value = value.model_dump(mode="json")
        return json.dumps(value, ensure_ascii=False, indent=2)

    def _write_text_atomic(self, path: Path, content: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.tmp-{uuid.uuid4().hex[:8]}")
        try:
            with tmp.open("w", encoding="utf-8", newline="\n") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, path)
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass

    def write_json(self, session_id: str, relpath: str, value: Any) -> Path:
        path = self._path(session_id, relpath)
        self._write_text_atomic(path, self._dump(value) + "\n")
        return path

    def write_text(self, session_id: str, relpath: str, value: str) -> Path:
        path = self._path(session_id, relpath)
        self._write_text_atomic(path, value)
        return path

    def read_text(self, session_id: str, relpath: str, default: str = "") -> str:
        path = self._path(session_id, relpath)
        if not path.is_file():
            return default
        try:
            return path.read_text(encoding="utf-8")
        except OSError as exc:
            raise StoreError(f"无法读取 {relpath}: {exc}") from exc

    def read_json(self, session_id: str, relpath: str, default: Any = None) -> Any:
        path = self._path(session_id, relpath)
        if not path.is_file():
            return default
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise StoreError(
                f"文件损坏，无法读取 {relpath}: {exc}", code="CORRUPT_ARTIFACT"
            ) from exc

    # -- lifecycle --------------------------------------------------------
    def create(
        self, *, seed: str, title: str = "", language: str = "zh-CN"
    ) -> ProjectState:
        session_id = new_id("s")
        session_dir = self._safe_session_dir(session_id)
        session_dir.mkdir(parents=True, exist_ok=False)
        for sub in (
            "raw/conversation",
            "artifacts",
            "chapters",
            "wiki",
            "wiki/characters",
            "wiki/chapters",
            "exports",
            "snapshots",
        ):
            (session_dir / sub).mkdir(parents=True, exist_ok=True)
        state = ProjectState(
            id=session_id,
            title=(title.strip() or "未命名长篇"),
            language=language if language in {"zh-CN", "en"} else "zh-CN",  # type: ignore[arg-type]
            stages=new_stage_states(),
            created_at=utc_now(),
            updated_at=utc_now(),
        )
        ensure_stages(state)
        self.write_text(
            session_id, "raw/brief-seed.md", f"# 初始构想\n\n{seed.strip()}\n"
        )
        message = ChatMessage(
            id=new_id("msg"),
            role="user",
            content=seed.strip(),
            created_at=utc_now(),
            kind="seed",
        )
        self.append_message(session_id, message)
        self.save_state(state)
        return state

    def delete(self, session_id: str) -> None:
        path = self._safe_session_dir(session_id)
        if path == self.root:
            raise StoreError("拒绝删除数据根目录。", code="INVALID_PATH")
        if not path.is_dir():
            raise StoreError("项目不存在。", code="SESSION_NOT_FOUND")
        shutil.rmtree(path)

    def list_sessions(self) -> list[ProjectSummary]:
        summaries: list[ProjectSummary] = []
        if not self.root.is_dir():
            return summaries
        for child in sorted(self.root.iterdir(), key=lambda p: p.name, reverse=True):
            if not child.is_dir() or not SESSION_ID_RE.match(child.name):
                continue
            try:
                state = self.load_state(child.name)
            except StoreError:
                continue
            summaries.append(
                ProjectSummary(
                    id=state.id,
                    title=state.title,
                    language=state.language,
                    stage=state.stage,
                    stage_label=stage_label(state.stage, state.language),
                    updated_at=state.updated_at,
                    word_count=state.word_count,
                    planned_chapters=state.planned_chapters,
                    written_chapters=state.written_chapters,
                    complete=state.is_complete(),
                )
            )
        summaries.sort(key=lambda s: s.updated_at, reverse=True)
        return summaries

    # -- state ------------------------------------------------------------
    def load_state(self, session_id: str) -> ProjectState:
        raw = self.read_json(session_id, "state.json")
        if not isinstance(raw, dict):
            raise StoreError("项目状态文件缺失或损坏。", code="CORRUPT_STATE")
        try:
            state = ProjectState.model_validate(raw)
        except ValidationError as exc:
            raise StoreError(f"项目状态校验失败: {exc}", code="CORRUPT_STATE") from exc
        ensure_stages(state)
        return state

    def save_state(self, state: ProjectState) -> None:
        # Keep the id/path invariant even if a caller hands us a mutated model.
        self._path(state.id, "state.json")
        self.write_json(state.id, "state.json", state)

    # -- artifacts --------------------------------------------------------
    def load_artifact(self, session_id: str, kind: str) -> BaseModel | None:
        model = self.ARTIFACT_MODELS.get(kind)
        if not model:
            raise StoreError(f"未知 artifact: {kind}", code="UNKNOWN_ARTIFACT")
        raw = self.read_json(session_id, f"artifacts/{kind}.json")
        if raw is None:
            return None
        try:
            return model.model_validate(raw)
        except ValidationError as exc:
            raise StoreError(
                f"{kind} 文件校验失败: {exc}", code="CORRUPT_ARTIFACT"
            ) from exc

    def save_artifact(self, session_id: str, kind: str, value: BaseModel) -> None:
        model = self.ARTIFACT_MODELS.get(kind)
        if not model or not isinstance(value, model):
            raise StoreError(f"artifact 类型不匹配: {kind}", code="UNKNOWN_ARTIFACT")
        self.snapshot(session_id, kind)
        self.write_json(session_id, f"artifacts/{kind}.json", value)

    def load_overview(self, session_id: str) -> StoryOverview | None:
        value = self.load_artifact(session_id, "overview")
        return value if isinstance(value, StoryOverview) else None

    def load_characters(self, session_id: str) -> CharacterBundle | None:
        value = self.load_artifact(session_id, "characters")
        return value if isinstance(value, CharacterBundle) else None

    def load_outline(self, session_id: str) -> OutlineBundle | None:
        value = self.load_artifact(session_id, "outline")
        return value if isinstance(value, OutlineBundle) else None

    def load_guidance(self, session_id: str) -> WritingGuidance | None:
        value = self.load_artifact(session_id, "guidance")
        return value if isinstance(value, WritingGuidance) else None

    def save_overview(self, session_id: str, value: StoryOverview) -> None:
        self.save_artifact(session_id, "overview", value)

    def save_characters(self, session_id: str, value: CharacterBundle) -> None:
        self.save_artifact(session_id, "characters", value)

    def save_outline(self, session_id: str, value: OutlineBundle) -> None:
        self.save_artifact(session_id, "outline", value)

    def save_guidance(self, session_id: str, value: WritingGuidance) -> None:
        self.save_artifact(session_id, "guidance", value)

    def save_audit(self, session_id: str, value: BaseModel) -> None:
        self.write_json(session_id, "artifacts/audit.json", value)

    def load_audit(self, session_id: str):
        from .schemas import ConsistencyAudit

        raw = self.read_json(session_id, "artifacts/audit.json")
        if raw is None:
            return None
        try:
            return ConsistencyAudit.model_validate(raw)
        except ValidationError as exc:
            raise StoreError(
                f"审计文件校验失败: {exc}", code="CORRUPT_ARTIFACT"
            ) from exc

    # -- chapters ---------------------------------------------------------
    def chapter_relpath(self, number: int) -> str:
        return f"chapters/ch-{number:03d}.json"

    def load_chapter(self, session_id: str, number: int) -> ChapterDraft | None:
        raw = self.read_json(session_id, self.chapter_relpath(number))
        if raw is None:
            return None
        try:
            return ChapterDraft.model_validate(raw)
        except ValidationError as exc:
            raise StoreError(
                f"第 {number} 章文件损坏: {exc}", code="CORRUPT_ARTIFACT"
            ) from exc

    def save_chapter(self, session_id: str, chapter: ChapterDraft) -> None:
        rel = self.chapter_relpath(chapter.number)
        if self._path(session_id, rel).is_file():
            self.snapshot(session_id, f"chapter-{chapter.number:03d}")
        self.write_json(session_id, rel, chapter)

    def load_proof(self, session_id: str, number: int) -> ProofreadResult | None:
        raw = self.read_json(session_id, f"chapters/ch-{number:03d}.proof.json")
        if raw is None:
            return None
        try:
            return ProofreadResult.model_validate(raw)
        except ValidationError as exc:
            raise StoreError(
                f"第 {number} 章校对文件损坏: {exc}", code="CORRUPT_ARTIFACT"
            ) from exc

    def save_proof(self, session_id: str, proof: ProofreadResult) -> None:
        self.snapshot(session_id, f"proof-{proof.chapter_number:03d}")
        self.write_json(
            session_id, f"chapters/ch-{proof.chapter_number:03d}.proof.json", proof
        )

    def delete_proof(self, session_id: str, number: int) -> None:
        """A changed chapter invalidates any pending line edit."""
        path = self._path(session_id, f"chapters/ch-{number:03d}.proof.json")
        if path.is_file():
            try:
                path.unlink()
            except OSError:
                pass

    def list_chapters(self, session_id: str) -> list[ChapterDraft]:
        base = self._path(session_id, "chapters")
        if not base.is_dir():
            return []
        chapters: list[ChapterDraft] = []
        for path in sorted(base.glob("ch-*.json")):
            if path.name.endswith(".proof.json"):
                continue
            match = re.match(r"ch-(\d+)\.json$", path.name)
            if not match:
                continue
            try:
                chapter = self.load_chapter(session_id, int(match.group(1)))
            except StoreError:
                continue
            if chapter:
                chapters.append(chapter)
        return sorted(chapters, key=lambda c: c.number)

    # -- chat -------------------------------------------------------------
    def append_message(self, session_id: str, message: ChatMessage) -> None:
        path = self._path(session_id, "raw/conversation/messages.jsonl")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(
                json.dumps(message.model_dump(mode="json"), ensure_ascii=False) + "\n"
            )
            handle.flush()
            os.fsync(handle.fileno())

    def load_messages(self, session_id: str, limit: int = 50) -> list[ChatMessage]:
        path = self._path(session_id, "raw/conversation/messages.jsonl")
        if not path.is_file():
            return []
        lines = path.read_text(encoding="utf-8").splitlines()
        messages: list[ChatMessage] = []
        for line in lines[-limit:]:
            if not line.strip():
                continue
            try:
                messages.append(ChatMessage.model_validate(json.loads(line)))
            except (json.JSONDecodeError, ValidationError):
                continue
        return messages

    def count_messages(self, session_id: str) -> int:
        path = self._path(session_id, "raw/conversation/messages.jsonl")
        if not path.is_file():
            return 0
        try:
            return sum(
                1
                for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            )
        except OSError:
            return 0

    # -- token usage ------------------------------------------------------
    def append_usage(self, session_id: str, record: UsageRecord) -> None:
        """Append one model-call usage record to the project ledger."""
        path = self._path(session_id, "usage.jsonl")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(
                json.dumps(record.model_dump(mode="json"), ensure_ascii=False) + "\n"
            )
            handle.flush()
            os.fsync(handle.fileno())

    def load_usage(
        self, session_id: str, limit: int | None = None
    ) -> list[UsageRecord]:
        """Read the ledger in append order, skipping malformed lines."""
        path = self._path(session_id, "usage.jsonl")
        if not path.is_file():
            return []
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            raise StoreError(f"无法读取用量记录: {exc}", code="CORRUPT_ARTIFACT") from exc
        if limit is not None and limit > 0:
            lines = lines[-limit:]
        records: list[UsageRecord] = []
        for line in lines:
            if not line.strip():
                continue
            try:
                records.append(UsageRecord.model_validate(json.loads(line)))
            except (json.JSONDecodeError, ValidationError):
                continue
        return records

    # -- jobs -------------------------------------------------------------
    def save_jobs(self, session_id: str, jobs: Iterable[JobRecord]) -> None:
        records = [job.model_dump(mode="json") for job in list(jobs)[-40:]]
        self.write_json(session_id, "jobs.json", records)

    def load_jobs(self, session_id: str) -> list[JobRecord]:
        raw = self.read_json(session_id, "jobs.json", default=[])
        if not isinstance(raw, list):
            return []
        result: list[JobRecord] = []
        for item in raw:
            try:
                result.append(JobRecord.model_validate(item))
            except ValidationError:
                continue
        return result

    # -- exports ----------------------------------------------------------
    def export_path(self, session_id: str, filename: str) -> Path:
        if not EXPORT_NAME_RE.match(filename):
            raise StoreError("导出文件名不合法。", code="INVALID_FILENAME")
        path = self._path(session_id, "exports", filename)
        if self._path(session_id, "exports") not in path.parents:
            raise StoreError("导出路径越界。", code="INVALID_PATH")
        return path

    def list_export_files(self, session_id: str) -> list[Path]:
        base = self._path(session_id, "exports")
        if not base.is_dir():
            return []
        return sorted(
            [p for p in base.iterdir() if p.is_file() and not p.name.startswith(".")]
        )

    # -- snapshots --------------------------------------------------------
    def snapshot(self, session_id: str, kind: str) -> None:
        """Best-effort copy before overwriting an artifact."""
        base = self.session_dir(session_id)
        if kind.startswith("chapter-"):
            number = kind.split("-", 1)[1]
            rel = f"chapters/ch-{number}.json"
        elif kind.startswith("proof-"):
            number = kind.split("-", 1)[1]
            rel = f"chapters/ch-{number}.proof.json"
        else:
            rel = f"artifacts/{kind}.json"
        src = base / rel
        if not src.is_file():
            return
        target = base / "snapshots" / f"{kind}-{utc_now().replace(':', '')}.json"
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target)
        except OSError:
            return

    def reveal_dir(self, session_id: str) -> Path:
        return self.session_dir(session_id)
