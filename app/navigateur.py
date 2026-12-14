"""Ouverture de l'outil dans Chrome, profil Mindly Lab (Mehdi a plusieurs profils Chrome, chacun
connecte a un compte different : il faut le profil connecte au compte Etsy de la boutique).

Au demarrage de l'outil : l'outil, Etsy (commandes), Colissimo Pro, Coliship et Delivengo, dans ce profil.
Outil deja lance : seulement l'onglet de l'outil. Sans Chrome : navigateur par defaut.
Les sites La Poste peuvent demander une reconnexion : c'est Mehdi qui la fait.
"""
from __future__ import annotations

import os
import subprocess
import webbrowser
from pathlib import Path

ETSY = "https://www.etsy.com/your/orders/sold"
COLISSIMO_PRO = "https://www.laposte.fr/professionnel/envoi-colis/colissimo-en-ligne/parcours"
# « Expedier un colis » (colis hors UE). Session fermee : le site renvoie a l'accueil de la Colissimo Box,
# ou Mehdi se connecte avant « Tout traiter » (sinon Claude s'arrete, vu le 14 decembre).
COLISHIP = "https://www.coliship.colissimo.entreprise.laposte.fr/entreprise/coliship/#/unite"
DELIVENGO = "https://easy.mydelivengo.laposte.fr/courrier/envois/creer"


def chrome() -> Path | None:
    for base in (os.environ.get("PROGRAMFILES"), os.environ.get("PROGRAMFILES(X86)"), os.environ.get("LOCALAPPDATA")):
        if base:
            p = Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe"
            if p.is_file():
                return p
    return None


def ouvrir(urls: list[str], profil: str) -> None:
    """Ouvre ces adresses dans le profil Chrome indique (fenetre deja ouverte de ce profil comprise)."""
    exe = chrome()
    if not exe:
        for u in urls:
            webbrowser.open(u)
        return
    options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    subprocess.Popen([str(exe), f"--profile-directory={profil}", *urls], **options)


def onglets_demarrage(url_outil: str) -> list[str]:
    return [url_outil, ETSY, COLISSIMO_PRO, COLISHIP, DELIVENGO]
