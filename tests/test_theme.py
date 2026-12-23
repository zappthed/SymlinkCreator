import contextlib
import os
import sys
import types

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import theme  # noqa: E402


@pytest.fixture
def appdata(monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    return tmp_path


def test_mode_round_trip(appdata):
    assert theme.load_mode() == theme.SYSTEM
    theme.save_mode(theme.DARK)
    assert theme.load_mode() == theme.DARK


@pytest.mark.parametrize("content", [b"", b"{oops", b"[]", b'{"theme": "pink"}', b'{"theme": []}', b"\xff\xfe",
                                     b"[" * 100_000],
                         ids=["empty", "broken", "list", "unknown", "wrong-type", "not-utf8", "deeply-nested"])
def test_bad_settings_fall_back_to_system(appdata, content):
    path = appdata / "SymlinkCreator" / "settings.json"
    path.parent.mkdir()
    path.write_bytes(content)
    assert theme.load_mode() == theme.SYSTEM


def test_missing_appdata_is_harmless(monkeypatch):
    monkeypatch.delenv("APPDATA", raising=False)
    theme.save_mode(theme.DARK)
    assert theme.load_mode() == theme.SYSTEM


def test_unwritable_location_is_harmless(appdata):
    (appdata / "SymlinkCreator").write_text("a file, not a folder")
    theme.save_mode(theme.DARK)
    assert theme.load_mode() == theme.SYSTEM


def test_resolve(monkeypatch):
    for dark, expected in ((True, theme.DARK), (False, theme.LIGHT)):
        monkeypatch.setattr(theme, "windows_uses_dark", lambda d=dark: d)
        assert theme.resolve(theme.SYSTEM) == expected
        assert theme.resolve(theme.LIGHT) == theme.LIGHT
        assert theme.resolve(theme.DARK) == theme.DARK


@pytest.mark.parametrize("value, expected", [(0, True), (1, False), (None, False)])
def test_windows_uses_dark(monkeypatch, value, expected):
    """``None`` stands for a registry value that cannot be read."""
    def query(key, name):
        assert name == "AppsUseLightTheme"
        if value is None:
            raise OSError("no such value")
        return value, 4

    fake = types.SimpleNamespace(
        HKEY_CURRENT_USER=object(),
        OpenKey=lambda root, sub_key: contextlib.nullcontext(),
        QueryValueEx=query,
    )
    monkeypatch.setitem(sys.modules, "winreg", fake)
    assert theme.windows_uses_dark() is expected


def test_windows_uses_dark_without_winreg(monkeypatch):
    monkeypatch.setitem(sys.modules, "winreg", None)  # makes the import fail
    assert theme.windows_uses_dark() is False
