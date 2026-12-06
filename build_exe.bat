@echo off
setlocal
cd /d "%~dp0"
python build_exe.py
if errorlevel 1 (
    echo [ERROR] PyInstaller build failed.
    exit /b 1
)
echo [OK] Build finished.
endlocal
