@echo off
chcp 65001 >nul
cd /d "%~dp0"
python imagebatch_pro.py
if errorlevel 1 pause
