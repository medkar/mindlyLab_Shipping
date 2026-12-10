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
assert 'id="nb-a-expedier" data-vivant> <b>1</b>' in t and 'id="nb-a-annuler" data-vivant> <b>1</b>' in t, t[t.index("onglets"):][:600]
assert main.compteurs_menu()["commandes"] == 1 and main.compteurs_menu()["a_annuler"] == 1
print("2 ok : hors des colonnes, compteurs justes")

# 3. Onglet « À annuler » : la commande, avec le bouton pour préparer l'annulation
t = cl.get("/commandes/a-annuler").text
assert "n° 302" in t and "/commande/302/annuler" in t and "n° 301" not in t, t
assert 'class="on">À annuler' in t
assert "commande(s) américaine(s) à annuler" in cl.get("/aujourdhui").text
print("3 ok : onglet À annuler")

# 4. Page d'annulation : message habituel de Mehdi et motif choisis d'avance ; Claude valide lui-meme
t = cl.get("/commande/302/annuler").text
assert "considered toys by customs" in t and "<option selected>Le vendeur ne peut compléter la transaction</option>" in t, t
assert "considérés comme des jouets" in t   # traduction
t = cl.get("/commande/301/annuler").text
assert "considered toys" not in t and "<option selected>" not in t
n = len(lancements)
from app import gestion
r = cl.post("/commande/302/annuler", data={"motif": gestion.MOTIF_ANNULATION_US, "retour": "non", "texte": gestion.MESSAGE_ANNULATION_US})
assert len(lancements) == n + 1 and "valide-la" in lancements[-1][1], lancements[n:]
fichier = main.DOSSIER_EXPORTS / lancements[-1][1].split("exports/")[1].rstrip(".").strip()
cons = json.loads(fichier.read_text(encoding="utf-8")); aid = cons["action_id"]
assert cons["message_pour_l_acheteur"].startswith("Hello,") and "Cliquer sur" in cons["fin"]
assert "Annulation en cours par Claude" in cl.get("/commandes/a-annuler").text
# Claude depose « fait » : l'outil relit Etsy, la commande annulee quitte l'onglet
etsy.Etsy.commande = lambda self, rid: {"receipt_id": rid, "status": "Canceled"}
depot = Path(P) / "messages" / "a-importer"; depot.mkdir(parents=True, exist_ok=True)
(depot / f"annulation-{aid}.json").write_text(json.dumps({"action_id": aid, "resultat": "fait", "detail": "commande annulée sur Etsy"}), encoding="utf-8")
main.importer_depot()
for _ in range(100):
    if B.commande(302)["a_expedier"] == 0: break
    time.sleep(0.1)
assert B.commande(302)["a_expedier"] == 0, "annulation vue sur Etsy"
assert "Aucune commande à annuler" in cl.get("/commandes/a-annuler").text
B.maj(302, a_expedier=1)
print("4 ok : message habituel, motif, validation par Claude, annulation vue sur Etsy")

# 5. Un service choisi a la main la remet dans le circuit normal
B.maj(302, corrections={"service": "colissimo_pro"})
assert etapes.etape(vue.effective(B.commande(302))) != "annuler"
assert "Aucune commande à annuler" in cl.get("/commandes/a-annuler").text
t = cl.get("/commandes?partiel=1").text
assert 'id="nb-a-annuler" data-vivant></span>' in t, "pas de pastille vide"
B.maj(301, a_expedier=0); B.maj(302, a_expedier=0)
t = cl.get("/commandes?partiel=1").text
assert 'id="nb-a-expedier" data-vivant></span>' in t, "pas de pastille 0"
print("5 ok : pas de pastille vide ni à 0")
# 6. Lignes de commandes en memoire, rafraichies a la moindre ecriture
from app import gestion
m = gestion.Magasin(B)
l1 = m.lignes_commandes(); l2 = m.lignes_commandes()
assert l1 == l2 and l1[0] is not l2[0]
B.maj(301, a_expedier=1)
assert next(x for x in m.lignes_commandes() if x["etsy_receipt_id"] == 301)["a_expedier"] == 1
print("6 ok : lignes en mémoire")

# 7. Onglet « À annuler » juste avant « Annulées » ; rien ne part seul ; bouton « Tout annuler a la suite »
for page in ("/commandes", "/commandes/a-annuler", "/commandes/historique?onglet=expediees"):
    t = cl.get(page).text
    assert t.index(">Expédiées") < t.index(">À annuler") < t.index(">Annulées"), page
COMMANDES.extend([rec(303, "US", "CA"), rec(304, "US", "TX")])
n = len(lancements)
main.recuperer()
while main.E.analyse_en_cours: time.sleep(0.1)
assert len(lancements) == n, "rien ne part sans le clic de Mehdi"
t = cl.get("/commandes/a-annuler").text
assert "Tout annuler à la suite (2)" in t and "prend le clavier" in t, t
r = cl.post("/commandes/a-annuler/chaine", follow_redirects=False)
assert r.status_code == 303 and r.headers["location"] == "/commandes/a-annuler"
assert len(lancements) == n + 1 and "valide-la" in lancements[-1][1]
t = cl.get("/commandes/a-annuler").text
assert "Annulations à la suite en cours" in t and "Tout annuler à la suite" not in t
def consigne(cmd):
    return json.loads((main.DOSSIER_EXPORTS / cmd[1].split("exports/")[1].rstrip(".").strip()).read_text(encoding="utf-8"))
c1 = consigne(lancements[-1])
assert c1["commande"] in (303, 304) and c1["motif"] == gestion.MOTIF_ANNULATION_US
assert c1["message_pour_l_acheteur"] == gestion.MESSAGE_ANNULATION_US.strip()
cl.post("/commandes/a-annuler/chaine"); main.recuperer()
assert len(lancements) == n + 1, "une seule fenêtre à la fois"
# Claude echoue sur la premiere : la suivante part
(depot / f"annulation-{c1['action_id']}.json").write_text(json.dumps({"action_id": c1["action_id"], "resultat": "echec", "detail": "page introuvable"}), encoding="utf-8")
main.importer_depot()
assert len(lancements) == n + 2, lancements[n:]
c2 = consigne(lancements[-1])
assert {c1["commande"], c2["commande"]} == {303, 304}
(depot / f"annulation-{c2['action_id']}.json").write_text(json.dumps({"action_id": c2["action_id"], "resultat": "fait", "detail": "ok"}), encoding="utf-8")
main.importer_depot()
assert len(lancements) == n + 2, "chaque commande une seule fois par chaîne"
assert "Annulations à la suite en cours" not in cl.get("/commandes/a-annuler").text, "chaîne terminée"
journal = " ".join(r["detail"] for r in B._cx().execute("SELECT detail FROM journal WHERE etsy_receipt_id IN (303, 304)").fetchall())
assert "Annulation à la suite confiée à Claude" in journal
# Nouvelle chaine : seule celle en echec repart (l'autre est annulee, en attente de confirmation par Etsy)
B.maj(c2["commande"], a_expedier=1)
cl.post("/commandes/a-annuler/chaine")
assert len(lancements) == n + 3 and consigne(lancements[-1])["commande"] == c1["commande"]
r = cl.post("/commandes/a-annuler/chaine/arreter")
assert "Annulations à la suite en cours" not in cl.get("/commandes/a-annuler").text
c3 = consigne(lancements[-1])
(depot / f"annulation-{c3['action_id']}.json").write_text(json.dumps({"action_id": c3["action_id"], "resultat": "echec", "detail": "x"}), encoding="utf-8")
main.importer_depot()
assert len(lancements) == n + 3, "arrêtée : rien ne repart"
print("7 ok : onglet avant Annulées, annulations à la suite une par une, arrêt")
print("TOUT OK")
