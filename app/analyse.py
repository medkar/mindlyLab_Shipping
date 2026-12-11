"""Analyse d'adresses par IA (etape 2).

L'IA ne fait qu'une chose : decouper l'adresse Etsy dans les champs de la fiche
standard et signaler ses doutes. Le resultat est ensuite controle par du code.
Moteur : Claude Code en ligne de commande (`claude -p`), sur l'abonnement de Mehdi.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

CHAMPS_ADRESSE = [
    "civilite", "prenom", "nom", "societe", "professionnel", "numero_voie",
    "batiment", "complement", "code_postal", "commune", "etat_province",
]

MARQUEUR = "RESULTAT_JSON"

CONSIGNE = """Tu es un expert des adresses postales internationales. Un vendeur français expédie des colis avec La Poste (Colissimo, Coliship, Delivengo) et doit recopier l'adresse de chaque commande Etsy dans des formulaires à champs séparés. Les acheteurs remplissent souvent mal les champs d'Etsy : ville dans la ligne 2, comté à la place de la ville, appartement collé à la rue, nom de maison sans numéro, code postal mal placé, tout en majuscules. Ton travail est de retrouver la bonne adresse postale, comme le ferait un postier du pays de destination.

Méthode, à suivre pour chaque adresse :
1. Identifie le pays et rappelle-toi comment une adresse s'y écrit (ordre numéro et rue, place du code postal, ville postale, province ou État, usages locaux).
2. Passe en revue chaque élément de l'adresse d'origine et décide ce qu'il est : destinataire, société, c/o, appartement ou étage, nom de maison ou de bâtiment, numéro et rue, lieu-dit ou village, quartier, ville postale, comté ou région, code postal.
3. Sers-toi de tes connaissances géographiques : le code postal indique la ville postale. Royaume-Uni : la post town est celle du code postal (ex. DD10 = Montrose), le village va en complément. Irlande : la clé de routage de l'Eircode indique la zone, et "Co. Xxx" est un comté. Vérifie que ville et code postal sont cohérents, et signale toute incohérence.
4. Seulement ensuite, remplis les champs.

Tu n'utilises aucun outil et tu ne poses aucune question. Écris ton raisonnement brièvement, puis termine par une ligne contenant uniquement RESULTAT_JSON, suivie du résultat : un tableau JSON avec un objet par commande, sans bloc de code.

Champs de chaque objet :
- "id" : l'identifiant reçu, inchangé.
- "civilite" : seulement si "civilite_requise" vaut true pour la commande : "Madame" ou "Monsieur", déduite du prénom, et "Monsieur" si le prénom ne permet pas de trancher. Si "civilite_requise" vaut false, laisse "" sans chercher.
- "prenom", "nom" : découpe du nom complet. Garde l'orthographe et les accents, mets une casse normale (Jane Doe, pas JANE DOE ; McDonald, O'Brien). Les particules restent dans le nom (van der Berg, de la Cruz). Pour un nom composé de plusieurs mots, applique l'usage du pays (Espagne et Portugal : deux noms de famille).
- "societe" : nom de société si le destinataire est une société ou si une société figure dans l'adresse, sinon "".
- "professionnel" : true seulement si une société est le destinataire.
- "numero_voie" : le numéro et la rue uniquement, sur une ligne, dans l'ordre d'usage du pays ("12 rue des Lilas", "Hauptstraße 5", "9 Example Way", "Via Roma 12"). Jamais l'appartement, jamais la ville. S'il n'y a ni numéro ni rue mais un nom de maison ou un lieu-dit qui sert d'adresse, mets-le ici et ajoute une alerte.
- "batiment" : appartement, étage, entrée, bâtiment, résidence, nom de maison quand il y a aussi une rue, mention "c/o ...". Sinon "".
- "complement" : lieu-dit, village, quartier, comté, district ou région qui n'est pas la ville postale. Sinon "".
- "code_postal" : le code postal écrit selon l'usage du pays (majuscules, espace d'usage : "EC1A 1BB", "D02 X285", "K1A 0B1", "1234 AB", "00-950", "1000-205"). Luxembourg : 4 chiffres seuls, sans le préfixe "L-" ("4140", jamais "L-4140", refusé par La Poste) ; retire ce préfixe si l'acheteur l'a saisi. Ne l'invente jamais : s'il manque, laisse "" et ajoute une alerte.
- "commune" : la ville postale, pas le village ni le comté. Exemple : "9 Example Way, Littlevillage, Bigtown, Someshire AB1 2CD" donne commune "Bigtown" et complement "Littlevillage, Someshire".
- "etat_province" : code de l'État ou de la province pour les pays qui l'utilisent (Canada "ON", Australie "NSW", États-Unis "CA"), sinon "". Si Etsy donne le nom complet, convertis-le en code.
- "alertes" : liste de phrases courtes en français, une par doute réel (code postal absent ou incohérent avec la ville, adresse sans numéro ni rue, ville incertaine, nom incomplet, élément que tu n'as pas su placer, correction que tu as faite par rapport à ce qu'a saisi l'acheteur). Liste vide si tout est clair. N'ajoute pas d'alerte pour un simple changement de casse.

Règles :
- N'invente rien. Tu peux déplacer un élément dans le bon champ et corriger la casse, mais pas ajouter une information absente. Tout élément de l'adresse d'origine doit se retrouver dans un champ, sauf le pays, les répétitions et la région décrite ci-dessous.
- Le champ "etat" d'Etsy (région, Land, comté, province) : s'il n'apparaît pas dans "adresse_formatee", l'adresse postale du pays ne l'utilise pas (ex. Allemagne "Nordrhein-Westfalen", Italie, Espagne, France). Ne le recopie alors dans aucun champ, ni complement ni etat_province, sauf pour les pays qui utilisent un code d'État ou de province (Canada, Australie, États-Unis).
- Etsy répète parfois le comté à la place de la ville ("Cork" puis "Co. Cork") : cette répétition n'est pas la commune.
- Irlande : l'Eircode a 7 caractères. S'il manque, alerte "Eircode absent : à demander au client".
- Irlande rurale : il n'y a souvent ni numéro ni rue. L'adresse suit l'ordre townland (lieu-dit), village, ville postale, comté. Exemple : "Gortnamona, Ballyfictif, Macroom," puis ville "CORK" puis "Co. Cork" donne numero_voie "Gortnamona", complement "Ballyfictif, Co. Cork", commune "Macroom" (la ville postale, et non Cork qui n'est ici que le comté répété), code_postal "" avec l'alerte Eircode, et une alerte indiquant que l'adresse n'a ni numéro ni rue, ce qui est normal pour un townland.
- Même logique au Royaume-Uni rural : nom de maison ou de ferme, village, post town, comté.
- Un téléphone ou une consigne de livraison ne va dans aucun champ d'adresse : signale-le en alerte."""


class ErreurAnalyse(Exception):
    pass


def _extraire_json(texte: str):
    texte = texte.strip()
    if MARQUEUR in texte:
        texte = texte.rsplit(MARQUEUR, 1)[1]
    d, f = texte.find("["), texte.rfind("]")
    if d == -1 or f <= d:
        raise ErreurAnalyse("La réponse de l'IA ne contient pas de tableau JSON.")
    try:
        return json.loads(texte[d : f + 1])
    except json.JSONDecodeError as e:
        raise ErreurAnalyse(f"JSON illisible dans la réponse de l'IA : {e}") from e


def appeler_claude(entrees: list[dict], dossier_travail: Path, modele: str = "opus") -> list[dict]:
    exe = shutil.which("claude")
    if not exe:
        raise ErreurAnalyse(
            "Claude Code (commande « claude ») est introuvable sur cet ordinateur."
        )
    cmd = [exe, "-p", "--output-format", "json", "--disallowedTools", "*",
           "--no-session-persistence"]
    if modele:
        cmd += ["--model", modele]
    invite = CONSIGNE + "\n\nCommandes à traiter :\n" + json.dumps(entrees, ensure_ascii=False, indent=1)
    try:
        r = subprocess.run(
            cmd, input=invite.encode("utf-8"), capture_output=True,
            cwd=str(dossier_travail), timeout=300,
        )
    except subprocess.TimeoutExpired as e:
        raise ErreurAnalyse("Claude Code n'a pas répondu en 5 minutes.") from e
    sortie = r.stdout.decode("utf-8", errors="replace")
    try:
        enveloppe = json.loads(sortie)
    except json.JSONDecodeError:
        err = r.stderr.decode("utf-8", errors="replace")
        raise ErreurAnalyse(f"Claude Code a échoué : {(err or sortie)[:400]}")
    if isinstance(enveloppe, list):  # certaines versions renvoient la liste des messages
        enveloppe = next((m for m in reversed(enveloppe) if m.get("type") == "result"), {})
    if enveloppe.get("is_error") or "result" not in enveloppe:
        raise ErreurAnalyse(f"Claude Code a renvoyé une erreur : {str(enveloppe.get('result', enveloppe))[:400]}")
    return _extraire_json(enveloppe["result"])


def entree_ia(fiche: dict) -> dict:
    return {
        "id": str(fiche["etsy_receipt_id"]),
        "nom_complet": fiche.get("etsy_nom", ""),
        "ligne1": fiche.get("etsy_ligne1", ""),
        "ligne2": fiche.get("etsy_ligne2", ""),
        "ville": fiche.get("etsy_ville", ""),
        "etat": fiche.get("etsy_etat", ""),
        "code_postal": fiche.get("etsy_code_postal", ""),
        "pays_iso": fiche.get("pays_iso", ""),
        # La civilite n'est exigee que par Colissimo Pro (France).
        "civilite_requise": fiche.get("pays_iso") == "FR",
        "adresse_formatee": fiche.get("adresse_brute", ""),
    }


def region_masquee(f: dict) -> str:
    """Region envoyee par Etsy (champ state) qu'il n'imprime pas dans l'adresse formatee : l'adresse
    postale du pays ne s'en sert pas. Renvoie "" sinon, ou pour les pays a code d'Etat."""
    etat = (f.get("etsy_etat") or "").strip()
    if not etat or f.get("pays_iso") in ETAT_OBLIGATOIRE:
        return ""
    return "" if etat.casefold() in (f.get("adresse_brute") or "").casefold() else etat


def retirer_region(a: dict, f: dict) -> None:
    """Filet de securite : la region masquee ne va ni en complement ni en etat_province."""
    region = region_masquee(f).casefold()
    if not region:
        return
    a["complement"] = ", ".join(x.strip() for x in (a.get("complement") or "").split(",")
                                if x.strip() and x.strip().casefold() != region)
    if (a.get("etat_province") or "").casefold() == region:
        a["etat_province"] = ""


def nettoyer(rep: dict) -> dict:
    """Ramene la reponse de l'IA aux champs attendus, avec les bons types."""
    a = {}
    for c in CHAMPS_ADRESSE:
        v = rep.get(c)
        if c == "professionnel":
            a[c] = bool(v) if not isinstance(v, str) else v.strip().lower() in ("true", "oui", "1")
        else:
            a[c] = "" if v is None else " ".join(str(v).split())
    if a["civilite"] not in ("Madame", "Monsieur"):
        a["civilite"] = ""
    al = rep.get("alertes") or []
    a["alertes_ia"] = [str(x).strip() for x in al if str(x).strip()] if isinstance(al, list) else [str(al)]
    return a


def analyser(fiches: list[dict], dossier_travail: Path, modele: str = "opus") -> dict[int, dict]:
    """Renvoie {receipt_id: adresse}. Leve ErreurAnalyse si rien n'est exploitable."""
    reponses = appeler_claude([entree_ia(f) for f in fiches], dossier_travail, modele)
    res: dict[int, dict] = {}
    attendus = {str(f["etsy_receipt_id"]) for f in fiches}
    for rep in reponses if isinstance(reponses, list) else []:
        if isinstance(rep, dict) and str(rep.get("id")) in attendus:
            res[int(rep["id"])] = nettoyer(rep)
    for f in fiches:
        a = res.get(f["etsy_receipt_id"])
        if a:
            retirer_region(a, f)
            if f.get("pays_iso") == "LU":  # filet : "L-4140" refuse par La Poste, "4140" attendu
                a["code_postal"] = re.sub(r"^L\s*-?\s*(?=\d{4}$)", "", a["code_postal"].upper())
            if f.get("pays_iso") != "FR":
                a["civilite"] = ""
            elif not a["civilite"]:
                a["civilite"] = "Monsieur"
    if not res:
        raise ErreurAnalyse("L'IA n'a renvoyé aucune adresse exploitable.")
    return res


def analyser_chacune(fiches: list[dict], dossier_travail: Path, modele: str, sur_resultat,
                     en_parallele: int = 3) -> None:
    """Analyse chaque adresse dans son propre appel (meilleure qualite), quelques-unes
    en parallele. Appelle sur_resultat(fiche, adresse_ou_None, erreur_ou_None) au fil de l'eau."""
    from concurrent.futures import ThreadPoolExecutor, as_completed

    def une(f: dict):
        try:
            return analyser([f], dossier_travail, modele)[f["etsy_receipt_id"]], None
        except ErreurAnalyse as e:
            return None, str(e)
        except Exception as e:  # noqa: BLE001
            return None, f"Erreur inattendue : {e}"

    with ThreadPoolExecutor(max_workers=en_parallele) as pool:
        taches = {pool.submit(une, f): f for f in fiches}
        for t in as_completed(taches):
            adresse, erreur = t.result()
            sur_resultat(taches[t], adresse, erreur)


# ---------- controles par du code ----------
FORMATS_CP = {
    "FR": r"\d{5}", "DE": r"\d{5}", "IT": r"\d{5}", "ES": r"\d{5}", "FI": r"\d{5}",
    "EE": r"\d{5}", "HR": r"\d{5}", "LT": r"(LT-)?\d{5}", "BE": r"\d{4}", "AT": r"\d{4}",
    "DK": r"\d{4}", "LU": r"\d{4}", "HU": r"\d{4}", "SI": r"\d{4}", "BG": r"\d{4}",
    "CY": r"\d{4}", "CH": r"\d{4}", "NO": r"\d{4}", "AU": r"\d{4}", "NZ": r"\d{4}",
    "LV": r"(LV-)?\d{4}", "NL": r"\d{4} ?[A-Z]{2}", "PL": r"\d{2}-\d{3}",
    "PT": r"\d{4}-\d{3}", "SE": r"\d{3} ?\d{2}", "CZ": r"\d{3} ?\d{2}", "SK": r"\d{3} ?\d{2}",
    "GR": r"\d{3} ?\d{2}", "RO": r"\d{6}", "MT": r"[A-Z]{3} ?\d{4}",
    "IE": r"[A-Z]\d[\dW] ?[A-Z\d]{4}",
    "GB": r"[A-Z]{1,2}\d[A-Z\d]? ?\d[A-Z]{2}",
    "CA": r"[A-Z]\d[A-Z] ?\d[A-Z]\d", "JP": r"\d{3}-?\d{4}", "SG": r"\d{6}",
    "US": r"\d{5}(-\d{4})?",
}
ETAT_OBLIGATOIRE = {"CA", "AU", "US"}
SANS_CODE_POSTAL = {"HK", "AE", "QA", "MO"}


def controler(f: dict) -> list[str]:
    """Controles sur la fiche effective. Renvoie la liste des alertes."""
    al = []
    pays = f.get("pays_iso", "")
    if not f.get("nom"):
        al.append("Nom du destinataire vide.")
    if not f.get("numero_voie"):
        al.append("Adresse incertaine : numéro et rue vides.")
    if not f.get("commune"):
        al.append("Commune vide.")
    cp = (f.get("code_postal") or "").upper().strip()
    if not cp:
        if pays == "IE":
            al.append("Eircode absent : à demander au client.")
        elif pays not in SANS_CODE_POSTAL:
            al.append("Code postal vide.")
    elif pays in FORMATS_CP and not re.fullmatch(FORMATS_CP[pays], cp):
        al.append(f"Code postal « {cp} » inhabituel pour {pays}.")
    if pays in ETAT_OBLIGATOIRE and not f.get("etat_province"):
        al.append("État ou province obligatoire pour ce pays.")
    return al
