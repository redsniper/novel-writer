"""Stage state machine: the review gates that guard the creation loop."""

from __future__ import annotations

from ..config import STAGE_LABELS_EN, STAGE_LABELS_ZH, STAGE_ORDER, utc_now
from .schemas import ProjectState, StageName, StageState


def new_stage_states() -> dict[str, StageState]:
    """Initial statuses: only idea collection is open."""
    return {
        name: StageState(name=name, status="ready" if name == "ideas" else "locked")
        for name in STAGE_ORDER
    }


def ensure_stages(state: ProjectState) -> None:
    """Fill missing stage records for forward/backwards compatibility."""
    if not state.stages:
        state.stages = new_stage_states()
        return
    for name in STAGE_ORDER:
        if name not in state.stages:
            state.stages[name] = StageState(
                name=name, status="ready" if name == "ideas" else "locked"
            )


def stage_label(stage: str, language: str = "zh-CN") -> str:
    labels = STAGE_LABELS_ZH if language == "zh-CN" else STAGE_LABELS_EN
    return labels.get(stage, stage)


def next_stage(stage: str) -> StageName | None:
    try:
        idx = STAGE_ORDER.index(stage)
    except ValueError:
        return None
    if idx + 1 >= len(STAGE_ORDER):
        return None
    return STAGE_ORDER[idx + 1]  # type: ignore[return-value]


def previous_stage(stage: str) -> StageName | None:
    try:
        idx = STAGE_ORDER.index(stage)
    except ValueError:
        return None
    if idx == 0:
        return None
    return STAGE_ORDER[idx - 1]  # type: ignore[return-value]


def prerequisites_approved(state: ProjectState, stage: str) -> tuple[bool, str]:
    """Check that every stage before ``stage`` is approved."""
    index = STAGE_ORDER.index(stage)
    for prior in STAGE_ORDER[:index]:
        record = state.stages.get(prior)
        if not record or record.status != "approved":
            return (
                False,
                f"请先完成并确认「{stage_label(prior, state.language)}」阶段。",
            )
    return True, ""


def can_generate(state: ProjectState, stage: str) -> tuple[bool, str]:
    if stage not in STAGE_ORDER:
        return False, "未知阶段。"
    if stage == "publish":
        return False, "发布阶段通过导出完成。"
    ok, reason = prerequisites_approved(state, stage)
    if not ok:
        return False, reason
    record = state.stages.get(stage)
    if record and record.status == "approved":
        return False, "该阶段已确认。如需修改，请先重新打开。"
    return True, ""


def set_stage_status(
    state: ProjectState, stage: str, status: str, *, error: str = ""
) -> None:
    ensure_stages(state)
    record = state.stages[stage]
    record.status = status  # type: ignore[assignment]
    record.error = error
    record.updated_at = utc_now()
    if status == "review":
        record.revision += 1


def mark_generating(state: ProjectState, stage: str) -> None:
    set_stage_status(state, stage, "generating")
    state.last_error = ""
    state.touch()


def mark_review(state: ProjectState, stage: str) -> None:
    set_stage_status(state, stage, "review")
    state.touch()


def mark_failed(state: ProjectState, stage: str, error: str) -> None:
    set_stage_status(state, stage, "failed", error=error)
    state.last_error = error
    state.touch()


def unlock_next(state: ProjectState, stage: str) -> None:
    """After approving ``stage``, make the next stage available."""
    nxt = next_stage(stage)
    if not nxt:
        return
    record = state.stages.get(nxt)
    if record and record.status in {"locked", "failed"}:
        record.status = "ready"
        record.updated_at = utc_now()
        record.error = ""


def approve_stage(state: ProjectState, stage: str) -> None:
    """Approve a reviewed stage and advance the project pointer."""
    ensure_stages(state)
    record = state.stages[stage]
    record.status = "approved"
    record.approved_at = utc_now()
    record.updated_at = utc_now()
    unlock_next(state, stage)
    advance_pointer(state)


def mark_publish_done(state: ProjectState) -> None:
    ensure_stages(state)
    record = state.stages["publish"]
    if record.status != "approved":
        record.status = "approved"
        record.approved_at = utc_now()
        record.updated_at = utc_now()
    advance_pointer(state)


def reopen_stage(state: ProjectState, stage: str) -> None:
    """Reopen a stage and invalidate downstream approvals.

    Draft artifacts are preserved so the user does not lose work, but all
    downstream gates are relocked and must be reviewed again.
    """
    ensure_stages(state)
    index = STAGE_ORDER.index(stage)
    for name in STAGE_ORDER[index:]:
        record = state.stages[name]
        record.status = "ready" if name == stage else "locked"
        record.approved_at = ""
        record.error = ""
        record.updated_at = utc_now()
    state.stage = stage  # type: ignore[assignment]
    state.touch()


def advance_pointer(state: ProjectState) -> None:
    """Point at the first non-approved stage."""
    ensure_stages(state)
    for name in STAGE_ORDER:
        record = state.stages[name]
        if record.status != "approved":
            state.stage = name  # type: ignore[assignment]
            return
    state.stage = "publish"


def recompute_metrics(state: ProjectState) -> None:
    """Recompute summary counters from persisted chapter metadata."""
    state.written_chapters = sum(
        1 for c in state.chapter_index if c.status != "planned"
    )
    state.approved_chapters = sum(
        1 for c in state.chapter_index if c.status == "approved"
    )
    state.word_count = sum(c.word_count for c in state.chapter_index)
    state.revision += 1
    state.updated_at = utc_now()


def stage_progress(state: ProjectState) -> int:
    """0-100 coarse progress for the project header."""
    ensure_stages(state)
    done = sum(1 for s in state.stages.values() if s.status == "approved")
    return round(done / len(STAGE_ORDER) * 100)
