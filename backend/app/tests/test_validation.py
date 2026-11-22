from __future__ import annotations

from backend.app.core.schemas import (
    ActPlan,
    ChapterOutput,
    ChapterPlan,
    Character,
    CharacterBundle,
    ForeshadowingItem,
    OutlineBundle,
    ProofreadOutput,
    StoryBrief,
    Storyline,
)
from backend.app.core.validation import (
    has_errors,
    normalize_characters,
    normalize_outline,
    validate_brief,
    validate_chapter,
    validate_outline,
    validate_proofread,
)


def brief() -> StoryBrief:
    return StoryBrief(
        title="雾港来信",
        premise="女儿回到海港调查母亲留下的未来来信。",
        genres=["悬疑"],
        setting="雾港",
        tone="冷峻",
        pov="第三人称限知",
        audience="成年读者",
        target_words=6000,
        chapter_count=5,
    )


def cast() -> CharacterBundle:
    return CharacterBundle(
        characters=[
            Character(id="a", name="林晚", role="主角"),
            Character(id="b", name="沈砚", role="反派"),
            Character(id="c", name="周屿", role="配角"),
        ]
    )


def outline(valid: bool = True) -> OutlineBundle:
    chapters = []
    for n in range(1, 6):
        chapters.append(
            ChapterPlan(
                number=n,
                title=f"第{n}章",
                act=n,
                summary="推进调查，关系变化。" * 5,
                purpose="推进",
                beats=["发现线索", "发生对峙", "做出选择"],
                pov="林晚",
                setting="灯塔",
                characters=["林晚", "沈砚"],
                conflict="查与藏",
                turn="出现新证据",
                target_words=1200,
            )
        )
    items = [
        ForeshadowingItem(
            id="fs-001", label="邮戳", planted_chapter=1, payoff_chapter=5
        ),
        ForeshadowingItem(
            id="fs-002", label="手套", planted_chapter=2, payoff_chapter=4
        ),
    ]
    return OutlineBundle(
        acts=[
            ActPlan(number=i, title=f"第{i}幕", purpose="功能", summary="摘要")
            for i in range(1, 6)
        ],
        chapters=chapters,
        storylines=[
            Storyline(
                id="line-main",
                name="主线",
                summary="调查",
                chapter_numbers=[1, 2, 3, 4, 5],
            )
        ],
        foreshadowing=items,
        total_target_words=6000,
    )


def test_brief_completeness():
    assert not has_errors(validate_brief(brief()))
    incomplete = StoryBrief(premise="只有一句话")
    assert has_errors(validate_brief(incomplete))


def test_character_normalization():
    bundle, _ = normalize_characters(cast())
    assert bundle.characters[0].role == "protagonist"
    assert bundle.characters[1].role == "antagonist"
    assert bundle.characters[0].id.startswith("char-")
    assert all(c.id for c in bundle.characters)


def test_outline_normalizes_clue_fields_and_derives_acts():
    data = outline()
    data.chapters[0].plants = ["wrong"]
    normalized, _ = normalize_outline(data, brief(), cast())
    assert normalized.chapters[0].plants == ["fs-001"]
    assert normalized.acts[0].chapter_numbers == [1]
    assert not has_errors(validate_outline(normalized, brief(), cast()))


def test_outline_rejects_broken_payoff_and_unknown_pov():
    data = outline()
    data.foreshadowing[0].payoff_chapter = 1  # same chapter is allowed
    data.foreshadowing[1].payoff_chapter = 1  # earlier than planted chapter 2
    data.chapters[0].pov = "不存在的人"
    issues = validate_outline(data, brief(), cast())
    assert {issue.code for issue in issues} >= {
        "OUTLINE_CLUE_ORDER",
        "OUTLINE_POV_UNKNOWN",
    }


def test_chapter_length_and_format():
    plan = outline().chapters[0]
    short = ChapterOutput(number=1, title="第1章", text="太短。", summary="x" * 100)
    assert {i.code for i in validate_chapter(short, plan)} >= {"CHAPTER_SHORT"}
    long_text = "她走进灯塔。" * 300
    output = ChapterOutput(number=1, title="第1章", text=long_text, summary="x" * 100)
    assert not has_errors(validate_chapter(output, plan))
    output.text = "# 标题\n" + long_text
    assert has_errors(validate_chapter(output, plan))


def test_proofread_truncation_detected():
    output = ProofreadOutput(revised_text="太短", issues=[], change_summary="")
    assert has_errors(validate_proofread(output, 1000))
