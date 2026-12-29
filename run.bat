@echo off
rem Habashy Chemistry Game - starts the local server and opens the browser.
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Setting up the Python environment for the first time...
  python -m venv .venv || (echo ERROR: Python was not found. Install Python 3.11+ and run this again. & pause & exit /b 1)
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || (echo ERROR: Installing the packages failed. See the lines above. & pause & exit /b 1)
)
set PYTHONIOENCODING=utf-8
if "%HG_PORT%"=="" set HG_PORT=8770
netstat -ano | findstr /r /c:"127.0.0.1:%HG_PORT% .*LISTENING" >nul && (
  echo The game is already running - opening it in the browser.
  start "" "http://127.0.0.1:%HG_PORT%"
  exit /b 0
)
echo Close this window to stop the server.
start "" /b powershell -NoProfile -WindowStyle Hidden -Command "for ($i = 0; $i -lt 120; $i++) { try { (New-Object Net.Sockets.TcpClient('127.0.0.1', %HG_PORT%)).Close(); Start-Process 'http://127.0.0.1:%HG_PORT%'; exit } catch { Start-Sleep -Milliseconds 500 } }"
".venv\Scripts\python.exe" -m server.main
echo.
echo The server stopped. If that was not you, read the lines above for the reason.
pause
