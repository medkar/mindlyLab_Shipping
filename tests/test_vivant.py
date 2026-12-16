# Prelude commun : COPIE de l'outil dans un dossier temporaire, fausse configuration, fausses commandes.
# Rien ne touche au vrai dossier, a la vraie base, a Etsy. Un vrai serveur tourne sur un port libre.
import os, sys, shutil, tempfile, threading, time, socket, re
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
from app import main, etsy, analyse, etiquettes
etiquettes.DOSSIER_ETIQUETTES = Path(T) / "etiquettes"

def M(a): return {"amount": a, "divisor": 100, "currency_code": "EUR"}
def rec(i, pays):
    return {"receipt_id": i, "name": "TEST JANE DOE", "first_line": "1 Test St", "second_line": "", "city": "Testville",
            "state": "", "zip": "12345", "country_iso": pays, "formatted_address": "TEST JANE DOE\n1 Test St\n12345 Testville\n" + pays,
            "buyer_email": "t@example.com", "created_timestamp": 1796000000, "subtotal": M(2500), "total_shipping_cost": M(600),
            "message_from_buyer": None, "is_gift": False, "transactions": [{"title": "Cube test", "quantity": 1, "price": M(2500), "variations": []}]}
etsy.Etsy._get = lambda self, chemin, params=None: ({"user_id": 1, "shop_id": 42} if chemin == "/users/me" else
    {"count": 0, "results": []} if "reviews" in chemin else {"count": 2, "results": [rec(401, "IE"), rec(402, "DE")]})
analyse.appeler_claude = lambda entrees, dossier, modele="": []
main.demarrer_etat(); assert main.E.cfg, main.E.erreur_config
main.E.etsy._ecrire_jetons({"access_token": "1.x", "refresh_token": "r", "expires_in": 3600})
main.recuperer()
B = main.E.base
main.DOSSIER_COLISHIP_SUIVI = Path(T) / "coliship" / "suivi"
main.telechargements.DOSSIER = Path(T) / "telechargements"   # Telechargements vide

# 1. Signature : change a chaque ecriture en base, et seulement alors
for _ in range(200):   # l'analyse des adresses lancee par la lecture Etsy tourne en fond
    if not main.E.analyse_en_cours: break
    time.sleep(0.05)
time.sleep(0.2)
s0 = main.signature(); time.sleep(0.05)
assert main.signature() == s0
B.maj(401, statut="préparée", corrections={"service": "coliship"})
s1 = main.signature(); assert s1 != s0 and s1.split(":")[0] == s0.split(":")[0], (s0, s1)
B.commande(401); assert main.signature() == s1, "une lecture ne change rien"
print("1 ok : signature")

# 2. Page partielle : memes zones vivantes, sans consommer les bandeaux ni la liste « deja traitees »
from fastapi.testclient import TestClient
cl = TestClient(main.app)
main.E.deja_recupere = True   # premier affichage deja fait (sinon il relit Etsy)
main.E.message = "Bandeau à garder"; main.E.deja_traitees = [{"rid": 1, "nom": "X", "service_libelle": "Coliship", "quand": "", "n_suivi": ""}]
t = cl.get("/commandes?partiel=1").text
for zone in ("menu", "nb-a-expedier", "barre-cmd", "lots-chrome", "bandeau-analyse", "zone-colonnes", "ignorees"):
    assert re.search(r'id="%s"[^>]*data-vivant|data-vivant[^>]*id="%s"' % (zone, zone), t), zone
assert '<div id="panneaux">' in t and 'id="p401"' in t and 'id="p402"' in t
assert main.E.message == "Bandeau à garder" and main.E.deja_traitees, "rien de consommé par la page partielle"
t = cl.get("/commandes").text
assert "Bandeau à garder" in t and main.E.message is None and main.E.deja_traitees is None
assert 'Vivant.ecouter("' + main.signature() + '"' in t and '/static/vivant.js' in t
assert 'new EventSource("/evenements")' in open(os.path.join(P, "app", "static", "vivant.js"), encoding="utf-8").read()
print("2 ok : page partielle")

# 2 bis. Page Aujourd'hui (corps entier vivant), menu seul, bandeau, autres pages (menu seulement)
from app import gestion
main.E.message = "Bandeau à garder"
t = cl.get("/aujourdhui?partiel=1").text
assert re.search(r'<div id="corps" data-vivant>', t) and 'id="menu" data-vivant' in t and 'id="bandeau-travail" data-vivant' in t
assert "const pageVivante = true" in t and main.E.message == "Bandeau à garder"
t = cl.get("/aujourdhui").text
assert "Bandeau à garder" in t and main.E.message is None and 'Vivant.ecouter("' in t and "/etat/gestion" not in t
m = cl.get("/menu?entree=messages").text
assert m.lstrip().startswith("{") is False and 'id="menu" data-vivant' in m and '<a href="/messages" class="on">' in m
assert re.search(r'<a href="/commandes" class=""><span>Commandes</span><b>2</b>', m), m
assert cl.get("/etat/bandeau").text == '<div id="bandeau-travail" data-vivant></div>'
main.E.message = "Bandeau à garder"
assert "Journal</summary>" not in t and 'href="/journal"' in t, "journal sur sa propre page"
for chemin in ("/factures", "/messages", "/commandes/historique", "/reponses", "/produits", "/journal"):
    f = cl.get(chemin + "?partiel=1").text
    assert '<div id="corps" data-vivant>' in f and "const pageVivante = true" in f and "/etat/gestion" not in f, chemin
assert main.E.message == "Bandeau à garder", "aucune page partielle ne consomme le bandeau"
f = cl.get("/commande/401/annuler").text
assert '<div id="corps" >' in f and "const pageVivante = false" in f and "/etat/gestion" not in f and 'Vivant.ecouter("' in f
# Produits : la version partielle ne relit pas Etsy, meme avec relire=1
appels = []
ancien_get = etsy.Etsy._get
etsy.Etsy._get = lambda self, chemin, params=None: (appels.append(chemin), ancien_get(self, chemin, params))[1]
cl.get("/produits?partiel=1&relire=1")
assert not appels, appels
etsy.Etsy._get = ancien_get
# Reponses types : le resultat d'un essai reste affiche pendant les mises a jour en direct
main.E.essai_type = {"message": "Message test essai", "type": None, "langue": "en", "reponse": "Reponse test essai", "reponse_fr": ""}
assert "Reponse test essai" in cl.get("/reponses").text
assert "Reponse test essai" in cl.get("/reponses?partiel=1").text
assert "Reponse test essai" not in cl.get("/reponses").text
B.journal("essai", "ligne de journal test", 401)
j = cl.get("/journal").text
assert "ligne de journal test" in j and 'rid=401">n° 401</a>' in j and '<a href="/journal" class="on">' in j
print("2 bis ok : Aujourd'hui, menu, Messages, Historique, Factures, Réponses, Produits")

# 3. Vrai serveur : le flux d'evenements envoie la signature, puis la nouvelle apres un changement ;
#    le fil de surveillance reporte un numero Coliship arrive apres coup, sans que la page soit demandee
import uvicorn, httpx
with socket.socket() as so:
    so.bind(("127.0.0.1", 0)); port = so.getsockname()[1]
serveur = uvicorn.Server(uvicorn.Config(main.app, host="127.0.0.1", port=port, log_level="warning"))
threading.Thread(target=serveur.run, daemon=True).start()
for _ in range(100):
    if serveur.started: break
    time.sleep(0.05)
threading.Thread(target=main._surveiller, kwargs={"intervalle": 0.1}, daemon=True).start()
recus = []
def lire_flux():
    with httpx.stream("GET", f"http://127.0.0.1:{port}/evenements", timeout=10) as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        for ligne in r.iter_lines():
            if ligne.startswith("data: "):
                recus.append((time.monotonic(), ligne[6:]))
threading.Thread(target=lire_flux, daemon=True).start()
for _ in range(100):
    if recus: break
    time.sleep(0.05)
assert recus and recus[0][1] == main.signature(), recus
avant = len(recus)
main.DOSSIER_COLISHIP_SUIVI.mkdir(parents=True)
main.etiquettes.noter_imprimes(["CB111111111FR"])   # le Module a imprime l'etiquette (note dans print.json)
depose = time.monotonic()
(main.DOSSIER_COLISHIP_SUIVI / "suivi-coliship-2026-12-09.csv").write_bytes(
    '"Numéro du colis";"Code Produit";"Référence de commande"\r\n"CB111111111FR";"DOM";"401"\r\n'.encode("latin-1"))
for _ in range(60):
    if len(recus) > avant and B.commande(401)["n_suivi"]: break
    time.sleep(0.05)
assert B.commande(401)["n_suivi"] == "CB111111111FR", "relu par le fil, sans affichage de page"
assert len(recus) > avant and recus[-1][1] == main.signature(), recus
delai = recus[-1][0] - depose
assert delai < 1.5, delai
p = httpx.get(f"http://127.0.0.1:{port}/commandes?partiel=1").text
carte = re.search(r'<article class="carte-cmd e-suivi[^>]*id="c401"', p)
assert carte, "la carte 401 est passée dans « Suivi à envoyer »"
print(f"3 ok : flux d'événements et fil de surveillance (numéro visible en {delai:.2f} s)")
serveur.should_exit = True
print("TOUT OK")
