from __future__ import annotations

from pathlib import Path

import pytest

from backend.app.core.schemas import ChapterDraft, ChatMessage, StoryBrief
from backend.app.core.store import SessionStore, StoreError


def test_create_load_list_delete(tmp_path: Path):
    store = SessionStore(tmp_path / "sessions")
    state = store.create(seed="一个关于雾港的故事", title="雾港", language="zh-CN")
    assert state.id.startswith("s-")
    assert store.exists(state.id)
    loaded = store.load_state(state.id)
    assert loaded.title == "雾港"
    assert loaded.brief.is_complete is False
    sessions = store.list_sessions()
    assert len(sessions) == 1 and sessions[0].id == state.id
    assert (store.session_dir(state.id) / "raw" / "brief-seed.md").is_file()
    store.delete(state.id)
    assert not store.exists(state.id)
    assert store.list_sessions() == []


def test_invalid_session_id_and_path_escape(tmp_path: Path):
    store = SessionStore(tmp_path / "sessions")
    with pytest.raises(StoreError):
        store.load_state("../etc")
    with pytest.raises(StoreError):
        store.load_state("s-20260101-000000-zzzzzz")
    state = store.create(seed="x")
    with pytest.raises(StoreError):
        store.write_text(state.id, "../escape.txt", "no")


def test_messages_are_append_only_and_limited(tmp_path: Path):
    store = SessionStore(tmp_path / "sessions")
    state = store.create(seed="seed")
    for i in range(12):
        store.append_message(
            state.id,
            ChatMessage(id=f"m{i}", role="user", content=f"消息 {i}"),
        )
    messages = store.load_messages(state.id, limit=5)
    assert [m.content for m in messages] == [f"消息 {i}" for i in range(7, 12)]
    assert store.count_messages(state.id) == 13  # seed + 12


def test_artifact_and_chapter_roundtrip(tmp_path: Path):
    store = SessionStore(tmp_path / "sessions")
    state = store.create(seed="seed")
    chapter = ChapterDraft(
        number=1,
        title="第一章",
        text="第一段。\n\n第二段。",
        summary="摘要" * 60,
        continuity_facts=["事实"],
        word_count=12,
    )
    store.save_chapter(state.id, chapter)
    loaded = store.load_chapter(state.id, 1)
    assert loaded is not None and loaded.text == chapter.text
    # Saving again should create a snapshot, not lose the canonical file.
    chapter.text += "\n\n第三段。"
    store.save_chapter(state.id, chapter)
    snapshots = list((store.session_dir(state.id) / "snapshots").glob("*.json"))
    assert snapshots
    chapters = store.list_chapters(state.id)
    assert len(chapters) == 1 and chapters[0].text.endswith("第三段。")


def test_corrupt_state_raises_clear_error(tmp_path: Path):
    store = SessionStore(tmp_path / "sessions")
    state = store.create(seed="seed")
    (store.session_dir(state.id) / "state.json").write_text("{broken", encoding="utf-8")
    with pytest.raises(StoreError) as exc:
        store.load_state(state.id)
    assert exc.value.code == "CORRUPT_ARTIFACT"


def test_save_state_and_brief(tmp_path: Path):
    store = SessionStore(tmp_path / "sessions")
    state = store.create(seed="seed")
    state.brief = StoryBrief(premise="x")
    state.touch()
    store.save_state(state)
    assert store.load_state(state.id).brief.premise == "x"


def test_deleting_a_proof_invalidates_pending_edit(tmp_path: Path):
    from backend.app.core.schemas import ProofreadResult

    store = SessionStore(tmp_path / "sessions")
    state = store.create(seed="seed")
    store.save_proof(
        state.id,
        ProofreadResult(
            chapter_number=1,
            revised_text="修订后的正文。" * 20,
            change_summary="test",
        ),
    )
    assert store.load_proof(state.id, 1) is not None
    store.delete_proof(state.id, 1)
    assert store.load_proof(state.id, 1) is None
