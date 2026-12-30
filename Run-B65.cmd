@echo off
cd /d "%~dp0"
python -B bench.py --gpu b65 --idle-wait 43200 --publish %*
exit /b %errorlevel%
