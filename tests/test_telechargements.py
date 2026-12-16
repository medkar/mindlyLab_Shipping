# Prelude commun : COPIE de l'outil dans un dossier temporaire, fausse configuration, fausses commandes,
# faux dossier Telechargements avec de fausses etiquettes. Rien ne touche au vrai dossier ni a Etsy.
import os, sys, shutil, tempfile, time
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
from app import main, etsy, analyse, telechargements, etiquettes
from app import lots as L
from fpdf import FPDF
from pypdf import PdfReader
_which = shutil.which   # seul « claude » est simule : pypdf appelle aussi shutil.which (jbig2dec)
L.shutil.which = lambda n, *a, **k: "/x/claude" if n == "claude" else _which(n, *a, **k)
L.subprocess.Popen = lambda cmd, **k: None

def M(a): return {"amount": a, "divisor": 100, "currency_code": "EUR"}
def rec(i, pays, nom, cp, ville):
    return {"receipt_id": i, "name": nom, "first_line": "1 Test St", "second_line": "", "city": ville,
            "state": "", "zip": cp, "country_iso": pays, "formatted_address": f"{nom}\n1 Test St\n{cp} {ville}\n{pays}",
            "buyer_email": "t@example.com", "created_timestamp": 1796000000, "subtotal": M(2500), "total_shipping_cost": M(600),
            "message_from_buyer": None, "is_gift": False,
            "transactions": [{"title": "Cube test", "quantity": 1, "price": M(2500), "variations": []}]}
COMMANDES = [rec(301, "DE", "Anna Testmann", "10115", "Berlin"), rec(302, "FR", "Paul Fictif", "75001", "Paris"),
             rec(303, "IT", "Luca Esempio", "00100", "Roma"), rec(304, "IT", "Luca Esempio", "00100", "Roma"),
             rec(305, "ES", "Eva Prueba", "28001", "Madrid")]
def fake_get(self, chemin, params=None):
    if chemin == "/users/me": return {"user_id": 1, "shop_id": 42}
    return {"count": len(COMMANDES), "results": COMMANDES}
etsy.Etsy._get = fake_get
def fake_claude(entrees, dossier, modele=""):
    out = []
    for e in entrees:
        prenom, nom = e["nom_complet"].split(" ", 1)
        out.append({"id": e["id"], "civilite": "", "prenom": prenom, "nom": nom, "societe": "", "professionnel": False,
                    "numero_voie": e["ligne1"], "batiment": "", "complement": "", "code_postal": e["code_postal"],
                    "commune": e["ville"], "etat_province": "", "alertes": []})
    return out
analyse.appeler_claude = fake_claude
main.demarrer_etat(); assert main.E.cfg, main.E.erreur_config
main.E.etsy._ecrire_jetons({"access_token": "1.x", "refresh_token": "r", "expires_in": 3600})
main.recuperer()
while main.E.analyse_en_cours:
    time.sleep(0.1)
B = main.E.base
for rid in (301, 302, 303, 304):
    B.maj(rid, statut="préparée")         # 305 n'est pas encore preparee : jamais attribuee

dl = Path(T) / "Downloads"; dl.mkdir()
telechargements.DOSSIER = dl
def etiquette(nom_fichier, pages):
    pdf = FPDF(format=(100, 150)); pdf.set_font("Helvetica", size=10)
    for lignes in pages:
        pdf.add_page()
        for l in lignes: pdf.cell(0, 6, l, new_x="LMARGIN", new_y="NEXT")
    pdf.output(str(dl / nom_fichier))
EXP = ["MINDLY LAB", "1 RUE DE L'EXPEDITEUR", "69003 LYON", "Telephone : +33700000000"]
etiquette("Colissimo_08-12-2026.pdf", [
    EXP + ["ANNA TESTMANN", "1 TEST ST", "10115 BERLIN", "CB 1111 2222 3 FR", "DE-DPD-0001"],
    EXP + ["LUCA ESEMPIO", "1 TEST ST", "00100 ROMA", "CB 3333 4444 5 FR"],              # deux commandes possibles
    EXP + ["EVA PRUEBA", "1 TEST ST", "28001 MADRID", "CB 5555 6666 7 FR"],              # 305 pas preparee
    EXP + ["ANNA TESTMANN", "DECLARATION EN DOUANE CN23", "10115 BERLIN", "CB 1111 2222 3 FR"]])
etiquette("Z0140000001.pdf", [EXP + ["M. PAUL FICTIF", "1 TEST ST", "75001 PARIS", "8J 02335 01414 1"]])
etiquette("facture.pdf", [["PAUL FICTIF 75001 PARIS", "8J 99999 99999 9"]])           # autre nom de fichier : ignore

# 1. Numeros extraits des deux formats
assert telechargements.numeros("x CB 6137 5963 5 FR y") == {"CB613759635FR"}
assert telechargements.numeros("8J 0233501414 1") == {"8J02335014141"}
assert telechargements.numeros("FR 39356000000 +33752073287") == set()
print("1 ok : formats de numéros reconnus")

# 2. Affichage de la page : numeros attribues, copie rangee, ambiguite signalee
r = main.app and __import__("fastapi.testclient", fromlist=["TestClient"]).TestClient(main.app).get("/commandes")
assert r.status_code == 200
assert B.commande(301)["n_suivi"] == "CB111122223FR", B.commande(301)["n_suivi"]
assert B.commande(302)["n_suivi"] == "8J02335014141"
assert not B.commande(303)["n_suivi"] and not B.commande(304)["n_suivi"]
assert not B.commande(305)["n_suivi"]
copie = etiquettes.DOSSIER_ETIQUETTES / "coliship" / "CB111122223FR.pdf"
assert copie.exists() and len(PdfReader(copie).pages) == 2          # etiquette + CN23
assert etiquettes.chemin("8J02335014141") == etiquettes.DOSSIER_ETIQUETTES / "colissimo-pro" / "8J02335014141.pdf"
assert not (Path(P) / "coliship" / "etiquettes").exists()
journal = [" ".join(str(v) for v in j.values()) for j in B.dernier_journal(30)]
assert any("Colissimo_08-12-2026.pdf : CB111122223FR" in j for j in journal), journal
assert sum("plusieurs commandes possibles" in j for j in journal) == 1
assert (dl / "Colissimo_08-12-2026.pdf").exists() and (dl / "Z0140000001.pdf").exists()   # rien deplace
print("2 ok : numéros attribués, étiquettes copiées, ambiguïté signalée")

# 3. Deuxieme affichage : rien de nouveau, pas de second signalement
main.relever_suivi()
journal2 = [" ".join(str(v) for v in j.values()) for j in B.dernier_journal(30)]
assert sum("plusieurs commandes possibles" in j for j in journal2) == 1
assert sum("CB111122223FR" in j for j in journal2) == 1
print("3 ok : pas de doublon")

# 4. 305 passe en preparee : son numero est attribue au passage suivant
from fastapi.testclient import TestClient
cl = TestClient(main.app)
B.maj(305, statut="préparée")
telechargements_relever = telechargements.relever
telechargements.relever = lambda fiches, *a, **k: ([], [])          # affichage sans lecture, pour voir le bouton
page = cl.get("/commandes").text
assert "Lire les numéros de suivi" in page and 'action="/suivis/lire"' in page
assert not B.commande(305)["n_suivi"]
telechargements.relever = telechargements_relever
r = cl.post("/suivis/lire", follow_redirects=False)
assert r.status_code == 303
assert B.commande(305)["n_suivi"] == "CB555566667FR"
assert "1 numéro de suivi trouvé" in cl.get("/commandes").text
print("4 ok : bouton « Lire les numéros de suivi »")

# 5. Etiquette trop ancienne : ignoree
os.utime(dl / "Z0140000001.pdf", (time.time() - 30 * 86400,) * 2)
assert all(p.name != "Z0140000001.pdf" for p in telechargements.fichiers(dl))
print("5 ok : vieilles étiquettes ignorées")
print("TOUT OK")
