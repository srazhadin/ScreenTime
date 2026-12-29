@echo off
chcp 65001 >nul
cd /d "%~dp0\.."

echo [1/2] Building ScreenTime.exe with PyInstaller...
pyinstaller --noconfirm --clean --distpath "%~dp0..\dist" --workpath "%~dp0..\build" "%~dp0ScreenTime.spec"
if %errorlevel% neq 0 (
    echo PyInstaller build failed!
    exit /b %errorlevel%
)

echo [2/2] Compiling Inno Setup installer...
set "ISCC="
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if exist "%LocalAppData%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LocalAppData%\Programs\Inno Setup 6\ISCC.exe"

if "%ISCC%"=="" (
    echo Inno Setup 6 ^(ISCC.exe^) not found!
    exit /b 1
)

"%ISCC%" "%~dp0ScreenTime.iss"
if %errorlevel% neq 0 (
    echo ISCC build failed!
    exit /b %errorlevel%
)

echo Done! Installer created in release\ScreenTime_Setup_v2.0.exe
exit /b 0
