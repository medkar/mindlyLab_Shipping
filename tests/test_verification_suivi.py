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
ETAT_ETSY = {}   # receipt_id -> (is_shipped, status) vu par la fausse API apres l'envoi du suivi
ENVOIS = []
def faux_get(self, chemin, params=None):
    if chemin == "/users/me": return {"user_id": 1, "shop_id": 42}
    if "reviews" in chemin: return {"count": 0, "results": []}
    m = re.search(r"/receipts/(\d+)$", chemin)
    if m:
        rid = int(m.group(1))
        if rid == 403: raise etsy.ErreurEtsy("Etsy injoignable (essai)")
        expediee, statut = ETAT_ETSY.get(rid, (False, "paid"))
        return {**rec(rid, "IE"), "is_shipped": expediee, "status": statut}
    return {"count": 3, "results": [rec(401, "IE"), rec(402, "DE"), rec(403, "BE")]}
etsy.Etsy._get = faux_get
etsy.Etsy._post = lambda self, chemin, donnees: ENVOIS.append(chemin) or {}
analyse.appeler_claude = lambda entrees, dossier, modele="": []
main.demarrer_etat(); assert main.E.cfg, main.E.erreur_config
main.E.etsy._ecrire_jetons({"access_token": "1.x", "refresh_token": "r", "expires_in": 3600})
main.recuperer()
B = main.E.base
main.DOSSIER_COLISHIP_SUIVI = Path(T) / "coliship" / "suivi"
main.telechargements.DOSSIER = Path(T) / "telechargements"   # Telechargements vide


for _ in range(200):
    if not main.E.analyse_en_cours: break
    time.sleep(0.05)
main.ATTENTES_VERIFICATION = (0.05, 0.05, 0.05)
for rid, n in ((401, "CB401000000FR"), (402, "CB402000000FR"), (403, "CB403000000FR")):
    B.maj(rid, statut="préparée", n_suivi=n, corrections={"service": "coliship"},
          etiquette_imprimee_le="2026-12-10T09:00:00")   # imprimée : sinon pas de suivi à envoyer

def attendre(cond, s=3):
    for _ in range(int(s / 0.05)):
        if cond(): return True
        time.sleep(0.05)
    return cond()

# 1. Envoi : 401 expediee chez Etsy, 402 encore ouverte, 403 illisible (Etsy injoignable)
ETAT_ETSY[401] = (True, "completed")
main._envoyer_suivis(None)
assert len(ENVOIS) == 3, ENVOIS
assert attendre(lambda: not main._verrou_verification.locked() and B.commande(401)["a_expedier"] == 0)
assert attendre(lambda: not main._verrou_verification.locked())
c401, c402, c403 = B.commande(401), B.commande(402), B.commande(403)
assert c401["a_expedier"] == 0 and c401["suivi_envoye_le"] and not c401["alerte_etsy"], "401 passée dans Expédiées"
assert c402["a_expedier"] == 1 and not c402["suivi_envoye_le"] and "pas passé" in c402["alerte_etsy"], "402 : alerte, suivi à renvoyer"
assert c403["a_expedier"] == 1 and c403["suivi_envoye_le"] and not c403["alerte_etsy"], "403 : lecture échouée, rien conclu"
assert "Suivi pas passé" in (main.E.erreur or "")
from app import vue, etapes
assert etapes.etape(vue.effective(c402)) == "suivi"
print("1 ok : expédiée confirmée, encore ouverte signalée, lecture ratée sans conclusion")

# 2. La carte montre l'alerte et la case pour renvoyer ; les autres ne sont plus dans « À expédier »
from fastapi.testclient import TestClient
cl = TestClient(main.app)
main.E.deja_recupere = True
t = cl.get("/commandes?partiel=1").text
carte = t[t.index('id="c402"'):]; carte = carte[:carte.index("</article>")]
assert "pas passé" in carte and 'class="coche"' in carte, carte
assert 'id="c401"' not in t
assert "vérification sur Etsy" in t[t.index('id="c403"'):]
h = cl.get("/commandes/historique?onglet=expediees&partiel=1").text
assert "401" in h
print("2 ok : carte en alerte, commande confirmée dans Expédiées")

# 3. Renvoi qui passe : l'alerte disparait et la commande sort
ETAT_ETSY[402] = (True, "completed"); ETAT_ETSY[403] = (True, "completed")
main._envoyer_suivis([402])
assert not B.commande(402)["alerte_etsy"]
assert attendre(lambda: B.commande(402)["a_expedier"] == 0)
assert attendre(lambda: not main._verrou_verification.locked())
print("3 ok : renvoi confirmé")

# 4. Droits Etsy : une connexion faite avant l'ajout des droits « annonces » demande une reconnexion
assert main.E.etsy.droits_manquants() == ["listings_r", "listings_w", "listings_d"]
t = cl.get("/produits?partiel=1").text
assert 'href="/connexion"' in t and "nouveaux droits" in t
assert "listings_w" in main.E.etsy.url_autorisation()
main.E.etsy._maj_jetons(droits=etsy.DROITS)
main.E.etsy._ecrire_jetons({"access_token": "2.x", "expires_in": 3600})   # renouvellement : les droits restent
assert main.E.etsy.droits_manquants() == [] and 'href="/connexion"' not in cl.get("/produits?partiel=1").text
print("4 ok : droits des annonces demandés, reconnexion proposée une seule fois")
print("TOUT OK")
