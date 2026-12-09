"""Essai : cube « Musique », thème surprise (hors sciences).

Une face = un objet de la musique, dessiné sur toute la face et coupé par les
9 carrés : il ne se lit en entier que sur le cube résolu.
  0 blanc  : disque vinyle, logo sur l'étiquette (carré du centre)
  1 bleu   : clavier de piano
  2 orange : partition (Hymne à la joie, une portée par rangée de carrés)
  3 vert   : cassette audio
  4 jaune  : égaliseur
  5 rouge  : forme d'onde du morceau en cours

Lancer : python atelier/essais/musique.py
"""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import gabarit as G  # noqa: E402
import rendu  # noqa: E402

POLICE = "Bahnschrift"


def texte(x, y, t, taille, encre, ancre="middle", poids=600, espacement=0, opacite=1):
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-family="{POLICE}" font-weight="{poids}" '
            f'font-size="{taille}" fill="{encre}" text-anchor="{ancre}" '
            f'letter-spacing="{espacement}" fill-opacity="{opacite}">{t}</text>')


def vinyle(f, encre, fond):
    x, y, l, h = G.cadre_face(f)
    cx, cy = G.centre(f, 1, 1)
    p = [f'<circle cx="{cx}" cy="{cy}" r="{l * 0.47:.0f}" fill="{encre}"/>']
    # Sillons : cercles fins couleur du fond, plus serrés vers l'extérieur.
    r = 300
    while r < l * 0.455:
        p.append(f'<circle cx="{cx}" cy="{cy}" r="{r:.0f}" fill="none" stroke="{fond}" '
                 f'stroke-width="3" stroke-opacity="0.32"/>')
        r += 17 if r < 520 else 12
    # Deux plages plus marquées, comme entre deux morceaux.
    for r in (430, 610):
        p.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{fond}" '
                 f'stroke-width="9" stroke-opacity="0.55"/>')
    # Reflet.
    p.append(f'<path d="M {cx - 520:.0f} {cy - 420:.0f} A 670 670 0 0 1 {cx + 120:.0f} {cy - 660:.0f}" '
             f'fill="none" stroke="{fond}" stroke-width="26" stroke-opacity="0.18" stroke-linecap="round"/>')
    p.append(f'<circle cx="{cx}" cy="{cy}" r="240" fill="{fond}"/>')
    p.append(f'<circle cx="{cx}" cy="{cy}" r="222" fill="none" stroke="{encre}" stroke-width="5"/>')
    p.append(rendu.logo(cx, cy - 8, 255, encre))
    return "".join(p)


def piano(f, encre, fond):
    x, y, l, h = G.cadre_face(f)
    w = l / 9                                        # 9 touches : 3 par carré, aucune coupée
    p = []
    for i in range(1, 9):
        p.append(f'<line x1="{x + i * w:.1f}" y1="{y}" x2="{x + i * w:.1f}" y2="{y + h}" '
                 f'stroke="{encre}" stroke-width="12"/>')
    for i in (0, 1, 3, 4, 5, 7):                    # touches noires après do, ré, fa, sol, la, do
        bx = x + (i + 1) * w - w * 0.3
        p.append(f'<rect x="{bx:.1f}" y="{y - 40}" width="{w * 0.6:.1f}" height="{h * 0.6 + 40:.1f}" '
                 f'rx="16" fill="{encre}"/>')
    for i, n in enumerate(["C", "D", "E", "F", "G", "A", "B", "C", "D"]):
        p.append(texte(x + (i + 0.5) * w, y + h - 95, n, 86, encre, poids=500, opacite=0.85))
    return "".join(p)


# Hymne à la joie (Beethoven) : hauteur par rapport au mi4 (ligne du bas), durée en temps.
MELODIE = [
    [(0, 1), (0, 1), (1, 1), (2, 1), "|", (2, 1), (1, 1), (0, 1), (-1, 1)],
    [(-2, 1), (-2, 1), (-1, 1), (0, 1), "|", (0, 1.5), (-1, 0.5), (-1, 2)],
    [(-2, 1), (-2, 1), (-1, 1), (0, 1), "|", (-1, 1.5), (-2, 0.5), (-2, 2)],
]


def hors_espace(f, xt, marge=45):
    """Décale une note qui tomberait dans un espace entre deux carrés."""
    for col in (0, 1):
        x0, _, l0, _ = G.carre(f, col, 0)
        x1, _, _, _ = G.carre(f, col + 1, 0)
        g0, g1 = x0 + l0, x1                          # l'espace entre les deux carrés
        if g0 - marge < xt < g1 + marge + 30:        # + 30 : la hampe à droite de la tête
            return g0 - marge if xt < (g0 + g1) / 2 else g1 + marge
    return xt


def partition(f, encre, fond):
    x, y, l, h = G.cadre_face(f)
    INT = 44                                          # écart entre deux lignes de la portée
    p = []
    for rang, mesures in enumerate(MELODIE):
        _, yc = G.centre(f, 1, rang)
        yc += 20
        bas = yc + 2 * INT
        for k in range(5):
            yl = yc + (k - 2) * INT
            p.append(f'<line x1="{x + 20}" y1="{yl}" x2="{x + l - 20}" y2="{yl}" '
                     f'stroke="{encre}" stroke-width="7"/>')
        p.append(f'<text x="{x + 40}" y="{yc + 112}" font-family="Segoe UI Symbol" font-size="330" '
                 f'fill="{encre}">\U0001D11E</text>')
        temps = sum(n[1] for n in mesures if n != "|")
        x0, x1 = x + 300, x + l - 60
        pas = (x1 - x0) / temps
        t = 0
        for n in mesures:
            xn = x0 + t * pas
            if n == "|":
                p.append(f'<line x1="{xn - pas * 0.2:.1f}" y1="{yc - 2 * INT}" x2="{xn - pas * 0.2:.1f}" '
                         f'y2="{bas}" stroke="{encre}" stroke-width="7"/>')
                continue
            hauteur, duree = n
            xt = hors_espace(f, xn + pas * 0.35)
            yt = bas - hauteur * INT / 2
            if hauteur <= -2:                         # do4 : petite ligne supplémentaire
                p.append(f'<line x1="{xt - 50:.1f}" y1="{bas + INT}" x2="{xt + 50:.1f}" y2="{bas + INT}" '
                         f'stroke="{encre}" stroke-width="7"/>')
            plein = duree < 2
            p.append(f'<ellipse cx="{xt:.1f}" cy="{yt:.1f}" rx="30" ry="22" '
                     f'transform="rotate(-22 {xt:.1f} {yt:.1f})" '
                     + (f'fill="{encre}"/>' if plein else f'fill="none" stroke="{encre}" stroke-width="9"/>'))
            p.append(f'<line x1="{xt + 27:.1f}" y1="{yt - 6:.1f}" x2="{xt + 27:.1f}" y2="{yt - 165:.1f}" '
                     f'stroke="{encre}" stroke-width="7"/>')
            if duree == 1.5:                          # noire pointée
                p.append(f'<circle cx="{xt + 62:.1f}" cy="{yt - 8:.1f}" r="9" fill="{encre}"/>')
            if duree == 0.5:                          # croche
                p.append(f'<path d="M {xt + 27:.1f} {yt - 165:.1f} q 10 55 60 80 q -30 -10 -60 -40" '
                         f'fill="{encre}" stroke="{encre}" stroke-width="5"/>')
            t += duree
        xf = x1 - 6
        if rang == 2:                                 # double barre finale
            p.append(f'<line x1="{xf - 24}" y1="{yc - 2 * INT}" x2="{xf - 24}" y2="{bas}" '
                     f'stroke="{encre}" stroke-width="7"/>')
            p.append(f'<line x1="{xf}" y1="{yc - 2 * INT}" x2="{xf}" y2="{bas}" '
                     f'stroke="{encre}" stroke-width="16"/>')
        else:
            p.append(f'<line x1="{xf}" y1="{yc - 2 * INT}" x2="{xf}" y2="{bas}" '
                     f'stroke="{encre}" stroke-width="7"/>')
    return "".join(p)


def cassette(f, encre, fond):
    x, y, l, h = G.cadre_face(f)
    cx, cy = G.centre(f, 1, 1)
    L, H = 1480, 940
    gx, gy = cx - L / 2, cy - H / 2
    p = [f'<rect x="{gx}" y="{gy}" width="{L}" height="{H}" rx="60" fill="none" '
         f'stroke="{encre}" stroke-width="24"/>']
    for vx, vy in ((gx + 55, gy + 55), (gx + L - 55, gy + 55), (gx + 55, gy + H - 55), (gx + L - 55, gy + H - 55)):
        p.append(f'<circle cx="{vx}" cy="{vy}" r="17" fill="none" stroke="{encre}" stroke-width="7"/>')
        p.append(f'<line x1="{vx - 11}" y1="{vy}" x2="{vx + 11}" y2="{vy}" stroke="{encre}" stroke-width="6"/>')
    # Étiquette.
    ex, ey, el, eh = gx + 120, gy + 110, L - 240, 560
    p.append(f'<rect x="{ex}" y="{ey}" width="{el}" height="{eh}" rx="26" fill="none" '
             f'stroke="{encre}" stroke-width="10"/>')
    p.append(texte(ex + 60, ey + 125, "A", 120, encre, "start", 700))
    for k in range(2):
        yl = ey + 175 + k * 60
        p.append(f'<line x1="{ex + 50}" y1="{yl}" x2="{ex + el - 50}" y2="{yl}" stroke="{encre}" '
                 f'stroke-width="5" stroke-opacity="0.55"/>')
    p.append(texte(cx, ey + 140, "MINDLY MIX", 72, encre, "middle", 600, 4))   # dans le carré du milieu
    # Fenêtre et bobines.
    fl, fh = 640, 200
    fx, fy = cx - fl / 2, ey + eh - fh - 60
    p.append(f'<rect x="{fx}" y="{fy}" width="{fl}" height="{fh}" rx="30" fill="none" '
             f'stroke="{encre}" stroke-width="10"/>')
    for bx in (cx - 360, cx + 360):
        by = fy + fh / 2
        p.append(f'<circle cx="{bx}" cy="{by}" r="110" fill="none" stroke="{encre}" stroke-width="14"/>')
        p.append(f'<circle cx="{bx}" cy="{by}" r="52" fill="none" stroke="{encre}" stroke-width="10"/>')
        for k in range(6):
            a = k * math.pi / 3
            p.append(f'<line x1="{bx + 52 * math.cos(a):.1f}" y1="{by + 52 * math.sin(a):.1f}" '
                     f'x2="{bx + 30 * math.cos(a):.1f}" y2="{by + 30 * math.sin(a):.1f}" '
                     f'stroke="{encre}" stroke-width="10" stroke-linecap="round"/>')
    # Bande visible dans la fenêtre.
    p.append(f'<rect x="{cx - 230}" y="{fy + 50}" width="460" height="{fh - 100}" fill="{encre}" fill-opacity="0.85"/>')
    # Bas de la cassette (trapèze avec les trous).
    by0 = gy + H
    p.append(f'<path d="M {cx - 470} {by0 - 12} L {cx - 400} {by0 - 190} L {cx + 400} {by0 - 190} '
             f'L {cx + 470} {by0 - 12}" fill="none" stroke="{encre}" stroke-width="12" stroke-linejoin="round"/>')
    for k, tx in enumerate((cx - 260, cx - 90, cx + 90, cx + 260)):
        r = 26 if k in (0, 3) else 16
        p.append(f'<circle cx="{tx}" cy="{by0 - 95}" r="{r}" fill="none" stroke="{encre}" stroke-width="8"/>')
    p.append(texte(cx, gy - 70, "SIDE A", 66, encre, poids=500, espacement=10, opacite=0.8))
    return "".join(p)


def egaliseur(f, encre, fond):
    x, y, l, h = G.cadre_face(f)
    niveaux = [7, 12, 17, 20, 15, 21, 13, 10, 6]     # 9 barres : 3 par carré
    n, seg, ecart = len(niveaux), 52, 16
    slot = l / n
    base = y + h - 70
    p = []
    for i, v in enumerate(niveaux):
        bx = x + i * slot + slot * 0.16
        bw = slot * 0.68
        for k in range(v):
            sy = base - (k + 1) * (seg + ecart) + ecart
            op = 1 if k < v - 3 else 0.55 + 0.15 * (v - 1 - k)
            p.append(f'<rect x="{bx:.1f}" y="{sy}" width="{bw:.1f}" height="{seg}" rx="8" '
                     f'fill="{encre}" fill-opacity="{op:.2f}"/>')
        crete = base - (v + 2) * (seg + ecart) + ecart
        p.append(f'<rect x="{bx:.1f}" y="{crete}" width="{bw:.1f}" height="{seg * 0.45:.0f}" rx="6" fill="{encre}"/>')
    return "".join(p)


def onde(f, encre, fond):
    x, y, l, h = G.cadre_face(f)
    _, cy = G.centre(f, 1, 1)
    p = [texte(x + 60, y + 130, "NOW PLAYING", 54, encre, "start", 700, 6),     # tient dans un carré
         texte(x + 60, y + 205, "Turn It", 56, encre, "start", 400, 1, 0.8)]
    pas, larg = 30, 15
    lecture = 0.42
    xs = range(int(x + 80), int(x + l - 80), pas)
    n = len(xs)
    for i, bx in enumerate(xs):
        t = i / (n - 1)
        enveloppe = 0.35 + 0.65 * math.sin(math.pi * t) ** 0.6
        bruit = 0.55 + 0.45 * abs(math.sin(i * 1.7) * math.cos(i * 0.43) + 0.3 * math.sin(i * 3.1))
        a = 400 * enveloppe * min(1, bruit)
        op = 1 if t <= lecture else 0.35
        p.append(f'<rect x="{bx}" y="{cy - a:.1f}" width="{larg}" height="{2 * a:.1f}" rx="7" '
                 f'fill="{encre}" fill-opacity="{op}"/>')
    px = x + 80 + lecture * (l - 160)
    p.append(f'<line x1="{px:.1f}" y1="{cy - 470}" x2="{px:.1f}" y2="{cy + 470}" stroke="{encre}" stroke-width="8"/>')
    p.append(f'<circle cx="{px:.1f}" cy="{cy - 470}" r="26" fill="{encre}"/>')
    yb = y + h - 95
    p.append(texte(x + 70, yb, "1:23", 80, encre, "start", 600))
    p.append(texte(x + l - 70, yb, "3:14", 80, encre, "end", 600))
    # Commandes : précédent, pause, suivant.
    mx = x + l / 2
    p.append(f'<rect x="{mx - 34}" y="{yb - 70}" width="22" height="80" rx="5" fill="{encre}"/>')
    p.append(f'<rect x="{mx + 12}" y="{yb - 70}" width="22" height="80" rx="5" fill="{encre}"/>')
    for s in (-1, 1):
        bx = mx + s * 190
        pts = (f"{bx - s * 40},{yb - 70} {bx + s * 20},{yb - 30} {bx - s * 40},{yb + 10}")
        p.append(f'<polygon points="{pts}" fill="{encre}"/>')
        p.append(f'<rect x="{bx + s * 20 - (12 if s > 0 else 0)}" y="{yb - 70}" width="12" height="80" fill="{encre}"/>')
    return "".join(p)


FACES = [vinyle, piano, partition, cassette, egaliseur, onde]


def dessin(face, encre, fond):
    return FACES[face](face, encre, fond)


if __name__ == "__main__":
    for chemin in rendu.enregistrer(dessin, "musique"):
        print(chemin)
