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

lancements = []
L.shutil.which = lambda n: "/x/claude"
L.subprocess.Popen = lambda cmd, **k: lancements.append(cmd)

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

# 1. Lecture des commandes : une releve confiee a Claude pour les commandes sans e-mail ou sans telephone (pas les US)
main.recuperer()
assert len(lancements) == 1 and lancements[0][2] == "--chrome", lancements
consignes = sorted((racine / "exports").glob("emails-*.json"))
assert len(consignes) == 1
c = json.loads(consignes[0].read_text(encoding="utf-8"))
assert [x["commande"] for x in c["commandes"]] == [101, 102, 103], c["commandes"]
assert c["commandes"][0]["page"].endswith("order_id=101")
assert vue.PAGE_ETSY_A_LIRE not in vue.effective(main.E.base.commande(103))["alertes"]   # telephone seul : pas d'alerte
assert c["deposer_le_resultat_dans"].startswith("messages/a-importer/emails-")
assert "exports/" + consignes[0].name in lancements[0][1]
print("1 ok : relève confiée pour 101, 102 et 103 (téléphone), pas 104")

# 2. Deuxieme lecture pendant que la releve tourne : pas de seconde fenetre
main.recuperer()
assert len(lancements) == 1
print("2 ok : une seule relève à la fois")

# 3. Claude depose son resultat : l'app l'importe au prochain affichage
depot = racine / c["deposer_le_resultat_dans"]
depot.parent.mkdir(parents=True, exist_ok=True)
depot.write_text(json.dumps({"action_id": c["action_id"], "resultat": "fait", "emails": [
    {"commande": 101, "email": "jane@exemple.com", "telephone": "+33 6 12 34 56 78"}, {"commande": 102, "email": "", "telephone": "+49 151 2345678"},
    {"commande": 103, "telephone": "voir message"},
    {"commande": 999, "email": "inconnu@exemple.com"}, {"commande": "abc", "email": "x@y.z"}]}), encoding="utf-8")
main.compteurs_menu()
assert not depot.exists() and list((depot.parent / "faits").glob("*emails-*.json"))
f101 = vue.effective(main.E.base.commande(101))
f102 = vue.effective(main.E.base.commande(102))
f103 = vue.effective(main.E.base.commande(103))
assert f101["email"] == "jane@exemple.com" and f102["email"] == "" and f103["email"] == "deja@exemple.com"
assert main.E.base.commande(102)["email_etsy"] == "-"
assert f101["telephone"] == "+33 6 12 34 56 78" and f102["telephone"] == "+49 151 2345678", (f101["telephone"], f102["telephone"])
assert f103["telephone"] == "" and main.E.base.commande(103)["telephone_etsy"] == ""   # pas un numero : ignore, page notee lue
assert "+33 6 12 34 56 78" in coliship.ligne(f101)
assert main.E.base.commande(999) is None
assert "jane@exemple.com" in coliship.ligne(f101)
from app import lots
assert lots._consigne(f101)["email_a_lire_sur"] == ""
print("3 ok : e-mails et téléphones importés, présents dans la fiche et le fichier Coliship")

# 4. Lecture suivante : rien a relever (101 trouve, 102 deja cherche)
main.recuperer()
assert len(lancements) == 1, lancements
print("4 ok : pas de nouvelle relève pour des commandes déjà cherchées")

# 5. Une correction a la main reste prioritaire, et une nouvelle commande relance une releve
main.E.base.maj(101, corrections={"email": "corrige@exemple.com"})
assert vue.effective(main.E.base.commande(101))["email"] == "corrige@exemple.com"
main.E.base.maj(101, corrections={"email": "corrige@exemple.com", "telephone": "0600000000"})
assert vue.effective(main.E.base.commande(101))["telephone"] == "0600000000"
COMMANDES.append(rec(105, "IT"))
main.recuperer()
assert len(lancements) == 2
c2 = json.loads(sorted((racine / "exports").glob("emails-*.json"))[-1].read_text(encoding="utf-8"))
assert [x["commande"] for x in c2["commandes"]] == [105]
print("5 ok : correction manuelle prioritaire, nouvelle commande relevée")

# 6. « Actualiser » : une seule fenetre qui releve les messages puis les e-mails manquants
from app import gestion
from fastapi.testclient import TestClient
mg = gestion.Magasin(main.E.base)
mg._faire("UPDATE actions_chrome SET statut='fait' WHERE statut='en_attente'")
COMMANDES.append(rec(106, "BE"))
TestClient(main.app).post("/actualiser")
assert len(lancements) == 3 and "releve-" in lancements[-1][1] and "e-mails" in lancements[-1][1], lancements[-1]
cr = json.loads(sorted((racine / "exports").glob("releve-*.json"))[-1].read_text(encoding="utf-8"))
assert [x["commande"] for x in cr["commandes"]] == [105, 106] and "boite" in cr, cr   # 105 : releve precedente sans resultat
d = racine / cr["deposer_le_resultat_dans"]
d.write_text(json.dumps({"action_id": cr["action_id"], "resultat": "fait", "conversations": [],
                         "emails": [{"commande": 106, "email": "be@exemple.com"}]}), encoding="utf-8")
main.compteurs_menu()
assert vue.effective(main.E.base.commande(106))["email"] == "be@exemple.com"
print("6 ok : Actualiser relève messages et e-mails dans la même fenêtre")
print("TOUT OK")
