import os
import sys
import tkinter as tk

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import gui  # noqa: E402
import theme  # noqa: E402


@pytest.fixture
def app(monkeypatch, tmp_path):
    try:
        tk.Tk().destroy()
    except tk.TclError:
        pytest.skip("no display available")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(theme, "windows_uses_dark", lambda: False)
    app = gui.App()
    yield app
    # Timers left pending would fire, and complain, in a later test's event loop.
    for timer in app.tk.splitlist(app.tk.call("after", "info")):
        app.tk.call("after", "cancel", timer)  # after_cancel would break the owning widget's destroy
    app.destroy()
