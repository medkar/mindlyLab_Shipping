"""Lots a passer dans le navigateur : Delivengo (fichier d'import Excel + consignes)
et Colissimo La Poste Pro (consignes de remplissage du formulaire).

L'app prepare les fichiers dans `exports`. Claude remplit ensuite les sites dans Chrome
jusqu'au panier ; Mehdi paie et telecharge les etiquettes lui-meme.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import xlsx

EMAIL_EXPEDITEUR = "mindlylab@gmail.com"
URL_COMMANDE_ETSY = "https://www.etsy.com/your/orders/sold?order_id={}"
PROCEDURE = "consignes-claude.md"  # marche a suivre dans Chrome, a la racine de l'outil

# Libelles de pays de la liste MyDelivengo (majuscules, sans accent).
PAYS_DELIVENGO = {
    "CA": "CANADA", "AU": "AUSTRALIE", "NZ": "NOUVELLE-ZELANDE", "SG": "SINGAPOUR", "JP": "JAPON",
    "KR": "COREE DU SUD", "HK": "HONG-KONG", "TW": "TAIWAN", "CN": "CHINE", "IN": "INDE", "IL": "ISRAEL",
    "AE": "EMIRATS ARABES UNIS", "SA": "ARABIE SAOUDITE", "TR": "TURQUIE", "BR": "BRESIL", "MX": "MEXIQUE",
    "AR": "ARGENTINE", "CL": "CHILI", "ZA": "AFRIQUE DU SUD", "MA": "MAROC", "TN": "TUNISIE", "IS": "ISLANDE",
    "UA": "UKRAINE", "RS": "SERBIE", "TH": "THAILANDE", "MY": "MALAISIE", "ID": "INDONESIE", "PH": "PHILIPPINES",
    "VN": "VIETNAM", "US": "ETATS-UNIS", "GB": "ROYAUME-UNI", "CH": "SUISSE", "NO": "NORVEGE",
    "RE": "REUNION", "GP": "GUADELOUPE", "MQ": "MARTINIQUE", "GF": "GUYANE FRANCAISE", "YT": "MAYOTTE",
    "NC": "NOUVELLE-CALEDONIE", "PF": "POLYNESIE FRANCAISE",
}

# Meme disposition que le fichier d'essai importe avec succes le 7 decembre 2026.
ENTETES_DELIVENGO = [
    "Prenom", "Nom", "Raison sociale", "Complement de voie", "Voie", "Lieu-dit/BP", "Code postal", "Commune",
    "Region/Etat", "Pays", "Code pays", "Email", "Telephone", "Poids (g)", "N facture", "Nature envoi",
    "A1 Description", "A1 Quantite", "A1 Poids net kg", "A1 Valeur EUR", "A1 SH", "A1 Pays origine",
    "A2 Description", "A2 Quantite", "A2 Poids net kg", "A2 Valeur EUR", "A2 SH", "A2 Pays origine",
]
NATURE_VENTE = 6  # code de « Vente de marchandises » dans l'import Delivengo


def _pays(f: dict) -> str:
    iso = f.get("pays_iso", "")
    if iso in PAYS_DELIVENGO:
        return PAYS_DELIVENGO[iso]
    if "pays_iso" in (f.get("champs_corriges") or []):   # pays corrige : la ligne d'Etsy ne vaut plus
        import unicodedata
        from .regles import NOMS_PAYS
        nom = unicodedata.normalize("NFKD", NOMS_PAYS.get(iso, iso))
        return "".join(ch for ch in nom if not unicodedata.combining(ch)).upper()
    lignes = [l.strip() for l in (f.get("adresse_brute") or "").splitlines() if l.strip()]
    return (lignes[-1] if lignes else iso).upper()


def ligne_delivengo(f: dict) -> list:
    n = int(f.get("nb_cubes") or 0)
    return [
        f.get("prenom", ""), f.get("nom", ""), f.get("societe", ""), f.get("batiment", ""),
        f.get("numero_voie", ""), f.get("complement", ""), f.get("code_postal", ""), f.get("commune", ""),
        f.get("etat_province", ""), _pays(f), f.get("pays_iso", ""), f.get("email", ""), f.get("telephone", ""),
        int(round(float(f["poids_colis_kg"]) * 1000)), str(f.get("n_facture") or ""), NATURE_VENTE,
        # Un seul article : tous les produits sont des « Puzzle cube », comme sur la proforma.
        # Delivengo lit poids et valeur PAR ARTICLE et les multiplie par la quantite (11 decembre :
        # 2 cubes a 0,24 kg / 59,80 EUR au total affiches 0,48 kg / 119,60 EUR) : on donne donc l'unitaire.
        "Puzzle cube", n, round(float(f.get("poids_net_douane_kg") or 0) / max(n, 1), 3),
        round(float(f.get("valeur_articles") or 0) / max(n, 1), 2), "95030069", "FRANCE",
    ]


def _consigne(f: dict) -> dict:
    """Ce dont Claude a besoin pour retrouver et completer le colis sur le site."""
    return {
        "commande": f["etsy_receipt_id"],
        "destinataire": " ".join(x for x in (f.get("prenom"), f.get("nom")) if x),
        "pays": f.get("pays_iso"),
        "n_facture": f.get("n_facture"),
        "frais_port": f.get("frais_port"),
        "nb_cubes": f.get("nb_cubes"),
        "poids_colis_g": int(round(float(f["poids_colis_kg"]) * 1000)),
        "poids_net_douane_kg": f.get("poids_net_douane_kg"),
        "valeur_articles": f.get("valeur_articles"),
        "email": f.get("email", ""), "telephone": f.get("telephone", ""),
        "email_a_lire_sur": "" if f.get("email") else URL_COMMANDE_ETSY.format(f["etsy_receipt_id"]),
    }


def ecrire_delivengo(fiches: list[dict], dossier: Path, quand: dt.datetime | None = None) -> tuple[Path, Path]:
    """Ecrit le fichier d'import Excel et le fichier de consignes. Renvoie (excel, consignes)."""
    quand = quand or dt.datetime.now()
    dossier.mkdir(parents=True, exist_ok=True)
    base = dossier / f"delivengo-{quand.strftime('%Y-%m-%d-%Hh%Mm%S')}"
    excel, consignes = base.with_suffix(".xlsx"), base.with_suffix(".json")
    xlsx.ecrire(excel, [ENTETES_DELIVENGO] + [ligne_delivengo(f) for f in fiches])
    with open(consignes, "x", encoding="utf-8") as fh:
        json.dump({"service": "delivengo", "procedure": PROCEDURE, "fichier_import": excel.name,
                   "reglage_import": "Outil Etsy", "descriptif_envoi": f"Etsy {quand.strftime('%d/%m/%Y %H:%M')}",
                   "enregistrer_dans_carnet": False, "notifier_destinataire_par_email": True,
                   "expediteur_email": EMAIL_EXPEDITEUR, "nature_envoi": "Vente de marchandises",
                   # L'import reprend tout sauf les frais de port, a saisir colis par colis.
                   "a_saisir_par_colis": ["frais_port"],
                   "colis": [_consigne(f) for f in fiches]}, fh, ensure_ascii=False, indent=2)
    return excel, consignes


def telephone_fr(numero: str) -> str:
    """Le formulaire Colissimo n'accepte qu'un portable francais (06 ou 07, 10 chiffres)."""
    n = re.sub(r"\D", "", numero or "")
    if n.startswith("33") and len(n) == 11:
        n = "0" + n[2:]
    return n if re.fullmatch(r"0[67]\d{8}", n) else ""


def colis_colissimo(f: dict) -> dict:
    tel = telephone_fr(f.get("telephone", ""))
    nom_complet = " ".join(x for x in (f.get("prenom"), f.get("nom")) if x)
    # Le formulaire exige une civilite pour un particulier, et Etsy n'en donne pas.
    # L'analyse de l'adresse la devine d'apres le prenom ; si elle manque, Claude la devine
    # au moment de remplir le formulaire.
    civilite = f.get("civilite") or ""
    pro = bool(f.get("societe"))
    return {
        "commande": f["etsy_receipt_id"],
        "poids_kg": f["poids_colis_kg"],
        "dimensions": "Standard",
        "livraison": "En boîte aux lettres",
        "adresse_professionnelle": pro,
        "nom_societe": f.get("societe", "") if pro else "",
        "identite_destinataire": nom_complet if pro else "",
        "civilite": "" if pro else civilite,
        "civilite_a_deviner": not pro and not civilite,
        "prenom": "" if pro else f.get("prenom", ""), "nom": "" if pro else f.get("nom", ""),
        "pays": "France", "code_postal": f.get("code_postal", ""), "ville": f.get("commune", ""),
        "numero_et_voie": f.get("numero_voie", ""), "lieu_dit_ou_bp": f.get("complement", ""),
        "batiment_residence": f.get("batiment", ""),
        # Le suivi est toujours envoye au destinataire. L'API Etsy ne donne pas l'e-mail de
        # l'acheteur : quand il manque, Claude le lit sur la page de la commande Etsy.
        "suivi_destinataire": True,
        "telephone": tel, "email": f.get("email", ""),
        "email_a_lire_sur": "" if f.get("email") else URL_COMMANDE_ETSY.format(f["etsy_receipt_id"]),
    }


def ecrire_colissimo(fiches: list[dict], dossier: Path, quand: dt.datetime | None = None) -> Path:
    quand = quand or dt.datetime.now()
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = dossier / f"colissimo-{quand.strftime('%Y-%m-%d-%Hh%Mm%S')}.json"
    with open(chemin, "x", encoding="utf-8") as fh:
        json.dump({"service": "colissimo_pro", "procedure": PROCEDURE, "expediteur_email": EMAIL_EXPEDITEUR, "mode_envoi": "Depuis un point de contact La Poste",
                   "colis": [colis_colissimo(f) for f in fiches]}, fh, ensure_ascii=False, indent=2)
    return chemin


def colis_coliship_douane(f: dict) -> dict:
    """Colis Coliship hors UE : saisi a la main dans « Expedier un colis », douane comprise."""
    n = int(f.get("nb_cubes") or 0) or 1
    return {
        "commande": f["etsy_receipt_id"],
        "prenom": f.get("prenom", ""), "nom": f.get("nom", ""), "societe": f.get("societe", ""),
        "numero_et_voie": f.get("numero_voie", ""), "lieu_dit_complement": f.get("complement", ""),
        "batiment": f.get("batiment", ""), "pays": _pays(f), "code_postal": f.get("code_postal", ""),
        "commune": f.get("commune", ""), "email": f.get("email", ""), "telephone": f.get("telephone", ""),
        "email_a_lire_sur": "" if f.get("email") else URL_COMMANDE_ETSY.format(f["etsy_receipt_id"]),
        "poids_kg": f["poids_colis_kg"], "reference_commande": str(f["etsy_receipt_id"]),
        "douane": {
            "nature_envoi": "Vente de marchandises", "n_facture": str(f.get("n_facture") or ""),
            "montant_transport_cn23": f.get("frais_port"),
            "article": {"description": "Puzzle cube", "pays_origine": "FRANCE",
                        "poids_unitaire_kg": round(float(f.get("poids_net_douane_kg") or 0) / n, 3),
                        "quantite": n, "valeur_unitaire_ht": round(float(f.get("valeur_articles") or 0) / n, 2),
                        "code_sh": "95030069"},
        },
    }


def ecrire_coliship_douane(fiches: list[dict], dossier: Path, quand: dt.datetime | None = None) -> Path:
    quand = quand or dt.datetime.now()
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = dossier / f"coliship-hors-ue-{quand.strftime('%Y-%m-%d-%Hh%Mm%S')}.json"
    with open(chemin, "x", encoding="utf-8") as fh:
        json.dump({"service": "coliship_hors_ue", "procedure": PROCEDURE, "enregistrer_dans_carnet": False,
                   "fin": "Ajouter au panier (jamais Imprimer)",
                   "colis": [colis_coliship_douane(f) for f in fiches]}, fh, ensure_ascii=False, indent=2)
    return chemin


def lancer_claude(racine: Path, fichiers: list[str]):
    """Ouvre une fenetre Claude Code reliee a Chrome, avec la consigne de passer les lots.
    La session est interactive : Mehdi voit ce que fait Claude et repond a ses demandes
    d'autorisation. Le texte de depart reste en ASCII simple pour passer sans souci
    par la ligne de commande Windows. Renvoie le processus (l'outil ferme la fenetre une fois
    les etiquettes du lot recues)."""
    exe = shutil.which("claude")
    if not exe:
        raise RuntimeError("Claude Code (commande « claude ») est introuvable sur cet ordinateur.")
    noms = [n for n in fichiers if re.fullmatch(r"[A-Za-z0-9._-]+", n)]
    if not noms:
        raise RuntimeError("Aucun lot à passer.")
    consigne = ("Lis le fichier consignes-claude.md et suis-le a la lettre. "
                "Lots a passer dans Chrome, dans le dossier exports : " + ", ".join(noms) + ". "
                "Arrete-toi aux paniers et laisse chaque onglet ouvert sur son panier (ne le ferme pas) : "
                "Mehdi termine la commande lui-meme. Ne paie rien et ne cree aucune etiquette.")
    options = {"creationflags": subprocess.CREATE_NEW_CONSOLE} if sys.platform == "win32" else {}
    return subprocess.Popen([exe, "--chrome", consigne], cwd=str(racine), **options)
