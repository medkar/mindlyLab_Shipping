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
import time
from app import main, etsy, analyse, lots

def M(a): return {"amount": a, "divisor": 100, "currency_code": "EUR"}
def rec(i):
    return {"receipt_id": i, "name": "TEST DOE", "first_line": "1 rue Test", "second_line": "", "city": "Testville",
            "state": "", "zip": "75001", "country_iso": "FR", "formatted_address": "TEST DOE\n1 rue Test\n75001 Testville\nFR",
            "buyer_email": "t@exemple.com", "created_timestamp": 1796000000, "subtotal": M(2500), "total_shipping_cost": M(600),
            "message_from_buyer": None, "is_gift": False,
            "transactions": [{"title": "Cube test", "quantity": 1, "price": M(2500), "variations": []}]}
COMMANDES = [rec(301), rec(302), rec(303)]
etsy.Etsy._get = lambda self, chemin, params=None: ({"user_id": 1, "shop_id": 42} if chemin == "/users/me"
                                                     else {"count": len(COMMANDES), "results": COMMANDES})
analyse.appeler_claude = lambda entrees, dossier, modele="": []
lots.shutil.which = lambda n: "/x/claude"
lots.subprocess.Popen = lambda cmd, **k: None

class Fenetre:
    def __init__(self): self.fermee, self.tuee, self.pid = False, False, 1
    def poll(self): return 0 if (self.fermee or self.tuee) else None
fenetres = []
def lancer(racine, noms):
    fenetres.append(Fenetre()); return fenetres[-1]
lots.lancer_claude = lancer
main._tuer = lambda proc: setattr(proc, "tuee", True)

main.demarrer_etat(); assert main.E.cfg, main.E.erreur_config
main.E.etsy._ecrire_jetons({"access_token": "1.x", "refresh_token": "r", "expires_in": 3600})
main.recuperer()
B = main.E.base
for r in (301, 302):
    B.maj(r, statut="préparée", fichier_export="colissimo-essai.json")
B.maj(303, statut="préparée", fichier_export="delivengo-essai.json")

def attendre(cond):
    for _ in range(50):
        if cond(): return True
        time.sleep(0.05)
    return False

# 1. Une fenetre pour un lot : gardee tant qu'une etiquette manque
main._lancer_claude(["colissimo-essai.json"])
assert len(main.FENETRES_LOTS) == 1 and main.FENETRES_LOTS[0]["commandes"] == {301, 302}
main.fermer_fenetres_lots(delai=0)
B.maj(301, n_suivi="6A00000000001")
main.fermer_fenetres_lots(delai=0)
assert not attendre(lambda: fenetres[0].tuee) and len(main.FENETRES_LOTS) == 1
print("1 ok : fenêtre gardée tant qu'une étiquette du lot manque")

# 2. Toutes les etiquettes recues : fenetre fermee, ligne au journal
B.maj(302, n_suivi="6A00000000002")
main.fermer_fenetres_lots(delai=0)
assert attendre(lambda: fenetres[0].tuee) and main.FENETRES_LOTS == []
assert any("fenêtre Claude fermée" in l["detail"] for l in B.dernier_journal(5)), B.dernier_journal(5)
print("2 ok : fenêtre fermée une fois toutes les étiquettes reçues")

# 3. Fenetre fermee a la main : oubliee, rien n'est tue
main._lancer_claude(["delivengo-essai.json"])
fenetres[1].fermee = True
main.fermer_fenetres_lots(delai=0)
assert main.FENETRES_LOTS == [] and not fenetres[1].tuee
print("3 ok : fenêtre déjà fermée à la main laissée tranquille")
print("TOUT OK")
