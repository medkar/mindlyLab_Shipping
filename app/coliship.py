"""Export Coliship (etape 4) : fichier d'import au format OutilEtsy.FMT.

Format charge dans Coliship le 7 decembre 2026 : champs separes par des
points-virgules, sans en-tete, fin de ligne CRLF, poids en kg avec virgule,
encodage Latin-1, douane (CN23) desactivee. Colonnes, dans l'ordre :
ReferenceExpedition, RaisonSociale, NomDestinataire, Prenom, Adresse1, Adresse2,
Adresse3, Adresse4, CodePostal, Commune, CodePays, Mail, Portable, Poids.
La douane des colis hors UE se remplit ensuite dans Coliship, colis par colis.
"""
from __future__ import annotations

import datetime as dt
import unicodedata
from pathlib import Path

LONGUEUR_LIGNE_ADRESSE = 35  # au-dela, Coliship risque de couper la ligne

# Lettres absentes du Latin-1 que la decomposition Unicode ne sait pas simplifier.
REMPLACEMENTS = {"ł": "l", "Ł": "L", "đ": "d", "Đ": "D", "ı": "i", "œ": "oe", "Œ": "OE",
                 "’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-", "…": "..."}


def latin1(texte: str) -> str:
    """Ramene un texte au jeu de caracteres accepte par Coliship."""
    sortie = []
    for ch in texte or "":
        ch = REMPLACEMENTS.get(ch, ch)
        try:
            ch.encode("latin-1")
            sortie.append(ch)
        except UnicodeEncodeError:
            base = unicodedata.normalize("NFKD", ch).encode("ascii", "ignore").decode()
            sortie.append(base or "?")
    return "".join(sortie)


def _champ(valeur) -> str:
    return " ".join(latin1(str(valeur or "")).replace(";", ",").split())


def ligne(f: dict) -> str:
    poids = f"{float(f['poids_colis_kg']):.3f}".rstrip("0").rstrip(".").replace(".", ",")
    champs = [
        f["etsy_receipt_id"], f.get("societe"), f.get("nom"), f.get("prenom"),
        f.get("numero_voie"), f.get("batiment"), "", f.get("complement"),
        f.get("code_postal"), f.get("commune"), f.get("pays_iso"),
        f.get("email"), f.get("telephone"), poids,
    ]
    return ";".join(_champ(c) for c in champs)


def controles(f: dict) -> list[str]:
    """Avertissements propres a Coliship pour une fiche."""
    al = []
    for nom, cle in (("Numéro et rue", "numero_voie"), ("Bâtiment", "batiment"), ("Complément", "complement")):
        v = _champ(f.get(cle))
        if len(v) > LONGUEUR_LIGNE_ADRESSE:
            al.append(f"{nom} : {len(v)} caractères, Coliship risque de couper après {LONGUEUR_LIGNE_ADRESSE}.")
    for cle in ("nom", "prenom", "numero_voie", "batiment", "complement", "commune", "societe"):
        if "?" in latin1(str(f.get(cle) or "")) and "?" not in str(f.get(cle) or ""):
            al.append("Un caractère spécial ne passe pas dans Coliship et sera remplacé par « ? ».")
            break
    return al


def ecrire(fiches: list[dict], dossier: Path, quand: dt.datetime | None = None, suffixe: str = "") -> Path:
    """Ecrit le fichier d'import. N'ecrase jamais un fichier existant."""
    quand = quand or dt.datetime.now()
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = dossier / f"coliship-{quand.strftime('%Y-%m-%d-%Hh%Mm%S')}{suffixe}.csv"
    contenu = "".join(ligne(f) + "\r\n" for f in fiches)
    with open(chemin, "xb") as fh:
        fh.write(contenu.encode("latin-1", errors="replace"))
    return chemin


def deposer(source: Path, dossier_surveille: Path) -> Path:
    """Copie le fichier dans le dossier que le Module Coliship surveille. Le module cree
    les etiquettes des qu'il le voit : on l'y fait apparaitre d'un seul coup, complet."""
    import os
    import shutil

    dossier_surveille.mkdir(parents=True, exist_ok=True)
    cible = dossier_surveille / source.name
    if cible.exists():
        raise FileExistsError(f"{cible.name} est déjà dans le dossier surveillé.")
    provisoire = dossier_surveille.parent / (source.name + ".copie")
    shutil.copyfile(source, provisoire)
    os.replace(provisoire, cible)
    return cible


def lire_suivi(dossier: Path) -> dict[str, str]:
    """Lit les fichiers d'export du Module Coliship : {reference de commande: numero de colis}."""
    import csv

    sortie: dict[str, str] = {}
    if not dossier.is_dir():
        return sortie
    for chemin in sorted(dossier.glob("*.csv")):
        brut = chemin.read_bytes()
        try:
            texte = brut.decode("utf-8-sig")
        except UnicodeDecodeError:
            texte = brut.decode("latin-1")
        lignes = list(csv.reader(texte.splitlines(), delimiter=";", quotechar='"'))
        if not lignes:
            continue
        entete = [c.strip().lower() for c in lignes[0]]
        try:
            i_colis = next(i for i, c in enumerate(entete) if "colis" in c and "num" in c)
            # En-tete reelle du Module Coliship : « ReferenceExpedition ».
            i_ref = next(i for i, c in enumerate(entete)
                         if ("ref" in c or "réf" in c) and ("commande" in c or "expedition" in c))
        except StopIteration:
            continue
        for l in lignes[1:]:
            if len(l) > max(i_colis, i_ref) and l[i_ref].strip() and l[i_colis].strip():
                sortie[l[i_ref].strip()] = l[i_colis].strip()
    return sortie
