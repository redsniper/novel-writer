"""Per-book token-usage ledger.

Every successful model call produced by :mod:`service` is appended to
``usage.jsonl`` in the project directory and written to the backend log as one
structured ``llm_call`` line. The accumulated summary is what the desktop UI
shows in the token ledger.

The ledger is operational data, not a canonical novel artifact: deleting a
project removes its ledger with the rest of the project directory.
"""

from __future__ import annotations

import logging
import math
import re
from typing import TYPE_CHECKING

from ..config import STAGE_ORDER, new_id, sanitize_error, utc_now
from .schemas import (
    TokenUsage,
    UsageRecord,
    UsageReport,
    UsageStageSummary,
    UsageSummary,
)

if TYPE_CHECKING:
    from .store import SessionStore

logger = logging.getLogger("novel_writer.usage")

_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")


def estimate_tokens(text: str) -> int:
    """Estimate tokens from character counts for demo mode and fallbacks.

    The blend follows DeepSeek's public tokenizer guidance (roughly one token
    per 1.67 Chinese characters and one token per 3.3 Latin characters). It is
    only used when the provider does not return ``usage`` and is always marked
    ``estimated`` so it cannot be mistaken for a billed count.
    """
    if not text:
        return 0
    cjk = len(_CJK_RE.findall(text))
    latin = len(text) - cjk
    return max(1, math.ceil(cjk / 1.67 + latin / 3.3))


def estimate_usage(
    *,
    system_prompt: str,
    user_prompt: str,
    output: str,
    model: str = "",
) -> TokenUsage:
    """Build a clearly-marked estimate for a call without provider usage."""
    input_tokens = estimate_tokens(system_prompt) + estimate_tokens(user_prompt)
    return TokenUsage(
        input_tokens=input_tokens,
        output_tokens=estimate_tokens(output),
        cache_hit_tokens=0,
        cache_miss_tokens=input_tokens,
        estimated=True,
        model=model,
    )


def normalize_usage(usage: TokenUsage, *, fallback_model: str = "") -> TokenUsage:
    """Clamp provider numbers and keep cache totals consistent with input."""
    input_tokens = max(0, int(usage.input_tokens or 0))
    cache_hit_tokens = min(input_tokens, max(0, int(usage.cache_hit_tokens or 0)))
    return TokenUsage(
        input_tokens=input_tokens,
        output_tokens=max(0, int(usage.output_tokens or 0)),
        cache_hit_tokens=cache_hit_tokens,
        cache_miss_tokens=input_tokens - cache_hit_tokens,
        estimated=usage.estimated,
        model=usage.model or fallback_model,
    )


def _blank_bucket() -> dict[str, int]:
    return {
        "calls": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "cache_hit_tokens": 0,
        "cache_miss_tokens": 0,
        "duration_ms": 0,
        "estimated_calls": 0,
    }


def _add_to_bucket(bucket: dict[str, int], record: UsageRecord) -> None:
    bucket["calls"] += 1
    bucket["input_tokens"] += record.input_tokens
    bucket["output_tokens"] += record.output_tokens
    bucket["cache_hit_tokens"] += record.cache_hit_tokens
    bucket["cache_miss_tokens"] += record.cache_miss_tokens
    bucket["duration_ms"] += record.duration_ms
    bucket["estimated_calls"] += 1 if record.estimated else 0


def _stage_rank(stage: str) -> tuple[int, str]:
    try:
        return (STAGE_ORDER.index(stage), stage)
    except ValueError:
        return (len(STAGE_ORDER), stage)


def summarize_usage(
    session_id: str,
    records: list[UsageRecord],
    *,
    fallback_model: str = "",
) -> UsageSummary:
    """Aggregate the caller-supplied ledger into the UI-facing summary."""
    totals = _blank_bucket()
    by_stage: dict[str, dict[str, int]] = {}
    for record in records:
        _add_to_bucket(totals, record)
        stage = record.stage or "other"
        _add_to_bucket(by_stage.setdefault(stage, _blank_bucket()), record)

    stage_rows = [
        UsageStageSummary(stage=stage, **values)
        for stage, values in sorted(by_stage.items(), key=lambda item: _stage_rank(item[0]))
    ]
    latest = records[-1] if records else None
    return UsageSummary(
        session_id=session_id,
        calls=totals["calls"],
        input_tokens=totals["input_tokens"],
        output_tokens=totals["output_tokens"],
        cache_hit_tokens=totals["cache_hit_tokens"],
        cache_miss_tokens=totals["cache_miss_tokens"],
        duration_ms=totals["duration_ms"],
        estimated_calls=totals["estimated_calls"],
        model=(latest.model if latest else "") or fallback_model,
        updated_at=latest.created_at if latest else "",
        by_stage=stage_rows,
    )


class UsageRecorder:
    """Persist and log one usage record per model call."""

    def __init__(self, store: SessionStore, *, model: str = "") -> None:
        self.store = store
        self.model = model

    def record(
        self,
        *,
        session_id: str,
        job_id: str,
        stage: str,
        purpose: str,
        usage: TokenUsage,
        duration_ms: int,
    ) -> tuple[UsageRecord, UsageSummary]:
        normalized = normalize_usage(usage, fallback_model=self.model)
        record = UsageRecord(
            id=new_id("usage"),
            session_id=session_id,
            job_id=job_id,
            stage=stage,
            purpose=purpose,
            model=normalized.model,
            input_tokens=normalized.input_tokens,
            output_tokens=normalized.output_tokens,
            cache_hit_tokens=normalized.cache_hit_tokens,
            cache_miss_tokens=normalized.cache_miss_tokens,
            duration_ms=max(0, int(duration_ms)),
            estimated=normalized.estimated,
            created_at=utc_now(),
        )
        try:
            self.store.append_usage(session_id, record)
            records = self.store.load_usage(session_id)
            summary = summarize_usage(
                session_id, records, fallback_model=self.model
            )
        except Exception as exc:  # noqa: BLE001 - telemetry must not break a job
            logger.warning(
                "usage_persist_failed session=%s job=%s error=%s",
                session_id,
                job_id,
                sanitize_error(exc),
            )
            summary = summarize_usage(
                session_id, [record], fallback_model=self.model
            )

        logger.info(
            "llm_call session=%s job=%s stage=%s purpose=%s model=%s "
            "input_tokens=%d output_tokens=%d total_tokens=%d "
            "cache_hit_tokens=%d cache_miss_tokens=%d cache_hit_rate=%.1f%% "
            "duration_ms=%d estimated=%s session_calls=%d session_total_tokens=%d",
            record.session_id,
            record.job_id,
            record.stage,
            record.purpose,
            record.model,
            record.input_tokens,
            record.output_tokens,
            record.total_tokens,
            record.cache_hit_tokens,
            record.cache_miss_tokens,
            record.cache_hit_rate * 100,
            record.duration_ms,
            record.estimated,
            summary.calls,
            summary.total_tokens,
        )
        return record, summary

    def log_failure(
        self,
        *,
        session_id: str,
        job_id: str,
        stage: str,
        purpose: str,
        duration_ms: int,
        error: object,
    ) -> None:
        """Log an attempted call that produced no usage payload."""
        logger.warning(
            "llm_call_failed session=%s job=%s stage=%s purpose=%s "
            "duration_ms=%d error=%s",
            session_id,
            job_id,
            stage,
            purpose,
            max(0, int(duration_ms)),
            sanitize_error(error),
        )

    def report(self, session_id: str, *, limit: int = 50) -> UsageReport:
        records = self.store.load_usage(session_id)
        summary = summarize_usage(session_id, records, fallback_model=self.model)
        newest = list(reversed(records))[: max(1, limit)]
        return UsageReport(summary=summary, calls=newest)
