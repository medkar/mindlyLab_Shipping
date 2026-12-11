"""Lecture de la configuration locale (hors Dropbox, hors git).

Le dossier de configuration contient :
  config.toml   cle et secret de l'application Etsy (remplis par Mehdi)
  tokens.json   jetons de connexion Etsy (ecrits par l'outil)
  mindly.db     base locale des commandes
  cert.pem / key.pem   certificat local pour l'adresse de retour https
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib

NOM_DOSSIER = ".mindly-expeditions"
PORT_INTERFACE = 8764
# Imprimante thermique des etiquettes Coliship. Autre nom possible dans config.toml :
# [imprimantes] etiquettes = "..."
IMPRIMANTE_ETIQUETTES = "VEVOR Y468BT"
# Imprimante des proformas (A4). Autre nom possible dans config.toml : [imprimantes] documents = "..."
# « Copie 2 » est celle qui a le pilote Epson (la « Copie 1 » passe par le pilote IPP generique).
IMPRIMANTE_DOCUMENTS = "EPSON ET-8500 Series (Copie 2)"
# Planches d'autocollants Avery J8163 (mentions a coller sur la boite) : meme Epson, file d'impression
# a part creee le 11 decembre, reglee sur « Alimentation papier a l'arriere ».
# Autre nom possible dans config.toml : [imprimantes] planches = "..."
IMPRIMANTE_PLANCHES = "EPSON ET-8500 Planches"
# Profil Chrome connecte au compte Etsy de la boutique (« Mindly Lab », dossier « Profile 4 » de Chrome).
# Autre profil possible dans config.toml : [navigateur] profil = "..."
PROFIL_CHROME = "Profile 4"


class ErreurConfig(Exception):
    """Probleme de configuration, avec un message lisible par Mehdi."""


def dossier_config() -> Path:
    force = os.environ.get("MINDLY_CONFIG_DIR")
    if force:
        return Path(force)
    # Emplacements acceptes, dans l'ordre : dossier personnel, puis Bureau.
    for base in (Path.home(), Path.home() / "Desktop"):
        if (base / NOM_DOSSIER / "config.toml").exists():
            return base / NOM_DOSSIER
    return Path.home() / NOM_DOSSIER


@dataclass
class Config:
    dossier: Path
    keystring: str
    shared_secret: str
    redirect_uri: str
    modele_ia: str = "opus"
    dossier_factures: Path | None = None
    imprimante_etiquettes: str = IMPRIMANTE_ETIQUETTES
    imprimante_documents: str = IMPRIMANTE_DOCUMENTS
    imprimante_planches: str = IMPRIMANTE_PLANCHES
    profil_chrome: str = PROFIL_CHROME

    @property
    def fichier_jetons(self) -> Path:
        return self.dossier / "tokens.json"

    @property
    def fichier_base(self) -> Path:
        return self.dossier / "mindly.db"

    @property
    def port_retour(self) -> int:
        from urllib.parse import urlparse

        u = urlparse(self.redirect_uri)
        return u.port or 443

    @property
    def chemin_retour(self) -> str:
        from urllib.parse import urlparse

        return urlparse(self.redirect_uri).path or "/"


def charger() -> Config:
    d = dossier_config()
    f = d / "config.toml"
    if not f.exists():
        ailleurs = Path.home() / "Downloads" / NOM_DOSSIER / "config.toml"
        if ailleurs.exists():
            raise ErreurConfig(
                f"Le dossier {NOM_DOSSIER} est encore dans Téléchargements. "
                f"Déplace-le sur le Bureau ou dans {Path.home()} puis relance l'outil."
            )
        raise ErreurConfig(f"Fichier de configuration introuvable : {f}")
    try:
        data = tomllib.loads(f.read_text(encoding="utf-8-sig"))
    except Exception as e:  # noqa: BLE001
        raise ErreurConfig(f"Le fichier {f} est mal formé : {e}") from e
    etsy = data.get("etsy", {})
    ks = str(etsy.get("keystring", "")).strip()
    ss = str(etsy.get("shared_secret", "")).strip()
    uri = str(etsy.get("redirect_uri", "https://localhost:8765/callback")).strip()
    if not ks or ks.startswith("REMPLACER") or ks == "...":
        raise ErreurConfig(f"La keystring n'est pas renseignée dans {f}")
    if not ss or ss.startswith("REMPLACER") or ss == "...":
        raise ErreurConfig(f"Le shared secret n'est pas renseigné dans {f}")
    if not uri.startswith("https://"):
        raise ErreurConfig("L'adresse de retour (redirect_uri) doit commencer par https://")
    modele = str(data.get("ia", {}).get("modele", "")).strip() or "opus"
    from . import proforma

    factures = os.environ.get("MINDLY_FACTURES_DIR") or str(data.get("dossiers", {}).get("factures", "")).strip()
    imprimante = str(data.get("imprimantes", {}).get("etiquettes", "")).strip() or IMPRIMANTE_ETIQUETTES
    documents = str(data.get("imprimantes", {}).get("documents", "")).strip() or IMPRIMANTE_DOCUMENTS
    planches = str(data.get("imprimantes", {}).get("planches", "")).strip() or IMPRIMANTE_PLANCHES
    profil = str(data.get("navigateur", {}).get("profil", "")).strip() or PROFIL_CHROME
    return Config(dossier=d, keystring=ks, shared_secret=ss, redirect_uri=uri, modele_ia=modele,
                  dossier_factures=Path(factures) if factures else proforma.dossier_factures_par_defaut(),
                  imprimante_etiquettes=imprimante, imprimante_documents=documents,
                  imprimante_planches=planches, profil_chrome=profil)
