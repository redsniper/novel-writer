from __future__ import annotations

from pathlib import Path

from backend.app.config import KeyInfo, resolve_api_key, sanitize_error


def test_key_env_precedence(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("NOVEL_WRITER_API_KEY", "sk-from-env")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-other")
    info = resolve_api_key()
    assert info.available and info.api_key == "sk-from-env"
    assert info.source == "env:NOVEL_WRITER_API_KEY"
    assert "sk-" not in str(info.public())


def test_key_file_env(monkeypatch, tmp_path: Path):
    monkeypatch.delenv("NOVEL_WRITER_API_KEY", raising=False)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    key_file = tmp_path / "key.txt"
    key_file.write_text("  sk-file-key\n", encoding="utf-8")
    monkeypatch.setenv("NOVEL_WRITER_API_KEY_FILE", str(key_file))
    info = resolve_api_key()
    assert info.available and info.api_key == "sk-file-key"
    assert info.source == "env:NOVEL_WRITER_API_KEY_FILE"


def test_missing_key_is_reported(monkeypatch, tmp_path: Path):
    monkeypatch.delenv("NOVEL_WRITER_API_KEY", raising=False)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.setenv("NOVEL_WRITER_API_KEY_FILE", str(tmp_path / "missing"))
    monkeypatch.setenv("DEEPSEEK_API_KEY_FILE", str(tmp_path / "also-missing"))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    info = resolve_api_key()
    assert not info.available
    assert info.source == "none"


def test_sanitize_error_redacts_tokens():
    text = (
        "failed with key sk-abcdef1234567890 and Authorization: Bearer abcdefghijklmnop"
    )
    cleaned = sanitize_error(text)
    assert "sk-abcdef" not in cleaned
    assert "abcdefghijklmnop" not in cleaned
    assert "[redacted]" in cleaned


def test_public_key_info_has_no_secret():
    info = KeyInfo("sk-secret", "env:test", True)
    public = info.public()
    assert "sk-secret" not in str(public)
