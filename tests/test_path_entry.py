import ctypes
import functools
import os
import re
import threading
import time
import tkinter as tk

import pytest

import core
import gui
import path_entry
import theme

LINK = core.LinkInfo(path="C:/links/a", kind=core.SYMLINK, target="C:/missing", is_dir=False, broken=True)


@pytest.fixture
def folder(tmp_path):
    """A folder path ending in its separator, holding two folders and a file."""
    root = tmp_path / "disk"
    (root / "alpha one" / "inner").mkdir(parents=True)
    (root / "alpha one" / "note.txt").write_text("x")
    (root / "beta").mkdir()
    (root / "alpine.txt").write_text("x")
    return str(root) + os.sep


@pytest.fixture
def entry(app):
    """The "Link (new)" box.  Without the typing focus, which other programs can take at any time."""
    return box_of(app.create_tab, app.create_tab.link_var)


@pytest.fixture
def edit_dialog(app, monkeypatch):
    monkeypatch.setattr(gui.EditDialog, "wait_window", lambda *_: None)  # it would block the test
    dialog = gui.EditDialog(app.manage_tab, LINK)
    yield dialog
    if dialog.winfo_exists():
        dialog.destroy()


def path_entries(widget):
    for child in widget.children.values():
        if isinstance(child, path_entry.PathEntry):
            yield child
        yield from path_entries(child)


def box_of(parent, variable):
    parent.update()  # lay it out
    return next(e for e in path_entries(parent) if str(e.cget("textvariable")) == str(variable))


def dialog_box(dialog):
    """The edit window's box, with the focus moved from it to the window itself."""
    entry = box_of(dialog, dialog.target)
    dialog.focus_set()
    dialog.update()
    return entry


def pump(widget, done, limit=5.0):
    end = time.monotonic() + limit
    while not done():
        assert time.monotonic() < end, "timed out"
        widget.update()
        time.sleep(0.005)


def settle(entry):
    pump(entry, lambda: entry._timer is None and not entry._busy)
    entry.update()


def fire(entry, kind, key, char="", state=0):
    """Run every binding a key event reaches, in Tk's order.

    Tk delivers no key event, generated ones included, while its application
    lacks the focus.  This runs the same scripts, "break" included, without it.
    """
    values = {"K": key, "A": char, "s": state, "W": str(entry), "T": {"KeyPress": 2, "KeyRelease": 3}[kind]}
    call = entry.tk.call

    def substitute(match):
        value = values.get(match[1], "0")
        return "%" if match[1] == "%" else call("format", " %s", (value,))[1:]  # quoted as a Tcl list

    # Most specific first; Tab, for one, is bound through a virtual event.
    sequences = [f"<{kind}-{key}>"]
    if kind == "KeyPress":
        sequences += [v for v in call("event", "info") if f"<Key-{key}>" in call("event", "info", v)]
    sequences.append(f"<{kind}>")
    for tag in entry.bindtags():
        script = next(filter(None, (call("bind", tag, sequence) for sequence in sequences)), "")
        code = int(call("catch", re.sub(r"%(.)", substitute, str(script)), "fire_result"))
        assert code in (0, 3), entry.tk.globalgetvar("fire_result")
        if code == 3 or not int(call("winfo", "exists", str(entry))):  # 3: break
            return


def press(entry, key, state=0):
    fire(entry, "KeyPress", key, state=state)
    if entry.winfo_exists():
        fire(entry, "KeyRelease", key, state=state)
        entry.update()


def edit_text(entry, text):
    """Change the text as typing does, without waiting for the lookup."""
    entry.delete(0, "end")
    entry.insert(0, text)
    fire(entry, "KeyRelease", "a")


def type_text(entry, text):
    edit_text(entry, text)
    settle(entry)


def is_open(entry):
    return bool(entry.suggestions) and bool(entry.popup.winfo_viewable())


# -- showing the list ---------------------------------------------------- #
def test_typing_shows_suggestions(entry, folder):
    type_text(entry, folder)
    assert list(entry.suggestions) == core.suggest_paths(folder)
    assert is_open(entry)
    assert entry.listbox.get(0, "end") == ("alpha one" + os.sep, "beta" + os.sep, "alpine.txt")


def test_list_lines_up_with_the_box(entry, folder):
    type_text(entry, folder)
    popup = entry.popup
    assert (popup.winfo_rootx(), popup.winfo_width()) == (entry.winfo_rootx(), entry.winfo_width())
    assert popup.winfo_rooty() == entry.winfo_rooty() + entry.winfo_height()
    assert popup.winfo_height() == entry.listbox.winfo_reqheight()


def test_list_opens_above_without_room_below(entry, folder, monkeypatch):
    bottom = entry.winfo_rooty() + entry.winfo_height() + 5
    monkeypatch.setattr(path_entry, "_monitor_span", lambda _widget: (0, bottom))
    type_text(entry, folder)
    assert entry.popup.winfo_rooty() + entry.popup.winfo_height() == entry.winfo_rooty()


def test_unreadable_folder_shows_nothing(entry, folder):
    type_text(entry, folder)
    type_text(entry, folder + "missing" + os.sep)
    assert entry.suggestions == () and not entry.popup.winfo_viewable()


def test_scan_box_offers_folders_only(app, folder):
    app.nametowidget(app.manage_tab.master).select(app.manage_tab)
    entry = box_of(app.manage_tab, app.manage_tab.dir_var)
    type_text(entry, folder)
    assert list(entry.suggestions) == [folder + "alpha one" + os.sep, folder + "beta" + os.sep]


def test_all_four_boxes_suggest(app, edit_dialog):
    assert len(list(path_entries(app.create_tab))) == 2
    assert len(list(path_entries(app.manage_tab))) == 2  # the scan box and the open edit window's
    entry = box_of(edit_dialog, edit_dialog.target)
    assert entry.cget("width") == 70 and edit_dialog.focus_lastfor() is entry


# -- accepting ----------------------------------------------------------- #
def test_down_then_enter_accepts_and_descends(entry, folder):
    type_text(entry, folder)
    press(entry, "Down")
    press(entry, "Return")
    settle(entry)
    inside = folder + "alpha one" + os.sep
    assert entry.get() == inside
    assert entry.index("insert") == len(inside)
    assert list(entry.suggestions) == [inside + "inner" + os.sep, inside + "note.txt"]


def test_up_and_down_wrap(entry, folder):
    type_text(entry, folder)
    seen = []
    for key in ("Up", "Down", "Down", "Up"):
        press(entry, key)
        seen.append(entry.listbox.curselection())
    assert seen == [(2,), (0,), (1,), (0,)]


def test_tab_accepts_first(entry, folder):
    type_text(entry, folder + "alp")
    press(entry, "Tab")
    settle(entry)
    assert entry.get() == folder + "alpha one" + os.sep


def test_accepting_a_file_closes_the_list(entry, folder):
    type_text(entry, folder + "alpi")
    press(entry, "Tab")
    settle(entry)
    assert entry.get() == folder + "alpine.txt"
    assert not is_open(entry)


def test_tab_moves_on_when_closed(app, entry):
    entry.focus_set()
    assert app.focus_lastfor() is entry
    press(entry, "Tab")
    assert app.focus_lastfor() is not entry


def click_first(entry):
    x, y, _w, _h = entry.listbox.bbox(0)
    entry.listbox.event_generate("<Button-1>", x=x, y=y)


@pytest.mark.parametrize("name, accepted, inside", [
    ("alpi", "alpine.txt", []),
    ("alpha", "alpha one" + os.sep, ["inner" + os.sep, "note.txt"]),
])
@pytest.mark.parametrize("accept", [
    lambda entry: fire(entry, "KeyPress", "Tab"),
    lambda entry: (fire(entry, "KeyPress", "Down"), fire(entry, "KeyPress", "Return")),
    click_first,
], ids=["tab", "enter", "click"])
def test_accepting_before_the_typed_key_is_released(entry, folder, accept, name, accepted, inside):
    type_text(entry, folder + name[:-1])
    entry.insert("end", name[-1])  # its key stays down
    accept(entry)
    assert entry.get() == folder + accepted
    assert not is_open(entry)
    fire(entry, "KeyRelease", name[-1])
    settle(entry)
    assert list(entry.suggestions) == [folder + accepted + item for item in inside]


def test_click_accepts(entry, folder):
    type_text(entry, folder)
    x, y, _w, _h = entry.listbox.bbox(1)
    entry.listbox.event_generate("<Button-1>", x=x, y=y)
    entry.listbox.event_generate("<ButtonRelease-1>", x=x, y=y)
    settle(entry)
    assert entry.get() == folder + "beta" + os.sep


def test_double_click_accepts_once(entry, folder):
    type_text(entry, folder)
    x, y, _w, _h = entry.listbox.bbox(0)
    entry.listbox.event_generate("<Button-1>", x=x, y=y)
    entry.listbox.event_generate("<ButtonRelease-1>", x=x, y=y)
    settle(entry)
    entry.listbox.event_generate("<Button-1>", x=x, y=y)
    assert entry.get() == folder + "alpha one" + os.sep


# -- the edit window's own keys ------------------------------------------ #
def test_escape_closes_list_only(edit_dialog, folder):
    entry = dialog_box(edit_dialog)
    type_text(entry, folder)
    assert is_open(entry)
    press(entry, "Escape")
    settle(entry)
    assert edit_dialog.winfo_exists() and not is_open(entry)
    press(entry, "Escape")
    assert not edit_dialog.winfo_exists()


def test_enter_without_highlight_saves(edit_dialog, folder):
    entry = dialog_box(edit_dialog)
    type_text(entry, folder)
    assert is_open(entry)
    press(entry, "Return")
    assert edit_dialog.result == (core.SYMLINK, folder)


def test_enter_with_highlight_does_not_save(edit_dialog, folder):
    entry = dialog_box(edit_dialog)
    type_text(entry, folder)
    press(entry, "Down")
    press(entry, "Return")
    assert edit_dialog.winfo_exists() and edit_dialog.result is None
    assert entry.get() == folder + "alpha one" + os.sep


def test_highlight_survives_a_late_result(edit_dialog, folder):
    entry = dialog_box(edit_dialog)
    type_text(entry, folder)
    entry.insert("end", "a")
    fire(entry, "KeyRelease", "a")
    press(entry, "Down")
    settle(entry)
    press(entry, "Return")
    assert edit_dialog.winfo_exists() and edit_dialog.result is None
    assert entry.get() == folder + "alpha one" + os.sep


def test_tab_accepts_the_row_highlighted_before_a_late_result(entry, folder):
    type_text(entry, folder)
    entry.insert("end", "a")
    fire(entry, "KeyRelease", "a")
    press(entry, "Down")
    press(entry, "Down")
    settle(entry)
    press(entry, "Tab")
    assert entry.get() == folder + "alpine.txt"


def test_highlight_follows_its_row_while_typing(entry, folder):
    type_text(entry, folder)
    press(entry, "Up")
    entry.insert("end", "a")  # drops "beta", which moves the last row up
    assert entry.suggestions[entry.listbox.curselection()[0]] == folder + "alpine.txt"


def test_highlighted_row_missing_from_the_result_leaves_none(entry, folder):
    type_text(entry, folder)
    press(entry, "Down")
    os.rename(folder + "alpha one", folder + "zeta")
    entry.insert("end", "a")
    fire(entry, "KeyRelease", "a")
    assert entry.listbox.curselection() == (0,)
    settle(entry)
    assert entry.suggestions == (folder + "alpine.txt",)
    assert entry.listbox.curselection() == ()


# -- staying closed, and closing ----------------------------------------- #
def test_setting_the_variable_shows_nothing(app, entry, folder):
    app.create_tab.link_var.set(folder)
    for key in ("Shift_L", "Left", "Control_L", "Escape"):
        press(entry, key)
    settle(entry)
    assert entry.suggestions == ()


def test_setting_the_variable_closes_the_list(app, entry, folder):
    type_text(entry, folder)
    app.create_tab._clear()
    assert not is_open(entry)


def test_unchanged_text_does_not_reopen(entry, folder):
    type_text(entry, folder)
    press(entry, "Escape")
    for key in ("Shift_L", "Left", "Control_L", "Escape", "Down"):
        press(entry, key)
    settle(entry)
    assert not is_open(entry)


def test_paste_shows_suggestions(app, entry, folder):
    # Not the clipboard: that belongs to whoever is using the PC.
    entry.insert("insert", folder)
    fire(entry, "KeyRelease", "v")
    settle(entry)
    assert entry.suggestions


@pytest.mark.parametrize("change", ["+60+60", "800x600"])
def test_moving_or_resizing_the_window_closes(app, entry, folder, change):
    type_text(entry, folder)
    app.geometry(change)
    app.update()
    assert not is_open(entry)


def test_outside_click_closes(app, entry, folder):
    type_text(entry, folder)
    assert is_open(entry)
    app.create_tab.hint.event_generate("<Button-1>")
    assert not is_open(entry)


# -- the focus itself: the only tests that need it ------------------------ #
def foreground_is_ours():
    user32, owner = ctypes.windll.user32, ctypes.c_ulong()
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    user32.GetWindowThreadProcessId(ctypes.c_void_p(user32.GetForegroundWindow()), ctypes.byref(owner))
    return owner.value == os.getpid()


def needs_focus(test):
    """Skip instead of failing, but only if another program is in front."""
    @functools.wraps(test)
    def run(*args, **kw):
        try:
            test(*args, **kw)
        except AssertionError:
            if not core.IS_WINDOWS or foreground_is_ours():
                raise
            pytest.skip("another program holds the foreground, so the focus cannot be tested")
    return run


def focus(entry):
    entry.focus_force()
    entry.update()
    assert entry.focus_get() is entry


@needs_focus
def test_list_never_takes_the_focus(app, entry, folder):
    focus(entry)
    type_text(entry, folder)
    assert is_open(entry) and app.focus_get() is entry
    entry.event_generate("<Tab>")
    settle(entry)
    assert entry.get() == folder + "alpha one" + os.sep
    assert is_open(entry) and app.focus_get() is entry
    click_first(entry)
    entry.listbox.event_generate("<ButtonRelease-1>")
    settle(entry)
    assert entry.get() == os.path.join(folder, "alpha one", "inner", "")
    assert app.focus_get() is entry


@needs_focus
def test_shift_tab_moves_back(app, entry, folder):
    focus(entry)
    type_text(entry, folder)
    assert is_open(entry)
    entry.event_generate("<Shift-Tab>")
    entry.update()
    assert entry.get() == folder
    assert app.focus_get() is not entry and not is_open(entry)


@needs_focus
def test_focus_loss_closes(app, entry, folder):
    focus(entry)
    type_text(entry, folder)
    assert is_open(entry)
    app.create_tab.log.focus_set()
    app.update()
    assert not is_open(entry)


# -- background lookups -------------------------------------------------- #
@pytest.fixture
def slow_lookup(monkeypatch):
    """Lookups of a text ending in "slow" wait for the returned event."""
    release = threading.Event()
    calls = []

    def suggest(text, folders_only=False):
        calls.append(text)
        if text.endswith("slow"):
            release.wait(5)
        return [text + "-result"]

    monkeypatch.setattr(core, "suggest_paths", suggest)
    release.calls = calls
    yield release
    release.set()


def test_stale_result_is_dropped(entry, slow_lookup):
    shown = []
    show = entry._show
    entry._show = lambda found: (shown.append(tuple(found)), show(found))
    edit_text(entry, "C:/slow")
    pump(entry, lambda: slow_lookup.calls)
    for text in ("C:/skipped", "C:/new"):
        edit_text(entry, text)
        pump(entry, lambda: entry._timer is None)
    assert slow_lookup.calls == ["C:/slow"]  # one lookup at a time
    slow_lookup.set()
    settle(entry)
    assert slow_lookup.calls == ["C:/slow", "C:/new"]
    assert entry.suggestions == ("C:/new-result",)
    assert ("C:/slow-result",) not in shown


def test_result_after_escape_is_dropped(entry, slow_lookup):
    edit_text(entry, "C:/slow")
    pump(entry, lambda: slow_lookup.calls)
    press(entry, "Escape")
    slow_lookup.set()
    settle(entry)
    assert entry.suggestions == ()


def test_slow_lookup_does_not_block_typing(entry, slow_lookup):
    edit_text(entry, "C:/slow")
    pump(entry, lambda: slow_lookup.calls)
    start = time.monotonic()
    entry.insert("end", "er")
    entry.update()
    assert time.monotonic() - start < 1
    assert entry.get() == "C:/slower"


def test_open_list_narrows_before_the_next_lookup(entry, folder):
    type_text(entry, folder)
    entry.insert("end", "B")  # no lookup yet: the key is still down
    assert entry.suggestions == (folder + "beta" + os.sep,)
    entry.insert("end", "x")
    assert entry.suggestions == ()


@pytest.mark.parametrize("by_window_manager", [False, True])
def test_closing_the_dialog_during_a_lookup_is_silent(app, edit_dialog, slow_lookup, capfd, by_window_manager):
    errors = []
    app.report_callback_exception = lambda *exc: errors.append(exc)
    entry = dialog_box(edit_dialog)
    edit_text(entry, "C:/slow")
    pump(entry, lambda: slow_lookup.calls)
    if by_window_manager:
        app.tk.call("destroy", str(edit_dialog))  # what the title bar's X does
    else:
        edit_dialog.destroy()
    slow_lookup.set()
    end = time.monotonic() + 0.3
    while time.monotonic() < end:
        app.update()
    assert errors == [] and capfd.readouterr().err == ""


# -- lifetime and theme -------------------------------------------------- #
def test_destroyed_entry_leaves_nothing_behind(app, folder):
    hits = []
    app.bind("<Configure>", lambda _e: hits.append(1))
    before = [app.bind(seq) for seq in ("<Configure>", "<Button>")]
    variable = tk.StringVar(app)
    entry = path_entry.PathEntry(app, textvariable=variable)
    entry.pack()
    app.update()
    type_text(entry, folder)
    assert is_open(entry)
    entry.destroy()
    assert [app.bind(seq).strip() for seq in ("<Configure>", "<Button>")] == [b.strip() for b in before]
    assert variable.trace_info() == []
    hits.clear()
    app.geometry("+70+70")
    app.update()
    assert hits  # the window's own binding survived


def test_list_follows_theme(app, entry, folder):
    app.theme.set_mode(theme.DARK)
    type_text(entry, folder)
    default = entry.listbox.configure("background")[3]
    assert str(entry.listbox.cget("background")) == "#1e1e1e"
    app.theme.set_mode(theme.LIGHT)
    assert is_open(entry)
    assert str(entry.listbox.cget("background")) == str(default)
    app.theme.set_mode(theme.DARK)
    assert str(entry.listbox.cget("background")) == "#1e1e1e"


def test_list_stays_lined_up_when_the_edit_window_changes_theme(app, edit_dialog, folder):
    entry = dialog_box(edit_dialog)
    type_text(entry, folder)
    press(entry, "Down")
    height = edit_dialog.winfo_height()
    app.theme.set_mode(theme.DARK)
    app.update()
    assert edit_dialog.winfo_height() != height  # the theme resized the window, not the user
    assert is_open(entry) and entry.listbox.curselection() == (0,)
    assert entry.popup.winfo_width() == entry.winfo_width()
    assert entry.popup.winfo_rooty() == entry.winfo_rooty() + entry.winfo_height()
    edit_dialog.geometry("+80+80")
    app.update()
    assert not is_open(entry)
