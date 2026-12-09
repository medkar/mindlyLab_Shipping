"""Factures proforma (etape 3).

Le modele est le formulaire PDF de La Poste que Mehdi remplissait a la main
(meme document que la facture 448). L'outil remplit les memes champs.
Numerotation : plus grand numero en tete des fichiers de 99-FACTURES + 1,
dossier relu juste avant chaque creation, jamais d'ecrasement.
"""
from __future__ import annotations

import datetime as dt
import io
import re
from pathlib import Path

MODELE = Path(__file__).parent.parent / "modele_proforma.pdf"
DESCRIPTION = "Puzzle cube"
CODE_SH = "95030069"
ORIGINE = "France"
LIEU = "Lyon"
LIGNES_MAX = 5  # hauteur du cadre destinataire du formulaire

# Noms exacts des champs du formulaire La Poste.
C_NUMERO = "Numero de la facture et date"
C_DESTINATAIRE = "Nom et adresse du destinataire / receiver name and address"
C_TEL_DEST = "Numéro de téléphone / phone number"
C_MAIL_DEST = "Adresse mail 2"
C_DESCRIPTION = "Description détaillée du contenu / detailed description of contents (ligne 1)"
C_QUANTITE = "Quantité / quantity (ligne 1)"
C_CODE_SH = "Numero de nomenclature douaniere / tariff n° (ligne 1)"
C_ORIGINE = "Origine des marchandises (ligne 1)"
C_VALEUR = "Valeur totale pour la douane"
C_DATE = "Lieu et date"

# Pays ou la ville s'ecrit avant le code postal.
VILLE_AVANT_CP = {"GB", "IE", "CA", "AU", "NZ", "US", "SG", "JP", "KR", "IN", "ZA", "HK", "TH", "MY"}


class ErreurProforma(Exception):
    pass


def dossier_factures_par_defaut() -> Path:
    # .../2-ENTREPRISE/Automatisation IA/outil-expeditions/app/proforma.py
    return Path(__file__).resolve().parents[3] / "99-FACTURES"


def nom_pays(f: dict) -> str:
    """Nom du pays tel qu'Etsy l'ecrit (derniere ligne de l'adresse d'origine), ou celui du pays corrige."""
    if "pays_iso" in (f.get("champs_corriges") or []):
        from .regles import NOMS_PAYS
        return NOMS_PAYS.get(f.get("pays_iso", ""), f.get("pays_iso", ""))
    lignes = [l.strip() for l in (f.get("adresse_brute") or "").splitlines() if l.strip()]
    return lignes[-1] if lignes else f.get("pays_iso", "")


def bloc_destinataire(f: dict) -> str:
    nom = " ".join(x for x in (f.get("prenom"), f.get("nom")) if x)
    cp, ville, etat = f.get("code_postal", ""), f.get("commune", ""), f.get("etat_province", "")
    if f.get("pays_iso") in VILLE_AVANT_CP:
        localite = " ".join(x for x in (ville, etat, cp) if x)
    else:
        localite = " ".join(x for x in (cp, ville, etat) if x)
    voie = [x for x in (f.get("batiment"), f.get("numero_voie")) if x]
    lignes = [nom, f.get("societe"), *voie, f.get("complement"), localite, nom_pays(f)]
    lignes = [l for l in lignes if l]
    # Le cadre du formulaire ne contient que 5 lignes : on regroupe si besoin.
    if len(lignes) > LIGNES_MAX and len(voie) == 2:
        i = lignes.index(voie[0])
        lignes[i : i + 2] = [", ".join(voie)]
    if len(lignes) > LIGNES_MAX and f.get("complement"):
        i = lignes.index(f["complement"])
        lignes[i : i + 2] = [f"{lignes[i]}, {lignes[i + 1]}"]
    if len(lignes) > LIGNES_MAX and f.get("societe") and nom:
        lignes[0:2] = [f"{nom} - {f['societe']}"]
    return "\r".join(lignes)


def valeurs(f: dict, numero: str, date: dt.date | None = None) -> dict[str, str]:
    date = date or dt.date.today()
    if f.get("valeur_articles") is None:
        raise ErreurProforma("La valeur des articles est vide.")
    return {
        C_NUMERO: str(numero),
        C_DESTINATAIRE: bloc_destinataire(f),
        C_TEL_DEST: f.get("telephone") or "-",
        C_MAIL_DEST: f.get("email") or "-",
        C_DESCRIPTION: DESCRIPTION,
        C_QUANTITE: str(f.get("nb_cubes") or 1),
        C_CODE_SH: CODE_SH,
        C_ORIGINE: ORIGINE,
        C_VALEUR: f"{f['valeur_articles']:.2f}€",
        C_DATE: f"{LIEU} le {date.strftime('%d/%m/%Y')}",
    }


def generer(f: dict, numero: str, date: dt.date | None = None) -> bytes:
    """Remplit le formulaire et renvoie le PDF (3 feuillets)."""
    from pypdf import PdfReader, PdfWriter

    if not MODELE.exists():
        raise ErreurProforma(f"Modèle de proforma introuvable : {MODELE}")
    w = PdfWriter(clone_from=PdfReader(str(MODELE)))
    v = valeurs(f, numero, date)
    for page in w.pages:
        w.update_page_form_field_values(page, v, auto_regenerate=False)
    w.set_need_appearances_writer(True)
    tampon = io.BytesIO()
    w.write(tampon)
    return tampon.getvalue()


# ---------- numerotation et fichiers ----------
def prochain_numero(dossier: Path) -> int:
    if not dossier.is_dir():
        raise ErreurProforma(f"Dossier des factures introuvable : {dossier}")
    plus_grand = 0
    for p in dossier.iterdir():
        m = re.match(r"(\d+)", p.name)
        if m and p.is_file():
            plus_grand = max(plus_grand, int(m.group(1)))
    if plus_grand == 0:
        raise ErreurProforma(f"Aucune facture numérotée trouvée dans {dossier} : numéro de départ inconnu.")
    return plus_grand + 1


def nom_fichier(f: dict, numero: int) -> str:
    client = " ".join(x for x in (f.get("prenom"), f.get("nom")) if x) or f.get("etsy_nom", "")
    client = re.sub(r'[\\/:*?"<>|\r\n\t]', " ", client)
    client = " ".join(client.split()).rstrip(". ")
    return f"{numero}-{client}{f.get('suffixe_pays_facture', '')}.pdf"


def creer(f: dict, dossier: Path) -> tuple[int, Path]:
    """Cree la proforma dans le dossier. Renvoie (numero, chemin). N'ecrase jamais."""
    numero = prochain_numero(dossier)  # dossier relu juste avant la creation
    contenu = generer(f, str(numero))
    chemin = dossier / nom_fichier(f, numero)
    try:
        with open(chemin, "xb") as fh:  # 'x' : echoue si le fichier existe deja
            fh.write(contenu)
    except FileExistsError as e:
        raise ErreurProforma(f"Le fichier {chemin.name} existe déjà : rien n'a été écrasé.") from e
    return numero, chemin
