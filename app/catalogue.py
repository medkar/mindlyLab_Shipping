"""Fiches produits : lecture des annonces Etsy, modifications dans l'outil, publication.

Principe : Etsy reste la reference. Chaque annonce lue est gardee telle quelle (colonne `brut`).
Ce que Mehdi change dans l'outil est enregistre a part, champ par champ (colonne `modifs`), sans
rien envoyer. Rien ne part sur Etsy avant son clic sur « Publier » (ou « Creer sur Etsy » pour une
fiche nouvelle). Une fiche nouvelle n'a pas encore de listing_id : tout est dans `modifs`.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS fiches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    listing_id INTEGER UNIQUE,   -- vide : fiche creee dans l'outil, pas encore sur Etsy
    brut TEXT,                   -- annonce lue sur Etsy (avec photos et variantes)
    modifs TEXT,                 -- champs changes dans l'outil, pas encore publies (JSON)
    erreur TEXT,                 -- derniere publication refusee
    cree_le TEXT, maj_le TEXT, lu_le TEXT
);
-- Photo montree dans les commandes pour chaque variante d'une annonce (choisie parmi ses photos Etsy)
CREATE TABLE IF NOT EXISTS photos_commandes (
    listing_id INTEGER, combinaison TEXT, image_id INTEGER, choisi_le TEXT,
    PRIMARY KEY (listing_id, combinaison)
);
"""

ETATS = {"active": "En ligne", "draft": "Brouillon Etsy", "inactive": "Désactivée", "sold_out": "Épuisée",
         "expired": "Expirée", "local": "Brouillon dans l'outil"}
QUI = {"i_did": "Moi-même", "someone_else": "Une autre personne", "collective": "Un membre de ma boutique"}
QUAND = ["made_to_order", "2020_2026", "2010_2019", "2007_2009", "before_2007"]
QUAND_LIBELLES = {"made_to_order": "Fabriqué à la commande", "2020_2026": "2020 à 2026", "2010_2019": "2010 à 2019",
                  "2007_2009": "2007 à 2009", "before_2007": "Avant 2007"}
UNITES_POIDS = ["g", "kg", "oz", "lb"]
UNITES_DIM = ["cm", "mm", "m", "in", "ft"]
TITRE_MAX, TAGS_MAX, TAG_MAX = 140, 13, 20
PHOTOS_MAX = 20
PHOTO_MAX_OCTETS = 20 * 1024 * 1024
# Caracteres admis par Etsy (specification : tags, materials)
_TAG_INTERDIT = re.compile(r"[^\w\s\-'™©®]", re.UNICODE)
_MATIERE_INTERDIT = re.compile(r"[^\w\s]", re.UNICODE)
# Champs envoyes tels quels a Etsy par updateListing / createDraftListing
CHAMPS_ETSY = {"titre": "title", "description": "description", "tags": "tags", "materiaux": "materials",
               "livraison": "shipping_profile_id", "retours": "return_policy_id", "section": "shop_section_id",
               "categorie": "taxonomy_id", "who_made": "who_made", "when_made": "when_made",
               "poids": "item_weight", "unite_poids": "item_weight_unit", "longueur": "item_length",
               "largeur": "item_width", "hauteur": "item_height", "unite_dim": "item_dimensions_unit"}
CHAMPS_ENTIERS = ("livraison", "retours", "section", "categorie", "preparation")
CHAMPS_DECIMAUX = ("poids", "longueur", "largeur", "hauteur")
CHAMPS_TEXTE = ("titre", "description", "who_made", "when_made", "unite_poids", "unite_dim")
CHAMPS_LISTES = ("tags", "materiaux")
# Proprietes de variation personnalisees d'Etsy (premiere, seconde)
PROPRIETES_PERSO = (513, 514)


def _maintenant() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def _argent(m) -> float | None:
    if not isinstance(m, dict) or m.get("amount") is None:
        return None
    return round(m["amount"] / (m.get("divisor") or 100), 2)


def prix_texte(x: float | None) -> str:
    return "" if x is None else f"{x:.2f}".replace(".", ",") + " €"


# ---------- lecture d'une annonce Etsy ----------
def depuis_etsy(brut: dict | None) -> dict:
    """Champs de la fiche tels qu'ils sont sur Etsy (meme forme que ce que l'outil modifie)."""
    b = brut or {}
    inv = b.get("inventory") or {}
    produits = [p for p in inv.get("products") or [] if not p.get("is_deleted")]
    proprietes, lignes, preparation = [], [], b.get("readiness_state_id")
    if produits:
        proprietes = [pv.get("property_name") or "" for pv in produits[0].get("property_values") or []]
        for p in produits:
            o = next((x for x in p.get("offerings") or [] if not x.get("is_deleted")), {})
            preparation = preparation or o.get("readiness_state_id")
            lignes.append({"valeurs": [(pv.get("values") or [""])[0] for pv in p.get("property_values") or []],
                           "prix": _argent(o.get("price")), "quantite": o.get("quantity") or 0,
                           "sku": p.get("sku") or "", "actif": bool(o.get("is_enabled", True))})
    else:
        lignes = [{"valeurs": [], "prix": _argent(b.get("price")), "quantite": b.get("quantity") or 0,
                   "sku": (b.get("skus") or [""])[0] if b.get("skus") else "", "actif": True}]
    images = sorted(b.get("images") or [], key=lambda i: i.get("rank") or 0)
    return {
        "titre": b.get("title") or "", "description": b.get("description") or "",
        "tags": list(b.get("tags") or []), "materiaux": list(b.get("materials") or []),
        "livraison": b.get("shipping_profile_id"), "retours": b.get("return_policy_id"),
        "section": b.get("shop_section_id"), "categorie": b.get("taxonomy_id"), "preparation": preparation,
        "who_made": b.get("who_made") or "", "when_made": b.get("when_made") or "",
        "poids": b.get("item_weight"), "unite_poids": b.get("item_weight_unit") or "",
        "longueur": b.get("item_length"), "largeur": b.get("item_width"), "hauteur": b.get("item_height"),
        "unite_dim": b.get("item_dimensions_unit") or "",
        "photos": [f"e:{i['listing_image_id']}" for i in images if i.get("listing_image_id")],
        "proprietes": proprietes, "lignes": lignes,
    }


VIDE = depuis_etsy({"who_made": "i_did", "when_made": "made_to_order"})


def _ref_proprietes(brut: dict | None) -> dict:
    """{nom de propriete: {"property_id", "values": {valeur: value_id}}} d'une annonce existante,
    pour reprendre ses variations (memes identifiants Etsy) dans une fiche nouvelle."""
    refs: dict = {}
    for p in ((brut or {}).get("inventory") or {}).get("products") or []:
        for pv in p.get("property_values") or []:
            r = refs.setdefault(pv.get("property_name") or "", {"property_id": pv.get("property_id"), "values": {}})
            for v, i in zip(pv.get("values") or [], pv.get("value_ids") or []):
                r["values"][v] = i
    return refs


# ---------- base ----------
class Catalogue:
    def __init__(self, base) -> None:
        self.base = base
        with base._cx() as cx:
            cx.executescript(SCHEMA)
            colonnes = {r[1] for r in cx.execute("PRAGMA table_info(photos_commandes)")}
            for col in ("nom", "fichier"):
                if col not in colonnes:
                    cx.execute(f"ALTER TABLE photos_commandes ADD COLUMN {col} TEXT")

    def _tous(self, sql: str, args=()) -> list[dict]:
        with self.base._cx() as cx:
            return [dict(r) for r in cx.execute(sql, args)]

    @staticmethod
    def _ligne(r: dict) -> dict:
        r = dict(r)
        r["brut"] = json.loads(r["brut"]) if r.get("brut") else None
        r["modifs"] = json.loads(r["modifs"]) if r.get("modifs") else {}
        return r

    def toutes(self) -> list[dict]:
        return [self._ligne(r) for r in self._tous("SELECT * FROM fiches ORDER BY id")]

    def une(self, fid: int) -> dict | None:
        l = self._tous("SELECT * FROM fiches WHERE id=?", (fid,))
        return self._ligne(l[0]) if l else None

    def maj(self, fid: int, **champs) -> None:
        for k in ("brut", "modifs"):
            if k in champs and not isinstance(champs[k], (str, type(None))):
                champs[k] = json.dumps(champs[k], ensure_ascii=False)
        champs["maj_le"] = _maintenant()
        with self.base._cx() as cx:
            cx.execute(f"UPDATE fiches SET {', '.join(k + '=?' for k in champs)} WHERE id=?", (*champs.values(), fid))

    def creer_locale(self, modifs: dict) -> int:
        with self.base._cx() as cx:
            return cx.execute("INSERT INTO fiches (modifs, cree_le, maj_le) VALUES (?,?,?)",
                              (json.dumps(modifs, ensure_ascii=False), _maintenant(), _maintenant())).lastrowid

    def supprimer(self, fid: int) -> None:
        with self.base._cx() as cx:
            cx.execute("DELETE FROM fiches WHERE id=?", (fid,))

    def choix_photos(self) -> dict:
        """{(listing_id, combinaison): {"photo": cle « f-… » ou None, "nom": nom dans les commandes}}."""
        sortie = {}
        for r in self._tous("SELECT * FROM photos_commandes"):
            photo = f"f-{r['image_id']}" if r.get("image_id") else f"f-{r['fichier']}" if r.get("fichier") else None
            sortie[(r["listing_id"], r["combinaison"])] = {"photo": photo, "nom": r.get("nom") or ""}
        return sortie

    def regler_variante(self, listing_id: int, combinaison_: str, *, photo: tuple | None = None, nom: str | None = None) -> None:
        """Photo (("etsy", image_id), ("fichier", nom de fichier) ou ("aucune", None)) et/ou nom d'une variante
        dans les commandes. Une variante sans photo ni nom n'est plus gardee."""
        lid = int(listing_id)
        with self.base._cx() as cx:
            cx.execute("INSERT OR IGNORE INTO photos_commandes (listing_id, combinaison, choisi_le) VALUES (?,?,?)",
                       (lid, combinaison_, _maintenant()))
            if photo is not None:
                genre, valeur = photo
                cx.execute("UPDATE photos_commandes SET image_id=?, fichier=?, choisi_le=? WHERE listing_id=? AND combinaison=?",
                           (int(valeur) if genre == "etsy" else None, valeur if genre == "fichier" else None,
                            _maintenant(), lid, combinaison_))
            if nom is not None:
                cx.execute("UPDATE photos_commandes SET nom=? WHERE listing_id=? AND combinaison=?", (nom.strip() or None, lid, combinaison_))
            cx.execute("DELETE FROM photos_commandes WHERE image_id IS NULL AND fichier IS NULL AND (nom IS NULL OR nom='')")

    def enregistrer_lecture(self, annonces: list[dict]) -> tuple[int, int]:
        """Met a jour les annonces lues sur Etsy, sans toucher aux modifications en cours.
        Une annonce qui n'existe plus sur Etsy disparait, sauf si elle a des modifications.
        Renvoie (nombre d'annonces, nouvelles)."""
        m, vus, nouvelles = _maintenant(), set(), 0
        with self.base._cx() as cx:
            for a in annonces:
                lid = a.get("listing_id")
                if not lid:
                    continue
                vus.add(lid)
                if cx.execute("SELECT 1 FROM fiches WHERE listing_id=?", (lid,)).fetchone():
                    cx.execute("UPDATE fiches SET brut=?, lu_le=?, maj_le=? WHERE listing_id=?",
                               (json.dumps(a, ensure_ascii=False), m, m, lid))
                else:
                    nouvelles += 1
                    cx.execute("INSERT INTO fiches (listing_id, brut, cree_le, maj_le, lu_le) VALUES (?,?,?,?,?)",
                               (lid, json.dumps(a, ensure_ascii=False), m, m, m))
            for r in cx.execute("SELECT id, listing_id, modifs FROM fiches WHERE listing_id IS NOT NULL").fetchall():
                if r["listing_id"] not in vus:
                    if r["modifs"] and r["modifs"] != "{}":
                        cx.execute("UPDATE fiches SET erreur=? WHERE id=?", ("Cette annonce n'existe plus sur Etsy.", r["id"]))
                    else:
                        cx.execute("DELETE FROM fiches WHERE id=?", (r["id"],))
        return len(vus), nouvelles


# ---------- fiche effective ----------
def _norme(v) -> str:
    return " ".join(str(v or "").lower().split())


def combinaison(valeurs) -> str:
    """Cle d'une variante : ses valeurs (« Black / Noir »), sans casse ni ordre. "" = annonce sans variante."""
    return " | ".join(sorted(_norme(v) for v in valeurs if _norme(v)))


def _variante_dans(valeurs, proprietes, commande: list[tuple[str, str]]) -> bool:
    """Chaque valeur de la variante est prise par une variation distincte de la commande, de la meme
    propriete quand la commande porte ce nom. Le « Black / Noir » des autocollants ne vaut donc pas
    pour celui du socle (avant : « Classique, socle noir » reconnu comme « Noir, socle noir »)."""
    libres = list(commande)
    noms = {n for n, _ in commande}
    for i, v in enumerate(valeurs):
        p = _norme(proprietes[i]) if i < len(proprietes) else ""
        x = next((x for x in libres if x[1] == _norme(v) and (x[0] == p or p not in noms)), None)
        if x is None:
            return False
        libres.remove(x)
    return True


def combinaison_article(lignes: list[list[str]], variations, proprietes: list[str] | None = None) -> str | None:
    """Variante de l'annonce qui correspond a un article commande. `lignes` = valeurs de chaque variante
    de l'annonce, `proprietes` = noms de ses proprietes (meme ordre) ; `variations` = [[nom, valeur], ...]
    de la commande (personnalisation eventuelle ignoree). La variante la plus precise gagne ; None si
    aucune ne correspond."""
    commande = [(_norme(n), _norme(v)) for n, v in (variations or [])]
    meilleure = None
    for valeurs in lignes:
        if _variante_dans(valeurs, proprietes or [], commande) and (meilleure is None or len(valeurs) > len(meilleure)):
            meilleure = valeurs
    return None if meilleure is None else combinaison(meilleure)


def effective(r: dict) -> dict:
    """La fiche telle qu'elle sera apres publication : Etsy + modifications de l'outil."""
    base = depuis_etsy(r["brut"]) if r.get("brut") else dict(VIDE)
    f = {**base, **{k: v for k, v in (r.get("modifs") or {}).items() if not k.startswith("_")}}
    b = r.get("brut") or {}
    images = {i.get("listing_image_id"): i for i in b.get("images") or []}
    f["id"], f["listing_id"], f["nouvelle"] = r["id"], r.get("listing_id"), not r.get("listing_id")
    f["etat"] = b.get("state") or "local" if r.get("listing_id") else "local"
    f["etat_libelle"] = ETATS.get(f["etat"], f["etat"])
    f["url"] = b.get("url") or ""
    f["vues"], f["favoris"] = b.get("views"), b.get("num_favorers")
    f["erreur"] = r.get("erreur")
    f["photos_vues"] = []
    for t in f["photos"]:
        if t.startswith("e:"):
            i = images.get(int(t[2:])) or {}
            f["photos_vues"].append({"jeton": t, "url": i.get("url_570xN") or i.get("url_fullxfull") or "", "petite": i.get("url_170x135") or i.get("url_570xN") or ""})
        else:
            u = f"/produits/photo/{r['id']}/{t[2:]}"
            f["photos_vues"].append({"jeton": t, "url": u, "petite": u})
    f["photo"] = f["photos_vues"][0]["petite"] if f["photos_vues"] else ""
    actives = [l for l in f["lignes"] if l.get("actif", True)]
    prix = [l["prix"] for l in actives if l.get("prix") is not None]
    f["prix_texte"] = "" if not prix else prix_texte(min(prix)) if min(prix) == max(prix) else f"{prix_texte(min(prix))} à {prix_texte(max(prix))}"
    f["stock"] = sum(int(l.get("quantite") or 0) for l in actives)
    f["changes"] = sorted(k for k, v in (r.get("modifs") or {}).items() if not k.startswith("_") and v != base.get(k))
    f["nb_modifs"] = len(f["changes"]) if r.get("listing_id") else 0
    f["problemes"] = problemes(f)
    return f


def problemes(f: dict) -> list[str]:
    """Ce qui empeche de publier (ou de creer la fiche sur Etsy)."""
    p = []
    if not f["titre"].strip():
        p.append("Le titre est vide.")
    elif len(f["titre"]) > TITRE_MAX:
        p.append(f"Titre trop long : {len(f['titre'])} caractères, {TITRE_MAX} au plus.")
    if not f["description"].strip():
        p.append("La description est vide.")
    if len(f["tags"]) > TAGS_MAX:
        p.append(f"{len(f['tags'])} tags : {TAGS_MAX} au plus.")
    for t in f["tags"]:
        if len(t) > TAG_MAX:
            p.append(f"Tag « {t} » trop long : {TAG_MAX} caractères au plus.")
        if _TAG_INTERDIT.search(t):
            p.append(f"Tag « {t} » : lettres, chiffres, espaces, tirets et apostrophes seulement.")
    for x in f["materiaux"]:
        if _MATIERE_INTERDIT.search(x):
            p.append(f"Matériau « {x} » : lettres, chiffres et espaces seulement.")
    actives = [l for l in f["lignes"] if l.get("actif", True)]
    if not actives:
        p.append("Aucune variante n'est proposée à la vente.")
    if any(not l.get("prix") or l["prix"] <= 0 for l in actives):
        p.append("Chaque variante proposée doit avoir un prix.")
    if actives and not any(int(l.get("quantite") or 0) > 0 for l in actives):
        p.append("Stock à zéro partout.")
    if f["nouvelle"]:
        for champ, texte in (("categorie", "la catégorie"), ("livraison", "le profil de livraison"),
                             ("preparation", "le délai de préparation"), ("who_made", "qui l'a fabriqué"),
                             ("when_made", "quand il a été fabriqué")):
            if not f.get(champ):
                p.append(f"Choisis {texte}.")
    if len(f["photos"]) > PHOTOS_MAX:
        p.append(f"{len(f['photos'])} photos : {PHOTOS_MAX} au plus.")
    return p


# ---------- formulaire ----------
def _liste(texte: str) -> list[str]:
    vus, sortie = set(), []
    for x in re.split(r"[,\n]", texte or ""):
        x = re.sub(r"\s+", " ", x).strip()
        if x and x.lower() not in vus:
            vus.add(x.lower())
            sortie.append(x)
    return sortie


def _nombre(texte: str, entier: bool = False):
    t = (texte or "").strip().replace(",", ".").replace(" ", "").replace("€", "")
    if not t:
        return None
    try:
        return int(float(t)) if entier else round(float(t), 2)
    except ValueError:
        return None


def lire_formulaire(form: dict, f: dict) -> dict:
    """Champs presents dans le formulaire, mis en forme. f : fiche effective actuelle (pour les variantes)."""
    m: dict = {}
    for k in CHAMPS_TEXTE:
        if k in form:
            m[k] = form[k].replace("\r\n", "\n").strip()
    for k in CHAMPS_LISTES:
        if k in form:
            m[k] = _liste(form[k])
    for k in CHAMPS_ENTIERS:
        if k in form:
            m[k] = _nombre(form[k], entier=True)
    for k in CHAMPS_DECIMAUX:
        if k in form:
            m[k] = _nombre(form[k])
    if "variation_nom" in form or "variation_valeurs" in form:   # fiche nouvelle : structure des variations
        nom = form.get("variation_nom", "").strip()
        valeurs = _liste(form.get("variation_valeurs", "")) if nom else []
        anciennes = {tuple(l["valeurs"]): l for l in f["lignes"]}
        modele = f["lignes"][0] if f["lignes"] else {"prix": None, "quantite": 0, "sku": "", "actif": True}
        if valeurs:
            m["proprietes"] = [nom]
            m["lignes"] = [dict(anciennes.get((v,), {**modele, "sku": ""}), valeurs=[v]) for v in valeurs]
        else:
            m["proprietes"] = []
            m["lignes"] = [dict(modele, valeurs=[])]
    elif "nb_lignes" in form:
        lignes = []
        for i, l in enumerate(f["lignes"]):
            if f"v{i}_prix" not in form:
                lignes.append(l)
                continue
            lignes.append({"valeurs": l["valeurs"], "prix": _nombre(form.get(f"v{i}_prix", "")),
                           "quantite": _nombre(form.get(f"v{i}_quantite", ""), entier=True) or 0,
                           "sku": form.get(f"v{i}_sku", "").strip(), "actif": form.get(f"v{i}_actif") == "on"})
        m["lignes"] = lignes
    return m


def appliquer(r: dict, champs: dict) -> dict:
    """Nouvelles modifications de la fiche : un champ revenu a sa valeur Etsy n'est plus une modification."""
    base = depuis_etsy(r["brut"]) if r.get("brut") else None
    modifs = dict(r.get("modifs") or {})
    for k, v in champs.items():
        if base is not None and v == base.get(k):
            modifs.pop(k, None)
        else:
            modifs[k] = v
    return modifs


# ---------- envoi a Etsy ----------
def donnees_annonce(f: dict, champs) -> dict:
    """Champs de l'annonce au format d'Etsy. Listes (tags, materiaux) : separees par des virgules,
    envoyees meme vides (pour les vider). Autres champs vides : pas envoyes."""
    d = {}
    for k in champs:
        if k not in CHAMPS_ETSY:
            continue
        v = f.get(k)
        if k in CHAMPS_LISTES:
            d[CHAMPS_ETSY[k]] = ",".join(v or [])
        elif v not in (None, ""):
            d[CHAMPS_ETSY[k]] = v
    return d


def corps_inventaire(f: dict, brut: dict | None, refs: dict | None = None) -> dict:
    """Variantes au format de updateListingInventory. Annonce existante : memes proprietes et memes
    identifiants qu'a la lecture, seuls prix, stock, SKU et « proposee » changent. Fiche nouvelle :
    identifiants repris de l'annonce modele quand le nom et la valeur sont les memes, sinon variation
    personnalisee d'Etsy."""
    produits_lus = [p for p in ((brut or {}).get("inventory") or {}).get("products") or [] if not p.get("is_deleted")]
    produits = []
    for i, l in enumerate(f["lignes"]):
        if produits_lus and len(produits_lus) == len(f["lignes"]):
            pvs = [{k: pv[k] for k in ("property_id", "property_name", "value_ids", "values", "scale_id") if pv.get(k) is not None}
                   for pv in produits_lus[i].get("property_values") or []]
        else:
            pvs = []
            for j, (nom, val) in enumerate(zip(f["proprietes"], l["valeurs"])):
                ref = (refs or {}).get(nom) or {}
                pvs.append({"property_id": ref.get("property_id") or PROPRIETES_PERSO[min(j, 1)], "property_name": nom,
                            "values": [val], "value_ids": [ref["values"][val]] if val in ref.get("values", {}) else []})
        offre = {"price": l["prix"], "quantity": int(l.get("quantite") or 0), "is_enabled": bool(l.get("actif", True))}
        if f.get("preparation"):
            offre["readiness_state_id"] = f["preparation"]
        produits.append({"sku": l.get("sku") or "", "property_values": pvs, "offerings": [offre]})
    pids = [pv["property_id"] for pv in produits[0]["property_values"]] if produits else []
    def varie(cle):
        return pids if len({json.dumps(cle(l)) for l in f["lignes"]}) > 1 else []
    return {"products": produits, "price_on_property": varie(lambda l: l["prix"]),
            "quantity_on_property": varie(lambda l: l.get("quantite")), "sku_on_property": varie(lambda l: l.get("sku")),
            "readiness_state_on_property": []}


class Publication(Exception):
    pass


def publier(cat: Catalogue, etsy, fid: int, dossier_photos: Path, mettre_en_vente: bool = False, journal=None) -> str:
    """Envoie la fiche a Etsy : creation (fiche nouvelle) ou modifications. Chaque etape reussie est
    gardee : apres une erreur, une nouvelle publication reprend ou elle s'etait arretee.
    Renvoie un message ; leve Publication avec le message d'erreur."""
    r = cat.une(fid)
    if not r:
        raise Publication("Fiche inconnue.")
    f = effective(r)
    if f["problemes"]:
        raise Publication("À corriger avant de publier : " + " ".join(f["problemes"]))
    modifs = dict(r["modifs"])
    note = journal or (lambda texte: None)
    lid = r.get("listing_id")
    try:
        if not lid:
            if mettre_en_vente and not f["photos"]:
                raise Publication("Ajoute au moins une photo pour mettre en vente : Etsy l'exige.")
            actives = [l for l in f["lignes"] if l.get("actif", True)]
            donnees = donnees_annonce(f, CHAMPS_ETSY)
            donnees.update({"price": min(l["prix"] for l in actives), "type": "physical",
                            "quantity": sum(int(l.get("quantite") or 0) for l in actives) if len(f["lignes"]) > 1 else int(actives[0]["quantite"]),
                            "readiness_state_id": f["preparation"]})
            a = etsy.creer_brouillon(donnees)
            lid = a["listing_id"]
            cat.maj(fid, listing_id=lid, brut=a)
            note(f"Fiche « {f['titre'][:60]} » créée en brouillon sur Etsy (annonce {lid})")
            modifs["_nouvelle"] = True   # variantes et photos restent a envoyer
        nouvelle = modifs.pop("_nouvelle", False)
        cles = set(modifs) if not nouvelle else set(CHAMPS_ETSY) | {"photos", "lignes", "preparation"}
        # 1. champs de l'annonce
        a_envoyer = [k for k in cles if k in CHAMPS_ETSY] if not nouvelle else []
        if a_envoyer:
            etsy.modifier_annonce(lid, donnees_annonce(f, a_envoyer))
            for k in a_envoyer:
                modifs.pop(k, None)
            cat.maj(fid, modifs=modifs | ({"_nouvelle": True} if nouvelle else {}))
        # 2. photos : envoi des nouvelles (une par une, gardees au fur et a mesure), retrait, ordre
        if "photos" in cles:
            jetons = list(f["photos"])
            for i, t in enumerate(jetons):
                if t.startswith("l:"):
                    rep = etsy.envoyer_photo(lid, str(dossier_photos / str(fid) / t[2:]))
                    jetons[i] = f"e:{rep['listing_image_id']}"
                    modifs["photos"] = jetons
                    cat.maj(fid, modifs=modifs | ({"_nouvelle": True} if nouvelle else {}))
            lues = depuis_etsy(cat.une(fid)["brut"])["photos"] if not nouvelle else []
            for t in lues:
                if t not in jetons:
                    etsy.supprimer_photo(lid, int(t[2:]))
            if jetons and (nouvelle or [t for t in lues if t in jetons] != jetons):
                etsy.modifier_annonce(lid, {"image_ids": ",".join(t[2:] for t in jetons)})
            modifs.pop("photos", None)
            cat.maj(fid, modifs=modifs | ({"_nouvelle": True} if nouvelle else {}))
        # 3. variantes, prix, stock, delai
        if cles & {"lignes", "preparation", "proprietes"}:
            inutile = nouvelle and not f["proprietes"] and not any(l.get("sku") for l in f["lignes"])
            if not inutile:
                refs = modifs.get("_refs") or {}
                etsy.maj_inventaire(lid, corps_inventaire(f, None if nouvelle else r.get("brut"), refs))
            for k in ("lignes", "preparation", "proprietes", "_refs"):
                modifs.pop(k, None)
        # 4. mise en vente
        if mettre_en_vente:
            etsy.modifier_annonce(lid, {"state": "active"})
            note(f"Fiche « {f['titre'][:60]} » mise en vente sur Etsy")
        cat.maj(fid, modifs={k: v for k, v in modifs.items() if not k.startswith("_")} if not nouvelle else {}, erreur=None)
    except Publication:
        raise
    except Exception as e:  # noqa: BLE001
        cat.maj(fid, erreur=str(e)[:500])
        note(f"Publication de « {f['titre'][:60]} » refusée : {e}")
        raise Publication(f"Etsy a refusé : {e}") from e
    try:   # relecture : la fiche affiche ce qu'Etsy a vraiment enregistre
        cat.maj(fid, brut=etsy.annonce_complete(lid), lu_le=_maintenant())
    except Exception:  # noqa: BLE001
        pass
    if not r.get("listing_id"):
        return "Fiche créée sur Etsy" + (" et mise en vente." if mettre_en_vente else ", en brouillon (invisible des acheteurs).")
    return "Modifications publiées sur Etsy." + (" Fiche mise en vente." if mettre_en_vente else "")
