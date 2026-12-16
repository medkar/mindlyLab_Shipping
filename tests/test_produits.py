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
    {"count": 0, "results": []} if "reviews" in chemin else {"count": 1, "results": [rec(401, "FR")]})
analyse.appeler_claude = lambda entrees, dossier, modele="": []
main.demarrer_etat(); assert main.E.cfg, main.E.erreur_config
main.E.etsy._ecrire_jetons({"access_token": "1.x", "refresh_token": "r", "expires_in": 3600})
main.E.etsy._maj_jetons(droits=etsy.DROITS)
main.recuperer()
main.E.deja_recupere = True
import json
from app import catalogue as C, produits

# ----- fausse boutique Etsy : deux annonces fictives, chaque appel qui modifie est note -----
def money(c): return {"amount": c, "divisor": 100, "currency_code": "EUR"}
def offre(prix, q, actif=True): return {"offering_id": 1, "quantity": q, "is_enabled": actif, "is_deleted": False, "price": money(prix), "readiness_state_id": 77}
ANNONCES = {
    1001: {"listing_id": 1001, "state": "active", "title": "Cube essai périodique", "description": "Description essai",
           "tags": ["cube essai", "cadeau essai"], "materials": ["plastique"], "shipping_profile_id": 11, "return_policy_id": 21,
           "shop_section_id": 31, "taxonomy_id": 555, "who_made": "i_did", "when_made": "made_to_order", "item_weight": 120,
           "item_weight_unit": "g", "views": 50, "num_favorers": 4, "url": "https://www.etsy.com/listing/1001", "price": money(3490), "quantity": 12,
           "images": [{"listing_image_id": 9001, "rank": 1, "url_570xN": "https://exemple.invalid/9001.jpg", "url_170x135": "https://exemple.invalid/9001s.jpg"},
                      {"listing_image_id": 9002, "rank": 2, "url_570xN": "https://exemple.invalid/9002.jpg", "url_170x135": "https://exemple.invalid/9002s.jpg"}],
           "inventory": {"products": [
               {"product_id": 1, "sku": "ESS-N", "is_deleted": False, "offerings": [offre(3490, 7)],
                "property_values": [{"property_id": 513, "property_name": "Socle", "value_ids": [6001], "values": ["Noir"], "scale_id": None}]},
               {"product_id": 2, "sku": "ESS-B", "is_deleted": False, "offerings": [offre(3490, 5)],
                "property_values": [{"property_id": 513, "property_name": "Socle", "value_ids": [6002], "values": ["Blanc"], "scale_id": None}]}],
               "price_on_property": [], "quantity_on_property": [513], "sku_on_property": [513]}},
    1002: {"listing_id": 1002, "state": "draft", "title": "Cube essai brouillon", "description": "Brouillon essai", "tags": [], "materials": [],
           "taxonomy_id": 555, "who_made": "i_did", "when_made": "made_to_order", "price": money(2990), "quantity": 3, "images": [],
           "inventory": {"products": [{"product_id": 3, "sku": "", "is_deleted": False, "offerings": [offre(2990, 3)], "property_values": []}]}},
}
APPELS = []
ECHECS = set()
def note(nom, *a):
    APPELS.append((nom,) + a)
    if nom in ECHECS:
        ECHECS.discard(nom)
        raise etsy.ErreurEtsy(f"Etsy a répondu 400 sur {nom} : essai d'échec")
prochain = {"listing": 2000, "image": 9100}
def creer(self, d):
    note("creer", d); prochain["listing"] += 1; lid = prochain["listing"]
    ANNONCES[lid] = {"listing_id": lid, "state": "draft", "title": d["title"], "description": d["description"], "tags": d["tags"].split(",") if d.get("tags") else [],
                     "materials": d["materials"].split(",") if d.get("materials") else [], "price": money(int(round(d["price"] * 100))), "quantity": d["quantity"],
                     "taxonomy_id": d["taxonomy_id"], "who_made": d["who_made"], "when_made": d["when_made"], "shipping_profile_id": d.get("shipping_profile_id"), "images": [],
                     "inventory": {"products": [{"sku": "", "is_deleted": False, "offerings": [offre(int(round(d["price"] * 100)), d["quantity"])], "property_values": []}]}}
    return dict(ANNONCES[lid])
def modifier(self, lid, d):
    note("modifier", lid, d); a = ANNONCES[lid]
    if "title" in d: a["title"] = d["title"]
    if "tags" in d: a["tags"] = [t for t in d["tags"].split(",") if t]
    if "state" in d: a["state"] = d["state"]
    if "image_ids" in d:
        ordre = [int(x) for x in d["image_ids"].split(",")]
        a["images"] = sorted(a["images"], key=lambda i: ordre.index(i["listing_image_id"]))
        for k, i in enumerate(a["images"]): i["rank"] = k + 1
    return dict(a)
def inventaire(self, lid, corps):
    note("inventaire", lid, corps)
    ANNONCES[lid]["inventory"] = {"products": [{"sku": p["sku"], "is_deleted": False, "property_values": p["property_values"],
        "offerings": [{"quantity": o["quantity"], "is_enabled": o["is_enabled"], "price": money(int(round(o["price"] * 100))), "readiness_state_id": o.get("readiness_state_id")}]}
        for p in corps["products"] for o in p["offerings"]]}
    return {}
def photo(self, lid, chemin):
    note("photo", lid, Path(chemin).name)
    assert Path(chemin).is_file(), chemin
    prochain["image"] += 1; i = prochain["image"]
    ANNONCES[lid]["images"].append({"listing_image_id": i, "rank": len(ANNONCES[lid]["images"]) + 1, "url_570xN": f"https://exemple.invalid/{i}.jpg"})
    return {"listing_image_id": i}
def retirer_photo(self, lid, iid):
    note("retirer_photo", lid, iid); ANNONCES[lid]["images"] = [i for i in ANNONCES[lid]["images"] if i["listing_image_id"] != iid]
def supprimer(self, lid):
    note("supprimer", lid); ANNONCES.pop(lid)
etsy.Etsy.annonces_boutique = lambda self: [json.loads(json.dumps(a)) for a in ANNONCES.values()]
etsy.Etsy.annonce_complete = lambda self, lid: json.loads(json.dumps(ANNONCES[lid]))
etsy.Etsy.creer_brouillon, etsy.Etsy.modifier_annonce, etsy.Etsy.maj_inventaire = creer, modifier, inventaire
etsy.Etsy.envoyer_photo, etsy.Etsy.supprimer_photo, etsy.Etsy.supprimer_annonce = photo, retirer_photo, supprimer
etsy.Etsy.reglages_boutique = lambda self: {"livraison": [{"shipping_profile_id": 11, "title": "France et Europe"}],
    "retours": [{"return_policy_id": 21, "accepts_returns": True, "accepts_exchanges": False, "return_deadline": 30}],
    "sections": [{"shop_section_id": 31, "title": "Cubes"}],
    "preparation": [{"readiness_state_id": 77, "processing_days_display_label": "1 à 3 jours"}]}
etsy.Etsy.categories = lambda self: [{"id": 1, "name": "Maison", "full_path_taxonomy_ids": [1], "children": [
    {"id": 555, "name": "Décoration", "full_path_taxonomy_ids": [1, 555], "children": []}]}]

from fastapi.testclient import TestClient
cl = TestClient(main.app)
cat = C.Catalogue(main.E.base)
def fiche(lid): return next(r for r in cat.toutes() if r["listing_id"] == lid)
def eff(lid): return C.effective(fiche(lid))
def poster(url, **d): return cl.post(url, data=d, follow_redirects=False)
def modifs_vides(lid): return not fiche(lid)["modifs"]

# 1. Lecture et liste
t = cl.get("/produits").text
assert "Cube essai périodique" in t and "Cube essai brouillon" not in t, "par défaut : fiches en ligne"
assert 'class="on">En ligne <b>1</b>' in t and 'href="/produits?filtre=toutes"' in t
t = cl.get("/produits?filtre=toutes").text
assert "Cube essai périodique" in t and "Cube essai brouillon" in t, t[:2000]
assert "Toutes <b>2</b>" in t and "En ligne <b>1</b>" in t and "Brouillons <b>1</b>" in t
assert "34,90 €" in t and ">12<" in t   # prix, stock total des deux socles
f1 = fiche(1001)["id"]
n_appels = len(APPELS)
p = cl.get(f"/produits?f={f1}&partiel=1").text
assert len(APPELS) == n_appels, "la page partielle ne relit pas Etsy"
assert 'class="fp-panneau"' in p and 'name="titre" value="Cube essai périodique"' in p and "IA · bientôt" in p
assert 'data-nav' in p and '<div id="corps" data-vivant>' in p and "À jour avec Etsy." in p
for o in ("prix", "photos", "livraison"):
    assert cl.get(f"/produits?f={f1}&o={o}&partiel=1").status_code == 200, o
liv = cl.get(f"/produits?f={f1}&o=livraison").text
assert "France et Europe" in liv and "Maison › Décoration" in liv and "1 à 3 jours" in liv
pr = cl.get(f"/produits?f={f1}&o=prix").text
assert 'name="v0_prix" value="34,90"' in pr and 'name="v1_quantite" value="5"' in pr and "Noir" in pr
print("1 ok : lecture, liste, panneau et onglets")

# 2. Enregistrement champ par champ, rien sur Etsy ; revenir a la valeur Etsy efface la modification
r = poster(f"/produits/fiche/{f1}/auto", titre="Cube essai périodique, socle noir ou blanc").json()
assert r["ok"] and r["nb_modifs"] == 1 and len(APPELS) == n_appels
assert "1 modification pas encore sur Etsy" in cl.get(f"/produits?f={f1}&partiel=1").text
poster(f"/produits/fiche/{f1}/auto", titre="Cube essai périodique")
assert modifs_vides(1001)
poster(f"/produits/fiche/{f1}/auto", titre="Cube essai périodique, socle noir ou blanc", description="Description essai")
poster(f"/produits/fiche/{f1}/auto", nb_lignes="2", v0_prix="36,90", v0_quantite="7", v0_sku="ESS-N", v0_actif="on",
       v1_prix="34,90", v1_quantite="0", v1_sku="ESS-B")   # socle blanc retire de la vente
f = eff(1001)
assert f["changes"] == ["lignes", "titre"], f["changes"]
assert f["lignes"][0]["prix"] == 36.9 and f["lignes"][1]["actif"] is False and f["stock"] == 7
print("2 ok : enregistrement dans l'outil, rien envoyé")

# 3. Publication : titre par updateListing, variantes par updateListingInventory (memes identifiants)
r = poster(f"/produits/fiche/{f1}/publier")
assert r.status_code == 303 and "Modifications publiées" in (main.E.message or ""), (main.E.message, main.E.erreur)
nouveaux = APPELS[n_appels:]
assert nouveaux[0] == ("modifier", 1001, {"title": "Cube essai périodique, socle noir ou blanc"}), nouveaux
inv = next(a for a in nouveaux if a[0] == "inventaire")[2]
assert [p["property_values"][0]["value_ids"] for p in inv["products"]] == [[6001], [6002]]
assert inv["products"][0]["offerings"][0] == {"price": 36.9, "quantity": 7, "is_enabled": True, "readiness_state_id": 77}
assert inv["products"][1]["offerings"][0]["is_enabled"] is False and inv["price_on_property"] == [513]
assert modifs_vides(1001) and eff(1001)["titre"] == "Cube essai périodique, socle noir ou blanc" and eff(1001)["lignes"][0]["prix"] == 36.9
print("3 ok : publication du titre et des variantes")

# 4. Tags invalides : publication refusee sans appel a Etsy
poster(f"/produits/fiche/{f1}/auto", tags="cube essai, un tag beaucoup trop long pour etsy, cadeau/essai")
f = eff(1001)
assert any("trop long" in x for x in f["problemes"]) and any("cadeau/essai" in x for x in f["problemes"]), f["problemes"]
t = cl.get(f"/produits?f={f1}").text
assert 'class="etsy" disabled' in t
n_appels = len(APPELS)
poster(f"/produits/fiche/{f1}/publier")
assert len(APPELS) == n_appels and "À corriger" in (main.E.erreur or "")
poster(f"/produits/fiche/{f1}/auto", tags="cube essai, cadeau essai, déco bureau")
assert eff(1001)["tags"] == ["cube essai", "cadeau essai", "déco bureau"] and not eff(1001)["problemes"]
print("4 ok : tags contrôlés avant publication")

# 5. Photos : ajout, ordre, retrait, puis publication (envoi, retrait, ordre)
r = cl.post(f"/produits/fiche/{f1}/photo?nom=essai.jpg", content=b"\xff\xd8\xff fausse photo").json()
assert r["ok"], r
assert cl.post(f"/produits/fiche/{f1}/photo?nom=essai.exe", content=b"x").status_code == 400
jetons = eff(1001)["photos"]
assert jetons[:2] == ["e:9001", "e:9002"] and jetons[2].startswith("l:")
assert cl.get(eff(1001)["photos_vues"][2]["url"]).status_code == 200
poster(f"/produits/fiche/{f1}/photos", jeton=jetons[2], action="premiere")
poster(f"/produits/fiche/{f1}/photos", jeton="e:9002", action="retirer")
assert eff(1001)["photos"] == [jetons[2], "e:9001"]
n_appels = len(APPELS)
poster(f"/produits/fiche/{f1}/publier")
nouveaux = APPELS[n_appels:]
noms = [a[0] for a in nouveaux]
assert noms[:1] == ["modifier"] and "photo" in noms and ("retirer_photo", 1001, 9002) in nouveaux, nouveaux
ordre = [a for a in nouveaux if a[0] == "modifier" and "image_ids" in a[2]][-1][2]["image_ids"]
assert ordre == "9101,9001", ordre
assert eff(1001)["photos"] == ["e:9101", "e:9001"] and modifs_vides(1001)
print("5 ok : photos ajoutées, rangées, retirées et publiées")

# 6. Desactiver, mettre en vente
poster(f"/produits/fiche/{f1}/etat", etat="inactive")
assert APPELS[-1] == ("modifier", 1001, {"state": "inactive"}) and eff(1001)["etat"] == "inactive"
poster(f"/produits/fiche/{f1}/etat", etat="active")
assert eff(1001)["etat"] == "active"
print("6 ok : désactiver et remettre en vente")

# 7. Creation pas a pas sur le modele de la fiche 1001
t = cl.get("/produits/nouvelle").text
assert "J'ai déjà le produit" in t and "IA · bientôt" not in t and 'href="/atelier"' in t
r = poster("/produits/nouvelle", modele=str(f1))
assert r.status_code == 303 and "/produits/creer/" in r.headers["location"]
fn = int(r.headers["location"].split("/")[3].split("?")[0])
n = C.effective(cat.une(fn))
assert n["nouvelle"] and n["livraison"] == 11 and n["preparation"] == 77 and n["categorie"] == 555 and n["proprietes"] == ["Socle"]
assert [l["valeurs"] for l in n["lignes"]] == [["Noir"], ["Blanc"]] and n["titre"] == ""
for k, _ in produits.ETAPES:
    page = cl.get(f"/produits/creer/{fn}?etape={k}")
    assert page.status_code == 200 and "fp-etapes" in page.text, k
assert "Le titre est vide." in cl.get(f"/produits/creer/{fn}?etape=verification").text
poster(f"/produits/fiche/{fn}/auto", titre="Cube essai nouveau")
poster(f"/produits/fiche/{fn}/auto", description="Une description d'essai")
poster(f"/produits/fiche/{fn}/auto", tags="essai, cube nouveau")
poster(f"/produits/fiche/{fn}/auto", variation_nom="Socle", variation_valeurs="Noir, Blanc, Doré")
n = C.effective(cat.une(fn))
assert [l["valeurs"] for l in n["lignes"]] == [["Noir"], ["Blanc"], ["Doré"]]
poster(f"/produits/fiche/{fn}/auto", nb_lignes="3", v0_prix="34,90", v0_quantite="4", v0_actif="on",
       v1_prix="34,90", v1_quantite="2", v1_actif="on", v2_prix="39,90", v2_quantite="1", v2_actif="on")
assert "Tout est prêt" in cl.get(f"/produits/creer/{fn}?etape=verification").text
# sans photo : la mise en vente est refusee, sans rien creer
n_appels = len(APPELS)
poster(f"/produits/fiche/{fn}/publier", mettre_en_vente="1")
assert len(APPELS) == n_appels and "au moins une photo" in (main.E.erreur or "")
cl.post(f"/produits/fiche/{fn}/photo?nom=nouveau.jpg", content=b"\xff\xd8\xff photo nouvelle")
# premier essai : l'envoi de la photo echoue apres la creation ; le second reprend sans recreer
ECHECS.add("photo")
r = poster(f"/produits/fiche/{fn}/publier")
assert "refusé" in (main.E.erreur or ""), main.E.erreur
creations = [a for a in APPELS[n_appels:] if a[0] == "creer"]
assert len(creations) == 1
d = creations[0][1]
assert d["title"] == "Cube essai nouveau" and d["price"] == 34.9 and d["quantity"] == 7 and d["taxonomy_id"] == 555
assert d["readiness_state_id"] == 77 and d["shipping_profile_id"] == 11 and d["tags"] == "essai,cube nouveau" and d["type"] == "physical"
lid = cat.une(fn)["listing_id"]
assert lid and cat.une(fn)["erreur"]
poster(f"/produits/fiche/{fn}/publier")
assert len([a for a in APPELS[n_appels:] if a[0] == "creer"]) == 1, "pas de seconde création"
inv = [a for a in APPELS[n_appels:] if a[0] == "inventaire"][-1][2]
pvs = [p["property_values"][0] for p in inv["products"]]
assert [p["value_ids"] for p in pvs] == [[6001], [6002], []] and all(p["property_id"] == 513 for p in pvs), pvs
assert inv["price_on_property"] == [513] and inv["quantity_on_property"] == [513]
assert not any(a[0] == "modifier" and a[2].get("state") == "active" for a in APPELS[n_appels:]), "brouillon : pas de mise en vente"
r = cat.une(fn)
assert not r["modifs"] and not r["erreur"] and C.effective(r)["etat"] == "draft" and len(C.effective(r)["photos"]) == 1
print("7 ok : création pas à pas, reprise après erreur, brouillon sur Etsy")

# 8. Retirer un brouillon local ; supprimer une fiche Etsy
r = poster("/produits/nouvelle", modele="")
fl = int(r.headers["location"].split("/")[3].split("?")[0])
assert C.effective(cat.une(fl))["who_made"] == "i_did"
poster(f"/produits/fiche/{fl}/supprimer")
assert cat.une(fl) is None
n_appels = len(APPELS)
poster(f"/produits/fiche/{fiche(1002)['id']}/supprimer")
assert APPELS[n_appels:] == [("supprimer", 1002)] and all(r["listing_id"] != 1002 for r in cat.toutes())
print("8 ok : brouillon retiré, fiche supprimée")

# 9. Relecture : une annonce disparue d'Etsy s'en va, une modification en cours est gardee
poster(f"/produits/fiche/{f1}/auto", description="Modif en cours")
cl.post("/produits/relire")
assert eff(1001)["description"] == "Modif en cours"
# 10. « Dans les commandes » : nom et photo par variante (photo Etsy de l'annonce ou photo importee)
from app import photos as PH, vue
produits.telecharger = lambda url: bytes([255, 216, 255]) + b"0" * 64   # fausse photo JPG, aucun appel reseau
JPG = bytes([255, 216, 255]) + b"1" * 64
img = ANNONCES[1001]["images"][-1]["listing_image_id"]
url = f"/produits/fiche/{f1}/photo-commande"
t = cl.get(f"/produits?f={f1}&o=photos").text
assert "Dans les commandes" in t and 'data-combinaison="noir"' in t and 'data-combinaison="blanc"' in t, t[-3000:]
assert "data-pc-choisir" in t and f'"id": "{img}"' in t and 'name="pc_nom"' in t
assert "<th>Socle</th>" in t and "<td>Noir</td>" in t   # propriete « Socle » : colonne Socle
n_appels = len(APPELS)
assert poster(url, combinaison="noir", image=str(img)).json()["ok"]
assert poster(url, combinaison="noir", nom="  Essai noir ").json()["ok"]
assert len(APPELS) == n_appels, "rien sur Etsy"
assert cat.choix_photos() == {(1001, "noir"): {"photo": f"f-{img}", "nom": "Essai noir"}}
assert PH.infos_fiche(1001, [["Socle", " noir "], ["Personnalisation", "Léa"]]) == {"photo": f"f-{img}", "nom": "Essai noir"}
assert PH.infos_fiche(1001, [["Socle", "Blanc"]]) is None and PH.infos_fiche(9999, []) is None
assert cl.get(f"/photo/f-{img}").status_code == 200 and cl.get("/photo/f-..%2Fx").status_code == 404
t = cl.get(f"/produits?f={f1}&o=photos").text
assert 'value="Essai noir"' in t and f'data-choisie="{img}"' in t
c = main.E.base.commande(401)
c["fiche"]["articles"][0].update(listing_id=1001, variations=[["Socle", "Noir"]])
a = vue.effective(c)["articles"][0]
assert a["photo"] == f"f-{img}" and a["photo_presente"] and a["libelle_court"] == "Essai noir", a   # nom tel quel
assert vue.effective(c)["articles_prepa"][0]["l"] == "Essai noir"
# photo importee pour le socle blanc
r = cl.post(f"{url}/import?combinaison=blanc", content=JPG).json()
assert r["ok"], r
pb = cat.choix_photos()[(1001, "blanc")]["photo"]
assert pb.startswith("f-i-") and cl.get(f"/photo/{pb}").status_code == 200
assert cl.post(f"{url}/import?combinaison=blanc", content=b"pas une image").status_code == 400
assert cl.post(f"{url}/import?combinaison=zzz", content=JPG).status_code == 400
assert poster(url, combinaison="zzz", image=str(img)).status_code == 400
assert poster(url, combinaison="blanc", image="123").status_code == 400
# retirer la photo garde le nom ; sans photo ni nom, la variante n'est plus gardee
assert poster(url, combinaison="noir", image="").json()["ok"]
assert cat.choix_photos()[(1001, "noir")] == {"photo": None, "nom": "Essai noir"}
assert vue.effective(c)["articles"][0]["photo"] != f"f-{img}"
poster(url, combinaison="noir", nom="")
assert (1001, "noir") not in cat.choix_photos()
r = cl.get("/produits/annonce/1001", follow_redirects=False)
assert r.headers["location"] == f"/produits?f={f1}&o=photos"
print("10 ok : nom et photo des commandes par variante, photo importée, socle ajouté au nom")
print("TOUT OK")
