import os

import pytest

import core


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

def test_find_icon_prefers_user_file_and_falls_back_to_bundled(monkeypatch, tmp_path):
    app_folder = tmp_path / "src"
    app_folder.mkdir()
    monkeypatch.setattr(core, "app_dir", lambda: str(app_folder))
    monkeypatch.delattr(core.sys, "_MEIPASS", raising=False)
    assert core.find_icon() is None

    bundled = tmp_path / "assets" / "icon.ico"
    bundled.parent.mkdir()
    bundled.write_bytes(b"bundled")
    assert core.find_icon() == str(bundled)

    user_icon = app_folder / "icon.ico"
    user_icon.write_bytes(b"user")
    assert core.find_icon() == str(user_icon)


def test_expand_path_does_not_double_expand(monkeypatch, tmp_path):
    weird = os.path.join(str(tmp_path), "$OTHER")
    monkeypatch.setenv("MY_DIR", weird)
    monkeypatch.setenv("OTHER", "SHOULD_NOT_EXPAND")
    assert core.expand_path("%MY_DIR%/sub") == os.path.abspath(os.path.join(weird, "sub"))


def test_expand_path_relative_option(monkeypatch, tmp_path):
    monkeypatch.setenv("MY_DIR", str(tmp_path))
    assert core.expand_path("../other/file.txt", relative=True) == os.path.normpath("../other/file.txt")
    assert core.expand_path("'%MY_DIR%/a'", relative=True) == os.path.abspath(os.path.join(str(tmp_path), "a"))
    assert core.expand_path("../other/file.txt", relative=False) == os.path.abspath("../other/file.txt")


def test_create_and_retarget_relative_symlink(sandbox):
    a, b = sandbox / "a.txt", sandbox / "b.txt"
    a.write_text("A")
    b.write_text("B")
    link = sandbox / "sub" / "rel.txt"
    rel_a = os.path.join("..", "a.txt")
    rel_b = os.path.join("..", "b.txt")

    core.create_link(core.SYMLINK, str(link), rel_a)
    info = core.describe_link(str(link))
    assert info is not None and info.kind == core.SYMLINK and not info.broken
    assert info.target == rel_a and link.read_text() == "A"

    core.retarget(str(link), core.SYMLINK, rel_b)
    info2 = core.describe_link(str(link))
    assert info2 is not None and not info2.broken
    assert info2.target == rel_b and link.read_text() == "B"


def test_create_link_validation(tmp_path):
    folder = tmp_path / "dir"
    folder.mkdir()
    file_ = tmp_path / "file.txt"
    file_.write_text("x")

    with pytest.raises(core.LinkError):
        core.create_link(core.SYMLINK, "", str(file_))
    with pytest.raises(core.LinkError):
        core.create_link(core.HARDLINK, str(tmp_path / "hl"), str(folder))
    with pytest.raises(core.LinkError):
        core.create_link(core.JUNCTION, str(tmp_path / "jn"), str(file_))


def test_retarget_validation_and_rollback(sandbox, monkeypatch):
    a, b = sandbox / "a.txt", sandbox / "b.txt"
    a.write_text("A")
    b.write_text("B")
    link = sandbox / "l.txt"
    core.create_link(core.SYMLINK, str(link), str(a))

    with pytest.raises(core.LinkError):
        core.retarget(str(link), core.SYMLINK, "   ")
    with pytest.raises(core.LinkError):
        core.retarget(str(link), core.HARDLINK, str(b))
    with pytest.raises(core.LinkError):
        core.retarget(str(link), core.JUNCTION, str(sandbox / "missing_dir"))
    with pytest.raises(core.LinkError):
        core.retarget(str(a), core.SYMLINK, str(b))

    # Rollback: if deleting the original link fails, the temp link is cleaned up.
    real_delete = core.delete_link

    def fail_on_original(path):
        if os.path.normpath(path) == os.path.normpath(str(link)):
            raise PermissionError("locked")
        return real_delete(path)

    monkeypatch.setattr(core, "delete_link", fail_on_original)
    with pytest.raises(PermissionError):
        core.retarget(str(link), core.SYMLINK, str(b))
    assert link.read_text() == "A"
    assert [p.name for p in sandbox.iterdir() if ".new-" in p.name] == []


def test_strip_extended_prefix():
    assert core.strip_extended_prefix(r"\\?\C:\foo\bar") == r"C:\foo\bar"
    assert core.strip_extended_prefix(r"\\?\UNC\server\share\x") == r"\\server\share\x"
    assert core.strip_extended_prefix(r"\??\D:\data") == r"D:\data"
    assert core.strip_extended_prefix(r"C:\plain") == r"C:\plain"


def test_describe_link_ignores_volume_mount_points(monkeypatch):
    class FakeStat:
        st_reparse_tag = core.IO_REPARSE_TAG_MOUNT_POINT
        st_mode = 0o040755
        st_nlink = 1
        st_file_attributes = core.FILE_ATTRIBUTE_DIRECTORY

    monkeypatch.setattr(core.os, "lstat", lambda _p: FakeStat())
    monkeypatch.setattr(core.os, "readlink", lambda _p: r"\??\Volume{11111111-2222-3333-4444-555555555555}\\")
    assert core.describe_link(r"C:\mounted") is None


def test_build_junction_buffer():
    import struct

    target = r"C:\A&B\folder with spaces"
    buf = core._build_junction_buffer(target)
    tag, data_len, reserved, sub_off, sub_len, print_off, print_len = struct.unpack("<LHHHHHH", buf[:16])
    assert tag == core.IO_REPARSE_TAG_MOUNT_POINT
    assert reserved == 0
    assert data_len == len(buf) - 8
    path_buf = buf[16:]
    assert path_buf[sub_off:sub_off + sub_len].decode("utf-16-le") == "\\??\\" + target
    assert path_buf[print_off:print_off + print_len].decode("utf-16-le") == target


def test_needs_elevation():
    if not core.IS_WINDOWS:
        assert not core.needs_elevation(PermissionError("denied"))
        return
    assert core.needs_elevation(PermissionError("denied"))
    err_priv = OSError("priv")
    err_priv.winerror = core.ERROR_PRIVILEGE_NOT_HELD
    assert core.needs_elevation(err_priv)
    err_other = OSError("other")
    err_other.winerror = 2
    assert not core.needs_elevation(err_other)


def test_job_main_success_and_errors(sandbox, tmp_path):
    import base64
    import json

    a = sandbox / "a.txt"
    a.write_text("ok")
    link = sandbox / "via_job.txt"
    result_file = tmp_path / "res.txt"
    payload = base64.urlsafe_b64encode(
        json.dumps({"op": "create", "kind": core.SYMLINK, "link": str(link), "target": str(a)}).encode()
    ).decode("ascii")
    assert core.job_main(["--job", payload, "--result", str(result_file)]) == 0
    assert link.is_symlink() and result_file.read_text() == ""

    # delete_many removes links cleanly
    del_payload = base64.urlsafe_b64encode(
        json.dumps({"op": "delete_many", "paths": [str(link)]}).encode()
    ).decode("ascii")
    assert core.job_main(["--job", del_payload, "--result", str(result_file)]) == 0
    assert not link.exists()

    # malformed CLI args return non-zero without raising uncaught exceptions
    assert core.job_main(["--job"]) == 1
    assert core.job_main(["--result"]) == 1
    assert core.job_main(["--job", "not-valid-b64", "--result", str(result_file)]) == 1
    assert result_file.read_text().strip() != ""


@pytest.mark.skipif(not core.IS_WINDOWS, reason="junctions are Windows only")
def test_junction_with_special_chars(tmp_path):
    target = tmp_path / "A&B"
    target.mkdir()
    (target / "inside.txt").write_text("hello")
    link = tmp_path / "J&Link"
    try:
        core.create_link(core.JUNCTION, str(link), str(target))
    except PermissionError:
        pytest.skip("junction creation not permitted in this environment")
    info = core.describe_link(str(link))
    assert info is not None and info.kind == core.JUNCTION and not info.broken
    assert (link / "inside.txt").read_text() == "hello"
    core.delete_link(str(link))
    assert not link.exists() and (target / "inside.txt").exists()
