# Prelude commun : COPIE de l'outil dans un dossier temporaire, fausse configuration, fausses commandes.
# Rien ne touche au vrai dossier, a la vraie base, a Etsy, ni ne lance de vraie fenetre Claude.
import os, sys, shutil, tempfile, json, re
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

# 7. Onglet « À annuler » juste avant « Annulées » ; rien ne part seul ; « Tout annuler a la suite » dans UNE fenetre
for page in ("/commandes", "/commandes/a-annuler", "/commandes/historique?onglet=expediees"):
    t = cl.get(page).text
    assert t.index(">Expédiées") < t.index(">À annuler") < t.index(">Annulées"), page
COMMANDES.extend([rec(303, "US", "CA"), rec(304, "US", "TX"), rec(305, "US", "WA")])
n = len(lancements)
main.recuperer()
while main.E.analyse_en_cours: time.sleep(0.1)
assert len(lancements) == n, "rien ne part sans le clic de Mehdi"
t = cl.get("/commandes/a-annuler").text
assert "Tout annuler à la suite (3)" in t and "prend le clavier" in t, t
r = cl.post("/commandes/a-annuler/chaine", follow_redirects=False)
assert r.status_code == 303 and r.headers["location"] == "/commandes/a-annuler"
assert len(lancements) == n + 1 and "plusieurs commandes" in lancements[-1][1], lancements[n:]
lot = json.loads((main.DOSSIER_EXPORTS / lancements[-1][1].split("exports/")[1].rstrip(".").strip()).read_text(encoding="utf-8"))
aid = lot["action_id"]
assert [c["commande"] for c in lot["commandes"]] == [303, 304, 305]
assert all(c["motif"] == gestion.MOTIF_ANNULATION_US and c["message_pour_l_acheteur"] == gestion.MESSAGE_ANNULATION_US.strip() for c in lot["commandes"])
t = cl.get("/commandes/a-annuler").text
assert "Annulations à la suite en cours" in t and "Tout annuler à la suite" not in t
assert t.count("Annulation en cours par Claude") == 3
cl.post("/commandes/a-annuler/chaine")
assert len(lancements) == n + 1, "une seule fenêtre"
# Resultat apres chaque commande : 303 annulee (verifiee sur Etsy tout de suite), 304 en echec
etsy.Etsy.commande = lambda self, rid: {"receipt_id": rid, "status": "Canceled" if rid == 303 else "Paid"}
(depot / f"annulations-{aid}-303.json").write_text(json.dumps({"action_id": aid, "commande": 303, "resultat": "fait", "detail": "commande annulée sur Etsy"}), encoding="utf-8")
main.importer_depot()
for _ in range(100):
    if B.commande(303)["a_expedier"] == 0: break
    time.sleep(0.1)
assert B.commande(303)["a_expedier"] == 0, "vérifiée sur Etsy sans attendre la fin du lot"
assert main.mg().action(aid)["statut"] == "en_attente"
(depot / f"annulations-{aid}-304.json").write_text(json.dumps({"action_id": aid, "commande": 304, "resultat": "echec", "detail": "erreur Etsy"}), encoding="utf-8")
main.importer_depot()
t = cl.get("/commandes/a-annuler").text
assert t.count("Annulation en cours par Claude") == 1, "305 seulement"
assert "304 n'a pas été annulée" in (main.E.erreur or "") or "304" in t
# Fin du lot (305 non traitee : session expiree par exemple)
(depot / f"annulations-{aid}.json").write_text(json.dumps({"action_id": aid, "resultat": "fait", "detail": "1 annulée, 1 échec"}), encoding="utf-8")
main.importer_depot()
assert main.mg().action(aid)["statut"] == "fait"
assert "Annulations à la suite en cours" not in cl.get("/commandes/a-annuler").text
journal = " | ".join(r["detail"] for r in B._cx().execute("SELECT detail FROM journal WHERE action='annulation' ORDER BY id DESC LIMIT 8").fetchall())
assert "1 sur 3" not in journal and "2 sur 3" in journal and "non faites : 305" in journal, journal
# Nouveau lot : 304 et 305 repartent ; une commande annulee pas encore vue sur Etsy est sautee
B.maj(303, a_expedier=1)
cl.post("/commandes/a-annuler/chaine")
lot2 = json.loads((main.DOSSIER_EXPORTS / lancements[-1][1].split("exports/")[1].rstrip(".").strip()).read_text(encoding="utf-8"))
assert len(lancements) == n + 2 and [c["commande"] for c in lot2["commandes"]] == [304, 305], lot2["commandes"]
# Le lot se termine seul quand toutes ses commandes ont leur resultat (sans fichier final)
for rid in (304, 305):
    (depot / f"annulations-{lot2['action_id']}-{rid}.json").write_text(json.dumps({"action_id": lot2["action_id"], "commande": rid, "resultat": "echec", "detail": "x"}), encoding="utf-8")
main.importer_depot()
assert main.mg().action(lot2["action_id"])["statut"] == "fait"
print("7 ok : onglet avant Annulées, toutes les annulations dans une seule fenêtre, résultat après chacune")
print("TOUT OK")
