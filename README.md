# Symlink Creator

> A small Windows GUI for creating and managing **symbolic links, hard links and junctions** — with environment-variable paths, automatic admin elevation, and a built-in panel to browse and edit the links that already exist.

Written in Python (Tkinter, no third-party runtime dependencies) and packaged as a single `SymlinkCreator.exe`.

## Features

- **Three link types** — Symbolic Link (file or folder), Hard Link, and Junction.
- **Environment variables in paths** — `%LOCALAPPDATA%`, `%APPDATA%`, `$HOME`, `${USERPROFILE}`, `$env:TEMP` and `~` all work in both the link and target fields. A live preview shows what each path resolves to.
- **Path suggestions** — matching files and folders appear under every path box as you type. Up and Down choose, Tab or Enter accepts, Esc closes. They are read from the disk each time; nothing you type is stored.
- **Creates the link's folder, never the target** — missing parent folders of the new link are created automatically. If the target does not exist, the tool refuses (or, for symlinks, asks before creating a dangling link) instead of inventing it.
- **Runs as administrator when needed** — if Windows answers *access denied* or *privilege not held*, the operation is re-run through a UAC prompt. The main window stays unprivileged.
- **Manage panel** — scan a directory (optionally including subdirectories) and see every symlink and junction with its target and whether it is broken. Edit a link's target, delete links, or jump to them in Explorer. Hard links can optionally be listed too.
- **Sortable list** — click a column heading in the Manage panel to sort by it, and again to reverse. Case is ignored and numbers sort naturally (`file2` before `file10`).
- **Light and dark theme** — choose System, Light or Dark at the top right. System follows the Windows app setting, changes apply immediately, and the choice is remembered.
- **Replaceable icon** — ships with a bundled app icon, and lets you override it without rebuilding; see [Custom icon](#custom-icon).

## Link types at a glance

| Type | Points to | Needs admin? | Notes |
|---|---|---|---|
| Symbolic Link | file or folder | Usually (unless Developer Mode is on) | Relative or absolute, can cross drives |
| Hard Link | file only | No | Must be on the same drive as the target |
| Junction | folder only | No | Absolute path, local drives |

## Usage

1. Download `SymlinkCreator.exe` from the [Releases](../../releases) page, or [build it yourself](#building-from-source).
2. **Create link** tab: choose a type, enter the new link path and the existing target, press **Create link**.
3. **Manage links** tab: enter a directory, press **Scan**. Double-click a row to change its target, or select rows and press **Delete link**.

Examples:

```
Link:   %LOCALAPPDATA%\MyGame\Saves
Target: D:\Backups\MyGame\Saves          (type: Junction)

Link:   $HOME\Documents\notes.txt
Target: E:\Sync\notes.txt                (type: Symbolic Link)
```

Deleting a link from the panel removes only the link. The target is never touched, and the tool refuses to delete anything that is not a link.

## Custom icon

The app ships with a bundled icon (`assets/icon.ico`), and you can replace either part:

- **Window and taskbar icon** — put your own `icon.ico` in the same folder as `SymlinkCreator.exe`. It overrides the bundled icon on the next start, no rebuild needed.
- **Icon of the `.exe` file in Explorer** — this is baked in at build time. Replace `assets/icon.ico` and rebuild.

Use a multi-size `.ico` (16, 32, 48, 256 px) for best results.

## Building from source

Requires Windows and Python 3.9+.

```bat
git clone <your-repo-url>
cd SymlinkCreator
build.bat
```

The result is `dist\SymlinkCreator.exe`. To run without building: `python src\main.py`.

A GitHub Actions workflow (`.github/workflows/build.yml`) builds the exe on every push and attaches it to releases when you push a `v*` tag.

Run the tests with `python -m pytest tests`. Tests that create symlinks are skipped automatically when the OS does not allow it.

## Project layout

```
src/core.py        link logic, scanning, path expansion, elevation (no GUI)
src/gui.py         Tkinter interface
src/path_entry.py  path box with suggestions
src/theme.py       light/dark theme and the saved choice
src/main.py        entry point (GUI, or the elevated helper via --job)
assets/icon.ico    bundled application icon
tests/             pytest suite
build.bat          PyInstaller build script
```

## How elevation works

When an operation fails with *access denied*, the app starts itself again with the `runas` verb and a single base64-encoded job (create / delete / retarget) on the command line. That helper performs just that one operation and exits; the result is reported back to the main window. Editing a link creates the replacement under a temporary name first, so a failed edit never loses the original link.

## Limitations

- Windows only (the core logic is cross-platform, but junctions and elevation are Windows features).
- Hard links cannot be retargeted: delete the name and create a new link.
- A hard link has no "target", so the panel shows how many names share the file; each name is listed.
- Junction targets must exist and be folders.
- Dialogs drawn by Windows (message boxes and file pickers) may stay light in dark mode.

## License

MIT — see [LICENSE](LICENSE).
