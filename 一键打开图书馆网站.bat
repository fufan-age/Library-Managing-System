@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0一键启动图书馆网站.ps1"
if errorlevel 1 (
    echo.
    echo 网站启动失败，请查看上方提示。
    pause
)
endlocal
