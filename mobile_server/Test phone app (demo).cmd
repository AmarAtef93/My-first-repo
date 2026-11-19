@echo off
rem Phone app test on this Wi-Fi with made-up patients. Sign in on the phone: staff ID 900001, PIN 2468.
cd /d "%~dp0"
"C:\Antigravity\.venv\Scripts\python.exe" run_local_test.py --demo
pause
