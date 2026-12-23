import pytest

import core
import gui

# The ``app`` fixture and the ``src`` import path come from conftest.py.


@pytest.fixture
def tab(app):
    return app.manage_tab


def link(path, target="C:/t"):
    return core.LinkInfo(path=path, kind=core.SYMLINK, target=target)


def add(tab, *names):
    for name in names:
        tab._add_row(link(name))


def shown(tab):
    return [tab.infos[iid].path for iid in tab.tree.get_children()]


def click(tab, column):
    tab.tk.call(str(tab.tree.heading(column, "command")))


def test_sort_and_reverse(tab):
    add(tab, "b10", "a", "B2")
    assert shown(tab) == ["b10", "a", "B2"]  # scan order at first
    click(tab, "link")
    assert shown(tab) == ["a", "B2", "b10"]
    assert tab.tree.heading("link", "text") == "Link ▲"
    click(tab, "link")
    assert shown(tab) == ["b10", "B2", "a"]
    assert tab.tree.heading("link", "text") == "Link ▼"
    click(tab, "target")
    assert tab.tree.heading("link", "text") == "Link"
    assert tab.tree.heading("target", "text") == "Target ▲"


@pytest.mark.parametrize("clicks", [1, 2])
def test_new_links_land_in_place(app, tab, clicks):
    names = ["m", "file10", "a", "File2", "z", "a", "file1"]
    other = gui.ManageTab(app)
    for _ in range(clicks):
        other.sort_by("link")
    add(other, *names)
    add(tab, *names)
    for _ in range(clicks):
        tab.sort_by("link")
    expected = ["a", "a", "file1", "File2", "file10", "m", "z"]
    assert shown(tab) == expected[::1 if clicks == 1 else -1]
    assert other.tree.get_children() == tab.tree.get_children()


def test_sort_keeps_selection(tab):
    add(tab, "c", "a", "b")
    picked = tab.tree.get_children()[:2]
    tab.tree.selection_set(picked)
    for _ in range(2):
        tab.sort_by("link")
        assert set(tab.tree.selection()) == set(picked)


@pytest.mark.parametrize("clicks", [1, 2])
def test_refresh_and_delete_while_sorted(app, tab, monkeypatch, clicks):
    def ordered(*names):
        return list(names if clicks == 1 else names[::-1])

    for name, target in (("one", "C:/b"), ("two", "C:/d"), ("three", "C:/f")):
        tab._add_row(link(name, target))
    for _ in range(clicks):
        tab.sort_by("target")
    assert shown(tab) == ordered("one", "two", "three")

    iid = next(i for i, info in tab.infos.items() if info.path == "one")
    tab.tree.selection_set(iid)
    for target, expected in (("C:/e", ("two", "one", "three")),
                             ("C:/g", ("two", "three", "one")),
                             ("C:/a", ("one", "two", "three"))):
        monkeypatch.setattr(core, "describe_link", lambda path: link(path, target))
        tab._refresh_row(iid)
        assert shown(tab) == ordered(*expected)
        assert tab.tree.selection() == (iid,)

    monkeypatch.setattr(core, "describe_link", lambda path: None)
    tab._refresh_row(iid)
    assert shown(tab) == ordered("two", "three")

    monkeypatch.setattr(gui.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(core, "run_job", lambda job: False)
    tab.tree.selection_set(next(i for i, info in tab.infos.items() if info.path == "two"))
    tab.delete()
    assert shown(tab) == ordered("three")

    tab._add_row(link("four", "C:/a"))
    tab._add_row(link("five", "C:/z"))
    assert shown(tab) == ordered("four", "three", "five")

    # An edited row that moves far away stays in view.
    app.nametowidget(tab.master).select(tab)
    for i in range(100):
        tab._add_row(link(f"row{i}", "C:/m"))
    iid = next(i for i, info in tab.infos.items() if info.path == "four")
    for target in ("C:/zz", "C:/0"):
        monkeypatch.setattr(core, "describe_link", lambda path: link(path, target))
        tab._refresh_row(iid)
        app.update()
        assert tab.tree.bbox(iid)


def test_sort_survives_a_new_scan(app, tab, tmp_path):
    add(tab, "old")
    tab.sort_by("link")
    tab.dir_var.set(str(tmp_path))  # holds no links
    tab._toggle_scan()
    while tab._queue is not None:
        app.update()
    assert shown(tab) == []
    add(tab, "b", "a")
    assert shown(tab) == ["a", "b"]
    assert tab.tree.heading("link", "text") == "Link ▲"


def test_scan_batch_is_ordered(app, tab):
    tab.sort_by("link")
    add(tab, "m")
    tab._queue, tab._stop = gui.queue.Queue(), gui.threading.Event()
    for name in ("z", "a", "q", "b"):
        tab._queue.put(link(name))
    tab._queue.put(None)
    tab._poll()
    assert shown(tab) == ["a", "b", "m", "q", "z"]


def test_adding_keeps_the_scroll_position(app, tab):
    tab.master.select(tab)
    add(tab, *(f"n{i:03}" for i in range(200)))
    tab.sort_by("link")
    app.update()
    tab.tree.yview_moveto(0.5)
    app.update()
    first = tab.tree.yview()[0]
    add(tab, "zzz")  # lands below the view
    app.update()
    assert tab.tree.yview()[0] == pytest.approx(first, abs=0.01)


def double_click(app, tree, x, y):
    """Two real clicks in quick succession, as the mouse would deliver them."""
    for when in (1000, 1100):
        tree.event_generate("<ButtonPress-1>", x=x, y=y, time=when)
        tree.event_generate("<ButtonRelease-1>", x=x, y=y, time=when + 20)
        app.update()


def test_double_click_edits_rows_but_not_headings(app, tab, monkeypatch):
    edited = []
    monkeypatch.setattr(tab, "edit", lambda: edited.append(tab.tree.selection()))
    tab.master.select(tab)
    add(tab, "b", "a")
    app.update()
    tree = tab.tree

    x = tree.column("type", "width") + 20  # inside the Link column
    assert tree.identify_region(x, 8) == "heading"
    double_click(app, tree, x, 8)
    assert edited == []
    assert shown(tab) == ["b", "a"]  # sorted, then reversed
    assert tree.heading("link", "text") == "Link ▼"

    row = tree.get_children()[0]
    left, top, width, height = tree.bbox(row, "link")
    double_click(app, tree, left + 20, top + height // 2)
    assert edited == [(row,)]
