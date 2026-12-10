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
from app import main
o={}; main._champs_fiscaux({"name":"X","buyer_email":"a@b","country_iso":"GB","total_vat_cost":{"amount":500,"divisor":100,"currency_code":"EUR"},"transactions":[{"title":"t","price":{"amount":1000,"divisor":100,"currency_code":"EUR"}}],"message_from_buyer":"hi","is_gift":False},"",o)
print(o); assert o=={"country_iso":"GB","total_vat_cost":"5.00 EUR","transactions[0].price":"10.00 EUR","is_gift":False}
