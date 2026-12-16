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
sys.path.insert(0, os.path.join(P, "outils"))
import fausses_commandes as FC
with B._cx() as cx: FC.creer(cx)

def etape(rid): return etapes.etape(vue.effective(B.commande(rid)))

# 1. Une ou deux fausses commandes par colonne (005 : Coliship UE en attente de son etiquette, reste
#    dans « A preparer » ; 007 : Colissimo Pro avec numero, etiquette pas encore imprimee)
attendu = {900000001: "verifier", 900000002: "verifier", 900000003: "preparer", 900000004: "preparer",
           900000005: "preparer", 900000006: "suivi", 900000007: "en_cours"}
assert {r: etape(r) for r in attendu} == attendu, {r: etape(r) for r in attendu}
t = cl.get("/commandes").text
assert "ESSAI" in t and "Lena" in t and "Programmer Puzzle Cube" in t
# adresse formatée par Etsy au-dessus des champs remplis, une seule fois par fiche
assert "<pre>ESSAI Lucas Peeters\nVoorbeeldstraat 7\n2000 \nBE</pre>" in t, t[t.find("pn-etsy"):t.find("pn-etsy")+400]
assert "Reçu de l" not in t and "découpée par l" not in t and "<summary>Adresse formatée" not in t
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

# 1 ter. Pays dans la fiche : modifiable, le service et la douane suivent
t = cl.get("/commandes").text
assert '<select name="pays_iso">' in t and '<option value="FR" selected>France (FR)</option>' in t
def champs_de(rid, **k):
    f = vue.effective(B.commande(rid))
    d = {x: f.get(x) or "" for x in ("prenom", "nom", "societe", "numero_voie", "batiment", "complement", "code_postal",
                                     "commune", "etat_province", "email", "telephone", "service", "pays_iso")}
    d["poids_colis_kg"] = str(f["poids_colis_kg"])
    if f["proforma_requise"]: d["proforma_requise"] = "on"
    d.update(k); return d
def poster(rid, **k): return cl.post(f"/commande/{rid}/auto", data=champs_de(rid, **k)).json()
assert poster(900000004, pays_iso="CH")["ok"]
f = vue.effective(B.commande(900000004))
assert (f["pays_iso"], f["service"], f["proforma_requise"], f["pays_nom"]) == ("CH", "coliship", True, "Suisse"), f["service"]
assert {k: v for k, v in B.commande(900000004)["corrections"].items() if k != "email"} == {"pays_iso": "CH"}, B.commande(900000004)["corrections"]
from app import proforma, lots
assert proforma.nom_pays(f) == "Suisse"
poster(900000004, pays_iso="RE")   # outre-mer : alerte du nouveau pays
f = vue.effective(B.commande(900000004)); assert f["service"] == "delivengo" and "Outre-mer : service et douane à confirmer." in f["alertes"]
assert lots._pays(f) == "REUNION" and lots._pays({**f, "pays_iso": "PT"}) == "PORTUGAL"
poster(900000004, service="coliship")   # service choisi à la main, pays inchangé : gardé
assert vue.effective(B.commande(900000004))["service"] == "coliship"
poster(900000004, pays_iso="FR")   # retour au pays d'Etsy : plus aucune correction
f = vue.effective(B.commande(900000004))
assert (f["service"], f["proforma_requise"], f["alertes"]) == ("colissimo_pro", False, []) and set(B.commande(900000004)["corrections"]) <= {"email"}, (f["service"], B.commande(900000004)["corrections"])
assert poster(900000004, pays_iso="ZZ")["ok"] and vue.effective(B.commande(900000004))["pays_iso"] == "FR", "code inconnu refusé"
print("1 ter ok : pays modifiable, service et douane suivent")

# 1 quater. Région envoyée par Etsy mais absente de son adresse formatée (Land allemand)
fi = dict(B.commande(900000003)["fiche"]); fi["etsy_etat"] = "Brandenburg"; B.maj(900000003, fiche=fi)
f = vue.effective(B.commande(900000003)); assert f["region_masquee"] == "Brandenburg"
assert "absente de l'adresse formatée : <b>Brandenburg</b>" in cl.get("/commandes").text
a = {"complement": "Brandenburg", "etat_province": ""}; analyse.retirer_region(a, f); assert a["complement"] == ""
a = {"complement": "Mitte, brandenburg", "etat_province": "Brandenburg"}; analyse.retirer_region(a, f)
assert a == {"complement": "Mitte", "etat_province": ""}, a
assert analyse.region_masquee({**f, "etsy_etat": "Berlin"}) == ""          # imprimée par Etsy : on la garde
assert analyse.region_masquee({**f, "pays_iso": "CA", "etsy_etat": "Quebec"}) == ""   # pays à code d'État
assert "n'apparaît pas dans \"adresse_formatee\"" in analyse.CONSIGNE
# même cube, socles différents : une seule ligne de stock (le socle s'ajoute en emballant),
# mais deux photos avec leur quantité sur la slide du colis
f4 = vue.effective(B.commande(900000004))
st = {s["libelle"]: s for s in etapes.stock([f4])}
assert {k: v["quantite"] for k, v in st.items()} == {"Code": 3}, st
assert [a["photo"] for a in f4["articles"]] == ["code-socle-noir", "code-socle-blanc"], f4["articles"]
import re
p = cl.get("/preparation").text
stk = re.search(r'data-ecran="stock".*?</section>', p, re.S).group(0)
assert "socle" not in stk and 'class="pastille-qte">×3<' in stk and "plusieurs" not in stk, "stock : sans socle ni rouge"
c4 = re.search(r'data-ecran="c900000004".*?</section>', p, re.S).group(0)
assert 'class="pastille-qte plusieurs">×2<' in c4 and 'class="pastille-qte">×1<' in c4, "commande : rouge au-dela de 1"
print("1 quater ok : région masquée signalée et jamais recopiée")

# 2. « Actualiser » (lecture Etsy) ne les retire pas
main.recuperer()
assert len([c for c in B.commandes_a_expedier() if c["etsy_receipt_id"] >= 900000001]) == 7
print("2 ok : survivent à la lecture des commandes Etsy")

# 3. Tout traiter : elles passent à « Étiquette en cours » sans aucun fichier ni fenêtre Claude
n = len(lancements)
r = cl.post("/tout/traiter", content="ids=900000003&ids=900000004", headers={"content-type": "application/x-www-form-urlencoded"})
# 003 (Allemagne) part par Coliship UE : reste dans « A preparer », en attente ; 004 (Colissimo Pro) : « Etiquette en cours »
assert etape(900000003) == "preparer" and etapes.attente_coliship(vue.effective(B.commande(900000003)))
assert etape(900000004) == "en_cours"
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
# 7. Hors UE avec douane : proformas « ESSAI », numéros fictifs, étiquettes copiées, impressions
from fpdf import FPDF
from pypdf import PdfReader
from app import etiquettes as ET
DL = Path(T) / "telechargements"; DL.mkdir()
ET.DOSSIER_ETIQUETTES = Path(T) / "etiquettes"
FC.TELECHARGEMENTS = DL; FC.ARCHIVES = Path(T) / "archives"; FC.ESSAIS = main.DOSSIER_ESSAIS = Path(T) / "essais"
def pdf(nom, pages):
    d = FPDF(unit="mm")
    for fmt, sens in pages: d.add_page(format=fmt, orientation=sens)
    (DL / nom).write_bytes(bytes(d.output()))
pdf("Z0000000001.pdf", [("A4", "L"), ("A4", "L")])
pdf("MyDelivengo easy.pdf", [((97, 146), "L")])
pdf("Colissimo_01-12-2026.pdf", [((100, 150), "P")] + [("A4", "P")] * 4)
pdf("Colissimo_02-12-2026.pdf", [((100, 150), "P")] * 2)   # Coliship UE : pas pris
with B._cx() as cx: FC.creer(cx); FC.douane(cx)
assert len([c for c in B.commandes_a_expedier() if c["etsy_receipt_id"] >= 900000001]) == 10, "les deux jeux cohabitent"
assert len(PdfReader(str(ET.dossier("colissimo_pro") / "8J90000000011.pdf")).pages) == 1
assert ET.pages_documents(ET.dossier("coliship") / "CB900000013FR.pdf") == [1, 2, 3, 4]
assert (ET.dossier("delivengo") / "LL900000012FR.pdf").exists()
fs = {r: vue.effective(B.commande(r)) for r in (900000011, 900000012, 900000013)}
assert [fs[r]["service"] for r in fs] == ["colissimo_pro", "delivengo", "coliship"] and all(f["proforma_requise"] for f in fs.values())
assert {r: etape(r) for r in fs} == dict.fromkeys(fs, "preparer"), ({r: etape(r) for r in fs}, [f["alertes"] for f in fs.values()])
n = len(lancements)
r = cl.post("/tout/traiter", content="ids=900000011&ids=900000012&ids=900000013", headers={"content-type": "application/x-www-form-urlencoded"})
assert "bandeau ko" not in r.text, r.text[:2000]
assert len(lancements) == n, lancements[n:]
for rid, suivi in ((900000011, "8J90000000011"), (900000012, "LL900000012FR"), (900000013, "CB900000013FR")):
    c = B.commande(rid)
    # numero connu mais rien d'imprime : reste dans « Etiquette en cours » jusqu'a l'impression
    assert c["n_suivi"] == suivi and c["fichier_facture"] == f"proforma-essai-{rid}.pdf" and etape(rid) == "en_cours", (rid, c["n_suivi"], c["fichier_facture"], etape(rid))
    assert (main.DOSSIER_ESSAIS / c["fichier_facture"]).exists()
assert not list(Path(main.E.cfg.dossier_factures).glob("*")) if Path(main.E.cfg.dossier_factures).exists() else True, "rien dans 99-FACTURES"
t = cl.get("/commandes").text
assert "Imprimer 3 étiquettes et 3 proformas" in t, t[t.find("barre-cmd"):t.find("barre-cmd") + 900]
envois = []
def imprimer_simule(fichier, imprimante):
    rr = PdfReader(str(fichier)); envois.append((Path(fichier).name, imprimante, len(rr.pages)))
ET.imprimer = imprimer_simule
r = cl.post("/impressions"); assert "Envoyé à l" in r.text and "bandeau ko" not in r.text, r.text[:2000]
vevor = [e for e in envois if e[1] == "VEVOR Y468BT"]; epson = [e for e in envois if e[1] != "VEVOR Y468BT"]
assert len(vevor) == 3 and all(e[2] == 1 for e in vevor), envois
assert sorted(e[2] for e in epson) == [2, 2, 2, 3], envois   # 3 proformas (2 exemplaires sur 3) et 3 CN23 sur 4 en A4
assert "Imprimer 3" not in cl.get("/commandes").text
assert all(etape(r) == "suivi" for r in fs), {r: etape(r) for r in fs}   # tout imprime : « Suivi a envoyer »
cl.post("/etsy/suivi", content="ids=900000011,900000012,900000013", headers={"content-type": "application/x-www-form-urlencoded"})
assert envois_etsy == [] and all(etape(r) == "expediee" for r in fs)
with B._cx() as cx: FC.retirer(cx)
assert not list(ET.dossier("coliship").glob("*.pdf")) and not list(main.DOSSIER_ESSAIS.glob("*.pdf"))
assert len(list(FC.ARCHIVES.glob("*.pdf"))) == 6, "copies rangées dans archives, pas effacées"
print("7 ok : douane, proformas d'essai et impressions")
print("TOUT OK")
