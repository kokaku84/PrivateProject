@echo off
cd /d "%~dp0"
py -X utf8 _snapshot_today.py %*
