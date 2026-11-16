@echo off
title Home Care Portal - Saudi German Hospital
if exist "%~dp0dist\HomeCarePortal.exe" (
    start "" "%~dp0dist\HomeCarePortal.exe"
) else (
    "C:\Antigravity\.venv\Scripts\pythonw.exe" "%~dp0app_launcher.py"
)
