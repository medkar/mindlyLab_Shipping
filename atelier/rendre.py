"""Rendu d'un projet de cube : python rendre.py <dossier du projet>.

Charge design.py du projet, écrit dans <projet>/sorties : feuille d'impression
(JPG), gabarit de découpe (PNG), aperçu 3D (apercu.html) et aperçu à plat
(apercu-plat.png) que le designer regarde pour se relire. etat.json dit quel
coloris et quel cube (noir ou blanc) le dessin a choisis : la page du chat n'affiche
que ceux-là, même si d'anciens fichiers restent dans le dossier.
Les erreurs du dessin sont affichées en clair (le designer les lit et corrige).
"""
import importlib.util
import json
import sys
import traceback
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))

import rendu  # noqa: E402
from PIL import Image  # noqa: E402

LARGEUR_PLAT = 2400


def charger(projet):
    spec = importlib.util.spec_from_file_location("design", projet / "design.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def rendre(projet):
    projet = Path(projet).resolve()
    d = charger(projet)
    coloris = getattr(d, "COLORIS", "noir")
    coloris = [coloris] if isinstance(coloris, str) else list(coloris)
    palettes = getattr(d, "PALETTES", {}) or {}
    cube = getattr(d, "CUBE", "noir")
    titre = getattr(d, "TITRE", projet.name)
    sorties = projet / "sorties"
    fichiers = rendu.enregistrer(d.dessin, titre, coloris, dossier=sorties, palettes=palettes, cube=cube)
    for i, c in enumerate(coloris):
        im = Image.open(sorties / f"{c}.jpg")
        im = im.resize((LARGEUR_PLAT, round(LARGEUR_PLAT * im.height / im.width)), Image.LANCZOS)
        im.save(sorties / ("apercu-plat.png" if i == 0 else f"apercu-{c}.png"))
    (sorties / "etat.json").write_text(json.dumps({"titre": titre, "coloris": coloris, "cube": cube},
                                                  ensure_ascii=False), encoding="utf-8")
    return fichiers


if __name__ == "__main__":
    projet = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    try:
        rendre(projet)
    except Exception:
        print("ERREUR dans le dessin :")
        traceback.print_exc(limit=4)
        sys.exit(1)
    print("Rendu fait : sorties/apercu-plat.png (à regarder), feuilles JPG, gabarit, apercu.html.")
