"""Géométrie de la feuille d'autocollants, mesurée sur le gabarit de Mehdi.

Fichier de référence : 1-RUBIK'S CUBES/1-PI/V2/gabarit decoupe.png
(5000 × 3338 px à 770,6614 dpi, soit environ 164,8 × 110,0 mm).
6 faces de 3 × 3 carrés : 3 faces par ligne, 2 lignes.
Carré : 527 ou 528 px (17,4 mm), espace dans une face : 25 ou 26 px (0,8 mm),
coins arrondis d'environ 41 px (1,35 mm).

Tout est en pixels de la feuille finale : un dessin fait dans ces coordonnées
tombe pile sur le gabarit, sans mise à l'échelle.
"""

LARGEUR, HAUTEUR = 5000, 3338
DPI = 770.6614
RAYON = 41

# Bords mesurés des carrés (début, fin inclus) : colonnes puis lignes de la feuille.
_X = [(0, 526), (552, 1079), (1105, 1631),
      (1687, 2214), (2240, 2766), (2792, 3319),
      (3368, 3894), (3920, 4447), (4473, 4999)]
_Y = [(0, 526), (553, 1080), (1107, 1633),
      (1704, 2230), (2257, 2784), (2811, 3337)]


def carre(face, col, ligne):
    """Rectangle (x, y, l, h) du carré col, ligne (0 à 2) de la face 0 à 5.

    Faces numérotées de gauche à droite puis de haut en bas :
    0 1 2 sur la première ligne, 3 4 5 sur la seconde.
    """
    x0, x1 = _X[(face % 3) * 3 + col]
    y0, y1 = _Y[(face // 3) * 3 + ligne]
    return x0, y0, x1 - x0 + 1, y1 - y0 + 1


def centre(face, col, ligne):
    """Centre du carré, en pixels de la feuille."""
    x, y, l, h = carre(face, col, ligne)
    return x + l / 2, y + h / 2


def cadre_face(face):
    """Rectangle (x, y, l, h) qui englobe les 9 carrés de la face."""
    x, y, _, _ = carre(face, 0, 0)
    x2, y2, l, h = carre(face, 2, 2)
    return x, y, x2 + l - x, y2 + h - y


def carres(face):
    for ligne in range(3):
        for col in range(3):
            yield col, ligne, carre(face, col, ligne)


def chemin_carres(face):
    """Les 9 carrés arrondis de la face, en éléments SVG <rect>."""
    return "".join(
        f'<rect x="{x}" y="{y}" width="{l}" height="{h}" rx="{RAYON}"/>'
        for _, _, (x, y, l, h) in carres(face))


def svg_gabarit():
    """Gabarit de découpe : carrés noirs sur fond transparent."""
    corps = "".join(chemin_carres(f) for f in range(6))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{LARGEUR}" '
            f'height="{HAUTEUR}" viewBox="0 0 {LARGEUR} {HAUTEUR}">'
            f'<g fill="#000">{corps}</g></svg>')
