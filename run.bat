@echo off
title Screen Time Launcher
cd /d "%~dp0"

:: Проверка прав администратора
net session >nul 2>&1
if %errorLevel% neq 0 (
    powershell -Command "Start-Process '%~f0' -Verb RunAs"
    exit /b
)

:: Сигнал работающему экземпляру развернуться
echo %time% > "%~dp0.show_trigger"

:: Поиск уже работающего процесса pythonw
tasklist 2>NUL | findstr /I "pythonw" >NUL
if %errorLevel% equ 0 (
    timeout /t 1 /nobreak >nul
    exit /b
)

:: Если приложение не было запущено — запускаем
where pythonw >nul 2>&1
if %errorLevel% equ 0 (
    start "" pythonw "%~dp0run.pyw"
    exit /b
)

where python >nul 2>&1
if %errorLevel% equ 0 (
    start "" python "%~dp0main.py"
    exit /b
)

if exist "%LOCALAPPDATA%\Microsoft\WindowsApps\pythonw.exe" (
    start "" "%LOCALAPPDATA%\Microsoft\WindowsApps\pythonw.exe" "%~dp0run.pyw"
    exit /b
)

start "" python "%~dp0main.py"
exit /b
