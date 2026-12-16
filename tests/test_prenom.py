# Prelude commun : les tests tournent sur une COPIE de l'outil dans un dossier temporaire,
# avec une fausse configuration et de fausses commandes. Ils ne touchent ni au vrai dossier,
# ni a la vraie base, ni a Etsy, et ne lancent aucune vraie fenetre Claude.
import os, sys, shutil, tempfile, json
from pathlib import Path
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
os.environ["MINDLY_CONFIG_DIR"] = os.path.join(T, "cfg")
sys.path.insert(0, P)
from app import main, etsy, analyse, vue, lots

def M(a): return {"amount": a, "divisor": 100, "currency_code": "EUR"}
def rec(i, pays):
    return {"receipt_id": i, "name": "TEST DOE", "first_line": "1 rue Test", "second_line": "", "city": "Testville",
            "state": "", "zip": "75001", "country_iso": pays, "formatted_address": "TEST DOE\n1 rue Test\n75001 Testville\n" + pays,
            "buyer_email": "t@exemple.com", "created_timestamp": 1796000000, "subtotal": M(2500), "total_shipping_cost": M(600),
            "message_from_buyer": None, "is_gift": False,
            "transactions": [{"title": "Cube test", "quantity": 1, "price": M(2500), "variations": []}]}
COMMANDES = [rec(201, "FR"), rec(202, "DE"), rec(203, "FR"), rec(204, "FR")]
etsy.Etsy._get = lambda self, chemin, params=None: ({"user_id": 1, "shop_id": 42} if chemin == "/users/me"
                                                     else {"count": len(COMMANDES), "results": COMMANDES})
PRENOMS = {201: "", 202: "", 203: "", 204: "Jane"}
def fake_claude(entrees, dossier, modele=""):
    return [{"id": e["id"], "civilite": "", "prenom": PRENOMS[int(e["id"])], "nom": "Doe",
             "societe": "ACME" if int(e["id"]) == 203 else "", "professionnel": int(e["id"]) == 203,
             "numero_voie": e["ligne1"], "batiment": "", "complement": "", "code_postal": e["code_postal"],
             "commune": e["ville"], "etat_province": "", "alertes": []} for e in entrees]
analyse.appeler_claude = fake_claude
lots.shutil.which = lambda n: "/x/claude"
lots.subprocess.Popen = lambda cmd, **k: None

main.demarrer_etat(); assert main.E.cfg, main.E.erreur_config
main.E.etsy._ecrire_jetons({"access_token": "1.x", "refresh_token": "r", "expires_in": 3600})
main.recuperer()
for t in main.threading.enumerate():
    if t is not main.threading.current_thread() and not t.daemon:
        t.join(30)
import time
for _ in range(100):
    if all(main.E.base.commande(i)["adresse"] for i in PRENOMS): break
    time.sleep(0.1)
f = {i: vue.effective(main.E.base.commande(i)) for i in PRENOMS}
assert f[201]["prenom"] == "NC.", f[201]["prenom"]
assert f[202]["prenom"] == ""                   # hors de France : inchange
assert f[203]["prenom"] == ""                   # societe : pas de prenom pour Colissimo Pro
assert f[204]["prenom"] == "Jane"
assert lots.colis_colissimo(f[201])["prenom"] == "NC."
print("1 ok : NC. pour une commande française sans prénom seulement")
main.E.base.maj(201, corrections={"prenom": "Paul"})
assert vue.effective(main.E.base.commande(201))["prenom"] == "Paul"
main.E.base.maj(201, corrections={"prenom": ""})
assert vue.effective(main.E.base.commande(201))["prenom"] == "NC."
print("2 ok : correction à la main prioritaire, prénom effacé = NC.")
print("TOUT OK")
