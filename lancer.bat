@echo off
REM Lance l'application en local (http://127.0.0.1:8000). Aucune donnée n'est envoyée sur Internet.
cd /d "%~dp0"
if not exist .venv py -3 -m venv .venv
REM Sans effet si tout est deja installe ; complete l'environnement apres une mise a jour
.venv\Scripts\python -m pip install -q --disable-pip-version-check -r requirements.txt
start "" http://127.0.0.1:8000
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
