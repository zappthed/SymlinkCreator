# Symlink Creator

A small Windows GUI for creating **symbolic links** (file or folder) without typing `mklink`.

## Features

- **Environment variables** in either path, e.g. `%LOCALAPPDATA%\MyApp\Saves` (a live preview shows the resolved paths).
- **Creates the link's folder** if it doesn't exist yet. The **target is never created**.
- **Runs as administrator only when needed**: if Windows denies access, the app shows the UAC prompt and retries the job in an elevated helper.
- **Changeable icon** (window icon at runtime, file icon at build time; see below).
- Auto-detects file vs. folder targets; for a target that doesn't exist yet, pick *File* or *Folder* manually.
- Never overwrites: if something already exists at the link path, it stops with a message.

## Usage

1. Enter the **Link path**: where the link should appear, including its name.
2. Enter the **Target path**: what it points to (or use *File…* / *Folder…*).
3. Click **Create link**.

Example: link `%USERPROFILE%\Games\Saves` pointing to `D:\Backups\GameSaves`.

Paths must be absolute or start with a variable. A variable that isn't defined is reported as an error.

## Building the executable

Requires Windows with Python 3.9+ (including tkinter, which is part of the standard installer).

```bat
build.bat
```

The result is `dist\SymlinkCreator.exe` (single file, no console window). To run without building: `py symlink_creator.py`.

## Changing the icon

- **Executable file icon (Explorer, taskbar pin):** replace `icon.ico` with your own `.ico` and run `build.bat` again.
- **Window icon without rebuilding:** use **Change icon…** in the app (`.ico`, `.png`, `.gif`). The choice is saved in `%APPDATA%\SymlinkCreator\settings.json`. **Reset icon** restores the default. You can also drop an `icon.ico` next to the exe.

## Administrator rights: how it works

The app first tries to create the link as the current user. If Windows answers *access denied* / *privilege not held* (error 5 / 1314), it starts a hidden copy of itself with the `runas` verb, waits for it, and reports the result. Environment variables are expanded **before** elevating, so the path stays the same even if a different admin account approves the prompt.

Notes:
- Creating symlinks normally requires administrator rights, unless Windows **Developer Mode** is on (then no prompt appears).
- These are true symbolic links, not junctions or hard links.
- Elevation can't be skipped by security policy; if UAC is declined, nothing is created.

## Files

| File | Purpose |
|---|---|
| `symlink_creator.py` | Complete source (GUI + elevation) |
| `icon.ico` | Default icon, replaceable |
| `version_info.txt` | Exe metadata (description, version) |
| `make_icon.py` | Regenerates the default `icon.ico` (needs Pillow) |
| `requirements.txt` | Build dependencies (`pyinstaller`, `pillow`) |
| `build.bat` | Builds `dist\SymlinkCreator.exe` with PyInstaller |
