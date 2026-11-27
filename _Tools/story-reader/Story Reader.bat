@echo off
title Story Reader
cd /d "%~dp0"
rem `py` is the Python launcher the python.org installer always puts on PATH;
rem plain `python` can resolve to the Microsoft Store stub instead.
py -3 server.py
pause
