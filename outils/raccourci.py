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
LANCEUR = RACINE / "lancer.bat"
CMD = Path(os.environ["WINDIR"]) / "System32" / "cmd.exe"
CIBLES = [
    Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Mindly Lab.lnk",
]


def creer(lnk: Path) -> None:
    # cmd.exe comme cible : un raccourci vers un .bat ne peut pas etre epingle a la barre des taches
    script = f"""
$s = (New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}')
$s.TargetPath = '{CMD}'
$s.Arguments = '/c ""{LANCEUR}""'
$s.WorkingDirectory = '{RACINE}'
$s.IconLocation = '{ICONE},0'
$s.Description = "Outil de la boutique Mindly Lab"
$s.WindowStyle = 7
$s.Save()
"""
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True)


if __name__ == "__main__":
    for lnk in CIBLES:
        if lnk.parent.is_dir():
            creer(lnk)
            print("Raccourci créé :", lnk)
