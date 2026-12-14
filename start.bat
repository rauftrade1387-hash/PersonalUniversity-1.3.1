@echo off
REM ============================================================
REM  Personal University - launcher for Windows (no install needed
REM  beyond Python). Double-click this file.
REM ============================================================
setlocal
cd /d "%~dp0"
if exist "runtime\python\python.exe" (
  set PY="runtime\python\python.exe"
) else (
  set PY=python
)
echo Starting Personal University...
start "" http://127.0.0.1:8765
%PY% run.py --port 8765
pause
