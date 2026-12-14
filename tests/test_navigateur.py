# Ouverture dans Chrome, profil Mindly Lab : commande construite, sans rien lancer.
import os, sys
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import navigateur as N, config

lances, ouverts = [], []
N.subprocess.Popen = lambda cmd, **k: lances.append(cmd)
N.webbrowser.open = lambda u: ouverts.append(u)

N.chrome = lambda: Path("C:/Chrome/chrome.exe")
N.ouvrir(N.onglets_demarrage("http://localhost:8764/"), config.PROFIL_CHROME)
assert lances == [[str(Path("C:/Chrome/chrome.exe")), "--profile-directory=Profile 4",
                   "http://localhost:8764/", N.ETSY, N.COLISSIMO_PRO, N.COLISHIP, N.DELIVENGO]], lances
print("1 ok : Chrome, profil Mindly Lab, 5 onglets")

N.chrome = lambda: None
N.ouvrir(["http://localhost:8764/"], "Profile 4")
assert ouverts == ["http://localhost:8764/"] and len(lances) == 1
print("2 ok : sans Chrome, navigateur par défaut")
print("TOUT OK")
