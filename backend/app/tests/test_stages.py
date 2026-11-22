from __future__ import annotations

from backend.app.core.schemas import ProjectState
from backend.app.core.stages import (
    approve_stage,
    can_generate,
    ensure_stages,
    new_stage_states,
    recompute_metrics,
    reopen_stage,
)


def make_state() -> ProjectState:
    return ProjectState(id="s-20260101-000000-abcdef", stages=new_stage_states())


def test_initial_only_ideas_ready():
    state = make_state()
    assert state.stages["ideas"].status == "ready"
    assert all(
        state.stages[name].status == "locked"
        for name in state.stages
        if name != "ideas"
    )


def test_approval_requires_prerequisites():
    state = make_state()
    ok, reason = can_generate(state, "overview")
    assert not ok
    assert "创意" in reason
    approve_stage(state, "ideas")
    assert state.stage == "overview"
    assert state.stages["overview"].status == "ready"
    ok, _ = can_generate(state, "overview")
    assert ok


def test_approval_chain_and_publish():
    state = make_state()
    for stage in [
        "ideas",
        "overview",
        "characters",
        "outline",
        "chapters",
        "proofread",
    ]:
        ensure_stages(state)
        state.stages[stage].status = "review"
        approve_stage(state, stage)
    assert state.stages["publish"].status == "ready"
    assert state.stage == "publish"


def test_reopen_invalidates_downstream():
    state = make_state()
    for stage in ["ideas", "overview", "characters"]:
        ensure_stages(state)
        state.stages[stage].status = "review"
        approve_stage(state, stage)
    reopen_stage(state, "overview")
    assert state.stages["overview"].status == "ready"
    assert state.stages["characters"].status == "locked"
    assert state.stages["outline"].status == "locked"
    assert state.stage == "overview"


def test_metrics():
    state = make_state()
    from backend.app.core.schemas import ChapterMeta

    state.chapter_index = [
        ChapterMeta(number=1, title="一", status="approved", word_count=1000),
        ChapterMeta(number=2, title="二", status="drafted", word_count=800),
        ChapterMeta(number=3, title="三", status="planned", word_count=0),
    ]
    recompute_metrics(state)
    assert state.written_chapters == 2
    assert state.approved_chapters == 1
    assert state.word_count == 1800
