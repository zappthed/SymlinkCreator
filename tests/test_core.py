import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import core  # noqa: E402


@pytest.fixture
def sandbox(tmp_path):
    probe_t, probe_l = tmp_path / "probe_t", tmp_path / "probe_l"
    probe_t.write_text("x")
    try:
        os.symlink(probe_t, probe_l)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation not permitted here")
    probe_l.unlink()
    probe_t.unlink()
    return tmp_path


def test_expand_env(monkeypatch, tmp_path):
    monkeypatch.setenv("MY_DIR", str(tmp_path))
    expected = os.path.abspath(os.path.join(str(tmp_path), "a"))
    for raw in ("%MY_DIR%/a", "$MY_DIR/a", "${MY_DIR}/a", "$env:MY_DIR/a"):
        assert core.expand_path(raw) == expected


def test_home_falls_back_to_userprofile(monkeypatch, tmp_path):
    monkeypatch.delenv("HOME", raising=False)
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    assert core.expand_path("$HOME") == os.path.abspath(str(tmp_path))


def test_create_makes_link_folder_not_target(sandbox):
    target = sandbox / "target.txt"
    target.write_text("hi")
    link = sandbox / "new" / "deep" / "link.txt"
    core.create_link(core.SYMLINK, str(link), str(target))
    assert link.is_symlink() and link.read_text() == "hi"


def test_missing_target_is_not_created(sandbox):
    link = sandbox / "new" / "link"
    with pytest.raises(core.LinkError):
        core.create_link(core.HARDLINK, str(link), str(sandbox / "nope.txt"))
    assert not (sandbox / "new").exists()
    assert not (sandbox / "nope.txt").exists()


def test_existing_link_path_rejected(sandbox):
    (sandbox / "a").write_text("1")
    (sandbox / "b").write_text("2")
    with pytest.raises(core.LinkError):
        core.create_link(core.SYMLINK, str(sandbox / "b"), str(sandbox / "a"))


def test_scan_retarget_delete(sandbox):
    a, b = sandbox / "a.txt", sandbox / "b.txt"
    a.write_text("A")
    b.write_text("B")
    link = sandbox / "sub" / "l.txt"
    core.create_link(core.SYMLINK, str(link), str(a))

    found = list(core.iter_links(str(sandbox)))
    assert [i.path for i in found] == [str(link)] and not found[0].broken
    assert not list(core.iter_links(str(sandbox), recursive=False))

    core.retarget(str(link), core.SYMLINK, str(b))
    assert link.read_text() == "B"

    core.delete_link(str(link))
    assert not link.exists() and a.exists() and b.exists()


def test_delete_refuses_real_files(sandbox):
    f = sandbox / "real.txt"
    f.write_text("x")
    with pytest.raises(core.LinkError):
        core.delete_link(str(f))
    assert f.exists()


def test_hardlinks_listed_on_request(sandbox):
    a = sandbox / "a.txt"
    a.write_text("A")
    core.create_link(core.HARDLINK, str(sandbox / "h.txt"), str(a))
    assert not list(core.iter_links(str(sandbox)))
    kinds = {i.kind for i in core.iter_links(str(sandbox), include_hardlinks=True)}
    assert kinds == {core.HARDLINK}


def test_natural_key():
    names = ["file10", "File2", "10a", "b", "2a", "file²"]
    assert sorted(names, key=core.natural_key)[:2] == ["2a", "10a"]
    assert core.natural_key("File2") < core.natural_key("file10")
    assert core.natural_key("FILE") == core.natural_key("file")


def test_natural_key_compares_digits_with_text():
    names = ["ab", "a2", "a", "a10b", "a²", "2", ""]
    assert sorted(names, key=core.natural_key) == ["", "2", "a", "a2", "a10b", "ab", "a²"]


@pytest.fixture
def folder(tmp_path, monkeypatch):
    for name in ("Beta", "alpha dir", "b10", "b2"):
        (tmp_path / name).mkdir()
    (tmp_path / "bfile.txt").write_text("x")
    monkeypatch.setenv("MY_DIR", str(tmp_path))
    return tmp_path


def test_suggest_filters_and_orders(folder):
    assert core.suggest_paths("%MY_DIR%\\b") == [
        "%MY_DIR%\\b2\\", "%MY_DIR%\\b10\\", "%MY_DIR%\\Beta\\", "%MY_DIR%\\bfile.txt"]
    assert core.suggest_paths("$MY_DIR/al") == ["$MY_DIR/alpha dir/"]
    assert "%MY_DIR%\\bfile.txt" not in core.suggest_paths("%MY_DIR%\\", folders_only=True)


def test_suggest_name_with_spaces(folder):
    (folder / "alpha dir" / "my own file.txt").write_text("x")
    assert core.suggest_paths("%MY_DIR%\\alpha ") == ["%MY_DIR%\\alpha dir\\"]
    assert core.suggest_paths("%MY_DIR%\\alpha dir\\my o") == ["%MY_DIR%\\alpha dir\\my own file.txt"]


def test_suggest_limit(tmp_path):
    for i in range(300):
        (tmp_path / f"f{i}").write_text("")
    head = str(tmp_path) + os.sep
    assert core.suggest_paths(head) == [f"{head}f{i}" for i in range(10)]
    assert core.suggest_paths(head, limit=3) == [f"{head}f{i}" for i in range(3)]


def test_suggest_thousands_of_entries(tmp_path):
    for i in range(3000):
        (tmp_path / f"file {i}.txt").write_text("")
    (tmp_path / "file z").mkdir()
    head = str(tmp_path) + os.sep
    assert core.suggest_paths(head + "FILE ") == [f"{head}file z{os.sep}"] + [
        f"{head}file {i}.txt" for i in range(9)]


@pytest.mark.parametrize("raw", ["", "abc", "%MY_DIR%", "C:", "Z:\\no\\such\\", "%NOPE%\\a", "bad\0\\x"])
def test_suggest_nothing(raw):
    assert core.suggest_paths(raw) == []


def test_suggest_leading_quote(folder):
    assert core.suggest_paths('"%MY_DIR%\\al') == ["%MY_DIR%\\alpha dir\\"]
    assert core.suggest_paths('  "%MY_DIR%\\al') == ["%MY_DIR%\\alpha dir\\"]


@pytest.mark.skipif(not core.IS_WINDOWS, reason="Windows paths")
@pytest.mark.parametrize("head", ["C:\\", "C:/", "\\\\server\\share\\"])
def test_suggest_lists_the_root(monkeypatch, head):
    listed = []

    def fake_scandir(path):
        listed.append(path)
        raise OSError("not probed")

    monkeypatch.setattr(core.os, "scandir", fake_scandir)
    assert core.suggest_paths(head + "a") == []
    assert listed == [head.replace("/", "\\")]


def test_suggest_unreadable_entry(monkeypatch, tmp_path):
    class Entry:
        def __init__(self, name, error=None):
            self.name, self.error = name, error

        def is_dir(self):
            if self.error:
                raise self.error
            return True

    class Listing(list):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    entries = Listing([Entry("locked", PermissionError("denied")), Entry("open")])
    monkeypatch.setattr(core.os, "scandir", lambda path: entries)
    head = str(tmp_path) + os.sep
    assert core.suggest_paths(head) == [f"{head}open{os.sep}", f"{head}locked"]


@pytest.mark.skipif(not core.IS_WINDOWS, reason="Windows hidden attribute")
def test_suggest_includes_hidden(tmp_path):
    hidden = tmp_path / "AppData"
    hidden.mkdir()
    assert core.ctypes.windll.kernel32.SetFileAttributesW(str(hidden), 0x2)
    head = str(tmp_path) + os.sep
    assert core.suggest_paths(head + "app") == [f"{head}AppData{os.sep}"]


@pytest.mark.skipif(not core.IS_WINDOWS, reason="junctions are Windows only")
def test_suggest_junction_is_a_folder(folder):
    core.create_link(core.JUNCTION, str(folder / "jump"), str(folder / "Beta"))
    assert core.suggest_paths("%MY_DIR%\\ju", folders_only=True) == ["%MY_DIR%\\jump\\"]


def test_suggest_symlink_to_folder_is_a_folder(sandbox):
    (sandbox / "real").mkdir()
    os.symlink(sandbox / "real", sandbox / "shortcut", target_is_directory=True)
    head = str(sandbox) + os.sep
    assert core.suggest_paths(head + "sh", folders_only=True) == [f"{head}shortcut{os.sep}"]

def test_find_icon_uses_only_the_users_own_file(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "app_dir", lambda: str(tmp_path))
    assert core.find_icon() is None
    (tmp_path / "icon.ico").write_bytes(b"x")
    assert core.find_icon() == str(tmp_path / "icon.ico")
