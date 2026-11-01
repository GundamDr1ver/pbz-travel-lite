@echo off
setlocal
cd /d "%~dp0"
"runtime\python.exe" -B -m unittest discover -s . -p "test_*.py" -v
pause
