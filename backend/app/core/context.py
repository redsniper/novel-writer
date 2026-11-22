"""Compact, budgeted context assembly.

A long novel must never be pasted into a prompt. These helpers select only
what the current stage needs and enforce character budgets, so resume and
chapter N are as cheap as chapter 1.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from .schemas import (
    ChapterDraft,
    ChapterPlan,
    CharacterBundle,
    ChatMessage,
    OutlineBundle,
    ProjectState,
    StoryOverview,
)

MAX_PLANNING_CHARS = 30_000
MAX_CHAPTER_CHARS = 24_000
MAX_PROOF_CHARS = 20_000
MAX_CHAT_CHARS = 18_000


def as_json(value: object) -> str:
    if hasattr(value, "model_dump"):
        value = value.model_dump(mode="json")  # type: ignore[union-attr]
    return json.dumps(value, ensure_ascii=False, indent=2)


def trim_text(text: str, limit: int, keep_tail: bool = False) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    marker = "\n…（上下文已截断）…\n"
    if keep_tail:
        return "…（前文已截断）…\n" + text[-(limit - 30) :]
    return text[: limit - len(marker)] + marker


def one_line(text: str, limit: int = 100) -> str:
    value = re.sub(r"\s+", " ", (text or "").strip())
    return value[:limit] + ("…" if len(value) > limit else "")


def estimate_tokens(text: str) -> int:
    """Rough token estimate; Chinese is ~1.5 chars/token, English ~4."""
    if not text:
        return 0
    cjk = len(re.findall(r"[\u3400-\u9fff]", text))
    other = len(text) - cjk
    return int(cjk / 1.5 + other / 4)


def previous_summary(chapters: list[ChapterDraft], number: int) -> str:
    chapter = next((c for c in chapters if c.number == number - 1), None)
    if not chapter:
        return ""
    if chapter.ledger_stale:
        return f"第{chapter.number}章《{chapter.title}》经手动修改，摘要待更新；请以结尾原文为准。"
    return f"第{chapter.number}章《{chapter.title}》：{chapter.summary}"


def previous_tail(chapters: list[ChapterDraft], number: int, limit: int = 650) -> str:
    chapter = next((c for c in chapters if c.number == number - 1), None)
    if not chapter:
        return ""
    return trim_text(chapter.text, limit, keep_tail=True)


def cast_slice(
    characters: CharacterBundle, names: list[str], max_characters: int = 6
) -> CharacterBundle:
    wanted: list[str] = []
    for name in names:
        if name and name not in wanted:
            wanted.append(name)
    # Always include the protagonist and antagonist as anchors.
    for character in characters.characters:
        if (
            character.role in {"protagonist", "antagonist"}
            and character.name not in wanted
        ):
            wanted.insert(0, character.name)
    selected = [c for c in characters.characters if c.name in wanted][:max_characters]
    if not selected:
        selected = characters.characters[:max_characters]
    selected_names = {c.name for c in selected}
    relations = []
    for character in selected:
        for relation in character.relationships:
            if relation.target in selected_names:
                relations.append(
                    f"{character.name} → {relation.target}：{relation.nature}；{relation.tension}"
                )
    return CharacterBundle(
        characters=selected,
        cast_notes=trim_text(characters.cast_notes, 800),
        relationship_notes="\n".join(relations)
        or trim_text(characters.relationship_notes, 800),
    )


def outline_slice(outline: OutlineBundle, plan: ChapterPlan, adjacent: int = 1) -> str:
    lines = [
        f"第{plan.number}章计划：",
        as_json(plan),
        "",
        "相邻章节一行梗概：",
    ]
    for chapter in outline.chapters:
        if abs(chapter.number - plan.number) <= adjacent:
            lines.append(
                f"- 第{chapter.number}章《{chapter.title}》：{one_line(chapter.summary, 180)}"
            )
    lines += ["", "全书故事线："]
    for line in outline.storylines:
        lines.append(
            f"- {line.name}（第 {', '.join(map(str, line.chapter_numbers))} 章）：{one_line(line.summary, 120)}"
        )
    lines += ["", "待处理伏笔："]
    for clue in outline.foreshadowing:
        if clue.status in {"paid_off", "abandoned"}:
            continue
        if clue.payoff_chapter >= plan.number:
            lines.append(
                f"- {clue.id}：{clue.label}（第{clue.planted_chapter}章埋，第{clue.payoff_chapter}章收）"
            )
    return "\n".join(lines)


def continuity_slice(
    chapters: list[ChapterDraft],
    current_number: int,
    names: list[str],
    max_facts: int = 36,
) -> str:
    prior = [c for c in chapters if c.number < current_number]
    if not prior:
        return ""
    lines = ["前情摘要（按章）："]
    for chapter in prior:
        lines.append(
            f"- 第{chapter.number}章《{chapter.title}》：{one_line(chapter.summary, 180)}"
        )
    facts: list[str] = []
    for chapter in prior[-12:]:
        for fact in chapter.continuity_facts:
            if any(name in fact for name in names) or len(facts) < max_facts // 2:
                facts.append(f"第{chapter.number}章：{fact}")
    if facts:
        lines += ["", "连续性事实："] + [f"- {f}" for f in facts[-max_facts:]]
    states: list[str] = []
    for chapter in prior[-4:]:
        if chapter.ledger_stale:
            continue
        for state in chapter.character_states:
            states.append(f"第{chapter.number}章末：{state}")
    if states:
        lines += ["", "人物状态："] + [f"- {s}" for s in states[-20:]]
    return "\n".join(lines)


def chapter_digest(chapters: list[ChapterDraft], max_chars: int = 16_000) -> str:
    lines: list[str] = []
    for chapter in chapters:
        if chapter.ledger_stale:
            lines.append(
                f"第{chapter.number}章《{chapter.title}》 [{chapter.word_count}字]\n"
                "（本章经手动修改，摘要、事实与章末状态待更新）"
            )
            continue
        lines.append(
            f"第{chapter.number}章《{chapter.title}》 [{chapter.word_count}字]\n"
            f"摘要：{chapter.summary}\n"
            f"事实：{'；'.join(chapter.continuity_facts)}\n"
            f"章末状态：{'；'.join(chapter.character_states)}"
        )
    text = "\n\n".join(lines)
    return trim_text(text, max_chars)


@dataclass
class ChapterContext:
    """The three prompt slices needed by the chapter writer."""

    cast: CharacterBundle
    plan_json: str
    outline_digest: str
    continuity: str
    previous_summary: str
    previous_tail: str
    char_count: int = 0
    warnings: list[str] = field(default_factory=list)


def build_chapter_context(
    *,
    state: ProjectState,
    overview: StoryOverview,
    characters: CharacterBundle,
    outline: OutlineBundle,
    plan: ChapterPlan,
    chapters: list[ChapterDraft],
    previous_chapter: ChapterDraft | None,
) -> ChapterContext:
    selected = cast_slice(characters, [plan.pov, *plan.characters])
    names = [c.name for c in selected.characters]
    continuity = continuity_slice(chapters, plan.number, names)
    prev_summary = previous_summary(chapters, plan.number) if previous_chapter else ""
    prev_tail = (
        trim_text(previous_chapter.text, 650, keep_tail=True)
        if previous_chapter
        else ""
    )
    outline_digest = outline_slice(outline, plan)
    cast_json = as_json(selected)
    plan_json = as_json(plan)
    total = (
        len(cast_json)
        + len(plan_json)
        + len(outline_digest)
        + len(continuity)
        + len(prev_summary)
        + len(prev_tail)
    )
    warnings: list[str] = []
    if total > MAX_CHAPTER_CHARS:
        # Drop the least critical part first: old continuity facts.
        overflow = total - MAX_CHAPTER_CHARS
        continuity = trim_text(continuity, max(2000, len(continuity) - overflow))
        warnings.append("章节上下文超出预算，已压缩连续性台账。")
        total = (
            len(cast_json)
            + len(plan_json)
            + len(outline_digest)
            + len(continuity)
            + len(prev_summary)
            + len(prev_tail)
        )
    if total > MAX_CHAPTER_CHARS:
        outline_digest = trim_text(
            outline_digest, max(2500, len(outline_digest) - (total - MAX_CHAPTER_CHARS))
        )
        warnings.append("章节上下文超出预算，已压缩相邻章纲。")
        total = (
            len(cast_json)
            + len(plan_json)
            + len(outline_digest)
            + len(continuity)
            + len(prev_summary)
            + len(prev_tail)
        )
    return ChapterContext(
        cast=selected,
        plan_json=plan_json,
        outline_digest=outline_digest,
        continuity=continuity,
        previous_summary=prev_summary,
        previous_tail=prev_tail,
        char_count=total,
        warnings=warnings,
    )


def artifact_excerpt(
    *,
    stage: str,
    overview: StoryOverview | None,
    characters: CharacterBundle | None,
    outline: OutlineBundle | None,
    chapter: ChapterDraft | None,
    limit: int = 4000,
) -> str:
    if stage == "chapters" and chapter:
        return trim_text(chapter.text, limit, keep_tail=True)
    if stage == "proofread" and chapter:
        return trim_text(chapter.text, limit, keep_tail=True)
    if stage == "outline" and outline:
        return trim_text(
            outline_slice(outline, outline.chapters[0])
            if outline.chapters
            else as_json(outline),
            limit,
        )
    if stage == "characters" and characters:
        return trim_text(as_json(characters), limit)
    if stage == "overview" and overview:
        return trim_text(overview.synopsis, limit)
    return ""


def chat_history(
    messages: list[ChatMessage], limit: int = 10, max_chars: int = 8000
) -> str:
    selected = [m for m in messages if m.role in {"user", "assistant"}][-limit:]
    lines = []
    for message in selected:
        who = "用户" if message.role == "user" else "编辑"
        lines.append(f"{who}：{one_line(message.content, 1200)}")
    return trim_text("\n".join(lines), max_chars)


def prompt_budget_report(texts: dict[str, str]) -> dict[str, int]:
    return {name: len(text) for name, text in texts.items()}
