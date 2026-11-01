@echo off
setlocal
cd /d "%~dp0"
if not exist "runtime\pythonw.exe" (
  echo Missing runtime. Please extract the complete portable ZIP first.
  pause
  exit /b 1
)
start "" "runtime\pythonw.exe" -I -B "%~dp0launch.pyw"
