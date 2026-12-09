"""Rendu d'un cube : SVG de la feuille → JPG d'impression et PNG de découpe.

Un « dessin » est une fonction dessin(face, encre, fond) qui renvoie le SVG d'une
face (coordonnées de la feuille, voir gabarit.py). Le rendu pose le fond de
chaque face, découpe le dessin aux 9 carrés arrondis et assemble la feuille.
"""
import base64
import io
import json
import os
import re
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
_LIB = Path(os.environ.get("LOCALAPPDATA", "")) / "mindly-expeditions" / "atelier-lib"
if _LIB.is_dir() and str(_LIB) not in sys.path:
    sys.path.insert(0, str(_LIB))

import resvg_py  # noqa: E402
from PIL import Image  # noqa: E402

import gabarit as G  # noqa: E402

# Un coloris : (6 couleurs de fond, couleur du trait), par face de la feuille (0 à 5).
# Le trait est une couleur pour tout le cube, ou une liste de 6 (une par face).
# Classique : palette mesurée sur les feuilles de Mehdi (1-PI/V2/classic.jpg, identique
# sur ses autres modèles) : blanc, bleu, orange, vert, jaune, rouge.
PALETTE_CLASSIQUE = ["#ffffff", "#124eea", "#ff6400", "#00bb00", "#ffff00", "#ff0000"]
NOIR, BLANC = "#000000", "#ffffff"
COLORIS = {
    "noir": ([NOIR] * 6, BLANC),
    "blanc": ([BLANC] * 6, NOIR),
    # Comme ses feuilles blackAndWhite : faces 0, 1, 2 noires, faces 3, 4, 5 blanches.
    "noir-et-blanc": ([NOIR] * 3 + [BLANC] * 3, [BLANC] * 3 + [NOIR] * 3),
    # Comme ses feuilles blackClassic : fond noir, trait de la couleur classique de la face.
    "noir-classique": ([NOIR] * 6, PALETTE_CLASSIQUE),
    "classique": (PALETTE_CLASSIQUE, NOIR),
}
CUBES = ("noir", "blanc")   # couleur du plastique du cube

# Polices de Windows, polices installées pour Mehdi seul, polices posées dans l'atelier.
POLICES = [r"C:\Windows\Fonts", os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Fonts"),
           str(ICI / "ressources" / "polices")]


def logo(cx, cy, taille, couleur):
    """Logo Mindly Lab (version verticale) centré en cx, cy, de hauteur taille."""
    src = (ICI / "ressources" / "logo.svg").read_text(encoding="utf-8")
    corps = src[src.index(">", src.index("<svg")) + 1:src.rindex("</svg>")]
    corps = re.sub(r'fill="#1C1C1C"', f'fill="{couleur}"', corps)
    l, h = 327.057, 330.449
    k = taille / h
    return (f'<g transform="translate({cx - l * k / 2:.1f},{cy - h * k / 2:.1f}) '
            f'scale({k:.4f})">{corps}</g>')


DEBORD = 22   # aperçu : marge autour de chaque face, sous la moitié de l'espace entre faces (48 px)


def feuille(dessin, coloris, decoupe=True, palettes=None):
    """SVG de la feuille. decoupe=False (aperçu 3D) : pas de blanc entre les carrés,
    le fond et le dessin continuent dans les espaces et un peu autour de la face,
    pour qu'aucun blanc ne déborde sur le bord des autocollants en 3D."""
    fonds, encre = (palettes or COLORIS)[coloris]
    encres = list(encre) if isinstance(encre, (list, tuple)) else [encre] * 6
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" '
             f'xmlns:xlink="http://www.w3.org/1999/xlink" '
             f'width="{G.LARGEUR}" height="{G.HAUTEUR}" '
             f'viewBox="0 0 {G.LARGEUR} {G.HAUTEUR}"><defs>']
    for f in range(6):
        if decoupe:
            forme = G.chemin_carres(f)
        else:
            x, y, l, h = G.cadre_face(f)
            forme = (f'<rect x="{x - DEBORD}" y="{y - DEBORD}" '
                     f'width="{l + 2 * DEBORD}" height="{h + 2 * DEBORD}"/>')
        parts.append(f'<clipPath id="c{f}">{forme}</clipPath>')
    parts.append('</defs><rect width="100%" height="100%" fill="#fff"/>')
    for f in range(6):
        x, y, l, h = G.cadre_face(f)
        parts.append(f'<g clip-path="url(#c{f})">'
                     f'<rect x="{x - DEBORD}" y="{y - DEBORD}" width="{l + 2 * DEBORD}" '
                     f'height="{h + 2 * DEBORD}" fill="{fonds[f]}"/>'
                     f'{dessin(f, encres[f], fonds[f])}</g>')
    parts.append("</svg>")
    return "".join(parts)


def png(svg):
    return bytes(resvg_py.svg_to_bytes(svg_string=svg, font_dirs=POLICES))


def enregistrer(dessin, nom, coloris=("classique", "noir"), dossier=None, palettes=None, cube="noir"):
    """Feuilles d'impression (JPG), gabarit (PNG) et aperçu 3D d'un dessin.

    coloris : un nom ou une liste de noms (le premier s'affiche en premier).
    palettes : coloris propres au dessin, {nom: ([6 fonds], encre ou [6 encres])}, en plus de COLORIS.
    cube : couleur du plastique sur lequel l'aperçu 3D s'ouvre, "noir" ou "blanc".
    """
    if isinstance(coloris, str):
        coloris = [coloris]
    if cube not in CUBES:
        raise ValueError(f'CUBE vaut "noir" ou "blanc", pas {cube!r}')
    palettes = {**COLORIS, **(palettes or {})}
    for c in coloris:
        if c not in palettes:
            raise ValueError(f"Coloris inconnu : {c!r}. Fournis : {', '.join(COLORIS)} ; "
                             f"les autres se définissent dans PALETTES.")
        if not re.fullmatch(r"[\w-]+", c):
            raise ValueError(f"Nom de coloris {c!r} : lettres, chiffres et tirets seulement (c'est un nom de fichier).")
    dossier = Path(dossier) if dossier else ICI / "sorties" / nom
    dossier.mkdir(parents=True, exist_ok=True)
    fichiers = []
    for c in coloris:
        svg = feuille(dessin, c, palettes=palettes)
        (dossier / f"{c}.svg").write_text(svg, encoding="utf-8")
        im = Image.open(io.BytesIO(png(svg))).convert("RGB")
        chemin = dossier / f"{c}.jpg"
        im.save(chemin, quality=95, dpi=(G.DPI, G.DPI))
        fichiers.append(chemin)
    im = Image.open(io.BytesIO(png(G.svg_gabarit())))
    im.save(dossier / "gabarit decoupe.png", dpi=(G.DPI, G.DPI))
    fichiers.append(dossier / "gabarit decoupe.png")
    fichiers.append(apercu(dossier, dessin, coloris, palettes, nom, cube))
    return fichiers


# Face de la feuille (0 à 5) → face du cube, chaque dessin posé à l'endroit
# (voir apercu/cube.js pour le sens de chaque face). Blanc dessus, jaune dessous,
# bleu devant, rouge à droite, vert derrière, orange à gauche.
FACES_CUBE = ["U", "F", "L", "B", "D", "R"]
LARGEUR_APERCU = 3000


def apercu(dossier, dessin, coloris, palettes=None, nom=None, cube="noir"):
    """Aperçu 3D du dessin : apercu.html (double-clic) + apercu.js (feuilles en image).

    Les images sont dans un script et non en fichiers : Chrome refuse les images
    locales dans une scène WebGL quand la page est ouverte en double-clic.
    """
    feuilles = {}
    for c in coloris:
        svg = feuille(dessin, c, decoupe=False, palettes=palettes)
        im = Image.open(io.BytesIO(bytes(resvg_py.svg_to_bytes(
            svg_string=svg, font_dirs=POLICES, width=LARGEUR_APERCU)))).convert("RGB")
        tampon = io.BytesIO()
        im.save(tampon, "JPEG", quality=90)
        feuilles[c] = "data:image/jpeg;base64," + base64.b64encode(tampon.getvalue()).decode()
    carres = {}
    for f in range(6):
        carres[FACES_CUBE[f]] = [[[x / G.LARGEUR, y / G.HAUTEUR, l / G.LARGEUR, h / G.HAUTEUR]
                                  for col in range(3) for (x, y, l, h) in [G.carre(f, col, ligne)]]
                                 for ligne in range(3)]
    donnees = {"nom": nom or dossier.name, "feuilles": feuilles, "carres": carres, "cube": cube}
    (dossier / "apercu.js").write_text("Cube.poserDesign(" + json.dumps(donnees) + ");\n", encoding="utf-8")
    page = (ICI / "apercu" / "cube.html").read_text(encoding="utf-8")
    racine = os.path.relpath(ICI, dossier).replace(os.sep, "/")      # dossier de l'atelier, vu d'ici
    page = page.replace('src="../ressources/', f'src="{racine}/ressources/')
    page = page.replace('<script src="cube.js"></script>',
                        f'<script src="{racine}/apercu/cube.js"></script>\n<script src="apercu.js"></script>')
    chemin = dossier / "apercu.html"
    chemin.write_text(page, encoding="utf-8")
    return chemin
