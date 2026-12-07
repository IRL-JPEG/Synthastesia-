@echo off
setlocal
cd /d "%~dp0"
call :findpy
if not defined PY (
  echo.
  echo Python was not found. Install Python 3.12, 3.13 or 3.14 from https://www.python.org/downloads/
  echo and tick "Add python.exe to PATH" in the installer. Then run setup.bat again.
  pause & exit /b 1
)
echo Using %PY%
%PY% -c "import sys; print('Python', sys.version.split()[0])"

echo.
echo === Core packages ===
%PY% -m pip install --upgrade pip
%PY% -m pip install --prefer-binary -r requirements.txt || goto :fail

echo.
set "EXTRAS="
set /p EXTRAS=Also install the cover search and WASABI artist search? About 2 GB. [y/N]
if /i "%EXTRAS%"=="y" (
  %PY% -m pip install --prefer-binary -r requirements-culture.txt || goto :fail
  if not exist wsim-tools\wsim_text.py (
    where git >nul 2>nul && git clone https://github.com/gfazekas-decpbh/wsim-tools || echo Git not found: download https://github.com/gfazekas-decpbh/wsim-tools as a zip and unzip it here as a folder named wsim-tools
  )
)

echo.
echo === API keys ===
%PY% setup_keys.py
echo.
echo Setup done. Double-click run.bat to start the studio.
pause
exit /b 0

:fail
echo.
echo A package failed to install. Copy everything above into the chat.
pause
exit /b 1

:findpy
rem 1) the py launcher (installed with python.org Python; never the Microsoft Store stub)
where py >nul 2>nul && (set "PY=py -3" & exit /b 0)
rem 2) python on PATH, skipping the Microsoft Store alias in WindowsApps
for /f "delims=" %%p in ('where python 2^>nul ^| findstr /v /i "WindowsApps"') do if not defined PY set PY="%%p"
if defined PY exit /b 0
rem 3) the default per-user install folder
for /d %%d in ("%LOCALAPPDATA%\Programs\Python\Python3*") do if exist "%%d\python.exe" set PY="%%d\python.exe"
exit /b 0
