@echo off
rem Starts NEXUS from its source code. The first time, it prepares what it needs.
rem To use NEXUS without the source code, install NEXUS-Setup.exe from the Releases page.
setlocal
title NEXUS
cd /d "%~dp0"

where python >nul 2>nul || (echo Python 3.12 or newer is needed: https://www.python.org/downloads/ & pause & exit /b 1)
where npm >nul 2>nul || (echo Node.js 22 or newer is needed: https://nodejs.org/ & pause & exit /b 1)
python -c "import sys; sys.exit(sys.version_info < (3, 12))" || (echo Python 3.12 or newer is needed. & pause & exit /b 1)

if not exist "backend\.venv\Scripts\nexus.exe" (
  echo Preparing the service. This takes a few minutes, once.
  python -m venv backend\.venv || goto failed
  backend\.venv\Scripts\python -m pip install --quiet --disable-pip-version-check -e "backend[voice,documents,vision,windows]" || goto failed
)
if not exist "desktop\dist\index.html" (
  echo Building the window, once.
  pushd desktop
  call npm ci --no-audit --no-fund || goto failed
  call npm run build || goto failed
  popd
)

echo Starting NEXUS. Close this window or run Stop-NEXUS.bat to end it.
backend\.venv\Scripts\nexus.exe serve --open
exit /b %errorlevel%

:failed
echo.
echo Something did not work. The lines above say what.
pause
exit /b 1
