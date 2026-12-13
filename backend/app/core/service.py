"""Use cases for the Novel Writer project.

The service owns the review gates, agent prompts, validation/repair loop and
all transitions that touch canonical files. API routes stay thin; jobs carry
long-running calls.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections import defaultdict
from typing import ClassVar, TypeVar

from pydantic import BaseModel

from ..config import new_id, sanitize_error, utc_now
from .agents import Runtime
from .context import (
    artifact_excerpt,
    as_json,
    build_chapter_context,
    chapter_digest,
    chat_history,
)
from .errors import AppError
from .guidance import (
    find_negative_hits,
    negative_hits_text,
    normalize_guidance,
)
from .jobs import EventBus, JobContext, JobManager
from .prompts import (
    audit_system,
    chapter_repair_system,
    chapter_system,
    characters_system,
    chat_system,
    intake_system,
    outline_system,
    overview_system,
    proofread_system,
)
from .schemas import (
    AuditIssue,
    ChapterDraft,
    ChapterMeta,
    ChapterOutput,
    CharacterBundle,
    ChatMessage,
    ConsistencyAudit,
    IntakeOutput,
    OutlineBundle,
    ProjectState,
    ProofreadIssue,
    ProofreadOutput,
    ProofreadResult,
    StoryBrief,
    StoryOverview,
    TokenUsage,
    UsageReport,
    WritingGuidance,
    count_words,
    normalize_prose,
)
from .stages import (
    approve_stage,
    can_generate,
    ensure_stages,
    mark_failed,
    mark_generating,
    mark_review,
    recompute_metrics,
    reopen_stage,
    set_stage_status,
    stage_label,
)
from .store import SessionStore
from .validation import (
    format_issues,
    has_errors,
    normalize_chapter,
    normalize_characters,
    normalize_outline,
    validate_brief,
    validate_chapter,
    validate_characters,
    validate_guidance,
    validate_outline,
    validate_overview,
    validate_proofread,
)
from .wiki import WikiWriter
from .usage import UsageRecorder, estimate_usage

TModel = TypeVar("TModel", bound=BaseModel)


class NovelService:
    def __init__(
        self,
        *,
        store: SessionStore,
        runtime: Runtime,
        wiki: WikiWriter,
        jobs: JobManager,
        bus: EventBus,
        settings,
    ) -> None:
        self.store = store
        self.runtime = runtime
        self.wiki = wiki
        self.jobs = jobs
        self.bus = bus
        self.settings = settings
        self._write_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self.usage = UsageRecorder(
            store,
            model=(
                "fake"
                if getattr(settings, "fake_llm", False)
                else getattr(settings, "model_id", "")
            ),
        )

    # ------------------------------------------------------------------
    # Reads and lifecycle
    # ------------------------------------------------------------------
    def _lock(self, session_id: str) -> asyncio.Lock:
        return self._write_locks[session_id]

    def get_state(self, session_id: str, *, recover: bool = True) -> ProjectState:
        state = self.store.load_state(session_id)
        ensure_stages(state)
        if recover and not self.jobs.active_for_session(session_id):
            changed = False
            for record in state.stages.values():
                if record.status == "generating":
                    record.status = "failed"
                    record.error = "上一次任务被中断，请重试。"
                    record.updated_at = utc_now()
                    state.last_error = record.error
                    changed = True
            if changed:
                state.touch()
                self.store.save_state(state)
        return state

    def list_projects(self):
        return self.store.list_sessions()

    def get_messages(self, session_id: str, limit: int = 80) -> list[ChatMessage]:
        self.store.session_dir(session_id)
        return self.store.load_messages(session_id, limit=limit)

    def get_jobs(self, session_id: str):
        self.store.session_dir(session_id)
        return self.jobs.jobs_for_session(session_id)

    def create_project(self, *, seed: str, title: str = "", language: str = "zh-CN"):
        if not seed.strip():
            raise AppError("请先写下一句故事构想。", code="EMPTY_SEED")
        state = self.store.create(seed=seed, title=title, language=language)
        self.wiki.initialize(state, seed)
        self.wiki.append_log(state, "create", state.title, [f"初始构想：{seed[:80]}"])
        self.bus.publish(state.id, "state", {"state": state.model_dump(mode="json")})
        return state

    def delete_project(self, session_id: str) -> None:
        self.get_state(session_id)
        active = self.jobs.active_for_session(session_id)
        if active:
            raise AppError(
                "项目仍有任务在进行，请先取消任务。",
                status_code=409,
                code="JOB_RUNNING",
            )
        self.store.delete(session_id)
        self._write_locks.pop(session_id, None)
        self.bus.publish(session_id, "deleted", {"session_id": session_id})

    def _guard_no_active_job(self, session_id: str) -> None:
        active = self.jobs.active_for_session(session_id)
        if active:
            raise AppError(
                "这个项目有任务正在进行，请等待完成或取消。",
                status_code=409,
                code="JOB_RUNNING",
                detail=active.title,
                retryable=True,
            )

    def _publish_state(self, state: ProjectState) -> None:
        self.bus.publish(state.id, "state", {"state": state.model_dump(mode="json")})

    # ------------------------------------------------------------------
    # Token usage
    # ------------------------------------------------------------------
    @staticmethod
    def _duration_ms(started: float) -> int:
        return max(0, int((time.perf_counter() - started) * 1000))

    def _record_model_usage(
        self,
        ctx: JobContext,
        *,
        stage: str,
        purpose: str,
        usage: TokenUsage,
        duration_ms: int,
    ) -> None:
        record, summary = self.usage.record(
            session_id=ctx.job.session_id,
            job_id=ctx.job.id,
            stage=stage,
            purpose=purpose,
            usage=usage,
            duration_ms=duration_ms,
        )
        self.bus.publish(
            ctx.job.session_id,
            "usage",
            {
                "summary": summary.model_dump(mode="json"),
                "call": record.model_dump(mode="json"),
            },
        )

    async def _structured(
        self,
        ctx: JobContext,
        *,
        stage: str,
        purpose: str,
        **kwargs,
    ) -> TModel:
        """Run one structured call and place it in the book's usage ledger."""
        started = time.perf_counter()
        captured: list[TokenUsage] = []
        try:
            result = await self.runtime.structured(
                purpose=purpose,
                on_usage=captured.append,
                **kwargs,
            )
        except Exception as exc:
            duration_ms = self._duration_ms(started)
            if captured:
                self._record_model_usage(
                    ctx,
                    stage=stage,
                    purpose=purpose,
                    usage=captured[-1],
                    duration_ms=duration_ms,
                )
            self.usage.log_failure(
                session_id=ctx.job.session_id,
                job_id=ctx.job.id,
                stage=stage,
                purpose=purpose,
                duration_ms=duration_ms,
                error=exc,
            )
            raise

        usage = captured[-1] if captured else estimate_usage(
            system_prompt=str(kwargs.get("system_prompt", "")),
            user_prompt=str(kwargs.get("user_prompt", "")),
            output=(
                result.model_dump_json()
                if isinstance(result, BaseModel)
                else str(result)
            ),
            model=self.usage.model,
        )
        self._record_model_usage(
            ctx,
            stage=stage,
            purpose=purpose,
            usage=usage,
            duration_ms=self._duration_ms(started),
        )
        return result

    async def _chat(
        self,
        ctx: JobContext,
        *,
        stage: str,
        purpose: str,
        **kwargs,
    ) -> str:
        """Run one chat call and place it in the book's usage ledger."""
        started = time.perf_counter()
        captured: list[TokenUsage] = []
        try:
            answer = await self.runtime.chat(on_usage=captured.append, **kwargs)
        except Exception as exc:
            duration_ms = self._duration_ms(started)
            if captured:
                self._record_model_usage(
                    ctx,
                    stage=stage,
                    purpose=purpose,
                    usage=captured[-1],
                    duration_ms=duration_ms,
                )
            self.usage.log_failure(
                session_id=ctx.job.session_id,
                job_id=ctx.job.id,
                stage=stage,
                purpose=purpose,
                duration_ms=duration_ms,
                error=exc,
            )
            raise

        usage = captured[-1] if captured else estimate_usage(
            system_prompt=str(kwargs.get("system_prompt", "")),
            user_prompt=str(kwargs.get("user_prompt", "")),
            output=answer,
            model=self.usage.model,
        )
        self._record_model_usage(
            ctx,
            stage=stage,
            purpose=purpose,
            usage=usage,
            duration_ms=self._duration_ms(started),
        )
        return answer

    def get_usage(self, session_id: str, limit: int = 50) -> UsageReport:
        self.store.session_dir(session_id)
        return self.usage.report(session_id, limit=limit)

    def _append_message(self, session_id: str, message: ChatMessage) -> None:
        self.store.append_message(session_id, message)
        self.bus.publish(
            session_id, "message", {"message": message.model_dump(mode="json")}
        )

    def _new_message(
        self,
        role: str,
        content: str,
        *,
        job_id: str = "",
        kind: str = "chat",
        questions=None,
    ) -> ChatMessage:
        return ChatMessage(
            id=new_id("msg"),
            role=role,  # type: ignore[arg-type]
            content=content,
            job_id=job_id,
            kind=kind,
            questions=questions or [],
            created_at=utc_now(),
        )

    def _safe_wiki(self, ctx: JobContext | None, action: str, fn, *args) -> None:
        try:
            fn(*args)
        except Exception as exc:  # noqa: BLE001 - projection errors must not lose canon
            message = f"{action}失败（不影响正典内容）：{sanitize_error(exc)}"
            if ctx:
                asyncio.create_task(ctx.log(message))

    # ------------------------------------------------------------------
    # Intake and chat
    # ------------------------------------------------------------------
    def start_intake(self, session_id: str, message: str) -> dict:
        text = message.strip()
        if not text:
            raise AppError("消息不能为空。", code="EMPTY_MESSAGE")
        state = self.get_state(session_id)
        if state.stages["ideas"].status == "approved":
            raise AppError(
                "需求已经确认。若要调整，请先重新打开「创意」阶段。",
                code="STAGE_APPROVED",
            )
        self._guard_no_active_job(session_id)
        user_message = self._new_message("user", text, kind="intake")
        self._append_message(session_id, user_message)
        job = self.jobs.start(
            session_id=session_id,
            kind="intake",
            title="整理创作需求",
            runner=lambda ctx: self._run_intake(ctx, text),
        )
        return {"job": job.model_dump(mode="json")}

    async def _run_intake(self, ctx: JobContext, message: str) -> dict:
        state = self.get_state(ctx.job.session_id)
        history = self.store.load_messages(state.id, limit=18)
        # Remove the just-appended user message: it is passed explicitly.
        if history and history[-1].content == message and history[-1].role == "user":
            history = history[:-1]
        missing = state.brief.missing_required()
        system = intake_system(state.brief, missing, state.language)
        history_text = chat_history(history, limit=10, max_chars=9000)
        user = f"此前的对话：\n{history_text or '（这是第一轮）'}\n\n用户新消息：\n{message}\n\n请更新需求卡并回复。"
        await ctx.progress("正在理解你的构想…", 15)
        result = await self._structured(
            ctx,
            stage="ideas",
            purpose="需求梳理",
            system_prompt=system,
            user_prompt=user,
            schema=IntakeOutput,
            temperature=0.4,
            max_tokens=8000,
            timeout=300,
            on_delta=ctx.delta,
        )
        await ctx.progress("正在保存需求卡…", 80)
        brief = self._merge_brief(state.brief, result.brief)
        async with self._lock(state.id):
            if brief.model_dump() != state.brief.model_dump():
                state.brief_revision += 1
            state.brief = brief
            if brief.title:
                state.title = brief.title
            ideas = state.stages["ideas"]
            ideas.status = "review" if brief.is_complete else "ready"
            ideas.updated_at = utc_now()
            state.last_error = ""
            state.touch()
            self.store.save_state(state)
        assistant = self._new_message(
            "assistant",
            result.message,
            job_id=ctx.job.id,
            kind="intake",
            questions=result.questions,
        )
        self._append_message(state.id, assistant)
        self._safe_wiki(
            ctx,
            "写入创作日志",
            self.wiki.append_log,
            state,
            "intake",
            "需求梳理",
            [f"已收集字段：{'、'.join(k for k, v in brief.model_dump().items() if v)}"],
        )
        self._publish_state(state)
        return {
            "message": result.message,
            "questions": [q.model_dump(mode="json") for q in result.questions],
            "brief_complete": brief.is_complete,
            "missing": brief.missing_required(),
        }

    @staticmethod
    def _merge_brief(old: StoryBrief, new: StoryBrief) -> StoryBrief:
        """Keep previously learned facts when a model omits them."""
        data = new.model_dump()
        old_data = old.model_dump()
        for key, value in data.items():
            if (
                isinstance(value, str)
                and not value.strip()
                and old_data.get(key)
                or isinstance(value, list)
                and not value
                and old_data.get(key)
            ):
                data[key] = old_data[key]
        return StoryBrief.model_validate(data)

    def start_chat(self, session_id: str, message: str) -> dict:
        text = message.strip()
        if not text:
            raise AppError("消息不能为空。", code="EMPTY_MESSAGE")
        self.get_state(session_id)
        self._guard_no_active_job(session_id)
        user_message = self._new_message("user", text, kind="chat")
        self._append_message(session_id, user_message)
        job = self.jobs.start(
            session_id=session_id,
            kind="chat",
            title="与创作搭档对话",
            runner=lambda ctx: self._run_chat(ctx, text),
        )
        return {"job": job.model_dump(mode="json")}

    async def _run_chat(self, ctx: JobContext, message: str) -> dict:
        state = self.get_state(ctx.job.session_id)
        history = self.store.load_messages(state.id, limit=16)
        if history and history[-1].role == "user" and history[-1].content == message:
            history = history[:-1]
        chapter = self._current_chapter(state)
        excerpt = artifact_excerpt(
            stage=state.stage,
            overview=self.store.load_overview(state.id),
            characters=self.store.load_characters(state.id),
            outline=self.store.load_outline(state.id),
            chapter=chapter,
        )
        guidance = self.store.load_guidance(state.id)
        system = chat_system(
            state,
            stage_label(state.stage, state.language),
            excerpt,
            guidance=guidance,
        )
        user = (
            f"最近对话：\n{chat_history(history, limit=10)}\n\n"
            f"用户：{message}\n\n请直接回答，不要输出 JSON。"
        )
        await ctx.progress("正在思考…", 20)

        async def on_delta(chunk: str) -> None:
            await ctx.delta(chunk)

        answer = await self._chat(
            ctx,
            stage=state.stage,
            purpose="创作对话",
            system_prompt=system,
            user_prompt=user,
            temperature=0.65,
            max_tokens=6000,
            timeout=300,
            on_delta=on_delta,
        )
        if not answer:
            answer = "我在。你希望先从哪一处改起？"
        assistant = self._new_message("assistant", answer, job_id=ctx.job.id)
        self._append_message(state.id, assistant)
        return {"message": answer}

    def _current_chapter(self, state: ProjectState) -> ChapterDraft | None:
        if not state.chapter_index:
            return None
        last = max(state.chapter_index, key=lambda c: c.number)
        return self.store.load_chapter(state.id, last.number)

    def get_artifact(self, session_id: str, kind: str):
        if kind not in {"overview", "characters", "outline"}:
            raise AppError("未知内容类型。", status_code=404, code="UNKNOWN_ARTIFACT")
        value = self.store.load_artifact(session_id, kind)
        if value is None:
            raise AppError(
                "这项内容还没有生成。", status_code=404, code="ARTIFACT_NOT_FOUND"
            )
        return value

    # ------------------------------------------------------------------
    # Optional writing guidance
    # ------------------------------------------------------------------
    def get_guidance(self, session_id: str) -> WritingGuidance:
        self.get_state(session_id)
        return self.store.load_guidance(session_id) or WritingGuidance()

    @staticmethod
    def _guidance_content(value: WritingGuidance) -> dict:
        data = value.model_dump(mode="json", exclude={"revision", "updated_at"})
        for sample in data.get("reference_samples", []):
            sample.pop("created_at", None)
        return data

    async def save_guidance(
        self, session_id: str, guidance: WritingGuidance
    ) -> tuple[ProjectState, WritingGuidance]:
        """Save the optional negative list and reference samples.

        Guidance is deliberately not stage-gated: it can be adjusted between
        chapters. It is blocked only while a job is using the current prompt.
        """
        self._guard_no_active_job(session_id)
        normalized = normalize_guidance(guidance)
        issues = validate_guidance(normalized)
        if has_errors(issues):
            raise AppError(
                "写作约束未通过校验。",
                status_code=422,
                code="VALIDATION_FAILED",
                detail=format_issues(issues),
            )
        normalized.updated_at = utc_now()
        async with self._lock(session_id):
            state = self.get_state(session_id)
            existing = self.store.load_guidance(session_id)
            changed = existing is None or self._guidance_content(
                existing
            ) != self._guidance_content(normalized)
            if changed:
                state.guidance_revision += 1
                normalized.revision = state.guidance_revision
            elif existing is not None:
                normalized.revision = existing.revision
                normalized.updated_at = existing.updated_at or normalized.updated_at
            self.store.save_guidance(session_id, normalized)
            state.negative_count = normalized.negative_count
            state.reference_sample_count = normalized.sample_count
            state.touch()
            self.store.save_state(state)
        self._safe_wiki(
            None,
            "更新写作约束页",
            self.wiki.sync_guidance,
            state,
            normalized,
        )
        self._safe_wiki(
            None,
            "追加日志",
            self.wiki.append_log,
            state,
            "edit",
            "写作约束",
            [
                f"负向条目 {normalized.negative_count} 条",
                f"参考样本 {normalized.sample_count} 段",
            ],
        )
        self._publish_state(state)
        return state, normalized

    def get_chapter(self, session_id: str, number: int):
        chapter = self.store.load_chapter(session_id, number)
        if chapter is None:
            raise AppError(
                "章节还没有生成。", status_code=404, code="CHAPTER_NOT_FOUND"
            )
        return chapter

    def get_proof(self, session_id: str, number: int):
        proof = self.store.load_proof(session_id, number)
        if proof is None:
            raise AppError(
                "章节还没有校对稿。", status_code=404, code="PROOF_NOT_FOUND"
            )
        return proof

    def get_audit(self, session_id: str):
        audit = self.store.load_audit(session_id)
        if audit is None:
            raise AppError(
                "还没有进行全书审计。", status_code=404, code="AUDIT_NOT_FOUND"
            )
        return audit

    def get_outline(self, session_id: str):
        outline = self.store.load_outline(session_id)
        if outline is None:
            raise AppError("还没有章纲。", status_code=404, code="OUTLINE_NOT_FOUND")
        return outline

    # ------------------------------------------------------------------
    # Dependency signatures
    # ------------------------------------------------------------------
    @staticmethod
    def _overview_signature(state: ProjectState) -> str:
        return f"brief:{state.brief_revision}"

    @staticmethod
    def _characters_signature(state: ProjectState) -> str:
        return f"overview:{state.stages['overview'].revision}"

    @staticmethod
    def _outline_signature(state: ProjectState) -> str:
        return (
            f"overview:{state.stages['overview'].revision}"
            f"|characters:{state.stages['characters'].revision}"
        )

    def _chapter_signature(self, state: ProjectState, number: int) -> str:
        previous = self.store.load_chapter(state.id, number - 1) if number > 1 else None
        previous_revision = previous.draft_revision if previous else 0
        return f"outline:{state.stages['outline'].revision}|prev:{previous_revision}"

    def _assert_signature(self, state: ProjectState, stage: str) -> None:
        expected = {
            "overview": self._overview_signature,
            "characters": self._characters_signature,
            "outline": self._outline_signature,
        }.get(stage)
        if not expected:
            return
        record = state.stages[stage]
        signature = expected(state)
        if record.source_signature and record.source_signature != signature:
            raise AppError(
                "上游内容已经变更，这一阶段的稿件已过期。请重新生成或重新确认。",
                status_code=409,
                code="INPUTS_CHANGED",
                detail=f"期望 {signature}，当前稿件来自 {record.source_signature}",
            )
        record.source_signature = signature

    # ------------------------------------------------------------------
    # Stage generation
    # ------------------------------------------------------------------
    STAGE_TITLES: ClassVar[dict[str, str]] = {
        "overview": "撰写故事梗概",
        "characters": "设计人物",
        "outline": "设计五幕章纲",
    }

    def start_stage_generation(
        self, session_id: str, stage: str, feedback: str = ""
    ) -> dict:
        state = self.get_state(session_id)
        if stage not in {"overview", "characters", "outline"}:
            raise AppError("该阶段不支持此生成接口。", code="STAGE_UNSUPPORTED")
        ok, reason = can_generate(state, stage)
        if not ok:
            raise AppError(reason, status_code=409, code="STAGE_LOCKED")
        if stage == "overview":
            issues = validate_brief(state.brief)
            if has_errors(issues):
                raise AppError(
                    "需求卡还不完整，请先补齐后再生成梗概。",
                    status_code=422,
                    code="BRIEF_INCOMPLETE",
                    detail=format_issues(issues),
                )
            if self.store.load_characters(session_id) or self.store.load_outline(
                session_id
            ):
                raise AppError(
                    "后续人物或章纲已经存在，重新生成梗概会造成冲突。请直接编辑梗概，或新建项目。",
                    code="DOWNSTREAM_EXISTS",
                )
        if stage == "characters" and self.store.load_outline(session_id):
            raise AppError(
                "章纲已经存在，重新生成人物会破坏章纲引用。请直接编辑人物卡。",
                code="DOWNSTREAM_EXISTS",
            )
        if stage == "outline":
            drafted = [m for m in state.chapter_index if m.status != "planned"]
            if drafted:
                raise AppError(
                    "已有正文，重新生成章纲会破坏连续性。请直接编辑章纲。",
                    code="DOWNSTREAM_EXISTS",
                )
        self._guard_no_active_job(session_id)
        job = self.jobs.start(
            session_id=session_id,
            kind=f"{stage}_generate",
            title=self.STAGE_TITLES.get(stage, "生成内容"),
            runner=lambda ctx: self._run_stage(ctx, stage, feedback),
        )
        return {"job": job.model_dump(mode="json")}

    async def _run_stage(self, ctx: JobContext, stage: str, feedback: str) -> dict:
        sid = ctx.job.session_id
        try:
            state = self.get_state(sid)
            mark_generating(state, stage)
            self.store.save_state(state)
            self._publish_state(state)
            if stage == "overview":
                result = await self._generate_overview(ctx, state, feedback)
            elif stage == "characters":
                result = await self._generate_characters(ctx, state, feedback)
            elif stage == "outline":
                result = await self._generate_outline(ctx, state, feedback)
            else:
                raise AppError("未知阶段。", code="STAGE_UNSUPPORTED")
            return result
        except asyncio.CancelledError:
            self._restore_after_cancel(sid, stage)
            raise
        except Exception as exc:
            self._mark_failed_safe(sid, stage, exc)
            raise

    def _restore_after_cancel(self, session_id: str, stage: str) -> None:
        with contextlib.suppress(Exception):
            state = self.store.load_state(session_id)
            artifact = self._artifact_exists(session_id, stage)
            set_stage_status(state, stage, "review" if artifact else "ready")
            state.touch()
            self.store.save_state(state)
            self._publish_state(state)

    def _mark_failed_safe(self, session_id: str, stage: str, exc: Exception) -> None:
        with contextlib.suppress(Exception):
            state = self.store.load_state(session_id)
            message = exc.message if isinstance(exc, AppError) else sanitize_error(exc)
            mark_failed(state, stage, message)
            self.store.save_state(state)
            self._safe_wiki(
                None, "记录失败", self.wiki.append_log, state, "error", stage, [message]
            )
            self._publish_state(state)

    def _artifact_exists(self, session_id: str, stage: str) -> bool:
        if stage == "overview":
            return self.store.load_overview(session_id) is not None
        if stage == "characters":
            return self.store.load_characters(session_id) is not None
        if stage == "outline":
            return self.store.load_outline(session_id) is not None
        if stage in {"chapters", "proofread"}:
            return bool(self.store.list_chapters(session_id))
        return False

    async def _generate_overview(
        self, ctx: JobContext, state: ProjectState, feedback: str
    ) -> dict:
        await ctx.progress("正在搭建五幕结构…", 20)
        system = overview_system(state.brief)
        user = (
            f"请为《{state.brief.title or '未命名长篇'}》写故事梗概。"
            f"\n用户的补充要求：{feedback or '无'}\n"
            "梗概要能直接支撑后续章纲，不要写章节列表。"
        )
        result = await self._structured(
            ctx,
            stage="overview",
            purpose="故事梗概",
            system_prompt=system,
            user_prompt=user,
            schema=StoryOverview,
            temperature=0.55,
            max_tokens=24000,
            timeout=600,
            on_delta=ctx.delta,
        )
        issues = validate_overview(result)
        if has_errors(issues):
            await ctx.progress("结构有问题，正在修订…", 65)
            repair_system = (
                system
                + "\n\n上一版存在以下问题，请完整重写并修复：\n"
                + format_issues(issues)
            )
            result = await self._structured(
                ctx,
                stage="overview",
                purpose="故事梗概修订",
                system_prompt=repair_system,
                user_prompt=f"上一版：\n{as_json(result)}\n\n用户要求：{feedback or '无'}\n请完整重写。",
                schema=StoryOverview,
                temperature=0.35,
                max_tokens=24000,
                timeout=600,
                on_delta=ctx.delta,
            )
            issues = validate_overview(result)
        if has_errors(issues):
            raise AppError(
                "故事梗概未通过校验，请重试或调整需求。",
                status_code=422,
                code="VALIDATION_FAILED",
                detail=format_issues(issues),
            )
        self.store.save_overview(state.id, result)
        async with self._lock(state.id):
            state = self.store.load_state(state.id)
            state.overview_title = result.title
            state.logline = result.logline
            if not state.title or state.title == "未命名长篇":
                state.title = result.title
            state.brief.title = state.brief.title or result.title
            state.stages["overview"].source_signature = self._overview_signature(state)
            mark_review(state, "overview")
            self.store.save_state(state)
        self._safe_wiki(ctx, "更新故事梗概", self.wiki.sync_overview, state, result)
        self._safe_wiki(
            ctx,
            "追加日志",
            self.wiki.append_log,
            state,
            "generate",
            "故事梗概",
            [result.logline, f"校验提示 {len(issues)} 条"],
        )
        self._publish_state(state)
        await ctx.progress("梗概已生成，等待确认", 100)
        return {
            "stage": "overview",
            "title": result.title,
            "warnings": [i.message for i in issues],
        }

    async def _generate_characters(
        self, ctx: JobContext, state: ProjectState, feedback: str
    ) -> dict:
        overview = self.store.load_overview(state.id)
        if not overview:
            raise AppError("请先生成并确认故事梗概。", code="MISSING_OVERVIEW")
        await ctx.progress("正在设计人物关系与弧光…", 20)
        system = characters_system(state.brief, overview)
        user = f"请为《{overview.title}》设计主要人物。\n补充要求：{feedback or '无'}"
        result = await self._structured(
            ctx,
            stage="characters",
            purpose="人物设计",
            system_prompt=system,
            user_prompt=user,
            schema=CharacterBundle,
            temperature=0.6,
            max_tokens=24000,
            timeout=600,
        )
        result, normalize_issues = normalize_characters(result)
        issues = normalize_issues + validate_characters(result)
        if has_errors(issues):
            await ctx.progress("人物关系有缺口，正在修订…", 65)
            repair_system = (
                system
                + "\n\n上一版存在以下问题，请完整重写：\n"
                + format_issues(issues)
            )
            result = await self._structured(
                ctx,
                stage="characters",
                purpose="人物设计修订",
                system_prompt=repair_system,
                user_prompt=f"上一版：\n{as_json(result)}\n\n请完整重写人物表。",
                schema=CharacterBundle,
                temperature=0.35,
                max_tokens=24000,
                timeout=600,
            )
            result, normalize_issues = normalize_characters(result)
            issues = normalize_issues + validate_characters(result)
        if has_errors(issues):
            raise AppError(
                "人物设计未通过校验。",
                status_code=422,
                code="VALIDATION_FAILED",
                detail=format_issues(issues),
            )
        self.store.save_characters(state.id, result)
        async with self._lock(state.id):
            state = self.store.load_state(state.id)
            state.character_count = len(result.characters)
            state.stages["characters"].source_signature = self._characters_signature(
                state
            )
            mark_review(state, "characters")
            self.store.save_state(state)
        self._safe_wiki(ctx, "更新人物页", self.wiki.sync_characters, state, result)
        self._safe_wiki(
            ctx,
            "追加日志",
            self.wiki.append_log,
            state,
            "generate",
            "人物设计",
            [f"{len(result.characters)} 位角色", f"校验提示 {len(issues)} 条"],
        )
        self._publish_state(state)
        return {
            "stage": "characters",
            "characters": len(result.characters),
            "warnings": [i.message for i in issues],
        }

    async def _generate_outline(
        self, ctx: JobContext, state: ProjectState, feedback: str
    ) -> dict:
        overview = self.store.load_overview(state.id)
        characters = self.store.load_characters(state.id)
        if not overview or not characters:
            raise AppError(
                "请先生成并确认故事梗概与人物。", code="MISSING_PREREQUISITE"
            )
        await ctx.progress("正在拆分五幕与章节节拍…", 15)
        system = outline_system(state.brief, overview, characters)
        user = (
            f"请生成 {state.brief.chapter_count} 章的五幕章纲，总目标约 {state.brief.target_words} 字。"
            f"\n补充要求：{feedback or '无'}"
        )
        result = await self._structured(
            ctx,
            stage="outline",
            purpose="五幕章纲",
            system_prompt=system,
            user_prompt=user,
            schema=OutlineBundle,
            temperature=0.45,
            max_tokens=32000,
            timeout=900,
            on_delta=ctx.delta,
        )
        result, norm_issues = normalize_outline(result, state.brief, characters)
        issues = norm_issues + validate_outline(result, state.brief, characters)
        if has_errors(issues):
            await ctx.progress("章纲存在结构冲突，正在修订…", 60)
            repair_system = (
                system
                + "\n\n上一版存在以下问题，请完整重写并修复：\n"
                + format_issues(issues)
            )
            result = await self._structured(
                ctx,
                stage="outline",
                purpose="章纲修订",
                system_prompt=repair_system,
                user_prompt=(
                    f"上一版章纲：\n{as_json(result)}\n\n"
                    f"校验问题：\n{format_issues(issues)}\n\n"
                    "请返回修正后的完整章纲，章节数不变。"
                ),
                schema=OutlineBundle,
                temperature=0.3,
                max_tokens=32000,
                timeout=900,
            )
            result, norm_issues = normalize_outline(result, state.brief, characters)
            issues = norm_issues + validate_outline(result, state.brief, characters)
        if has_errors(issues):
            raise AppError(
                "章纲未通过一致性校验。",
                status_code=422,
                code="VALIDATION_FAILED",
                detail=format_issues(issues),
            )
        self.store.save_outline(state.id, result)
        async with self._lock(state.id):
            state = self.store.load_state(state.id)
            state.planned_chapters = len(result.chapters)
            state.chapter_index = [
                ChapterMeta(
                    number=plan.number,
                    title=plan.title,
                    status="planned",
                    word_count=0,
                    revision=0,
                    updated_at=utc_now(),
                    proofread_accepted=False,
                )
                for plan in result.chapters
            ]
            state.stages["outline"].source_signature = self._outline_signature(state)
            recompute_metrics(state)
            mark_review(state, "outline")
            self.store.save_state(state)
        self._safe_wiki(ctx, "更新章纲", self.wiki.sync_outline, state, result)
        self._safe_wiki(
            ctx,
            "追加日志",
            self.wiki.append_log,
            state,
            "generate",
            "五幕章纲",
            [
                f"{len(result.chapters)} 章",
                f"{len(result.foreshadowing)} 条伏笔",
                f"校验提示 {len(issues)} 条",
            ],
        )
        self._publish_state(state)
        return {
            "stage": "outline",
            "chapters": len(result.chapters),
            "warnings": [i.message for i in issues],
        }

    # ------------------------------------------------------------------
    # Manual edits
    # ------------------------------------------------------------------
    def _stage_editable(self, state: ProjectState, stage: str) -> None:
        record = state.stages.get(stage)
        if not record:
            raise AppError("阶段不存在。", code="STAGE_UNKNOWN")
        if record.status == "locked":
            raise AppError("该阶段尚未解锁。", status_code=409, code="STAGE_LOCKED")
        if record.status == "approved":
            raise AppError(
                "该阶段已确认。请先重新打开再编辑。",
                status_code=409,
                code="STAGE_APPROVED",
            )

    async def save_brief(self, session_id: str, brief: StoryBrief) -> ProjectState:
        self._guard_no_active_job(session_id)
        state = self.get_state(session_id)
        self._stage_editable(state, "ideas")
        issues = validate_brief(brief)
        if has_errors(issues):
            raise AppError(
                "需求卡还不完整。",
                status_code=422,
                code="BRIEF_INCOMPLETE",
                detail=format_issues(issues),
            )
        async with self._lock(session_id):
            state = self.get_state(session_id)
            if brief.model_dump() != state.brief.model_dump():
                state.brief_revision += 1
            state.brief = brief
            if brief.title:
                state.title = brief.title
            record = state.stages["ideas"]
            record.status = "review" if brief.is_complete else "ready"
            record.updated_at = utc_now()
            state.touch()
            self.store.save_state(state)
        self.wiki.append_log(state, "edit", "需求卡", ["手动保存需求"])
        self._publish_state(state)
        return state

    async def save_overview(
        self, session_id: str, overview: StoryOverview
    ) -> ProjectState:
        self._guard_no_active_job(session_id)
        state = self.get_state(session_id)
        self._stage_editable(state, "overview")
        issues = validate_overview(overview)
        if has_errors(issues):
            raise AppError(
                "梗概未通过校验。",
                status_code=422,
                code="VALIDATION_FAILED",
                detail=format_issues(issues),
            )
        self.store.save_overview(session_id, overview)
        async with self._lock(session_id):
            state = self.get_state(session_id)
            state.overview_title = overview.title
            state.logline = overview.logline
            state.brief.title = state.brief.title or overview.title
            state.stages["overview"].source_signature = self._overview_signature(state)
            mark_review(state, "overview")
            self.store.save_state(state)
        self.wiki.sync_overview(state, overview)
        self.wiki.append_log(state, "edit", "故事梗概", ["手动保存梗概"])
        self._publish_state(state)
        return state

    async def save_characters(
        self, session_id: str, bundle: CharacterBundle
    ) -> ProjectState:
        self._guard_no_active_job(session_id)
        state = self.get_state(session_id)
        self._stage_editable(state, "characters")
        bundle, norm_issues = normalize_characters(bundle)
        issues = norm_issues + validate_characters(bundle)
        if has_errors(issues):
            raise AppError(
                "人物表未通过校验。",
                status_code=422,
                code="VALIDATION_FAILED",
                detail=format_issues(issues),
            )
        outline = self.store.load_outline(session_id)
        if outline:
            names = {c.name for c in bundle.characters}
            unknown = {
                name
                for chapter in outline.chapters
                for name in [chapter.pov, *chapter.characters]
                if name and name not in names
            }
            if unknown:
                raise AppError(
                    "章纲引用了人物表中没有的人物，不能保存。",
                    status_code=422,
                    code="CAST_OUTLINE_CONFLICT",
                    detail="、".join(sorted(unknown)),
                )
        self.store.save_characters(session_id, bundle)
        async with self._lock(session_id):
            state = self.get_state(session_id)
            state.character_count = len(bundle.characters)
            state.stages["characters"].source_signature = self._characters_signature(
                state
            )
            mark_review(state, "characters")
            self.store.save_state(state)
        self.wiki.sync_characters(state, bundle)
        self.wiki.append_log(
            state, "edit", "人物表", [f"{len(bundle.characters)} 位角色"]
        )
        self._publish_state(state)
        return state

    async def save_outline(
        self, session_id: str, outline: OutlineBundle
    ) -> ProjectState:
        self._guard_no_active_job(session_id)
        state = self.get_state(session_id)
        self._stage_editable(state, "outline")
        characters = self.store.load_characters(session_id)
        if not characters:
            raise AppError("缺少人物表。", code="MISSING_CHARACTERS")
        outline, norm_issues = normalize_outline(outline, state.brief, characters)
        issues = norm_issues + validate_outline(outline, state.brief, characters)
        if has_errors(issues):
            raise AppError(
                "章纲未通过校验。",
                status_code=422,
                code="VALIDATION_FAILED",
                detail=format_issues(issues),
            )
        existing_numbers = {c.number for c in outline.chapters}
        drafted = [m for m in state.chapter_index if m.status != "planned"]
        if drafted and existing_numbers != {m.number for m in state.chapter_index}:
            raise AppError(
                "已有正文，不能改变章节数量或编号。",
                status_code=422,
                code="OUTLINE_CHAPTERS_LOCKED",
            )
        self.store.save_outline(session_id, outline)
        async with self._lock(session_id):
            state = self.get_state(session_id)
            old_meta = {m.number: m for m in state.chapter_index}
            state.chapter_index = [
                old_meta.get(plan.number)
                or ChapterMeta(
                    number=plan.number,
                    title=plan.title,
                    status="planned",
                    word_count=0,
                    revision=0,
                    updated_at=utc_now(),
                )
                for plan in outline.chapters
            ]
            for meta in state.chapter_index:
                plan = next(p for p in outline.chapters if p.number == meta.number)
                meta.title = plan.title
            state.planned_chapters = len(outline.chapters)
            state.stages["outline"].source_signature = self._outline_signature(state)
            recompute_metrics(state)
            mark_review(state, "outline")
            self.store.save_state(state)
        self.wiki.sync_outline(state, outline)
        self.wiki.append_log(state, "edit", "章纲", [f"{len(outline.chapters)} 章"])
        self._publish_state(state)
        return state

    # ------------------------------------------------------------------
    # Approval / reopen
    # ------------------------------------------------------------------
    def approve(self, session_id: str, stage: str) -> ProjectState:
        self._guard_no_active_job(session_id)
        state = self.get_state(session_id)
        ensure_stages(state)
        record = state.stages.get(stage)
        if not record:
            raise AppError("阶段不存在。", code="STAGE_UNKNOWN")
        if record.status == "approved":
            raise AppError("该阶段已经确认。", status_code=409, code="STAGE_APPROVED")
        if record.status not in {"review", "ready"}:
            raise AppError(
                "该阶段还没有可确认的内容。",
                status_code=409,
                code="STAGE_NOT_READY",
            )
        if stage in {"overview", "characters", "outline"}:
            self._assert_signature(state, stage)
        if stage == "ideas":
            issues = validate_brief(state.brief)
            if has_errors(issues):
                raise AppError(
                    "需求卡不完整。",
                    status_code=422,
                    code="BRIEF_INCOMPLETE",
                    detail=format_issues(issues),
                )
            if state.brief.title:
                state.title = state.brief.title
        elif stage == "overview":
            overview = self.store.load_overview(session_id)
            if not overview:
                raise AppError(
                    "还没有故事梗概。", status_code=409, code="STAGE_NOT_READY"
                )
            issues = validate_overview(overview)
            if has_errors(issues):
                raise AppError(
                    "梗概未通过校验。",
                    status_code=422,
                    code="VALIDATION_FAILED",
                    detail=format_issues(issues),
                )
            state.overview_title = overview.title
            state.logline = overview.logline
        elif stage == "characters":
            characters = self.store.load_characters(session_id)
            if not characters:
                raise AppError(
                    "还没有人物表。", status_code=409, code="STAGE_NOT_READY"
                )
            issues = validate_characters(characters)
            if has_errors(issues):
                raise AppError(
                    "人物表未通过校验。",
                    status_code=422,
                    code="VALIDATION_FAILED",
                    detail=format_issues(issues),
                )
        elif stage == "outline":
            outline = self.store.load_outline(session_id)
            characters = self.store.load_characters(session_id)
            if not outline:
                raise AppError("还没有章纲。", status_code=409, code="STAGE_NOT_READY")
            issues = validate_outline(outline, state.brief, characters)
            if has_errors(issues):
                raise AppError(
                    "章纲未通过校验。",
                    status_code=422,
                    code="VALIDATION_FAILED",
                    detail=format_issues(issues),
                )
            state.planned_chapters = len(outline.chapters)
        elif stage == "chapters":
            outline = self.store.load_outline(session_id)
            if not outline:
                raise AppError("缺少章纲。", status_code=409, code="MISSING_OUTLINE")
            missing = [
                plan.number
                for plan in outline.chapters
                if self.store.load_chapter(session_id, plan.number) is None
            ]
            stale: list[int] = []
            for plan in outline.chapters:
                chapter = self.store.load_chapter(session_id, plan.number)
                if chapter is None or not chapter.source_signature:
                    continue
                expected = self._chapter_signature(state, plan.number)
                if "|prev:" not in chapter.source_signature:
                    # Pre-release projects used the old outline-only signature.
                    # Migrate in place; future edits use the full chain.
                    chapter.source_signature = expected
                    self.store.save_chapter(session_id, chapter)
                elif chapter.source_signature != expected:
                    stale.append(plan.number)
            if stale:
                raise AppError(
                    "章纲在上次写作后发生了变更，部分章节需要重写。",
                    status_code=409,
                    code="INPUTS_CHANGED",
                    detail="过期章节：" + "、".join(map(str, stale)),
                )
            if missing:
                raise AppError(
                    "还有章节没有完成，不能确认正文阶段。",
                    status_code=422,
                    code="CHAPTERS_MISSING",
                    detail="未完成章节：" + "、".join(map(str, missing)),
                )
            invalid: dict[int, str] = {}
            for plan in outline.chapters:
                chapter = self.store.load_chapter(session_id, plan.number)
                if chapter is None:
                    continue
                issues = validate_chapter(chapter, plan, state.language)
                errors = [item.message for item in issues if item.severity == "error"]
                if errors:
                    invalid[plan.number] = "；".join(errors[:3])
            if invalid:
                raise AppError(
                    "正文未通过字数或格式校验，不能确认。",
                    status_code=422,
                    code="VALIDATION_FAILED",
                    detail="；".join(
                        f"第{n}章：{message}" for n, message in invalid.items()
                    )[:2000],
                )
        elif stage == "proofread":
            chapters = self.store.list_chapters(session_id)
            if not chapters:
                raise AppError(
                    "还没有可确认的章节。", status_code=409, code="STAGE_NOT_READY"
                )
            unaccepted = [c.number for c in chapters if c.status != "approved"]
            if unaccepted:
                raise AppError(
                    "还有章节没有接受校对稿。",
                    status_code=422,
                    code="PROOFREAD_INCOMPLETE",
                    detail="未接受：" + "、".join(map(str, unaccepted)),
                )
        elif stage == "publish" and not state.exports:
            raise AppError("请先导出至少一种格式。", status_code=422, code="NO_EXPORT")
        approve_stage(state, stage)
        state.last_error = ""
        recompute_metrics(state)
        self.store.save_state(state)
        self.wiki.append_log(
            state, "approve", stage_label(stage, state.language), ["用户确认阶段"]
        )
        self._publish_state(state)
        return state

    def reopen(self, session_id: str, stage: str) -> ProjectState:
        self._guard_no_active_job(session_id)
        state = self.get_state(session_id)
        if stage not in state.stages:
            raise AppError("阶段不存在。", code="STAGE_UNKNOWN")
        if state.stages[stage].status != "approved":
            raise AppError(
                "只有已确认的阶段可以重新打开。",
                status_code=409,
                code="STAGE_NOT_APPROVED",
            )
        reopen_stage(state, stage)
        self.store.save_state(state)
        self.wiki.append_log(
            state, "reopen", stage_label(stage, state.language), ["下游阶段已重新锁定"]
        )
        self._publish_state(state)
        return state

    # ------------------------------------------------------------------
    # Chapters
    # ------------------------------------------------------------------
    def _outline_plan(self, session_id: str, number: int):
        outline = self.store.load_outline(session_id)
        if not outline:
            raise AppError("缺少章纲。", code="MISSING_OUTLINE")
        plan = next((p for p in outline.chapters if p.number == number), None)
        if not plan:
            raise AppError(
                f"章纲中没有第 {number} 章。",
                status_code=404,
                code="CHAPTER_NOT_PLANNED",
            )
        return outline, plan

    def _precheck_chapter(self, state: ProjectState, number: int) -> None:
        if state.stages["outline"].status != "approved":
            raise AppError("请先确认章纲。", status_code=409, code="STAGE_LOCKED")
        if state.stages["chapters"].status == "approved":
            raise AppError(
                "正文阶段已确认，如需修改请先重新打开。",
                status_code=409,
                code="STAGE_APPROVED",
            )
        if number > 1 and self.store.load_chapter(state.id, number - 1) is None:
            raise AppError(
                f"请先完成第 {number - 1} 章，保持连续性。",
                status_code=409,
                code="PREVIOUS_CHAPTER_MISSING",
            )

    def start_chapter_generation(
        self, session_id: str, number: int, feedback: str = ""
    ) -> dict:
        state = self.get_state(session_id)
        _, plan = self._outline_plan(session_id, number)
        self._precheck_chapter(state, number)
        self._guard_no_active_job(session_id)
        job = self.jobs.start(
            session_id=session_id,
            kind="chapter_generate",
            title=f"写第 {number} 章 · {plan.title}",
            runner=lambda ctx: self._run_chapter(ctx, number, feedback),
        )
        return {"job": job.model_dump(mode="json")}

    async def _run_chapter(self, ctx: JobContext, number: int, feedback: str) -> dict:
        sid = ctx.job.session_id
        try:
            state = self.get_state(sid)
            outline, plan = self._outline_plan(sid, number)
            overview = self.store.load_overview(sid)
            characters = self.store.load_characters(sid)
            if not overview or not characters:
                raise AppError("缺少故事梗概或人物表。", code="MISSING_PREREQUISITE")
            guidance = self.store.load_guidance(sid)
            mark_generating(state, "chapters")
            self.store.save_state(state)
            self._publish_state(state)

            chapters = self.store.list_chapters(sid)
            previous = next((c for c in chapters if c.number == number - 1), None)
            chapter_ctx = build_chapter_context(
                state=state,
                overview=overview,
                characters=characters,
                outline=outline,
                plan=plan,
                chapters=chapters,
                previous_chapter=previous,
            )
            system = chapter_system(
                brief=state.brief,
                overview=overview,
                cast=chapter_ctx.cast,
                plan=plan,
                previous_summary=chapter_ctx.previous_summary,
                previous_tail=chapter_ctx.previous_tail,
                continuity=chapter_ctx.continuity,
                language=state.language,
                guidance=guidance,
            )
            user = (
                f"{chapter_ctx.outline_digest}\n\n"
                f"用户对本稿的补充要求：{feedback or '无'}\n"
                f"现在写第{number}章，目标约 {plan.target_words} 字。"
            )
            await ctx.progress(f"正在写第 {number} 章…", 15)
            output = await self._structured(
                ctx,
                stage="chapters",
                purpose=f"第{number}章正文",
                system_prompt=system,
                user_prompt=user,
                schema=ChapterOutput,
                temperature=0.85,
                max_tokens=64000,
                timeout=1200,
                on_delta=ctx.delta,
            )
            output.number = number
            output.title = plan.title or output.title
            output.text = normalize_prose(output.text)
            output, norm_issues = normalize_chapter(output, plan)
            issues = norm_issues + validate_chapter(output, plan, state.language)
            hits = find_negative_hits(output.text, guidance)
            if has_errors(issues) or hits:
                await ctx.progress("正文有硬性问题或负向清单命中，正在修订…", 65)
                repair_issues = format_issues(issues)
                if hits:
                    repair_issues = "\n".join(
                        part for part in (repair_issues, negative_hits_text(hits)) if part
                    )
                repair_system = chapter_repair_system(
                    plan, repair_issues, guidance=guidance
                )
                repaired = await self._structured(
                    ctx,
                    stage="chapters",
                    purpose=f"第{number}章修订",
                    system_prompt=repair_system,
                    user_prompt=(
                        f"上一版：\n{as_json(output)}\n\n"
                        f"问题：\n{repair_issues}\n\n请返回修复后的完整章节。"
                    ),
                    schema=type(output),
                    temperature=0.35,
                    max_tokens=64000,
                    timeout=1200,
                )
                repaired.number = number
                repaired.title = plan.title or repaired.title
                repaired.text = normalize_prose(repaired.text)
                output, norm_issues = normalize_chapter(repaired, plan)
                issues = norm_issues + validate_chapter(output, plan, state.language)
                hits = find_negative_hits(output.text, guidance)
            if has_errors(issues):
                raise AppError(
                    f"第 {number} 章未通过校验。",
                    status_code=422,
                    code="VALIDATION_FAILED",
                    detail=format_issues(issues),
                )
            warnings = [issue.message for issue in issues]
            if hits:
                warnings.append(
                    negative_hits_text(hits)
                    + "\n（已尝试自动修订，但仍有命中；可在正文中手动改掉后保存。）"
                )
            existing = self.store.load_chapter(sid, number)
            chapter = ChapterDraft(
                number=number,
                title=plan.title or output.title,
                text=output.text,
                summary=output.summary,
                continuity_facts=output.continuity_facts,
                character_states=output.character_states,
                planted=output.planted,
                paid_off=output.paid_off,
                word_count=count_words(output.text, state.language),
                status="drafted",
                revision=(existing.revision + 1) if existing else 1,
                draft_revision=(existing.draft_revision + 1) if existing else 1,
                source_signature=self._chapter_signature(state, number),
                updated_at=utc_now(),
                warnings=warnings,
            )
            self.store.delete_proof(sid, number)
            self.store.save_chapter(sid, chapter)
            async with self._lock(sid):
                state = self.store.load_state(sid)
                meta = next(
                    (m for m in state.chapter_index if m.number == number), None
                )
                if not meta:
                    meta = ChapterMeta(number=number, title=plan.title)
                    state.chapter_index.append(meta)
                    state.chapter_index.sort(key=lambda m: m.number)
                meta.title = chapter.title
                meta.status = "drafted"
                meta.word_count = chapter.word_count
                meta.revision = chapter.revision
                meta.updated_at = chapter.updated_at
                meta.proofread_accepted = False
                recompute_metrics(state)
                mark_review(state, "chapters")
                self.store.save_state(state)
            self._safe_wiki(
                ctx, "更新章节页", self.wiki.sync_chapter, state, chapter, outline
            )
            self._safe_wiki(
                ctx,
                "追加日志",
                self.wiki.append_log,
                state,
                "generate",
                f"第{number}章 {chapter.title}",
                [f"{chapter.word_count} 字", f"修订 {chapter.revision}"],
            )
            self._publish_state(state)
            await ctx.progress("章节已保存", 100)
            return {
                "chapter": number,
                "word_count": chapter.word_count,
                "warnings": chapter.warnings + chapter_ctx.warnings,
            }
        except asyncio.CancelledError:
            self._restore_after_cancel(sid, "chapters")
            raise
        except Exception as exc:
            self._mark_failed_safe(sid, "chapters", exc)
            raise

    async def save_chapter(
        self, session_id: str, number: int, text: str
    ) -> ProjectState:
        self._guard_no_active_job(session_id)
        state = self.get_state(session_id)
        if state.stages["outline"].status != "approved":
            raise AppError("请先确认章纲。", code="STAGE_LOCKED")
        if state.stages["proofread"].status == "approved":
            raise AppError(
                "校对已确认，如需修改正文请先重新打开校对阶段。", code="STAGE_APPROVED"
            )
        _, plan = self._outline_plan(session_id, number)
        cleaned = normalize_prose(text)
        if len(cleaned) < 50:
            raise AppError("正文太短，至少写一段。", code="CHAPTER_EMPTY")
        words = count_words(cleaned, state.language)
        guidance = self.store.load_guidance(session_id)
        hits = find_negative_hits(cleaned, guidance)
        existing = self.store.load_chapter(session_id, number)
        warnings: list[str] = []
        if existing:
            warnings.append("手动编辑后，摘要与连续性记录已标记为待更新。")
        if hits:
            warnings.append(
                negative_hits_text(hits)
                + "\n（手动保存不会阻止，但建议在定稿前改掉这些表达。）"
            )
        chapter = ChapterDraft(
            number=number,
            title=plan.title,
            text=cleaned,
            summary=existing.summary if existing else "（手动编辑，摘要待校对更新）",
            continuity_facts=existing.continuity_facts if existing else [],
            character_states=existing.character_states if existing else [],
            planted=plan.plants,
            paid_off=plan.payoffs,
            word_count=words,
            status="drafted",
            revision=(existing.revision + 1) if existing else 1,
            draft_revision=(existing.draft_revision + 1) if existing else 1,
            source_signature=self._chapter_signature(state, number),
            ledger_stale=bool(existing),
            updated_at=utc_now(),
            warnings=warnings,
        )
        self.store.delete_proof(session_id, number)
        self.store.save_chapter(session_id, chapter)
        async with self._lock(session_id):
            state = self.get_state(session_id)
            meta = next((m for m in state.chapter_index if m.number == number), None)
            if not meta:
                meta = ChapterMeta(number=number, title=plan.title)
                state.chapter_index.append(meta)
                state.chapter_index.sort(key=lambda m: m.number)
            meta.status = "drafted"
            meta.word_count = words
            meta.revision = chapter.revision
            meta.updated_at = chapter.updated_at
            meta.proofread_accepted = False
            recompute_metrics(state)
            mark_review(state, "chapters")
            self.store.save_state(state)
        outline = self.store.load_outline(session_id)
        self.wiki.sync_chapter(state, chapter, outline)
        self.wiki.append_log(state, "edit", f"第{number}章", [f"手动保存 {words} 字"])
        self._publish_state(state)
        return state

    # ------------------------------------------------------------------
    # Proofread
    # ------------------------------------------------------------------
    def start_audit(self, session_id: str) -> dict:
        state = self.get_state(session_id)
        if state.stages["chapters"].status != "approved":
            raise AppError("请先确认正文阶段。", status_code=409, code="STAGE_LOCKED")
        self._guard_no_active_job(session_id)
        job = self.jobs.start(
            session_id=session_id,
            kind="proofread_audit",
            title="全书一致性审计",
            runner=self._run_audit,
        )
        return {"job": job.model_dump(mode="json")}

    async def _run_audit(self, ctx: JobContext) -> dict:
        sid = ctx.job.session_id
        try:
            state = self.get_state(sid)
            overview = self.store.load_overview(sid)
            outline = self.store.load_outline(sid)
            chapters = self.store.list_chapters(sid)
            if not overview or not outline:
                raise AppError("缺少梗概或章纲。", code="MISSING_PREREQUISITE")
            guidance = self.store.load_guidance(sid)
            mark_generating(state, "proofread")
            self.store.save_state(state)
            self._publish_state(state)
            await ctx.progress("正在比对全书时间线与伏笔…", 20)
            system = audit_system(
                state.brief, overview, as_json(outline), chapter_digest(chapters)
            )
            result = await self._structured(
                ctx,
                stage="proofread",
                purpose="一致性审计",
                system_prompt=system,
                user_prompt="请完成一致性审计，只报告确实存在的问题。",
                schema=ConsistencyAudit,
                temperature=0.2,
                max_tokens=12000,
                timeout=600,
            )
            if guidance:
                for chapter in chapters:
                    hits = find_negative_hits(chapter.text, guidance)
                    if not hits:
                        continue
                    if len(result.issues) >= 30:
                        break
                    already = any(
                        issue.chapter_number == chapter.number
                        and "负向清单" in issue.description
                        for issue in result.issues
                    )
                    if already:
                        continue
                    result.issues.append(
                        AuditIssue(
                            chapter_number=chapter.number,
                            category="style",
                            severity="medium",
                            location="全章",
                            description="负向清单命中："
                            + "、".join(
                                f"{hit.label}「{hit.text}」" for hit in hits
                            ),
                            suggestion="删除或替换为来自人物处境的具体表达。",
                        )
                    )
            for index, issue in enumerate(result.issues, start=1):
                if not issue.id:
                    issue.id = f"audit-{index}"
            self.store.save_audit(sid, result)
            async with self._lock(sid):
                state = self.store.load_state(sid)
                state.open_issues = len(result.issues)
                mark_review(state, "proofread")
                self.store.save_state(state)
            self._safe_wiki(
                ctx,
                "追加日志",
                self.wiki.append_log,
                state,
                "audit",
                "全书一致性",
                [f"{len(result.issues)} 个问题"],
            )
            self._publish_state(state)
            return {"issues": len(result.issues), "summary": result.summary}
        except asyncio.CancelledError:
            self._restore_after_cancel(sid, "proofread")
            raise
        except Exception as exc:
            self._mark_failed_safe(sid, "proofread", exc)
            raise

    def start_proofread(self, session_id: str, number: int, feedback: str = "") -> dict:
        state = self.get_state(session_id)
        if state.stages["chapters"].status != "approved":
            raise AppError("请先确认正文阶段。", status_code=409, code="STAGE_LOCKED")
        chapter = self.store.load_chapter(session_id, number)
        if not chapter:
            raise AppError(
                f"第 {number} 章还没有正文。", status_code=404, code="CHAPTER_NOT_FOUND"
            )
        self._guard_no_active_job(session_id)
        job = self.jobs.start(
            session_id=session_id,
            kind="chapter_proofread",
            title=f"校对第 {number} 章",
            runner=lambda ctx: self._run_proofread(ctx, number, feedback),
        )
        return {"job": job.model_dump(mode="json")}

    async def _run_proofread(self, ctx: JobContext, number: int, feedback: str) -> dict:
        sid = ctx.job.session_id
        try:
            state = self.get_state(sid)
            overview = self.store.load_overview(sid)
            chapters = self.store.list_chapters(sid)
            chapter = next((c for c in chapters if c.number == number), None)
            if not overview or not chapter:
                raise AppError("缺少梗概或章节。", code="MISSING_PREREQUISITE")
            guidance = self.store.load_guidance(sid)
            mark_generating(state, "proofread")
            self.store.save_state(state)
            self._publish_state(state)
            audit = self.store.load_audit(sid)
            audit_text = ""
            if audit:
                relevant = [
                    issue
                    for issue in audit.issues
                    if issue.chapter_number in {0, number}
                ]
                audit_text = "\n".join(
                    f"[{i.category}/{i.severity}] 第{i.chapter_number}章：{i.description} 建议：{i.suggestion}"
                    for i in relevant
                )
            adjacent = "\n".join(
                f"第{c.number}章《{c.title}》：{c.summary}"
                for c in chapters
                if c.number in {number - 1, number + 1}
            )
            system = proofread_system(
                brief=state.brief,
                overview=overview,
                chapter_text=chapter.text,
                chapter_summary=chapter.summary,
                adjacent=adjacent,
                audit_issues=audit_text,
                feedback=feedback,
                guidance=guidance,
            )
            await ctx.progress(f"正在校对第 {number} 章…", 20)
            output = await self._structured(
                ctx,
                stage="proofread",
                purpose=f"第{number}章校对",
                system_prompt=system,
                user_prompt=f"请校对第{number}章，保留情节，只做必要的文字与连续性修订。",
                schema=ProofreadOutput,
                temperature=0.35,
                max_tokens=20000,
                timeout=900,
                thinking=False,
            )
            output.revised_text = normalize_prose(output.revised_text)
            issues = validate_proofread(output, chapter.word_count, state.language)
            hits = find_negative_hits(output.revised_text, guidance)
            if has_errors(issues) or hits:
                await ctx.progress("校对稿需要修复…", 70)
                repair_notes = format_issues(issues)
                if hits:
                    repair_notes = "\n".join(
                        part
                        for part in (repair_notes, negative_hits_text(hits))
                        if part
                    )
                repaired = await self._structured(
                    ctx,
                    stage="proofread",
                    purpose=f"第{number}章校对修订",
                    system_prompt=system
                    + "\n\n上一版存在以下硬性问题：\n"
                    + repair_notes,
                    user_prompt=f"上一版：\n{as_json(output)}\n\n请返回修复后的完整校对稿。",
                    schema=ProofreadOutput,
                    temperature=0.25,
                    max_tokens=20000,
                    timeout=900,
                    thinking=False,
                )
                repaired.revised_text = normalize_prose(repaired.revised_text)
                issues = validate_proofread(
                    repaired, chapter.word_count, state.language
                )
                hits = find_negative_hits(repaired.revised_text, guidance)
                if has_errors(issues):
                    raise AppError(
                        "校对稿未通过校验。",
                        status_code=422,
                        code="VALIDATION_FAILED",
                        detail=format_issues(issues),
                    )
                output = repaired
            if hits:
                for index, hit in enumerate(hits, start=1):
                    output.issues.append(
                        ProofreadIssue(
                            id=f"guidance-{index}",
                            category="style",
                            severity="medium",
                            location="全章",
                            description=f"负向清单命中：{hit.label}「{hit.text}」",
                            suggestion="删除或替换为来自人物处境的具体表达。",
                        )
                    )
            old = self.store.load_proof(sid, number)
            proof = ProofreadResult(
                chapter_number=number,
                revised_text=output.revised_text,
                issues=output.issues,
                change_summary=output.change_summary,
                accepted=False,
                revision=(old.revision + 1) if old else 1,
                created_at=utc_now(),
            )
            self.store.save_proof(sid, proof)
            async with self._lock(sid):
                state = self.store.load_state(sid)
                state.open_issues = sum(
                    len(self.store.load_proof(sid, meta.number).issues)
                    for meta in state.chapter_index
                    if self.store.load_proof(sid, meta.number)
                )
                mark_review(state, "proofread")
                self.store.save_state(state)
            self._safe_wiki(
                ctx,
                "追加日志",
                self.wiki.append_log,
                state,
                "proofread",
                f"第{number}章",
                [f"{len(proof.issues)} 个问题", proof.change_summary[:120]],
            )
            self._publish_state(state)
            return {
                "chapter": number,
                "issues": len(proof.issues),
                "revision": proof.revision,
            }
        except asyncio.CancelledError:
            self._restore_after_cancel(sid, "proofread")
            raise
        except Exception as exc:
            self._mark_failed_safe(sid, "proofread", exc)
            raise

    async def accept_proof(self, session_id: str, number: int) -> ProjectState:
        self._guard_no_active_job(session_id)
        state = self.get_state(session_id)
        proof = self.store.load_proof(session_id, number)
        chapter = self.store.load_chapter(session_id, number)
        if not proof or not chapter:
            raise AppError(
                "没有可接受的校对稿。", status_code=404, code="PROOF_NOT_FOUND"
            )

        # Idempotent commit: files can be written in either order on retry.
        if proof.accepted and chapter.text == proof.revised_text:
            return self._finalize_proof_state(state, chapter)

        if chapter.text != proof.revised_text:
            updated = ChapterDraft(
                **chapter.model_dump(
                    exclude={
                        "text",
                        "word_count",
                        "status",
                        "revision",
                        "updated_at",
                        "warnings",
                    }
                ),
                text=proof.revised_text,
                word_count=count_words(proof.revised_text, state.language),
                status="approved",
                revision=chapter.revision + 1,
                updated_at=utc_now(),
                warnings=(
                    chapter.warnings + [f"已接受校对稿：{proof.change_summary[:100]}"]
                ),
            )
            # Apply the prose before marking the proof accepted. A crash in
            # between is recovered by the idempotent branch above.
            self.store.save_chapter(session_id, updated)
        else:
            updated = chapter
            if updated.status != "approved" or updated.text != proof.revised_text:
                updated = ChapterDraft(
                    **updated.model_dump(
                        exclude={"status", "revision", "updated_at", "warnings"}
                    ),
                    status="approved",
                    revision=updated.revision + 1,
                    updated_at=utc_now(),
                    warnings=(updated.warnings + ["校对稿已应用"]),
                )
                self.store.save_chapter(session_id, updated)

        proof.accepted = True
        self.store.save_proof(session_id, proof)
        return self._finalize_proof_state(state, updated)

    def _finalize_proof_state(
        self, state: ProjectState, chapter: ChapterDraft
    ) -> ProjectState:
        number = chapter.number
        meta = next((m for m in state.chapter_index if m.number == number), None)
        if meta:
            meta.status = "approved"
            meta.word_count = chapter.word_count
            meta.revision = chapter.revision
            meta.updated_at = chapter.updated_at
            meta.proofread_accepted = True
        recompute_metrics(state)
        mark_review(state, "proofread")
        self.store.save_state(state)
        outline = self.store.load_outline(state.id)
        self.wiki.sync_chapter(state, chapter, outline)
        self.wiki.append_log(state, "accept_proof", f"第{number}章", ["用户接受校对稿"])
        self._publish_state(state)
        return state

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------
    def export(self, session_id: str, fmt: str) -> dict:
        self._guard_no_active_job(session_id)
        state = self.get_state(session_id)
        if fmt not in {"txt", "pdf", "epub"}:
            raise AppError("不支持的导出格式。", code="INVALID_FORMAT")
        if state.stages["proofread"].status != "approved":
            raise AppError(
                "请先完成并确认校对阶段。", status_code=409, code="STAGE_LOCKED"
            )
        overview = self.store.load_overview(session_id)
        chapters = self.store.list_chapters(session_id)
        if not chapters or any(c.status != "approved" for c in chapters):
            raise AppError(
                "还有章节未完成校对。", status_code=422, code="PROOFREAD_INCOMPLETE"
            )
        from .export import render_book

        record = render_book(
            store=self.store,
            state=state,
            overview=overview,
            chapters=chapters,
            fmt=fmt,  # type: ignore[arg-type]
        )
        state.exports = [e for e in state.exports if e.filename != record.filename]
        state.exports.append(record)
        state.touch()
        publish = state.stages["publish"]
        if publish.status != "approved":
            # Completion is confirmed by the UI after the user actually saves
            # the file, not merely because a staging export was rendered.
            publish.status = "review"
            publish.updated_at = utc_now()
        self.store.save_state(state)
        self.wiki.append_log(
            state,
            "export",
            record.filename,
            [f"{fmt.upper()} · {record.size_bytes} bytes", f"章节 {len(chapters)}"],
        )
        self._publish_state(state)
        path = self.store.export_path(session_id, record.filename)
        return {
            "record": record.model_dump(mode="json"),
            "file_path": str(path),
            "filename": record.filename,
        }
