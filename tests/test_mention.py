# Prelude commun : les tests tournent sur une COPIE de l'outil dans un dossier temporaire,
# avec une fausse configuration. Ils ne touchent ni au vrai dossier, ni a la vraie base, ni a Etsy.
import os, sys, shutil, tempfile
_ICI = os.path.dirname(os.path.abspath(__file__))
T = tempfile.mkdtemp(prefix="mindly-test-")
P = os.path.join(T, "proj")
shutil.copytree(os.path.dirname(_ICI), P, ignore=shutil.ignore_patterns(
    ".git", "exports", "messages", "coliship", "etiquettes", "archives", "tests", "__pycache__", "photos", "atelier"))
import atexit; atexit.register(shutil.rmtree, T, True)   # copie effacee a la fin du test (sinon ~150 Mo par test dans %TEMP%)
import glob as _g, time as _t   # restes verrouilles par Windows (base SQLite encore ouverte a la sortie) : effaces au test suivant
[shutil.rmtree(_v, True) for _v in _g.glob(os.path.join(tempfile.gettempdir(), "mindly-test-*")) if _t.time() - os.path.getmtime(_v) > 3600]
shutil.copytree(os.path.join(_ICI, "cfg"), os.path.join(T, "cfg"))
import sys; sys.path.insert(0,P)
from app import vue
b=dict(valeur_articles=29.9,frais_port=13.0,devise="EUR")
assert "VAT 370" in vue._mention(dict(b,pays_iso="GB",taxe_collectee=8.58)) and "aucune taxe" not in vue._mention(dict(b,pays_iso="GB",taxe_collectee=8.58))
assert "aucune taxe" in vue._mention(dict(b,pays_iso="GB",taxe_collectee=0))
assert "VAT 370" in vue._mention(dict(b,pays_iso="GB")) and "aucune" not in vue._mention(dict(b,pays_iso="GB"))
m=vue._mention(dict(b,pays_iso="CH",taxe_collectee=3.39)); assert m.startswith("Etsy a collecté 3,39 EUR"), m
for p,t in (("CA",0),("US",4.2),("DE",0),("DE",5),("CH",None),("AE",0)): assert vue._mention(dict(b,pays_iso=p,taxe_collectee=t))=="", p
print("mention ok")
