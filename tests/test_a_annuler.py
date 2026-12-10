# Prelude commun : COPIE de l'outil dans un dossier temporaire, fausse configuration, fausses commandes.
# Rien ne touche au vrai dossier, a la vraie base, a Etsy, ni ne lance de vraie fenetre Claude.
import os, sys, shutil, tempfile, json, re
from pathlib import Path
_ICI = os.path.dirname(os.path.abspath(__file__))
T = tempfile.mkdtemp(prefix="mindly-test-")
P = os.path.join(T, "proj")
shutil.copytree(os.path.dirname(_ICI), P, ignore=shutil.ignore_patterns(
    ".git", "exports", "messages", "coliship", "etiquettes", "archives", "tests", "__pycache__", "photos"))
shutil.copytree(os.path.join(_ICI, "cfg"), os.path.join(T, "cfg"))
os.environ["MINDLY_CONFIG_DIR"] = os.path.join(T, "cfg")
sys.path.insert(0, P)
from app import main, etsy, analyse, vue, etapes
from app import lots as L
lancements = []
L.shutil.which = lambda n: "/x/claude"
L.subprocess.Popen = lambda cmd, **k: lancements.append(cmd)

def M(a): return {"amount": a, "divisor": 100, "currency_code": "EUR"}
def rec(i, pays, etat=""):
    return {"receipt_id": i, "name": "TEST JANE DOE", "first_line": "1 Test St", "second_line": "", "city": "Testville",
            "state": etat, "zip": "12345", "country_iso": pays, "formatted_address": "TEST JANE DOE\n1 Test St\nTestville 12345\n" + pays,
            "buyer_email": "", "created_timestamp": 1796000000, "subtotal": M(2500), "total_shipping_cost": M(600),
            "message_from_buyer": None, "is_gift": False, "transactions": [{"title": "Cube test", "quantity": 1, "price": M(2500), "variations": []}]}
COMMANDES = [rec(301, "FR"), rec(302, "US", "NY")]
def fake_get(self, chemin, params=None):
    if chemin == "/users/me": return {"user_id": 1, "shop_id": 42}
    if chemin.endswith("/reviews"): return {"results": []}
    return {"count": len(COMMANDES), "results": COMMANDES}
etsy.Etsy._get = fake_get
analysees = []
def fake_claude(entrees, dossier, modele=""):
    analysees.extend(e["id"] for e in entrees)
    return [{"id": e["id"], "civilite": "Madame", "prenom": "Jane", "nom": "Doe", "societe": "", "professionnel": False,
             "numero_voie": e["ligne1"], "batiment": "", "complement": "", "code_postal": e["code_postal"],
             "commune": e["ville"], "etat_province": "", "alertes": []} for e in entrees]
analyse.appeler_claude = fake_claude
main.demarrer_etat(); assert main.E.cfg, main.E.erreur_config
main.E.etsy._ecrire_jetons({"access_token": "1.x", "refresh_token": "r", "expires_in": 3600})
from fastapi.testclient import TestClient
cl = TestClient(main.app)
main.recuperer()
import time
while main.E.analyse_en_cours: time.sleep(0.1)
B = main.E.base

# 1. Commande americaine : etape « annuler », ni analyse d'adresse ni releve d'e-mail
f = vue.effective(B.commande(302))
assert etapes.a_annuler(f) and etapes.etape(f) == "annuler", (f["service"], etapes.etape(f))
assert "302" not in [str(x) for x in analysees] and 302 not in analysees, analysees
assert not B.commande(302)["adresse"]
consignes = [json.loads(x.read_text(encoding="utf-8")) for x in main.DOSSIER_EXPORTS.glob("*.json")]
assert all(302 not in [c.get("commande") for c in d.get("commandes", [])] for d in consignes), consignes
assert etapes.etape(vue.effective(B.commande(301))) != "annuler"
print("1 ok : commande américaine ni découpée ni cherchée pour l'e-mail")

# 2. Page Commandes : absente des colonnes et des compteurs, onglet « À annuler » avec son nombre
t = cl.get("/commandes?partiel=1").text
assert 'id="c302"' not in t and 'id="c301"' in t
assert 'id="nb-a-expedier" data-vivant>1<' in t and 'id="nb-a-annuler" data-vivant>1<' in t, t[t.index("onglets"):][:600]
assert main.compteurs_menu()["commandes"] == 1 and main.compteurs_menu()["a_annuler"] == 1
print("2 ok : hors des colonnes, compteurs justes")

# 3. Onglet « À annuler » : la commande, avec le bouton pour préparer l'annulation
t = cl.get("/commandes/a-annuler").text
assert "n° 302" in t and "/commande/302/annuler" in t and "n° 301" not in t, t
assert 'class="on">À annuler' in t
assert "commande(s) américaine(s) à annuler" in cl.get("/aujourdhui").text
print("3 ok : onglet À annuler")

# 4. Un service choisi a la main la remet dans le circuit normal
B.maj(302, corrections={"service": "colissimo_pro"})
assert etapes.etape(vue.effective(B.commande(302))) != "annuler"
assert "Aucune commande à annuler" in cl.get("/commandes/a-annuler").text
print("TOUT OK")
