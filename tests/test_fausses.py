# Prelude commun : COPIE de l'outil dans un dossier temporaire, fausse configuration, fausses commandes.
# Rien ne touche au vrai dossier, a la vraie base, a Etsy, ni ne lance de vraie fenetre Claude.
import os, sys, shutil, tempfile, json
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
sys.path.insert(0, os.path.join(P, "outils"))
import fausses_commandes as FC
with B._cx() as cx: FC.creer(cx)

def etape(rid): return etapes.etape(vue.effective(B.commande(rid)))

# 1. Une ou deux fausses commandes par colonne
attendu = {900000001: "verifier", 900000002: "verifier", 900000003: "preparer", 900000004: "preparer",
           900000005: "en_cours", 900000006: "suivi", 900000007: "suivi"}
assert {r: etape(r) for r in attendu} == attendu, {r: etape(r) for r in attendu}
t = cl.get("/commandes").text
assert "ESSAI" in t and "Lena" in t and "Programmer Puzzle Cube" in t
# texte exact de l'API Etsy au-dessus des champs remplis
assert "Reçu de l&#39;API Etsy" in t or "Reçu de l'API Etsy" in t
assert "<dt>first_line</dt><dd>Voorbeeldstraat 7</dd>" in t and "<dt>name</dt><dd>ESSAI Lucas Peeters</dd>" in t, t[t.find("pn-etsy"):t.find("pn-etsy")+600]
v = cl.get("/commande/900000003/vue").text; assert '<b class="attend">3</b>' in v, v[:2000]
assert "essai fictif : rien ne part" in cl.get("/commande/900000004/messages").text
print("1 ok : une ou deux par colonne, avec une conversation")

# 1 bis. « C'est vérifié » lève les alertes ; un champ vide, lui, reste à remplir
assert "C&#39;est vérifié" in t or "C'est vérifié" in t
d = cl.post("/commande/900000001/verifie").json()
assert d["etape"] == "preparer" and d["raisons"] == [] and d["etape_libelle"] == "2 · À préparer", d
assert "Vérifié : " in json.dumps(gestion.Magasin(B)._tous("SELECT detail FROM journal WHERE etsy_receipt_id=900000001"), ensure_ascii=False)
assert "Déjà vérifié : Message de l" in cl.get("/commandes").text
d = cl.post("/commande/900000002/verifie").json(); assert d["etape"] == "verifier" and d["raisons"] == ["La commune est vide."], d
f2 = vue.effective(B.commande(900000002))
champs = {k: f2.get(k) or "" for k in ("prenom", "nom", "societe", "numero_voie", "batiment", "complement",
                                       "code_postal", "commune", "etat_province", "email", "telephone", "service")}
champs.update(commune="Antwerpen", poids_colis_kg=str(f2["poids_colis_kg"]))
d = cl.post("/commande/900000002/auto", data=champs).json(); assert d["etape"] == "preparer" and d["raisons"] == [], d
# une alerte nouvelle renvoie la commande à vérifier
B.maj(900000001, adresse={**B.commande(900000001)["adresse"], "alertes_ia": ["Autre doute"]})
assert etape(900000001) == "verifier"
with B._cx() as cx: FC.creer(cx)
print("1 bis ok : C'est vérifié, et fiche à jour après un champ rempli")

# 2. « Actualiser » (lecture Etsy) ne les retire pas
main.recuperer()
assert len([c for c in B.commandes_a_expedier() if c["etsy_receipt_id"] >= 900000001]) == 7
print("2 ok : survivent à la lecture des commandes Etsy")

# 3. Tout traiter : elles passent à « Étiquette en cours » sans aucun fichier ni fenêtre Claude
n = len(lancements)
r = cl.post("/tout/traiter", content="ids=900000003&ids=900000004", headers={"content-type": "application/x-www-form-urlencoded"})
assert etape(900000003) == "en_cours" and etape(900000004) == "en_cours"
assert len(lancements) == n, lancements[n:]
for d in (main.DOSSIER_EXPORTS, main.DOSSIER_COLISHIP_SURVEILLE):
    for f in (d.glob("*") if d.exists() else []):
        assert "ESSAI" not in f.read_text(encoding="utf-8", errors="ignore"), f
assert "Commande(s) d&#39;essai fictive(s)" in r.text or "Commande(s) d'essai fictive(s)" in r.text, r.text[:1500]
assert "bandeau ko" not in r.text, r.text[:1500]
assert "rien n'a été envoyé" in json.dumps(gestion.Magasin(B)._tous("SELECT detail FROM journal WHERE etsy_receipt_id=900000003"), ensure_ascii=False)
print("3 ok : Tout traiter ne crée rien pour elles")

# 4. Envoi du suivi : rien ne part vers Etsy, la commande passe en expédiée
cl.post("/etsy/suivi", content="ids=900000006", headers={"content-type": "application/x-www-form-urlencoded"})
assert envois_etsy == [] and etape(900000006) == "expediee"
print("4 ok : suivi non envoyé à Etsy")

# 5. Proforma, facture pro, annulation, message, e-mails : refusés
assert main._creer_proforma(900000004)[0] is None
form = {"nb": "1", "devise": "EUR", "langue": "fr", "societe": "Essai SARL", "contact": "Hugo", "adresse": "1 rue\n75011 Paris",
        "date": "2026-12-08", "date_vente": "2026-12-08", "d1": "Cube", "x1": "", "q1": "1", "p1": "29,90", "action": "creer"}
cl.post("/commande/900000004/facture", data=form)
assert not gestion.Magasin(B).factures()
cl.post("/commande/900000004/annuler", data={"motif": next(iter(gestion.MOTIFS_ANNULATION)), "texte": "x"})
assert len(lancements) == n
r = cl.post("/messages/commande-900000004/action", data={"action": "envoyer", "texte": "Hallo", "json": "1"})
assert "rien n'est envoyé" in (r.json()["erreur"] or ""), r.text
r = cl.post("/messages/essai-900000003/action", data={"action": "envoyer", "texte": "Hallo", "json": "1"})
assert "rien n'est envoyé" in (r.json()["erreur"] or "") and len(lancements) == n
B.maj(900000001, email_etsy=None); main.relever_emails()
assert len(lancements) == n, "pas de relève d'e-mail sur Etsy pour une fausse commande"
print("5 ok : proforma, facture, annulation, message et relève d'e-mail refusés")

# 6. Retrait : plus rien dans la base, vraies commandes intactes
with B._cx() as cx: FC.retirer(cx)
assert [c["etsy_receipt_id"] for c in B.commandes_a_expedier()] == [202]
assert not gestion.Magasin(B)._tous("SELECT * FROM conversations WHERE receipt_id >= 900000001")
print("6 ok : retirées proprement")
print("TOUT OK")
