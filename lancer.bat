@echo off
chcp 65001 >nul
title Outil expedition Mindly Lab
set PYTHONDONTWRITEBYTECODE=1
set PYTHONUTF8=1
cd /d "%~dp0"
set "VENV=%LOCALAPPDATA%\mindly-expeditions\venv"
if not exist "%VENV%\Scripts\python.exe" (
  echo Premiere utilisation : installation, une a deux minutes...
  where py >nul 2>nul && (py -3 -m venv "%VENV%") || (python -m venv "%VENV%")
  if errorlevel 1 (
    echo.
    echo Python est introuvable. Installe Python 3 depuis python.org puis relance.
    pause
    exit /b 1
  )
)
"%VENV%\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
  echo.
  echo L installation des composants a echoue. Verifie la connexion internet.
  pause
  exit /b 1
)
"%VENV%\Scripts\python.exe" -m app.main
if errorlevel 1 pause
