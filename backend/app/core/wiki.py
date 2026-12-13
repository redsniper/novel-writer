"""llm-wiki-style projection and audit for novel projects.

The JSON artifacts are canonical. These pages are a linked, human-readable
view of the same facts, regenerated atomically whenever an artifact changes.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path

import yaml

from .schemas import (
    ChapterDraft,
    CharacterBundle,
    OutlineBundle,
    ProjectState,
    StoryOverview,
    WritingGuidance,
)
from .store import SessionStore

WIKI_ALLOWED_TAGS = {
    "stage",
    "character",
    "world",
    "outline",
    "chapter",
    "export",
    "canon",
}

WIKILINK_RE = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]+)?(?:\|[^\]]+)?\]\]")
FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---\n", re.DOTALL)


def _safe_page_name(value: str, fallback: str) -> str:
    value = (value or "").strip()
    cleaned = re.sub(r"[^A-Za-z0-9\-_]", "-", value)
    cleaned = re.sub(r"-{2,}", "-", cleaned).strip("-")
    return cleaned[:60] or fallback


def _one_line(text: str, limit: int = 80) -> str:
    value = re.sub(r"\s+", " ", (text or "").strip())
    return value[:limit] + ("…" if len(value) > limit else "")


def _yaml_scalar(value: str) -> str:
    """Render a user/title string safely for a YAML frontmatter line."""
    dumped = yaml.safe_dump(str(value), allow_unicode=True, width=1000).strip()
    dumped = dumped.removesuffix("\n...")
    return dumped.rstrip(".") if dumped.endswith("...") else dumped


class WikiWriter:
    """Write wiki pages and audit their integrity."""

    def __init__(self, store: SessionStore) -> None:
        self.store = store

    # -- initialization ---------------------------------------------------
    def initialize(self, state: ProjectState, seed: str) -> None:
        self.store.write_text(state.id, "SCHEMA.md", self._schema_md())
        self.store.write_text(
            state.id, "raw/brief-seed.md", f"# 初始构想\n\n{seed.strip()}\n"
        )
        self._write_index(state)
        log = (
            "# 创作日志\n\n"
            "> 追加式记录。格式：`## [YYYY-MM-DDTHH:MM:SSZ] action | subject`。\n\n"
            f"## [{state.created_at}] create | 项目初始化\n"
            f"- 项目：{state.title}\n"
            f"- 语言：{state.language}\n"
            f"- 初始构想：{_one_line(seed, 160)}\n"
        )
        self.store.write_text(state.id, "log.md", log)

    def _schema_md(self) -> str:
        return """# 小说项目 Wiki Schema

## Domain
单部小说的创作知识库：需求、故事梗概、人物、章纲、正文、伏笔状态、可选写作约束与出版记录。

## Conventions
- 文件名为小写 ASCII 与连字符；章节页使用 `ch-001.md`。
- 每个 wiki 页面必须有 YAML frontmatter。
- 页面之间使用 `[[path/to/page]]` 双链，至少两条出链。
- 修改页面时更新时间戳；wiki 由应用从 JSON artifact 原子重建，不作为手工编辑入口。
- 每次生成、编辑、确认、校对、导出都追加到 `log.md`。
- 定义性事实以 `artifacts/` 与 `chapters/` 下的 JSON 为准，wiki 是派生视图。

## Frontmatter
```yaml
---
title: 页面标题
created: YYYY-MM-DDTHH:MM:SSZ
updated: YYYY-MM-DDTHH:MM:SSZ
type: overview | character | outline | chapter | guidance
tags: [stage, canon]
sources: [artifacts/overview.json]
---
```

## Tag Taxonomy
- stage：阶段文档
- character：人物
- world：世界设定
- outline：章纲与线索
- chapter：正文
- export：出版产物
- canon：已确认的正典事实

## Page Thresholds
- 每个主要人物一页；龙套合并进章纲，不单独建页。
- 章节页在正文落盘后创建；只有计划、没有正文的章节不建页。
- 页面超过 200 行时拆分；当前章节正文以 JSON 为准，wiki 仅摘要。

## Update Policy
- 新事实与旧事实冲突时，以用户最新确认的版本为准，并在 log 中记录来源。
- 伏笔状态以 `artifacts/outline.json` 的矩阵为准；正文页只引用 id。
"""

    # -- page writers -----------------------------------------------------
    def sync_overview(self, state: ProjectState, overview: StoryOverview) -> None:
        style = overview.style
        lines = [
            "---",
            f"title: {_yaml_scalar(overview.title)}",
            f"created: {state.created_at}",
            f"updated: {state.updated_at}",
            "type: overview",
            "tags: [stage, canon]",
            "sources: [artifacts/overview.json]",
            "---",
            "",
            f"# {overview.title}",
            "",
            f"> {overview.logline}",
            "",
            "## 故事梗概",
            "",
            overview.synopsis.strip(),
            "",
            "## 叙事结构",
            "",
            overview.narrative_structure.strip(),
            "",
            "## 主题",
            "",
            "、".join(overview.themes) or "未定",
            "",
            "## 世界与冲突",
            "",
            f"- **世界**：{overview.setting}",
            f"- **核心冲突**：{overview.central_conflict}",
            f"- **赌注**：{overview.stakes}",
            f"- **结局方向**：{overview.ending_direction}",
            "",
            "## 写作风格",
            "",
            f"- **叙述声音**：{style.voice}",
            f"- **句式节奏**：{style.sentence_rhythm}",
            f"- **对白**：{style.dialogue_style}",
            f"- **意象**：{style.imagery}",
            f"- **推进与留白**：{style.pacing}",
            f"- **避免**：{'；'.join(style.banned_devices) or '无'}",
            "",
        ]
        if style.sample_paragraph:
            lines += ["### 风格示例", "", style.sample_paragraph.strip(), ""]
        lines += [
            "## 关联",
            "",
            "- [[characters/index|人物总览]]",
            "- [[outline|章纲与伏笔]]",
            "",
        ]
        self.store.write_text(state.id, "wiki/overview.md", "\n".join(lines))
        self._write_index(state)

    def sync_characters(self, state: ProjectState, bundle: CharacterBundle) -> None:
        expected: set[Path] = set()
        for idx, character in enumerate(bundle.characters, start=1):
            page = f"characters/{_safe_page_name(character.id or f'char-{idx:03d}', f'char-{idx:03d}')}"
            expected.add(self.store._path(state.id, "wiki", f"{page}.md"))
            rels = (
                "\n".join(
                    f"- **{r.target}**：{r.nature}；{r.tension}"
                    for r in character.relationships
                )
                or "暂无"
            )
            lines = [
                "---",
                f"title: {_yaml_scalar(character.name)}",
                f"created: {state.created_at}",
                f"updated: {state.updated_at}",
                "type: character",
                "tags: [character, canon]",
                "sources: [artifacts/characters.json]",
                "---",
                "",
                f"# {character.name}",
                "",
                f"- **角色功能**：{character.role}",
                f"- **年龄**：{character.age or '未定'}",
                f"- **外貌**：{character.appearance or '未定'}",
                f"- **性格**：{character.personality or '未定'}",
                f"- **前史**：{character.background or '未定'}",
                f"- **外部目标**：{character.want or '未定'}",
                f"- **内在需求**：{character.need or '未定'}",
                f"- **创伤**：{character.wound or '未定'}",
                f"- **弧光**：{character.arc or '未定'}",
                f"- **说话方式**：{character.voice or '未定'}",
                f"- **秘密**：{character.secrets or '无'}",
                "",
                "## 关系",
                "",
                rels,
                "",
                "## 关联",
                "",
                "- [[overview|故事梗概]]",
                "- [[characters/index|人物总览]]",
                "- [[outline|章纲与伏笔]]",
                "",
            ]
            self.store.write_text(state.id, f"wiki/{page}.md", "\n".join(lines))
        self._prune(state.id, "wiki/characters", expected)
        self._write_characters_index(state, bundle)
        self._write_index(state)

    def _write_characters_index(
        self, state: ProjectState, bundle: CharacterBundle | None
    ) -> None:
        lines = [
            "---",
            "title: 人物总览",
            f"created: {state.created_at}",
            f"updated: {state.updated_at}",
            "type: overview",
            "tags: [character]",
            "sources: [artifacts/characters.json]",
            "---",
            "",
            "# 人物总览",
            "",
            "- [[overview|故事梗概]]",
            "- [[outline|章纲与伏笔]]",
            "",
        ]
        if bundle:
            if bundle.cast_notes:
                lines += [bundle.cast_notes, ""]
            for character in bundle.characters:
                char_id = _safe_page_name(character.id, "char")
                lines.append(
                    f"- [[characters/{char_id}|{character.name}]] — {_one_line(character.personality)}"
                )
        else:
            lines.append("尚未生成人物卡。")
        lines.append("")
        self.store.write_text(state.id, "wiki/characters/index.md", "\n".join(lines))

    def sync_outline(self, state: ProjectState, outline: OutlineBundle) -> None:
        lines = [
            "---",
            "title: 章纲与伏笔",
            f"created: {state.created_at}",
            f"updated: {state.updated_at}",
            "type: outline",
            "tags: [outline, canon]",
            "sources: [artifacts/outline.json]",
            "---",
            "",
            "# 章纲与伏笔",
            "",
            "- [[overview|故事梗概]]",
            "- [[characters/index|人物总览]]",
            "",
        ]
        for act in sorted(outline.acts, key=lambda a: a.number):
            lines += [
                f"## 第{act.number}幕 · {act.title}",
                "",
                f"*{act.purpose}*",
                "",
                act.summary,
                "",
            ]
            for chapter in [c for c in outline.chapters if c.act == act.number]:
                page_exists = self.store._path(
                    state.id, "wiki", f"chapters/ch-{chapter.number:03d}.md"
                ).is_file()
                title = (
                    f"[[chapters/ch-{chapter.number:03d}|第{chapter.number}章 {chapter.title}]]"
                    if page_exists
                    else f"第{chapter.number}章 {chapter.title}（待写）"
                )
                lines += [
                    f"### {title}",
                    "",
                    f"- **功能**：{chapter.purpose}",
                    f"- **视角**：{chapter.pov} · **地点**：{chapter.setting}",
                    f"- **冲突**：{chapter.conflict}",
                    f"- **转折**：{chapter.turn}",
                    f"- **目标字数**：{chapter.target_words}",
                ]
                if chapter.plants:
                    lines.append(f"- **埋设伏笔**：{', '.join(chapter.plants)}")
                if chapter.payoffs:
                    lines.append(f"- **回收伏笔**：{', '.join(chapter.payoffs)}")
                lines += ["", chapter.summary, ""]
                if chapter.beats:
                    lines += (
                        ["**场景节拍**", ""]
                        + [f"{i}. {b}" for i, b in enumerate(chapter.beats, 1)]
                        + [""]
                    )
        lines += ["## 故事线", ""]
        for storyline in outline.storylines:
            lines += [
                f"### {storyline.name}",
                "",
                storyline.summary,
                "",
                "涉及章节："
                + ("、".join(map(str, storyline.chapter_numbers)) or "未标注"),
                "",
            ]
        lines += [
            "## 伏笔矩阵",
            "",
            "| id | 内容 | 埋设 | 回收 | 状态 |",
            "|----|------|------|------|------|",
        ]
        for item in outline.foreshadowing:
            lines.append(
                f"| `{item.id}` | {item.label} | {item.planted_chapter} | "
                f"{item.payoff_chapter} | {item.status} |"
            )
        lines.append("")
        self.store.write_text(state.id, "wiki/outline.md", "\n".join(lines))
        self._write_index(state)

    def sync_guidance(self, state: ProjectState, guidance: WritingGuidance) -> None:
        """Project the optional negative list and reference samples."""
        page = self.store._path(state.id, "wiki", "guidance.md")
        if guidance.is_empty:
            if page.is_file():
                try:
                    page.unlink()
                except OSError:
                    pass
            self._write_index(state)
            return
        negative = guidance.negative
        lines = [
            "---",
            "title: 写作约束",
            f"created: {state.created_at}",
            f"updated: {state.updated_at}",
            "type: guidance",
            "tags: [stage, canon]",
            "sources: [artifacts/guidance.json]",
            "---",
            "",
            "# 写作约束",
            "",
            "> 可选的项目级约束。留空即不生效；本书正文与校对会读取这些条目。",
            "",
            "## 负向清单",
            "",
        ]
        if negative.words:
            lines += ["### 禁用词", ""] + [f"- {item}" for item in negative.words] + [""]
        if negative.phrases:
            lines += (
                ["### 禁用短语/句式", ""]
                + [f"- {item}" for item in negative.phrases]
                + [""]
            )
        if negative.styles:
            lines += (
                ["### 禁止的写法与风格", ""]
                + [f"- {item}" for item in negative.styles]
                + [""]
            )
        if negative.notes:
            lines += ["### 补充说明", "", negative.notes.strip(), ""]
        if not guidance.negative_count and not negative.notes:
            lines += ["尚未设置负向清单。", ""]
        lines += ["## 场景参考样本", ""]
        if not guidance.reference_samples:
            lines += ["尚未添加参考样本。", ""]
        for sample in guidance.reference_samples:
            lines += [f"### {sample.scenario}", ""]
            if sample.notes:
                lines += [f"> 希望借鉴：{sample.notes}", ""]
            lines += [sample.text.strip(), ""]
        lines += [
            "## 关联",
            "",
            "- [[index|项目索引]]",
            "- [[log|创作日志]]",
            "",
        ]
        self.store.write_text(state.id, "wiki/guidance.md", "\n".join(lines))
        self._write_index(state)

    def sync_chapter(
        self, state: ProjectState, chapter: ChapterDraft, outline: OutlineBundle | None
    ) -> None:
        lines = [
            "---",
            f"title: {_yaml_scalar(chapter.title)}",
            f"created: {state.created_at}",
            f"updated: {chapter.updated_at}",
            "type: chapter",
            "tags: [chapter, canon]",
            f"sources: [chapters/ch-{chapter.number:03d}.json]",
            "---",
            "",
            f"# 第{chapter.number}章 {chapter.title}",
            "",
            f"> 字数：{chapter.word_count} · 状态：{chapter.status} · 修订：{chapter.revision}",
            "",
            chapter.text.strip(),
            "",
            "## 本章记忆",
            "",
            chapter.summary.strip(),
            "",
        ]
        if chapter.continuity_facts:
            lines += (
                ["### 连续性事实", ""]
                + [f"- {fact}" for fact in chapter.continuity_facts]
                + [""]
            )
        if chapter.character_states:
            lines += (
                ["### 人物状态", ""]
                + [f"- {item}" for item in chapter.character_states]
                + [""]
            )
        if chapter.planted or chapter.paid_off:
            lines += [
                "### 伏笔",
                "",
                f"- 埋设：{', '.join(chapter.planted) or '无'}",
                f"- 回收：{', '.join(chapter.paid_off) or '无'}",
                "",
            ]
        lines += [
            "## 关联",
            "",
            "- [[outline|章纲与伏笔]]",
            "- [[overview|故事梗概]]",
            "",
        ]
        if chapter.number > 1:
            lines.append(f"- [[chapters/ch-{chapter.number - 1:03d}|上一章]]")
        lines.append("")
        self.store.write_text(
            state.id, f"wiki/chapters/ch-{chapter.number:03d}.md", "\n".join(lines)
        )
        # Chapter pages are created after prose exists; refresh the outline page
        # so its links point to the new page.
        if outline:
            self.sync_outline(state, outline)
        self._write_index(state)

    def sync_all(
        self,
        state: ProjectState,
        overview: StoryOverview | None = None,
        characters: CharacterBundle | None = None,
        outline: OutlineBundle | None = None,
        chapters: Iterable[ChapterDraft] = (),
    ) -> None:
        if overview:
            self.sync_overview(state, overview)
        if characters:
            self.sync_characters(state, characters)
        if outline:
            self.sync_outline(state, outline)
        for chapter in chapters:
            self.sync_chapter(state, chapter, outline)
        self._write_index(state)

    # -- index/log --------------------------------------------------------
    def _index_entries(self, state: ProjectState) -> list[tuple[str, str, str]]:
        entries: list[tuple[str, str, str]] = []
        if self.store._path(state.id, "wiki", "overview.md").is_file():
            entries.append(("故事", "overview", "故事梗概、结构、风格与主题"))
        if self.store._path(state.id, "wiki", "characters/index.md").is_file():
            entries.append(("人物", "characters/index", "人物总览与关系"))
            bundle = self.store.load_characters(state.id)
            if bundle:
                for character in bundle.characters:
                    page = _safe_page_name(character.id, "char")
                    if self.store._path(
                        state.id, "wiki", f"characters/{page}.md"
                    ).is_file():
                        entries.append(
                            (
                                "人物",
                                f"characters/{page}",
                                f"{character.name} · {character.role}",
                            )
                        )
        if self.store._path(state.id, "wiki", "outline.md").is_file():
            entries.append(("结构", "outline", "五幕章纲、故事线与伏笔矩阵"))
        if self.store._path(state.id, "wiki", "guidance.md").is_file():
            entries.append(("设定", "guidance", "负向清单与场景参考样本"))
        for chapter in state.chapter_index:
            path = f"chapters/ch-{chapter.number:03d}"
            if self.store._path(state.id, "wiki", f"{path}.md").is_file():
                entries.append(
                    ("正文", path, f"第{chapter.number}章 · {chapter.word_count} 字")
                )
        return entries

    def _write_index(self, state: ProjectState) -> None:
        entries = self._index_entries(state)
        by_section: dict[str, list[tuple[str, str, str]]] = {}
        for section, path, summary in entries:
            by_section.setdefault(section, []).append((section, path, summary))
        lines = [
            "# 项目索引",
            "",
            "> 内容目录。由应用自动维护，请勿手工编辑。",
            f"> 最后更新：{state.updated_at} | 条目数：{len(entries)}",
            "",
            "## 正典文件",
            "",
            "- `state.json` — 阶段与进度",
            "- `artifacts/overview.json` — 故事梗概",
            "- `artifacts/characters.json` — 人物卡",
            "- `artifacts/outline.json` — 五幕章纲与伏笔",
        ]
        if self.store._path(state.id, "wiki/guidance.md").is_file():
            lines.append("- `artifacts/guidance.json` — 负向清单与参考样本（可选）")
        lines += [
            "- `chapters/ch-*.json` — 章节正文与记忆",
            "",
        ]
        for section in ("故事", "人物", "结构", "设定", "正文"):
            items = by_section.get(section, [])
            if not items:
                continue
            lines += [f"## {section}", ""]
            for _, path, summary in items:
                lines.append(f"- [[{path}]] — {summary}")
            lines.append("")
        lines += ["## 日志", "", "- [[log|创作日志]]", ""]
        self.store.write_text(state.id, "index.md", "\n".join(lines))

    def append_log(
        self,
        state: ProjectState,
        action: str,
        subject: str,
        details: Iterable[str] = (),
    ) -> None:
        current = self.store.read_text(state.id, "log.md", default="# 创作日志\n")
        entry = [f"## [{state.updated_at}] {action} | {subject}"]
        entry += [f"- {detail}" for detail in details]
        entry.append("")
        self.store.write_text(
            state.id, "log.md", current.rstrip() + "\n\n" + "\n".join(entry)
        )

    # -- cleanup/lint -----------------------------------------------------
    def _prune(self, session_id: str, rel_dir: str, expected: set[Path]) -> None:
        base = self.store._path(session_id, rel_dir)
        if not base.is_dir():
            return
        for path in base.glob("*.md"):
            if path not in expected:
                try:
                    path.unlink()
                except OSError:
                    pass

    def lint(self, state: ProjectState) -> list[dict[str, str]]:
        issues: list[dict[str, str]] = []
        wiki_dir = self.store._path(state.id, "wiki")
        pages = sorted(wiki_dir.rglob("*.md")) if wiki_dir.is_dir() else []
        page_targets: set[str] = set()
        for page in pages:
            rel = page.relative_to(wiki_dir).with_suffix("").as_posix()
            page_targets.add(rel)
        index_text = self.store.read_text(state.id, "index.md", default="")
        for page in pages:
            rel = page.relative_to(wiki_dir)
            text = page.read_text(encoding="utf-8")
            match = FRONTMATTER_RE.match(text)
            if not match:
                issues.append(
                    {
                        "severity": "error",
                        "page": str(rel),
                        "message": "缺少 frontmatter",
                    }
                )
                continue
            try:
                data = yaml.safe_load(match.group(1)) or {}
            except yaml.YAMLError as exc:
                issues.append(
                    {
                        "severity": "error",
                        "page": str(rel),
                        "message": f"frontmatter 无法解析: {exc}",
                    }
                )
                continue
            for key in ("title", "created", "updated", "type", "tags"):
                if key not in data:
                    issues.append(
                        {
                            "severity": "error",
                            "page": str(rel),
                            "message": f"frontmatter 缺少 {key}",
                        }
                    )
            tags = data.get("tags") or []
            if isinstance(tags, str):
                tags = [tags]
            for tag in tags:
                if tag not in WIKI_ALLOWED_TAGS:
                    issues.append(
                        {
                            "severity": "warning",
                            "page": str(rel),
                            "message": f"未登记标签 {tag}",
                        }
                    )
            links = WIKILINK_RE.findall(text)
            if len(set(links)) < 2:
                issues.append(
                    {
                        "severity": "warning",
                        "page": str(rel),
                        "message": "出链少于 2 条",
                    }
                )
            for link in links:
                target = link.strip().lstrip("/")
                if target.startswith("../"):
                    issues.append(
                        {
                            "severity": "error",
                            "page": str(rel),
                            "message": f"可疑链接 {link}",
                        }
                    )
                    continue
                base_target = target.removesuffix(".md")
                if base_target in {"log", "SCHEMA", "index"}:
                    continue
                if base_target in page_targets:
                    continue
                # Obsidian allows basename resolution; accept a unique basename.
                if any(Path(t).name == Path(base_target).name for t in page_targets):
                    continue
                issues.append(
                    {
                        "severity": "error",
                        "page": str(rel),
                        "message": f"断链 [[{link}]]",
                    }
                )
            page_path = rel.with_suffix("").as_posix()
            if f"[[{page_path}]]" not in index_text and page_path != "characters/index":
                issues.append(
                    {
                        "severity": "warning",
                        "page": str(rel),
                        "message": "未出现在 index.md",
                    }
                )
        return issues
