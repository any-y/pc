@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
if errorlevel 1 (echo 安装失败，请检查Python环境。& pause & exit /b 1)
echo 安装完成。
pause
