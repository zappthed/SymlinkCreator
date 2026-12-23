@echo off
setlocal
cd /d "%~dp0"

echo Installing PyInstaller...
python -m pip install --upgrade pyinstaller || goto :err

echo Building SymlinkCreator.exe...
python -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name SymlinkCreator ^
  --icon "%~dp0assets\icon.ico" ^
  --add-data "%~dp0assets\icon.ico;assets" ^
  --specpath build ^
  --paths src ^
  src\main.py || goto :err

echo.
echo Done: dist\SymlinkCreator.exe
exit /b 0

:err
echo Build failed.
exit /b 1
