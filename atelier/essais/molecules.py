"""Essai : les groupes fonctionnels (d'après le modèle de Mehdi), redessinés en SVG.

Une face = une molécule. Atomes au centre des carrés, liaisons qui traversent
les espaces entre carrés, nom de la famille en diagonale dans un carré libre,
logo dans un carré libre de la dernière face.

Lancer : python atelier/essais/molecules.py
"""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import gabarit as G  # noqa: E402
import rendu  # noqa: E402

POLICE = "Segoe Print"
TAILLE_ATOME = 330
TRAIT = 22
RETRAIT = 135        # distance entre le centre d'un atome et le bout de sa liaison
ECART_DOUBLE = 34    # écart entre les deux traits d'une liaison double

# Pour chaque face : atomes {nom: (col, ligne, texte)}, liaisons (a, b, ordre),
# étiquette (col, ligne, lignes de texte), logo (col, ligne) éventuel.
MOLECULES = [
    {"atomes": {"O1": (1, 0, "O"), "C": (1, 1, "C"), "R": (0, 1, "R"),
                "O2": (1, 2, "O"), "H": (2, 2, "H")},
     "liaisons": [("C", "O1", 2), ("R", "C", 1), ("C", "O2", 1), ("O2", "H", 1)],
     "etiquette": (2, 0, ["CARBOXYLIC", "ACID"])},
    {"atomes": {"O1": (1, 0, "O"), "C": (1, 1, "C"), "R": (0, 1, "R"),
                "O2": (1, 2, "O"), "R2": (2, 2, "R′")},
     "liaisons": [("C", "O1", 2), ("R", "C", 1), ("C", "O2", 1), ("O2", "R2", 1)],
     "etiquette": (2, 0, ["ESTERS"])},
    {"atomes": {"O": (0, 0, "O"), "C": (0, 1, "C"), "N": (1, 1, "N"),
                "R": (0, 2, "R"), "H": (2, 0, "H"), "R2": (2, 2, "R′")},
     "liaisons": [("C", "O", 2), ("C", "N", 1), ("C", "R", 1), ("N", "H", 1),
                  ("N", "R2", 1)],
     "etiquette": (1, 0, ["AMIDES"])},
    {"atomes": {"R": (0, 1, "R"), "C": (1, 1, "C"), "H": (2, 1, "H"),
                "O": (1, 2, "O")},
     "liaisons": [("R", "C", 1), ("C", "H", 1), ("C", "O", 2)],
     "etiquette": (1, 0, ["ALDEHYDES"])},
    {"atomes": {"R": (0, 1, "R"), "C": (1, 1, "C"), "R2": (2, 1, "R′"),
                "O": (1, 2, "O")},
     "liaisons": [("R", "C", 1), ("C", "R2", 1), ("C", "O", 2)],
     "etiquette": (1, 0, ["KETONES"])},
    {"atomes": {"R": (0, 1, "R"), "O": (1, 1, "O"), "H": (2, 1, "H")},
     "liaisons": [("R", "O", 1), ("O", "H", 1)],
     "etiquette": (1, 0, ["ALCOHOLS"]),
     "logo": (1, 2)},
]


def texte(x, y, contenu, taille, encre, rotation=0, poids="bold"):
    # Ligne de base décalée d'un tiers de la taille : texte centré sur (x, y).
    rot = f' transform="rotate({rotation} {x:.1f} {y:.1f})"' if rotation else ""
    return (f'<text x="{x:.1f}" y="{y + taille * 0.33:.1f}" font-family="{POLICE}" '
            f'font-weight="{poids}" font-size="{taille}" fill="{encre}" '
            f'text-anchor="middle"{rot}>{contenu}</text>')


def liaison(a, b, ordre, encre):
    (x1, y1), (x2, y2) = a, b
    d = math.hypot(x2 - x1, y2 - y1)
    ux, uy = (x2 - x1) / d, (y2 - y1) / d
    x1, y1, x2, y2 = x1 + ux * RETRAIT, y1 + uy * RETRAIT, x2 - ux * RETRAIT, y2 - uy * RETRAIT
    decalages = [0] if ordre == 1 else [-ECART_DOUBLE / 2, ECART_DOUBLE / 2]
    return "".join(
        f'<line x1="{x1 - uy * k:.1f}" y1="{y1 + ux * k:.1f}" '
        f'x2="{x2 - uy * k:.1f}" y2="{y2 + ux * k:.1f}" stroke="{encre}" '
        f'stroke-width="{TRAIT}" stroke-linecap="round"/>'
        for k in decalages)


def dessin(face, encre, fond=None):
    m = MOLECULES[face]
    pos = {k: G.centre(face, c, l) for k, (c, l, _) in m["atomes"].items()}
    parts = [liaison(pos[a], pos[b], o, encre) for a, b, o in m["liaisons"]]
    for k, (_, _, t) in m["atomes"].items():
        parts.append(texte(*pos[k], t, TAILLE_ATOME, encre))
    c, l, lignes = m["etiquette"]
    if len(lignes) == 1:
        parts.append(texte(*G.centre(face, c, l), lignes[0], 105, encre, 45))
    else:
        # Deux mots : le premier en diagonale dans ce carré, le second en dessous.
        parts.append(texte(*G.centre(face, c, l), lignes[0], 88, encre, 45))
        parts.append(texte(*G.centre(face, c, l + 1), lignes[1], 105, encre, 45))
    if "logo" in m:
        parts.append(rendu.logo(*G.centre(face, *m["logo"]), 430, encre))
    return "".join(parts)


if __name__ == "__main__":
    for f in rendu.enregistrer(dessin, "molecules"):
        print(f)
