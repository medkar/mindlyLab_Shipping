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
from app import main, etsy, analyse, vue, coliship
from app import lots as L

import time
lancements, arrets = [], []
class FausseFenetre:
    """Fenetre Claude fictive : rien n'est lance."""
    def __init__(self, cmd): self.cmd, self.pid, self.fermee = cmd, 40000 + len(lancements), False
    def poll(self): return 0 if self.fermee else None
    def terminate(self): arrets.append(("terminate", self.pid))
def faux_popen(cmd, **k):
    f = FausseFenetre(cmd); lancements.append(f); return f
L.shutil.which = lambda n: "/x/claude"
L.subprocess.Popen = faux_popen
L.subprocess.run = lambda cmd, **k: arrets.append(tuple(cmd))

def M(a): return {"amount": a, "divisor": 100, "currency_code": "EUR"}
def rec(i, pays, email=None):
    return {"receipt_id": i, "name": "TEST JANE DOE", "first_line": "1 Test St", "second_line": "", "city": "Testville",
            "state": "", "zip": "12345", "country_iso": pays, "formatted_address": "TEST JANE DOE\n1 Test St\n12345 Testville\n" + pays,
            "buyer_email": email, "created_timestamp": 1796000000, "subtotal": M(2500), "total_shipping_cost": M(600),
            "message_from_buyer": None, "is_gift": False,
            "transactions": [{"title": "Cube test", "quantity": 1, "price": M(2500), "variations": []}]}
COMMANDES = [rec(101, "FR"), rec(102, "DE"), rec(103, "FR", email="deja@exemple.com"), rec(104, "US")]
def fake_get(self, chemin, params=None):
    if chemin == "/users/me": return {"user_id": 1, "shop_id": 42}
    return {"count": len(COMMANDES), "results": COMMANDES}
etsy.Etsy._get = fake_get
def fake_claude(entrees, dossier, modele=""):
    return [{"id": e["id"], "civilite": "Madame", "prenom": "Jane", "nom": "Doe", "societe": "", "professionnel": False,
             "numero_voie": e["ligne1"], "batiment": "", "complement": "", "code_postal": e["code_postal"],
             "commune": e["ville"], "etat_province": "", "alertes": []} for e in entrees]
analyse.appeler_claude = fake_claude

main.demarrer_etat(); assert main.E.cfg, main.E.erreur_config
main.E.etsy._ecrire_jetons({"access_token": "1.x", "refresh_token": "r", "expires_in": 3600})
racine = Path(P)

def deposer(action_id, genre, **extra):
    d = racine / "messages" / "a-importer"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{genre}-{action_id}.json").write_text(json.dumps(dict({"action_id": action_id, "resultat": "fait"}, **extra)), encoding="utf-8")
    main.compteurs_menu()   # importe le depot

def attendu(pid):
    return ("taskkill", "/PID", str(pid), "/T", "/F") if sys.platform == "win32" else ("terminate", pid)

# 1. Releve des e-mails : la fenetre Claude est fermee quelques secondes apres l'import du resultat
main.recuperer()
assert len(lancements) == 1
f = lancements[0]
c = json.loads(sorted((racine / "exports").glob("emails-*.json"))[0].read_text(encoding="utf-8"))
assert main.fenetres_claude == {c["action_id"]: f}
deposer(c["action_id"], "emails", emails=[{"commande": 101, "email": "jane@exemple.com"}])
assert arrets == [], "pas tout de suite : Claude finit d'ecrire"
time.sleep(6.5)
assert arrets == [attendu(f.pid)], arrets
assert main.fenetres_claude == {}
print("1 ok : fenêtre de la relève fermée après l'import du résultat")

# 2. Annulation : la fenetre reste ouverte (Claude peut poser une question)
aid = main.mg().creer_action("annulation", "101", {})
g = FausseFenetre(["claude"]); main.fenetres_claude[aid] = g
deposer(aid, "annulation")
time.sleep(6.5)
assert arrets == [attendu(f.pid)], "annulation : rien de fermé"
print("2 ok : fenêtre d'annulation laissée ouverte")

# 3. Fenetre deja fermee a la main : rien a fermer
aid = main.mg().creer_action("releve", "", {})
h = FausseFenetre(["claude"]); h.fermee = True; main.fenetres_claude[aid] = h
deposer(aid, "releve", conversations=[])
time.sleep(6.5)
assert len(arrets) == 1
print("3 ok : fenêtre déjà fermée laissée tranquille")

# 4. Annulations a la suite : une seule fenetre, fermee une fois le lot fini (pas apres chaque commande)
from fastapi.testclient import TestClient
n = len(lancements); na = len(arrets)
TestClient(main.app).post("/commandes/a-annuler/chaine")
assert len(lancements) == n + 1, "commande américaine 104 confiée"
k = lancements[-1]
c = json.loads((racine / "exports" / k.cmd[1].split("exports/")[1].rstrip(".").strip()).read_text(encoding="utf-8"))
assert [x["commande"] for x in c["commandes"]] == [104]
d = racine / "messages" / "a-importer"
(d / f"annulations-{c['action_id']}-104.json").write_text(json.dumps({"action_id": c["action_id"], "commande": 104, "resultat": "fait"}), encoding="utf-8")
main.compteurs_menu()
time.sleep(6.5)
assert arrets[na:] == [attendu(k.pid)], arrets   # sa seule commande a son resultat : lot fini, fenetre fermee
print("4 ok : fenêtre des annulations à la suite fermée une fois le lot fini")
print("TOUT OK")
