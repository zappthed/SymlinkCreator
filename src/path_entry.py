"""A text box that suggests files and folders while a path is typed."""
from __future__ import annotations

import queue
import threading
import tkinter as tk
from tkinter import ttk
from typing import Optional

import core

_PAUSE_MS = 120  # typing pause before a lookup
_POLL_MS = 30    # how often a running lookup is checked


def _look_up(text: str, folders_only: bool, results: queue.Queue) -> None:
    """Thread body.  It is given no widget: Tk belongs to the main thread."""
    found = []
    try:
        found = core.suggest_paths(text, folders_only)
    finally:
        results.put((text, found))


def _name(path: str) -> str:
    """Last part of a path, with its closing separator if it is a folder."""
    return path[max(path.rfind("\\", 0, -1), path.rfind("/", 0, -1)) + 1:]


def _monitor_span(widget: tk.Misc) -> tuple[int, int]:
    """Top and bottom, without the taskbar, of the monitor showing the widget."""
    try:
        import ctypes
        from ctypes import wintypes

        class MonitorInfo(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT),
                        ("work", wintypes.RECT), ("flags", wintypes.DWORD)]

        user32 = ctypes.WinDLL("user32")
        user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        user32.MonitorFromWindow.restype = wintypes.HMONITOR
        user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MonitorInfo)]
        info = MonitorInfo(size=ctypes.sizeof(MonitorInfo))
        nearest = 2
        if user32.GetMonitorInfoW(user32.MonitorFromWindow(widget.winfo_id(), nearest), ctypes.byref(info)):
            return info.work.top, info.work.bottom
    except (ImportError, AttributeError, OSError):
        pass
    return 0, widget.winfo_screenheight()


class PathEntry(ttk.Entry):
    """``ttk.Entry`` with a list of matching paths under it.

    The list never takes the typing focus.  ``suggestions`` holds the full
    text of each row and is empty while the list is closed.
    """

    def __init__(self, master, textvariable: tk.StringVar, folders_only: bool = False, **kw):
        super().__init__(master, textvariable=textvariable, **kw)
        self.suggestions: tuple[str, ...] = ()
        self.popup: Optional[tk.Toplevel] = None
        self.listbox: Optional[tk.Listbox] = None
        self._variable = textvariable
        self._folders_only = folders_only
        self._edited = False                 # the user changed the text since the last key release
        self._wanted: Optional[str] = None   # text whose suggestions should be shown
        self._busy = False                   # a lookup is running
        self._results: queue.Queue = queue.Queue()
        self._timer: Optional[str] = None    # pause after typing
        self._poller: Optional[str] = None
        self._restyle: Optional[str] = None  # waiting for a new theme's layout
        self._placed_for = ""                # window geometry the list was placed for

        # Validation sees the user's edits but not changes of the variable, which
        # is how Browse and Clear are told apart from typing.
        self.configure(validate="key", validatecommand=(self.register(self._note_edit), "%s", "%P"))
        self._trace = textvariable.trace_add("write", self._text_changed)
        self.bind("<KeyRelease>", self._key_released)
        self.bind("<Down>", lambda _e: self._move(1))
        self.bind("<Up>", lambda _e: self._move(-1))
        self.bind("<Return>", self._enter)
        self.bind("<Tab>", self._tab)
        self.bind("<Escape>", self._escape)
        self.bind("<FocusOut>", lambda _e: self.close())
        self.bind("<<ThemeChanged>>", self._theme_changed)
        self.bind("<Destroy>", self._destroyed)
        self._window = self.winfo_toplevel()
        self._window_bindings = [
            (sequence, self._window.bind(sequence, handler, add="+"))
            for sequence, handler in (("<Configure>", self._window_changed), ("<Button>", lambda _e: self.close()))
        ]

    @property
    def folders_only(self) -> bool:
        return self._folders_only

    @folders_only.setter
    def folders_only(self, value: bool) -> None:
        self._folders_only = bool(value)

    def close(self) -> None:
        """Hide the list and forget any lookup still to be shown."""
        self._cancel_pause()
        self._edited = False
        self._wanted = None
        self._hide()

    # -- typing ---------------------------------------------------------- #
    def _note_edit(self, old: str, new: str) -> bool:
        self._edited = self._edited or old != new
        return True

    def _text_changed(self, *_):
        if not self._edited:
            self.close()
        elif self.suggestions:
            # Keep only what still fits, so that a quick Tab cannot accept an outdated row.
            typed = self._variable.get().lstrip(" \"'").casefold()
            self._show([s for s in self.suggestions if s.casefold().startswith(typed)])

    def _key_released(self, _event):
        if self._edited:
            self._edited = False
            self._look_up_soon()

    def _look_up_soon(self):
        self._cancel_pause()
        self._wanted = None
        self._timer = self.after(_PAUSE_MS, self._pause_over)

    def _cancel_pause(self):
        if self._timer is not None:
            self.after_cancel(self._timer)
            self._timer = None

    # -- lookups, one at a time ------------------------------------------- #
    def _pause_over(self):
        self._timer = None
        self._wanted = self.get()
        if not self._busy:
            self._start_lookup()

    def _start_lookup(self):
        self._busy = True
        threading.Thread(target=_look_up, args=(self._wanted, self._folders_only, self._results),
                         daemon=True).start()
        self._poller = self.after(_POLL_MS, self._poll)

    def _poll(self):
        try:
            text, found = self._results.get_nowait()
        except queue.Empty:
            self._poller = self.after(_POLL_MS, self._poll)
            return
        self._poller = None
        self._busy = False
        if self._wanted is None:
            return
        if text != self._wanted:
            self._start_lookup()
        elif text == self.get():
            self._show(found)

    # -- the list ---------------------------------------------------------- #
    def _show(self, found: list[str]):
        if not found:
            self._hide()
            return
        if self.popup is None:
            self._create_popup()
        chosen = [self.suggestions[i] for i in self.listbox.curselection()] if self.suggestions else []
        self.suggestions = tuple(found)
        self.listbox.delete(0, "end")
        self.listbox.insert("end", *map(_name, found))
        for text in chosen:
            if text in found:
                self.listbox.selection_set(found.index(text))
        self.listbox.configure(height=len(found))
        self._place()
        self.popup.deiconify()

    def _place(self):
        height = self.listbox.winfo_reqheight()
        top = self.winfo_rooty()
        y = top + self.winfo_height()
        screen_top, screen_bottom = _monitor_span(self)
        if y + height > screen_bottom and top - height >= screen_top:
            y = top - height
        self.popup.geometry(f"{self.winfo_width()}x{height}+{self.winfo_rootx()}+{y}")
        self._placed_for = self._window.winfo_geometry()

    def _hide(self):
        if self.suggestions:
            self.suggestions = ()
            self.popup.withdraw()

    def _create_popup(self):
        # A child of the entry, so that it gets clicks while the edit window holds the grab.
        self.popup = tk.Toplevel(self)
        self.popup.withdraw()
        self.popup.overrideredirect(True)
        self.popup.transient(self._window)
        self.listbox = tk.Listbox(self.popup, relief="solid", borderwidth=1, highlightthickness=0,
                                  activestyle="none", exportselection=False, takefocus=False)
        self.listbox.pack(fill="both", expand=True)
        self.listbox.bindtags((str(self.listbox),))  # the standard bindings would take the focus
        self.listbox.bind("<Button-1>", lambda event: self._accept(self.listbox.nearest(event.y)))
        # The second click of a double-click would land on the next folder's list.
        self.listbox.bind("<Double-1>", lambda _e: "break")
        theme_mgr = getattr(self.nametowidget("."), "theme", None)
        if theme_mgr is not None:
            theme_mgr.paint(self.popup)

    def _accept(self, index: int):
        choice = self.suggestions[index]
        self.close()  # first: a typed key may still be down, and its release must not start a lookup
        self._variable.set(choice)
        self.icursor("end")
        self.xview_moveto(1)
        if choice.endswith(("\\", "/")):
            self._look_up_soon()

    # -- keys: "break" keeps them from the window's own bindings ------------ #
    def _move(self, step: int):
        if not self.suggestions:
            return None
        chosen = self.listbox.curselection()
        index = (chosen[0] + step) % len(self.suggestions) if chosen else min(step, 0) % len(self.suggestions)
        self.listbox.selection_clear(0, "end")
        self.listbox.selection_set(index)
        return "break"

    def _enter(self, _event):
        chosen = self.listbox.curselection() if self.suggestions else ()
        if not chosen:
            self.close()
            return None
        self._accept(chosen[0])
        return "break"

    def _tab(self, event):
        shift = 0x1
        if not self.suggestions or event.state & shift:
            return None
        self._accept((self.listbox.curselection() or (0,))[0])
        return "break"

    def _escape(self, _event):
        was_open = bool(self.suggestions)
        self.close()
        return "break" if was_open else None

    # -- the window around it ----------------------------------------------- #
    def _window_changed(self, event):
        # Its children report here too, and so does a new theme that changes its size.
        if (event.widget is self._window and self._restyle is None
                and self._window.winfo_geometry() != self._placed_for):
            self.close()

    def _theme_changed(self, _event):
        if self.suggestions and self._restyle is None:
            self._restyle = self.after_idle(self._place_again)

    def _place_again(self):
        self.update_idletasks()  # lay the window out in the new theme
        self._restyle = None
        if self.suggestions:
            self._place()

    def _destroyed(self, _event):
        self.suggestions = ()  # the popup is already gone
        for timer in (self._timer, self._poller, self._restyle):
            if timer is not None:
                self.after_cancel(timer)
        self._variable.trace_remove("write", self._trace)
        for sequence, name in self._window_bindings:
            try:
                if not self._window.winfo_exists():
                    break
                # Not unbind(sequence, name): older Pythons drop every binding of the sequence.
                kept = [line for line in self._window.bind(sequence).split("\n") if name not in line]
                self._window.bind(sequence, "\n".join(kept))
                self._window.deletecommand(name)
            except tk.TclError:
                pass
