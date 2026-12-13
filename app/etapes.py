"""Rangement des commandes a expedier par etape, pour la page en colonnes et le mode preparation.

Travaille sur la fiche effective (vue.effective). Aucune dependance a FastAPI ni a la base."""
from __future__ import annotations

import re

COLONNES = [("verifier", "1 · À vérifier"), ("preparer", "2 · À préparer"),
            ("en_cours", "3 · Étiquette en cours"), ("suivi", "4 · Suivi à envoyer")]


def _manques(f: dict) -> list[str]:
    """Ce qui empeche de creer l'etiquette (memes textes que vue.bloquants)."""
    b = []
    if f.get("service") == "non_traite":
        b.append("Commande non traitée en V1 (ou choisis un service à la main).")
    if not f.get("nom"):
        b.append("Le nom est vide.")
    if not f.get("numero_voie"):
        b.append("Le numéro et la rue sont vides.")
    if not f.get("commune"):
        b.append("La commune est vide.")
    if not f.get("poids_colis_kg"):
        b.append("Le poids du colis est vide.")
    if f.get("proforma_requise"):   # proforma et declaration en douane (« Tout traiter » les cree)
        if f.get("valeur_articles") is None:
            b.append("La valeur des articles est vide (proforma, douane).")
        if not f.get("nb_cubes"):
            b.append("Le nombre de cubes est vide (douane).")
        if not f.get("poids_net_douane_kg"):
            b.append("Le poids net est vide (douane).")
    return b


def raisons(f: dict) -> list[str]:
    """Pourquoi la commande est « à vérifier » : alertes, puis analyse manquante, puis champs manquants.
    Regle de Mehdi (13 decembre) : « A preparer » seulement quand tout ce qui s'imprime pour le colis
    (etiquette, proforma et douane, autocollant de la boite) peut etre fait sans rien chercher de plus."""
    r = list(f.get("alertes") or [])
    if not f.get("adresse_analysee"):
        r.insert(0, "Adresse pas encore analysée par l'IA.")
    r += _manques(f)
    return list(dict.fromkeys(r))


# Coliship UE : le Module Coliship cree et imprime l'etiquette tout seul. Sans numero ni impression
# au bout de ce delai apres « Tout traiter », la carte prend un avertissement (choix de Mehdi : 1 min).
DELAI_COLISHIP = 60   # secondes


def coliship_auto(f: dict) -> bool:
    """Colis Coliship de l'UE : fichier depose, etiquette creee et imprimee par le Module Coliship."""
    return f.get("service") == "coliship" and not f.get("proforma_requise")


def imprime(f: dict) -> bool:
    """Tout ce qui part avec le colis est imprime : l'etiquette (avec sa declaration en douane
    pour Coliship hors UE), et la proforma quand elle est demandee."""
    if not f.get("etiquette_imprimee_le"):
        return False
    if f.get("mention_requise") and not f.get("mention_imprimee_le"):   # autocollant de la boite
        return False
    return not (f.get("proforma_requise") and not f.get("proforma_imprimee_le"))


def attente_coliship(f: dict) -> bool:
    """Coliship UE envoye au Module par « Tout traiter », en attente de son etiquette : la carte reste
    dans « A preparer ». (Un numero saisi a la main, sans « Tout traiter », va dans « Etiquette en cours ».)"""
    return (coliship_auto(f) and f.get("statut") == "préparée"
            and not (f.get("n_suivi") and imprime(f)) and not f.get("suivi_envoye_le"))


def a_annuler(f: dict) -> bool:
    """Commande americaine : pas traitee pour l'instant (choix de Mehdi), a annuler sur Etsy. Ni
    analyse d'adresse ni releve d'e-mail. Un service choisi a la main la remet dans le circuit normal."""
    return f.get("pays_iso") == "US" and f.get("service") == "non_traite"


def etape(f: dict) -> str:
    """Colonne de la commande. Choix de Mehdi (10 decembre) : « Suivi a envoyer » seulement quand le
    numero est connu ET que tout est imprime ; avant, « Etiquette en cours ». Coliship UE ne passe pas
    par « Etiquette en cours » : de « A preparer » directement a « Suivi a envoyer »."""
    if f.get("suivi_envoye_le"):
        return "expediee"
    if f.get("statut") == "ignorée":
        return "ignoree"
    if a_annuler(f) and not f.get("n_suivi"):
        return "annuler"
    if f.get("n_suivi") and imprime(f):
        return "suivi"
    if attente_coliship(f):
        return "preparer"
    if f.get("statut") == "préparée" or f.get("n_suivi"):
        return "en_cours"
    if raisons(f):
        return "verifier"
    return "preparer"


def rappels(f: dict) -> list[dict]:
    """Ce qu'il ne faut pas oublier en emballant."""
    r = []
    if f.get("a_message_cadeau"):
        r.append({"genre": "cadeau", "texte": "Joindre la carte cadeau"})
    if f.get("mention_boite"):
        r.append({"genre": "boite", "texte": (f"Coller l'autocollant sur la boîte : {f['mention_boite']}"
                                              if f.get("mention_requise") else f"Mention sur la boîte : {f['mention_boite']}")})
    if f.get("proforma_requise"):
        r.append({"genre": "proforma", "texte": "Proforma dans le colis"})
    return r


def fin_suivi(numero: str | None) -> str:
    """4 derniers chiffres du numero de colis, pour reconnaitre l'etiquette imprimee."""
    chiffres = re.sub(r"\D", "", numero or "")
    return chiffres[-4:] if len(chiffres) >= 4 else (numero or "")


def stock(fiches: list[dict]) -> list[dict]:
    """Cubes a sortir du stock, par modele : [{libelle, quantite, photo}]."""
    total: dict[str, dict] = {}
    for f in fiches:
        for a in f.get("articles_prepa") or []:
            e = total.setdefault(a["l"], {"libelle": a["l"], "quantite": 0, "photo": ""})
            e["quantite"] += int(a.get("q") or 0)
            e["photo"] = e["photo"] or a.get("p") or ""
    return sorted(total.values(), key=lambda e: (-e["quantite"], e["libelle"]))


def total_cubes(fiches: list[dict]) -> int:
    return sum(int(a.get("q") or 0) for f in fiches for a in f.get("articles_prepa") or [])


def a_preparer(fiches: list[dict]) -> list[dict]:
    """Commandes a emballer, dans l'ordre d'impression des etiquettes ; les « a verifier » a la fin."""
    garder = [f for f in fiches if etape(f) in ("verifier", "preparer", "en_cours", "suivi")]

    def cle(f: dict):
        e = etape(f)
        return (e == "verifier", f.get("exporte_le") is None, f.get("exporte_le") or "", f["etsy_receipt_id"])

    return sorted(garder, key=cle)


def colonnes(fiches: list[dict]) -> dict[str, list[dict]]:
    """Une liste par colonne affichee ; les expediees restent dans « suivi » jusqu'a la prochaine lecture."""
    col: dict[str, list[dict]] = {k: [] for k, _ in COLONNES}
    col["ignoree"] = []
    col["annuler"] = []   # onglet « A annuler », hors des colonnes
    for f in fiches:
        e = etape(f)
        col["suivi" if e == "expediee" else e].append(f)
    return col
