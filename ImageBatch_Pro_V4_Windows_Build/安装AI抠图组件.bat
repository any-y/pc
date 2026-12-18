@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -m pip install -r requirements-ai.txt
if errorlevel 1 (echo AI组件安装失败。& pause & exit /b 1)
echo AI组件安装完成。首次运行可能下载模型。
pause
