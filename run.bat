@echo off
rem Double-click this file to start the whole project in one window.
title MFT Shiraz - running
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0run.ps1" %*
pause
