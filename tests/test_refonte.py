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
from app import main, etsy, analyse, vue
from app import lots as L
lancements = []
L.shutil.which = lambda n: "/x/claude"
L.subprocess.Popen = lambda cmd, **k: lancements.append(cmd)

def M(a): return {"amount": a, "divisor": 100, "currency_code": "EUR"}
def rec(i, pays, q=1, cadeau=False, cp="12345"):
    return {"receipt_id": i, "name": "TEST JANE DOE", "first_line": "1 Test St", "second_line": "", "city": "Testville",
            "state": "", "zip": cp, "country_iso": pays, "formatted_address": "TEST JANE DOE\n1 Test St\n" + cp + " Testville\n" + pays,
            "buyer_email": "t@example.com", "created_timestamp": 1796000000, "subtotal": M(2500 * q), "total_shipping_cost": M(600),
            "message_from_buyer": None, "is_gift": cadeau, "gift_message": "Joyeux anniversaire" if cadeau else "",
            "transactions": [{"title": "Cube test", "quantity": q, "price": M(2500), "variations": []}]}
COMMANDES = [rec(201, "FR", 2, cadeau=True), rec(202, "DE"), rec(203, "IE", 3, cp="")]
def fake_get(self, chemin, params=None):
    if chemin == "/users/me": return {"user_id": 1, "shop_id": 42}
    return {"count": len(COMMANDES), "results": COMMANDES}
etsy.Etsy._get = fake_get
def fake_claude(entrees, dossier, modele=""):
    return [{"id": e["id"], "civilite": "Madame", "prenom": "Jane", "nom": "Doe", "societe": "", "professionnel": False,
             "numero_voie": e["ligne1"], "batiment": "", "complement": "", "code_postal": e["code_postal"],
             "commune": e["ville"], "etat_province": "", "alertes": []} for e in entrees]
analyse.appeler_claude = fake_claude
main.demarrer_etat(); assert main.E.cfg, main.E.erreur_config
main.E.etsy._ecrire_jetons({"access_token": "1.x", "refresh_token": "r", "expires_in": 3600})
from fastapi.testclient import TestClient
cl = TestClient(main.app)
main.recuperer()
while main.E.analyse_en_cours:
    import time; time.sleep(0.1)
B = main.E.base
FORM = "application/x-www-form-urlencoded"

def auto(rid, **champs):
    from urllib.parse import urlencode
    return cl.post(f"/commande/{rid}/auto", content=urlencode(champs), headers={"content-type": FORM})

# 1. Un champ d'adresse quitte : enregistre, reponse JSON avec la nouvelle etape
f = vue.effective(B.commande(202))
champs = {k: f.get(k) or "" for k in ("prenom", "nom", "societe", "numero_voie", "batiment", "complement",
                                      "code_postal", "commune", "etat_province", "email", "telephone", "service")}
champs.update(poids_colis_kg="0,3", commune="Berlin")
r = auto(202, **champs)
assert r.status_code == 200 and r.json()["ok"] and r.json()["etape"] == "preparer", r.text
assert vue.effective(B.commande(202))["commune"] == "Berlin"
assert vue.effective(B.commande(202))["poids_colis_kg"] == 0.3
print("1 ok : champ d'adresse enregistré tout seul")

# 2. Numero de suivi saisi : enregistre sans bouton ; la commande passe en « Etiquette en cours »
#    (« Suivi a envoyer » seulement une fois l'etiquette imprimee, choix du 10 decembre)
r = auto(202, n_suivi=" CB 123456789FR ")
assert r.json()["ok"] and r.json()["etape"] == "en_cours" and r.json()["etape_libelle"] == "3 · Étiquette en cours", r.text
assert B.commande(202)["n_suivi"] == "CB123456789FR"
print("2 ok : suivi enregistré tout seul")

# 3. Nombre mal ecrit : refuse avec un message, rien n'est enregistre
r = auto(202, **dict(champs, poids_colis_kg="abc"))
assert r.status_code == 400 and "mal écrit" in r.json()["erreur"]
print("3 ok : nombre mal écrit refusé")

# 4. Commande figee : les champs d'adresse sont refuses, le suivi reste modifiable
B.maj(201, statut="préparée")
f201 = vue.effective(B.commande(201))
r = auto(201, **dict(champs, nom="Autre"))
assert r.status_code == 409 and "Rouvrir" in r.json()["erreur"]
assert auto(201, n_suivi="CB999999999FR").json()["etape"] == "en_cours"   # pas encore imprimee
print("4 ok : commande figée protégée, suivi modifiable")

# 5. Suivi deja envoye sur Etsy : ne se modifie plus
B.maj(201, suivi_envoye_le="2026-12-08T10:00:00")
r = auto(201, n_suivi="CB000000000FR")
assert r.status_code == 409 and B.commande(201)["n_suivi"] == "CB999999999FR"
assert cl.post("/commande/999/auto", content="", headers={"content-type": FORM}).status_code == 404
print("5 ok : suivi envoyé protégé, commande inconnue refusée")
# 6. Page en colonnes : quatre colonnes, chaque commande dans la sienne, une fiche laterale par commande
B.maj(201, suivi_envoye_le=None, statut="préparée", etiquette_imprimee_le="2026-12-10T10:00:00")
B.maj(202, etiquette_imprimee_le="2026-12-10T10:00:00")   # imprimees : « Suivi a envoyer »
t = cl.get("/commandes").text
for titre in ("1 · À vérifier", "2 · À préparer", "3 · Étiquette en cours", "4 · Suivi à envoyer"):
    assert titre in t, titre
def colonne(html, cle):
    m = re.search(r'<section class="colonne" data-etape="%s".*?</section>' % cle, html, re.S)
    return m.group(0) if m else ""
assert 'id="c203"' in colonne(t, "verifier")       # Eircode absent
assert 'id="c201"' in colonne(t, "suivi") and 'id="c202"' in colonne(t, "suivi")
assert t.count('class="panneau"') == 3 and 'id="p203"' in t
assert "Enregistrer le suivi" not in t and 'value="enregistrer"' not in t
assert "Joindre la carte cadeau" in t
assert "téléphone" not in colonne(t, "verifier").lower()
print("6 ok : page en colonnes")

# 7. Mode preparation : page stock d'abord, puis un ecran par colis dans l'ordre d'impression
B.maj(202, statut="préparée", exporte_le="2026-12-08T08:00:00")
B.maj(201, exporte_le="2026-12-08T09:00:00")
t = cl.get("/preparation").text
ecrans = re.findall(r'<section class="ecran"[^>]*data-ecran="([^"]+)"', t)
assert ecrans == ["stock", "c202", "c201", "c203"], ecrans          # 203 (a verifier) a la fin
stock_html = re.search(r'data-ecran="stock".*?</section>', t, re.S).group(0)
assert "6 cubes à sortir" in stock_html, stock_html[:600]            # 2 + 1 + 3
assert "1 carte cadeau" in stock_html
e201 = re.search(r'data-ecran="c201".*?</section>', t, re.S).group(0)
assert "9999" in e201 and "Joindre la carte cadeau" in e201        # fin du numero CB999999999FR
assert 'class="pastille-qte plusieurs">×2<' in e201
e203 = re.search(r'data-ecran="c203".*?</section>', t, re.S).group(0)
assert "Pas encore d'étiquette" in e203
assert "Mode préparation" in cl.get("/commandes").text
css = open(os.path.join(P, "app", "static", "style.css"), encoding="utf-8").read()
assert ".ecran[hidden] { display:none; }" in css, "une slide a la fois : sinon tous les colis s'affichent cote a cote"
assert "body.prepa { margin:0; background:#F6F6F3; height:100vh; overflow:hidden;" in css and "max-width:none" in css
print("7 ok : mode préparation")

# 8. Fiche en surimpression pour les liens de commande des autres pages
r = cl.get("/commande/201/vue")
assert r.status_code == 200 and 'class="panneau vue-cmd"' in r.text and "n° 201" in r.text, r.text[:300]
assert "Préparer l'envoi" in r.text and 'href="/commandes#c201" data-vue-garder' in r.text   # a expedier
assert "<html" not in r.text                                                              # fragment seul
assert cl.get("/commande/999/vue").status_code == 404
h = cl.get("/commandes/historique?onglet=toutes&rid=201").text
assert "ouvrirVue(201);" in h and "Fiche de la commande" not in h                          # plus de colonne de droite
f = cl.get("/factures").text
assert "function ouvrirVue" in f and "ouvrirVue(2" not in f                                # script present, rien d'ouvert
print("8 ok : fiche en surimpression")
print("TOUT OK")
