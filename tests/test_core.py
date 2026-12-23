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
