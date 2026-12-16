# Prelude commun : COPIE de l'outil dans un dossier temporaire, fausse configuration, fausses commandes.
# Rien ne touche au vrai dossier, a la vraie base, a Etsy, ni n'imprime pour de vrai (imprimante simulee).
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
os.environ["MINDLY_FACTURES_DIR"] = os.path.join(T, "factures"); os.makedirs(os.environ["MINDLY_FACTURES_DIR"])
sys.path.insert(0, P)
from fpdf import FPDF
from pypdf import PdfReader
from app import etiquettes as ET

MM = 72 / 25.4
def textes(chemin):
    """[(texte, x mm, y mm depuis le bas)] de la premiere page."""
    out = []
    PdfReader(str(chemin)).pages[0].extract_text(visitor_text=lambda t, cm, tm, fd, fs: t.strip() and out.append(
        (t.strip(), (tm[4] * cm[0] + tm[5] * cm[2] + cm[4]) / MM, (tm[4] * cm[1] + tm[5] * cm[3] + cm[5]) / MM)))
    return out

# 1. Colissimo Pro : A4 a l'italienne, seul le cadre de l'etiquette, a la largeur du 10 x 15
a4 = FPDF(orientation="L", unit="mm", format="A4"); a4.add_page(); a4.set_font("helvetica", size=10)
a4.rect(19.9, 31.9, 100.2, 120.2)                 # cadre de l'etiquette, comme sur les vraies
a4.text(25, 40, "DEDANS")                          # dans le cadre
a4.text(60, 25, "COLLEZ ICI")                      # au-dessus du cadre : ne doit pas s'imprimer
a4.text(200, 100, "PREUVE DE DEPOT")               # moitie droite : ne doit pas s'imprimer
src = Path(T) / "Z0000001.pdf"; src.write_bytes(bytes(a4.output()))
out = Path(T) / "cp.pdf"
assert ET.en_10x15(src, out) == 1
p = PdfReader(str(out)).pages[0]
assert round(float(p.mediabox.width) / MM) == 100 and round(float(p.mediabox.height) / MM) == 150
pos = {t: (x, y) for t, x, y in textes(out)}
x, y = pos["DEDANS"]; assert 4 < x < 7 and 125 < y < 130, pos["DEDANS"]   # (25-19.75)*0.996 ; 150-15-8*0.996
for hors in ("COLLEZ ICI", "PREUVE DE DEPOT"):   # restent dans le fichier mais hors de la feuille, et decoupes
    x, y = pos[hors]; assert not (0 <= x <= 100 and 0 <= y <= 150) or y > 134.9 or y < 15.1, (hors, pos[hors])
contenu = p.get_contents().get_data()
assert b" re" in contenu and b"W" in contenu, "le cadre decoupe la page fusionnee"
print("1 ok : Colissimo Pro découpée au cadre de l'étiquette")

# 2. Delivengo : 146 x 97 mm tournee de 90 degres -> 10 x 15, taille reelle, centree
dl = FPDF(orientation="L", unit="mm", format=(97, 146)); dl.add_page(); dl.set_font("helvetica", size=10); dl.text(10, 10, "LL")
dsrc = Path(T) / "MyDelivengo easy.pdf"
from pypdf import PdfWriter
w = PdfWriter()
w.append(PdfReader(__import__("io").BytesIO(bytes(dl.output())))); w.pages[0].rotate(90)
with open(dsrc, "wb") as fh: w.write(fh)
assert round(float(PdfReader(str(dsrc)).pages[0].mediabox.width) / MM) == 146
out2 = Path(T) / "dl.pdf"; ET.en_10x15(dsrc, out2)
p2 = PdfReader(str(out2)).pages[0]
assert round(float(p2.mediabox.width) / MM) == 100 and round(float(p2.mediabox.height) / MM) == 150 and not p2.get("/Rotate")
print("2 ok : Delivengo redressée en 10 x 15")

# 3. Routes : bouton « Imprimer », fiche, proforma sur l'Epson, rien deux fois
from app import main, etsy, analyse, vue
imprimes = []
ET.imprimer = lambda fichier, imprimante: imprimes.append((Path(fichier).name, imprimante))
ET.demarrer = lambda **k: None
ET.DOSSIER_ETIQUETTES = Path(T) / "etiquettes"
def M(a): return {"amount": a, "divisor": 100, "currency_code": "EUR"}
def rec(i, pays):
    return {"receipt_id": i, "name": "TEST JANE DOE", "first_line": "1 Test St", "second_line": "", "city": "Testville",
            "state": "", "zip": "12345", "country_iso": pays, "formatted_address": "TEST JANE DOE\n1 Test St\n12345 Testville\n" + pays,
            "buyer_email": "t@example.com", "created_timestamp": 1796000000, "subtotal": M(2500), "total_shipping_cost": M(600),
            "message_from_buyer": None, "is_gift": False, "transactions": [{"title": "Cube test", "quantity": 1, "price": M(2500), "variations": []}]}
etsy.Etsy._get = lambda self, chemin, params=None: {"user_id": 1, "shop_id": 42} if chemin == "/users/me" else {"count": 3, "results": [rec(301, "FR"), rec(302, "FR"), rec(303, "DE")]}
analyse.appeler_claude = lambda entrees, dossier, modele="": []
main.demarrer_etat(); assert main.E.cfg, main.E.erreur_config
assert main.E.cfg.imprimante_documents == "EPSON ET-8500 Series (Copie 2)"
main.E.etsy._ecrire_jetons({"access_token": "1.x", "refresh_token": "r", "expires_in": 3600})
main.recuperer()
B = main.E.base
B.maj(301, statut="préparée", n_suivi="8J00000000301", corrections={"service": "colissimo_pro"})
B.maj(302, statut="préparée", n_suivi="8J00000000302", corrections={"service": "colissimo_pro"})   # etiquette non conservee
B.maj(303, statut="préparée", n_suivi="CB000000303FR", corrections={"service": "coliship", "proforma_requise": True}, n_facture=7, fichier_facture="7 - TEST.pdf")
ET.dossier("colissimo_pro").mkdir(parents=True); shutil.copy(src, ET.dossier("colissimo_pro") / "8J00000000301.pdf")
ET.dossier("coliship").mkdir(parents=True); shutil.copy(out, ET.dossier("coliship") / "CB000000303FR.pdf")
shutil.copy(out, Path(os.environ["MINDLY_FACTURES_DIR"]) / "7 - TEST.pdf")
from fastapi.testclient import TestClient
cl = TestClient(main.app)
t = cl.get("/commandes").text
assert "Imprimer 1 étiquette et 1 proforma" in t, t[t.find("barre-cmd"):t.find("barre-cmd") + 900]
assert "Imprimer la proforma" in t and "Imprimer l&#39;étiquette (10 × 15)" in t or "Imprimer l'étiquette (10 × 15)" in t
r = cl.post("/impressions"); assert "Envoyé à l&#39;impression" in r.text or "Envoyé à l'impression" in r.text, r.text[:2000]
assert [i[1] for i in imprimes] == ["VEVOR Y468BT", "EPSON ET-8500 Series (Copie 2)"], imprimes
assert imprimes[0][0].startswith("etiquette-10x15-") and imprimes[1][0].startswith("proforma-")   # Coliship : imprimee par le module
assert B.commande(301)["etiquette_imprimee_le"] and B.commande(303)["proforma_imprimee_le"]
assert "Imprimer 1 étiquette" not in cl.get("/commandes").text, "rien deux fois"
r = cl.post("/impressions"); assert "Rien à imprimer" in r.text
cl.post("/proforma/303/imprimer"); assert imprimes[-1][0].startswith("proforma-") and imprimes[-1][1] == "EPSON ET-8500 Series (Copie 2)"
assert "Réimprimer la proforma" in cl.get("/commandes").text
print("3 ok : boutons d'impression")

# 4. Coliship hors UE telechargee du site : etiquette 10 x 15 + 4 CN23 A4 -> VEVOR et Epson (A4 tel quel)
envois = []
def imprimer_simule(fichier, imprimante):
    r = PdfReader(str(fichier))
    envois.append((imprimante, len(r.pages), [round(float(x.mediabox.width) / MM) for x in r.pages]))
ET.imprimer = imprimer_simule
cs = FPDF(unit="mm", format=(100, 150)); cs.set_font("helvetica", size=10)
cs.add_page(); cs.text(10, 10, "CB000000304FR")
for k in range(4):
    cs.add_page(format="A4"); cs.text(20, 20, "CN23 exemplaire %d CB000000304FR" % (k + 1))
f304 = ET.dossier("coliship") / "CB000000304FR.pdf"; f304.write_bytes(bytes(cs.output()))
assert ET.pages_documents(f304) == [1, 2, 3, 4] and ET.pages_documents(ET.dossier("coliship") / "CB000000303FR.pdf") == []
B.maj(303, n_suivi="CB000000304FR")   # la commande 303 (Coliship) a maintenant une etiquette avec douane
t = cl.get("/commandes").text
assert "Imprimer 1 étiquette" in t and "et la déclaration en douane (3 A4)" in t, t[t.find("barre-cmd"):t.find("barre-cmd") + 600]
cl.post("/impressions")
assert envois == [("VEVOR Y468BT", 1, [100]), ("EPSON ET-8500 Series (Copie 2)", 3, [210, 210, 210])], envois   # 3 CN23 sur 4
assert B.commande(303)["etiquette_imprimee_le"] and "Imprimer 1 étiquette" not in cl.get("/commandes").text
envois.clear()
r = cl.post("/etiquette/CB000000304FR/reimprimer", content="rid=303", headers={"content-type": "application/x-www-form-urlencoded"})
assert [e[0] for e in envois] == ["VEVOR Y468BT", "EPSON ET-8500 Series (Copie 2)"] and "Déclaration en douane (3 exemplaires A4)" in r.text, (envois, r.text[:1500])
# Coliship UE (sans CN23) : jamais dans le bouton « Imprimer », le Module Coliship l'imprime
B.maj(303, n_suivi="CB000000303FR", etiquette_imprimee_le=None, proforma_imprimee_le="x")
assert "Imprimer 1 étiquette" not in cl.get("/commandes").text
print("4 ok : déclaration en douane en A4 sur l'Epson")

# 5. Coliship hors UE passee par le Module (vu en reel le 14 decembre) : etiquette deja sortie sur la VEVOR,
#    CN23 gardee a part (<colis>-document-2.pdf) et jamais imprimee -> le bouton n'imprime que la declaration
doc = FPDF(unit="mm", format="A4"); doc.set_font("helvetica", size=10)
for k in range(4): doc.add_page(); doc.text(20, 20, "CN23 exemplaire %d" % (k + 1))
(ET.dossier("coliship") / "CB000000303FR-document-2.pdf").write_bytes(bytes(doc.output()))
ET.noter_imprimes(["CB000000303FR"]); envois.clear()
assert [c["etsy_receipt_id"] for c in main.a_imprimer()["douanes"]] == [303] and main.a_imprimer()["etiquettes"] == []
from app import etapes, vue
assert etapes.etape(vue.effective(B.commande(303))) == "en_cours"
t = cl.get("/commandes").text
assert "Imprimer 1 déclaration en douane" in t and "Voir la déclaration en douane" in t
r = cl.post("/impressions")
assert envois == [("EPSON ET-8500 Series (Copie 2)", 3, [210, 210, 210])] and "déclaration en douane du colis CB000000303FR (3 A4)" in r.text, envois
assert etapes.etape(vue.effective(B.commande(303))) == "suivi" and main.a_imprimer()["douanes"] == []
assert cl.get("/etiquette/CB000000303FR/douane").headers["content-type"] == "application/pdf"
envois.clear(); cl.post("/etiquette/CB000000303FR/reimprimer", content="rid=303", headers={"content-type": "application/x-www-form-urlencoded"})
assert [(e[0], e[1]) for e in envois] == [("VEVOR Y468BT", 1), ("EPSON ET-8500 Series (Copie 2)", 3)], envois
# etiquette pas sortie par le Module : les deux partent
B.maj(303, etiquette_imprimee_le=None); ET.fichier_imprimes().unlink(); envois.clear()
cl.post("/impressions"); assert [e[0] for e in envois] == ["VEVOR Y468BT", "EPSON ET-8500 Series (Copie 2)"], envois
print("5 ok : déclaration gardée à part, imprimée seule quand le Module a déjà sorti l'étiquette")
print("TOUT OK")
