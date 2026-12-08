"""Numeros de colis lus sur les etiquettes PDF telechargees depuis les sites de La Poste.

Les etiquettes arrivent dans le dossier Telechargements :
- `Z0<n>.pdf` : Colissimo Pro (France, A4), numero du type « 8J 02335 01414 1 » ;
- `Colissimo_<date>.pdf` : Coliship (10x15, CN23 en A4 pour le hors UE), numero du type « CB 6137 5963 5 FR ».
Chaque page porte un seul numero, le nom et le code postal du destinataire : c'est ce qui relie
l'etiquette a une commande « preparee » qui n'a pas encore de numero. Les fichiers de
Telechargements ne sont ni deplaces ni effaces ; une copie va dans etiquettes/<service>/<numero>.pdf
(etiquettes/coliship, etiquettes/colissimo-pro, etiquettes/delivengo), selon le service de la commande.
"""
from __future__ import annotations

import re
import time
import unicodedata
from pathlib import Path

from . import etiquettes

DOSSIER = Path.home() / "Downloads"
MOTIFS = ("Z0*.pdf", "Colissimo_*.pdf", "MyDelivengo*.pdf")
AGE_MAX_JOURS = 14

S10 = re.compile(r"\b([A-Z]{2})((?:\s?\d){9})\s?([A-Z]{2})\b")   # international : CB 6137 5963 5 FR
INTERNE = re.compile(r"\b(\d[A-Z])((?:\s?\d){11})\b")            # France : 8J 02335 01414 1

_cache: dict[tuple, list[dict]] = {}   # (chemin, taille, date) -> pages lues, pour ne lire chaque PDF qu'une fois
_signales: set[tuple] = set()          # ambiguites deja ecrites dans le journal


def numeros(texte: str) -> set[str]:
    return ({a + re.sub(r"\s", "", b) + c for a, b, c in S10.findall(texte)}
            | {a + re.sub(r"\s", "", b) for a, b in INTERNE.findall(texte)})


def _norm(s: str | None) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Z0-9]", "", s.upper())


def fichiers(dossier: Path, age_max_jours: int = AGE_MAX_JOURS) -> list[Path]:
    limite = time.time() - age_max_jours * 86400
    vus = {p for m in MOTIFS for p in dossier.glob(m)}
    return sorted((p for p in vus if p.is_file() and p.stat().st_mtime >= limite), key=lambda p: p.stat().st_mtime)


def pages(fichier: Path) -> list[dict]:
    """[{numero, texte, index}] pour chaque page qui porte exactement un numero de colis."""
    st = fichier.stat()
    cle = (str(fichier), st.st_size, st.st_mtime)
    if cle not in _cache:
        from pypdf import PdfReader  # import tardif, comme proforma.py
        lues = []
        try:
            for i, p in enumerate(PdfReader(fichier).pages):
                t = p.extract_text() or ""
                n = numeros(t)
                if len(n) == 1:
                    lues.append({"numero": n.pop(), "texte": _norm(t), "index": i})
        except Exception:  # noqa: BLE001  PDF en cours d'ecriture ou abime : on reessaiera
            return []
        _cache[cle] = lues
    return _cache[cle]


def correspond(f: dict, texte: str) -> bool:
    """La page (texte normalise) est-elle l'etiquette de cette commande ?"""
    lieux = [n for n in (_norm(f.get("code_postal")), _norm(f.get("etsy_code_postal")), _norm(f.get("commune"))) if n]
    if not any(l in texte for l in lieux):
        return False
    nom = _norm(f.get("nom"))
    if nom:
        return nom in texte
    # Fiche jamais decoupee par l'IA : tous les mots du nom Etsy, dans n'importe quel ordre
    mots = [m for m in (_norm(x) for x in (f.get("etsy_nom") or "").split()) if len(m) >= 2]
    return bool(mots) and all(m in texte for m in mots)


def _copier(fichier: Path, index: list[int], numero: str, sortie: Path) -> None:
    cible = sortie / f"{numero}.pdf"
    if cible.exists():
        return
    from pypdf import PdfReader, PdfWriter
    lecteur = PdfReader(fichier)
    w = PdfWriter()
    for i in index:
        w.add_page(lecteur.pages[i])
    sortie.mkdir(parents=True, exist_ok=True)
    with open(cible, "wb") as fh:
        w.write(fh)


def relever(fiches: list[dict], dossier: Path | None = None, racine: Path | None = None) -> tuple[list[tuple[int, str, str]], list[str]]:
    """Associe les numeros lus aux commandes « preparees » sans numero.

    Renvoie (attributions [(rid, numero, nom du fichier)], ambiguites a signaler [texte])."""
    dossier = dossier or DOSSIER
    racine = racine or etiquettes.DOSSIER_ETIQUETTES
    connus = {f["n_suivi"] for f in fiches if f.get("n_suivi")}
    attendues = [f for f in fiches if f.get("statut") == "préparée" and not f.get("n_suivi")]
    attributions, ambigus = [], []
    if not attendues or not dossier.is_dir():
        return attributions, ambigus
    for fichier in fichiers(dossier):
        par_numero: dict[str, list[dict]] = {}
        for p in pages(fichier):
            par_numero.setdefault(p["numero"], []).append(p)
        for numero, lot in par_numero.items():
            if numero in connus:
                continue
            texte = lot[0]["texte"]
            qui = [f for f in attendues if correspond(f, texte)]
            if len(qui) == 1:
                f = qui[0]
                try:
                    sous = etiquettes.SOUS_DOSSIERS.get(f.get("service", ""), "autres")
                    _copier(fichier, [p["index"] for p in lot], numero, racine / sous)
                except Exception:  # noqa: BLE001  la copie est un plus : le numero compte d'abord
                    pass
                attributions.append((int(f["etsy_receipt_id"]), numero, fichier.name))
                connus.add(numero)
                attendues.remove(f)
            elif len(qui) > 1 and (fichier.name, numero) not in _signales:
                _signales.add((fichier.name, numero))
                ambigus.append(f"Étiquette {numero} ({fichier.name}) : plusieurs commandes possibles "
                               f"({', '.join(str(f['etsy_receipt_id']) for f in qui)}), numéro à saisir à la main.")
    return attributions, ambigus
