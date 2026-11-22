from __future__ import annotations

import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from pypdf import PdfReader

from backend.app.core.export import render_book
from backend.app.core.fake_runtime import _overview
from backend.app.core.schemas import ChapterDraft
from backend.app.core.store import SessionStore


def seed(tmp_path: Path):
    store = SessionStore(tmp_path / "sessions")
    state = store.create(seed="雾港的故事", title="雾港来信", language="zh-CN")
    state.brief.premise = "女儿回到海港调查母亲的过去。"
    state.brief.genres = ["悬疑"]
    state.brief.setting = "雾港"
    state.brief.tone = "冷峻"
    state.brief.pov = "第三人称"
    state.brief.audience = "成年读者"
    state.brief.target_words = 4000
    state.brief.chapter_count = 2
    overview = _overview(state.brief)
    chapters = [
        ChapterDraft(
            number=1,
            title="雾里的邮戳",
            text="雾从堤岸爬上来。\n\n林晚把信举到灯下，日期是三个月以后。\n\n* * *\n\n她听见远处灯塔亮了一次，又暗下去。",
            summary="林晚发现未来日期的信。" * 10,
            continuity_facts=["发现未来日期的信"],
            word_count=100,
            status="approved",
        ),
        ChapterDraft(
            number=2,
            title="灯塔守夜人",
            text="沈砚站在门内，没有让开。\n\n「你迟到了。」他说。\n\n雨声把屋子填满。",
            summary="林晚与沈砚对峙。" * 10,
            continuity_facts=["沈砚承认认识母亲"],
            word_count=80,
            status="approved",
        ),
    ]
    store.save_state(state)
    return store, state, overview, chapters


def test_txt_export(tmp_path: Path):
    store, state, overview, chapters = seed(tmp_path)
    record = render_book(
        store=store, state=state, overview=overview, chapters=chapters, fmt="txt"
    )
    path = store.export_path(state.id, record.filename)
    text = path.read_text(encoding="utf-8")
    assert "雾港来信" in text
    assert "第1章" in text and "第2章" in text
    assert "* * *" in text
    assert record.size_bytes > 100
    assert record.filename.endswith(".txt")


def test_pdf_export_renders_chinese(tmp_path: Path):
    store, state, overview, chapters = seed(tmp_path)
    record = render_book(
        store=store, state=state, overview=overview, chapters=chapters, fmt="pdf"
    )
    path = store.export_path(state.id, record.filename)
    reader = PdfReader(str(path))
    assert len(reader.pages) >= 2
    extracted = "".join(page.extract_text() or "" for page in reader.pages)
    assert "雾港来信" in extracted
    assert "林晚" in extracted
    assert reader.metadata.title == "雾港来信"


def test_epub_export_is_valid_epub3(tmp_path: Path):
    store, state, overview, chapters = seed(tmp_path)
    record = render_book(
        store=store, state=state, overview=overview, chapters=chapters, fmt="epub"
    )
    path = store.export_path(state.id, record.filename)
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        assert infos[0].filename == "mimetype"
        assert infos[0].compress_type == zipfile.ZIP_STORED
        assert archive.read("mimetype") == b"application/epub+zip"
        assert archive.testzip() is None
        for name in archive.namelist():
            if name.endswith((".xhtml", ".opf", ".xml")):
                ET.fromstring(archive.read(name))
        opf = archive.read("OEBPS/content.opf").decode("utf-8")
        assert "雾港来信" in opf
        assert 'version="3.0"' in opf
        assert "chapter-001.xhtml" in opf
        assert "chapter-002.xhtml" in opf


def test_export_filename_is_sanitized(tmp_path: Path):
    store, state, overview, chapters = seed(tmp_path)
    state.title = 'a/b:c*?"<>|'
    record = render_book(
        store=store, state=state, overview=overview, chapters=chapters, fmt="txt"
    )
    assert "/" not in record.filename and ":" not in record.filename
    assert record.filename.endswith(".txt")
