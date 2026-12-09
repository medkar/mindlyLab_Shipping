"""Regles metier figees (voir la spec, section Regles metier)."""
from __future__ import annotations

import math

UE = {
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE",
    "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE",
}
COLISHIP_HORS_UE = {"GB", "CH", "NO"}
# Cas non tranches dans la spec : l'outil propose un service et affiche une alerte.
OUTRE_MER = {"GP", "MQ", "GF", "RE", "YT", "PM", "BL", "MF", "NC", "PF", "WF", "TF"}
EUROPE_HORS_UE_AUTRES = {
    "IS", "LI", "AD", "MC", "SM", "VA", "AL", "BA", "ME", "MK", "RS", "XK", "MD", "UA",
    "BY", "TR", "GI", "FO", "GL", "JE", "GG", "IM",
}

# Pays proposes dans la fiche (code ISO -> nom en francais). Un autre code reste affiche tel quel.
NOMS_PAYS = {
    "FR": "France", "DE": "Allemagne", "AT": "Autriche", "BE": "Belgique", "BG": "Bulgarie", "CY": "Chypre",
    "HR": "Croatie", "DK": "Danemark", "ES": "Espagne", "EE": "Estonie", "FI": "Finlande", "GR": "Grèce",
    "HU": "Hongrie", "IE": "Irlande", "IT": "Italie", "LV": "Lettonie", "LT": "Lituanie", "LU": "Luxembourg",
    "MT": "Malte", "NL": "Pays-Bas", "PL": "Pologne", "PT": "Portugal", "CZ": "République tchèque",
    "RO": "Roumanie", "SK": "Slovaquie", "SI": "Slovénie", "SE": "Suède",
    "GB": "Royaume-Uni", "CH": "Suisse", "NO": "Norvège", "IS": "Islande", "LI": "Liechtenstein",
    "MC": "Monaco", "AD": "Andorre", "SM": "Saint-Marin", "GI": "Gibraltar", "JE": "Jersey", "GG": "Guernesey",
    "IM": "Île de Man", "RS": "Serbie", "UA": "Ukraine", "TR": "Turquie",
    "GP": "Guadeloupe", "MQ": "Martinique", "GF": "Guyane", "RE": "La Réunion", "YT": "Mayotte",
    "PM": "Saint-Pierre-et-Miquelon", "BL": "Saint-Barthélemy", "MF": "Saint-Martin", "NC": "Nouvelle-Calédonie",
    "PF": "Polynésie française", "WF": "Wallis-et-Futuna",
    "US": "États-Unis", "CA": "Canada", "MX": "Mexique", "BR": "Brésil", "AR": "Argentine", "CL": "Chili",
    "AU": "Australie", "NZ": "Nouvelle-Zélande", "JP": "Japon", "KR": "Corée du Sud", "CN": "Chine",
    "HK": "Hong Kong", "TW": "Taïwan", "SG": "Singapour", "MY": "Malaisie", "TH": "Thaïlande", "IN": "Inde",
    "IL": "Israël", "AE": "Émirats arabes unis", "SA": "Arabie saoudite", "QA": "Qatar", "ZA": "Afrique du Sud",
    "MA": "Maroc", "TN": "Tunisie", "DZ": "Algérie", "SN": "Sénégal",
}

SERVICES = {
    "colissimo_pro": "Colissimo Pro",
    "coliship": "Coliship",
    "delivengo": "Delivengo",
    "non_traite": "Non traité en V1",
}


def service_pour(pays_iso: str) -> tuple[str, bool, list[str]]:
    """Renvoie (service, proforma_requise, alertes) pour un code pays ISO."""
    p = (pays_iso or "").upper()
    if not p:
        return "non_traite", False, ["Pays absent de la commande Etsy."]
    if p == "US":
        return "non_traite", False, ["États-Unis : hors V1, à annuler à la main."]
    if p == "FR":
        return "colissimo_pro", False, []
    if p in UE:
        return "coliship", False, []
    if p in COLISHIP_HORS_UE:
        return "coliship", True, []
    if p in OUTRE_MER:
        return "delivengo", True, ["Outre-mer : service et douane à confirmer."]
    if p in EUROPE_HORS_UE_AUTRES:
        return "delivengo", True, ["Europe hors UE (autre que UK, CH, NO) : service à confirmer."]
    return "delivengo", True, []


def poids_colis_kg(nb_cubes: int) -> float:
    """0,250 kg par tranche de 2 cubes."""
    return round(0.25 * max(1, math.ceil(nb_cubes / 2)), 3)


def poids_net_douane_kg(nb_cubes: int) -> float:
    """0,25 kg pour un seul cube, sinon 0,120 kg par cube."""
    return 0.25 if nb_cubes <= 1 else round(0.12 * nb_cubes, 3)


def suffixe_pays_facture(pays_iso: str) -> str:
    p = (pays_iso or "").upper()
    return "UK" if p == "GB" else p
