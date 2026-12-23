# Sorting and Path Suggestions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Sort the Manage links table by column, and suggest paths from disk in all four path boxes.

**Architecture:** Pure logic (`natural_key`, `suggest_paths`) goes in `src/core.py`, which has no GUI imports. `ManageTab` keeps its rows in sorted order as they arrive. A new `PathEntry` widget in `src/path_entry.py` owns the suggestion list and replaces the four plain path entries.

**Tech Stack:** Python stdlib (`tkinter`, `bisect`, `heapq`, `threading`, `queue`), pytest.

**Spec:** `docs/superpowers/specs/2026-12-23-sorting-and-suggestions-design.md`

## Global Constraints

- No third-party runtime dependencies. Python 3.9+ (Tk 8.6 and 9.0).
- `src/core.py` stays free of GUI imports; `main.py --job` must not load `tkinter`.
- An unreadable or missing folder gives no suggestions, never an error.
- Suggestions come only from the disk; no path is stored.
- Tk is only touched from the main thread.
- GUI tests reuse the `app` fixture: move it from `tests/test_theme_gui.py` to `tests/conftest.py`.

## Review Focus

- A slow lookup finishes after the user typed more: its result is dropped. (Task 3)
- Enter in the edit window with the list open and nothing highlighted: saves. Esc closes only the list. (Task 3)
- Edit or delete while sorted: the row moves to its new place or goes; later links still land correctly. (Task 1)
- Filling a box with Browse… or Clear: no list pops up. (Task 3)
- A folder with thousands of entries, or a name with spaces: still 10 results, inserted correctly. (Task 2)

---

### Task 1: Sort the links table

**Files:**
- Modify: `src/core.py`, `src/gui.py` (`ManageTab`), `README.md`
- Test: `tests/test_core.py`, `tests/test_sorting_gui.py`, `tests/conftest.py`

**Interfaces:**
- Produces: `core.natural_key(text: str) -> tuple` (casefolded; digit runs compare as numbers; never raises on mixed text);
  `ManageTab.sort_by(column: str) -> None` (same column again reverses).

- [ ] **Step 1: Write the failing tests.** `add(tab, *names)` calls `_add_row` with a `LinkInfo` per name; `shown(tab)` returns the link names in display order.

```python
def test_natural_key():
    names = ["file10", "File2", "10a", "b", "2a", "file²"]
    assert sorted(names, key=core.natural_key)[:2] == ["2a", "10a"]
    assert core.natural_key("File2") < core.natural_key("file10")

def test_sort_and_reverse(app):
    add(tab, "b10", "a", "B2")
    assert shown(tab) == ["b10", "a", "B2"]          # scan order at first
    tab.sort_by("link"); assert shown(tab) == ["a", "B2", "b10"]
    assert tab.tree.heading("link", "text") == "Link ▲"
    tab.sort_by("link"); assert shown(tab) == ["b10", "B2", "a"]
    assert tab.tree.heading("link", "text") == "Link ▼"
    tab.sort_by("target"); assert tab.tree.heading("link", "text") == "Link"

@pytest.mark.parametrize("clicks", [1, 2])
def test_new_links_land_in_place(app, clicks): ...
    # sort first, then add in mixed order: same result as adding first, then sorting

def test_sort_keeps_selection(app): ...   # tree.selection() unchanged after sort_by

def test_refresh_and_delete_while_sorted(app, monkeypatch): ...
    # sort by target; _refresh_row with describe_link patched to a new target moves the row;
    # patched to None removes it; a link added afterwards still lands in order
```

- [ ] **Step 2: Run** `python -m pytest -q tests/test_core.py tests/test_sorting_gui.py`. Expected: FAIL, no `natural_key` / `sort_by`.
- [ ] **Step 3: Implement.** Keep one ascending list of `(key, arrival number, iid)` and place rows with `bisect`; when reversed, the display index counts from the end. The key is `natural_key` of the shown cell text. Route every row removal (refresh, `delete`, new scan) through one helper that also updates the list. Bind headings with `command=`; keep the sort across scans.
- [ ] **Step 4: Run** `python -m pytest -q tests`. Expected: no failures.
- [ ] **Step 5: Time it.** Adding 20,000 rows while sorted by link must cost about the same per batch of 300 at the end as at the start, and stay under 80 ms a batch. Report the numbers.
- [ ] **Step 6: Add a README Features line, then commit.**

### Task 2: Find suggestions on disk

**Files:**
- Modify: `src/core.py`
- Test: `tests/test_core.py`

**Interfaces:**
- Produces: `core.suggest_paths(raw: str, folders_only: bool = False, limit: int = 10) -> list[str]`.
  Each result is the user's text up to and including its last separator, plus the name; folders end with that same separator.

- [ ] **Step 1: Write the failing tests.** The fixture makes `Beta/`, `alpha dir/`, `b10/`, `b2/`, `bfile.txt` in `tmp_path` and sets `MY_DIR` to it.

```python
def test_suggest_filters_and_orders(folder):
    assert core.suggest_paths("%MY_DIR%\\b") == [
        "%MY_DIR%\\b2\\", "%MY_DIR%\\b10\\", "%MY_DIR%\\Beta\\", "%MY_DIR%\\bfile.txt"]
    assert core.suggest_paths("$MY_DIR/al") == ["$MY_DIR/alpha dir/"]
    assert "%MY_DIR%\\bfile.txt" not in core.suggest_paths("%MY_DIR%\\", folders_only=True)

def test_suggest_limit(tmp_path): ...            # 300 files -> exactly 10, the first 10 in natural order

@pytest.mark.parametrize("raw", ["", "abc", "%MY_DIR%", "C:", "Z:\\no\\such\\", "%NOPE%\\a", "bad\0\\x"])
def test_suggest_nothing(raw): assert core.suggest_paths(raw) == []

def test_suggest_leading_quote(folder): ...      # '"%MY_DIR%\\al' -> ['%MY_DIR%\\alpha dir\\']
```

- [ ] **Step 2: Run** `python -m pytest -q tests/test_core.py`. Expected: FAIL, no `suggest_paths`.
- [ ] **Step 3: Implement.** Split at the last `\` or `/`, list `expand_path(head)` with `os.scandir`, match names by casefolded prefix, order by folders first then `natural_key`, pick with `heapq.nsmallest`. Links to folders count as folders. `OSError` and `ValueError` give `[]`.
- [ ] **Step 4: Run** the same command. Expected: PASS. Commit.

### Task 3: Suggestion list in the path boxes

**Files:**
- Create: `src/path_entry.py`
- Modify: `src/gui.py` (four entries), `src/theme.py` (`paint` handles `tk.Listbox` with the existing list colours), `README.md`
- Test: `tests/test_path_entry.py`

**Interfaces:**
- Consumes: `core.suggest_paths` (Task 2); `ThemeManager.paint` through `App.theme`.
- Produces: `PathEntry(master, textvariable: tk.StringVar, folders_only: bool = False, **kw)`, a `ttk.Entry` with
  `suggestions: tuple[str, ...]` (empty when closed), `close() -> None`, and `popup` / `listbox` widgets once first shown.

- [ ] **Step 1: Write the failing tests.** Helper `type_text(entry, text)` sets the text, generates a key release and pumps `update()` until the lookup settles (2 s limit).

```python
def test_typing_shows_suggestions(app, folder): ...       # suggestions match core.suggest_paths; entry keeps focus
def test_down_then_enter_accepts_and_descends(app, folder): ...  # text ends with the folder + separator, its contents are listed
def test_tab_accepts_first(app, folder): ...
def test_click_accepts(app, folder): ...
def test_escape_closes_list_only(edit_dialog, folder): ...  # dialog still exists; a second Esc closes it
def test_enter_without_highlight_saves(edit_dialog, folder): ...  # dialog.result is set
def test_setting_the_variable_shows_nothing(app, folder): ...
def test_stale_result_is_dropped(app, monkeypatch): ...   # first lookup blocks on an Event, second finishes first
def test_slow_lookup_does_not_block_typing(app, monkeypatch): ...  # update() returns while the lookup is blocked
def test_list_follows_theme(app, folder): ...             # listbox background #1e1e1e in dark, default again in light
def test_scan_box_offers_folders_only(app, folder): ...
```

- [ ] **Step 2: Run** `python -m pytest -q tests/test_path_entry.py`. Expected: FAIL, no `path_entry`.
- [ ] **Step 3: Implement `PathEntry`.**
  - Trigger on `<KeyRelease>` only when the text changed, after a 120 ms pause.
  - Run lookups on a daemon thread, one at a time per box, keeping only the newest waiting request. Return results through a queue polled with `after`; drop results for older text.
  - The popup is a borderless `Toplevel` child of the entry (so it works while the edit window holds the grab), with a `tk.Listbox` that never takes focus. Place it under the entry, or above when there is no room below on that monitor; match the entry's width.
  - Handled keys return `"break"`. Close on focus loss, window move or resize, and when the entry is destroyed.
- [ ] **Step 4: Replace the four entries in `gui.py`.** The scan folder uses `folders_only=True`; keep the edit window's `width=70` and initial focus.
- [ ] **Step 5: Run** `python -m pytest -q tests`. Expected: no failures.
- [ ] **Step 6: Check the real app.** Screenshot the list in dark and light on the Create tab and in the edit window, and the sorted table with its arrow. Check that the list lines up with its box and closes when the window moves.
- [ ] **Step 7: Build and docs.** Build with `.\build.bat` and confirm the exe is newer than the source and shows suggestions. Add a README Features line and `src/path_entry.py` to Project layout. Commit.
