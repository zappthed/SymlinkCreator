"""Appearance of Symlink Creator.

Stores the System / Light / Dark choice, works out which theme it means and
applies it to the running app.  Nothing here raises to the user: a preference
that cannot be read or saved simply behaves as System.
"""
from __future__ import annotations

import json
import os
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk
from typing import Optional

SYSTEM, LIGHT, DARK = "system", "light", "dark"

_PERSONALIZE_KEY = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"

_POLL_MS = 2000
_DARK_THEME = "symlink-dark"
_DWMWA_USE_IMMERSIVE_DARK_MODE = 20
_DWMWA_USE_IMMERSIVE_DARK_MODE_OLD = 19

# Dark palette
BACKGROUND = "#252526"
FIELD = "#1e1e1e"      # entries, log, link list
RAISED = "#333337"     # buttons, headings, tabs
HOVER = "#3e3e42"
BORDER = "#4a4a4f"
TEXT = "#f0f0f0"
DISABLED = "#808080"
SELECTION = "#0a5a9c"
SELECTION_TEXT = "#ffffff"

HINT = {LIGHT: "#555555", DARK: "#a8a8a8"}
BROKEN = {LIGHT: "#b00020", DARK: "#ff7b7b"}

# Dark options of the widgets ttk does not style
_TEXT_OPTIONS = {
    "background": FIELD, "foreground": TEXT, "insertbackground": TEXT,
    "selectbackground": SELECTION, "selectforeground": SELECTION_TEXT,
}
_LIST_OPTIONS = {
    "background": FIELD, "foreground": TEXT,
    "selectbackground": SELECTION, "selectforeground": SELECTION_TEXT,
}


def settings_path() -> Optional[str]:
    """Where the preference is stored, or ``None`` if ``APPDATA`` is unset."""
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return None
    return os.path.join(appdata, "SymlinkCreator", "settings.json")


def load_mode() -> str:
    """The saved mode; ``SYSTEM`` if it is missing, unreadable or invalid."""
    path = settings_path()
    if path is None:
        return SYSTEM
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError, RecursionError):
        return SYSTEM
    mode = data.get("theme") if isinstance(data, dict) else None
    return mode if mode in (SYSTEM, LIGHT, DARK) else SYSTEM


def save_mode(mode: str) -> None:
    """Remember the mode.  Failure to write is ignored."""
    path = settings_path()
    if path is None:
        return
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"theme": mode}, handle)
    except OSError:
        pass


def windows_uses_dark() -> bool:
    """Whether Windows apps are set to dark; ``False`` if that cannot be read."""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _PERSONALIZE_KEY) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
    except (ImportError, OSError):
        return False
    return value == 0


def resolve(mode: str) -> str:
    """Turn a mode into the theme to show: ``LIGHT`` or ``DARK``."""
    if mode == SYSTEM:
        return DARK if windows_uses_dark() else LIGHT
    return mode


def _dark_settings(row_height: int) -> dict:
    """ttk settings of the dark theme.  ``clam`` lends its shapes, not its settings."""
    indicator = {
        "configure": {
            "padding": 2, "indicatormargin": (1, 1, 4, 1), "indicatorbackground": FIELD,
            "indicatorforeground": TEXT, "upperbordercolor": DISABLED, "lowerbordercolor": DISABLED,
        },
        "map": {
            "background": [("disabled", BACKGROUND), ("active", HOVER)],
            "indicatorbackground": [("disabled", BACKGROUND), ("pressed", HOVER), ("selected", SELECTION)],
            "indicatorforeground": [("disabled", DISABLED), ("selected", SELECTION_TEXT)],
        },
    }
    return {
        ".": {
            "configure": {
                "background": BACKGROUND, "foreground": TEXT, "font": "TkDefaultFont",
                "bordercolor": BORDER, "lightcolor": BACKGROUND, "darkcolor": BACKGROUND,
                "troughcolor": BACKGROUND, "fieldbackground": FIELD, "insertcolor": TEXT,
                "arrowcolor": TEXT, "focuscolor": DISABLED,
                "selectbackground": SELECTION, "selectforeground": SELECTION_TEXT,
            },
            "map": {"foreground": [("disabled", DISABLED)]},
        },
        "Hint.TLabel": {"configure": {"foreground": HINT[DARK]}},
        "TButton": {
            "configure": {
                "anchor": "center", "width": -11, "padding": 4, "relief": "raised",
                "background": RAISED, "lightcolor": RAISED, "darkcolor": RAISED,
            },
            "map": {
                "background": [("disabled", BACKGROUND), ("pressed", FIELD), ("active", HOVER)],
                "bordercolor": [("focus", SELECTION)],
            },
        },
        "TCheckbutton": indicator,
        "TRadiobutton": indicator,
        "TEntry": {
            "configure": {"padding": 2, "insertwidth": 1, "lightcolor": FIELD},
            "map": {
                "fieldbackground": [("disabled", BACKGROUND), ("readonly", BACKGROUND)],
                "bordercolor": [("focus", SELECTION)],
            },
        },
        "TCombobox": {
            "configure": {"padding": 2, "arrowsize": "10.5p", "background": RAISED, "lightcolor": FIELD},
            "map": {
                "background": [("disabled", BACKGROUND), ("active", HOVER)],
                "fieldbackground": [("disabled", BACKGROUND), ("readonly", FIELD)],
                # A readonly box marks its text as selected after a choice; keep it plain.
                "selectbackground": [("readonly", FIELD)],
                "selectforeground": [("disabled", DISABLED), ("readonly", TEXT)],
                "arrowcolor": [("disabled", DISABLED)],
                "bordercolor": [("focus", SELECTION)],
            },
        },
        "ComboboxPopdownFrame": {"configure": {"relief": "solid", "borderwidth": 1}},
        "TNotebook.Tab": {
            "configure": {"padding": ("4.5p", "1.5p"), "background": RAISED},
            "map": {
                "padding": [("selected", ("4.5p", "3p", "4.5p", "1.5p"))],
                "background": [("selected", BACKGROUND), ("active", HOVER)],
            },
        },
        "Treeview": {
            "configure": {"background": FIELD, "lightcolor": FIELD, "rowheight": row_height},
            "map": {
                "background": [("disabled", BACKGROUND), ("selected", SELECTION)],
                "foreground": [("disabled", DISABLED), ("selected", SELECTION_TEXT)],
                "bordercolor": [("focus", SELECTION)],
            },
        },
        "Heading": {
            "configure": {
                "font": "TkHeadingFont", "relief": "raised", "padding": 3,
                "background": RAISED, "lightcolor": RAISED, "darkcolor": RAISED,
            },
            "map": {"background": [("active", HOVER)]},
        },
        "TScrollbar": {
            "configure": {
                "gripsize": 0, "arrowsize": "10.5p", "width": "10.5p",
                "background": RAISED, "lightcolor": RAISED, "darkcolor": RAISED,
            },
            "map": {
                "background": [("disabled", BACKGROUND), ("active", HOVER)],
                "arrowcolor": [("disabled", DISABLED)],
            },
        },
    }


def _set_title_bar(window: tk.Misc, dark: bool) -> None:
    """Ask Windows for a dark or light title bar.  Older versions ignore it."""
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32")
        user32.GetParent.argtypes, user32.GetParent.restype = [wintypes.HWND], wintypes.HWND
        dwmapi = ctypes.WinDLL("dwmapi")
        dwmapi.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
        window.update_idletasks()  # the title bar only exists once the window is mapped
        hwnd = user32.GetParent(window.winfo_id())
        value = ctypes.c_int(dark)
        if dwmapi.DwmSetWindowAttribute(hwnd, _DWMWA_USE_IMMERSIVE_DARK_MODE,
                                        ctypes.byref(value), ctypes.sizeof(value)) != 0:
            dwmapi.DwmSetWindowAttribute(hwnd, _DWMWA_USE_IMMERSIVE_DARK_MODE_OLD,
                                         ctypes.byref(value), ctypes.sizeof(value))
    except (ImportError, AttributeError, OSError):
        pass


class ThemeManager:
    """Applies the chosen mode to a window and everything in it."""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.mode = load_mode()
        self.current = resolve(self.mode)
        self._timer: Optional[str] = None
        self._style = ttk.Style(root)
        self._light_theme = "vista" if "vista" in self._style.theme_names() else "clam"
        row_height = tkfont.Font(root=root, name="TkDefaultFont", exists=True).metrics("linespace") + 4
        self._style.theme_create(_DARK_THEME, parent="clam", settings=_dark_settings(row_height))
        self._style.theme_settings(
            self._light_theme, {"Hint.TLabel": {"configure": {"foreground": HINT[LIGHT]}}})
        self.root.bind("<Destroy>", self._on_destroy, add="+")
        self._schedule_poll()

    def set_mode(self, mode: str) -> None:
        """Switch to a mode and remember it."""
        self.mode = mode
        self.apply()
        save_mode(mode)

    def apply(self) -> None:
        """Show the theme the mode currently means."""
        self.current = resolve(self.mode)
        self._style.theme_use(_DARK_THEME if self.current == DARK else self._light_theme)
        self.paint(self.root)

    def paint(self, widget: tk.Misc) -> None:
        """Recolour what ttk does not style: the widget and all its descendants."""
        dark = self.current == DARK
        if isinstance(widget, (tk.Tk, tk.Toplevel)):
            self._recolour(widget, str(widget), {"background": BACKGROUND})
            if not widget.overrideredirect():
                _set_title_bar(widget, dark)
        elif isinstance(widget, tk.Text):
            self._recolour(widget, str(widget), _TEXT_OPTIONS)
        elif isinstance(widget, tk.Listbox):
            self._recolour(widget, str(widget), _LIST_OPTIONS)
        elif isinstance(widget, ttk.Treeview):
            widget.tag_configure("broken", foreground=BROKEN[self.current])
        elif isinstance(widget, ttk.Combobox):
            popdown = widget.tk.call("ttk::combobox::PopdownWindow", widget)
            self._recolour(widget, f"{popdown}.f.l", _LIST_OPTIONS)
        # Not winfo_children(): it fails on the drop-down, which tkinter does not know.
        for child in list(widget.children.values()):
            self.paint(child)

    def _recolour(self, widget: tk.Misc, path: str, dark_options: dict) -> None:
        """Set the dark options on a Tk path, or put back their built-in defaults."""
        for option, colour in dark_options.items():
            if self.current != DARK:
                colour = widget.tk.splitlist(widget.tk.call(path, "configure", f"-{option}"))[3]
            widget.tk.call(path, "configure", f"-{option}", colour)

    def _on_destroy(self, event: tk.Event) -> None:
        if event.widget is self.root and self._timer is not None:
            try:
                self.root.after_cancel(self._timer)
            except tk.TclError:
                pass
            self._timer = None

    def _poll(self) -> None:
        """Follow Windows while the mode is System."""
        if not self.root.winfo_exists():
            return
        self._schedule_poll()
        if resolve(self.mode) != self.current:
            self.apply()

    def _schedule_poll(self) -> None:
        if self._timer is not None:
            self.root.after_cancel(self._timer)
        self._timer = self.root.after(_POLL_MS, self._poll)
