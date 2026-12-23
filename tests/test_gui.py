import os
import tkinter as tk

import pytest

import core
import gui
import path_entry


def test_create_tab_kind_switches_controls(app):
    tab = app.create_tab
    assert str(tab.target_file_btn.cget("state")) == "normal"
    assert str(tab.target_dir_btn.cget("state")) == "normal"
    assert tab.target_entry.folders_only is False

    tab.kind.set(core.JUNCTION)
    tab._update_hint()
    assert str(tab.target_file_btn.cget("state")) == "disabled"
    assert str(tab.target_dir_btn.cget("state")) == "normal"
    assert tab.target_entry.folders_only is True

    tab.kind.set(core.HARDLINK)
    tab._update_hint()
    assert str(tab.target_file_btn.cget("state")) == "normal"
    assert str(tab.target_dir_btn.cget("state")) == "disabled"
    assert tab.target_entry.folders_only is False


def test_create_tab_preview_handles_quotes_env_and_relative(app, monkeypatch, tmp_path):
    monkeypatch.setenv("TEST_ROOT", str(tmp_path))
    tab = app.create_tab
    tab.link_var.set("'%TEST_ROOT%/sub/link.txt'")
    expected_link = os.path.abspath(os.path.join(str(tmp_path), "sub", "link.txt"))
    assert tab.link_preview.cget("text") == f"→ {expected_link}"

    tab.target_var.set("../real.txt")
    expected_target = os.path.abspath(os.path.join(str(tmp_path), "real.txt"))
    assert tab.target_preview.cget("text") == f"→ {expected_target} (relative)"

    tab.kind.set(core.HARDLINK)
    tab._update_hint()
    assert tab.target_preview.cget("text") == f"→ {os.path.abspath('../real.txt')}"


def test_create_tab_preserves_relative_symlink_target(app, monkeypatch, tmp_path):
    real = tmp_path / "real.txt"
    real.write_text("hi")
    captured = []
    monkeypatch.setattr(core, "run_job", lambda job: (captured.append(job), False)[1])

    tab = app.create_tab
    tab.kind.set(core.SYMLINK)
    tab.link_var.set(str(tmp_path / "sub" / "link.txt"))
    tab.target_var.set("../real.txt")
    tab.create()

    assert len(captured) == 1
    assert captured[0]["target"] == os.path.normpath("../real.txt")


def test_manage_tab_edit_preserves_relative_symlink(app, monkeypatch, tmp_path):
    real = tmp_path / "real.txt"
    real.write_text("hi")
    link_path = str(tmp_path / "sub" / "link.txt")
    info = core.LinkInfo(path=link_path, kind=core.SYMLINK, target=os.path.join("..", "old.txt"))
    tab = app.manage_tab
    tab._add_row(info)
    iid = tab.tree.get_children()[0]
    tab.tree.selection_set(iid)

    class FakeDialog:
        def __init__(self, _master, _info):
            self.result = (core.SYMLINK, "../real.txt")

    captured = []
    monkeypatch.setattr(gui, "EditDialog", FakeDialog)
    monkeypatch.setattr(core, "run_job", lambda job: (captured.append(job), False)[1])
    monkeypatch.setattr(core, "describe_link", lambda _p: core.LinkInfo(link_path, core.SYMLINK, os.path.join("..", "real.txt")))
    tab.edit()

    assert len(captured) == 1
    assert captured[0]["target"] == os.path.normpath("../real.txt")
    assert captured[0]["is_dir"] is None


def test_manage_tab_delete_batches_elevated_jobs(app, monkeypatch):
    tab = app.manage_tab
    for name in ("C:/links/a", "C:/links/b", "C:/links/c"):
        tab._add_row(core.LinkInfo(path=name, kind=core.SYMLINK, target="C:/t"))
    tab.tree.selection_set(tab.tree.get_children())

    monkeypatch.setattr(gui.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(core, "is_admin", lambda: False)
    monkeypatch.setattr(core, "needs_elevation", lambda exc: isinstance(exc, PermissionError))

    def fake_execute(job):
        if job["path"].endswith("a"):
            return
        raise PermissionError("denied")

    elevated_jobs = []
    monkeypatch.setattr(core, "execute_job", fake_execute)
    monkeypatch.setattr(core, "run_job", lambda job: (elevated_jobs.append(job), True)[1])

    tab.delete()
    assert elevated_jobs == [{"op": "delete_many", "paths": ["C:/links/b", "C:/links/c"]}]
    assert tab.tree.get_children() == ()


def test_manage_tab_reveal_uses_arg_list(app, monkeypatch):
    tab = app.manage_tab
    tab._add_row(core.LinkInfo(path="C:/A&B/my link", kind=core.SYMLINK, target="C:/t"))
    tab.tree.selection_set(tab.tree.get_children()[0])

    calls = []
    monkeypatch.setattr(core, "IS_WINDOWS", True)
    monkeypatch.setattr(gui.subprocess, "Popen", lambda args: calls.append(args))
    tab.reveal()
    assert calls == [["explorer", "/select,", os.path.normpath("C:/A&B/my link")]]


def test_path_entry_works_without_theme_manager(tmp_path):
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display available")
    try:
        (tmp_path / "item.txt").write_text("x")
        var = tk.StringVar(root)
        entry = path_entry.PathEntry(root, textvariable=var)
        entry.pack()
        root.update()
        entry._show([str(tmp_path / "item.txt")])
        assert entry.suggestions == (str(tmp_path / "item.txt"),)
    finally:
        root.destroy()
