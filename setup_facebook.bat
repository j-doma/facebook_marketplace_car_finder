@echo off
cd /d "%~dp0"
echo This opens a separate browser profile for an ordinary Facebook login.
echo Do not enter your Facebook password into the Car Finder website.
py car_finder_v6.py --setup
pause
