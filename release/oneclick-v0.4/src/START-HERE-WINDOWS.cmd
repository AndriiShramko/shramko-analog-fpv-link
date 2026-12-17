@echo off
rem Shramko Analog FPV Link v0.4 one-click start for Windows. Plain text: you can read it, and _oneclick\launcher.ps1.
rem If Windows warns "Windows protected your PC" or "publisher could not be verified": the file is not signed.
rem Choose "More info" and "Run anyway" (or "Run"). READ-ME-FIRST.txt explains why and how to check it.
title Shramko Analog FPV Link
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0_oneclick\launcher.ps1" %*
if errorlevel 1 pause
