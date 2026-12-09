"""Atelier cubes : démarre le serveur de l'atelier (dossier atelier/, à part de l'outil) s'il ne
tourne pas encore, pour le bouton « Atelier cubes » du menu. Rien de l'atelier n'est importé ici :
il tourne dans son propre processus, sans fenêtre, et continue si l'outil redémarre."""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
SERVEUR = RACINE / "atelier" / "serveur.py"
PORT = 8770
URL = f"http://127.0.0.1:{PORT}/"
JOURNAL = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "mindly-expeditions" / "atelier.log"


def en_marche() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=0.3):
            return True
    except OSError:
        return False


def _python() -> str:
    """Le Python de l'outil, en version console (pythonw n'a pas de sortie à journaliser)."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and (exe.parent / "python.exe").exists():
        return str(exe.parent / "python.exe")
    return str(exe)


def demarrer(attente: float = 20) -> tuple[bool, str]:
    """(prêt, message). Lance l'atelier s'il ne répond pas, puis attend qu'il réponde."""
    if en_marche():
        return True, ""
    if not SERVEUR.exists():
        return False, f"Atelier introuvable : {SERVEUR}"
    JOURNAL.parent.mkdir(parents=True, exist_ok=True)
    sortie = open(JOURNAL, "a", encoding="utf-8")
    sortie.write(f"\n--- démarrage de l'atelier {datetime.now():%Y-%m-%d %H:%M:%S}\n")
    sortie.flush()
    env = dict(os.environ, PYTHONUTF8="1")
    drapeaux = 0
    if os.name == "nt":
        drapeaux = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    try:
        proc = subprocess.Popen([_python(), "-X", "utf8", str(SERVEUR), "--sans-navigateur"],
                                cwd=str(SERVEUR.parent), stdin=subprocess.DEVNULL, stdout=sortie,
                                stderr=subprocess.STDOUT, env=env, creationflags=drapeaux)
    except OSError as e:
        return False, f"L'atelier n'a pas pu démarrer : {e}"
    finally:
        sortie.close()
    fin = time.time() + attente
    while time.time() < fin:
        if en_marche():
            return True, "Atelier cubes démarré."
        if proc.poll() is not None:
            return False, f"L'atelier s'est arrêté au démarrage (code {proc.returncode}). Détails : {JOURNAL}"
        time.sleep(0.25)
    return False, f"L'atelier ne répond pas après {attente:.0f} s. Détails : {JOURNAL}"
