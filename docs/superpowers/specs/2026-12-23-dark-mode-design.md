# Dark mode: design

Status: approved in conversation, 2026-12-23

## Intent

Stop Symlink Creator being a bright white window on a dark desktop, while still
letting people choose an appearance different from the Windows one.

## Goals

- A **Theme: System / Light / Dark** selector at the top right, level with the tabs. Default: System.
- Changes apply immediately and keep typed paths, the activity log and scan results.
- The choice is remembered between launches. Missing, unreadable or invalid means System.
- On System, the app follows Windows while it is open.
- Dark covers both tabs, the edit window, and the title bar where Windows supports it.

## Non-goals

- Theming message boxes and file pickers; Windows draws them.
- Custom colours or additional themes.
- Changing how light mode looks.

## Constraints

- No third-party runtime dependencies (README promise).
- Python 3.9+; must work from source and as the PyInstaller one-file exe.
- A failure to read the Windows setting, save the choice or darken the title bar
  must never stop the app from starting or working.
- The elevated `--job` helper must not load any theme code.

## Approaches

1. **Own palette on Tk's built-in `clam` theme (chosen).** No dependencies and full
   control of colours. Looks flatter than native.
2. **Third-party theme (e.g. sv-ttk).** More polished, but breaks the no-dependency
   promise and enlarges the exe.
3. **Recolour the current `vista` theme.** Not viable: Windows draws those controls
   and mostly ignores custom colours.

## Design

- Light keeps the current theme choice (`vista`, else `clam`) and current colours.
- Dark uses `clam` with a dark grey background, off-white text, blue selection,
  softer grey hints and a lighter red for broken links.
- Hint text uses a named style, not fixed colours, so it follows the theme. The log
  box, broken-link rows and combo box drop-down are recoloured explicitly.
- The preference is a small JSON file in `%APPDATA%\SymlinkCreator`.
- System reads `AppsUseLightTheme` from the registry and rechecks it periodically.
  If it cannot be read, use light.

## Testing

- Automated: preference load/save including bad files, and theme resolution.
- By running the app: live switching in both directions with state kept, the edit
  window, title bar, selection, disabled and hover states.
