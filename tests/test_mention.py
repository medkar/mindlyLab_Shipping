# Prelude commun : les tests tournent sur une COPIE de l'outil dans un dossier temporaire,
# avec une fausse configuration. Ils ne touchent ni au vrai dossier, ni a la vraie base, ni a Etsy.
import os, sys, shutil, tempfile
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
import json
from pathlib import Path
from app import main, etsy, analyse, vue, etapes
from app import lots as L

# 1. Regles (choix de Mehdi, 11 decembre) : message d'Etsy recopie par Claude, sinon texte fixe
#    (Australie, Nouvelle-Zelande) si Etsy a collecte la taxe ; Royaume-Uni et Singapour : a lire sur Etsy.
b = dict(valeur_articles=29.9, frais_port=13.0, devise="EUR")
m = vue.mention(dict(b, pays_iso="GB", taxe_collectee=8.58), None); assert m == {"lignes": [], "a_lire": True, "absente": False}, m
m = vue.mention(dict(b, pays_iso="GB", taxe_collectee=8.58), []); assert m["absente"] and not m["lignes"], m
m = vue.mention(dict(b, pays_iso="GB", taxe_collectee=8.58), ["VAT 370 6004 28", " £23.40 "]); assert m["lignes"] == ["VAT paid", "Etsy VAT number: 370 6004 28", "Price: £23.40"], m
# Ce qu'Etsy affiche vraiment (14 decembre) : numero et montant sans libelle
gb = lambda *l: vue.mention(dict(b, pays_iso="GB", taxe_collectee=8.58), list(l))["lignes"]
assert gb("370 6004 28", "23,45 £GB") == ["VAT paid", "Etsy VAT number: 370 6004 28", "Price: £23.45"]
assert gb("370 6004 28 – 1\u202f234,5\xa0£GB")[2] == "Price: £1234.50" and gb("370600428", "£1,234.50")[2] == "Price: £1234.50"
assert gb("370 6004 28", "20 GBP")[2] == "Price: £20.00"
assert gb("370 6004 28") == ["370 6004 28"] and gb("Autre texte", "£5.00") == ["Autre texte", "£5.00"]   # pas reconnu : tel quel
assert gb("370 6004 28", "£5.00", "Ref 12")[3] == "Ref 12"
assert vue.mention(dict(b, pays_iso="GB", taxe_collectee=0), None) == {"lignes": [], "a_lire": False, "absente": False}
assert vue.mention(dict(b, pays_iso="AU", taxe_collectee=3.89), None)["lignes"] == ["Etsy ARN 3000 0920 7152 – GST paid"]
assert vue.mention(dict(b, pays_iso="AU", taxe_collectee=3.89), [])["lignes"] == ["Etsy ARN 3000 0920 7152 – GST paid"]
assert vue.mention(dict(b, pays_iso="AU", taxe_collectee=0), None)["lignes"] == []
assert vue.mention(dict(b, pays_iso="NZ", taxe_collectee=2.0), None)["lignes"] == ["Etsy IRD 122-669-181 – GST paid"]
for p_, t_ in (("CH", 3.39), ("CA", 0), ("US", 4.2), ("DE", 5), ("NO", 2)):
    assert vue.mention(dict(b, pays_iso=p_, taxe_collectee=t_), None) == {"lignes": [], "a_lire": False, "absente": False}, p_
assert vue.mention(dict(b, pays_iso="CA", taxe_collectee=1.0), ["PST collected"])["lignes"] == ["PST collected"]   # tout message d'Etsy compte
print("1 ok : règles par pays")

# 2. Commandes : Royaume-Uni, Australie, Singapour (taxe collectee) et Allemagne
lancements = []
L.shutil.which = lambda n: "/x/claude"
L.subprocess.Popen = lambda cmd, **k: lancements.append(cmd)
def M(a): return {"amount": a, "divisor": 100, "currency_code": "EUR"}
def rec(i, pays, taxe):
    return {"receipt_id": i, "name": "TEST JANE DOE", "first_line": "1 Test St", "second_line": "", "city": "Testville",
            "state": "", "zip": "1234", "country_iso": pays, "formatted_address": "TEST JANE DOE\n1 Test St\nTestville 1234\n" + pays,
            "buyer_email": None, "created_timestamp": 1796000000, "subtotal": M(2500), "total_shipping_cost": M(600),
            "total_tax_cost": M(taxe), "total_vat_cost": M(0), "message_from_buyer": None, "is_gift": False,
            "transactions": [{"title": "Cube test", "quantity": 1, "price": M(2500), "variations": []}]}
COMMANDES = [rec(301, "GB", 500), rec(302, "AU", 389), rec(303, "SG", 200), rec(304, "DE", 0)]
def fake_get(self, chemin, params=None):
    if chemin == "/users/me": return {"user_id": 1, "shop_id": 42}
    return {"count": len(COMMANDES), "results": COMMANDES}
etsy.Etsy._get = fake_get
analyse.appeler_claude = lambda entrees, dossier, modele="": [
    {"id": e["id"], "civilite": "", "prenom": "Jane", "nom": "Doe " + e["id"], "societe": "", "professionnel": False,
     "numero_voie": "1 Test St", "batiment": "", "complement": "", "code_postal": "1234", "commune": "Testville",
     "etat_province": "NSW" if e["pays_iso"] == "AU" else "", "alertes": []} for e in entrees]
main.demarrer_etat(); assert main.E.cfg, main.E.erreur_config
main.E.etsy._ecrire_jetons({"access_token": "1.x", "refresh_token": "r", "expires_in": 3600})
from fastapi.testclient import TestClient
cl = TestClient(main.app, follow_redirects=False)
racine = Path(P)
main.recuperer()
B = main.E.base
f = lambda rid: vue.effective(B.commande(rid))
assert f(301)["mention_a_lire"] and not f(301)["mention_requise"] and "à lire sur la commande Etsy" in f(301)["mention_boite"]
assert f(302)["mention_lignes"] == ["Etsy ARN 3000 0920 7152 – GST paid"] and f(304)["mention_boite"] == ""
c = json.loads(sorted((racine / "exports").glob("emails-*.json"))[-1].read_text(encoding="utf-8"))
assert [x["commande"] for x in c["commandes"]] == [301, 302, 303, 304], c
# Page Etsy pas encore lue par Claude : « A verifier », meme adresse parfaite (choix de Mehdi, 13 decembre)
for rid in (301, 302, 303, 304):
    assert etapes.etape(f(rid)) == "verifier" and vue.PAGE_ETSY_A_LIRE in etapes.raisons(f(rid)), (rid, etapes.raisons(f(rid)))
print("2 ok : mention fixe pour l'Australie, à lire pour le Royaume-Uni")

# 3. Resultat de Claude : e-mails et mentions lues sur Etsy
depot = racine / "messages" / "a-importer"; depot.mkdir(parents=True, exist_ok=True)
(depot / f"emails-{c['action_id']}.json").write_text(json.dumps({"action_id": c["action_id"], "resultat": "fait", "emails": [
    {"commande": 301, "email": "a@example.com", "mention_colis": ["VAT 370 6004 28", "£23.40"]},
    {"commande": 302, "email": "b@example.com", "mention_colis": []},
    {"commande": 303, "email": "c@example.com", "mention_colis": ["GST paid – 400 SGD", "SG M90373362R"]},
    {"commande": 304, "email": "d@example.com", "mention_colis": []}]}), encoding="utf-8")
main.importer_depot()
assert f(301)["mention_lignes"] == ["VAT paid", "Etsy VAT number: 370 6004 28", "Price: £23.40"] and f(301)["mention_requise"]
assert f(303)["mention_lignes"] == ["GST paid – 400 SGD", "SG M90373362R"]
assert f(302)["mention_lignes"] == ["Etsy ARN 3000 0920 7152 – GST paid"]   # [] sur Etsy : texte fixe
assert not f(304)["mention_requise"] and f(301)["email"] == "a@example.com"
# Singapour, taxe collectee, aucun message sur la commande Etsy : autocollant impossible, a verifier
B.maj(303, mention_etsy=[]); assert vue.MENTION_ABSENTE in f(303)["alertes"] and etapes.etape(f(303)) == "verifier"
B.maj(303, mention_etsy=["GST paid – 400 SGD", "SG M90373362R"]); assert vue.MENTION_ABSENTE not in f(303)["alertes"]
for rid in (301, 302, 303, 304):   # page lue : l'alerte tombe (les codes postaux fictifs gardent la leur)
    assert vue.PAGE_ETSY_A_LIRE not in f(rid)["alertes"], (rid, f(rid)["alertes"])
# e-mail introuvable sur Etsy : cherche, donc rien a attendre ; mention encore a lire : on attend
B.maj(304, email_etsy="-"); B.maj(301, mention_etsy=None)
assert vue.PAGE_ETSY_A_LIRE not in f(304)["alertes"] and vue.PAGE_ETSY_A_LIRE in f(301)["alertes"]
nb_avant = len(list((racine / "exports").glob("emails-*.json")))
main.relever_emails()   # la releve reprend seulement la commande a lire
c2 = json.loads(sorted((racine / "exports").glob("emails-*.json"))[-1].read_text(encoding="utf-8"))
assert len(list((racine / "exports").glob("emails-*.json"))) == nb_avant + 1 and [x["commande"] for x in c2["commandes"]] == [301], c2
(depot / f"emails-{c2['action_id']}.json").write_text(json.dumps({"action_id": c2["action_id"], "resultat": "fait", "emails": []}), encoding="utf-8")
main.importer_depot()
B.maj(301, mention_etsy=["VAT 370 6004 28", "£23.40"])
print("3 ok : mentions lues sur Etsy enregistrées")

# 4. Impression : seulement les commandes traitees, a partir de la prochaine case, planche qui se termine
B.maj(301, mention_etsy=["VAT 370 6004 28", "£23.40"])
imprimes = []
main.etiquettes.imprimer = lambda fichier, imprimante: imprimes.append((imprimante, Path(fichier).read_bytes()))
assert main.a_imprimer()["mentions"] == []          # pas encore traitees
for rid in (301, 302, 303, 304):
    B.maj(rid, statut="préparée", n_suivi=f"LL0000{rid}FR", etiquette_imprimee_le="2026-12-11T10:00:00", proforma_imprimee_le="2026-12-11T10:00:00")
assert [x["etsy_receipt_id"] for x in main.a_imprimer()["mentions"]] == [301, 302, 303]
assert etapes.etape(f(301)) == "en_cours" and etapes.etape(f(304)) == "suivi"   # autocollant pas encore imprime
t = cl.get("/commandes").text
assert "3 mentions pour la boîte" in t and "prochaine case" in t, t[:500]
cl.post("/planche/case", data={"case": "13"}); assert main.case_planche() == 13
cl.post("/impressions")
assert len(imprimes) == 1 and imprimes[0][0] == "EPSON ET-8500 Planches", imprimes
assert imprimes[0][1].startswith(b"%PDF")
assert f(301)["mention_imprimee_le"] and f(302)["mention_imprimee_le"] and not f(303)["mention_imprimee_le"]
assert main.case_planche() == 1
assert "Planche terminée" in main.E.message and "1 mention restante" in main.E.message, main.E.message
assert etapes.etape(f(301)) == "suivi"
main.E.message = None
cl.post("/impressions")
assert len(imprimes) == 2 and f(303)["mention_imprimee_le"] and main.case_planche() == 2
assert "case 1" in main.E.message and "Planche terminée" not in main.E.message, main.E.message
assert main.a_imprimer()["mentions"] == []
print("4 ok : cases 13-14 puis nouvelle planche, case 1 ; commande imprimée en « Suivi à envoyer »")

# 5. Reimpression depuis la fiche, case choisie a la main, essai de planche, « Marquer comme imprimée »
cl.post("/commande/301/mention/imprimer"); assert len(imprimes) == 3 and main.case_planche() == 3
cl.post("/commande/304/mention/imprimer"); assert len(imprimes) == 3 and "pas de mention" in main.E.erreur
main.E.erreur = None
cl.post("/planche/case", data={"case": "20"}); assert main.case_planche() == 3 and main.E.erreur
main.E.erreur = None
cl.post("/planche/essai"); assert len(imprimes) == 4 and imprimes[-1][0] == "EPSON ET-8500 Planches"
B.maj(302, mention_imprimee_le=None, etiquette_imprimee_le=None)
cl.post("/commande/302/imprimee"); assert f(302)["mention_imprimee_le"] and etapes.etape(f(302)) == "suivi"
print("5 ok : réimpression, case à la main, essai, marquée imprimée")

# 6. Le PDF de la planche : texte dans la bonne case
from app import etiquettes as Et
assert Et.case_xy(1) == (4.65, 15.15) and Et.case_xy(2) == (4.65 + 101.6, 15.15) and Et.case_xy(14)[1] == 15.15 + 6 * 38.1
Et.planche_pdf([(3, ["GST paid – 400 SGD", "SG M90373362R"], "Jane Doe")], Path(T) / "p.pdf")
from pypdf import PdfReader
texte = PdfReader(str(Path(T) / "p.pdf")).pages[0].extract_text()
assert "SG M90373362R" in texte and "Jane Doe" in texte, texte
print("6 ok : PDF de la planche")
print("mention ok")
