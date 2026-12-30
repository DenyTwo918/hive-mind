@echo off
cd /d "%~dp0"
python -B bench.py --gpu amd --idle-wait 43200 --publish %*
exit /b %errorlevel%
