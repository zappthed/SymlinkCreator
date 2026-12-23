"""Core logic for Symlink Creator.

This module deliberately has no GUI imports so it can be unit-tested and
reused from scripts.  It covers:

* environment-variable / ``~`` expansion for paths
* creating symbolic links, hard links and junctions
* scanning a directory tree for existing links
* retargeting / deleting links
* re-running an operation elevated (UAC) when access is denied
"""
from __future__ import annotations

import base64
import ctypes
import errno
import heapq
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import uuid
from dataclasses import dataclass
from typing import Callable, Iterator, Optional

APP_NAME = "Symlink Creator"
APP_VERSION = "1.0.0"
IS_WINDOWS = os.name == "nt"

SYMLINK = "symlink"
HARDLINK = "hardlink"
JUNCTION = "junction"
KIND_LABELS = {SYMLINK: "Symbolic Link", HARDLINK: "Hard Link", JUNCTION: "Junction"}

IO_REPARSE_TAG_SYMLINK = 0xA000000C
IO_REPARSE_TAG_MOUNT_POINT = 0xA0000003
FILE_ATTRIBUTE_DIRECTORY = 0x10
ERROR_ACCESS_DENIED = 5
ERROR_NOT_SAME_DEVICE = 17
ERROR_PRIVILEGE_NOT_HELD = 1314
ERROR_CANCELLED = 1223
CREATE_NO_WINDOW = 0x08000000


class LinkError(Exception):
    """A problem with the user's input or the file system, with a readable message."""


@dataclass
class LinkInfo:
    path: str
    kind: str
    target: str
    broken: bool = False
    is_dir: bool = False
    nlink: int = 1


# --------------------------------------------------------------------------- #
# Sorting
# --------------------------------------------------------------------------- #
_DIGITS = re.compile(r"(\d+)")


def natural_key(text: str) -> tuple:
    """Sort key that ignores case and compares runs of digits as numbers."""
    # Splitting on a captured group alternates text and digits, always starting
    # with text, so two keys never compare a number with a string.
    parts = _DIGITS.split(text.casefold())
    return tuple(int(part) if i % 2 else part for i, part in enumerate(parts))


# --------------------------------------------------------------------------- #
# Paths
# --------------------------------------------------------------------------- #
_PS_ENV = re.compile(r"\$env:([A-Za-z_][A-Za-z0-9_]*)", re.IGNORECASE)
_PERCENT = re.compile(r"%([^%\\/]+)%")
_DOLLAR = re.compile(r"\$(?:\{([^}]+)\}|([A-Za-z_][A-Za-z0-9_]*))")


def _lookup(name: str) -> Optional[str]:
    value = os.environ.get(name)
    if value is None:
        value = os.environ.get(name.upper())
    if value is None and name.upper() == "HOME":
        value = os.environ.get("USERPROFILE") or os.path.expanduser("~")
    return value


def expand_path(raw: str) -> str:
    """Expand ``%VAR%``, ``$VAR``, ``${VAR}``, ``$env:VAR`` and a leading ``~``.

    ``$HOME`` falls back to the user profile folder on Windows.  Unknown
    variables are left untouched.  The result is an absolute, normalised path.
    """
    text = (raw or "").strip().strip('"').strip("'").strip()
    if not text:
        return ""
    text = _PS_ENV.sub(lambda m: _lookup(m.group(1)) or m.group(0), text)
    text = _PERCENT.sub(lambda m: _lookup(m.group(1)) or m.group(0), text)
    text = _DOLLAR.sub(lambda m: _lookup(m.group(1) or m.group(2)) or m.group(0), text)
    if text == "~" or text.startswith(("~/", "~\\")):
        text = os.path.expanduser("~") + text[1:]
    return os.path.abspath(os.path.normpath(text))


def suggest_paths(raw: str, folders_only: bool = False, limit: int = 10) -> list[str]:
    """Names on disk that complete the path being typed, folders first.

    Each result keeps the typed text up to its last separator, so variables
    stay as written.  Anything that cannot be listed gives no suggestions.
    """
    text = (raw or "").lstrip().lstrip("\"'").lstrip()
    cut = max(text.rfind("\\"), text.rfind("/")) + 1
    if not cut:
        return []
    head, prefix = text[:cut], text[cut:].casefold()

    def matches(entries) -> Iterator[tuple[bool, str]]:
        for entry in entries:
            if not entry.name.casefold().startswith(prefix):
                continue
            try:
                is_dir = entry.is_dir()  # follows symlinks; a junction always counts as a folder
            except OSError:
                is_dir = False
            if is_dir or not folders_only:
                yield is_dir, entry.name

    try:
        with os.scandir(expand_path(head)) as entries:
            best = heapq.nsmallest(limit, matches(entries), key=lambda m: (not m[0], natural_key(m[1])))
    except (OSError, ValueError):
        return []
    return [head + name + (head[-1] if is_dir else "") for is_dir, name in best]


def strip_extended_prefix(path: str) -> str:
    if path.startswith("\\\\?\\UNC\\"):
        return "\\\\" + path[8:]
    if path.startswith("\\\\?\\") or path.startswith("\\??\\"):
        return path[4:]
    return path


# --------------------------------------------------------------------------- #
# Admin helpers
# --------------------------------------------------------------------------- #
def is_admin() -> bool:
    if IS_WINDOWS:
        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
    return hasattr(os, "geteuid") and os.geteuid() == 0


def needs_elevation(exc: BaseException) -> bool:
    if not IS_WINDOWS:
        return False
    return isinstance(exc, PermissionError) or getattr(exc, "winerror", None) in (
        ERROR_ACCESS_DENIED,
        ERROR_PRIVILEGE_NOT_HELD,
    )


# --------------------------------------------------------------------------- #
# Describe / scan
# --------------------------------------------------------------------------- #
def describe_link(path: str, include_hardlinks: bool = True, st: Optional[os.stat_result] = None) -> Optional[LinkInfo]:
    """Return LinkInfo if *path* is a symlink / junction (or hard link), else None."""
    try:
        st = st or os.lstat(path)
    except OSError:
        return None

    tag = getattr(st, "st_reparse_tag", 0)
    if tag == IO_REPARSE_TAG_MOUNT_POINT:
        kind = JUNCTION
    elif tag == IO_REPARSE_TAG_SYMLINK or stat.S_ISLNK(st.st_mode):
        kind = SYMLINK
    elif include_hardlinks and stat.S_ISREG(st.st_mode) and st.st_nlink > 1:
        return LinkInfo(path, HARDLINK, f"{st.st_nlink} names share this file", False, False, st.st_nlink)
    else:
        return None

    try:
        raw = os.readlink(path)
    except OSError:
        raw = ""
    target = strip_extended_prefix(raw)
    resolved = target if os.path.isabs(target) else os.path.join(os.path.dirname(path), target)
    broken = not os.path.exists(resolved)
    if IS_WINDOWS:
        is_dir = bool(getattr(st, "st_file_attributes", 0) & FILE_ATTRIBUTE_DIRECTORY)
    else:
        is_dir = os.path.isdir(path)
    return LinkInfo(path, kind, target, broken, is_dir)


def iter_links(
    root: str,
    recursive: bool = True,
    include_hardlinks: bool = False,
    should_stop: Optional[Callable[[], bool]] = None,
) -> Iterator[LinkInfo]:
    """Yield links below *root*.  Links are never followed, so loops are impossible."""
    stop = should_stop or (lambda: False)
    stack = [root]
    while stack:
        if stop():
            return
        current = stack.pop()
        try:
            with os.scandir(current) as it:
                entries = sorted(it, key=lambda e: e.name.lower())
        except OSError:
            continue
        subdirs = []
        for entry in entries:
            if stop():
                return
            try:
                st = entry.stat(follow_symlinks=False)
                info = describe_link(entry.path, include_hardlinks=False, st=st)
                if info is None and include_hardlinks and stat.S_ISREG(st.st_mode):
                    info = describe_link(entry.path, include_hardlinks=True)
                if info is not None:
                    yield info
                elif recursive and stat.S_ISDIR(st.st_mode):
                    subdirs.append(entry.path)
            except OSError:
                continue
        stack.extend(reversed(subdirs))


# --------------------------------------------------------------------------- #
# Create / delete / retarget
# --------------------------------------------------------------------------- #
def _make_junction(link: str, target: str) -> None:
    result = subprocess.run(
        ["cmd", "/c", "mklink", "/J", link, target],
        capture_output=True,
        text=True,
        creationflags=CREATE_NO_WINDOW,
    )
    if result.returncode != 0:
        message = (result.stderr or result.stdout or "").strip()
        lowered = message.lower()
        if "denied" in lowered or "privilege" in lowered:
            raise PermissionError(message)
        raise LinkError(message or "mklink failed to create the junction.")


def _make_link(kind: str, link: str, target: str, is_dir: Optional[bool]) -> None:
    if kind == SYMLINK:
        os.symlink(target, link, target_is_directory=bool(is_dir))
    elif kind == HARDLINK:
        try:
            os.link(target, link)
        except OSError as exc:
            if getattr(exc, "winerror", None) == ERROR_NOT_SAME_DEVICE or exc.errno == errno.EXDEV:
                raise LinkError("A hard link must be on the same drive/volume as its target.") from exc
            raise
    elif kind == JUNCTION:
        _make_junction(link, target)
    else:
        raise LinkError(f"Unknown link type: {kind}")


def create_link(kind: str, link: str, target: str, is_dir: Optional[bool] = None) -> None:
    """Create a link.  Missing parent folders of *link* are created; *target* never is."""
    if not link or not target:
        raise LinkError("Both the link path and the target path are required.")
    if os.path.lexists(link):
        raise LinkError(f"Something already exists at the link path:\n{link}")

    target_exists = os.path.exists(target)
    if kind in (HARDLINK, JUNCTION) and not target_exists:
        raise LinkError(
            f"The target does not exist:\n{target}\n\n"
            "This tool only creates the link's folder, never the target."
        )
    if kind == HARDLINK and os.path.isdir(target):
        raise LinkError("Hard links can only point to files, not folders.")
    if kind == JUNCTION and not os.path.isdir(target):
        raise LinkError("Junctions can only point to folders.")
    if kind == SYMLINK and is_dir is None:
        is_dir = os.path.isdir(target)

    parent = os.path.dirname(link)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)

    _make_link(kind, link, target, is_dir)


def delete_link(path: str) -> None:
    """Remove a link itself (never the target).  Refuses to touch real folders/files."""
    info = describe_link(path, include_hardlinks=True)
    if info is None:
        raise LinkError(f"Not a link, refusing to delete:\n{path}")
    st = os.lstat(path)
    if info.kind != HARDLINK and IS_WINDOWS and getattr(st, "st_file_attributes", 0) & FILE_ATTRIBUTE_DIRECTORY:
        os.rmdir(path)
    else:
        os.unlink(path)


def retarget(path: str, new_kind: str, new_target: str, is_dir: Optional[bool] = None) -> None:
    """Point an existing symlink/junction at a new target.

    The replacement is created under a temporary name first, so if creating it
    fails (e.g. missing privileges) the original link is left untouched.
    """
    info = describe_link(path, include_hardlinks=True)
    if info is None or info.kind == HARDLINK:
        raise LinkError("Only symbolic links and junctions can be edited.")
    if new_kind == HARDLINK:
        raise LinkError("Cannot convert a link into a hard link.")
    if new_kind == JUNCTION and not os.path.isdir(new_target):
        raise LinkError("Junctions can only point to existing folders.")
    if new_kind == SYMLINK and is_dir is None:
        is_dir = os.path.isdir(new_target) if os.path.exists(new_target) else info.is_dir

    tmp = f"{path}.new-{uuid.uuid4().hex[:8]}"
    _make_link(new_kind, tmp, new_target, is_dir)
    try:
        delete_link(path)
        os.rename(tmp, path)
    except Exception:
        if os.path.lexists(path):  # original still there -> drop the temp link
            try:
                delete_link(tmp)
            except Exception:
                pass
        raise


# --------------------------------------------------------------------------- #
# Jobs + elevation
# --------------------------------------------------------------------------- #
def execute_job(job: dict) -> None:
    op = job.get("op")
    if op == "create":
        create_link(job["kind"], job["link"], job["target"], job.get("is_dir"))
    elif op == "delete":
        delete_link(job["path"])
    elif op == "retarget":
        retarget(job["path"], job["new_kind"], job["target"], job.get("is_dir"))
    else:
        raise LinkError(f"Unknown operation: {op}")


def run_job(job: dict, allow_elevation: bool = True) -> bool:
    """Run *job*; on "access denied" re-run it elevated.  Returns True if elevation was used."""
    try:
        execute_job(job)
        return False
    except LinkError:
        raise
    except OSError as exc:
        if allow_elevation and needs_elevation(exc) and not is_admin():
            run_elevated(job)
            return True
        raise


def run_elevated(job: dict) -> None:
    """Re-launch this program with a UAC prompt to perform a single job."""
    if not IS_WINDOWS:
        raise LinkError("Elevation is only available on Windows.")
    from ctypes import wintypes

    result_file = os.path.join(tempfile.gettempdir(), f"symlinkcreator-{uuid.uuid4().hex}.txt")
    payload = base64.urlsafe_b64encode(json.dumps(job).encode("utf-8")).decode("ascii")
    args = f'--job {payload} --result "{result_file}"'
    if getattr(sys, "frozen", False):
        program, params = sys.executable, args
    else:
        program = sys.executable
        pythonw = os.path.join(os.path.dirname(program), "pythonw.exe")
        if os.path.exists(pythonw):
            program = pythonw
        params = f'"{os.path.abspath(sys.argv[0])}" {args}'

    class SHELLEXECUTEINFOW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("fMask", ctypes.c_ulong),
            ("hwnd", wintypes.HWND),
            ("lpVerb", wintypes.LPCWSTR),
            ("lpFile", wintypes.LPCWSTR),
            ("lpParameters", wintypes.LPCWSTR),
            ("lpDirectory", wintypes.LPCWSTR),
            ("nShow", ctypes.c_int),
            ("hInstApp", wintypes.HINSTANCE),
            ("lpIDList", ctypes.c_void_p),
            ("lpClass", wintypes.LPCWSTR),
            ("hkeyClass", wintypes.HKEY),
            ("dwHotKey", wintypes.DWORD),
            ("hIconOrMonitor", wintypes.HANDLE),
            ("hProcess", wintypes.HANDLE),
        ]

    info = SHELLEXECUTEINFOW()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = 0x00000040  # SEE_MASK_NOCLOSEPROCESS
    info.lpVerb = "runas"
    info.lpFile = program
    info.lpParameters = params
    info.nShow = 0  # SW_HIDE

    kernel32 = ctypes.windll.kernel32
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(info)):
        if ctypes.GetLastError() == ERROR_CANCELLED:
            raise LinkError("Administrator permission was not granted (the UAC prompt was cancelled).")
        raise LinkError("Could not start the elevated helper process.")

    kernel32.WaitForSingleObject(info.hProcess, 0xFFFFFFFF)
    code = wintypes.DWORD(1)
    kernel32.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
    kernel32.CloseHandle(info.hProcess)

    message = ""
    try:
        with open(result_file, "r", encoding="utf-8") as fh:
            message = fh.read().strip()
        os.remove(result_file)
    except OSError:
        pass
    if code.value != 0:
        raise LinkError(message or f"The elevated operation failed (exit code {code.value}).")


def job_main(argv: list[str]) -> int:
    """Entry point of the elevated helper: ``--job <base64 json> [--result <file>]``."""
    result_file = argv[argv.index("--result") + 1] if "--result" in argv else None
    message, code = "", 0
    try:
        job = json.loads(base64.urlsafe_b64decode(argv[argv.index("--job") + 1]).decode("utf-8"))
        execute_job(job)
    except Exception as exc:  # report anything back to the parent window
        code, message = 1, str(exc) or exc.__class__.__name__
    if result_file:
        try:
            with open(result_file, "w", encoding="utf-8") as fh:
                fh.write(message)
        except OSError:
            pass
    return code


# --------------------------------------------------------------------------- #
# Icon lookup (replaceable)
# --------------------------------------------------------------------------- #
def app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def find_icon() -> Optional[str]:
    """Look for ``icon.ico`` next to the exe first (user-replaceable), then the bundled one."""
    candidates = [os.path.join(app_dir(), "icon.ico")]
    bundled = getattr(sys, "_MEIPASS", None)
    if bundled:
        candidates.append(os.path.join(bundled, "assets", "icon.ico"))
    candidates.append(os.path.join(app_dir(), "..", "assets", "icon.ico"))
    for path in candidates:
        if os.path.isfile(path):
            return os.path.abspath(path)
    return None
