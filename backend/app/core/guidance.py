"""Optional writing guidance: a negative list and scenario reference samples.

Both features are deliberately inert when the user leaves them empty. When
present, the negative list is injected into writing prompts and checked
mechanically after generation; reference samples are selected per chapter and
injected as craft references, never as text to copy.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .schemas import (
    ChapterPlan,
    NegativeList,
    ReferenceSample,
    WritingGuidance,
)

MAX_NEGATIVE_PROMPT_CHARS = 6_000
MAX_REFERENCE_PROMPT_CHARS = 6_000
MAX_REFERENCE_SAMPLES = 2
MAX_NEGATIVE_HITS = 20
MIN_REFERENCE_TEXT = 10


def _clean_lines(values: list[str]) -> list[str]:
    """Strip, collapse internal whitespace and drop case-insensitive repeats."""
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        cleaned = re.sub(r"\s+", " ", (value or "").strip())
        if not cleaned:
            continue
        key = cleaned.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(cleaned)
    return result


def normalize_guidance(guidance: WritingGuidance) -> WritingGuidance:
    """Make user-authored guidance deterministic without losing content."""
    samples: list[ReferenceSample] = []
    seen_ids: set[str] = set()
    for index, sample in enumerate(guidance.reference_samples, start=1):
        scenario = re.sub(r"\s+", " ", (sample.scenario or "").strip())
        text = (sample.text or "").strip()
        notes = re.sub(r"\s+", " ", (sample.notes or "").strip())
        if not scenario and not text and not notes:
            continue
        sample_id = (sample.id or "").strip() or f"ref-{index:03d}"
        if sample_id in seen_ids:
            base = sample_id
            suffix = 2
            while sample_id in seen_ids:
                sample_id = f"{base}-{suffix}"
                suffix += 1
        seen_ids.add(sample_id)
        samples.append(
            ReferenceSample(
                id=sample_id,
                scenario=scenario,
                text=text,
                notes=notes,
                created_at=sample.created_at,
            )
        )
    return WritingGuidance(
        negative=NegativeList(
            words=_clean_lines(guidance.negative.words),
            phrases=_clean_lines(guidance.negative.phrases),
            styles=_clean_lines(guidance.negative.styles),
            notes=(guidance.negative.notes or "").strip(),
        ),
        reference_samples=samples,
        updated_at=guidance.updated_at,
        revision=guidance.revision,
    )


def has_negative_list(guidance: WritingGuidance | None) -> bool:
    return bool(
        guidance
        and (
            guidance.negative.words
            or guidance.negative.phrases
            or guidance.negative.styles
            or guidance.negative.notes
        )
    )


def _limited_lines(header: str, values: list[str], budget: int) -> tuple[str, int]:
    """Render bullet lines without exceeding ``budget`` characters."""
    lines = [header]
    used = len(header)
    for value in values:
        line = f"- {value}"
        if used + len(line) + 1 > budget:
            lines.append("- （其余条目已省略，以免占用过多上下文）")
            break
        lines.append(line)
        used += len(line) + 1
    return "\n".join(lines), used


def negative_prompt_block(
    guidance: WritingGuidance | None,
    *,
    max_chars: int = MAX_NEGATIVE_PROMPT_CHARS,
) -> str:
    """Prompt section for the negative list; empty string when unused."""
    if not has_negative_list(guidance) or guidance is None:
        return ""
    negative = guidance.negative
    sections: list[str] = [
        "【负向清单 · 硬性约束】",
        "以下内容是本书明确禁止出现的表达或写法。不得以“仅此一次”或“情节需要”为理由违反；"
        "如果某句话只能用禁用表达完成，必须换一种说法。",
    ]
    used = sum(len(item) + 1 for item in sections)
    for header, values in (
        ("禁用词（出现即不合格）：", negative.words),
        ("禁用短语/句式（出现即不合格）：", negative.phrases),
        ("禁止的写法与风格（不得使用）：", negative.styles),
    ):
        if not values:
            continue
        rendered, spent = _limited_lines(header, values, max(600, max_chars - used))
        sections.append(rendered)
        used += spent
        if used >= max_chars:
            break
    if negative.notes:
        sections.append(f"补充说明（如与上述条目冲突，以用户的补充说明为准）：{negative.notes}")
    return "\n".join(sections)


def _plan_haystack(plan: ChapterPlan) -> str:
    return "\n".join(
        [
            plan.title,
            plan.summary,
            plan.purpose,
            plan.setting,
            plan.conflict,
            plan.turn,
            " ".join(plan.beats),
            " ".join(plan.characters),
        ]
    )


def _sample_score(sample: ReferenceSample, haystack: str) -> int:
    scenario = re.sub(r"\s+", "", sample.scenario)
    if not scenario:
        return 0
    score = 0
    for segment in re.split(r"[\s，,、/|·:：;；\-—]+", sample.scenario):
        segment = segment.strip()
        if len(segment) >= 2 and segment in haystack:
            score += 6
    if len(scenario) > 1:
        for index in range(len(scenario) - 1):
            bigram = scenario[index : index + 2]
            if bigram in haystack:
                score += 2
    return score


def select_reference_samples(
    guidance: WritingGuidance | None,
    plan: ChapterPlan,
    *,
    limit: int = MAX_REFERENCE_SAMPLES,
) -> list[ReferenceSample]:
    """Pick the most relevant scene samples for one chapter plan.

    Exact scenario words rank highest; shared character bigrams provide a soft
    match. With no match at all, the first samples are still offered as general
    craft references (the prompt tells the model to ignore unrelated ones).
    """
    if not guidance:
        return []
    usable = [
        sample
        for sample in guidance.reference_samples
        if sample.scenario.strip()
        and sample.text.strip()
        and len(sample.text.strip()) >= MIN_REFERENCE_TEXT
    ]
    if not usable:
        return []
    haystack = _plan_haystack(plan)
    scored = [
        (_sample_score(sample, haystack), position, sample)
        for position, sample in enumerate(usable)
    ]
    matched = [item for item in scored if item[0] > 0]
    if matched:
        matched.sort(key=lambda item: (-item[0], item[1]))
        return [item[2] for item in matched[:limit]]
    return usable[:limit]


def reference_prompt_block(
    guidance: WritingGuidance | None,
    plan: ChapterPlan,
    *,
    max_chars: int = MAX_REFERENCE_PROMPT_CHARS,
) -> str:
    """Prompt section with selected scene samples; empty when unused."""
    samples = select_reference_samples(guidance, plan)
    if not samples:
        return ""
    lines = [
        "【场景参考样本】",
        "以下是用户为特定场景提供的写作样本。只学习它们处理节奏、视角、细节与留白的方式；"
        "不得照抄句子、人物名、对白或情节。与本章场景无关的样本可以忽略。",
    ]
    used = sum(len(line) + 1 for line in lines)
    for sample in samples:
        header = f"场景：{sample.scenario}"
        notes = f"希望借鉴：{sample.notes}" if sample.notes else ""
        text = sample.text.strip()
        block_header = "\n".join(part for part in (header, notes) if part)
        remaining = max_chars - used - len(block_header) - 8
        if remaining < 120:
            break
        if len(text) > remaining:
            text = text[: remaining - 20].rstrip() + "\n…（样本已截断）"
        block = f"{block_header}\n{text}"
        lines.append(block)
        used += len(block) + 2
    if len(lines) == 2:
        return ""
    return "\n\n".join(lines)


@dataclass(frozen=True)
class NegativeHit:
    """One banned word or phrase that occurs in a draft."""

    category: str
    text: str

    @property
    def label(self) -> str:
        return "禁用词" if self.category == "words" else "禁用短语"


def _entry_regex(entry: str) -> re.Pattern[str]:
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 '\-]*", entry):
        # Latin entries match whole words only; Chinese entries are substrings.
        return re.compile(
            rf"(?<![A-Za-z0-9]){re.escape(entry)}(?![A-Za-z0-9])",
            re.IGNORECASE,
        )
    return re.compile(re.escape(entry), re.IGNORECASE)


def find_negative_hits(
    text: str,
    guidance: WritingGuidance | None,
    *,
    limit: int = MAX_NEGATIVE_HITS,
) -> list[NegativeHit]:
    """Return banned words/phrases found in prose.

    Banned *styles* are prose descriptions of technique, so they cannot be
    detected mechanically; the model is asked to respect them in the prompt.
    """
    if not text or not guidance:
        return []
    hits: list[NegativeHit] = []
    seen: set[str] = set()
    for category, values in (
        ("words", guidance.negative.words),
        ("phrases", guidance.negative.phrases),
    ):
        for entry in values:
            key = entry.casefold()
            if key in seen:
                continue
            if _entry_regex(entry).search(text):
                hits.append(NegativeHit(category=category, text=entry))
                seen.add(key)
                if len(hits) >= limit:
                    return hits
    return hits


def negative_hits_text(hits: list[NegativeHit]) -> str:
    if not hits:
        return ""
    return "负向清单命中：\n" + "\n".join(
        f"- {hit.label}「{hit.text}」出现了" for hit in hits
    )
