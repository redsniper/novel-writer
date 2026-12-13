"""Domain validation and normalization for generated artifacts.

Models are allowed to be imperfect; these functions either repair mechanical
issues (ids, redundant clue fields) or return actionable errors that drive one
bounded repair call.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .guidance import find_negative_hits
from .schemas import (
    ChapterOutput,
    ChapterPlan,
    CharacterBundle,
    OutlineBundle,
    ProofreadOutput,
    StoryBrief,
    StoryOverview,
    WritingGuidance,
    count_words,
    prose_problems,
)


@dataclass
class ValidationIssue:
    severity: str
    code: str
    message: str

    def line(self) -> str:
        return f"[{self.severity}] {self.code}: {self.message}"


def format_issues(issues: list[ValidationIssue], limit: int = 20) -> str:
    if not issues:
        return ""
    ordered = sorted(issues, key=lambda i: 0 if i.severity == "error" else 1)
    return "\n".join(issue.line() for issue in ordered[:limit])


def has_errors(issues: list[ValidationIssue]) -> bool:
    return any(issue.severity == "error" for issue in issues)


# ---------------------------------------------------------------------------
# Brief / overview
# ---------------------------------------------------------------------------


def validate_brief(brief: StoryBrief) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    missing = brief.missing_required()
    if missing:
        issues.append(
            ValidationIssue(
                "error", "BRIEF_INCOMPLETE", "需求缺少：" + "、".join(missing)
            )
        )
    if brief.chapter_count > 80 and brief.target_words < brief.chapter_count * 1500:
        issues.append(
            ValidationIssue(
                "warning",
                "BRIEF_DENSITY",
                "章节数相对目标字数偏多，单章可能过短。",
            )
        )
    if brief.target_words > 500_000:
        issues.append(
            ValidationIssue(
                "warning", "BRIEF_LENGTH", "目标字数超过 50 万，创作与校对待办会很长。"
            )
        )
    if brief.avoid and set(brief.avoid) & set(brief.must_include):
        issues.append(
            ValidationIssue(
                "warning", "BRIEF_CONFLICT", "「必须包含」与「避免」中存在相同条目。"
            )
        )
    return issues


def validate_guidance(guidance: WritingGuidance) -> list[ValidationIssue]:
    """Validate the optional negative list and reference samples."""
    issues: list[ValidationIssue] = []
    seen_scenarios: dict[str, int] = {}
    for index, sample in enumerate(guidance.reference_samples, start=1):
        scenario = sample.scenario.strip()
        text = sample.text.strip()
        label = f"样本 {index}"
        if not scenario and not text:
            issues.append(
                ValidationIssue(
                    "error",
                    "GUIDANCE_SAMPLE_EMPTY",
                    f"{label}缺少适用场景和样本正文。",
                )
            )
        if not scenario and text:
            issues.append(
                ValidationIssue(
                    "error",
                    "GUIDANCE_SAMPLE_SCENARIO",
                    f"{label}缺少适用场景，请写清这段样本对应什么场景。",
                )
            )
        if scenario and not text:
            issues.append(
                ValidationIssue(
                    "error",
                    "GUIDANCE_SAMPLE_TEXT",
                    f"{label}「{scenario}」没有样本正文。",
                )
            )
        if text and len(text) < 10:
            issues.append(
                ValidationIssue(
                    "error",
                    "GUIDANCE_SAMPLE_SHORT",
                    f"{label}过短，至少写一两句可参考的完整文字。",
                )
            )
        if scenario:
            key = scenario.casefold()
            if key in seen_scenarios:
                issues.append(
                    ValidationIssue(
                        "warning",
                        "GUIDANCE_SAMPLE_DUPLICATE",
                        f"{label}与样本 {seen_scenarios[key]} 的场景名重复。",
                    )
                )
            else:
                seen_scenarios[key] = index
    if guidance.negative.notes and not (
        guidance.negative.words
        or guidance.negative.phrases
        or guidance.negative.styles
    ):
        issues.append(
            ValidationIssue(
                "warning",
                "GUIDANCE_NOTES_ONLY",
                "补充说明没有对应的禁用条目，模型只会把它们当作一般提醒。",
            )
        )
    return issues


def validate_negative_hits(
    text: str, guidance: WritingGuidance | None
) -> list[ValidationIssue]:
    """Turn banned words/phrases found in prose into review issues."""
    hits = find_negative_hits(text, guidance)
    if not hits:
        return []
    details = "、".join(f"{hit.label}「{hit.text}」" for hit in hits)
    return [
        ValidationIssue(
            "warning",
            "GUIDANCE_NEGATIVE_HIT",
            f"出现负向清单内容：{details}。",
        )
    ]


def validate_overview(overview: StoryOverview) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    if len(overview.logline.strip()) < 15:
        issues.append(ValidationIssue("error", "OVERVIEW_LOGLINE", "一句话梗概过短。"))
    if len(overview.synopsis.strip()) < 500:
        issues.append(
            ValidationIssue(
                "warning",
                "OVERVIEW_SYNOPSIS",
                "故事梗概不足 500 字，可能不够支撑章纲。",
            )
        )
    if not overview.narrative_structure.strip():
        issues.append(
            ValidationIssue("error", "OVERVIEW_STRUCTURE", "缺少叙事结构说明。")
        )
    style = overview.style
    for field, label in (
        (style.voice, "叙述声音"),
        (style.sentence_rhythm, "句式节奏"),
        (style.dialogue_style, "对白风格"),
        (style.imagery, "意象系统"),
        (style.pacing, "推进节奏"),
    ):
        if len(field.strip()) < 4:
            issues.append(
                ValidationIssue("error", "OVERVIEW_STYLE", f"写作风格缺少{label}。")
            )
    if len(style.banned_devices) < 2:
        issues.append(
            ValidationIssue(
                "warning", "OVERVIEW_BANNED", "建议至少列出两条需要避免的陈词滥调。"
            )
        )
    return issues


# ---------------------------------------------------------------------------
# Characters
# ---------------------------------------------------------------------------

_ROLE_MAP = {
    "protagonist": "protagonist",
    "main": "protagonist",
    "主角": "protagonist",
    "主人公": "protagonist",
    "antagonist": "antagonist",
    "反派": "antagonist",
    "对手": "antagonist",
    "supporting": "supporting",
    "配角": "supporting",
    "重要配角": "supporting",
    "minor": "minor",
    "龙套": "minor",
    "次要": "minor",
}


def _slug_id(value: str, fallback: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9\-]", "-", (value or "").strip())
    cleaned = re.sub(r"-{2,}", "-", cleaned).strip("-").lower()
    return cleaned[:40] or fallback


def normalize_characters(
    bundle: CharacterBundle,
) -> tuple[CharacterBundle, list[ValidationIssue]]:
    issues: list[ValidationIssue] = []
    seen_names: set[str] = set()
    seen_ids: set[str] = set()
    for index, character in enumerate(bundle.characters, start=1):
        character.name = re.sub(r"\s+", " ", character.name.strip())
        if character.name in seen_names:
            issues.append(
                ValidationIssue(
                    "error", "CAST_DUPLICATE_NAME", f"人物姓名重复：{character.name}"
                )
            )
        seen_names.add(character.name)
        raw_role = character.role.strip().lower()
        character.role = _ROLE_MAP.get(
            raw_role, _ROLE_MAP.get(character.role.strip(), "supporting")
        )
        char_id = _slug_id(character.id, f"char-{index:03d}")
        if not char_id.startswith("char-"):
            char_id = f"char-{index:03d}-{char_id}"
        if char_id in seen_ids:
            char_id = f"{char_id}-{index}"
        character.id = char_id
        seen_ids.add(char_id)
    if (
        not any(c.role == "protagonist" for c in bundle.characters)
        and bundle.characters
    ):
        bundle.characters[0].role = "protagonist"
        issues.append(
            ValidationIssue(
                "warning", "CAST_NO_PROTAGONIST", "未标注主角，已将第一位角色视为主角。"
            )
        )
    if (
        not any(c.role == "antagonist" for c in bundle.characters)
        and len(bundle.characters) >= 3
    ):
        issues.append(
            ValidationIssue(
                "warning", "CAST_NO_ANTAGONIST", "人物中没有明确反派或对抗力量。"
            )
        )
    if len(bundle.characters) < 3:
        issues.append(
            ValidationIssue(
                "error", "CAST_TOO_SMALL", "主要人物少于 3 人，难以支撑长篇。"
            )
        )
    names = {c.name for c in bundle.characters}
    for character in bundle.characters:
        for relation in character.relationships:
            if relation.target not in names:
                issues.append(
                    ValidationIssue(
                        "warning",
                        "CAST_RELATION_TARGET",
                        f"{character.name} 的关系对象「{relation.target}」不在人物表中。",
                    )
                )
    return bundle, issues


def validate_characters(bundle: CharacterBundle) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    names = [c.name for c in bundle.characters]
    if len(names) != len(set(names)):
        issues.append(
            ValidationIssue("error", "CAST_DUPLICATE_NAME", "人物姓名不唯一。")
        )
    if not any(c.role == "protagonist" for c in bundle.characters):
        issues.append(ValidationIssue("error", "CAST_NO_PROTAGONIST", "缺少主角。"))
    if not any(c.want and c.need and c.arc for c in bundle.characters):
        issues.append(
            ValidationIssue("warning", "CAST_FLAT", "主要人物缺少目标/需求/弧光。")
        )
    return issues


# ---------------------------------------------------------------------------
# Outline
# ---------------------------------------------------------------------------


def normalize_outline(
    outline: OutlineBundle, brief: StoryBrief, characters: CharacterBundle
) -> tuple[OutlineBundle, list[ValidationIssue]]:
    issues: list[ValidationIssue] = []
    outline.acts = sorted(outline.acts, key=lambda a: a.number)
    outline.chapters = sorted(outline.chapters, key=lambda c: c.number)

    # Act chapter lists are derived, never trusted from the model.
    for act in outline.acts:
        act.number = int(act.number)
        act.chapter_numbers = []  # type: ignore[attr-defined]
    for chapter in outline.chapters:
        for act in outline.acts:
            if act.number == chapter.act:
                act.chapter_numbers.append(chapter.number)  # type: ignore[attr-defined]

    # Stable, unique foreshadowing ids.
    used: set[str] = set()
    for index, item in enumerate(outline.foreshadowing, start=1):
        item.id = _slug_id(item.id, f"fs-{index:03d}")
        if not item.id.startswith("fs-"):
            item.id = f"fs-{index:03d}-{item.id}"
        if item.id in used:
            item.id = f"{item.id}-{index}"
        used.add(item.id)
        item.planted_chapter = int(item.planted_chapter)
        item.payoff_chapter = int(item.payoff_chapter)
        item.status = (
            item.status
            if item.status in {"planned", "planted", "paid_off", "abandoned"}
            else "planned"
        )

    by_id = {item.id: item for item in outline.foreshadowing}
    plants: dict[int, list[str]] = {}
    payoffs: dict[int, list[str]] = {}
    for item in outline.foreshadowing:
        plants.setdefault(item.planted_chapter, []).append(item.id)
        payoffs.setdefault(item.payoff_chapter, []).append(item.id)
    for chapter in outline.chapters:
        # The clue matrix is authoritative; chapter lists are a redundant view.
        chapter.plants = sorted(set(plants.get(chapter.number, [])))
        chapter.payoffs = sorted(set(payoffs.get(chapter.number, [])))

    # Storylines: derive missing chapter lists from nothing; only validate ids.
    for index, line in enumerate(outline.storylines, start=1):
        line.id = _slug_id(line.id, f"line-{index:03d}")
        line.chapter_numbers = sorted(
            {
                int(n)
                for n in line.chapter_numbers
                if 1 <= int(n) <= len(outline.chapters)
            }
        )

    outline.total_target_words = sum(c.target_words for c in outline.chapters)
    # If the model mixed up ids and chapters, surface a precise error.
    for chapter in outline.chapters:
        for clue_id in chapter.plants + chapter.payoffs:
            if clue_id not in by_id:
                issues.append(
                    ValidationIssue(
                        "error",
                        "OUTLINE_CLUE_REF",
                        f"第{chapter.number}章引用了不存在的伏笔 {clue_id}。",
                    )
                )
    return outline, issues


def validate_outline(
    outline: OutlineBundle, brief: StoryBrief, characters: CharacterBundle | None
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    act_numbers = sorted({act.number for act in outline.acts})
    if act_numbers != [1, 2, 3, 4, 5]:
        issues.append(
            ValidationIssue("error", "OUTLINE_ACTS", "章纲必须包含编号 1-5 的五幕。")
        )
    numbers = [c.number for c in outline.chapters]
    expected = list(range(1, len(outline.chapters) + 1))
    if numbers != expected:
        issues.append(
            ValidationIssue(
                "error",
                "OUTLINE_SEQUENCE",
                f"章节序号必须从 1 连续递增，当前为 {numbers[:8]}{'…' if len(numbers) > 8 else ''}。",
            )
        )
    chapters_by_number = {c.number: c for c in outline.chapters}
    for act in outline.acts:
        if not [c for c in outline.chapters if c.act == act.number]:
            issues.append(
                ValidationIssue(
                    "error", "OUTLINE_EMPTY_ACT", f"第{act.number}幕没有章节。"
                )
            )
    if not outline.chapters:
        return issues

    names = {c.name for c in characters.characters} if characters else set()
    for chapter in outline.chapters:
        if not chapter.beats:
            issues.append(
                ValidationIssue(
                    "error", "OUTLINE_NO_BEATS", f"第{chapter.number}章缺少场景节拍。"
                )
            )
        if not chapter.pov.strip():
            issues.append(
                ValidationIssue(
                    "error", "OUTLINE_NO_POV", f"第{chapter.number}章缺少视角人物。"
                )
            )
        elif names and chapter.pov not in names:
            issues.append(
                ValidationIssue(
                    "error",
                    "OUTLINE_POV_UNKNOWN",
                    f"第{chapter.number}章的视角人物「{chapter.pov}」不在人物表中。",
                )
            )
        for name in chapter.characters:
            if names and name not in names:
                issues.append(
                    ValidationIssue(
                        "error",
                        "OUTLINE_CAST_UNKNOWN",
                        f"第{chapter.number}章出场人物「{name}」不在人物表中。",
                    )
                )
        if chapter.act not in act_numbers:
            issues.append(
                ValidationIssue(
                    "error", "OUTLINE_ACT_REF", f"第{chapter.number}章幕号无效。"
                )
            )
        if chapter.payoffs:
            for clue_id in chapter.payoffs:
                item = next((i for i in outline.foreshadowing if i.id == clue_id), None)
                if item and item.planted_chapter >= chapter.number:
                    issues.append(
                        ValidationIssue(
                            "error",
                            "OUTLINE_PAYOFF_EARLY",
                            f"伏笔 {clue_id} 在第{item.planted_chapter}章埋设，却在第{chapter.number}章回收。",
                        )
                    )

    if len(outline.foreshadowing) < 2:
        issues.append(
            ValidationIssue("error", "OUTLINE_NO_CLUES", "至少需要两条可回收的伏笔。")
        )
    seen_clues: set[str] = set()
    for item in outline.foreshadowing:
        if item.id in seen_clues:
            issues.append(
                ValidationIssue(
                    "error", "OUTLINE_DUPLICATE_CLUE", f"伏笔 id 重复：{item.id}。"
                )
            )
        seen_clues.add(item.id)
        if item.planted_chapter not in chapters_by_number:
            issues.append(
                ValidationIssue(
                    "error", "OUTLINE_CLUE_PLANT", f"伏笔 {item.id} 的埋设章节不存在。"
                )
            )
        if item.payoff_chapter not in chapters_by_number:
            issues.append(
                ValidationIssue(
                    "error", "OUTLINE_CLUE_PAYOFF", f"伏笔 {item.id} 的回收章节不存在。"
                )
            )
        if item.payoff_chapter < item.planted_chapter:
            issues.append(
                ValidationIssue(
                    "error",
                    "OUTLINE_CLUE_ORDER",
                    f"伏笔 {item.id} 的回收早于埋设。",
                )
            )
    if not outline.storylines:
        issues.append(
            ValidationIssue(
                "warning", "OUTLINE_NO_STORYLINES", "没有标注故事线，建议补充主/副线。"
            )
        )
    for line in outline.storylines:
        if len(line.chapter_numbers) < 2:
            issues.append(
                ValidationIssue(
                    "warning",
                    "OUTLINE_THIN_STORYLINE",
                    f"故事线「{line.name}」少于两章。",
                )
            )

    delta = abs(outline.total_target_words - brief.target_words)
    if brief.target_words and delta > brief.target_words * 0.35:
        issues.append(
            ValidationIssue(
                "error",
                "OUTLINE_WORD_TARGET",
                f"章纲总目标字数 {outline.total_target_words} 与需求 {brief.target_words} 相差过大。",
            )
        )
    elif brief.target_words and delta > brief.target_words * 0.15:
        issues.append(
            ValidationIssue(
                "warning", "OUTLINE_WORD_DRIFT", "章纲总字数与需求偏差超过 15%。"
            )
        )
    if (
        outline.chapters
        and outline.chapters[0].plants
        and not any(c.payoffs for c in outline.chapters)
    ):
        issues.append(
            ValidationIssue("error", "OUTLINE_NO_PAYOFF", "有埋设但没有回收。")
        )
    return issues


# ---------------------------------------------------------------------------
# Chapter and proofread
# ---------------------------------------------------------------------------


def normalize_chapter(
    output: ChapterOutput, plan: ChapterPlan
) -> tuple[ChapterOutput, list[ValidationIssue]]:
    issues: list[ValidationIssue] = []
    output.number = plan.number
    if not output.title.strip():
        output.title = plan.title
    output.text = output.text.strip()
    return output, issues


def validate_chapter(
    output: ChapterOutput, plan: ChapterPlan, language: str = "zh-CN"
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    if output.number != plan.number:
        issues.append(
            ValidationIssue("error", "CHAPTER_NUMBER", "章节序号与章纲不一致。")
        )
    problems = prose_problems(output.text)
    for problem in problems:
        issues.append(ValidationIssue("error", "CHAPTER_FORMAT", problem))
    words = count_words(output.text, language)
    ratio = words / max(plan.target_words, 1)
    if ratio < 0.55:
        issues.append(
            ValidationIssue(
                "error",
                "CHAPTER_SHORT",
                f"第{plan.number}章仅 {words} 字，低于目标 {plan.target_words} 字的 55%。",
            )
        )
    elif ratio < 0.75:
        issues.append(
            ValidationIssue(
                "warning",
                "CHAPTER_SHORT_WARN",
                f"第{plan.number}章 {words} 字，明显少于目标 {plan.target_words} 字。",
            )
        )
    elif ratio > 1.65:
        issues.append(
            ValidationIssue(
                "error",
                "CHAPTER_LONG",
                f"第{plan.number}章 {words} 字，超出目标 {plan.target_words} 字的 165%。",
            )
        )
    if output.title.strip() != plan.title.strip():
        issues.append(
            ValidationIssue(
                "warning",
                "CHAPTER_TITLE_DRIFT",
                f"第{plan.number}章标题「{output.title}」与章纲「{plan.title}」不同。",
            )
        )
    if len(output.summary.strip()) < 80:
        issues.append(
            ValidationIssue(
                "warning", "CHAPTER_SUMMARY", "本章摘要过短，可能影响后续连续性。"
            )
        )
    if not output.continuity_facts:
        issues.append(
            ValidationIssue("warning", "CHAPTER_CONTINUITY", "本章没有记录连续性事实。")
        )
    missing_plants = sorted(set(plan.plants) - set(output.planted))
    missing_payoffs = sorted(set(plan.payoffs) - set(output.paid_off))
    if missing_plants:
        issues.append(
            ValidationIssue(
                "error",
                "CHAPTER_PLANT_MISSING",
                f"本章计划埋设 {missing_plants}，但正文结果没有标记。",
            )
        )
    if missing_payoffs:
        issues.append(
            ValidationIssue(
                "error",
                "CHAPTER_PAYOFF_MISSING",
                f"本章计划回收 {missing_payoffs}，但正文结果没有标记。",
            )
        )
    return issues


def validate_proofread(
    output: ProofreadOutput, original_words: int, language: str = "zh-CN"
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    if not output.revised_text.strip():
        issues.append(ValidationIssue("error", "PROOF_EMPTY", "校对稿为空。"))
    problems = prose_problems(output.revised_text)
    for problem in problems:
        issues.append(ValidationIssue("error", "PROOF_FORMAT", problem))
    words = count_words(output.revised_text, language)
    if original_words and words < original_words * 0.55:
        issues.append(
            ValidationIssue(
                "error", "PROOF_TRUNCATED", "校对稿较原文删减过多，疑似丢失内容。"
            )
        )
    if not output.change_summary.strip():
        issues.append(
            ValidationIssue("warning", "PROOF_NO_CHANGES", "没有说明修改内容。")
        )
    for issue in output.issues:
        if issue.severity not in {"low", "medium", "high"}:
            issue.severity = "medium"
        if not issue.id:
            issue.id = f"issue-{len(output.issues)}"
    return issues


# ---------------------------------------------------------------------------
# Cross-stage consistency
# ---------------------------------------------------------------------------


def validate_cast_in_outline(
    outline: OutlineBundle, characters: CharacterBundle
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    names = {c.name for c in characters.characters}
    for chapter in outline.chapters:
        for name in [chapter.pov, *chapter.characters]:
            if name and name not in names:
                issues.append(
                    ValidationIssue(
                        "error",
                        "CROSS_CAST_UNKNOWN",
                        f"第{chapter.number}章引用了人物表中不存在的「{name}」。",
                    )
                )
    return issues


def duplicate_paragraph_ratio(text: str) -> float:
    """Heuristic for accidental repetition in generated prose."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if len(p.strip()) > 20]
    if len(paragraphs) < 4:
        return 0.0
    return 1.0 - (len(set(paragraphs)) / len(paragraphs))
