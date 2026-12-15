"""
Symlink Creator - create Windows symbolic links from a small GUI.

* Supports environment variables such as %LOCALAPPDATA% in both paths.
* Creates the link's parent folder if it is missing (never the target).
* Re-launches itself as administrator when Windows denies access.
* The window icon can be changed at runtime (see README.md).
"""
import argparse
import ctypes
import json
import os
import re
import subprocess
import sys
import tempfile

APP_NAME = "Symlink Creator"
APP_VERSION = "1.0.0"
APP_DESCRIPTION = (
    "Create file or folder symbolic links. Paths may contain environment "
    "variables such as %LOCALAPPDATA%. The link's folder is created if it "
    "does not exist (the target is never created). If Windows denies "
    "access, the app asks for administrator rights and retries."
)

ERROR_ACCESS_DENIED = 5
ERROR_PRIVILEGE_NOT_HELD = 1314
ERROR_CANCELLED = 1223


class LinkError(Exception):
    """A problem the user can fix (bad path, link already exists, ...)."""


# --------------------------------------------------------------------------
# Core logic (no GUI)
# --------------------------------------------------------------------------
def expand(path: str) -> str:
    """Expand %VARS% (and ~) and normalise. Raises LinkError if a variable is unknown."""
    path = path.strip().strip('"')
    if not path:
        raise LinkError("Path is empty.")
    expanded = os.path.expanduser(os.path.expandvars(path))
    unresolved = re.findall(r"%[^%\\/:*?\"<>|]+%", expanded)
    if unresolved:
        raise LinkError("Unknown environment variable: " + ", ".join(unresolved))
    expanded = os.path.normpath(expanded)
    if not os.path.isabs(expanded):
        raise LinkError(f"Path must be absolute (full path or start with a variable):\n{expanded}")
    return expanded


def resolve(link_raw: str, target_raw: str, kind: str):
    """Expand both paths and decide whether the target is a folder.

    Expansion happens here, in the *current user's* process, so that an
    elevated helper running as another admin account still uses the right paths.
    """
    link = expand(link_raw)
    target = expand(target_raw)
    if os.path.normcase(link) == os.path.normcase(target):
        raise LinkError("Link and target are the same path.")
    if kind == "folder":
        is_dir = True
    elif kind == "file":
        is_dir = False
    elif os.path.isdir(target):
        is_dir = True
    elif os.path.exists(target):
        is_dir = False
    else:
        raise LinkError(
            "The target does not exist, so its type can't be detected.\n"
            "Choose 'File' or 'Folder' as the target type."
        )
    return link, target, is_dir


def make_link(link: str, target: str, is_dir: bool) -> None:
    """Create the link; only the link's parent folder is created, never the target."""
    if os.path.lexists(link):
        raise LinkError(f"Something already exists at the link path:\n{link}")
    parent = os.path.dirname(link)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    os.symlink(target, link, target_is_directory=is_dir)


def needs_admin(exc: OSError) -> bool:
    return isinstance(exc, PermissionError) or getattr(exc, "winerror", None) in (
        ERROR_ACCESS_DENIED,
        ERROR_PRIVILEGE_NOT_HELD,
    )


# --------------------------------------------------------------------------
# Elevation
# --------------------------------------------------------------------------
def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def run_elevated(link: str, target: str, is_dir: bool, pump=None) -> None:
    """Run the job in an elevated copy of this program and wait for it.

    `pump` is called regularly while waiting so the GUI stays responsive.
    """
    from ctypes import wintypes

    class SHELLEXECUTEINFOW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong),
            ("hwnd", wintypes.HWND), ("lpVerb", wintypes.LPCWSTR),
            ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
            ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int),
            ("hInstApp", wintypes.HINSTANCE), ("lpIDList", ctypes.c_void_p),
            ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
            ("dwHotKey", wintypes.DWORD), ("hIcon", wintypes.HANDLE),
            ("hProcess", wintypes.HANDLE),
        ]

    SEE_MASK_NOCLOSEPROCESS = 0x40
    kernel32 = ctypes.windll.kernel32
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    fd, result_file = tempfile.mkstemp(prefix="symlink_result_", suffix=".json")
    os.close(fd)
    worker_args = [
        "--worker", "--link", link, "--target", target,
        "--kind", "folder" if is_dir else "file", "--result", result_file,
    ]
    if getattr(sys, "frozen", False):
        exe, args = sys.executable, worker_args
    else:
        exe, args = sys.executable, [os.path.abspath(__file__)] + worker_args

    info = SHELLEXECUTEINFOW()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = SEE_MASK_NOCLOSEPROCESS
    info.lpVerb = "runas"
    info.lpFile = exe
    info.lpParameters = subprocess.list2cmdline(args)
    info.nShow = 0  # hidden

    try:
        if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(info)):
            if ctypes.GetLastError() == ERROR_CANCELLED:
                raise LinkError("Administrator permission was declined.")
            raise ctypes.WinError()
        while kernel32.WaitForSingleObject(info.hProcess, 100) == 0x102:  # WAIT_TIMEOUT
            if pump:
                pump()
        code = wintypes.DWORD(1)
        kernel32.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
        kernel32.CloseHandle(info.hProcess)
        try:
            with open(result_file, encoding="utf-8") as fh:
                result = json.load(fh)
        except Exception:
            result = {"ok": code.value == 0, "message": "The elevated helper returned no details."}
        if not result.get("ok"):
            raise LinkError(result.get("message", "Unknown error in elevated helper."))
    finally:
        try:
            os.remove(result_file)
        except OSError:
            pass


def worker_main() -> int:
    """Headless entry point used by the elevated copy."""
    p = argparse.ArgumentParser()
    p.add_argument("--worker", action="store_true")
    p.add_argument("--link", required=True)
    p.add_argument("--target", required=True)
    p.add_argument("--kind", choices=["file", "folder"], required=True)
    p.add_argument("--result", required=True)
    a = p.parse_args()
    try:
        make_link(a.link, a.target, a.kind == "folder")
        out = {"ok": True, "message": "Link created."}
    except Exception as exc:  # report everything back to the parent
        out = {"ok": False, "message": str(exc)}
    with open(a.result, "w", encoding="utf-8") as fh:
        json.dump(out, fh)
    return 0 if out["ok"] else 1


# --------------------------------------------------------------------------
# Settings & resources
# --------------------------------------------------------------------------
def app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def resource_path(name: str) -> str:
    base = getattr(sys, "_MEIPASS", app_dir())
    return os.path.join(base, name)


def settings_path() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "SymlinkCreator", "settings.json")


def load_settings() -> dict:
    try:
        with open(settings_path(), encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def save_settings(data: dict) -> None:
    try:
        os.makedirs(os.path.dirname(settings_path()), exist_ok=True)
        with open(settings_path(), "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
    except OSError:
        pass


# --------------------------------------------------------------------------
# GUI
# --------------------------------------------------------------------------
def run_gui() -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    class App(tk.Tk):
        def __init__(self):
            super().__init__()
            self.title(f"{APP_NAME} {APP_VERSION}")
            self.minsize(680, 430)
            self.settings = load_settings()
            self._icon_ref = None
            self.apply_icon()

            self.link_var = tk.StringVar()
            self.target_var = tk.StringVar()
            self.kind_var = tk.StringVar(value="auto")
            self.status_var = tk.StringVar(value="Ready.")
            self.preview_var = tk.StringVar()

            self.build_ui()
            for v in (self.link_var, self.target_var, self.kind_var):
                v.trace_add("write", lambda *_: self.update_preview())
            self.update_preview()

        # ---- icon ------------------------------------------------------
        def _set_icon(self, path: str) -> None:
            if path.lower().endswith(".ico"):
                self.iconbitmap(default=path)
            else:
                self._icon_ref = tk.PhotoImage(file=path)
                self.iconphoto(True, self._icon_ref)

        def apply_icon(self) -> bool:
            for p in (self.settings.get("icon_path"), os.path.join(app_dir(), "icon.ico"), resource_path("icon.ico")):
                if p and os.path.isfile(p):
                    try:
                        self._set_icon(p)
                        return True
                    except tk.TclError:
                        continue
            return False

        def change_icon(self) -> None:
            path = filedialog.askopenfilename(
                title="Choose an icon",
                filetypes=[("Icon / image", "*.ico *.png *.gif"), ("All files", "*.*")],
            )
            if not path:
                return
            try:
                self._set_icon(path)
            except tk.TclError:
                messagebox.showerror(APP_NAME, "That file can't be used as an icon. Use .ico, .png or .gif.")
                return
            self.settings["icon_path"] = path
            save_settings(self.settings)
            self.status_var.set("Icon changed.")

        def reset_icon(self) -> None:
            self.settings.pop("icon_path", None)
            save_settings(self.settings)
            self.apply_icon()
            self.status_var.set("Icon reset.")

        # ---- layout ----------------------------------------------------
        def build_ui(self) -> None:
            pad = {"padx": 10, "pady": 4}
            root = ttk.Frame(self, padding=10)
            root.pack(fill="both", expand=True)
            root.columnconfigure(1, weight=1)

            ttk.Label(root, text=APP_NAME, font=("Segoe UI", 15, "bold")).grid(row=0, column=0, columnspan=3, sticky="w", **pad)
            desc = ttk.Label(root, text=APP_DESCRIPTION, wraplength=620, justify="left")
            desc.grid(row=1, column=0, columnspan=3, sticky="we", **pad)
            root.bind("<Configure>", lambda e: desc.configure(wraplength=max(300, e.width - 40)))

            ttk.Label(root, text="Link path:").grid(row=2, column=0, sticky="e", **pad)
            ttk.Entry(root, textvariable=self.link_var).grid(row=2, column=1, sticky="we", **pad)
            ttk.Button(root, text="Browse…", command=self.browse_link).grid(row=2, column=2, **pad)
            ttk.Label(root, text="Where the link will be created, including its name.", foreground="#666").grid(row=3, column=1, sticky="w", padx=10)

            ttk.Label(root, text="Target path:").grid(row=4, column=0, sticky="e", **pad)
            ttk.Entry(root, textvariable=self.target_var).grid(row=4, column=1, sticky="we", **pad)
            tb = ttk.Frame(root)
            tb.grid(row=4, column=2, **pad)
            ttk.Button(tb, text="File…", command=self.browse_target_file).pack(side="left")
            ttk.Button(tb, text="Folder…", command=self.browse_target_folder).pack(side="left", padx=(4, 0))
            ttk.Label(root, text="What the link points to. Example: %LOCALAPPDATA%\\MyApp", foreground="#666").grid(row=5, column=1, sticky="w", padx=10)

            ttk.Label(root, text="Target type:").grid(row=6, column=0, sticky="e", **pad)
            kf = ttk.Frame(root)
            kf.grid(row=6, column=1, sticky="w", **pad)
            for text, val in (("Auto-detect", "auto"), ("File", "file"), ("Folder", "folder")):
                ttk.Radiobutton(kf, text=text, value=val, variable=self.kind_var).pack(side="left", padx=(0, 12))

            box = ttk.LabelFrame(root, text="Resolved paths")
            box.grid(row=7, column=0, columnspan=3, sticky="we", padx=10, pady=8)
            self.preview_lbl = ttk.Label(box, textvariable=self.preview_var, justify="left", wraplength=620)
            self.preview_lbl.pack(fill="x", padx=8, pady=6)

            bar = ttk.Frame(root)
            bar.grid(row=8, column=0, columnspan=3, sticky="we", padx=10, pady=6)
            ttk.Button(bar, text="Create link", command=self.create).pack(side="left")
            ttk.Button(bar, text="Change icon…", command=self.change_icon).pack(side="right")
            ttk.Button(bar, text="Reset icon", command=self.reset_icon).pack(side="right", padx=6)

            ttk.Label(root, textvariable=self.status_var, relief="sunken", anchor="w").grid(row=9, column=0, columnspan=3, sticky="we", padx=10, pady=(6, 0))

        # ---- helpers ---------------------------------------------------
        def browse_link(self) -> None:
            p = filedialog.asksaveasfilename(title="Link path (choose folder, type the link name)", confirmoverwrite=False)
            if p:
                self.link_var.set(os.path.normpath(p))

        def browse_target_file(self) -> None:
            p = filedialog.askopenfilename(title="Target file")
            if p:
                self.target_var.set(os.path.normpath(p))
                self.kind_var.set("auto")

        def browse_target_folder(self) -> None:
            p = filedialog.askdirectory(title="Target folder")
            if p:
                self.target_var.set(os.path.normpath(p))
                self.kind_var.set("auto")

        def update_preview(self) -> None:
            lines = []
            for label, raw in (("Link  ", self.link_var.get()), ("Target", self.target_var.get())):
                if not raw.strip():
                    lines.append(f"{label}: —")
                    continue
                try:
                    lines.append(f"{label}: {expand(raw)}")
                except LinkError as exc:
                    lines.append(f"{label}: ⚠ {str(exc).splitlines()[0]}")
            self.preview_var.set("\n".join(lines))

        def create(self) -> None:
            try:
                link, target, is_dir = resolve(self.link_var.get(), self.target_var.get(), self.kind_var.get())
            except LinkError as exc:
                messagebox.showerror(APP_NAME, str(exc))
                return
            try:
                make_link(link, target, is_dir)
            except LinkError as exc:
                messagebox.showerror(APP_NAME, str(exc))
                self.status_var.set("Failed.")
                return
            except OSError as exc:
                if needs_admin(exc) and not is_admin():
                    self.status_var.set("Access denied — asking for administrator rights…")
                    self.update_idletasks()
                    try:
                        run_elevated(link, target, is_dir, pump=self.update)
                    except LinkError as inner:
                        messagebox.showerror(APP_NAME, str(inner))
                        self.status_var.set("Failed.")
                        return
                    except OSError as inner:
                        messagebox.showerror(APP_NAME, f"Could not start the elevated helper:\n{inner}")
                        self.status_var.set("Failed.")
                        return
                else:
                    messagebox.showerror(APP_NAME, f"Could not create the link:\n{exc}")
                    self.status_var.set("Failed.")
                    return
            self.status_var.set(f"Created: {link}  →  {target}")
            messagebox.showinfo(APP_NAME, f"Link created:\n{link}\n→ {target}")

    App().mainloop()


def main() -> None:
    if "--worker" in sys.argv:
        sys.exit(worker_main())
    run_gui()


if __name__ == "__main__":
    main()
