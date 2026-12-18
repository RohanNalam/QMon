@echo off
rem Opens the Rarity Labs site in your browser, starting it first if it isn't already running.
rem The site runs in a minimized window titled "Rarity Labs site". Close that window to stop it.
rem New daily prices appear on their own after the 4 PM update: just refresh the page.
cd /d "%~dp0rarity-labs"
if not defined RARITY_PORT set RARITY_PORT=8765

netstat -ano | findstr /r /c:":%RARITY_PORT% .*LISTENING" >nul
if errorlevel 1 (
  echo Starting the Rarity Labs site...
  start "Rarity Labs site - close this window to stop it" /min ".venv\Scripts\python.exe" server.py
  for /l %%i in (1,1,60) do (
    ping -n 2 127.0.0.1 >nul
    netstat -ano | findstr /r /c:":%RARITY_PORT% .*LISTENING" >nul && goto open
  )
  echo The site did not start. Open the minimized "Rarity Labs site" window to see why.
  pause
  exit /b 1
)

:open
if not defined RARITY_NO_BROWSER start "" "http://127.0.0.1:%RARITY_PORT%/"
exit /b 0
