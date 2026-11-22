"""Book rendering for TXT, PDF and EPUB 3.

The manuscript is assembled from approved chapter drafts only. Filenames are
sanitized and exports are recorded in project state.
"""

from __future__ import annotations

import html
import os
import re
import uuid
import zipfile
from collections.abc import Iterable
from datetime import UTC
from pathlib import Path

from .schemas import ChapterDraft, ExportRecord, ProjectState, StoryOverview
from .store import SessionStore

AUTHOR = "Novel Writer"


def _slugify(title: str, limit: int = 48) -> str:
    value = (title or "novel").strip()
    value = re.sub(r"[\\/:*?\"<>|\x00-\x1f]", "", value)
    value = re.sub(r"\s+", "-", value)
    value = re.sub(r"-{2,}", "-", value).strip(".-")
    return value[:limit] or "novel"


def export_filename(state: ProjectState, fmt: str) -> str:
    return f"{_slugify(state.title)}.{fmt}"


def _paragraphs(text: str) -> list[str]:
    chunks = re.split(r"\n\s*\n", (text or "").strip())
    return [chunk.strip() for chunk in chunks if chunk.strip()]


def _chapter_heading(chapter: ChapterDraft, language: str) -> str:
    if language == "en":
        return f"Chapter {chapter.number} · {chapter.title}"
    return f"第{chapter.number}章　{chapter.title}"


def _book_title(state: ProjectState, overview: StoryOverview | None) -> str:
    return (
        overview.title if overview and overview.title else state.title
    ).strip() or "未命名长篇"


# ---------------------------------------------------------------------------
# TXT
# ---------------------------------------------------------------------------


def render_txt(
    state: ProjectState, overview: StoryOverview | None, chapters: list[ChapterDraft]
) -> str:
    title = _book_title(state, overview)
    lines = [title, "", AUTHOR, ""]
    if overview and overview.logline:
        lines += ["内容简介", "", overview.logline, ""]
    for chapter in chapters:
        lines += ["", _chapter_heading(chapter, state.language), ""]
        for paragraph in _paragraphs(chapter.text):
            if re.fullmatch(r"[*＊·•\-—\s]{3,}", paragraph):
                lines += ["", "* * *", ""]
            else:
                lines += [paragraph, ""]
    return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------


def render_pdf(
    path: Path,
    state: ProjectState,
    overview: StoryOverview | None,
    chapters: list[ChapterDraft],
) -> None:
    from xml.sax.saxutils import escape

    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
    from reportlab.lib.pagesizes import A5
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.platypus import (
        PageBreak,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
    )

    chinese = state.language == "zh-CN"
    font_name = "STSong-Light" if chinese else "Times-Roman"
    if chinese:
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    title = _book_title(state, overview)
    page_width, page_height = A5
    margin_x = 18 * mm
    margin_y = 18 * mm

    body = ParagraphStyle(
        "Body",
        fontName=font_name,
        fontSize=10.5,
        leading=17,
        alignment=TA_JUSTIFY,
        firstLineIndent=21 if chinese else 0,
        spaceAfter=5,
        wordWrap="CJK" if chinese else None,
    )
    scene = ParagraphStyle(
        "Scene",
        parent=body,
        alignment=TA_CENTER,
        firstLineIndent=0,
        textColor=colors.HexColor("#655f57"),
    )
    book_title = ParagraphStyle(
        "BookTitle",
        fontName=font_name,
        fontSize=24,
        leading=34,
        alignment=TA_CENTER,
        spaceAfter=18,
        textColor=colors.HexColor("#1c1a17"),
    )
    subtitle = ParagraphStyle(
        "Subtitle",
        fontName=font_name,
        fontSize=11,
        leading=19,
        alignment=TA_CENTER,
        textColor=colors.HexColor("#6c6258"),
        spaceAfter=8,
    )
    chapter_title = ParagraphStyle(
        "ChapterTitle",
        fontName=font_name,
        fontSize=16,
        leading=24,
        alignment=TA_LEFT,
        spaceBefore=6,
        spaceAfter=15,
        textColor=colors.HexColor("#1c1a17"),
    )
    toc_style = ParagraphStyle(
        "Toc", fontName=font_name, fontSize=10, leading=17, alignment=TA_LEFT
    )

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont(font_name, 8)
        canvas.setFillColor(colors.HexColor("#8a8178"))
        canvas.drawCentredString(page_width / 2, 10 * mm, str(doc.page))
        if doc.page > 1:
            canvas.drawString(margin_x, page_height - 11 * mm, title[:36])
        canvas.restoreState()

    story: list = [Spacer(1, 35 * mm), Paragraph(escape(title), book_title)]
    if overview and overview.logline:
        story += [Paragraph(escape(overview.logline), subtitle)]
    story += [Spacer(1, 8 * mm), Paragraph(AUTHOR, subtitle), PageBreak()]

    # A compact table of contents without page numbers (page numbers would
    # require a second layout pass; chapter order is the useful information).
    story += [Paragraph("目录" if chinese else "Contents", chapter_title)]
    for chapter in chapters:
        story.append(
            Paragraph(escape(_chapter_heading(chapter, state.language)), toc_style)
        )
    story.append(PageBreak())

    for idx, chapter in enumerate(chapters):
        if idx:
            story.append(PageBreak())
        story.append(
            Paragraph(escape(_chapter_heading(chapter, state.language)), chapter_title)
        )
        for paragraph in _paragraphs(chapter.text):
            if re.fullmatch(r"[*＊·•\-—\s]{3,}", paragraph):
                story.append(Paragraph("* * *", scene))
            else:
                story.append(Paragraph(escape(paragraph).replace("\n", "<br/>"), body))

    doc = SimpleDocTemplate(
        str(path),
        pagesize=A5,
        leftMargin=margin_x,
        rightMargin=margin_x,
        topMargin=margin_y,
        bottomMargin=margin_y,
        title=title,
        author=AUTHOR,
        subject=(overview.logline if overview else ""),
        creator="Novel Writer",
        lang="zh-CN" if chinese else "en",
    )
    doc.build(story, onFirstPage=footer, onLaterPages=footer)


# ---------------------------------------------------------------------------
# EPUB 3
# ---------------------------------------------------------------------------


def _xhtml_page(title: str, body: str, lang: str) -> str:
    return f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="{lang}" lang="{lang}">
<head>
  <meta charset="utf-8"/>
  <title>{html.escape(title)}</title>
  <link rel="stylesheet" type="text/css" href="style.css"/>
</head>
<body>
{body}
</body>
</html>
"""


def _epub_paragraphs(text: str) -> str:
    parts: list[str] = []
    for paragraph in _paragraphs(text):
        if re.fullmatch(r"[*＊·•\-—\s]{3,}", paragraph):
            parts.append('<p class="scene">* * *</p>')
        else:
            parts.append(f"<p>{html.escape(paragraph).replace(chr(10), '<br/>')}</p>")
    return "\n".join(parts)


def render_epub(
    path: Path,
    state: ProjectState,
    overview: StoryOverview | None,
    chapters: list[ChapterDraft],
) -> None:
    title = _book_title(state, overview)
    lang = state.language
    from datetime import datetime

    book_id = f"urn:uuid:{uuid.uuid4()}"
    modified = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    nav_items = "\n".join(
        f'<li><a href="chapter-{c.number:03d}.xhtml">{html.escape(_chapter_heading(c, lang))}</a></li>'
        for c in chapters
    )
    title_body = f"""<section class="title-page">
  <h1>{html.escape(title)}</h1>
  <p class="author">{html.escape(AUTHOR)}</p>
  <p class="logline">{html.escape(overview.logline if overview else "")}</p>
</section>"""
    chapter_files: list[tuple[str, str]] = []
    for chapter in chapters:
        body = (
            f'<section class="chapter">\n'
            f"<h2>{html.escape(_chapter_heading(chapter, lang))}</h2>\n"
            f"{_epub_paragraphs(chapter.text)}\n"
            f"</section>"
        )
        chapter_files.append(
            (
                f"chapter-{chapter.number:03d}.xhtml",
                _xhtml_page(chapter.title, body, lang),
            )
        )

    nav_body = f"""<nav epub:type="toc" id="toc">
  <h1>目录</h1>
  <ol>
    <li><a href="title.xhtml">书名页</a></li>
    {nav_items}
  </ol>
</nav>"""
    nav_xhtml = f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="{lang}" lang="{lang}">
<head><meta charset="utf-8"/><title>目录</title><link rel="stylesheet" type="text/css" href="style.css"/></head>
<body>
{nav_body}
</body>
</html>
"""
    manifest_items = "\n".join(
        f'    <item id="chapter-{c.number:03d}" href="chapter-{c.number:03d}.xhtml" media-type="application/xhtml+xml"/>'
        for c in chapters
    )
    spine_items = "\n".join(
        f'    <itemref idref="chapter-{c.number:03d}"/>' for c in chapters
    )
    opf = f"""<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="BookId" xml:lang="{lang}">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="BookId">{book_id}</dc:identifier>
    <dc:title>{html.escape(title)}</dc:title>
    <dc:language>{lang}</dc:language>
    <dc:creator>{html.escape(AUTHOR)}</dc:creator>
    <dc:description>{html.escape(overview.logline if overview else "")}</dc:description>
    <meta property="dcterms:modified">{modified}</meta>
  </metadata>
  <manifest>
    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
    <item id="title" href="title.xhtml" media-type="application/xhtml+xml"/>
    <item id="css" href="style.css" media-type="text/css"/>
{manifest_items}
  </manifest>
  <spine>
    <itemref idref="title"/>
    <itemref idref="nav"/>
{spine_items}
  </spine>
</package>
"""
    container = """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>
"""
    css = """body { font-family: "Songti SC", "Noto Serif CJK SC", serif; line-height: 1.85; margin: 1.2em; color: #1c1a17; }
h1 { text-align: center; margin-top: 24%; font-size: 2em; letter-spacing: 0.08em; }
h2 { font-size: 1.35em; margin: 2em 0 1.2em; font-weight: normal; border-bottom: 1px solid #d8cec0; padding-bottom: 0.45em; }
p { text-indent: 2em; margin: 0 0 0.55em; text-align: justify; }
.title-page { text-align: center; }
.title-page .author { text-indent: 0; color: #6c6258; margin-top: 1.4em; }
.title-page .logline { text-indent: 0; margin: 3em 1em 0; color: #5e564d; font-size: 0.95em; }
p.scene { text-indent: 0; text-align: center; color: #8a8178; margin: 1.2em 0; }
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        # mimetype must be first and stored, no compression.
        info = zipfile.ZipInfo("mimetype")
        info.compress_type = zipfile.ZIP_STORED
        zf.writestr(info, "application/epub+zip")
        zf.writestr(
            "META-INF/container.xml", container, compress_type=zipfile.ZIP_DEFLATED
        )
        zf.writestr("OEBPS/content.opf", opf, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("OEBPS/nav.xhtml", nav_xhtml, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr(
            "OEBPS/title.xhtml",
            _xhtml_page(title, title_body, lang),
            compress_type=zipfile.ZIP_DEFLATED,
        )
        zf.writestr("OEBPS/style.css", css, compress_type=zipfile.ZIP_DEFLATED)
        for name, content in chapter_files:
            zf.writestr(f"OEBPS/{name}", content, compress_type=zipfile.ZIP_DEFLATED)


# ---------------------------------------------------------------------------
# Facade
# ---------------------------------------------------------------------------


def render_book(
    *,
    store: SessionStore,
    state: ProjectState,
    overview: StoryOverview | None,
    chapters: Iterable[ChapterDraft],
    fmt: str,
) -> ExportRecord:
    ordered = sorted(chapters, key=lambda c: c.number)
    if not ordered:
        raise ValueError("没有可导出的章节。")
    filename = export_filename(state, fmt)
    path = store.export_path(state.id, filename)
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        if fmt == "txt":
            temp.write_text(render_txt(state, overview, ordered), encoding="utf-8")
        elif fmt == "pdf":
            render_pdf(temp, state, overview, ordered)
        elif fmt == "epub":
            render_epub(temp, state, overview, ordered)
        else:
            raise ValueError(f"不支持的格式: {fmt}")
        os.replace(temp, path)
    finally:
        if temp.exists():
            try:
                temp.unlink()
            except OSError:
                pass
    return ExportRecord(
        format=fmt,  # type: ignore[arg-type]
        filename=filename,
        size_bytes=path.stat().st_size,
    )
