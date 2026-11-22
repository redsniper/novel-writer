"""Runtime configuration for the Novel Writer backend.

No credential is ever stored in the repository. The API key is resolved from
the environment or from an external file at process start.
"""

from __future__ import annotations

import os
import re
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA_DIR = ROOT / ".temp" / "sessions"
DEFAULT_LOG_DIR = ROOT / ".temp" / "logs"
MODEL_ID = "deepseek-v4-pro"
MODEL_CONTEXT_WINDOW = 1_048_576
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
SCHEMA_VERSION = 1

STAGE_ORDER = (
    "ideas",
    "overview",
    "characters",
    "outline",
    "chapters",
    "proofread",
    "publish",
)

STAGE_LABELS_ZH = {
    "ideas": "创意",
    "overview": "梗概",
    "characters": "人物",
    "outline": "章纲",
    "chapters": "正文",
    "proofread": "校对",
    "publish": "发布",
}

STAGE_LABELS_EN = {
    "ideas": "Ideas",
    "overview": "Overview",
    "characters": "Characters",
    "outline": "Outline",
    "chapters": "Chapters",
    "proofread": "Proofread",
    "publish": "Publish",
}


def utc_now() -> str:
    """Return an ISO-8601 UTC timestamp with a trailing Z."""
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def new_id(prefix: str = "s") -> str:
    """Create a sortable, filesystem-safe project or job id."""
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    return f"{prefix}-{stamp}-{secrets.token_hex(3)}"


@dataclass(frozen=True)
class KeyInfo:
    """Result of resolving the model credential."""

    api_key: str | None
    source: str
    available: bool
    detail: str = ""

    def public(self) -> dict:
        """Safe representation for the config endpoint."""
        return {
            "available": self.available,
            "source": self.source,
            "detail": self.detail,
        }


def resolve_api_key() -> KeyInfo:
    """Resolve the DeepSeek key from env or an external file.

    Precedence:
    1. ``NOVEL_WRITER_API_KEY``
    2. ``DEEPSEEK_API_KEY``
    3. ``NOVEL_WRITER_API_KEY_FILE``
    4. ``DEEPSEEK_API_KEY_FILE``
    5. ``~/.deepseek-api-key.txt`` (development convenience)
    """
    for name in ("NOVEL_WRITER_API_KEY", "DEEPSEEK_API_KEY"):
        value = os.environ.get(name, "").strip()
        if value:
            return KeyInfo(value, f"env:{name}", True)

    candidates: list[tuple[str, str]] = []
    for name in ("NOVEL_WRITER_API_KEY_FILE", "DEEPSEEK_API_KEY_FILE"):
        path = os.environ.get(name, "").strip()
        if path:
            candidates.append((f"env:{name}", path))
    candidates.append(
        ("file:~/.deepseek-api-key.txt", str(Path.home() / ".deepseek-api-key.txt"))
    )

    for source, path_str in candidates:
        path = Path(path_str).expanduser()
        try:
            if not path.is_file():
                continue
            value = path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if value:
            return KeyInfo(value, source, True)

    return KeyInfo(
        None,
        "none",
        False,
        "未找到 DeepSeek API Key。请设置 DEEPSEEK_API_KEY 或 DEEPSEEK_API_KEY_FILE。",
    )


_SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._\-]{8,}", re.IGNORECASE),
)


def sanitize_error(value: object, limit: int = 1200) -> str:
    """Redact credential-looking strings from an error before persisting it."""
    text = str(value)
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("[redacted]", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


@dataclass
class Settings:
    """Process settings shared by the service and API layer."""

    root: Path = ROOT
    data_dir: Path = DEFAULT_DATA_DIR
    log_dir: Path = DEFAULT_LOG_DIR
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    token: str = ""
    fake_llm: bool = False
    model_id: str = MODEL_ID
    context_window: int = MODEL_CONTEXT_WINDOW
    max_concurrent_jobs_per_session: int = 1
    key_info: KeyInfo = field(default_factory=resolve_api_key)

    @classmethod
    def from_env(cls) -> Settings:
        data_dir = Path(
            os.environ.get("NOVEL_WRITER_DATA_DIR", str(DEFAULT_DATA_DIR))
        ).expanduser()
        log_dir = Path(
            os.environ.get("NOVEL_WRITER_LOG_DIR", str(DEFAULT_LOG_DIR))
        ).expanduser()
        return cls(
            data_dir=data_dir,
            log_dir=log_dir,
            host=os.environ.get("NOVEL_WRITER_HOST", DEFAULT_HOST),
            port=int(os.environ.get("NOVEL_WRITER_PORT", DEFAULT_PORT)),
            token=os.environ.get("NOVEL_WRITER_TOKEN", "").strip(),
            fake_llm=os.environ.get("NOVEL_WRITER_FAKE_LLM", "").strip()
            in {"1", "true", "yes"},
            model_id=os.environ.get("NOVEL_WRITER_MODEL", MODEL_ID),
            key_info=resolve_api_key(),
        )

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.log_dir.mkdir(parents=True, exist_ok=True)
