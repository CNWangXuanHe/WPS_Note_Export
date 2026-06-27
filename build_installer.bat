@echo off
setlocal

echo ===========================================
echo WPS Note Export Tool - Build Installer
echo ===========================================
echo.

REM Check if Inno Setup compiler is available
where iscc >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] Inno Setup compiler iscc.exe not found.
    echo Please download and install Inno Setup from:
    echo https://jrsoftware.org/isinfo.php
    echo Make sure iscc.exe directory is in system PATH.
    exit /b 1
)

REM Step 1: Build directory-mode EXE
echo [1/2] Building directory-mode EXE...
python -m pip install -r wps_note_tool\requirements.txt
if errorlevel 1 (
    echo [ERROR] Failed to install dependencies.
    exit /b 1
)
python build_exe.py
if errorlevel 1 (
    echo [ERROR] Failed to build EXE.
    exit /b 1
)

REM Step 2: Build installer
echo.
echo [2/2] Building installer...
iscc installer.iss
if %errorlevel% neq 0 (
    echo [ERROR] Failed to build installer.
    exit /b 1
)

echo.
echo ===========================================
echo Installer created in: build\installer
echo ===========================================
endlocal
