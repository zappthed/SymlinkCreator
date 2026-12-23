@echo off
setlocal
cd /d "%~dp0"

echo Installing PyInstaller...
python -m pip install --upgrade pyinstaller || goto :err

echo Building SymlinkCreator.exe...
python -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name SymlinkCreator ^
  --icon assets\icon.ico ^
  --paths src ^
  --add-data "assets\icon.ico;assets" ^
  src\main.py || goto :err

rem Ship an editable icon next to the exe (replaceable without rebuilding)
copy /Y assets\icon.ico dist\icon.ico >nul

echo.
echo Done: dist\SymlinkCreator.exe  (+ dist\icon.ico)
exit /b 0

:err
echo Build failed.
exit /b 1
