@echo off
rem Removes the public link for good: deletes the Cloudflare tunnel named in data\tunnel.yml and its local files.
setlocal
cd /d "%~dp0"
if not exist "data\tunnel.yml" (echo Nothing to remove: data\tunnel.yml does not exist. & pause & exit /b 0)
for /f "tokens=2" %%i in ('findstr /b "tunnel:" data\tunnel.yml') do set TID=%%i
echo This deletes tunnel %TID% from your Cloudflare account. Close link-start.bat first.
choice /m "Continue"
if errorlevel 2 exit /b 0
cloudflared tunnel cleanup %TID%
cloudflared tunnel delete %TID% || (echo ERROR: Cloudflare refused to delete the tunnel. Close every window running it and try again. & pause & exit /b 1)
del "%USERPROFILE%\.cloudflared\%TID%.json" 2>nul
del "data\tunnel.yml"
echo Done. One step is left for you: delete the CNAME record of the public host in the Cloudflare dashboard (DNS page of the domain).
pause
