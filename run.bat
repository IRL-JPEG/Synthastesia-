@echo off
setlocal
cd /d "%~dp0"
call :findpy
if not defined PY (
  echo Python was not found. Run setup.bat first.
  pause & exit /b 1
)
start "" cmd /c "timeout /t 4 >nul & start http://localhost:5180"
%PY% -X utf8 server.py
pause
exit /b 0

:findpy
where py >nul 2>nul && (set "PY=py -3" & exit /b 0)
for /f "delims=" %%p in ('where python 2^>nul ^| findstr /v /i "WindowsApps"') do if not defined PY set PY="%%p"
if defined PY exit /b 0
for /d %%d in ("%LOCALAPPDATA%\Programs\Python\Python3*") do if exist "%%d\python.exe" set PY="%%d\python.exe"
exit /b 0
