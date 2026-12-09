@echo off
rem Atelier cubes (à part de l'outil de la boutique) : http://127.0.0.1:8770/
cd /d "%~dp0"
"%LOCALAPPDATA%\mindly-expeditions\venv\Scripts\python.exe" -X utf8 serveur.py
