# Prelude commun : les tests tournent sur une COPIE de l'outil dans un dossier temporaire,
# avec une fausse configuration. Ils ne touchent ni au vrai dossier, ni a la vraie base, ni a Etsy.
import os, sys, shutil, tempfile
_ICI = os.path.dirname(os.path.abspath(__file__))
T = tempfile.mkdtemp(prefix="mindly-test-")
P = os.path.join(T, "proj")
shutil.copytree(os.path.dirname(_ICI), P, ignore=shutil.ignore_patterns(
    ".git", "exports", "messages", "coliship", "etiquettes", "archives", "tests", "__pycache__", "photos", "atelier"))
import atexit; atexit.register(shutil.rmtree, T, True)   # copie effacee a la fin du test (sinon ~150 Mo par test dans %TEMP%)
import subprocess as _sp   # garde-fou : un test n'ouvre jamais de vraie fenetre Claude et n'appelle jamais claude
_vrai_popen, _vrai_run = _sp.Popen, _sp.run
def _est_claude(cmd): return isinstance(cmd, (list, tuple)) and bool(cmd) and "claude" in os.path.basename(str(cmd[0])).lower()
class _FausseFenetre:
    pid, returncode = 0, 0
    def poll(self): return 0
    def wait(self, *a, **k): return 0
class _popen(_vrai_popen):   # sous-classe : d'autres modules heritent de subprocess.Popen
    def __new__(cls, cmd, *a, **k): return _FausseFenetre() if _est_claude(cmd) else super().__new__(cls)
def _run(cmd, *a, **k):
    if _est_claude(cmd): raise RuntimeError("test : appel de claude bloque")
    return _vrai_run(cmd, *a, **k)
_sp.Popen, _sp.run = _popen, _run
import glob as _g, time as _t   # restes verrouilles par Windows (base SQLite encore ouverte a la sortie) : effaces au test suivant
[shutil.rmtree(_v, True) for _v in _g.glob(os.path.join(tempfile.gettempdir(), "mindly-test-*")) if _t.time() - os.path.getmtime(_v) > 3600]
shutil.copytree(os.path.join(_ICI, "cfg"), os.path.join(T, "cfg"))
import sys, os, tempfile, pathlib
sys.path.insert(0, P)
from app import photos, fiche, vue
tmp = pathlib.Path(tempfile.mkdtemp(dir=T)); photos.DOSSIER = tmp / "photos"
T = photos.toutes(); cles = [c["cle"] for m in T for c in m["cases"]]
assert len(cles) == 24 and len(set(cles)) == 24, cles
K = photos.cle_article
S = "Stand / Socle"; A = "Stickers color / Couleur autocollants"
assert K(1298507900, "x", [[A, "Black and white"], [S, "White / Blanc"]]) == "pi-noirblanc-socle-blanc"
assert K(1298507900, "x", [[A, "Classic colors"], [S, "Black / Noir"]]) == "pi-classique-socle-noir"
assert K(1321798339, "x", [[S, "Black / Noir"], [A, "Black / Noir"]]) == "chimie-noir-socle-noir"
assert K(1312509091, "x", [[A, "Classic / Classique"], [S, "White / Blanc"]]) == "physique-classique-socle-blanc"
assert K(1535018270, "x", [[A, "Black"], [S, "White / Blanc"]]) == "periodique-noir-socle-blanc"
assert K(1555886872, "x", [["Colors / Couleurs", "Classic"]]) == "globe-classique"
assert K(1555886872, "x", [["Colors / Couleurs", "Black"]]) == "globe-noir"
assert K(1401242459, "x", [[S, "White / Blanc"]]) == "code-socle-blanc"
assert K(4355488588, "x", [[S, "Black / Noir"]]) == "minecraft-textures-socle-noir"
assert K(1454809742, "x", [[S, "Black / Noir"]]) == "minecraft-periodique-socle-noir"
assert K(None, "Minecraft Periodic Table Cube", [[S, "Black / Noir"]]) == "minecraft-periodique-socle-noir"
assert K(999, "Pi Rubik's cube - 100 digits", [[A, "Classic colors"], [S, "Black / Noir"]]) == "pi-classique-socle-noir"
assert K(999, "Spinning top", []) is None
assert K(1298507900, "x", [[S, "Black / Noir"]]) is None      # autocollants manquants
for k in [K(1298507900, "x", [[A, "Black and white"], [S, "White / Blanc"]])]: assert k in cles
jpg = b"\xff\xd8\xff" + b"0"*50
assert photos.type_image(jpg) == ".jpg" and photos.type_image(b"MZ...") is None
photos.enregistrer("globe-noir", jpg); assert photos.fichier("globe-noir").name == "globe-noir.jpg"
photos.enregistrer("globe-noir", b"\x89PNG\r\n\x1a\n" + b"1"*20, ".png")
assert photos.fichier("globe-noir").name == "globe-noir.png"
arch = list((photos.DOSSIER / "archives").iterdir()); assert len(arch) == 1 and arch[0].read_bytes() == jpg
print("photos ok")
