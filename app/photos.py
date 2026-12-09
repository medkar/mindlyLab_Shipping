"""Photos et noms des articles dans les commandes.

Depuis le 9 decembre, la photo et le nom de chaque variante se choisissent dans la page Produits
(onglet Photos, « Dans les commandes ») : copies dans `photos/fiches` (cle « f-<image_id> » ou
« f-i-<horodatage> »). L'ancien module « Photos des produits » (une photo par combinaison modele,
autocollants, socle, page /photos) est range dans archives/photos-produits-2026-12-09 ; sa table
MODELES sert encore aux noms par defaut (« Physique noir ») et a reconnaitre le modele d'un article.
"""
from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

DOSSIER = Path(__file__).parent.parent / "photos"
# Copies des photos Etsy choisies dans la page Produits pour les commandes (cle « f-<image_id> »)
DOSSIER_FICHES = DOSSIER / "fiches"
EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp")
TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}

SOCLES = [("noir", "socle noir"), ("blanc", "socle blanc")]
NOIR_CLASSIQUE = [("noir", "autocollants noirs"), ("classique", "autocollants classiques")]

# listing_id Etsy -> (cle du modele, nom affiche, choix d'autocollants, socle au choix ?)
MODELES = {
    1401242459: ("code", "Programmeur / Code", [], True),
    1321798339: ("chimie", "Chimie organique", NOIR_CLASSIQUE, True),
    1312509091: ("physique", "Physique", NOIR_CLASSIQUE, True),
    1535018270: ("periodique", "Tableau périodique", NOIR_CLASSIQUE, True),
    1298507900: ("pi", "Pi", [("noirblanc", "autocollants noir et blanc"), ("classique", "autocollants classiques")], True),
    1555886872: ("globe", "Mappemonde", NOIR_CLASSIQUE, False),
    4355488588: ("minecraft-textures", "Minecraft Textures", [], True),
    1454809742: ("minecraft-periodique", "Minecraft Tableau périodique", [], True),
}

# Secours si le numero d'annonce est inconnu : mots du titre anglais de la commande.
# L'ordre compte (Minecraft avant « periodic »).
MOTS_TITRE = [
    (("minecraft", "periodic"), 1454809742),
    (("minecraft",), 4355488588),
    (("periodic",), 1535018270),
    (("organic",), 1321798339),
    (("physic",), 1312509091),
    (("programm",), 1401242459),
    (("globe",), 1555886872),
    (("world map",), 1555886872),
]


def toutes() -> list[dict]:
    """Les modeles avec leurs combinaisons, pour la page « Photos »."""
    sortie = []
    for cle_modele, nom, autocollants, socle in MODELES.values():
        cases = []
        for ca, la in (autocollants or [("", "")]):
            for cs, ls in (SOCLES if socle else [("", "")]):
                cle = "-".join(x for x in (cle_modele, ca, f"socle-{cs}" if cs else "") if x)
                cases.append({"cle": cle, "libelle": ", ".join(x for x in (la, ls) if x), "presente": fichier(cle) is not None})
        sortie.append({"nom": nom, "cases": cases})
    return sortie


def libelles() -> dict[str, str]:
    """Nom complet de chaque combinaison, pour le recapitulatif des cubes a preparer."""
    return {c["cle"]: ", ".join(x for x in (m["nom"], c["libelle"]) if x) for m in toutes() for c in m["cases"]}


# Noms courts pour le recapitulatif des cubes a preparer : modele + variation, sans socle.
NOMS_COURTS = {
    "code": "Code", "chimie": "Chimie organique", "physique": "Physique", "periodique": "Tableau périodique",
    "pi": "Pi", "globe": "Map", "minecraft-textures": "Minecraft textures",
    "minecraft-periodique": "Minecraft périodique",
}
VARIATIONS_COURTES = {"noir": "noir", "classique": "classique", "noirblanc": "noir et blanc"}


def libelles_courts() -> dict[str, str]:
    """{cle de combinaison: « Physique noir »}. Le socle n'entre pas dans le nom."""
    sortie = {}
    for cle_modele, _nom, autocollants, socle in MODELES.values():
        for ca, _ in (autocollants or [("", "")]):
            court = " ".join(x for x in (NOMS_COURTS.get(cle_modele, cle_modele), VARIATIONS_COURTES.get(ca, ca)) if x)
            for cs, _ in (SOCLES if socle else [("", "")]):
                sortie["-".join(x for x in (cle_modele, ca, f"socle-{cs}" if cs else "") if x)] = court
    return sortie


def cles_valides() -> set[str]:
    return {c["cle"] for m in toutes() for c in m["cases"]}


def infos_fiche(listing_id, variations) -> dict | None:
    """Reglages de la page Produits pour cet article : {"photo": cle ou None, "nom": nom dans les commandes}.
    Remplacee par produits.installer ; sans elle, seul ce module sert."""
    return None


def socle_de(variations) -> str:
    """« socle noir », « socle blanc »… d'apres les variations de la commande ; "" sans socle."""
    for nom, valeur in variations or []:
        n, v = (nom or "").lower(), (valeur or "").strip()
        if "stand" in n or "socle" in n:
            bas = v.lower()
            return "socle blanc" if ("white" in bas or "blanc" in bas) else "socle noir" if ("black" in bas or "noir" in bas) else f"socle {v}"
    return ""


def enregistrer_fiche(nom: str, contenu: bytes) -> Path | None:
    """Copie locale d'une photo choisie pour les commandes (photo Etsy ou importee), servie sans connexion.
    `nom` = numero de la photo Etsy, ou « i-<horodatage> » pour une photo importee."""
    ext = type_image(contenu)
    if not ext or not re.fullmatch(r"[\w-]+", str(nom)):
        return None
    DOSSIER_FICHES.mkdir(parents=True, exist_ok=True)
    cible = DOSSIER_FICHES / f"{nom}{ext}"
    cible.write_bytes(contenu)
    return cible


def fichier(cle: str) -> Path | None:
    dossier = DOSSIER
    if cle.startswith("f-"):
        if not re.fullmatch(r"[\w-]+", cle[2:]):
            return None
        dossier, cle = DOSSIER_FICHES, cle[2:]
    for ext in EXTENSIONS:
        p = dossier / f"{cle}{ext}"
        if p.is_file():
            return p
    return None


def _modele(listing_id, titre: str):
    try:
        if int(listing_id) in MODELES:
            return MODELES[int(listing_id)]
    except (TypeError, ValueError):
        pass
    t = (titre or "").lower()
    for mots, lid in MOTS_TITRE:
        if all(m in t for m in mots):
            return MODELES[lid]
    if re.search(r"\bpi\b", t):
        return MODELES[1298507900]
    return None


def cle_article(listing_id, titre: str, variations: list) -> str | None:
    """Cle de la photo pour un article commande, ou None si le modele ou une variante
    n'est pas reconnu. `variations` = [[nom, valeur], ...] tels qu'Etsy les envoie."""
    m = _modele(listing_id, titre)
    if not m:
        return None
    cle_modele, _, autocollants, socle = m
    choix_socle = choix_autoc = ""
    for nom, valeur in variations or []:
        n, v = (nom or "").lower(), (valeur or "").lower()
        if "stand" in n or "socle" in n:
            choix_socle = "blanc" if ("white" in v or "blanc" in v) else "noir" if ("black" in v or "noir" in v) else ""
        elif "classic" in v or "classique" in v:
            choix_autoc = "classique"
        elif "black" in v or "noir" in v:
            choix_autoc = autocollants[0][0] if autocollants else ""
    if (autocollants and not choix_autoc) or (socle and not choix_socle):
        return None
    return "-".join(x for x in (cle_modele, choix_autoc if autocollants else "", f"socle-{choix_socle}" if socle else "") if x)


def enregistrer(cle: str, contenu: bytes, extension: str = ".jpg") -> Path:
    """Ecrit la photo. Une photo deja presente est deplacee dans photos/archives."""
    DOSSIER.mkdir(parents=True, exist_ok=True)
    ancien = fichier(cle)
    if ancien:
        archives = DOSSIER / "archives"
        archives.mkdir(exist_ok=True)
        horodatage = dt.datetime.now().strftime("%Y-%m-%d-%Hh%Mm%S")
        ancien.rename(archives / f"{cle}-{horodatage}{ancien.suffix}")
    cible = DOSSIER / f"{cle}{extension}"
    cible.write_bytes(contenu)
    return cible


def type_image(contenu: bytes) -> str | None:
    """Extension d'apres les premiers octets, None si ce n'est pas une image acceptee."""
    if contenu[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if contenu[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if contenu[:4] == b"RIFF" and contenu[8:12] == b"WEBP":
        return ".webp"
    return None
