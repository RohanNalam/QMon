@echo off
rem Runs the daily update right now, the same one the 4 PM scheduled task runs.
rem Safe to run any number of times: days already saved are skipped, and missed days are filled in.
cd /d "%~dp0rarity-labs"
".venv\Scripts\python.exe" daily.py
echo.
echo Done. Refresh the Rarity Labs page in your browser to see the new numbers.
pause
