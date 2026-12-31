@echo off
rem Sends the last committed version of the game to the server and restarts it there. Student data is not touched.
setlocal
cd /d "%~dp0"
if not exist "data\server.txt" (echo ERROR: data\server.txt is missing. Line 1: user@address of the server. Line 2: full path of its key file. It is not stored in git. & pause & exit /b 1)
set "HOST="
set "KEY="
for /f "usebackq delims=" %%a in ("data\server.txt") do if not defined HOST (set "HOST=%%a") else (set "KEY=%%a")
if not exist "%KEY%" (echo ERROR: the server key was not found: %KEY% & pause & exit /b 1)
git -c core.autocrlf=false -c core.eol=lf archive -o "%TEMP%\kimia.tar" HEAD server web manage.py requirements.txt deploy || (echo ERROR: git could not pack the last commit. & pause & exit /b 1)
scp -q -o BatchMode=yes -i "%KEY%" "%TEMP%\kimia.tar" %HOST%:/root/kimia.tar || (echo ERROR: the server did not accept the connection. Check the internet and the key. & pause & exit /b 1)
ssh -o BatchMode=yes -i "%KEY%" %HOST% "tar -x -O -f /root/kimia.tar deploy/update.sh | bash" || (echo ERROR: the update failed. The lines above say why. & pause & exit /b 1)
del "%TEMP%\kimia.tar"
pause
