import os
import sys
import tkinter as tk

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import core  # noqa: E402
import gui  # noqa: E402
import theme  # noqa: E402

try:
    tk.Tk().destroy()
except tk.TclError:
    pytest.skip("no display available", allow_module_level=True)

LINK = core.LinkInfo(path="C:/links/a", kind=core.SYMLINK, target="C:/missing", is_dir=False, broken=True)


@pytest.fixture
def app(monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(theme, "windows_uses_dark", lambda: False)
    app = gui.App()
    yield app
    app.destroy()


def popdown_list_colour(box):
    popdown = box.tk.call("ttk::combobox::PopdownWindow", box)
    return str(box.tk.call(f"{popdown}.f.l", "cget", "-background"))


def test_switching_recolours_and_restores(app):
    log, tree = app.create_tab.log, app.manage_tab.tree
    before = str(log.cget("background"))
    list_before = popdown_list_colour(app.theme_box)
    window_before = str(app.cget("background"))
    app.theme.set_mode(theme.DARK)
    assert str(log.cget("background")) == "#1e1e1e"
    assert str(tree.tag_configure("broken", "foreground")) == "#ff7b7b"
    assert popdown_list_colour(app.theme_box) == "#1e1e1e"
    app.theme.set_mode(theme.LIGHT)
    assert str(log.cget("background")) == before
    assert str(tree.tag_configure("broken", "foreground")) == "#b00020"
    assert popdown_list_colour(app.theme_box) == list_before
    assert str(app.cget("background")) == window_before


def test_hint_style_follows_theme(app):
    style = theme.ttk.Style(app)
    assert str(app.create_tab.hint.cget("style")) == "Hint.TLabel"
    assert str(style.lookup("Hint.TLabel", "foreground")) == "#555555"
    app.theme.set_mode(theme.DARK)
    assert str(style.lookup("Hint.TLabel", "foreground")) == "#a8a8a8"
    app.theme.set_mode(theme.LIGHT)
    assert str(style.lookup("Hint.TLabel", "foreground")) == "#555555"


def test_switching_keeps_state(app):
    app.create_tab.link_var.set("C:/a")
    app.create_tab._write("hello")
    app.manage_tab._add_row(LINK)
    app.theme.set_mode(theme.DARK)
    assert app.create_tab.link_var.get() == "C:/a"
    assert "hello" in app.create_tab.log.get("1.0", "end")
    assert len(app.manage_tab.tree.get_children()) == 1


def test_open_toplevel_is_recoloured(app):
    top = tk.Toplevel(app)
    app.theme.set_mode(theme.DARK)
    assert str(top.cget("background")) == "#252526"


def test_edit_dialog_opens_themed_and_follows_changes(app):
    app.theme.set_mode(theme.DARK)
    colours = []

    def probe():
        dialog = next(w for w in app.manage_tab.children.values() if isinstance(w, gui.EditDialog))
        try:
            colours.append(str(dialog.cget("background")))
            app.theme.set_mode(theme.LIGHT)
            colours.append(str(dialog.cget("background")))
        finally:
            dialog.destroy()

    app.after(50, probe)
    gui.EditDialog(app.manage_tab, LINK)  # blocks until the probe closes it
    assert colours == ["#252526", str(app.cget("background"))]


def test_system_mode_follows_windows(app, monkeypatch):
    monkeypatch.setattr(theme, "windows_uses_dark", lambda: True)
    app.theme._poll()
    assert app.theme.current == theme.DARK


def test_poll_keeps_one_timer(app):
    timers = len(app.tk.splitlist(app.tk.call("after", "info")))
    app.theme._poll()
    app.theme._poll()
    assert len(app.tk.splitlist(app.tk.call("after", "info"))) == timers


def test_selector_saves_choice(app):
    app.theme_box.set("Dark")
    app.theme_box.event_generate("<<ComboboxSelected>>")
    app.update()
    assert app.theme.current == theme.DARK
    assert theme.load_mode() == theme.DARK


@pytest.mark.parametrize("mode", [theme.SYSTEM, theme.LIGHT, theme.DARK])
def test_starts_with_saved_mode(monkeypatch, tmp_path, mode):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(theme, "windows_uses_dark", lambda: False)
    theme.save_mode(mode)
    app = gui.App()
    try:
        assert app.theme_box.get() == mode.capitalize()
        assert app.theme.current == (theme.DARK if mode == theme.DARK else theme.LIGHT)
    finally:
        app.destroy()
