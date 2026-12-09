"""Cree le raccourci « Mindly Lab » (logo du cube) dans le menu Demarrer.

Usage (Python du venv) : python outils/raccourci.py
Ensuite : menu Demarrer, taper « Mindly Lab », clic droit, « Epingler a la barre des taches »
(Windows ne laisse pas un programme s'epingler tout seul).
Un clic lance l'outil ; s'il tourne deja, la page s'ouvre simplement dans le navigateur.
"""
import os
import subprocess
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
ICONE = RACINE / "app" / "static" / "mindly.ico"
# pythonw : l'outil tourne sans terminal (lien « Arreter l'outil » dans le menu). -X utf8 et -B comme lancer.bat.
PYTHONW = Path(os.environ["LOCALAPPDATA"]) / "mindly-expeditions" / "venv" / "Scripts" / "pythonw.exe"
CIBLES = [
    Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Mindly Lab.lnk",
]
# copie gardee par Windows quand le raccourci est epingle : mise a jour seulement si elle existe deja
EPINGLE = Path(os.environ["APPDATA"]) / "Microsoft" / "Internet Explorer" / "Quick Launch" / "User Pinned" / "TaskBar" / "Mindly Lab.lnk"


def creer(lnk: Path) -> None:
    # un .exe comme cible (pas un .bat) : le raccourci peut etre epingle a la barre des taches
    script = f"""
$s = (New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}')
$s.TargetPath = '{PYTHONW}'
$s.Arguments = '-X utf8 -B -m app.main'
$s.WorkingDirectory = '{RACINE}'
$s.IconLocation = '{ICONE},0'
$s.Description = "Outil de la boutique Mindly Lab"
$s.Save()
"""
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True)


if __name__ == "__main__":
    if not PYTHONW.is_file():
        raise SystemExit("Lance d'abord lancer.bat une fois (installation de l'outil).")
    for lnk in CIBLES + ([EPINGLE] if EPINGLE.exists() else []):
        if lnk.parent.is_dir():
            creer(lnk)
            print("Raccourci créé :", lnk)
