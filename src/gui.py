"""Tkinter GUI for Symlink Creator."""
from __future__ import annotations

import bisect
import os
import queue
import subprocess
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import core
import theme
from core import HARDLINK, JUNCTION, KIND_LABELS, SYMLINK, LinkError
from path_entry import PathEntry

HINTS = {
    SYMLINK: "Points to a file or folder. Windows needs Administrator rights (or Developer Mode) "
             "to create these; the app asks for elevation automatically when access is denied.",
    HARDLINK: "A second name for the same file. Files only, and the link must be on the same "
              "drive as the target.",
    JUNCTION: "A folder-to-folder link using an absolute path. Works across local drives and "
              "normally does not need Administrator rights.",
}


def _fmt_error(exc: Exception) -> str:
    return str(exc) or exc.__class__.__name__


class CreateTab(ttk.Frame):
    def __init__(self, master):
        super().__init__(master, padding=14)
        self.kind = tk.StringVar(value=SYMLINK)
        self.link_var = tk.StringVar()
        self.target_var = tk.StringVar()
        self.columnconfigure(1, weight=1)
        self.rowconfigure(8, weight=1)

        ttk.Label(self, text="Link type").grid(row=0, column=0, sticky="w", pady=(0, 4))
        box = ttk.Frame(self)
        box.grid(row=0, column=1, columnspan=2, sticky="w")
        for kind in (SYMLINK, HARDLINK, JUNCTION):
            ttk.Radiobutton(box, text=KIND_LABELS[kind], value=kind, variable=self.kind,
                            command=self._update_hint).pack(side="left", padx=(0, 18))
        self.hint = ttk.Label(self, wraplength=720, style="Hint.TLabel", justify="left")
        self.hint.grid(row=1, column=1, columnspan=2, sticky="w", pady=(0, 12))

        ttk.Label(self, text="Link (new)").grid(row=2, column=0, sticky="w", padx=(0, 10))
        PathEntry(self, textvariable=self.link_var).grid(row=2, column=1, sticky="ew")
        ttk.Button(self, text="Browse…", command=self._browse_link).grid(row=2, column=2, padx=(6, 0))
        self.link_preview = ttk.Label(self, style="Hint.TLabel")
        self.link_preview.grid(row=3, column=1, columnspan=2, sticky="w", pady=(2, 10))

        ttk.Label(self, text="Target (existing)").grid(row=4, column=0, sticky="w", padx=(0, 10))
        self.target_entry = PathEntry(self, textvariable=self.target_var)
        self.target_entry.grid(row=4, column=1, sticky="ew")
        tbtn = ttk.Frame(self)
        tbtn.grid(row=4, column=2, padx=(6, 0))
        self.target_file_btn = ttk.Button(tbtn, text="File…", command=self._browse_target_file)
        self.target_file_btn.pack(side="left")
        self.target_dir_btn = ttk.Button(tbtn, text="Folder…", command=self._browse_target_dir)
        self.target_dir_btn.pack(side="left", padx=(4, 0))
        self.target_preview = ttk.Label(self, style="Hint.TLabel")
        self.target_preview.grid(row=5, column=1, columnspan=2, sticky="w", pady=(2, 10))

        actions = ttk.Frame(self)
        actions.grid(row=6, column=1, sticky="w", pady=(0, 10))
        ttk.Button(actions, text="Create link", command=self.create).pack(side="left")
        ttk.Button(actions, text="Clear", command=self._clear).pack(side="left", padx=8)

        ttk.Label(self, text="Tip: use %LOCALAPPDATA%, %APPDATA%, $HOME, ${USERPROFILE}, $env:TEMP or ~ in either path.",
                  style="Hint.TLabel").grid(row=7, column=0, columnspan=3, sticky="w", pady=(0, 8))

        logframe = ttk.Frame(self)
        logframe.grid(row=8, column=0, columnspan=3, sticky="nsew")
        logframe.columnconfigure(0, weight=1)
        logframe.rowconfigure(0, weight=1)
        self.log = tk.Text(logframe, height=8, state="disabled", wrap="word", relief="solid", borderwidth=1)
        scroll = ttk.Scrollbar(logframe, command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")

        self.link_var.trace_add("write", lambda *_: self._preview())
        self.target_var.trace_add("write", lambda *_: self._preview())
        self._update_hint()

    # -- helpers --------------------------------------------------------- #
    def _update_hint(self):
        kind = self.kind.get()
        self.hint.configure(text=HINTS[kind])
        self.target_file_btn.configure(state="disabled" if kind == JUNCTION else "normal")
        self.target_dir_btn.configure(state="disabled" if kind == HARDLINK else "normal")
        self.target_entry.folders_only = kind == JUNCTION
        self._preview()

    def _preview(self):
        link_raw = self.link_var.get().strip().strip('"').strip("'").strip()
        link_exp = core.expand_path(link_raw)
        self.link_preview.configure(
            text=f"→ {link_exp}" if link_exp and link_exp != os.path.normpath(link_raw) else ""
        )

        target_raw = self.target_var.get().strip().strip('"').strip("'").strip()
        is_sym = self.kind.get() == SYMLINK
        target_exp = core.expand_path(target_raw, relative=is_sym)
        if not target_exp:
            target_text = ""
        elif is_sym and not os.path.isabs(target_exp) and not os.path.splitdrive(target_exp)[0]:
            if link_exp:
                target_text = f"→ {core.resolve_target(link_exp, target_exp)} (relative)"
            else:
                target_text = f"→ {target_exp} (relative to link folder)"
        elif target_exp != os.path.normpath(target_raw):
            target_text = f"→ {target_exp}"
        else:
            target_text = ""
        self.target_preview.configure(text=target_text)

    def _write(self, message: str):
        self.log.configure(state="normal")
        self.log.insert("end", f"[{time.strftime('%H:%M:%S')}] {message}\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _clear(self):
        self.link_var.set("")
        self.target_var.set("")

    def _browse_link(self):
        parent = core.expand_path(self.link_var.get())
        initial = parent if parent and os.path.isdir(parent) else (os.path.dirname(parent) if parent else "")
        path = filedialog.asksaveasfilename(
            title="Choose the location and name of the new link",
            initialdir=initial if os.path.isdir(initial) else None,
            confirmoverwrite=False,
        )
        if path:
            self.link_var.set(os.path.normpath(path))

    def _browse_target_file(self):
        path = filedialog.askopenfilename(title="Choose the target file")
        if path:
            self.target_var.set(os.path.normpath(path))

    def _browse_target_dir(self):
        path = filedialog.askdirectory(title="Choose the target folder", mustexist=True)
        if path:
            self.target_var.set(os.path.normpath(path))

    # -- action ---------------------------------------------------------- #
    def create(self):
        kind = self.kind.get()
        link = core.expand_path(self.link_var.get())
        target = core.expand_path(self.target_var.get(), relative=(kind == SYMLINK))
        if not link or not target:
            messagebox.showwarning(core.APP_NAME, "Please fill in both the link and the target path.")
            return

        is_dir = None
        resolved = core.resolve_target(link, target) if kind == SYMLINK else target
        if kind == SYMLINK and not os.path.exists(resolved):
            answer = messagebox.askyesnocancel(
                "Target not found",
                f"The target does not exist:\n{resolved}\n\n"
                "It will NOT be created. Create a dangling link anyway?\n\n"
                "Yes = folder link     No = file link     Cancel = abort",
            )
            if answer is None:
                return
            is_dir = bool(answer)

        job = {"op": "create", "kind": kind, "link": link, "target": target, "is_dir": is_dir}
        try:
            elevated = core.run_job(job)
        except LinkError as exc:
            self._write(f"FAILED: {_fmt_error(exc)}")
            messagebox.showerror(core.APP_NAME, _fmt_error(exc))
            return
        except OSError as exc:
            self._write(f"FAILED: {_fmt_error(exc)}")
            messagebox.showerror(core.APP_NAME, f"Could not create the link:\n\n{_fmt_error(exc)}")
            return
        suffix = " (as Administrator)" if elevated else ""
        self._write(f"Created {KIND_LABELS[kind].lower()}{suffix}: {link}  →  {target}")


class EditDialog(tk.Toplevel):
    def __init__(self, master, info: core.LinkInfo):
        super().__init__(master)
        self.title("Edit link")
        self.resizable(True, False)
        self.transient(master.winfo_toplevel())
        self.result = None
        self.kind = tk.StringVar(value=info.kind)
        self.target = tk.StringVar(value=info.target)
        self.columnconfigure(1, weight=1)
        pad = {"padx": 8, "pady": 6}

        ttk.Label(self, text="Link").grid(row=0, column=0, sticky="w", **pad)
        ttk.Label(self, text=info.path).grid(row=0, column=1, columnspan=2, sticky="w", **pad)
        ttk.Label(self, text="Type").grid(row=1, column=0, sticky="w", **pad)
        box = ttk.Frame(self)
        box.grid(row=1, column=1, columnspan=2, sticky="w", **pad)
        for kind in (SYMLINK, JUNCTION):
            ttk.Radiobutton(box, text=KIND_LABELS[kind], value=kind, variable=self.kind,
                            command=self._sync_kind).pack(side="left", padx=(0, 14))
        ttk.Label(self, text="New target").grid(row=2, column=0, sticky="w", **pad)
        self._entry = PathEntry(self, textvariable=self.target, width=70)
        self._entry.grid(row=2, column=1, sticky="ew", **pad)
        btns = ttk.Frame(self)
        btns.grid(row=2, column=2, **pad)
        self._file_btn = ttk.Button(btns, text="File…", command=lambda: self._pick(False))
        self._file_btn.pack(side="left")
        ttk.Button(btns, text="Folder…", command=lambda: self._pick(True)).pack(side="left", padx=(4, 0))

        bottom = ttk.Frame(self)
        bottom.grid(row=3, column=0, columnspan=3, sticky="e", **pad)
        ttk.Button(bottom, text="Save", command=self._save).pack(side="left")
        ttk.Button(bottom, text="Cancel", command=self.destroy).pack(side="left", padx=(8, 0))
        self.bind("<Return>", lambda _e: self._save())
        self.bind("<Escape>", lambda _e: self.destroy())
        self._sync_kind()
        self._entry.focus_set()
        master.winfo_toplevel().theme.paint(self)
        self.grab_set()
        self.wait_window(self)

    def _sync_kind(self):
        is_junction = self.kind.get() == JUNCTION
        self._file_btn.configure(state="disabled" if is_junction else "normal")
        self._entry.folders_only = is_junction

    def _pick(self, folder: bool):
        path = filedialog.askdirectory(mustexist=True) if folder else filedialog.askopenfilename()
        if path:
            self.target.set(os.path.normpath(path))

    def _save(self):
        if not self.target.get().strip():
            return
        self.result = (self.kind.get(), self.target.get())
        self.destroy()


class ManageTab(ttk.Frame):
    COLUMNS = (("type", "Type", 110, False), ("link", "Link", 340, True),
               ("target", "Target", 340, True), ("state", "Status", 90, False))
    COLUMN_INDEX = {c[0]: i for i, c in enumerate(COLUMNS)}

    def __init__(self, master):
        super().__init__(master, padding=14)
        self.dir_var = tk.StringVar(value="%USERPROFILE%" if core.IS_WINDOWS else "~")
        self.recursive = tk.BooleanVar(value=True)
        self.hardlinks = tk.BooleanVar(value=False)
        self.status = tk.StringVar(value="Choose a folder and press Scan.")
        self.infos: dict[str, core.LinkInfo] = {}
        self._counter = 0
        self._sort_column: str | None = None  # None: rows stay in scan order
        self._reverse = False
        self._order: list[tuple] = []  # ascending (key, arrival number, iid)
        self._queue: queue.Queue | None = None
        self._stop: threading.Event | None = None
        self._poll_id: str | None = None
        self.bind("<Destroy>", self._on_destroy)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)

        top = ttk.Frame(self)
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(1, weight=1)
        ttk.Label(top, text="Directory").grid(row=0, column=0, padx=(0, 10))
        PathEntry(top, textvariable=self.dir_var, folders_only=True).grid(row=0, column=1, sticky="ew")
        ttk.Button(top, text="Browse…", command=self._browse).grid(row=0, column=2, padx=6)
        self.scan_btn = ttk.Button(top, text="Scan", command=self._toggle_scan)
        self.scan_btn.grid(row=0, column=3)

        opts = ttk.Frame(self)
        opts.grid(row=1, column=0, sticky="w", pady=8)
        ttk.Checkbutton(opts, text="Include subdirectories", variable=self.recursive).pack(side="left", padx=(0, 16))
        ttk.Checkbutton(opts, text="Also list hard links (slower)", variable=self.hardlinks).pack(side="left")

        frame = ttk.Frame(self)
        frame.grid(row=2, column=0, sticky="nsew")
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(frame, columns=[c[0] for c in self.COLUMNS], show="headings", selectmode="extended")
        for key, title, width, stretch in self.COLUMNS:
            self.tree.heading(key, text=title, command=lambda c=key: self.sort_by(c))
            self.tree.column(key, width=width, stretch=stretch, anchor="w")
        ys = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        xs = ttk.Scrollbar(frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")
        self.tree.bind("<Double-1>", self._double_click)
        self.tree.bind("<Delete>", lambda _e: self.delete())

        bar = ttk.Frame(self)
        bar.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        ttk.Button(bar, text="Edit target…", command=self.edit).pack(side="left")
        ttk.Button(bar, text="Delete link", command=self.delete).pack(side="left", padx=6)
        ttk.Button(bar, text="Show in Explorer", command=self.reveal).pack(side="left")
        ttk.Label(bar, textvariable=self.status, style="Hint.TLabel").pack(side="right")

    # -- scanning -------------------------------------------------------- #
    def _browse(self):
        path = filedialog.askdirectory(title="Directory to scan", mustexist=True)
        if path:
            self.dir_var.set(os.path.normpath(path))

    def _on_destroy(self, event):
        if event.widget is not self:
            return
        if self._stop is not None:
            self._stop.set()
        if self._poll_id is not None:
            try:
                self.after_cancel(self._poll_id)
            except tk.TclError:
                pass
            self._poll_id = None

    def _toggle_scan(self):
        if self._stop is not None:
            self._stop.set()
            self.status.set("Stopping…")
            return
        root = core.expand_path(self.dir_var.get())
        if not root or not os.path.isdir(root):
            messagebox.showwarning(core.APP_NAME, f"That directory does not exist:\n{root or self.dir_var.get()}")
            return
        self._clear_rows()
        self._queue, self._stop = queue.Queue(), threading.Event()
        self.scan_btn.configure(text="Stop")
        self.status.set("Scanning…")
        q, stop = self._queue, self._stop
        recursive, hard = self.recursive.get(), self.hardlinks.get()

        def worker():
            for info in core.iter_links(root, recursive, hard, stop.is_set):
                q.put(info)
            q.put(None)

        threading.Thread(target=worker, daemon=True).start()
        self._poll_id = self.after(80, self._poll)

    def _poll(self):
        self._poll_id = None
        if self._queue is None:
            return
        finished = False
        batch = []
        for _ in range(300):
            try:
                item = self._queue.get_nowait()
            except queue.Empty:
                break
            if item is None:
                finished = True
                break
            batch.append(item)
        self._add_rows(batch)
        if finished:
            stopped = self._stop.is_set() if self._stop else False
            self._queue = self._stop = None
            self.scan_btn.configure(text="Scan")
            self.status.set(f"{len(self.infos)} link(s) found" + (" (stopped)" if stopped else ""))
        else:
            self.status.set(f"Scanning… {len(self.infos)} found")
            self._poll_id = self.after(80, self._poll)

    def _row_values(self, info: core.LinkInfo):
        state = "OK" if not info.broken else "Broken"
        if info.kind == HARDLINK:
            state = "—"
        return (KIND_LABELS[info.kind], info.path, info.target, state)

    def _add_row(self, info: core.LinkInfo):
        self._add_rows([info])

    def _add_rows(self, infos: list[core.LinkInfo]):
        # Tk walks the rows to reach an index, so inserting each one at its sorted
        # place gets slow. Insert at the top, which is free, then order once.
        for info in infos:
            self._counter += 1
            iid = f"r{self._counter}"
            self.infos[iid] = info
            index = "end" if self._sort_column is None else 0
            self.tree.insert("", index, iid=iid, values=self._row_values(info),
                             tags=("broken",) if info.broken else ())
            if self._sort_column is not None:
                bisect.insort(self._order, self._sort_entry(iid))
        if infos and self._sort_column is not None:
            self._show_order()

    def _remove_row(self, iid: str):
        self._unplace(iid)
        self.tree.delete(iid)
        del self.infos[iid]

    def _clear_rows(self):
        self.tree.delete(*self.tree.get_children())
        self.infos.clear()
        self._order.clear()

    def _refresh_row(self, iid: str):
        info = core.describe_link(self.infos[iid].path)
        if info is None:
            self._remove_row(iid)
            return
        self._unplace(iid)  # while infos still holds the values it was sorted by
        self.infos[iid] = info
        self.tree.item(iid, values=self._row_values(info), tags=("broken",) if info.broken else ())
        if self._sort_column is not None:
            bisect.insort(self._order, self._sort_entry(iid))
            self._show_order()
            self.tree.see(iid)

    # -- sorting --------------------------------------------------------- #
    def sort_by(self, column: str):
        """Sort the table by ``column``; the same column again reverses it."""
        self._reverse = column == self._sort_column and not self._reverse
        self._sort_column = column
        for key, title, _width, _stretch in self.COLUMNS:
            arrow = (" ▼" if self._reverse else " ▲") if key == column else ""
            self.tree.heading(key, text=title + arrow)
        self._order = sorted(self._sort_entry(iid) for iid in self.infos)
        self._show_order()

    def _show_order(self):
        rows = [entry[-1] for entry in self._order]
        self.tree.set_children("", *(rows[::-1] if self._reverse else rows))

    def _sort_entry(self, iid: str) -> tuple:
        index = self.COLUMN_INDEX[self._sort_column]
        text = self._row_values(self.infos[iid])[index]
        return core.natural_key(text), int(iid[1:]), iid

    def _unplace(self, iid: str):
        if self._sort_column is not None:
            pos = bisect.bisect_left(self._order, self._sort_entry(iid))
            if pos < len(self._order) and self._order[pos][-1] == iid:
                del self._order[pos]

    # -- actions --------------------------------------------------------- #
    def _double_click(self, event):
        # Not on a heading: two quick clicks there just sort twice.
        if self.tree.identify_region(event.x, event.y) in ("cell", "tree"):
            self.edit()

    def _selected(self) -> list[str]:
        return list(self.tree.selection())

    def edit(self):
        sel = self._selected()
        if len(sel) != 1:
            messagebox.showinfo(core.APP_NAME, "Select exactly one link to edit.")
            return
        info = self.infos[sel[0]]
        if info.kind == HARDLINK:
            messagebox.showinfo(core.APP_NAME, "Hard links cannot be retargeted. Delete this name and create a new link instead.")
            return
        dialog = EditDialog(self, info)
        if not dialog.result:
            return
        new_kind, raw_target = dialog.result
        target = core.expand_path(raw_target, relative=(new_kind == SYMLINK))
        resolved = core.resolve_target(info.path, target) if new_kind == SYMLINK else target
        job = {"op": "retarget", "path": info.path, "new_kind": new_kind, "target": target,
               "is_dir": None if os.path.exists(resolved) else info.is_dir}
        try:
            elevated = core.run_job(job)
        except (LinkError, OSError) as exc:
            messagebox.showerror(core.APP_NAME, f"Could not edit the link:\n\n{_fmt_error(exc)}")
            return
        self._refresh_row(sel[0])
        self.status.set("Link updated" + (" (as Administrator)" if elevated else ""))

    def delete(self):
        sel = self._selected()
        if not sel:
            return
        has_hard = any(self.infos[i].kind == HARDLINK for i in sel)
        note = "Only the link itself is removed; the target is never touched."
        if has_hard:
            note = ("Only the selected file name(s) are removed. For hard links the data stays "
                    "as long as another name still exists.")
        if not messagebox.askyesno(core.APP_NAME, f"Delete {len(sel)} link(s)?\n\n{note}"):
            return
        failures = []
        if len(sel) == 1:
            iid = sel[0]
            try:
                core.run_job({"op": "delete", "path": self.infos[iid].path})
                self._remove_row(iid)
            except (LinkError, OSError) as exc:
                failures.append(f"{self.infos[iid].path}: {_fmt_error(exc)}")
        else:
            need_admin: list[tuple[str, str]] = []
            for iid in sel:
                path = self.infos[iid].path
                try:
                    core.execute_job({"op": "delete", "path": path})
                    self._remove_row(iid)
                except LinkError as exc:
                    failures.append(f"{path}: {_fmt_error(exc)}")
                except OSError as exc:
                    if core.needs_elevation(exc) and not core.is_admin():
                        need_admin.append((iid, path))
                    else:
                        failures.append(f"{path}: {_fmt_error(exc)}")
            if need_admin:
                try:
                    core.run_job({"op": "delete_many", "paths": [p for _, p in need_admin]})
                except (LinkError, OSError) as exc:
                    for iid, path in need_admin:
                        if not os.path.lexists(path):
                            self._remove_row(iid)
                    failures.append(_fmt_error(exc))
                else:
                    for iid, _path in need_admin:
                        self._remove_row(iid)
        self.status.set(f"{len(self.infos)} link(s) listed")
        if failures:
            messagebox.showerror(core.APP_NAME, "Some links could not be deleted:\n\n" + "\n".join(failures))

    def reveal(self):
        sel = self._selected()
        if not sel or not core.IS_WINDOWS:
            return
        subprocess.Popen(["explorer", "/select,", os.path.normpath(self.infos[sel[0]].path)])


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        suffix = " (Administrator)" if core.is_admin() else ""
        self.title(f"{core.APP_NAME}{suffix}")
        self.geometry("940x660")
        self.minsize(780, 540)
        icon = core.find_icon()
        if icon:
            try:
                self.iconbitmap(default=icon)
            except tk.TclError:
                pass
        self.theme = theme.ThemeManager(self)
        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True, padx=8, pady=8)
        self.create_tab = CreateTab(notebook)
        self.manage_tab = ManageTab(notebook)
        notebook.add(self.create_tab, text="Create link")
        notebook.add(self.manage_tab, text="Manage links")

        selector = ttk.Frame(self)
        selector.place(relx=1.0, x=-8, y=4, anchor="ne")
        ttk.Label(selector, text="Theme:").pack(side="left", padx=(0, 6))
        modes = [mode.capitalize() for mode in (theme.SYSTEM, theme.LIGHT, theme.DARK)]
        self.theme_box = ttk.Combobox(selector, values=modes, state="readonly", width=8)
        self.theme_box.set(self.theme.mode.capitalize())
        self.theme_box.pack(side="left")
        self.theme_box.bind("<<ComboboxSelected>>", self._change_theme)
        self.theme.apply()

    def _change_theme(self, _event):
        self.theme_box.selection_clear()
        self.theme.set_mode(self.theme_box.get().lower())


def run():
    if core.IS_WINDOWS:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SymlinkCreator.App")
        except Exception:
            pass
    App().mainloop()
