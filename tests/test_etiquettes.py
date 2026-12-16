# Prelude commun : les tests tournent sur une COPIE de l'outil dans un dossier temporaire,
# avec une fausse configuration. Ils ne touchent ni au vrai dossier, ni a la vraie base, ni a Etsy,
# ni au vrai Module Coliship (dossiers temporaires et print.json fictifs), ni a l'imprimante.
import os, sys, shutil, tempfile, json, time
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
from app import etiquettes as ET

PDF = lambda n: b"%PDF-1.4\n% etiquette fictive " + str(n).encode() + b"\n" + b"x" * 500 + b"\n%%EOF\n"

def ecrire_print(chemin, colis):
    resultat = [{"taskId": 1, "id": f"id-{c}", "status": "Successful", "colisId": c,
                 "allPrintStatus": [{"document": "Default", "printer": "Office", "status": "Successful"}]} for c in colis]
    chemin.write_text(json.dumps({"data": json.dumps({"lastTaskId": 1, "printingResult": resultat})}), encoding="utf-8")
    # mtime toujours different d'un appel a l'autre, meme sur un systeme a horloge grossiere
    t = time.time() + ecrire_print.n; ecrire_print.n += 1
    os.utime(chemin, (t, t))
ecrire_print.n = 1

def nouveau():
    base = Path(tempfile.mkdtemp(prefix="cap-", dir=T))
    temp, sortie, store = base / "temp", base / "etiquettes", base / "store_644760"
    for d in (temp, store): d.mkdir()
    pj = store / "print.json"
    ecrire_print(pj, ["CB000000000FR"])  # etat initial : deja la avant le demarrage
    journal = []
    cap = ET.Capteur(temp, sortie, lambda: [pj], journal.append)
    return cap, temp, sortie, pj, journal

def imprimer_comme_le_module(cap, temp, n, data, partiel_avant=False):
    """Le module ecrit coliship-<n>.pdf, l'imprime, puis l'efface."""
    f = temp / f"coliship-{n}.pdf"
    if partiel_avant:
        f.write_bytes(data[:40]); cap.tour()   # lu pendant l'ecriture : incomplet
    f.write_bytes(data); cap.tour()
    f.unlink(); cap.tour()

# 1. Une etiquette seule (colis UE)
cap, temp, sortie, pj, journal = nouveau()
cap.tour()
assert not sortie.exists() or not list(sortie.glob("*.pdf")), "rien avant la premiere impression"
imprimer_comme_le_module(cap, temp, 0, PDF(1), partiel_avant=True)
assert list((sortie / "en-attente").glob("*.pdf")), "copie gardee en attente du numero"
ecrire_print(pj, ["CB111111111FR"]); cap.tour()
assert (sortie / "CB111111111FR.pdf").read_bytes() == PDF(1)
assert not list((sortie / "en-attente").glob("*.pdf"))
assert any("CB111111111FR" in j for j in journal), journal
print("1 ok : étiquette seule copiée et rangée sous son numéro")

# 2. Colis hors UE : etiquette puis CN23 pour le meme colis
imprimer_comme_le_module(cap, temp, 1, PDF(2))
imprimer_comme_le_module(cap, temp, 2, PDF(3))
ecrire_print(pj, ["CB222222222FR"]); cap.tour()
assert (sortie / "CB222222222FR.pdf").read_bytes() == PDF(2)
assert (sortie / "CB222222222FR-document-2.pdf").read_bytes() == PDF(3)
print("2 ok : étiquette + CN23")

# 3. print.json ecrit pendant qu'un fichier est encore la : attend la fin de la copie
f = temp / "coliship-3.pdf"; f.write_bytes(PDF(4)); cap.tour()
ecrire_print(pj, ["CB333333333FR"]); cap.tour()
assert not (sortie / "CB333333333FR.pdf").exists()
f.unlink(); cap.tour()
assert (sortie / "CB333333333FR.pdf").read_bytes() == PDF(4)
print("3 ok : attend que le fichier soit effacé avant de ranger")

# 4. Deux colis notes d'un coup : une copie chacun, dans l'ordre
imprimer_comme_le_module(cap, temp, 4, PDF(5))
imprimer_comme_le_module(cap, temp, 5, PDF(6))
ecrire_print(pj, ["CB444444444FR", "CB555555555FR"]); cap.tour()
assert (sortie / "CB444444444FR.pdf").read_bytes() == PDF(5)
assert (sortie / "CB555555555FR.pdf").read_bytes() == PDF(6)
print("4 ok : deux colis")

# 5. Reimpression par Coliship d'un colis deja garde : rien n'est remplace
imprimer_comme_le_module(cap, temp, 6, PDF(7))
ecrire_print(pj, ["CB111111111FR"]); cap.tour()
assert (sortie / "CB111111111FR.pdf").read_bytes() == PDF(1)
assert (sortie / "CB111111111FR-copie-2.pdf").read_bytes() == PDF(7)
print("5 ok : aucun fichier remplacé")

# 6. 3 copies pour 2 colis : pas d'attribution au hasard
for n in (7, 8, 9): imprimer_comme_le_module(cap, temp, n, PDF(10 + n))
ecrire_print(pj, ["CB666666666FR", "CB777777777FR"]); cap.tour()
assert not (sortie / "CB666666666FR.pdf").exists()
assert len(list((sortie / "en-attente").glob("*.pdf"))) == 3
assert any("attribution impossible" in j for j in journal)
print("6 ok : cas ambigu laissé en attente")

# 7. Fichier efface avant d'avoir pu etre lu en entier : signale
cap, temp, sortie, pj, journal = nouveau()
f = temp / "coliship-0.pdf"; f.write_bytes(b"%PDF-1.4 incomplet"); cap.tour(); f.unlink(); cap.tour()
assert any("avant d'avoir pu être copiée" in j for j in journal), journal
print("7 ok : perte signalée")

# 8. Page et routes : lien, reimpression (imprimante simulee), refus des numeros invalides
ET.DOSSIER_ETIQUETTES = Path(T) / "etiquettes-app"; ET.DOSSIER_ETIQUETTES.mkdir()
from fpdf import FPDF
_p = FPDF(unit="mm", format=(100, 150)); _p.add_page(); _p.set_font("helvetica", size=12); _p.text(10, 20, "ETIQUETTE"); VRAI = bytes(_p.output())
ET.dossier("coliship").mkdir(); (ET.dossier("coliship") / "CB999999999FR.pdf").write_bytes(VRAI)
imprimes = []
ET.imprimer = lambda fichier, imprimante: imprimes.append((Path(fichier).name, imprimante))
ET.demarrer = lambda **k: None
from app import main
main.demarrer_etat(); assert main.E.cfg, main.E.erreur_config
from fastapi.testclient import TestClient
cl = TestClient(main.app)
r = cl.get("/etiquette/CB999999999FR"); assert r.status_code == 200 and r.content == VRAI
assert r.headers["content-type"] == "application/pdf" and r.headers["content-disposition"].startswith("inline")
assert cl.get("/etiquette/CB000000001FR").status_code == 404
assert cl.get("/etiquette/..%2F..%2Fconfig").status_code == 404
r = cl.post("/etiquette/CB999999999FR/reimprimer", content="rid=12", follow_redirects=False,
            headers={"content-type": "application/x-www-form-urlencoded"})
assert r.status_code == 303 and r.headers["location"].endswith("/commandes#c12"), r.headers
assert len(imprimes) == 1 and imprimes[0][0].startswith("etiquette-10x15-") and imprimes[0][1] == main.E.cfg.imprimante_etiquettes, imprimes
assert main.E.cfg.imprimante_etiquettes == "VEVOR Y468BT"
assert "envoyée à l'imprimante" in (main.E.message or "")
main.E.message = None
cl.post("/etiquette/CB000000001FR/reimprimer", content="", follow_redirects=False)
assert imprimes[1:] == [] and "non conservée" in (main.E.erreur or "")
main.E.erreur = None
g = main.gabarits.env
assert g.globals["etiquette_conservee"]("CB999999999FR") and not g.globals["etiquette_conservee"]("CB000000001FR")
html = g.get_template("accueil.html").render(vue="commandes", commandes=[], compte={}, pays=[], services_presents=[],
    deja_traitees=[{"rid": 12, "nom": "TEST", "service_libelle": "Coliship", "quand": "08/12", "n_suivi": "CB999999999FR"},
                   {"rid": 13, "nom": "TEST2", "service_libelle": "Coliship", "quand": "08/12", "n_suivi": "CB000000001FR"}],
    lots_chrome=[], nb_cadeaux=0, nb_mentions=0, services={}, journal=[], dossier="", menu="commandes",
    note_fr="", note_en="", version=0,
    colonnes={"verifier": [], "preparer": [], "en_cours": [], "suivi": [], "ignoree": []}, titres_colonnes=[], nb_cubes=0)
assert html.count("/etiquette/CB999999999FR/reimprimer") == 1 and "CB000000001FR/reimprimer" not in html
print("8 ok : routes et encadré")
print("TOUT OK")
