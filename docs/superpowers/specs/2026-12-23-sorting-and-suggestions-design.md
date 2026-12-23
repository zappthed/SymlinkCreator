# Sorting and path suggestions: design

Status: approved in conversation, 2026-12-23

## Intent

Make a link quick to find in a long scan, and make paths quicker to enter.

## Sorting (Manage links table)

- Clicking a column heading sorts by it; clicking again reverses. An arrow (▲/▼) shows the direction.
- Case is ignored and numbers sort naturally: `file2` before `file10`.
- Links found while scanning go straight to their sorted place.
- Sorting keeps the selection.
- Scan order until a heading is clicked. The sort lasts until the app closes.

## Suggestions (all four path boxes)

- Up to 10 matches appear under the box while typing, folders first.
- Up/Down choose, Tab or Enter accepts, Esc closes, clicking accepts.
- Accepting a folder adds `\` and shows what is inside it.
- The folder to scan suggests folders only; the other three suggest files and folders.
- `%APPDATA%`, `$HOME`, `~` and similar work and stay as typed.
- Lookups run in the background, so a slow drive cannot freeze the window.
- The list follows the light and dark themes.

## Non-goals

- Remembering paths used before. Suggestions come only from the disk and nothing is stored.
- Remembering the sort between launches, sorting by several columns, or filtering.

## Constraints

- No third-party runtime dependencies. Python 3.9+.
- An unreadable or missing folder means no suggestions, never an error.

## Approaches

**Suggestion list**
1. **Small list window under a normal text box (chosen).** The box keeps its look and typing focus.
2. **Combo box.** Its drop-down takes the keyboard while open, which interrupts typing.
3. **Windows' own autocomplete.** Does not attach to Tk's text boxes, which are not native controls.

**Keeping order during a scan**
1. **Insert each new link at its sorted place (chosen).** Stays fast with thousands of links.
2. **Re-sort the table on every update.** Simpler, but slows down as the list grows.

## Calls made while writing this up

- Hidden items such as `AppData` are suggested, because links often live there.
- Enter accepts only a highlighted suggestion; otherwise it does its normal job (Save in the
  edit window). Tab accepts the first suggestion when none is highlighted, and moves on as
  usual when the list is closed.
- Suggestions start once the text contains a `\` or `/`.
