from __future__ import annotations

from backend.app.core.context import (
    build_chapter_context,
    cast_slice,
    chat_history,
    trim_text,
)
from backend.app.core.schemas import (
    ActPlan,
    ChapterDraft,
    ChapterPlan,
    Character,
    CharacterBundle,
    ChatMessage,
    ForeshadowingItem,
    OutlineBundle,
    ProjectState,
    Storyline,
)


def make_data():
    state = ProjectState(id="s-20260101-000000-abcdef", title="测试")
    cast = CharacterBundle(
        characters=[
            Character(
                id="char-001",
                name="林晚",
                role="protagonist",
                want="查明真相",
                need="原谅自己",
            ),
            Character(
                id="char-002",
                name="沈砚",
                role="antagonist",
                want="守住秘密",
                need="学会放手",
            ),
            Character(id="char-003", name="周屿", role="supporting"),
            Character(id="char-004", name="老陶", role="supporting"),
            Character(id="char-005", name="阿澈", role="minor"),
        ]
    )
    plan = ChapterPlan(
        number=4,
        title="台风前夜",
        act=3,
        summary="林晚登上灯塔，与沈砚对峙。",
        purpose="把调查推向高潮",
        beats=["登塔", "对峙", "真相的一部分"],
        pov="林晚",
        setting="北堤灯塔",
        characters=["林晚", "沈砚", "老陶"],
        conflict="查与藏",
        turn="沈砚承认寄信",
        target_words=2000,
        plants=["fs-002"],
        payoffs=[],
    )
    chapters = []
    for n in range(1, 4):
        chapters.append(
            ChapterDraft(
                number=n,
                title=f"第{n}章",
                text=("前情正文。" * 200) + f"结尾{n}",
                summary=f"第{n}章摘要：" + "推进" * 80,
                continuity_facts=[f"第{n}章事实：林晚在灯塔"],
                character_states=[f"林晚在第{n}章末仍在雾港"],
                word_count=500,
            )
        )
    outline = OutlineBundle(
        acts=[
            ActPlan(number=i, title=f"第{i}幕", purpose="功能", summary="摘要")
            for i in range(1, 6)
        ],
        chapters=[plan],
        storylines=[
            Storyline(
                id="line-main", name="主线", summary="调查", chapter_numbers=[1, 4]
            )
        ],
        foreshadowing=[
            ForeshadowingItem(
                id="fs-002", label="手套", planted_chapter=2, payoff_chapter=4
            )
        ],
        total_target_words=2000,
    )
    return state, cast, outline, plan, chapters


def test_cast_slice_includes_pov_and_antagonist():
    _, cast, _, plan, _ = make_data()
    selected = cast_slice(cast, [plan.pov, "老陶"])
    names = {c.name for c in selected.characters}
    assert {"林晚", "沈砚", "老陶"} <= names
    assert len(names) <= 6


def test_chapter_context_is_budgeted_and_keeps_previous_tail():
    state, cast, outline, plan, chapters = make_data()
    from backend.app.core.fake_runtime import _overview

    overview = _overview(state.brief)
    ctx = build_chapter_context(
        state=state,
        overview=overview,
        characters=cast,
        outline=outline,
        plan=plan,
        chapters=chapters,
        previous_chapter=chapters[-1],
    )
    assert ctx.char_count <= 24_000
    assert "第3章摘要" in ctx.continuity
    assert ctx.previous_tail.endswith("结尾3")
    assert "台风前夜" in ctx.plan_json


def test_trim_text_and_chat_history():
    assert "上下文已截断" in trim_text("abcdef" * 20, 20)
    messages = [ChatMessage(role="user", content=f"问题{i}") for i in range(20)]
    text = chat_history(messages, limit=4)
    assert "问题16" in text and "问题0" not in text


def test_large_book_context_stays_budgeted():
    from backend.app.core.fake_runtime import _characters, _outline, _overview

    state, _, _, _, _ = make_data()
    state.brief.target_words = 120000
    state.brief.chapter_count = 40
    overview = _overview(state.brief)
    cast = _characters(state.brief)
    outline = _outline(state.brief)
    chapters = []
    for plan in outline.chapters[:-1]:
        chapters.append(
            ChapterDraft(
                number=plan.number,
                title=plan.title,
                text="正文段落。" * 800,
                summary="这一章的摘要。" * 40,
                continuity_facts=[f"第{plan.number}章事实：" + "很长的连续性记录。" * 6]
                * 6,
                character_states=[f"人物状态 {plan.number} " + "仍在雾港。" * 5] * 4,
                word_count=3200,
            )
        )
    last_plan = outline.chapters[-1]
    ctx = build_chapter_context(
        state=state,
        overview=overview,
        characters=cast,
        outline=outline,
        plan=last_plan,
        chapters=chapters,
        previous_chapter=chapters[-1],
    )
    assert ctx.char_count <= 24_000
    assert len(ctx.previous_tail) <= 700
