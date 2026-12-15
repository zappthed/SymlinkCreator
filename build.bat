@echo off
setlocal
cd /d "%~dp0"

echo Installing/updating PyInstaller...
py -m pip install --upgrade pyinstaller || goto :error

echo Building SymlinkCreator.exe ...
py -m PyInstaller --noconfirm --clean --onefile --windowed ^
    --name SymlinkCreator ^
    --icon icon.ico ^
    --version-file version_info.txt ^
    --add-data "icon.ico;." ^
    symlink_creator.py || goto :error

echo.
echo Done: dist\SymlinkCreator.exe
exit /b 0

:error
echo.
echo Build failed. Make sure Python 3.9+ (with tkinter) is installed and the "py" launcher works.
exit /b 1
