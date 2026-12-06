@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist ".venv\Scripts\pythonw.exe" goto needsetup

start "" ".venv\Scripts\pythonw.exe" main.py
exit /b 0

:needsetup
echo.
echo  没找到 .venv 虚拟环境，先在项目目录执行：
echo.
echo     python -m venv .venv
echo     .venv\Scripts\pip install -r requirements.txt
echo.
pause
exit /b 1
