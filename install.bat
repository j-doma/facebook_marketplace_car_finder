@echo off
cd /d "%~dp0"
echo Installing Python dependencies...
py -m pip install --upgrade pip
py -m pip install -r requirements.txt
echo.
echo Installing Playwright Chromium...
py -m playwright install chromium
echo.
echo Installing optional city distance data...
py geo_distance.py
echo Installation complete. Double-click run.bat to start Facebook Marketplace Car Automation.
pause
