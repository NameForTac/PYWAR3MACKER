@echo off
chcp 65001 >nul
setlocal
set "ROOT=%~dp0"
set "DIST_EXE=%ROOT%dist\PY作图小助手.exe"
set "ROOT_EXE=%ROOT%PY作图小助手.exe"
set "PY_MAIN=%ROOT%main.py"
if "%~1"=="" (
    if exist "%DIST_EXE%" (
        start "" "%DIST_EXE%"
    ) else if exist "%ROOT_EXE%" (
        start "" "%ROOT_EXE%"
    ) else (
        start "" pythonw "%PY_MAIN%"
    )
    exit /b 0
)
python "%PY_MAIN%" %*
endlocal
