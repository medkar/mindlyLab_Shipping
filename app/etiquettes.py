"""Copie des etiquettes Coliship au moment ou le Module Coliship les imprime, et reimpression.

Le Module Coliship ne garde aucune etiquette. Pour chaque colis, il recoit le PDF du
serveur, l'ecrit dans %TEMP%\\coliship-<n>.pdf, l'envoie a l'imprimante avec
PDFtoPrinter.exe, puis l'efface des que l'impression est lancee (code du module lu le
8 decembre 2026, fonction printPDFOnWindows). Il imprime dans l'ordre : etiquette, puis
CN23 et autres documents s'il y en a, et ecrit ensuite le numero du colis dans
%APPDATA%\\Module ColiShip\\store_<compte>\\print.json.

Tant que l'outil tourne, un fil surveille ces fichiers temporaires et en garde une copie.
Quand print.json change, les copies faites depuis la derniere fois sont rangees sous le
numero du colis : etiquettes/coliship/<colis>.pdf pour l'etiquette, <colis>-document-2.pdf,
etc. pour les documents suivants. Une copie qu'on ne sait pas attribuer reste dans
etiquettes/coliship/en-attente/. Les etiquettes Colissimo Pro et Delivengo lues dans
Telechargements (telechargements.py) vont dans etiquettes/colissimo-pro/ et etiquettes/delivengo/.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable

ICI = Path(__file__).parent
DOSSIER_ETIQUETTES = ICI.parent / "etiquettes"   # un sous-dossier par service
SOUS_DOSSIERS = {"coliship": "coliship", "colissimo_pro": "colissimo-pro", "delivengo": "delivengo"}
# Exemplaires imprimes (choix de Mehdi) : les fichiers gardent tous leurs feuillets, identiques,
# seuls les premiers partent a l'imprimante.
EXEMPLAIRES_DOUANE = 3     # CN23 : Coliship en donne 4
EXEMPLAIRES_PROFORMA = 2   # proforma : le modele en a 3


def dossier(service: str) -> Path:
    """Dossier des etiquettes conservees d'un service (coliship, colissimo_pro, delivengo)."""
    return DOSSIER_ETIQUETTES / SOUS_DOSSIERS.get(service, "autres")
MOTIF_TEMP = re.compile(r"^coliship-\d+\.pdf$", re.IGNORECASE)
MOTIF_COLIS = re.compile(r"^[A-Z0-9]{8,20}$")


def dossier_temp() -> Path:
    """Meme regle que le Module Coliship pour trouver le dossier temporaire."""
    return Path(os.environ.get("TEMP") or os.environ.get("TMP")
                or (os.environ.get("SystemRoot", r"C:\Windows") + r"\temp"))


def fichiers_print() -> list[Path]:
    base = Path(os.environ.get("APPDATA", "")) / "Module ColiShip"
    return sorted(base.glob("store_*/print.json")) if base.is_dir() else []


def module_coliship() -> Path | None:
    p = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Module ColiShip" / "Module ColiShip.exe"
    return p if p.is_file() else None


def module_coliship_ouvert() -> bool:
    if os.name != "nt":
        return False
    # Lu en octets : la sortie de tasklist est dans la page de code de la console (espace insécable
    # 0xFF dans « 33 336 Ko »). Décodée en UTF-8, elle plantait, la réponse était « fermé » et
    # l'outil relançait une deuxième copie du module, qui captait les impressions sans imprimer.
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq Module ColiShip.exe", "/NH"], capture_output=True,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    return b"Module ColiShip.exe" in (r.stdout or b"")


def lancer_module_coliship() -> str:
    """Au demarrage de l'outil : ouvre le Module ColiShip s'il ne l'est pas deja (il imprime les
    etiquettes Coliship et l'outil en garde une copie). Renvoie ce qui a ete fait, pour le journal."""
    exe = module_coliship()
    if not exe:
        return "Module ColiShip introuvable : pas lancé."
    try:
        if module_coliship_ouvert():
            return ""
        subprocess.Popen([str(exe)], cwd=str(exe.parent),
                         creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
        return "Module ColiShip lancé."
    except Exception as e:  # noqa: BLE001
        return f"Module ColiShip non lancé : {e}"


def outil_impression() -> Path | None:
    """PDFtoPrinter.exe livre avec le Module Coliship."""
    racine = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Module ColiShip" / "resources"
    for chemin in (racine / "app.asar.unpacked" / "dist" / "lib" / "win32" / "ia32" / "PDFtoPrinter.exe",
                   racine / "app.asar.unpacked" / "lib" / "win32" / "ia32" / "PDFtoPrinter.exe"):
        if chemin.exists():
            return chemin
    trouve = next(racine.glob("**/PDFtoPrinter.exe"), None) if racine.is_dir() else None
    return trouve


def _pdf_complet(data: bytes) -> bool:
    return data.startswith(b"%PDF") and b"%%EOF" in data[-2048:]


def colis_imprimes(chemin: Path) -> list[str]:
    """Numeros de colis de la derniere impression notee dans print.json, dans l'ordre."""
    brut = json.loads(chemin.read_text(encoding="utf-8"))
    data = brut.get("data")
    if isinstance(data, str):
        data = json.loads(data)
    sortie = []
    for r in (data or {}).get("printingResult") or []:
        n = str(r.get("colisId") or "").strip().upper()
        if MOTIF_COLIS.match(n) and n not in sortie:
            sortie.append(n)
    return sortie


# Numeros des colis que le Module Coliship a imprimes (lus dans print.json a chaque impression).
# print.json ne garde que la derniere impression : on les note ici, une ligne par colis. Sert a
# savoir qu'une etiquette Coliship UE est bien sortie (la carte passe alors en « Suivi a envoyer »).
def fichier_imprimes() -> Path:
    return DOSSIER_ETIQUETTES / SOUS_DOSSIERS["coliship"] / "imprimes-par-le-module.txt"


def noter_imprimes(colis: list[str]) -> None:
    deja = imprimes_module()
    nouveaux = [n for n in colis if n not in deja]
    if nouveaux:
        f = fichier_imprimes()
        f.parent.mkdir(parents=True, exist_ok=True)
        with open(f, "a", encoding="utf-8") as fh:
            fh.write("".join(n + "\n" for n in nouveaux))


def imprimes_module() -> set[str]:
    try:
        return {l.strip().upper() for l in fichier_imprimes().read_text(encoding="utf-8").splitlines() if l.strip()}
    except OSError:
        return set()


def imprime_par_le_module(numero: str | None) -> bool:
    """Etiquette Coliship sortie : numero note par le Module dans print.json. (Une copie dans
    etiquettes/coliship ne prouve rien : les etiquettes telechargees du site y sont rangees aussi.)"""
    n = (numero or "").strip().upper()
    return bool(n) and n in imprimes_module()


def _libre(chemin: Path) -> Path:
    """Ne remplace jamais un fichier existant : ajoute -copie-2, -copie-3..."""
    if not chemin.exists():
        return chemin
    k = 2
    while True:
        autre = chemin.with_name(f"{chemin.stem}-copie-{k}{chemin.suffix}")
        if not autre.exists():
            return autre
        k += 1


class Capteur:
    """Un appel a tour() fait un passage ; le fil de surveillance l'appelle en boucle."""

    def __init__(self, temp: Path, sortie: Path, trouver_print: Callable[[], list[Path]],
                 journal: Callable[[str], None] | None = None,
                 imprimes: Callable[[list[str]], None] | None = None):
        self.imprimes = imprimes
        self.temp = temp
        self.sortie = sortie
        self.attente = sortie / "en-attente"
        self.trouver_print = trouver_print
        self.journal = journal or (lambda texte: None)
        self.en_cours: dict[str, bytes | None] = {}   # fichier temporaire -> derniere lecture complete
        self.copies: list[Path] = []                  # copies pas encore attribuees a un colis
        self.dates_print = self._dates_print()
        self.a_attribuer = False
        self.compteur = 0

    def _dates_print(self) -> dict[Path, float]:
        dates = {}
        for p in self.trouver_print():
            try:
                dates[p] = p.stat().st_mtime
            except OSError:
                pass
        return dates

    def tour(self) -> None:
        presents = set()
        try:
            noms = [e.name for e in os.scandir(self.temp) if MOTIF_TEMP.match(e.name)]
        except OSError:
            noms = []
        for nom in noms:
            presents.add(nom)
            try:
                data = (self.temp / nom).read_bytes()
            except OSError:
                data = b""
            if _pdf_complet(data):
                self.en_cours[nom] = data
            else:
                self.en_cours.setdefault(nom, None)
        for nom in [n for n in self.en_cours if n not in presents]:
            data = self.en_cours.pop(nom)
            if data:
                self._garder(data)
            else:
                self.journal(f"Une étiquette Coliship a été effacée par le module avant d'avoir pu être copiée ({nom}).")
        dates = self._dates_print()
        if dates != self.dates_print:
            self.dates_print = dates
            self.a_attribuer = True
            if self.imprimes and dates:
                try:
                    self.imprimes(colis_imprimes(max(dates, key=dates.get)))
                except (OSError, ValueError) as e:
                    self.journal(f"print.json du Module Coliship illisible : {e}")
        if self.a_attribuer and not self.en_cours:
            self.a_attribuer = False
            self._attribuer()

    def _garder(self, data: bytes) -> None:
        self.attente.mkdir(parents=True, exist_ok=True)
        self.compteur += 1
        chemin = _libre(self.attente / f"{dt.datetime.now():%Y-%m-%d-%Hh%Mm%S}-{self.compteur}.pdf")
        chemin.write_bytes(data)
        self.copies.append(chemin)

    def _attribuer(self) -> None:
        if not self.copies:
            return
        plus_recent = max(self.dates_print, key=self.dates_print.get, default=None)
        try:
            colis = colis_imprimes(plus_recent) if plus_recent else []
        except (OSError, ValueError) as e:
            self.journal(f"print.json du Module Coliship illisible : {e}")
            return
        copies, k = self.copies, len(colis)
        if k == 0:
            return
        if k == 1:
            groupes = [copies]
        elif len(copies) % k == 0:
            n = len(copies) // k
            groupes = [copies[i * n:(i + 1) * n] for i in range(k)]
        else:
            self.journal(f"{len(copies)} étiquette(s) copiée(s) pour {k} colis : attribution impossible, "
                         f"elles restent dans etiquettes/coliship/en-attente.")
            self.copies = []
            return
        for numero, groupe in zip(colis, groupes):
            for i, copie in enumerate(groupe):
                nom = f"{numero}.pdf" if i == 0 else f"{numero}-document-{i + 1}.pdf"
                cible = _libre(self.sortie / nom)
                os.replace(copie, cible)
            self.journal(f"Étiquette du colis {numero} conservée ({cible.parent.name}/{numero}.pdf)")
        self.copies = []


def demarrer(journal: Callable[[str], None] | None = None, intervalle: float = 0.1) -> threading.Thread | None:
    """Lance la surveillance en arriere-plan (Windows seulement)."""
    if os.name != "nt":
        return None
    capteur = Capteur(dossier_temp(), dossier("coliship"), fichiers_print, journal, noter_imprimes)

    def boucle() -> None:
        while True:
            try:
                capteur.tour()
            except Exception as e:  # noqa: BLE001 - la surveillance ne doit jamais s'arreter
                print(f"  Copie des étiquettes Coliship : {e}")
                time.sleep(2)
            time.sleep(intervalle)

    fil = threading.Thread(target=boucle, name="etiquettes-coliship", daemon=True)
    fil.start()
    return fil


# ---------- consultation et reimpression ----------
def chemin(numero: str | None) -> Path | None:
    numero = (numero or "").strip().upper()
    if not MOTIF_COLIS.match(numero):
        return None
    for sous in list(SOUS_DOSSIERS.values()) + ["autres"]:
        p = DOSSIER_ETIQUETTES / sous / f"{numero}.pdf"
        if p.exists():
            return p
    return None


# ---------- mise au format 10 x 15 pour la VEVOR ----------
MM = 72 / 25.4
FORMAT_MM = (100.0, 150.0)
# Etiquette Colissimo Pro : page A4 a l'italienne, etiquette a gauche, preuve de depot a droite.
# Le cadre de l'etiquette est toujours au meme endroit (mesure le 8 decembre 2026 sur les 20
# etiquettes de Telechargements : traits a x = 19,9 et 120,0 mm, y = 31,9 et 152,0 mm depuis le
# coin haut gauche). On decoupe au ras de l'exterieur du trait ; le reste (reperes « Collez ici
# le ruban adhesif », preuve de depot) n'est pas imprime.
CADRE_COLISSIMO_PRO_MM = (19.75, 31.75, 120.15, 152.15)   # x0, y0, x1, y1 depuis le haut gauche


def _proche(a: float, b: float, tol: float = 4.0) -> bool:
    return abs(a - b) <= tol


def _taille_affichee_mm(page) -> tuple[float, float]:
    l, h = float(page.mediabox.width) / MM, float(page.mediabox.height) / MM
    return (h, l) if int(page.get("/Rotate") or 0) % 180 else (l, h)


def pages_documents(source: Path) -> list[int]:
    """Pages A4 en portrait du fichier : declaration en douane CN23 (Coliship hors UE, 4 exemplaires),
    a imprimer telles quelles sur l'imprimante A4. Les autres pages sont des etiquettes."""
    from pypdf import PdfReader
    sortie = []
    for i, page in enumerate(PdfReader(source).pages):
        l, h = _taille_affichee_mm(page)
        if _proche(l, 210) and _proche(h, 297):
            sortie.append(i)
    return sortie


def en_10x15(source: Path, cible: Path, pages: list[int] | None = None) -> int:
    """Ecrit dans cible une page de 100 x 150 mm par etiquette de source (pages : indices a garder,
    toutes par defaut). Renvoie le nombre de pages.
    A4 a l'italienne (Colissimo Pro) : seul le cadre de l'etiquette, a la largeur du papier.
    Autre format (Delivengo, Coliship) : page redressee, centree, reduite seulement si elle depasse."""
    from pypdf import PdfWriter, Transformation
    from pypdf.generic import RectangleObject

    lecteur, w = PdfWriter(clone_from=str(source)), PdfWriter()   # pypdf 7 : pages rattachees a un document
    largeur, hauteur = FORMAT_MM[0] * MM, FORMAT_MM[1] * MM
    for i, page in enumerate(lecteur.pages):
        if pages is not None and i not in pages:
            continue
        page.transfer_rotation_to_content()   # /Rotate 90 (Delivengo) : on travaille sur la page telle qu'affichee
        boite = page.mediabox
        l_mm, h_mm = float(boite.width) / MM, float(boite.height) / MM
        if _proche(l_mm, 297) and _proche(h_mm, 210):
            x0, y0, x1, y1 = CADRE_COLISSIMO_PRO_MM
            cadre = RectangleObject((float(boite.left) + x0 * MM, float(boite.top) - y1 * MM,
                                     float(boite.left) + x1 * MM, float(boite.top) - y0 * MM))
        else:
            cadre = RectangleObject(boite)
        # pypdf decoupe la page fusionnee a sa trimbox : rien hors du cadre n'est imprime
        page.mediabox = page.cropbox = page.trimbox = cadre
        cl, ch = float(cadre.width), float(cadre.height)
        echelle = min(largeur / cl, hauteur / ch)
        if not _proche(l_mm, 297):
            echelle = min(echelle, 1.0)   # une etiquette deja petite n'est jamais agrandie
        dx = (largeur - cl * echelle) / 2 - float(cadre.left) * echelle
        dy = (hauteur - ch * echelle) / 2 - float(cadre.bottom) * echelle
        neuve = w.add_blank_page(width=largeur, height=hauteur)
        neuve.merge_transformed_page(page, Transformation().scale(echelle).translate(dx, dy))
    with open(cible, "wb") as fh:
        w.write(fh)
    return len(w.pages)


def imprimer_etiquette(fichier: Path, imprimante: str, imprimante_documents: str | None = None) -> int:
    """Etiquette de n'importe quel service sur l'imprimante thermique, en 10 x 15. Les pages A4 en
    portrait du meme fichier (CN23 de Coliship hors UE) partent telles quelles sur imprimante_documents.
    Renvoie le nombre de pages de documents imprimees."""
    import tempfile
    from pypdf import PdfReader, PdfWriter

    docs_fichier = pages_documents(fichier)
    docs = docs_fichier[:EXEMPLAIRES_DOUANE]
    if docs and not imprimante_documents:
        raise RuntimeError("déclaration en douane présente, mais pas d'imprimante A4 indiquée")
    tous = range(len(PdfReader(fichier).pages))
    etiq = [i for i in tous if i not in docs_fichier]
    temporaires = []
    try:
        if etiq:
            fd, nom = tempfile.mkstemp(prefix="etiquette-10x15-", suffix=".pdf"); os.close(fd)
            temporaires.append(Path(nom))
            en_10x15(fichier, temporaires[-1], etiq)
            imprimer(temporaires[-1], imprimante)
        if docs:
            fd, nom = tempfile.mkstemp(prefix="douane-a4-", suffix=".pdf"); os.close(fd)
            temporaires.append(Path(nom))
            extraire(fichier, docs, temporaires[-1])
            imprimer(temporaires[-1], imprimante_documents)
        return len(docs)
    finally:
        for t in temporaires:
            t.unlink(missing_ok=True)


def fichiers_douane(numero: str | None) -> list[Path]:
    """Declarations en douane (A4) rangees a cote de l'etiquette. Depuis l'installation du Module Coliship
    (7 decembre), « Tout imprimer » sur le site ne telecharge plus de PDF : il passe par le Module, qui
    imprime l'etiquette mais pas la CN23 (vu en reel le 14 decembre : il la dit imprimee, rien n'arrive sur
    aucune imprimante). L'outil a copie les deux ; la CN23 est dans <colis>-document-2.pdf."""
    p = chemin(numero)
    return [d for d in sorted(p.parent.glob(f"{p.stem}-document-*.pdf")) if "-copie-" not in d.stem and pages_documents(d)] if p else []


def imprimer_colis(numero: str, imprimante: str, imprimante_documents: str, sans_etiquette: bool = False) -> int:
    """Etiquette d'un colis et sa declaration en douane, que celle-ci soit dans le meme fichier (PDF
    telecharge du site) ou a part (copie du Module Coliship). sans_etiquette : la declaration seule.
    Renvoie le nombre de pages de declaration imprimees."""
    import tempfile
    p = chemin(numero)
    if not p:
        raise RuntimeError("étiquette non conservée")
    n = 0 if sans_etiquette else imprimer_etiquette(p, imprimante, imprimante_documents)
    for source in ([p] if sans_etiquette and pages_documents(p) else []) + fichiers_douane(numero):
        pages = pages_documents(source)[:max(0, EXEMPLAIRES_DOUANE - n)]
        if not pages:
            continue
        fd, nom = tempfile.mkstemp(prefix="douane-a4-", suffix=".pdf"); os.close(fd)
        tmp = Path(nom)
        try:
            extraire(source, pages, tmp)
            imprimer(tmp, imprimante_documents)
        finally:
            tmp.unlink(missing_ok=True)
        n += len(pages)
    return n


def extraire(fichier: Path, pages: list[int], cible: Path) -> None:
    """Copie du PDF reduite aux pages donnees (formulaire et rotation conserves)."""
    from pypdf import PdfWriter
    w = PdfWriter(clone_from=str(fichier))
    for i in sorted(set(range(len(w.pages))) - set(pages), reverse=True):
        w.remove_page(i)
    with open(cible, "wb") as fh:
        w.write(fh)


def imprimer_proforma(fichier: Path, imprimante: str) -> int:
    """Les EXEMPLAIRES_PROFORMA premiers feuillets de la proforma. Renvoie le nombre imprime."""
    import tempfile
    from pypdf import PdfReader
    n = min(EXEMPLAIRES_PROFORMA, len(PdfReader(str(fichier)).pages))
    fd, nom = tempfile.mkstemp(prefix="proforma-", suffix=".pdf"); os.close(fd)
    tmp = Path(nom)
    try:
        extraire(fichier, list(range(n)), tmp)
        imprimer(tmp, imprimante)
    finally:
        tmp.unlink(missing_ok=True)
    return n


# ---------- planches d'autocollants Avery J8163 : mentions a coller sur la boite ----------
# A4 portrait, 2 colonnes x 7 lignes d'etiquettes de 99,1 x 38,1 mm, numerotees comme Mehdi les
# compte : 1-2 sur la premiere ligne, 3-4 sur la deuxieme... Marges du gabarit Avery habituel
# (le meme que la L7163), pas trouvees sur une source officielle : a verifier avec l'essai de planche.
PLANCHE = {"colonnes": 2, "lignes": 7, "largeur": 99.1, "hauteur": 38.1,
           "marge_haut": 15.15, "marge_gauche": 4.65, "pas_x": 101.6, "pas_y": 38.1}
CASES_PLANCHE = PLANCHE["colonnes"] * PLANCHE["lignes"]
# Mehdi glisse la planche tete-beche dans le bac arriere (essai du 11 decembre : sa case 1 sortait sur la
# case 14) : la page entiere est tournee de 180 degres a l'impression, texte compris, pour que ses
# numeros et le sens de lecture restent les siens. Le gabarit est symetrique, le calage ne bouge pas.
PLANCHE_RETOURNEE = True


def case_xy(case: int) -> tuple[float, float]:
    """Coin haut gauche de la case (1 a 14), en mm depuis le coin haut gauche de la feuille."""
    i = case - 1
    return (PLANCHE["marge_gauche"] + (i % PLANCHE["colonnes"]) * PLANCHE["pas_x"],
            PLANCHE["marge_haut"] + (i // PLANCHE["colonnes"]) * PLANCHE["pas_y"])


def _pdf_planche():
    from fpdf import FPDF
    from .facture_pro import POLICES
    p = FPDF(unit="mm", format="A4")
    p.set_auto_page_break(False)
    p.set_margins(0, 0, 0)
    p.add_font("Inter", "", str(POLICES / "Inter-Regular.ttf"))
    p.add_font("Inter", "B", str(POLICES / "Inter-Bold.ttf"))
    p.add_page()
    return p


def _retourner(cible: Path) -> None:
    """Tourne la page de 180 degres dans son contenu (pas seulement l'affichage)."""
    if not PLANCHE_RETOURNEE:
        return
    from pypdf import PdfWriter, Transformation
    w = PdfWriter(clone_from=str(cible))
    for page in w.pages:
        l, h = float(page.mediabox.width), float(page.mediabox.height)
        page.add_transformation(Transformation().rotate(180).translate(l, h))
    with open(cible, "wb") as fh:
        w.write(fh)


def planche_pdf(mentions: list[tuple[int, list[str], str]], cible: Path) -> None:
    """Une page A4 : chaque mention (case, lignes a coller, nom du destinataire) dans sa case.
    Les autres cases restent blanches (deja decollees ou gardees pour la suite)."""
    p = _pdf_planche()
    L, H, bord = PLANCHE["largeur"], PLANCHE["hauteur"], 5.0
    for case, lignes, nom in mentions:
        x, y = case_xy(case)
        lignes = [l for l in lignes if l] or [""]
        taille = 18.0
        while taille > 7:   # le plus gros texte qui tient dans la case
            p.set_font("Inter", "B", taille)
            haut = len(lignes) * taille * 0.42
            if max(p.get_string_width(l) for l in lignes) <= L - 2 * bord and haut <= H - 2 * bord - 5:
                break
            taille -= 0.5
        p.set_font("Inter", "B", taille)
        interligne = taille * 0.42
        y0 = y + (H - 5 - len(lignes) * interligne) / 2
        for k, l in enumerate(lignes):
            p.set_xy(x + bord, y0 + k * interligne)
            p.cell(L - 2 * bord, interligne, l, align="C")
        if nom:
            p.set_font("Inter", "", 7.5)
            p.set_xy(x + bord, y + H - bord - 3)
            p.cell(L - 2 * bord, 3, nom, align="C")
    p.output(str(cible))
    _retourner(cible)


def planche_essai_pdf(cible: Path) -> None:
    """Contour et numero de chaque case, a imprimer sur une feuille blanche et a poser sur une
    planche contre la lumiere pour verifier que les cases tombent juste."""
    p = _pdf_planche()
    p.set_draw_color(0, 0, 0)
    p.set_line_width(0.2)
    for case in range(1, CASES_PLANCHE + 1):
        x, y = case_xy(case)
        p.rect(x, y, PLANCHE["largeur"], PLANCHE["hauteur"])
        p.set_font("Inter", "B", 20)
        p.set_xy(x, y + PLANCHE["hauteur"] / 2 - 5)
        p.cell(PLANCHE["largeur"], 10, str(case), align="C")
    p.set_font("Inter", "", 8)
    p.set_xy(10, 4)
    p.cell(190, 5, "Essai de planche Avery J8163 : poser sur une planche, contre la lumière. "
                   "Les cadres doivent tomber sur les étiquettes.", align="C")
    p.output(str(cible))
    _retourner(cible)


def imprimer_planche(mentions: list[tuple[int, list[str], str]], imprimante: str, essai: bool = False) -> None:
    import tempfile
    fd, nom = tempfile.mkstemp(prefix="planche-", suffix=".pdf"); os.close(fd)
    tmp = Path(nom)
    try:
        planche_essai_pdf(tmp) if essai else planche_pdf(mentions, tmp)
        imprimer(tmp, imprimante)
    finally:
        tmp.unlink(missing_ok=True)


def imprimer(fichier: Path, imprimante: str) -> None:
    """Envoie le PDF a l'imprimante, de la meme facon que le Module Coliship."""
    outil = outil_impression()
    if not outil:
        raise RuntimeError("PDFtoPrinter.exe introuvable dans le dossier du Module Coliship.")
    options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    r = subprocess.run([str(outil), str(fichier), imprimante], capture_output=True, timeout=90, **options)
    if r.returncode != 0:
        detail = (r.stderr or r.stdout or b"").decode("utf-8", "replace").strip()
        raise RuntimeError(f"l'impression a échoué (code {r.returncode}){' : ' + detail if detail else ''}")
