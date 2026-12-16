# Prelude commun : COPIE de l'outil dans un dossier temporaire, fausse configuration, fausses commandes.
# Rien ne touche au vrai dossier, a la vraie base, a Etsy, ni ne lance de vraie fenetre Claude.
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
from app import main, etsy, analyse, vue, etapes
from app import lots as L
lancements = []
L.shutil.which = lambda n: "/x/claude"
L.subprocess.Popen = lambda cmd, **k: lancements.append(cmd)

def M(a): return {"amount": a, "divisor": 100, "currency_code": "EUR"}
COMMANDES = [{"receipt_id": 202, "name": "TEST JANE DOE", "first_line": "1 Test St", "second_line": "", "city": "Testville",
              "state": "", "zip": "12345", "country_iso": "DE", "formatted_address": "TEST JANE DOE\n1 Test St\n12345 Testville\nDE",
              "buyer_email": "t@example.com", "created_timestamp": 1796000000, "subtotal": M(2500), "total_shipping_cost": M(600),
              "message_from_buyer": None, "is_gift": False, "transactions": [{"title": "Cube test", "quantity": 1, "price": M(2500), "variations": []}]}]
def fake_get(self, chemin, params=None):
    if chemin == "/users/me": return {"user_id": 1, "shop_id": 42}
    return {"count": len(COMMANDES), "results": COMMANDES}
etsy.Etsy._get = fake_get
envois_etsy = []
etsy.Etsy.envoyer_suivi = lambda self, *a, **k: envois_etsy.append(a)
analyse.appeler_claude = lambda entrees, dossier, modele="": []
main.demarrer_etat(); assert main.E.cfg, main.E.erreur_config
main.E.etsy._ecrire_jetons({"access_token": "1.x", "refresh_token": "r", "expires_in": 3600})
from fastapi.testclient import TestClient
cl = TestClient(main.app)
main.recuperer()
B = main.E.base
from app import gestion
gestion.Magasin(B)   # tables de la messagerie
import datetime as dt
main.etiquettes.module_coliship_ouvert = lambda: True
main.etiquettes.fichiers_print = lambda: []
main.etiquettes.module_coliship = lambda: None
DEPOT = Path(P) / "messages" / "a-importer"
il_y_a = lambda s: (dt.datetime.now() - dt.timedelta(seconds=s)).isoformat(timespec="seconds")
def fiche(): return vue.effective(B.commande(202))
def page(): return cl.get("/commandes?partiel=1").text

# 1. Coliship UE traitee il y a 30 s, fichier encore dans le dossier surveille : en attente, sans avertissement
assert etapes.coliship_auto(fiche()), fiche().get("service")
main.DOSSIER_COLISHIP_SURVEILLE.mkdir(parents=True, exist_ok=True)
(main.DOSSIER_COLISHIP_SURVEILLE / "lot-essai.csv").write_text("x", encoding="utf-8")
B.maj(202, statut="préparée", exporte_le=il_y_a(30), fichier_export="lot-essai.csv")
assert etapes.attente_coliship(fiche()) and etapes.etape(fiche()) == "preparer"
assert not main.coliship_en_retard([fiche()])
t = page(); assert "impression en cours" in t and "/coliship/diagnostic" not in t, t[-3000:]
print("1 ok : étiquette demandée, en attente dans la colonne 2")

# 2. Au bout d'une minute : avertissement sur la carte, bouton de diagnostic en bas de la colonne 2
B.maj(202, exporte_le=il_y_a(90))
assert [f["etsy_receipt_id"] for f in main.coliship_en_retard([fiche()])] == [202]
t = page()
assert "pas pris le fichier" in t and "/coliship/diagnostic" in t
main.etiquettes.module_coliship_ouvert = lambda: False
assert "Module Coliship est fermé" in page()
main.etiquettes.module_coliship_ouvert = lambda: True
print("2 ok : avertissement après une minute, bouton de diagnostic")

# 3. Bouton : une fenetre Claude visible, avec les outils permis et un fichier de consignes
avant = len(lancements)
r = cl.post("/coliship/diagnostic", follow_redirects=False); assert r.status_code == 303
assert len(lancements) == avant + 1, lancements
cmd = lancements[-1]
assert "--chrome" in cmd and cmd[cmd.index("--allowedTools") + 1].startswith("Bash"), cmd
fichiers = sorted(main.DOSSIER_EXPORTS.glob("coliship-*.json")); assert len(fichiers) == 1
consignes = json.loads(fichiers[0].read_text(encoding="utf-8"))
aid = consignes["action_id"]
assert consignes["commandes"][0]["commande"] == 202 and "pas pris le fichier" in consignes["commandes"][0]["constat_de_l_outil"]
assert "Claude diagnostique Coliship" in page()
cl.post("/coliship/diagnostic", follow_redirects=False)
assert len(lancements) == avant + 1, "pas de deuxième fenêtre pendant le diagnostic"
print("3 ok : Claude lancé une seule fois, consignes écrites")

# 4. Mehdi dit que rien n'est sorti : rien ne bouge, le bouton revient
DEPOT.mkdir(parents=True, exist_ok=True)
(DEPOT / f"coliship-{aid}.json").write_text(json.dumps({"action_id": aid, "resultat": "echec", "imprime": False,
    "colis": [], "detail": "imprimante hors ligne"}), encoding="utf-8")
main.importer_depot()
assert etapes.attente_coliship(fiche()) and not fiche().get("etiquette_imprimee_le")
assert "/coliship/diagnostic" in page() and "Claude diagnostique Coliship" not in page()
print("4 ok : échec rapporté, commande toujours en attente")

# 5. Deuxieme diagnostic : sorties, numero retrouve -> colonne 4
cl.post("/coliship/diagnostic", follow_redirects=False)
aid = json.loads(sorted(main.DOSSIER_EXPORTS.glob("coliship-*.json"))[-1].read_text(encoding="utf-8"))["action_id"]
(DEPOT / f"coliship-{aid}.json").write_text(json.dumps({"action_id": aid, "resultat": "fait", "imprime": True,
    "colis": [{"commande": "202", "numero": "cb123456789fr"}], "detail": "module relancé"}), encoding="utf-8")
main.importer_depot()
f = fiche()
assert f["n_suivi"] == "CB123456789FR" and f["etiquette_imprimee_le"] and etapes.etape(f) == "suivi", f
assert not main.coliship_en_retard([f])
print("5 ok : étiquette confirmée, numéro gardé, commande dans « Suivi à envoyer »")

# 6. « Marquer comme imprimée » : etiquette imprimee hors de l'outil
B.maj(202, etiquette_imprimee_le=None, corrections={"service": "colissimo_pro"})
assert etapes.etape(fiche()) == "en_cours"
assert "Marquer comme imprimée" in page()
r = cl.post("/commande/202/imprimee", follow_redirects=False); assert r.status_code == 303
assert fiche()["etiquette_imprimee_le"] and etapes.etape(fiche()) == "suivi"
print("6 ok : marquée comme imprimée, passe en colonne 4")

# 7. Bouton « Lire les numeros de suivi » grise quand tous les numeros sont la
B.maj(202, etiquette_imprimee_le=None)   # colonne 3, numero deja connu
t = page(); i = t.index("Lire les numéros"); assert "disabled" in t[max(0, i - 400):i], t[max(0, i - 400):i]
print("TOUT OK")
