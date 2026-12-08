# Refonte de la page Commandes : plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**But :** remplacer la page « Commandes à expédier » par quatre colonnes par étape, une fiche en panneau latéral qui s'enregistre toute seule, et un mode préparation (stock d'abord, puis un colis à la fois).

**Architecture :** un nouveau module pur `app/etapes.py` range chaque commande dans une étape et calcule les rappels, le récapitulatif de stock et l'ordre de préparation. `main.py` s'en sert pour la page et pour une nouvelle route `/preparation`. Les gabarits sont découpés : `_carte.html` (carte dans une colonne), `_panneau.html` (fiche latérale), `preparation.html`. L'enregistrement automatique passe par une route JSON `/commande/{rid}/auto` appelée en `fetch` à chaque champ quitté.

**Technique :** Python, FastAPI, Jinja2, SQLite, JavaScript sans bibliothèque. Tests : scripts Python à lancer un par un avec le Python du venv et `PYTHONUTF8=1` (pas de pytest dans le projet).

**Maquettes validées par Mehdi :** https://claude.ai/artifact/VAbjnzL6j2DhCEByRvFqBH (éléments marqués « Retenu » : A · Colonnes par étape, Fiche 1 · Panneau latéral, Préparation page 1 « À sortir du stock » puis « Un colis à la fois »).

**Décisions de Mehdi (8 décembre 2026) :**
- Colonnes : 1 · À vérifier, 2 · À préparer, 3 · Étiquette en cours, 4 · Suivi à envoyer. Un bouton d'action par colonne.
- Au clic sur une commande : panneau latéral en surimpression, fermable, avec toutes les infos et tous les contrôles.
- Pas d'avertissement pour un téléphone absent (aucun n'existe dans le code aujourd'hui : ne pas en ajouter).
- Plus de bouton « Enregistrer » ni « Enregistrer le suivi » : tout s'enregistre en quittant le champ.
- Mode préparation : page 1 = ce qu'il faut sortir du stock (photo, quantité en pastille), puis un colis à la fois : photos avec quantité en pastille sur la photo, adresse en gros, 4 derniers chiffres de l'étiquette.

**Règles du projet à respecter** (voir `CLAUDE.md`) : ne rien supprimer sans accord (l'ancien gabarit va dans `archives/`), aucune donnée de vrai client dans les tests, rien envoyer à la place de Mehdi (le bouton « Envoyer sur Etsy » ouvre toujours la fenêtre de confirmation existante), commit à chaque étape qui fonctionne, auteur `medkar`.

**Commande de test** (PowerShell, depuis `outil-expeditions`) :

```powershell
$env:PYTHONUTF8 = "1"; $py = "$env:LOCALAPPDATA\mindly-expeditions\venv\Scripts\python.exe"; & $py tests\<fichier>.py
```

`test_expeditions.py` a besoin d'`openpyxl` : `& $py -m pip install --target <dossier temporaire> openpyxl` puis `$env:PYTHONPATH = "<dossier temporaire>"`.

---

## Fichiers

| Fichier | Rôle |
|---|---|
| Créer `app/etapes.py` | Étape d'une commande, raisons de vérification, rappels, fin du numéro de suivi, stock à sortir, ordre de préparation. Aucune dépendance à FastAPI. |
| Créer `tests/test_etapes.py` | Tests de `etapes.py` sur des fiches fictives. |
| Modifier `app/main.py` | Route `/commande/{rid}/auto`, données des colonnes pour `/commandes`, route `/preparation`. |
| Créer `tests/test_refonte.py` | Tests HTTP : enregistrement automatique, page en colonnes, mode préparation. |
| Créer `app/templates/_carte.html` | Une carte de commande dans une colonne. |
| Créer `app/templates/_panneau.html` | La fiche latérale d'une commande. |
| Modifier `app/templates/accueil.html` | Partie « commandes » remplacée par les colonnes, les panneaux et le script. Copie de l'ancienne version dans `archives/`. |
| Créer `app/templates/preparation.html` | Mode préparation. |
| Modifier `app/static/style.css` | Styles des colonnes, des cartes, du panneau et du mode préparation (ajoutés à la fin). |
| Modifier `tests/test_expeditions.py` | Adapter les quelques vérifications de texte liées à l'ancienne page. |
| Modifier `CLAUDE.md` | État du projet. |

---

### Tâche 1 : module `etapes.py`

**Fichiers :**
- Créer : `app/etapes.py`
- Créer : `tests/test_etapes.py`

- [ ] **Étape 1 : écrire le test qui échoue**

`tests/test_etapes.py` :

```python
# Tests du rangement des commandes par etape. Fiches fictives, aucun acces a la base ni a Etsy.
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import etapes as ET

def fiche(**k):
    f = {"etsy_receipt_id": 1, "statut": "nouvelle", "service": "coliship", "alertes": [], "adresse_analysee": True,
         "nom": "Doe", "numero_voie": "1 Test St", "commune": "Testville", "poids_colis_kg": 0.25,
         "n_suivi": None, "suivi_envoye_le": None, "exporte_le": None, "a_message_cadeau": False,
         "mention_boite": "", "proforma_requise": False, "n_facture": None, "articles_prepa": []}
    f.update(k)
    return f

# etape
assert ET.etape(fiche()) == "preparer"
assert ET.etape(fiche(alertes=["Code postal vide."])) == "verifier"
assert ET.etape(fiche(adresse_analysee=False)) == "verifier"
assert ET.etape(fiche(service="non_traite")) == "verifier"
assert ET.etape(fiche(nom="")) == "verifier"
assert ET.etape(fiche(statut="préparée")) == "en_cours"
assert ET.etape(fiche(statut="préparée", n_suivi="CB123456789FR")) == "suivi"
assert ET.etape(fiche(n_suivi="CB123456789FR")) == "suivi"          # saisi a la main
assert ET.etape(fiche(n_suivi="CB1", suivi_envoye_le="2026-12-08T10:00:00")) == "expediee"
assert ET.etape(fiche(statut="ignorée")) == "ignoree"
assert ET.etape(fiche(statut="préparée", alertes=["x"])) == "en_cours"  # deja partie : l'alerte ne la ramene pas
print("etape ok")

# raisons de verification, sans doublon, alertes d'abord
r = ET.raisons(fiche(alertes=["Commune vide."], commune=""))
assert r[0] == "Commune vide." and "La commune est vide." in r, r
assert ET.raisons(fiche(adresse_analysee=False))[0] == "Adresse pas encore analysée par l'IA."
assert ET.raisons(fiche()) == []
print("raisons ok")

# rappels
assert ET.rappels(fiche()) == []
r = ET.rappels(fiche(a_message_cadeau=True, mention_boite="Gift", proforma_requise=True))
assert [x["genre"] for x in r] == ["cadeau", "boite", "proforma"], r
assert r[1]["texte"] == "Écrire sur la boîte : Gift"
print("rappels ok")

# fin du numero de suivi
assert ET.fin_suivi("CB123456789FR") == "6789"
assert ET.fin_suivi("6A12345678901") == "8901"
assert ET.fin_suivi("") == "" and ET.fin_suivi(None) == "" and ET.fin_suivi("AB12") == "AB12"
print("fin_suivi ok")

# stock a sortir : par modele, plus grande quantite d'abord, puis ordre alphabetique
fs = [fiche(articles_prepa=[{"l": "Modele B", "q": 2, "p": "b.jpg"}, {"l": "Modele A", "q": 1, "p": ""}]),
      fiche(articles_prepa=[{"l": "Modele A", "q": 1, "p": "a.jpg"}, {"l": "Modele C", "q": 2, "p": ""}])]
s = ET.stock(fs)
assert [(x["libelle"], x["quantite"]) for x in s] == [("Modele A", 2), ("Modele B", 2), ("Modele C", 2)], s
assert s[0]["photo"] == "a.jpg"   # la premiere photo connue
assert ET.total_cubes(fs) == 6
print("stock ok")

# ordre de preparation : etiquettes deja demandees d'abord (ordre d'impression), puis le reste, a verifier en dernier
a = fiche(etsy_receipt_id=10, statut="préparée", exporte_le="2026-12-08T09:00:00", n_suivi="CB1")
b = fiche(etsy_receipt_id=11, statut="préparée", exporte_le="2026-12-08T08:00:00")
c = fiche(etsy_receipt_id=5)
d = fiche(etsy_receipt_id=3, alertes=["x"])
e = fiche(etsy_receipt_id=4, statut="ignorée")
f = fiche(etsy_receipt_id=6, n_suivi="CB2", suivi_envoye_le="2026-12-08T10:00:00")
assert [x["etsy_receipt_id"] for x in ET.a_preparer([a, b, c, d, e, f])] == [11, 10, 5, 3]
print("ordre ok")

# colonnes : une liste par etape affichee, expediees dans la colonne suivi, ignorees a part
col = ET.colonnes([a, b, c, d, e, f])
assert [k for k, _ in ET.COLONNES] == ["verifier", "preparer", "en_cours", "suivi"]
assert [x["etsy_receipt_id"] for x in col["verifier"]] == [3]
assert [x["etsy_receipt_id"] for x in col["suivi"]] == [10, 6]
assert [x["etsy_receipt_id"] for x in col["ignoree"]] == [4]
print("TOUT OK")
```

- [ ] **Étape 2 : lancer le test pour vérifier qu'il échoue**

Commande : `& $py tests\test_etapes.py`
Attendu : `ImportError: cannot import name 'etapes' from 'app'`.

- [ ] **Étape 3 : écrire le module**

`app/etapes.py` :

```python
"""Rangement des commandes a expedier par etape, pour la page en colonnes et le mode preparation.

Travaille sur la fiche effective (vue.effective). Aucune dependance a FastAPI ni a la base."""
from __future__ import annotations

import re

COLONNES = [("verifier", "1 · À vérifier"), ("preparer", "2 · À préparer"),
            ("en_cours", "3 · Étiquette en cours"), ("suivi", "4 · Suivi à envoyer")]


def _manques(f: dict) -> list[str]:
    """Ce qui empeche de creer l'etiquette (memes textes que vue.bloquants)."""
    b = []
    if f.get("service") == "non_traite":
        b.append("Commande non traitée en V1 (ou choisis un service à la main).")
    if not f.get("nom"):
        b.append("Le nom est vide.")
    if not f.get("numero_voie"):
        b.append("Le numéro et la rue sont vides.")
    if not f.get("commune"):
        b.append("La commune est vide.")
    if not f.get("poids_colis_kg"):
        b.append("Le poids du colis est vide.")
    return b


def raisons(f: dict) -> list[str]:
    """Pourquoi la commande est « à vérifier » : alertes, puis analyse manquante, puis champs manquants."""
    r = list(f.get("alertes") or [])
    if not f.get("adresse_analysee"):
        r.insert(0, "Adresse pas encore analysée par l'IA.")
    r += _manques(f)
    return list(dict.fromkeys(r))


def etape(f: dict) -> str:
    if f.get("suivi_envoye_le"):
        return "expediee"
    if f.get("statut") == "ignorée":
        return "ignoree"
    if f.get("n_suivi"):
        return "suivi"
    if f.get("statut") == "préparée":
        return "en_cours"
    if raisons(f):
        return "verifier"
    return "preparer"


def rappels(f: dict) -> list[dict]:
    """Ce qu'il ne faut pas oublier en emballant."""
    r = []
    if f.get("a_message_cadeau"):
        r.append({"genre": "cadeau", "texte": "Joindre la carte cadeau"})
    if f.get("mention_boite"):
        r.append({"genre": "boite", "texte": f"Écrire sur la boîte : {f['mention_boite']}"})
    if f.get("proforma_requise"):
        r.append({"genre": "proforma", "texte": "Proforma dans le colis"})
    return r


def fin_suivi(numero: str | None) -> str:
    """4 derniers chiffres du numero de colis, pour reconnaitre l'etiquette imprimee."""
    chiffres = re.sub(r"\D", "", numero or "")
    return chiffres[-4:] if len(chiffres) >= 4 else (numero or "")


def stock(fiches: list[dict]) -> list[dict]:
    """Cubes a sortir du stock, par modele : [{libelle, quantite, photo}]."""
    total: dict[str, dict] = {}
    for f in fiches:
        for a in f.get("articles_prepa") or []:
            e = total.setdefault(a["l"], {"libelle": a["l"], "quantite": 0, "photo": ""})
            e["quantite"] += int(a.get("q") or 0)
            e["photo"] = e["photo"] or a.get("p") or ""
    return sorted(total.values(), key=lambda e: (-e["quantite"], e["libelle"]))


def total_cubes(fiches: list[dict]) -> int:
    return sum(int(a.get("q") or 0) for f in fiches for a in f.get("articles_prepa") or [])


def a_preparer(fiches: list[dict]) -> list[dict]:
    """Commandes a emballer, dans l'ordre d'impression des etiquettes ; les « a verifier » a la fin."""
    garder = [f for f in fiches if etape(f) in ("verifier", "preparer", "en_cours", "suivi")]

    def cle(f: dict):
        e = etape(f)
        return (e == "verifier", f.get("exporte_le") is None, f.get("exporte_le") or "", f["etsy_receipt_id"])

    return sorted(garder, key=cle)


def colonnes(fiches: list[dict]) -> dict[str, list[dict]]:
    """Une liste par colonne affichee ; les expediees restent dans « suivi » jusqu'a la prochaine lecture."""
    col: dict[str, list[dict]] = {k: [] for k, _ in COLONNES}
    col["ignoree"] = []
    for f in fiches:
        e = etape(f)
        col["suivi" if e == "expediee" else e].append(f)
    return col
```

- [ ] **Étape 4 : lancer le test pour vérifier qu'il passe**

Commande : `& $py tests\test_etapes.py`
Attendu : dernière ligne `TOUT OK`.

- [ ] **Étape 5 : commit**

```bash
git add app/etapes.py tests/test_etapes.py
git commit -m "Refonte Commandes : rangement des commandes par étape (etapes.py)"
```

---

### Tâche 2 : enregistrement automatique (`/commande/{rid}/auto`)

**Fichiers :**
- Modifier : `app/main.py` (après `action_commande`, vers la ligne 333)
- Créer : `tests/test_refonte.py`

- [ ] **Étape 1 : écrire le test qui échoue**

`tests/test_refonte.py` (le prélude est le même que celui de `tests/test_emails.py`) :

```python
# Prelude commun : COPIE de l'outil dans un dossier temporaire, fausse configuration, fausses commandes.
# Rien ne touche au vrai dossier, a la vraie base, a Etsy, ni ne lance de vraie fenetre Claude.
import os, sys, shutil, tempfile, json, re
from pathlib import Path
_ICI = os.path.dirname(os.path.abspath(__file__))
T = tempfile.mkdtemp(prefix="mindly-test-")
P = os.path.join(T, "proj")
shutil.copytree(os.path.dirname(_ICI), P, ignore=shutil.ignore_patterns(
    ".git", "exports", "messages", "coliship", "archives", "tests", "__pycache__", "photos"))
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

# 2. Numero de suivi saisi : enregistre sans bouton, la commande passe en « suivi »
r = auto(202, n_suivi=" CB 123456789FR ")
assert r.json() == {"ok": True, "etape": "suivi", "alertes": r.json()["alertes"]}, r.text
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
assert auto(201, n_suivi="CB999999999FR").json()["etape"] == "suivi"
print("4 ok : commande figée protégée, suivi modifiable")

# 5. Suivi deja envoye sur Etsy : ne se modifie plus
B.maj(201, suivi_envoye_le="2026-12-08T10:00:00")
r = auto(201, n_suivi="CB000000000FR")
assert r.status_code == 409 and B.commande(201)["n_suivi"] == "CB999999999FR"
assert cl.post("/commande/999/auto", content="", headers={"content-type": FORM}).status_code == 404
print("5 ok : suivi envoyé protégé, commande inconnue refusée")
print("TOUT OK")
```

- [ ] **Étape 2 : lancer le test pour vérifier qu'il échoue**

Commande : `& $py tests\test_refonte.py`
Attendu : échec au cas 1 (`404` ou `405` sur `/commande/202/auto`).

- [ ] **Étape 3 : écrire la route**

Dans `app/main.py`, ajouter `etapes` à la ligne d'import :

```python
from . import analyse, certificat, coliship, config, etapes, etiquettes, fiche, lots, photos, proforma, regles, vue
```

puis, juste après la fonction `action_commande` (avant `# ---------- proformas (etape 3) ----------`) :

```python
@app.post("/commande/{rid}/auto")
async def enregistrer_auto(rid: int, request: Request):
    """Enregistrement automatique de la fiche latérale : appelé à chaque champ quitté.
    Champ « n_suivi » seul : le numéro de suivi. Sinon : les champs de la fiche."""
    assert E.base
    brut = (await request.body()).decode("utf-8")
    form = {k: v[-1] for k, v in parse_qs(brut, keep_blank_values=True).items()}
    c = E.base.commande(rid)
    if not c:
        return JSONResponse({"ok": False, "erreur": f"Commande {rid} inconnue."}, status_code=404)
    try:
        if "n_suivi" in form:
            numero = re.sub(r"\s+", "", form["n_suivi"])
            if numero != (c.get("n_suivi") or ""):
                if c.get("suivi_envoye_le"):
                    return JSONResponse({"ok": False, "erreur": "Le suivi est déjà parti sur Etsy, il ne se modifie plus ici."},
                                        status_code=409)
                E.base.maj(rid, n_suivi=numero or None)
                E.base.journal("suivi", f"Numéro de suivi saisi : {numero}" if numero else "Numéro de suivi effacé", rid)
        if "nom" in form:
            if c["statut"] in vue.STATUTS_FIGES:
                return JSONResponse({"ok": False, "erreur": "Commande figée : clique sur « Rouvrir pour modifier »."},
                                    status_code=409)
            _enregistrer(c, form)
    except ValueError:
        return JSONResponse({"ok": False, "erreur": "Un nombre est mal écrit (poids ou montant)."}, status_code=400)
    f = vue.effective(E.base.commande(rid))
    return JSONResponse({"ok": True, "etape": etapes.etape(f), "alertes": f["alertes"]})
```

Attention : `_enregistrer` lève `ValueError` sur un nombre mal écrit **après** avoir pu enregistrer l'adresse. Pour que le cas 3 n'enregistre rien, valider les nombres avant d'appeler `_enregistrer` : ajouter au début du bloc `if "nom" in form:`, après le test de commande figée :

```python
            for champ, typ in vue.CHAMPS_CORRIGEABLES.items():
                if typ is float:
                    _nombre(form.get(champ, ""))  # leve ValueError avant toute ecriture
```

- [ ] **Étape 4 : lancer le test pour vérifier qu'il passe**

Commande : `& $py tests\test_refonte.py`
Attendu : `TOUT OK`.

- [ ] **Étape 5 : commit**

```bash
git add app/main.py tests/test_refonte.py
git commit -m "Refonte Commandes : enregistrement automatique de la fiche (/commande/{rid}/auto)"
```

---

### Tâche 3 : données des colonnes pour `/commandes`

**Fichiers :**
- Modifier : `app/main.py` (fonction `accueil`, lignes 147-184)
- Modifier : `tests/test_refonte.py` (ajout à la fin, avant `print("TOUT OK")`)

- [ ] **Étape 1 : écrire le test qui échoue**

Ajouter à la fin de `tests/test_refonte.py`, en remplaçant la dernière ligne `print("TOUT OK")` :

```python
# 6. Page en colonnes : quatre colonnes, chaque commande dans la sienne, une fiche laterale par commande
B.maj(201, suivi_envoye_le=None, statut="préparée")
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
print("TOUT OK")
```

- [ ] **Étape 2 : lancer le test pour vérifier qu'il échoue**

Commande : `& $py tests\test_refonte.py`
Attendu : échec au cas 6 (`1 · À vérifier` absent).

- [ ] **Étape 3 : préparer les données dans `accueil()`**

Dans `app/main.py`, remplacer le corps de `accueil()` à partir de `relever_suivi()` (lignes 163-184) par :

```python
    relever_suivi()
    commandes = []
    for c in E.base.commandes_a_expedier():
        f = vue.effective(c)
        f["etape"] = etapes.etape(f)
        f["raisons"] = etapes.raisons(f) if f["etape"] == "verifier" else []
        f["rappels"] = etapes.rappels(f)
        commandes.append(f)
    commandes.sort(key=lambda f: -int(f["etsy_receipt_id"]))  # plus recentes en haut de chaque colonne
    return _page(
        request,
        vue="commandes",
        commandes=commandes,
        colonnes=etapes.colonnes(commandes),
        titres_colonnes=etapes.COLONNES,
        nb_cubes=etapes.total_cubes(etapes.a_preparer(commandes)),
        dernier_export=E.dernier_export,
        dernier_lot=E.dernier_lot,
        deja_traitees=_prendre_deja_traitees(),
        lots_chrome=_lots_chrome(),
        services=regles.SERVICES,
        journal=E.base.dernier_journal(20),
        dossier=str(E.cfg.dossier),
    )
```

Les variables `compte`, `pays`, `services_presents`, `nb_cadeaux`, `nb_mentions` disparaissent : le nouveau gabarit (tâche 4) ne s'en sert plus.

- [ ] **Étape 4 : ne pas lancer le test maintenant**

Le gabarit n'est pas encore réécrit : le test 6 passera à la fin de la tâche 4.

---

### Tâche 4 : gabarits de la page en colonnes et de la fiche latérale

**Fichiers :**
- Copier : `app/templates/accueil.html` → `archives/avant-refonte-commandes-2026-12-08/accueil.html` (non versionné, `archives/` est dans `.gitignore`)
- Créer : `app/templates/_carte.html`
- Créer : `app/templates/_panneau.html`
- Modifier : `app/templates/accueil.html` (lignes 50-529 : tout le bloc `{% else %}` de la vue « commandes », jusqu'au `</script>` inclus)
- Modifier : `app/static/style.css` (ajout à la fin)

- [ ] **Étape 1 : archiver l'ancien gabarit**

```powershell
New-Item -ItemType Directory -Force "archives\avant-refonte-commandes-2026-12-08" | Out-Null
Copy-Item app\templates\accueil.html "archives\avant-refonte-commandes-2026-12-08\accueil.html"
```

- [ ] **Étape 2 : créer `app/templates/_carte.html`**

```html
{# Carte d'une commande dans sa colonne. Variable : c (fiche effective avec etape, raisons, rappels). #}
{% set rid = c.etsy_receipt_id %}
{% set fige = c.statut in ["ignorée", "préparée"] %}
<article class="carte-cmd e-{{ c.etape }}{% if c.suivi_envoye_le %} expediee{% endif %}" id="c{{ rid }}"
         data-rid="{{ rid }}" data-pays="{{ c.pays_iso }}" data-service="{{ c.service }}"
         data-proforma="{{ 1 if c.proforma_requise and not c.n_facture and c.statut != 'ignorée' else 0 }}"
         data-coliship="{{ 1 if c.service == 'coliship' and not fige else 0 }}"
         data-delivengo="{{ 1 if c.service == 'delivengo' and not fige else 0 }}"
         data-colissimo="{{ 1 if c.service == 'colissimo_pro' and not fige else 0 }}"
         data-etsy="{{ 1 if c.n_suivi and not c.suivi_envoye_le else 0 }}">
  <div class="cc-tete">
    {% if c.etape in ["preparer", "suivi"] and not c.suivi_envoye_le %}
    <input type="checkbox" class="coche" aria-label="Cocher la commande n° {{ rid }}">
    {% endif %}
    <button type="button" class="cc-nom" data-ouvrir="{{ rid }}">{{ c.nom or c.etsy_nom }}</button>
    <span class="cc-pays">{{ c.pays_iso }}</span>
  </div>
  <p class="cc-ligne">{{ c.nb_cubes }} cube{{ "s" if c.nb_cubes > 1 }} · {{ c.service_libelle }}</p>
  <div class="cc-photos">
    {% for a in c.articles %}{% if a.photo_presente %}
    <span class="mini" title="{{ a.quantite }} × {{ a.intitule }}"><img src="/photo/{{ a.photo }}" alt="" loading="lazy"><b class="{{ 'plusieurs' if a.quantite > 1 }}">{{ a.quantite }}</b></span>
    {% endif %}{% endfor %}
  </div>
  {% if c.etape == "verifier" and c.raisons %}
  <p class="cc-alerte">{{ c.raisons[0] }}{% if c.raisons|length > 1 %} <span>(+{{ c.raisons|length - 1 }})</span>{% endif %}</p>
  {% endif %}
  {% for r in c.rappels if r.genre != "proforma" %}<p class="cc-rappel r-{{ r.genre }}">{{ r.texte }}</p>{% endfor %}
  {% if c.proforma_requise %}<p class="cc-info">{% if c.n_facture %}Proforma n° {{ c.n_facture }}{% else %}Proforma à créer{% endif %}</p>{% endif %}
  {% if c.etape == "en_cours" %}
  <p class="cc-info">{{ "Étiquette demandée à Coliship" if c.service == "coliship" else "Claude remplit le panier dans Chrome" }}</p>
  {% endif %}
  {% if c.n_suivi %}
  <p class="cc-suivi mono">{{ c.n_suivi }}</p>
  {% if c.suivi_envoye_le %}<p class="cc-ok">expédiée sur Etsy</p>{% endif %}
  {% endif %}
</article>
```

- [ ] **Étape 3 : créer `app/templates/_panneau.html`**

```html
{# Fiche laterale d'une commande. Variable : c. Cachee par defaut, ouverte par le script de accueil.html. #}
{% set rid = c.etsy_receipt_id %}
{% set fige = c.statut in ["ignorée", "préparée"] %}
{% set proforma_a_creer = c.proforma_requise and not c.n_facture and c.statut != "ignorée" %}
<aside class="panneau" id="p{{ rid }}" data-rid="{{ rid }}" role="dialog" aria-label="Commande {{ c.nom or c.etsy_nom }}" hidden>
  <form method="post" action="/commande/{{ rid }}" class="fiche" data-auto="/commande/{{ rid }}/auto">
  <div class="pn-tete">
    <div class="pn-titre">
      <span class="discret">n° {{ rid }} · {{ c.date_commande }} · <a href="https://www.etsy.com/your/orders/sold?order_id={{ rid }}" target="_blank" rel="noopener">ouvrir sur Etsy</a></span>
      <h2>{{ c.nom or c.etsy_nom }} <span class="discret">· {{ c.pays_iso }}</span></h2>
      <span class="pn-etape e-{{ c.etape }}">{% for k, t in titres_colonnes if k == c.etape %}Étape {{ t }}{% else %}{{ "Ignorée" if c.etape == "ignoree" else "Expédiée sur Etsy" }}{% endfor %}</span>
    </div>
    <button type="button" class="pn-btn" data-precedent aria-label="Commande précédente">‹</button>
    <button type="button" class="pn-btn" data-suivant aria-label="Commande suivante">›</button>
    <button type="button" class="pn-btn pn-fermer" data-fermer aria-label="Fermer">×</button>
  </div>

  <div class="pn-corps">
    {% if c.raisons %}
    <div class="pn-alerte"><strong>À vérifier</strong><ul>{% for a in c.raisons %}<li>{{ a }}</li>{% endfor %}</ul></div>
    {% endif %}
    {% if c.a_message_cadeau %}
    <div class="pn-cadeau"><strong>Message cadeau.</strong> Carte à télécharger sur <a href="https://www.etsy.com/your/orders/sold?order_id={{ rid }}" target="_blank" rel="noopener">Etsy</a> et à joindre.</div>
    {% endif %}
    {% if c.mention_boite %}
    <div class="pn-boite"><strong>À écrire sur la boîte :</strong> {{ c.mention_boite }}</div>
    {% endif %}

    <div class="pn-articles">
      {% for a in c.articles %}
      <figure>
        {% if a.photo_presente %}<a href="/photo/{{ a.photo }}" target="_blank" rel="noopener"><img src="/photo/{{ a.photo }}" alt=""></a>
        {% else %}<a class="manquante" href="/photos#{{ a.photo }}">Photo à ajouter</a>{% endif %}
        <b class="{{ 'plusieurs' if a.quantite > 1 }}">{{ a.quantite }}</b>
        <figcaption>{{ a.intitule }}{% if a.variantes %}<br><span class="discret">{{ a.variantes }}</span>{% endif %}</figcaption>
      </figure>
      {% endfor %}
    </div>
    {% if c.message_acheteur %}<p class="pn-message">« {{ c.message_acheteur }} »</p>{% endif %}

    <section>
      <h3>Adresse
        {% if c.adresse_source == "ia" %}<span class="discret">· découpée par l'IA</span>
        {% elif c.adresse_source == "manuel" %}<span class="discret">· corrigée à la main</span>{% endif %}</h3>
      <fieldset {% if fige %}disabled{% endif %}>
      <div class="pn-grille">
        {% if c.service == "colissimo_pro" %}
        <label>Civilité<select name="civilite"><option {% if c.civilite != "Madame" %}selected{% endif %}>Monsieur</option><option {% if c.civilite == "Madame" %}selected{% endif %}>Madame</option></select></label>
        {% endif %}
        <label>Prénom<input name="prenom" value="{{ c.prenom }}"></label>
        <label>Nom<input name="nom" value="{{ c.nom }}"></label>
        <label class="large">Société<input name="societe" value="{{ c.societe }}"></label>
        <label class="large">Numéro et rue<input name="numero_voie" value="{{ c.numero_voie }}"></label>
        <label>Bâtiment, appartement<input name="batiment" value="{{ c.batiment }}"></label>
        <label>Complément<input name="complement" value="{{ c.complement }}"></label>
        <label>Code postal<input name="code_postal" value="{{ c.code_postal }}"></label>
        <label>Commune<input name="commune" value="{{ c.commune }}"></label>
        <label>État<input name="etat_province" value="{{ c.etat_province }}"></label>
        <label class="case"><input type="checkbox" name="professionnel" {% if c.professionnel %}checked{% endif %}> Adresse professionnelle</label>
        <label>E-mail<input name="email" value="{{ c.email }}"></label>
        <label>Téléphone<input name="telephone" value="{{ c.telephone }}"></label>
      </div>
      </fieldset>
      <details><summary>Adresse Etsy d'origine</summary><pre>{{ c.adresse_brute }}</pre></details>
    </section>

    <section>
      <h3>Envoi{% if c.proforma_requise %} et douane{% endif %}</h3>
      <fieldset {% if fige %}disabled{% endif %}>
      <div class="pn-grille trois">
        <label>Service<select name="service">{% for cle, lib in services.items() %}<option value="{{ cle }}" {% if cle == c.service %}selected{% endif %}>{{ lib }}</option>{% endfor %}</select></label>
        <label>Poids colis (kg)<input name="poids_colis_kg" value="{{ c.poids_colis_kg if c.poids_colis_kg is not none else '' }}"></label>
        <label class="case"><input type="checkbox" name="proforma_requise" {% if c.proforma_requise %}checked{% endif %}> Proforma et douane</label>
        {% if c.proforma_requise %}
        <label>Poids net (kg)<input name="poids_net_douane_kg" value="{{ c.poids_net_douane_kg if c.poids_net_douane_kg is not none else '' }}"></label>
        <label>Valeur ({{ c.devise }})<input name="valeur_articles" value="{{ c.valeur_articles if c.valeur_articles is not none else '' }}"></label>
        <label>Frais de port ({{ c.devise }})<input name="frais_port" value="{{ c.frais_port if c.frais_port is not none else '' }}"></label>
        {% endif %}
      </div>
      </fieldset>
      {% if c.proforma_requise %}
      <p class="pn-ligne">{% if c.n_facture %}<strong>Proforma n° {{ c.n_facture }}</strong> : <a href="/facture/{{ rid }}" target="_blank">{{ c.fichier_facture }}</a>
        {% else %}Proforma à créer · <a href="/apercu/{{ rid }}" target="_blank">aperçu</a>{% endif %}</p>
      {% endif %}
      {% if c.statut == "préparée" %}
      <p class="pn-ligne">Préparée pour {{ c.service_libelle }} le {{ c.exporte_le|replace("T", " à ") }}.{% if c.n_suivi %} <strong>Numéro de colis : {{ c.n_suivi }}</strong>{% endif %}</p>
      {% if c.proforma_requise and c.service == "coliship" %}
      <p class="pn-ligne"><strong>Douane Coliship :</strong> Vente de marchandises · N° facture {{ c.n_facture }} · Montant transport {{ "%.2f"|format(c.frais_port or 0) }} · Puzzle cube × {{ c.nb_cubes }} · {{ c.poids_net_douane_kg }} kg · {{ "%.2f"|format(c.valeur_articles or 0) }} € · 95030069 · France · sans signature</p>
      {% endif %}
      {% endif %}
      {% if c.champs_corriges %}<p class="discret">Corrigé à la main : {{ c.champs_corriges|join(", ") }}</p>{% endif %}
    </section>

    <section>
      <h3>Suivi</h3>
      <input name="n_suivi" value="{{ c.n_suivi or '' }}" aria-label="Numéro de suivi" placeholder="Rempli par Coliship, ou à saisir" {% if c.suivi_envoye_le %}readonly{% endif %} class="pn-suivi">
      {% if c.suivi_envoye_le %}<p class="discret">Envoyé à Etsy le {{ c.suivi_envoye_le|replace("T", " à ") }}</p>{% endif %}
      {% if c.service == "coliship" and c.n_suivi %}
      <p class="pn-ligne">{% if etiquette_conservee(c.n_suivi) %}<a href="/etiquette/{{ c.n_suivi }}" target="_blank">Voir l'étiquette</a>
        <button class="secondaire" formaction="/etiquette/{{ c.n_suivi }}/reimprimer" formnovalidate name="rid" value="{{ rid }}">Réimprimer l'étiquette</button>
        {% else %}<span class="discret">Étiquette non conservée : imprimée avant la mise en route de la copie automatique, ou pendant que l'outil était fermé. Pour la réimprimer, passer par le site Coliship.</span>{% endif %}</p>
      {% endif %}
    </section>
    <p class="pn-etat discret" aria-live="polite">Tout s'enregistre dès qu'on quitte un champ.</p>
  </div>

  <div class="pn-pied">
    {% if c.etape == "preparer" %}
      {% if c.service == "coliship" %}<button name="action" value="coliship" class="principal">{{ "Créer proforma et étiquette" if proforma_a_creer else "Créer l'étiquette Coliship" }}</button>
      {% elif c.service == "delivengo" %}<button name="action" value="delivengo" class="principal">Préparer pour Delivengo</button>
      {% elif c.service == "colissimo_pro" %}<button name="action" value="colissimo" class="principal">Préparer pour Colissimo Pro</button>{% endif %}
    {% endif %}
    {% if proforma_a_creer %}<button name="action" value="proforma" class="secondaire">Créer la proforma</button>{% endif %}
    {% if c.n_suivi and not c.suivi_envoye_le %}<button name="action" value="etsy" class="etsy" formnovalidate data-envoi-etsy="1">Envoyer le suivi sur Etsy</button>{% endif %}
    {% if fige %}<button name="action" value="rouvrir" class="secondaire">Rouvrir pour modifier</button>
    {% else %}<button name="action" value="reanalyser" class="secondaire" formnovalidate>Relancer l'analyse</button>
      <button name="action" value="ignorer" class="secondaire">Ignorer</button>{% endif %}
    <span class="pousse"></span>
    <a href="/commande/{{ rid }}/annuler">Préparer l'annulation</a>
  </div>
  </form>
</aside>
```

Notes :
- Le bouton principal « Créer proforma et étiquette » envoie `action=coliship`. Il faut que cette action crée la proforma manquante avant l'étiquette : voir l'étape 4.
- `titres_colonnes` vient du contexte de `accueil()` (tâche 3).

- [ ] **Étape 4 : l'action `coliship` d'une fiche crée d'abord la proforma manquante**

Dans `app/main.py`, fonction `action_commande`, remplacer :

```python
        elif action == "coliship":
            _lancer_claude([_exporter_coliship([rid])])
```

par :

```python
        elif action == "coliship":
            f = vue.effective(E.base.commande(rid))
            if f["proforma_requise"] and not f["n_facture"]:
                numero, err = _creer_proforma(rid)
                if not numero:
                    E.erreur = f"Commande {rid} : {err}"
                    return retour
            _lancer_claude([_exporter_coliship([rid])])
```

- [ ] **Étape 5 : réécrire la partie « commandes » de `accueil.html`**

Dans `app/templates/accueil.html`, remplacer tout ce qui va de la ligne `{% else %}` (juste après le bloc `vue == "connexion"`, ligne 50) jusqu'au `</script>` inclus (ligne 529) par le bloc ci-dessous. Garder tel quel ce qui précède (en-tête, bandeaux, onglets, vues config et connexion) et ce qui suit (`{% endif %}</main><footer>…`).

```html
{% else %}
  <div class="barre-cmd">
    <span><strong>{{ commandes|length }}</strong> à expédier · <strong>{{ nb_cubes }}</strong> cubes à emballer</span>
    <span class="pousse"></span>
    {% if nb_cubes %}<a class="bouton" href="/preparation">Mode préparation</a>{% endif %}
  </div>

  {% if lots_chrome %}
  <section class="carte export">
    <h2>{{ lots_chrome|length }} lot(s) en cours dans Chrome</h2>
    <p>Claude remplit les sites jusqu'aux paniers, puis tu paies ou tu imprimes toi-même. Si sa fenêtre s'est fermée ou ne s'est pas ouverte, relance-le.</p>
    <p class="discret">Lots : {{ lots_chrome|join(", ") }}. L'encadré disparaît quand les numéros de suivi sont saisis.</p>
  </section>
  {% endif %}
  {% if deja_traitees %}
  <section class="carte note">
    <h2>{{ deja_traitees|length }} commande(s) déjà traitée(s), ignorée(s)</h2>
    <p>Rien n'a été refait pour ces commandes. Pour en refaire une volontairement, ouvre sa fiche, « Rouvrir pour modifier », puis le bouton d'étiquette.</p>
    <ul>
    {% for d in deja_traitees %}
      <li><button type="button" class="lien" data-ouvrir="{{ d.rid }}">n° {{ d.rid }}</button>, {{ d.nom }} : {{ d.service_libelle }}{% if d.quand %}, traitée le {{ d.quand }}{% endif %}{% if d.n_suivi %}, colis <span class="mono">{{ d.n_suivi }}</span>{% endif %}
        {% if d.n_suivi and etiquette_conservee(d.n_suivi) %}
        · <a href="/etiquette/{{ d.n_suivi }}" target="_blank">voir l'étiquette</a>
        <form method="post" action="/etiquette/{{ d.n_suivi }}/reimprimer" style="display:inline"><input type="hidden" name="rid" value="{{ d.rid }}"><button class="secondaire">Réimprimer l'étiquette</button></form>
        {% endif %}</li>
    {% endfor %}
    </ul>
  </section>
  {% endif %}
  {% if dernier_export %}
  <section class="carte export">
    {% if dernier_export.auto %}
    <h2>{{ dernier_export.auto }} étiquette(s) demandée(s) à Coliship</h2>
    <p>Le Module Coliship crée les étiquettes et les imprime sur la VEVOR. Les numéros de colis arrivent tout seuls sur les commandes. Si rien ne sort, vérifie que le Module Coliship est lancé et connecté.</p>
    {% endif %}
    {% if dernier_export.douane %}
    <h2>{{ dernier_export.douane }} colis hors UE prêt(s) pour Claude</h2>
    <p>Claude saisit chaque colis dans Coliship avec sa déclaration de douane et l'ajoute au panier, puis tu cliques sur « Tout imprimer » dans le panier Coliship. Consignes : <a href="/exports/{{ dernier_export.fichier_douane }}">{{ dernier_export.fichier_douane }}</a>.</p>
    {% endif %}
  </section>
  {% endif %}
  <p id="bandeau-analyse" class="bandeau info" {% if not analyse_en_cours %}hidden{% endif %}>Analyse des adresses en cours par Claude. La page se mettra à jour toute seule.</p>

  {% if not commandes %}<p class="carte">Aucune commande à expédier sur Etsy pour le moment.</p>{% endif %}

  <form method="post" id="lot"><input type="hidden" name="ids" id="ids"></form>
  <div class="colonnes">
    {% for cle, titre in titres_colonnes %}
    {% set liste = colonnes[cle] %}
    <section class="colonne" data-etape="{{ cle }}">
      <div class="col-tete"><h2>{{ titre }}</h2><span class="col-nb">{{ liste|length }}</span></div>
      {% if cle == "verifier" and liste %}<p class="col-aide">L'IA a un doute ou une information manque : ouvre la fiche, corrige, la commande passe à l'étape suivante.</p>{% endif %}
      {% for c in liste %}{% include "_carte.html" %}{% endfor %}
      {% if cle == "preparer" and liste %}
        <button form="lot" formaction="/tout/traiter" class="principal col-action" data-colonne="preparer">Tout traiter ({{ liste|length }})</button>
        <p class="col-aide">Proformas manquantes, étiquettes Coliship, puis Claude remplit Delivengo, Colissimo Pro et Coliship hors UE jusqu'aux paniers. Coche des cartes pour n'en traiter qu'une partie.</p>
      {% elif cle == "en_cours" and lots_chrome %}
        <form method="post" action="/claude/main"><button class="secondaire col-action">Relancer Claude</button></form>
      {% elif cle == "suivi" and liste|selectattr("suivi_envoye_le", "none")|list %}
        <button form="lot" formaction="/etsy/suivi" class="etsy col-action" data-colonne="suivi" id="lot-etsy">Envoyer le suivi sur Etsy ({{ liste|selectattr("suivi_envoye_le", "none")|list|length }})</button>
      {% endif %}
    </section>
    {% endfor %}
  </div>

  {% for c in commandes %}{% include "_panneau.html" %}{% endfor %}
  <div class="voile" id="voile" hidden></div>

  {% if colonnes.ignoree %}
  <details class="carte"><summary>{{ colonnes.ignoree|length }} commande(s) ignorée(s)</summary>
    <ul>{% for c in colonnes.ignoree %}<li><button type="button" class="lien" data-ouvrir="{{ c.etsy_receipt_id }}">n° {{ c.etsy_receipt_id }}</button> · {{ c.nom or c.etsy_nom }} · {{ c.pays_iso }}</li>{% endfor %}</ul>
  </details>
  {% endif %}
  <details class="carte">
    <summary>Journal</summary>
    <table class="journal">
      {% for j in journal %}
      <tr><td>{{ j.quand|replace("T", " ") }}</td><td>{{ j.action }}</td><td>{% if j.etsy_receipt_id %}n° {{ j.etsy_receipt_id }} · {% endif %}{{ j.detail }}</td></tr>
      {% endfor %}
    </table>
    <p class="discret">Données locales : {{ dossier }}</p>
  </details>

  <dialog id="envoi-etsy">
  <h2>Envoyer le suivi sur Etsy</h2>
  <p id="envoi-resume"></p>
  <label>Date d'envoi (jour où tu déposes les colis)
    <select id="envoi-jours"></select></label>
  <label id="bloc-note-fr">Message aux acheteurs en France (<span id="nb-note-fr"></span>)
    <textarea id="envoi-note-fr" rows="7" maxlength="2000" data-defaut="{{ note_fr }}"></textarea></label>
  <label id="bloc-note-en">Message aux acheteurs des autres pays (<span id="nb-note-en"></span>)
    <textarea id="envoi-note-en" rows="7" maxlength="2000" data-defaut="{{ note_en }}"></textarea></label>
  <p class="discret">Chaque commande reçoit le message de sa langue. Une case vidée n'envoie aucun message. Une modification est gardée pour la prochaine fois. <a href="#" id="note-defaut">Remettre les textes d'origine</a></p>
  <p class="discret">Etsy marque les commandes comme expédiées et prévient les acheteurs tout de suite, avec cette date. Elles quittent la liste à la prochaine actualisation.</p>
  <div class="actions-fenetre">
    <button type="button" class="secondaire" id="envoi-annuler">Annuler</button>
    <button type="button" class="etsy" id="envoi-valider">Envoyer</button>
  </div>
  </dialog>
<script>
  // ----- suivi de l'analyse en arriere-plan : recharge quand elle a avance, sauf panneau ouvert -----
  let version = {{ version }};
  const panneauOuvert = () => document.querySelector(".panneau:not([hidden])");
  async function suivre() {
    try {
      const e = await (await fetch("/etat")).json();
      const b = document.getElementById("bandeau-analyse");
      if (e.version !== version) {
        if (!panneauOuvert()) { location.reload(); return; }
        b.hidden = false; b.textContent = "L'analyse a avancé : la page se mettra à jour quand tu fermeras la fiche.";
      } else { b.hidden = !e.analyse_en_cours; }
    } catch (err) {}
    setTimeout(suivre, 3000);
  }
  setTimeout(suivre, 2000);

  // ----- fiche laterale : ouvrir, fermer, precedente / suivante, Echap, adresse #c<rid> -----
  const panneaux = [...document.querySelectorAll(".panneau")];
  const ordre = [...document.querySelectorAll(".carte-cmd")].map(c => c.dataset.rid);
  const voile = document.getElementById("voile");
  let aRecharger = false;
  function ouvrir(rid) {
    panneaux.forEach(p => { p.hidden = p.dataset.rid !== String(rid); });
    const p = document.getElementById("p" + rid);
    if (!p) return;
    voile.hidden = false;
    history.replaceState(null, "", "#c" + rid);
    p.querySelector(".pn-fermer").focus();
  }
  function fermer() {
    panneaux.forEach(p => { p.hidden = true; });
    voile.hidden = true;
    history.replaceState(null, "", location.pathname);
    if (aRecharger) location.reload();
  }
  function voisin(rid, pas) {
    const i = ordre.indexOf(String(rid));
    if (i < 0 || !ordre.length) return;
    ouvrir(ordre[(i + pas + ordre.length) % ordre.length]);
  }
  document.querySelectorAll("[data-ouvrir]").forEach(b => b.addEventListener("click", ev => { ev.stopPropagation(); ouvrir(b.dataset.ouvrir); }));
  document.querySelectorAll(".carte-cmd").forEach(c => c.addEventListener("click", ev => {
    if (ev.target.closest("input, a, button")) return;
    ouvrir(c.dataset.rid);
  }));
  panneaux.forEach(p => {
    p.querySelector("[data-fermer]").addEventListener("click", fermer);
    p.querySelector("[data-precedent]").addEventListener("click", () => voisin(p.dataset.rid, -1));
    p.querySelector("[data-suivant]").addEventListener("click", () => voisin(p.dataset.rid, 1));
  });
  voile.addEventListener("click", fermer);
  document.addEventListener("keydown", ev => { if (ev.key === "Escape" && panneauOuvert() && !document.getElementById("envoi-etsy").open) fermer(); });
  if (location.hash.startsWith("#c")) ouvrir(location.hash.slice(2));

  // ----- enregistrement automatique : chaque champ quitte part tout seul -----
  document.querySelectorAll("form.fiche").forEach(f => {
    const etat = f.querySelector(".pn-etat");
    f.addEventListener("change", async ev => {
      const champ = ev.target;
      if (!champ.name || champ.readOnly) return;
      const corps = new URLSearchParams();
      if (champ.name === "n_suivi") {
        corps.set("n_suivi", champ.value);
      } else {
        for (const [k, v] of new FormData(f)) if (k !== "n_suivi" && k !== "action") corps.append(k, v);
      }
      etat.textContent = "Enregistrement…";
      try {
        const r = await fetch(f.dataset.auto, { method: "POST", body: corps });
        const d = await r.json();
        if (d.ok) {
          etat.textContent = "Enregistré.";
          const carte = document.getElementById("c" + f.closest(".panneau").dataset.rid);
          if (carte && !carte.classList.contains("e-" + d.etape)) aRecharger = true;  // change de colonne a la fermeture
        } else { etat.textContent = d.erreur; }
      } catch (err) { etat.textContent = "Non enregistré : l'outil ne répond pas."; }
    });
  });

  // ----- actions de colonne : cartes cochees de la colonne, ou toutes -----
  const lot = document.getElementById("lot");
  document.querySelectorAll(".col-action[data-colonne]").forEach(b => b.addEventListener("click", ev => {
    const col = document.querySelector(`.colonne[data-etape="${b.dataset.colonne}"]`);
    let cartes = [...col.querySelectorAll(".carte-cmd")].filter(c => !c.classList.contains("expediee"));
    const cochees = cartes.filter(c => c.querySelector(".coche")?.checked);
    if (cochees.length) cartes = cochees;
    document.getElementById("ids").value = cartes.map(c => c.dataset.rid).join(" ");
    if (b.dataset.colonne === "suivi" && !lot.dataset.envoiOk) {
      ev.preventDefault();
      demanderEnvoi(cartes.filter(c => c.dataset.etsy === "1"), lot, b);
    }
  }));
  document.querySelectorAll(".coche").forEach(c => c.addEventListener("change", () => {
    c.closest(".carte-cmd").classList.toggle("cochee", c.checked);
    const col = c.closest(".colonne"), b = col.querySelector(".col-action[data-colonne]");
    if (!b) return;
    const n = col.querySelectorAll(".coche:checked").length, tous = col.querySelectorAll(".carte-cmd:not(.expediee)").length;
    b.textContent = b.textContent.replace(/\(\d+\)$/, "(" + (n || tous) + ")");
  }));

  // ----- fenetre « Envoyer le suivi sur Etsy » (inchangee) -----
  const fenetre = document.getElementById("envoi-etsy");
  let envoiEnCours = null;
  function demanderEnvoi(cartesVisees, formulaire, bouton) {
    const colissimo = cartesVisees.filter(c => c.dataset.service !== "delivengo").length;
    const poste = cartesVisees.length - colissimo;
    document.getElementById("envoi-resume").textContent =
      cartesVisees.length + " commande(s) : " +
      [colissimo ? colissimo + " en « Colissimo »" : "", poste ? poste + " en « La Poste »" : ""].filter(Boolean).join(", ") + ".";
    const choix = document.getElementById("envoi-jours");
    choix.textContent = "";
    const noms = ["Aujourd'hui", "Demain", "Après-demain"];
    for (let j = 0; j < 3; j++) {
      const d = new Date(); d.setDate(d.getDate() + j);
      const o = document.createElement("option");
      o.value = j;
      o.textContent = noms[j] + ", " + d.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" });
      choix.appendChild(o);
    }
    const nbFr = cartesVisees.filter(c => c.dataset.pays === "FR").length;
    for (const [l, n] of [["fr", nbFr], ["en", cartesVisees.length - nbFr]]) {
      const zone = document.getElementById("envoi-note-" + l), garde = localStorage.getItem("noteAcheteur-" + l);
      zone.value = garde === null ? zone.dataset.defaut : garde;
      document.getElementById("nb-note-" + l).textContent = n + " commande(s)";
      document.getElementById("bloc-note-" + l).style.display = n ? "" : "none";
    }
    envoiEnCours = { formulaire, bouton };
    fenetre.showModal();
  }
  document.getElementById("envoi-annuler").addEventListener("click", () => fenetre.close());
  document.getElementById("note-defaut").addEventListener("click", ev => {
    ev.preventDefault();
    for (const l of ["fr", "en"]) { const z = document.getElementById("envoi-note-" + l); z.value = z.dataset.defaut; }
  });
  document.getElementById("envoi-valider").addEventListener("click", () => {
    const { formulaire, bouton } = envoiEnCours;
    let champ = formulaire.querySelector("input[name=jours]");
    if (!champ) { champ = document.createElement("input"); champ.type = "hidden"; champ.name = "jours"; formulaire.appendChild(champ); }
    champ.value = document.getElementById("envoi-jours").value;
    for (const l of ["fr", "en"]) {
      const zone = document.getElementById("envoi-note-" + l);
      let note = formulaire.querySelector("input[name=note_" + l + "]");
      if (!note) { note = document.createElement("input"); note.type = "hidden"; note.name = "note_" + l; formulaire.appendChild(note); }
      note.value = zone.value.trim();
      if (note.value === zone.dataset.defaut.trim()) localStorage.removeItem("noteAcheteur-" + l);
      else localStorage.setItem("noteAcheteur-" + l, note.value);
    }
    formulaire.dataset.envoiOk = "1";
    fenetre.close();
    formulaire.requestSubmit(bouton);
  });
  document.querySelectorAll("button[data-envoi-etsy]").forEach(b => b.addEventListener("click", ev => {
    if (b.form.dataset.envoiOk) return;
    ev.preventDefault();
    demanderEnvoi([document.getElementById("c" + b.closest(".panneau").dataset.rid)], b.form, b);
  }));
</script>
```

- [ ] **Étape 6 : ajouter les styles à la fin de `app/static/style.css`**

```css
/* ---------- Refonte Commandes (8 décembre 2026) : colonnes, cartes, fiche latérale ---------- */
.barre-cmd { display:flex; flex-wrap:wrap; align-items:center; gap:12px; margin:0 0 14px; color:#5C5F66; }
.barre-cmd strong { color:var(--texte); }
.colonnes { display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:16px; align-items:start; }
@media (max-width: 1100px) { .colonnes { grid-template-columns:repeat(2, minmax(0, 1fr)); } }
.colonne { background:#ECEEF2; border-radius:12px; padding:14px; display:flex; flex-direction:column; gap:10px; }
.colonne[data-etape="verifier"] { background:#FBEFE6; }
.colonne[data-etape="suivi"] { background:#E7F2EA; }
.col-tete { display:flex; align-items:baseline; gap:8px; }
.col-tete h2 { margin:0; font-size:15px; }
.col-nb { font-weight:600; color:#3A4256; }
.col-aide { margin:0; font-size:12px; color:#5C5F66; }
.col-action { width:100%; min-height:44px; }
.carte-cmd { background:#fff; border-radius:10px; padding:12px; display:flex; flex-direction:column; gap:6px; cursor:pointer; border:1px solid transparent; }
.carte-cmd:hover { border-color:#C9CDD6; }
.carte-cmd.cochee { border-color:#1F4FBF; }
.carte-cmd.expediee { opacity:.6; }
.cc-tete { display:flex; align-items:center; gap:8px; }
.cc-nom { background:none; border:0; padding:0; font:inherit; font-weight:600; text-align:left; cursor:pointer; flex:1; color:var(--texte); }
.cc-pays { font-weight:600; color:#5C5F66; }
.cc-ligne, .cc-info { margin:0; font-size:13px; color:#5C5F66; }
.cc-photos { display:flex; gap:8px; flex-wrap:wrap; }
.cc-photos .mini { position:relative; width:40px; height:40px; }
.cc-photos img { width:40px; height:40px; object-fit:cover; border-radius:6px; }
.cc-photos b, .pn-articles b { position:absolute; top:-6px; right:-6px; min-width:20px; height:20px; border-radius:10px; background:#1C1D1F; color:#fff; font-size:12px; display:flex; align-items:center; justify-content:center; border:2px solid #fff; }
.cc-photos b.plusieurs, .pn-articles b.plusieurs { background:#C2410C; }
.cc-alerte { margin:0; font-size:13px; color:#8A3B12; font-weight:500; }
.cc-rappel { margin:0; font-size:13px; font-weight:500; color:#1F4FBF; }
.cc-rappel.r-boite { color:#6B4E00; }
.cc-suivi { margin:0; }
.cc-ok { margin:0; font-size:13px; color:#1D5B33; font-weight:600; }
button.principal { background:#1F4FBF; color:#fff; border:0; font-weight:600; }
button.lien { background:none; border:0; padding:0; color:#1F4FBF; text-decoration:underline; cursor:pointer; font:inherit; }
.voile { position:fixed; inset:0; background:rgba(20,20,22,.38); z-index:40; }
.panneau { position:fixed; top:0; right:0; bottom:0; width:min(580px, 100vw); background:#fff; box-shadow:-12px 0 32px rgba(0,0,0,.18); z-index:50; }
.panneau form.fiche { height:100%; display:flex; flex-direction:column; margin:0; padding:0; border:0; }
.pn-tete { padding:16px 20px 12px; border-bottom:1px solid #EDECE7; display:flex; align-items:flex-start; gap:8px; }
.pn-titre { flex:1; display:flex; flex-direction:column; gap:4px; }
.pn-titre h2 { margin:0; font-size:21px; }
.pn-etape { align-self:flex-start; font-size:12px; font-weight:600; background:#ECEEF2; color:#3A4256; border-radius:12px; padding:3px 10px; }
.pn-etape.e-verifier { background:#FBEFE6; color:#8A3B12; }
.pn-etape.e-suivi, .pn-etape.e-expediee { background:#E7F2EA; color:#1D5B33; }
.pn-btn { width:40px; height:40px; border-radius:8px; border:1px solid #DCDCD6; background:#fff; font-size:18px; }
.pn-fermer { border:0; background:#F1F0EC; }
.pn-corps { flex:1; overflow:auto; padding:16px 20px; display:flex; flex-direction:column; gap:16px; }
.pn-corps h3 { margin:0 0 8px; font-size:12px; color:#5C5F66; letter-spacing:.04em; text-transform:uppercase; }
.pn-corps fieldset { border:0; padding:0; margin:0; }
.pn-alerte { background:#FBEFE6; border-radius:8px; padding:10px 12px; color:#8A3B12; font-size:13px; }
.pn-alerte ul { margin:4px 0 0; padding-left:18px; }
.pn-cadeau { background:#EEF3FD; border-radius:8px; padding:10px 12px; font-size:13px; color:#1F3F8F; }
.pn-boite { background:#FFF4D6; border-radius:8px; padding:10px 12px; font-size:13px; color:#6B4E00; }
.pn-articles { display:flex; flex-wrap:wrap; gap:16px; }
.pn-articles figure { position:relative; margin:0; width:96px; font-size:12px; }
.pn-articles img, .pn-articles .manquante { width:96px; height:96px; object-fit:cover; border-radius:10px; display:flex; align-items:center; justify-content:center; background:#E9E7E1; }
.pn-articles b { top:-8px; right:-8px; min-width:28px; height:28px; border-radius:14px; font-size:14px; }
.pn-message { margin:0; font-size:13px; background:#F6F6F3; border-radius:8px; padding:10px 12px; }
.pn-grille { display:grid; grid-template-columns:repeat(2, minmax(0, 1fr)); gap:8px; }
.pn-grille.trois { grid-template-columns:repeat(3, minmax(0, 1fr)); }
.pn-grille label { display:flex; flex-direction:column; gap:3px; font-size:12px; color:#5C5F66; }
.pn-grille label.large { grid-column:span 2; }
.pn-grille label.case { flex-direction:row; align-items:center; gap:6px; }
.pn-grille input, .pn-grille select, .pn-suivi { height:38px; border:1px solid #DCDCD6; border-radius:8px; padding:0 10px; font:inherit; color:var(--texte); width:100%; box-sizing:border-box; }
.pn-ligne { margin:8px 0 0; font-size:13px; }
.pn-pied { padding:12px 20px; border-top:1px solid #EDECE7; display:flex; flex-wrap:wrap; gap:8px; align-items:center; }
.pn-pied button { min-height:44px; padding:0 14px; border-radius:8px; }
```

- [ ] **Étape 7 : lancer les tests**

Commandes :
```powershell
& $py tests\test_refonte.py
& $py tests\test_etiquettes.py
```
Attendu : `TOUT OK` pour les deux. Si `test_etiquettes.py` échoue au rendu de `accueil.html` (cas 8, variables de contexte manquantes), ajouter dans son appel `render(...)` : `colonnes={"verifier": [], "preparer": [], "en_cours": [], "suivi": [], "ignoree": []}, titres_colonnes=[], nb_cubes=0`.

- [ ] **Étape 8 : commit**

```bash
git add app/main.py app/templates/accueil.html app/templates/_carte.html app/templates/_panneau.html app/static/style.css tests/test_refonte.py tests/test_etiquettes.py
git commit -m "Refonte Commandes : colonnes par étape et fiche latérale qui s'enregistre toute seule"
```

---

### Tâche 5 : adapter `test_expeditions.py` à la nouvelle page

**Fichiers :**
- Modifier : `tests/test_expeditions.py`

- [ ] **Étape 1 : lancer le test pour voir ce qui casse**

Commande (avec `openpyxl` en `PYTHONPATH`, voir l'en-tête) : `& $py tests\test_expeditions.py`

Attendu : échec à la ligne 157, qui cherche « étiquette créée » (pastille supprimée).

- [ ] **Étape 2 : remplacer les vérifications liées à l'ancienne page**

Ligne 157, remplacer `and "étiquette créée" in t` par `and 'class="carte-cmd e-suivi' in t`.

Ligne 191, garder `'data-etsy="1"' in t` ; remplacer `"Envoyer le suivi sur Etsy" in t` : le texte existe toujours (bouton de colonne et bouton de fiche), ne rien changer si le test passe.

Relancer après chaque correction. Pour toute autre ligne qui échoue, la cause attendue est un texte de l'ancienne page : chercher le texte dans `archives/avant-refonte-commandes-2026-12-08/accueil.html`, puis soit le texte existe dans la nouvelle page sous une autre forme (adapter le test au nouveau texte), soit il a été retiré volontairement (bouton « Enregistrer », pastilles, barre de cochage) et la vérification se retire. Ne jamais affaiblir une vérification qui porte sur une donnée (numéro de colis, numéro de proforma, statut en base).

- [ ] **Étape 3 : lancer tous les tests**

```powershell
foreach ($t in "test_etapes","test_refonte","test_expeditions","test_http","test_gestion","test_etiquettes","test_emails","test_facture_pdf","test_fiscal","test_mention","test_photos") { & $py "tests\$t.py" 2>&1 | Select-Object -Last 1; "$t : code $LASTEXITCODE" }
```
Attendu : code 0 partout (`test_gestion.py` : relancer une fois s'il échoue sur le tri des messages, course connue).

- [ ] **Étape 4 : commit**

```bash
git add tests/test_expeditions.py
git commit -m "Tests : vérifications de la page Commandes adaptées aux colonnes"
```

---

### Tâche 6 : mode préparation (`/preparation`)

**Fichiers :**
- Modifier : `app/main.py` (nouvelle route, après `accueil`)
- Créer : `app/templates/preparation.html`
- Modifier : `app/static/style.css` (ajout à la fin)
- Modifier : `tests/test_refonte.py` (ajout à la fin)

- [ ] **Étape 1 : écrire le test qui échoue**

Ajouter à la fin de `tests/test_refonte.py`, en remplaçant la dernière ligne `print("TOUT OK")` :

```python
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
print("7 ok : mode préparation")
print("TOUT OK")
```

- [ ] **Étape 2 : lancer le test pour vérifier qu'il échoue**

Commande : `& $py tests\test_refonte.py`
Attendu : échec au cas 7 (`/preparation` en 404).

- [ ] **Étape 3 : écrire la route**

Dans `app/main.py`, juste après la fonction `accueil` :

```python
@app.get("/preparation", response_class=HTMLResponse)
def preparation(request: Request):
    """Mode preparation : ce qu'il faut sortir du stock, puis un colis a la fois."""
    if not E.base:
        return RedirectResponse(URL_COMMANDES, status_code=303)
    fiches = [vue.effective(c) for c in E.base.commandes_a_expedier()]
    colis = etapes.a_preparer(fiches)
    for f in colis:
        f["etape"] = etapes.etape(f)
        f["rappels"] = etapes.rappels(f)
        f["fin_suivi"] = etapes.fin_suivi(f.get("n_suivi"))
        f["raisons"] = etapes.raisons(f) if f["etape"] == "verifier" else []
    compte = {g: sum(1 for f in colis for r in f["rappels"] if r["genre"] == g) for g in ("cadeau", "boite", "proforma")}
    return gabarits.TemplateResponse(request, "preparation.html", {
        "colis": colis, "stock": etapes.stock(colis), "total": etapes.total_cubes(colis),
        "compte": compte, "nb_verifier": sum(1 for f in colis if f["etape"] == "verifier")})
```

- [ ] **Étape 4 : créer `app/templates/preparation.html`**

```html
<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<title>Préparation des colis · Mindly Lab</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="/static/style.css?v={{ v }}">
</head>
<body class="prepa">
<div class="pr-haut">
  <span class="pr-titre" id="pr-titre">Avant les colis : sortir le stock</span>
  <div class="pr-barre"><div id="pr-avance"></div></div>
  <a class="bouton secondaire" href="/commandes">Quitter</a>
</div>

<main class="pr-ecrans">
  <section class="ecran" data-ecran="stock">
    <div class="pr-boite">
      <h1>{{ total }} cubes à sortir <span class="discret">pour {{ colis|length }} colis{% if nb_verifier %}, dont {{ nb_verifier }} en attente d'adresse{% endif %}</span></h1>
      <div class="pr-stock">
        {% for s in stock %}
        <label class="pr-modele">
          <span class="pr-photo">{% if s.photo %}<img src="/photo/{{ s.photo }}" alt="">{% endif %}<b class="pastille-qte{{ ' plusieurs' if s.quantite > 1 }}">×{{ s.quantite }}</b></span>
          <span class="pr-libelle">{{ s.libelle }}</span>
          <span class="pr-sorti"><input type="checkbox" data-sorti="{{ s.libelle }}"> sorti</span>
        </label>
        {% endfor %}
      </div>
      <div class="pr-rappels">
        {% if compte.cadeau %}<span class="r-cadeau">{{ compte.cadeau }} carte{{ "s" if compte.cadeau > 1 }} cadeau à imprimer</span>{% endif %}
        {% if compte.boite %}<span class="r-boite">{{ compte.boite }} boîte{{ "s" if compte.boite > 1 }} à annoter</span>{% endif %}
        {% if compte.proforma %}<span class="r-proforma">{{ compte.proforma }} proforma{{ "s" if compte.proforma > 1 }} à glisser dans un colis</span>{% endif %}
      </div>
    </div>
  </section>

  {% for c in colis %}
  <section class="ecran" data-ecran="c{{ c.etsy_receipt_id }}" hidden>
    <div class="pr-boite pr-colis">
      <div class="pr-gauche">
        <div class="pr-photos">
          {% for a in c.articles %}
          <figure>
            <span class="pr-photo grande">{% if a.photo_presente %}<img src="/photo/{{ a.photo }}" alt="">{% endif %}<b class="pastille-qte{{ ' plusieurs' if a.quantite > 1 }}">×{{ a.quantite }}</b></span>
            <figcaption>{{ a.libelle_prepa }}</figcaption>
          </figure>
          {% endfor %}
        </div>
        <p class="pr-total">{{ c.nb_cubes }} cube{{ "s" if c.nb_cubes > 1 }} dans ce colis</p>
        {% for r in c.rappels %}<p class="pr-rappel r-{{ r.genre }}">{{ r.texte }}</p>{% endfor %}
      </div>
      <div class="pr-droite">
        <span class="pr-etiq-titre">ADRESSE DE LIVRAISON</span>
        <p class="pr-adresse"><strong>{{ c.prenom }} {{ c.nom }}</strong>{% if c.societe %}<br>{{ c.societe }}{% endif %}<br>{{ c.numero_voie }}{% if c.batiment %}<br>{{ c.batiment }}{% endif %}{% if c.complement %}<br>{{ c.complement }}{% endif %}<br><strong>{{ c.code_postal }} {{ c.commune }}</strong><br>{{ c.pays_iso }}</p>
        {% if c.fin_suivi %}
        <div class="pr-etiquette">
          <span>Étiquette à coller : {{ c.service_libelle }}, finit par</span>
          <strong class="mono">{{ c.fin_suivi }}</strong>
          {% if c.service == "coliship" and etiquette_conservee(c.n_suivi) %}
          <form method="post" action="/etiquette/{{ c.n_suivi }}/reimprimer"><input type="hidden" name="rid" value="{{ c.etsy_receipt_id }}"><button class="lien">Réimprimer cette étiquette</button></form>
          {% endif %}
        </div>
        {% elif c.etape == "verifier" %}
        <div class="pr-etiquette attente"><span>Pas encore d'étiquette : {{ c.raisons[0] if c.raisons else "fiche à vérifier" }}</span>
          <a href="/commandes#c{{ c.etsy_receipt_id }}">Ouvrir la fiche</a></div>
        {% else %}
        <div class="pr-etiquette attente"><span>Pas encore d'étiquette : elle arrivera avec « Tout traiter ».</span></div>
        {% endif %}
      </div>
    </div>
  </section>
  {% endfor %}
</main>

<div class="pr-bas">
  <button type="button" class="secondaire pr-nav" id="pr-precedent">‹ Précédent</button>
  <div class="pr-pastilles" id="pr-pastilles">
    {% for c in colis %}<span data-pastille="c{{ c.etsy_receipt_id }}" class="{{ 'attente' if c.etape == 'verifier' }}"></span>{% endfor %}
  </div>
  <span class="discret">Espace = emballé</span>
  <button type="button" class="pr-nav principal" id="pr-suivant">C'est sorti, premier colis ›</button>
</div>

<script>
  // Un ecran a la fois. « Emballe » est garde dans le navigateur pour la journee.
  const ecrans = [...document.querySelectorAll(".ecran")];
  const cle = "emballes-" + new Date().toISOString().slice(0, 10);
  const emballes = new Set(JSON.parse(localStorage.getItem(cle) || "[]"));
  let i = 0;
  function afficher(n) {
    i = Math.max(0, Math.min(ecrans.length - 1, n));
    ecrans.forEach((e, k) => { e.hidden = k !== i; });
    const nb = ecrans.length - 1;
    document.getElementById("pr-titre").textContent = i === 0 ? "Avant les colis : sortir le stock" : "Colis " + i + " sur " + nb;
    document.getElementById("pr-avance").style.width = (nb ? (emballes.size / nb) * 100 : 0) + "%";
    document.getElementById("pr-precedent").disabled = i === 0;
    const suivant = document.getElementById("pr-suivant");
    suivant.textContent = i === 0 ? "C'est sorti, premier colis ›" : (i === nb ? "Emballé, terminer" : "Emballé, colis suivant ›");
    document.querySelectorAll("[data-pastille]").forEach(p => {
      p.classList.toggle("fait", emballes.has(p.dataset.pastille));
      p.classList.toggle("ici", p.dataset.pastille === ecrans[i].dataset.ecran);
    });
  }
  function avancer() {
    if (i > 0) { emballes.add(ecrans[i].dataset.ecran); localStorage.setItem(cle, JSON.stringify([...emballes])); }
    if (i === ecrans.length - 1) { location.href = "/commandes"; return; }
    afficher(i + 1);
  }
  document.getElementById("pr-suivant").addEventListener("click", avancer);
  document.getElementById("pr-precedent").addEventListener("click", () => afficher(i - 1));
  document.querySelectorAll("[data-pastille]").forEach((p, k) => p.addEventListener("click", () => afficher(k + 1)));
  document.addEventListener("keydown", ev => {
    if (ev.target.closest("input, textarea, select")) return;
    if (ev.key === " ") { ev.preventDefault(); avancer(); }
    else if (ev.key === "ArrowRight") afficher(i + 1);
    else if (ev.key === "ArrowLeft") afficher(i - 1);
  });
  afficher(0);
</script>
</body>
</html>
```

- [ ] **Étape 5 : ajouter les styles du mode préparation à la fin de `app/static/style.css`**

```css
/* ---------- Mode préparation ---------- */
body.prepa { margin:0; background:#F6F6F3; min-height:100vh; display:flex; flex-direction:column; gap:20px; padding:24px 40px; box-sizing:border-box; }
.pr-haut, .pr-bas { display:flex; align-items:center; gap:16px; }
.pr-titre { font-weight:700; font-size:18px; }
.pr-barre { flex:1; height:10px; border-radius:5px; background:#E4E3DE; overflow:hidden; }
.pr-barre div { height:100%; background:#1D5B33; width:0; }
.pr-ecrans { flex:1; display:flex; }
.ecran { flex:1; display:flex; }
.pr-boite { flex:1; background:#fff; border:1px solid #E4E3DE; border-radius:20px; padding:36px 40px; display:flex; flex-direction:column; gap:28px; }
.pr-boite h1 { margin:0; font-size:30px; }
.pr-boite h1 .discret { font-size:17px; font-weight:400; }
.pr-stock { display:grid; grid-template-columns:repeat(auto-fill, minmax(260px, 1fr)); gap:36px; }
.pr-modele { display:flex; flex-direction:column; align-items:center; gap:12px; cursor:pointer; }
.pr-photo { position:relative; width:220px; height:220px; border-radius:18px; background:#E9E7E1; display:block; }
.pr-photo img { width:100%; height:100%; object-fit:cover; border-radius:18px; }
.pastille-qte { position:absolute; top:-16px; right:-16px; min-width:68px; height:68px; border-radius:34px; background:#1C1D1F; color:#fff; font-weight:800; font-size:32px; display:flex; align-items:center; justify-content:center; border:4px solid #fff; }
.pastille-qte.plusieurs { background:#C2410C; }
.pr-libelle { font-size:19px; font-weight:600; text-align:center; }
.pr-sorti { display:flex; align-items:center; gap:10px; font-size:16px; color:#5C5F66; }
.pr-sorti input { width:26px; height:26px; }
.pr-rappels { display:flex; flex-wrap:wrap; gap:12px; font-size:16px; }
.pr-rappels span, .pr-rappel { border-radius:10px; padding:10px 14px; font-weight:600; margin:0; }
.r-cadeau { background:#EEF3FD; color:#1F3F8F; }
.r-boite { background:#FFF4D6; color:#6B4E00; }
.r-proforma { background:#F1F0EC; color:#3A4256; }
.pr-colis { flex-direction:row; flex-wrap:wrap; gap:40px; }
.pr-gauche, .pr-droite { flex:1 1 420px; display:flex; flex-direction:column; gap:20px; }
.pr-photos { display:flex; flex-wrap:wrap; gap:28px; }
.pr-photos figure { margin:0; display:flex; flex-direction:column; align-items:center; gap:10px; font-size:16px; }
.pr-total { margin:0; font-size:22px; font-weight:700; }
.pr-rappel { font-size:19px; }
.pr-etiq-titre { font-size:14px; font-weight:600; color:#5C5F66; letter-spacing:.05em; }
.pr-adresse { margin:0; font-size:30px; line-height:1.3; }
.pr-etiquette { border:2px dashed #C9CDD6; border-radius:14px; padding:16px 20px; display:flex; flex-direction:column; gap:6px; font-size:14px; color:#5C5F66; }
.pr-etiquette strong { font-size:44px; color:var(--texte); letter-spacing:.04em; }
.pr-etiquette.attente { border-color:#E8B595; background:#FFF8F3; color:#8A3B12; font-size:16px; font-weight:600; }
.pr-pastilles { flex:1; display:flex; gap:8px; justify-content:center; flex-wrap:wrap; }
.pr-pastilles span { width:40px; height:40px; border-radius:8px; background:#E4E3DE; cursor:pointer; }
.pr-pastilles span.fait { background:#9CC9A9; }
.pr-pastilles span.ici { background:#1C1D1F; }
.pr-pastilles span.attente { background:#FBEFE6; border:2px dashed #E8B595; box-sizing:border-box; }
.pr-nav { min-height:60px; padding:0 26px; border-radius:12px; font-size:17px; }
.pr-nav.principal { background:#1D5B33; color:#fff; border:0; font-weight:700; }
```

- [ ] **Étape 6 : lancer le test pour vérifier qu'il passe**

Commande : `& $py tests\test_refonte.py`
Attendu : `TOUT OK`.

- [ ] **Étape 7 : commit**

```bash
git add app/main.py app/templates/preparation.html app/static/style.css tests/test_refonte.py
git commit -m "Refonte Commandes : mode préparation (stock, puis un colis à la fois)"
```

---

### Tâche 7 : vérification dans le vrai navigateur, puis `CLAUDE.md`

**Fichiers :**
- Modifier : `CLAUDE.md`

- [ ] **Étape 1 : redémarrer l'outil**

Ouvrir http://localhost:8764/redemarrer et attendre une dizaine de secondes. Ne cliquer sur aucun bouton qui agit sur les vraies commandes (« Tout traiter », « Envoyer le suivi sur Etsy », boutons d'étiquette) : c'est Mehdi qui les essaie.

- [ ] **Étape 2 : liste à faire vérifier par Mehdi**

À lui transmettre tel quel :
1. Les commandes sont réparties dans les quatre colonnes, les plus récentes en haut.
2. Un clic sur une carte ouvre la fiche à droite ; ×, Échap et le clic sur le fond la ferment ; ‹ › passent à la commande voisine.
3. Corriger un champ puis cliquer ailleurs : « Enregistré. » s'affiche ; après fermeture, la commande a changé de colonne si besoin.
4. « Mode préparation » : la page stock, puis un colis à la fois, les 4 chiffres correspondent aux étiquettes imprimées.

- [ ] **Étape 3 : mettre à jour `CLAUDE.md`**

Dans le tableau d'architecture, ajouter la ligne :

```markdown
| `app/etapes.py` | Étape de chaque commande (colonnes de la page Commandes), rappels, stock à sortir, ordre de préparation |
```

Dans « État », ajouter une section :

```markdown
### Refonte de la page Commandes (fait le JJ décembre 2026 : mettre la date du jour, à vérifier en réel par Mehdi)

Maquettes retenues : https://claude.ai/artifact/VAbjnzL6j2DhCEByRvFqBH. Quatre colonnes par étape (`etapes.py`), fiche en panneau latéral (`_panneau.html`) enregistrée champ par champ par `POST /commande/{rid}/auto`, mode préparation `/preparation` (stock, puis un colis à la fois, « emballé » gardé dans le navigateur pour la journée). Ancien gabarit : `archives/avant-refonte-commandes-2026-12-08/accueil.html`.
```

- [ ] **Étape 4 : commit**

```bash
git add CLAUDE.md
git commit -m "CLAUDE.md : refonte de la page Commandes"
```

---

## Hors périmètre (à ne pas faire dans ce plan)

- Filtres par pays ou service et tri : la barre de cochage disparaît, l'ordre est fixe (plus récentes en haut de chaque colonne). À rediscuter avec Mehdi s'il en a besoin à l'usage.
- Enregistrer « emballé » dans la base : le navigateur suffit pour une séance de préparation.
- Les pages Historique, Messages, Produits, Factures : inchangées.
