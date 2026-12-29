@echo off
rem Opens the public link: runs the Cloudflare tunnel described in data\tunnel.yml.
rem Start the game first with run.bat. Close this window to take the link offline.
setlocal
cd /d "%~dp0"
where cloudflared >nul 2>nul || (echo ERROR: cloudflared was not found on PATH. Install it with: winget install Cloudflare.cloudflared & pause & exit /b 1)
if not exist "data\tunnel.yml" (echo ERROR: data\tunnel.yml is missing. It names the tunnel and the public host; it is not stored in git. & pause & exit /b 1)
if "%HG_PORT%"=="" set HG_PORT=8770
netstat -ano | findstr /r /c:":%HG_PORT% .*LISTENING" >nul || (echo ERROR: the game is not running on port %HG_PORT%. Start run.bat first, then run this again. & pause & exit /b 1)
echo The public link is live while this window stays open.
cloudflared tunnel --no-autoupdate --config data\tunnel.yml run
echo.
echo The tunnel stopped. The public link is offline now.
pause
