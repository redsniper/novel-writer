"""Canonical domain schemas for a Novel Writer project.

The models in this module are both the persisted data contract and the
structured-output schemas handed to AgentScope. Keep descriptions precise:
they are part of the prompt seen by the model.
"""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    Field,
    StringConstraints,
    computed_field,
    model_validator,
)

from ..config import SCHEMA_VERSION, utc_now

Language = Literal["zh-CN", "en"]
StageName = Literal[
    "ideas", "overview", "characters", "outline", "chapters", "proofread", "publish"
]
StageStatus = Literal["locked", "ready", "generating", "review", "approved", "failed"]
ChapterStatus = Literal["planned", "drafted", "proofread", "approved"]
ExportFormat = Literal["txt", "pdf", "epub"]


# ---------------------------------------------------------------------------
# Shared primitives
# ---------------------------------------------------------------------------


class QuestionOption(BaseModel):
    """One selectable answer."""

    label: str = Field(description="短选项标签，4-12 个汉字")
    description: str = Field(default="", description="选项含义的简短说明")


class Question(BaseModel):
    """A clarification question rendered as a card in the UI."""

    id: str = Field(default="", description="问题 id，留空由后端生成")
    header: str = Field(
        default="需求", max_length=12, description="不超过 12 字的短标签"
    )
    question: str = Field(description="完整、具体的提问，以问号结尾")
    options: list[QuestionOption] = Field(
        default_factory=list,
        max_length=4,
        description="2-4 个互斥选项；纯开放式问题可留空",
    )
    multiple: bool = Field(default=False, description="是否允许多选")
    context: str = Field(default="", description="回答前需要用户看到的背景或草案摘录")


class StoryBrief(BaseModel):
    """The compact, user-approved requirement set for the novel."""

    title: str = Field(default="", description="书名；未定时可留空")
    premise: str = Field(default="", description="一句话到一段话的核心故事构想")
    genres: list[str] = Field(
        default_factory=list, description="题材/类型标签，如悬疑、奇幻"
    )
    themes: list[str] = Field(
        default_factory=list, description="主题，如记忆、亲情、权力"
    )
    setting: str = Field(default="", description="世界背景、地点与社会环境")
    time_period: str = Field(default="", description="时代背景")
    tone: str = Field(default="", description="整体基调，如冷峻克制、温暖诙谐")
    pov: str = Field(default="", description="叙述视角，如第一人称、第三人称限知")
    tense: str = Field(default="", description="叙述时态，中文通常为过去/现在")
    audience: str = Field(default="", description="目标读者")
    target_words: int = Field(
        default=30000, ge=1000, le=2_000_000, description="全书目标字数"
    )
    chapter_count: int = Field(default=12, ge=3, le=200, description="计划章节数")
    must_include: list[str] = Field(default_factory=list, description="必须包含的元素")
    avoid: list[str] = Field(default_factory=list, description="明确避免的元素")
    extra_notes: str = Field(default="", description="其他约定")

    def missing_required(self) -> list[str]:
        """Return human-readable missing/weak required fields."""
        missing: list[str] = []
        checks = {
            "premise": self.premise.strip(),
            "genres": self.genres,
            "setting": self.setting.strip(),
            "tone": self.tone.strip(),
            "pov": self.pov.strip(),
            "audience": self.audience.strip(),
        }
        labels = {
            "premise": "核心构想",
            "genres": "题材",
            "setting": "世界/地点",
            "tone": "基调",
            "pov": "叙述视角",
            "audience": "目标读者",
        }
        for key, value in checks.items():
            if not value:
                missing.append(labels[key])
        if self.target_words < 1000:
            missing.append("目标字数")
        if self.chapter_count < 3:
            missing.append("章节数")
        return missing

    @property
    def is_complete(self) -> bool:
        return not self.missing_required()


GuidanceLine = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)
]


class NegativeList(BaseModel):
    """Optional project-level prohibitions for prose. Empty means unused."""

    words: list[GuidanceLine] = Field(
        default_factory=list,
        max_length=120,
        description="禁止出现的词或固定说法，生成后会做字面检查",
    )
    phrases: list[GuidanceLine] = Field(
        default_factory=list,
        max_length=120,
        description="禁止出现的短语、句式或陈词滥调",
    )
    styles: list[GuidanceLine] = Field(
        default_factory=list,
        max_length=60,
        description="禁止的写法、叙述习惯或风格倾向，用自然语言描述",
    )
    notes: str = Field(
        default="",
        max_length=2000,
        description="负向清单的补充说明或例外",
    )


class ReferenceSample(BaseModel):
    """A user-provided scene sample used as a craft reference."""

    id: str = Field(default="", description="样本 id，留空由后端生成")
    scenario: str = Field(
        default="", max_length=80, description="适用场景，如“雨中告别”“双人对峙”"
    )
    text: str = Field(
        default="", max_length=8000, description="参考段落或场景样本原文"
    )
    notes: str = Field(
        default="", max_length=800, description="希望借鉴的具体手法，如节奏、视角、留白"
    )
    created_at: str = Field(default_factory=utc_now)


class WritingGuidance(BaseModel):
    """Optional per-project writing constraints and reference samples."""

    negative: NegativeList = Field(default_factory=NegativeList)
    reference_samples: list[ReferenceSample] = Field(
        default_factory=list, max_length=12
    )
    updated_at: str = ""
    revision: int = 0

    @property
    def negative_count(self) -> int:
        return (
            len(self.negative.words)
            + len(self.negative.phrases)
            + len(self.negative.styles)
        )

    @property
    def sample_count(self) -> int:
        return len(self.reference_samples)

    @property
    def is_empty(self) -> bool:
        return (
            self.negative_count == 0
            and not self.negative.notes.strip()
            and not self.reference_samples
        )


class IntakeOutput(BaseModel):
    """Structured result of one intake chat turn."""

    message: str = Field(description="给用户看的自然语言回复，2-5 句，不要罗列内部推理")
    questions: list[Question] = Field(
        default_factory=list,
        max_length=4,
        description="本轮需要用户回答的问题；没有问题时为空",
    )
    brief: StoryBrief = Field(description="根据现有信息更新后的完整需求卡")
    ready_to_confirm: bool = Field(
        default=False,
        description="信息是否已足够完整，可以请用户确认需求并进入梗概阶段",
    )


class WritingStyle(BaseModel):
    """A usable style guide, not vague adjectives."""

    voice: str = Field(description="叙述声音与距离")
    sentence_rhythm: str = Field(description="句长、节奏与段落呼吸")
    dialogue_style: str = Field(description="对白风格、潜台词与口语程度")
    imagery: str = Field(description="意象系统与感官偏好")
    pacing: str = Field(description="场景推进与留白方式")
    banned_devices: list[str] = Field(
        default_factory=list, description="需要避免的陈词滥调或写法"
    )
    sample_paragraph: str = Field(default="", description="150-250 字的风格示例")


class StoryOverview(BaseModel):
    """Step 2 artifact."""

    title: str = Field(description="最终书名")
    logline: str = Field(description="一句话故事梗概，包含主角、欲望、阻力与代价")
    synopsis: str = Field(description="800-1600 字故事梗概，按五幕推进，包含结局方向")
    narrative_structure: str = Field(
        description="叙事结构说明：五幕划分、时间线、嵌套/重复结构"
    )
    style: WritingStyle = Field(description="可直接执行的写作风格指南")
    themes: list[str] = Field(default_factory=list, description="主题")
    setting: str = Field(description="故事世界与时代")
    central_conflict: str = Field(description="核心冲突")
    stakes: str = Field(description="失败代价与情感赌注")
    ending_direction: str = Field(description="结局方向，避免含糊")


class Relationship(BaseModel):
    target: str = Field(description="关系对象的姓名")
    nature: str = Field(description="关系性质，如母女、宿敌、搭档")
    tension: str = Field(description="这段关系的张力或未解之事")


class Character(BaseModel):
    """Step 3 artifact, one card."""

    id: str = Field(default="", description="角色 id，留空由后端生成")
    name: str = Field(description="姓名")
    role: str = Field(description="protagonist | antagonist | supporting | minor")
    age: str = Field(default="", description="年龄或年龄段")
    pronouns: str = Field(default="", description="代词/称呼")
    appearance: str = Field(
        default="", description="有辨识度的外貌细节，避免清单式罗列"
    )
    personality: str = Field(default="", description="性格与行为模式")
    background: str = Field(default="", description="前史与处境")
    want: str = Field(default="", description="外部目标")
    need: str = Field(default="", description="内在需求")
    wound: str = Field(default="", description="创伤或核心恐惧")
    arc: str = Field(default="", description="人物弧光")
    voice: str = Field(default="", description="说话方式与口头禅")
    relationships: list[Relationship] = Field(default_factory=list)
    secrets: str = Field(default="", description="秘密与揭示时机")
    notes: str = Field(default="", description="写作注意事项")


class CharacterBundle(BaseModel):
    characters: list[Character] = Field(
        description="4-8 个主要角色，主角与反派必须在内"
    )
    cast_notes: str = Field(default="", description="群像配置与角色功能说明")
    relationship_notes: str = Field(default="", description="关系网络的整体张力")


class ActPlan(BaseModel):
    number: int = Field(ge=1, le=5, description="幕序号 1-5")
    title: str = Field(description="幕标题")
    purpose: str = Field(description="这一幕在结构中的功能")
    summary: str = Field(description="这一幕的剧情推进摘要")
    chapter_numbers: list[int] = Field(
        default_factory=list, description="由后端从章节归属推导"
    )


class ChapterPlan(BaseModel):
    number: int = Field(ge=1, le=200, description="章节序号，从 1 连续递增")
    title: str = Field(description="章节标题")
    act: int = Field(ge=1, le=5, description="所属幕 1-5")
    summary: str = Field(description="本章剧情梗概")
    purpose: str = Field(description="本章的叙事功能")
    beats: list[str] = Field(min_length=2, max_length=8, description="3-6 个场景节拍")
    pov: str = Field(description="视角人物姓名")
    setting: str = Field(description="地点/时间")
    characters: list[str] = Field(default_factory=list, description="出场角色姓名")
    conflict: str = Field(description="本章核心冲突")
    turn: str = Field(description="本章转折或揭示")
    target_words: int = Field(ge=300, le=30000, description="本章目标字数")
    plants: list[str] = Field(default_factory=list, description="本章埋下的伏笔 id")
    payoffs: list[str] = Field(default_factory=list, description="本章回收的伏笔 id")


class ForeshadowingItem(BaseModel):
    id: str = Field(description="伏笔 id，如 fs-001，全书唯一")
    label: str = Field(description="伏笔的简短内容")
    planted_chapter: int = Field(ge=1, description="埋设章节")
    payoff_chapter: int = Field(ge=1, description="回收章节，必须不早于埋设章节")
    status: str = Field(
        default="planned", description="planned | planted | paid_off | abandoned"
    )
    notes: str = Field(default="", description="回收方式与注意事项")


class Storyline(BaseModel):
    id: str = Field(description="线索 id，如 line-main")
    name: str = Field(description="线索名称")
    summary: str = Field(description="线索内容与推进")
    chapter_numbers: list[int] = Field(default_factory=list, description="涉及章节")


class OutlineBundle(BaseModel):
    """Step 4 artifact: five-act chapter plan plus clue matrix."""

    acts: list[ActPlan] = Field(min_length=5, max_length=5, description="恰好五幕")
    chapters: list[ChapterPlan] = Field(min_length=1, max_length=200)
    storylines: list[Storyline] = Field(default_factory=list)
    foreshadowing: list[ForeshadowingItem] = Field(default_factory=list)
    total_target_words: int = Field(ge=1000, description="各章目标字数之和")

    @model_validator(mode="after")
    def _acts_are_numbered(self) -> OutlineBundle:
        acts = sorted(a.number for a in self.acts)
        if acts != [1, 2, 3, 4, 5]:
            raise ValueError("acts 必须恰好包含编号 1-5 的五幕")
        return self


class ChapterOutput(BaseModel):
    """Structured output from the chapter writer."""

    number: int = Field(description="章节序号")
    title: str = Field(description="章节标题")
    text: str = Field(description="完整章节正文，纯小说文本，不含标题和 Markdown 标记")
    summary: str = Field(description="200-350 字本章摘要，供后续章节保持连续性")
    continuity_facts: list[str] = Field(
        default_factory=list,
        max_length=12,
        description="本章确立的客观事实：时间、地点、物件、伤势、承诺等",
    )
    character_states: list[str] = Field(
        default_factory=list,
        max_length=12,
        description="本章结束时主要人物的位置、状态、掌握的信息",
    )
    planted: list[str] = Field(default_factory=list, description="实际埋下的伏笔 id")
    paid_off: list[str] = Field(default_factory=list, description="实际回收的伏笔 id")


class ChapterDraft(ChapterOutput):
    """Persisted chapter, with server-owned metadata."""

    word_count: int = 0
    status: ChapterStatus = "drafted"
    revision: int = 1
    draft_revision: int = 0
    source_signature: str = ""
    ledger_stale: bool = False
    updated_at: str = Field(default_factory=utc_now)
    warnings: list[str] = Field(default_factory=list)


class ProofreadIssue(BaseModel):
    id: str = Field(default="", description="问题 id，留空由后端生成")
    category: str = Field(
        default="prose",
        description="continuity | logic | character | prose | pacing | style",
    )
    severity: str = Field(default="medium", description="low | medium | high")
    location: str = Field(default="", description="段落/引文定位")
    description: str = Field(description="问题描述")
    suggestion: str = Field(default="", description="修改建议")


class AuditIssue(ProofreadIssue):
    chapter_number: int = Field(default=0, description="涉及章节；全局问题为 0")


class ConsistencyAudit(BaseModel):
    summary: str = Field(description="全书一致性总体判断")
    issues: list[AuditIssue] = Field(default_factory=list, max_length=30)


class ProofreadOutput(BaseModel):
    """Structured output from the line editor."""

    revised_text: str = Field(description="修订后的完整章节正文")
    issues: list[ProofreadIssue] = Field(default_factory=list, max_length=20)
    change_summary: str = Field(description="主要修改及原因，3-6 条，分隔清楚")


class ProofreadResult(BaseModel):
    chapter_number: int
    revised_text: str
    issues: list[ProofreadIssue] = Field(default_factory=list)
    change_summary: str = ""
    accepted: bool = False
    revision: int = 1
    created_at: str = Field(default_factory=utc_now)


# ---------------------------------------------------------------------------
# Persisted state
# ---------------------------------------------------------------------------


class StageState(BaseModel):
    name: StageName
    status: StageStatus = "locked"
    revision: int = 0
    source_signature: str = ""
    updated_at: str = Field(default_factory=utc_now)
    approved_at: str = ""
    error: str = ""


class ChapterMeta(BaseModel):
    number: int
    title: str
    status: ChapterStatus = "drafted"
    word_count: int = 0
    revision: int = 1
    updated_at: str = Field(default_factory=utc_now)
    proofread_accepted: bool = False


class ExportRecord(BaseModel):
    format: ExportFormat
    filename: str
    size_bytes: int
    created_at: str = Field(default_factory=utc_now)


class ProjectState(BaseModel):
    """``state.json`` — canonical status; prose lives in its own files."""

    schema_version: int = SCHEMA_VERSION
    id: str
    title: str = "未命名长篇"
    language: Language = "zh-CN"
    stage: StageName = "ideas"
    stages: dict[str, StageState] = Field(default_factory=dict)
    brief: StoryBrief = Field(default_factory=StoryBrief)
    guidance_revision: int = 0
    negative_count: int = 0
    reference_sample_count: int = 0
    overview_title: str = ""
    logline: str = ""
    character_count: int = 0
    planned_chapters: int = 0
    written_chapters: int = 0
    approved_chapters: int = 0
    word_count: int = 0
    chapter_index: list[ChapterMeta] = Field(default_factory=list)
    open_issues: int = 0
    exports: list[ExportRecord] = Field(default_factory=list)
    chat_summary: str = ""
    last_error: str = ""
    brief_revision: int = 0
    revision: int = 0
    created_at: str = Field(default_factory=utc_now)
    updated_at: str = Field(default_factory=utc_now)

    def touch(self) -> None:
        self.updated_at = utc_now()
        self.revision += 1

    def stage_state(self, stage: str) -> StageState | None:
        return self.stages.get(stage)

    def is_complete(self) -> bool:
        stage = self.stages.get("publish")
        return bool(stage and stage.status == "approved")


class ProjectSummary(BaseModel):
    id: str
    title: str
    language: Language
    stage: StageName
    stage_label: str
    updated_at: str
    word_count: int
    planned_chapters: int
    written_chapters: int
    complete: bool


# ---------------------------------------------------------------------------
# Chat and job records
# ---------------------------------------------------------------------------


class ChatMessage(BaseModel):
    id: str = ""
    role: Literal["user", "assistant", "system"]
    content: str
    created_at: str = Field(default_factory=utc_now)
    questions: list[Question] = Field(default_factory=list)
    job_id: str = ""
    kind: str = "chat"


class JobRecord(BaseModel):
    id: str
    session_id: str
    kind: str
    title: str
    status: Literal[
        "queued", "running", "succeeded", "failed", "cancelled", "interrupted"
    ] = "queued"
    progress: int = 0
    message: str = ""
    error: str = ""
    created_at: str = Field(default_factory=utc_now)
    started_at: str = ""
    finished_at: str = ""
    result: dict = Field(default_factory=dict)


class TokenUsage(BaseModel):
    """Token counts reported by a runtime for one model call.

    ``input_tokens`` includes both cache hits and cache misses, following the
    provider's prompt-token accounting. Demo mode fills the same shape with
    character-based estimates and sets ``estimated``.
    """

    input_tokens: int = 0
    output_tokens: int = 0
    cache_hit_tokens: int = 0
    cache_miss_tokens: int = 0
    estimated: bool = False
    model: str = ""


class UsageRecord(BaseModel):
    """One persisted model call in a project's usage ledger."""

    id: str
    session_id: str
    job_id: str = ""
    stage: str = ""
    purpose: str = ""
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cache_hit_tokens: int = 0
    cache_miss_tokens: int = 0
    duration_ms: int = 0
    estimated: bool = False
    created_at: str = Field(default_factory=utc_now)

    @computed_field
    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    @computed_field
    @property
    def cache_hit_rate(self) -> float:
        if self.input_tokens <= 0:
            return 0.0
        return round(self.cache_hit_tokens / self.input_tokens, 4)


class UsageStageSummary(BaseModel):
    """Accumulated usage for one stage of one book."""

    stage: str
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_hit_tokens: int = 0
    cache_miss_tokens: int = 0
    duration_ms: int = 0
    estimated_calls: int = 0

    @computed_field
    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    @computed_field
    @property
    def cache_hit_rate(self) -> float:
        if self.input_tokens <= 0:
            return 0.0
        return round(self.cache_hit_tokens / self.input_tokens, 4)


class UsageSummary(BaseModel):
    """Accumulated usage for one book across every model call."""

    session_id: str
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_hit_tokens: int = 0
    cache_miss_tokens: int = 0
    duration_ms: int = 0
    estimated_calls: int = 0
    model: str = ""
    updated_at: str = ""
    by_stage: list[UsageStageSummary] = Field(default_factory=list)

    @computed_field
    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    @computed_field
    @property
    def cache_hit_rate(self) -> float:
        if self.input_tokens <= 0:
            return 0.0
        return round(self.cache_hit_tokens / self.input_tokens, 4)


class UsageReport(BaseModel):
    """Summary plus the newest calls, as shown in the token ledger."""

    summary: UsageSummary
    calls: list[UsageRecord] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_LATIN_WORD_RE = re.compile(r"[A-Za-z0-9]+(?:['\-][A-Za-z0-9]+)*")
_MARKDOWN_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s", re.MULTILINE)
_CODE_FENCE_RE = re.compile(r"```")


def count_words(text: str, language: str = "zh-CN") -> int:
    """Count Chinese characters plus Latin words; robust for mixed prose."""
    if not text:
        return 0
    cjk = len(_CJK_RE.findall(text))
    latin = len(_LATIN_WORD_RE.findall(text))
    if language == "en":
        # For English projects the meaningful unit is the word.
        return latin
    return cjk + latin


def normalize_prose(text: str) -> str:
    """Strip wrappers a model sometimes adds around chapter prose."""
    value = text.strip()
    if value.startswith("```"):
        lines = value.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        value = "\n".join(lines).strip()
    # Drop a leading markdown heading such as "# 第一章 雾港".
    lines = value.splitlines()
    while lines and not lines[0].strip():
        lines.pop(0)
    if lines and _MARKDOWN_HEADING_RE.match(lines[0]):
        lines.pop(0)
    return "\n".join(lines).strip()


def prose_problems(text: str) -> list[str]:
    """Cheap format checks applied to generated or edited prose."""
    problems: list[str] = []
    if _CODE_FENCE_RE.search(text):
        problems.append("正文包含 Markdown 代码围栏")
    if _MARKDOWN_HEADING_RE.search(text):
        problems.append("正文包含 Markdown 标题，应只保留小说段落")
    if len(text.strip()) < 50:
        problems.append("正文过短")
    return problems
