"""Fiche effective d'une commande : Etsy + regles, puis adresse analysee,
puis corrections de Mehdi. C'est cette fiche que liront tous les services."""
from __future__ import annotations

import re
from pathlib import Path

from . import analyse, coliship, photos, regles
from .base import fausse

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # pragma: no cover
    import tomli as tomllib

CHAMPS_CORRIGEABLES = {
    # nom du champ -> type
    "pays_iso": str,   # en premier : le service et la douane par defaut en dependent
    "email": str, "telephone": str, "service": str, "proforma_requise": bool,
    "poids_colis_kg": float, "poids_net_douane_kg": float,
    "valeur_articles": float, "frais_port": float,
}
# Une commande exportee (ou une ancienne commande ignoree) ne se modifie plus sans la rouvrir.
STATUTS_FIGES = {"ignorée", "préparée"}
# Commande francaise sans prenom (le formulaire Colissimo Pro en exige un) : choix de Mehdi, 16 decembre
PRENOM_INCONNU = "NC."
EMAIL_INTROUVABLE = "-"  # valeur de email_etsy quand Claude n'a pas trouve l'e-mail sur Etsy
FICHIER_MENTIONS = Path(__file__).parent.parent / "mentions_boite.toml"
# Alerte tant que Claude n'a pas lu la page Etsy de la commande (choix de Mehdi, 13 decembre) : la commande
# reste « A verifier » au lieu de partir sans e-mail (Coliship UE) ou sans autocollant (Royaume-Uni...).
# Texte fixe : « C'est verifie » la leve si la releve n'aboutit pas.
PAGE_ETSY_A_LIRE = "E-mail et mention pour la boîte pas encore lus sur Etsy (relève par Claude en cours)."
MENTION_ABSENTE = "Etsy a collecté la taxe mais n'affiche aucune mention pour la boîte : vérifie sur la commande Etsy."


def mentions_boite() -> dict[str, dict]:
    """Regle de mention par pays (mentions_boite.toml), relue a chaque affichage :
    {"texte": texte fixe, "sur_la_commande": True si le texte est a lire sur la page Etsy de la commande,
    "modele": lignes a imprimer, avec {numero} et {montant} lus sur cette page}."""
    try:
        data = tomllib.loads(FICHIER_MENTIONS.read_text(encoding="utf-8-sig"))
    except Exception:  # noqa: BLE001  (fichier absent ou mal forme : pas de mention)
        return {}
    regles_ = {}
    for pays, v in data.items():
        if not isinstance(v, dict):
            continue
        texte, lire = str(v.get("texte", "")).strip(), bool(v.get("sur_la_commande"))
        modele = v.get("modele")
        if texte or lire:
            regles_[pays.upper()] = {"texte": texte, "sur_la_commande": lire,
                                     "modele": [str(x) for x in modele] if isinstance(modele, list) else []}
    return regles_


def _livres(texte: str) -> str:
    """« 23,45 £GB », « £23.45 », « 1 234,50 GBP » -> « £23.45 », « £1234.50 » ; "" sans montant en livres."""
    if not re.search(r"£|GBP", texte):
        return ""
    m = re.search(r"\d(?:[\d\s.,]*\d)?", texte)
    if not m:
        return ""
    brut = re.sub(r"\s", "", m.group())
    d = re.fullmatch(r"(.*?)(?:[.,](\d{1,2}))?", brut)   # separateur suivi de 1 ou 2 chiffres : les pence
    return f"£{re.sub(r'[.,]', '', d.group(1))}.{(d.group(2) or '').ljust(2, '0')}"


def _selon_modele(modele: list[str], lignes: list[str]) -> list[str]:
    """Numero de TVA et montant lus sur Etsy, presentes avec leur libelle (demande de Mehdi, 14 decembre :
    « 370 6004 28 » seul ne dit rien). Un element non reconnu : lignes d'Etsy telles quelles. Une ligne
    d'Etsy qui contient autre chose est gardee a la suite."""
    numero = montant = ""
    reste = []
    for l in lignes:
        n = re.search(r"(?<!\d)\d{3}\s?\d{4}\s?\d{2}(?!\d)", l)
        prix = _livres(l.replace(n.group(), " ") if n else l)
        if n:
            numero = numero or " ".join(n.group().split())
        montant = montant or prix
        if not n and not prix and l not in modele:
            reste.append(l)
    if not numero or not montant:
        return lignes
    return [x.replace("{numero}", numero).replace("{montant}", montant) for x in modele] + reste


def mention(f: dict, lue_sur_etsy: list | None) -> dict:
    """Mention a coller sur la boite (choix de Mehdi, 11 decembre) :
    1. le message qu'Etsy affiche sur la page de la commande, recopie par Claude (montant dans la
       devise du pays compris : Royaume-Uni, Singapour...) ;
    2. sinon, pour un pays ou Etsy demande une mention sans montant ni message sur la commande
       (Australie, Nouvelle-Zelande), le texte fixe de mentions_boite.toml, si Etsy a collecte la taxe ;
    3. pays « sur_la_commande » pas encore releve par Claude : a lire (pas d'etiquette d'ici la).
    Renvoie {"lignes": [...], "a_lire": bool, "absente": bool}."""
    lignes = [str(x).strip() for x in (lue_sur_etsy or []) if str(x).strip()]
    res = {"lignes": lignes, "a_lire": False, "absente": False}
    regle = mentions_boite().get(f.get("pays_iso", ""))
    if lignes:
        if regle and regle["modele"]:
            res["lignes"] = _selon_modele(regle["modele"], lignes)
        return res
    taxe = f.get("taxe_collectee")  # None pour une commande lue avant l'ajout de ce champ
    if not regle or taxe == 0:
        return res
    if regle["texte"]:
        res["lignes"] = [_remplir_mention(regle["texte"], f)]
    elif regle["sur_la_commande"]:
        res["a_lire" if lue_sur_etsy is None else "absente"] = True
    return res


def _texte_mention(m: dict) -> str:
    if m["lignes"]:
        return "  ·  ".join(m["lignes"])
    if m["a_lire"]:
        return "à lire sur la commande Etsy (Claude la relève avec l'e-mail de l'acheteur)"
    if m["absente"]:
        return "Etsy n'affiche aucune mention sur cette commande : vérifie sur la commande Etsy"
    return ""


def _prix(x, devise: str) -> str:
    return "" if x is None else f"{x:.2f} {devise}".strip().replace(".", ",")


def _remplir_mention(texte: str, f: dict) -> str:
    """Remplace {valeur} (articles seuls) et {total} (articles + port) dans la mention."""
    if not texte:
        return ""
    valeur, port, devise = f.get("valeur_articles"), f.get("frais_port"), f.get("devise", "")
    total = None if valeur is None else valeur + (port or 0)
    return texte.replace("{valeur}", _prix(valeur, devise)).replace("{total}", _prix(total, devise))


def regles_pays(fiche: dict, pays: str) -> dict:
    """Service et douane par defaut pour un pays corrige a la main (au lieu de ceux du pays d'Etsy)."""
    if not pays or pays == fiche.get("pays_iso"):
        return {"service": fiche.get("service"), "proforma_requise": fiche.get("proforma_requise")}
    service, proforma, _ = regles.service_pour(pays)
    return {"service": service, "proforma_requise": proforma}


def effective(c: dict) -> dict:
    f = dict(c["fiche"])
    alertes = list(f.get("alertes") or [])
    a = c.get("adresse")
    f["adresse_analysee"] = bool(a)
    for champ in analyse.CHAMPS_ADRESSE:
        f[champ] = (a or {}).get(champ, False if champ == "professionnel" else "")
    if a:
        alertes += a.get("alertes_ia") or []
    if not f.get("email") and c.get("email_etsy") not in (None, "", EMAIL_INTROUVABLE):
        f["email"] = c["email_etsy"]
    if not f.get("telephone") and c.get("telephone_etsy"):
        f["telephone"] = c["telephone_etsy"]
    corr = c.get("corrections") or {}
    if corr.get("pays_iso"):   # pays corrige : service, douane et alertes du nouveau pays
        f.update(regles_pays(c["fiche"], corr["pays_iso"]))
        avant = set(regles.service_pour(c["fiche"].get("pays_iso", ""))[2])
        alertes = [x for x in alertes if x not in avant] + regles.service_pour(corr["pays_iso"])[2]
    for k, v in corr.items():
        f[k] = v
    if (f["adresse_analysee"] and f.get("pays_iso") == "FR" and not f.get("societe")
            and not str(f.get("prenom") or "").strip()):
        f["prenom"] = PRENOM_INCONNU
    f["pays_nom"] = regles.NOMS_PAYS.get(f.get("pays_iso", ""), "")
    f["region_masquee"] = analyse.region_masquee(f) if f.get("pays_iso") == c["fiche"].get("pays_iso") else ""
    f["champs_corriges"] = sorted(corr)
    f["service_libelle"] = regles.SERVICES.get(f["service"], f["service"])
    if a:
        alertes += analyse.controler(f)
        if f["service"] == "coliship":
            alertes += coliship.controles(f)
    elif c.get("erreur_analyse"):
        alertes.append("Analyse de l'adresse en échec : " + c["erreur_analyse"])
    m = mention(f, c.get("mention_etsy"))
    # Page Etsy a lire par Claude : e-mail absent (ni Etsy, ni correction, ni deja cherche), ou mention a lire.
    f["page_etsy_a_lire"] = (f.get("service") != "non_traite" and not fausse(c.get("etsy_receipt_id"))
                             and (not (f.get("email") or c.get("email_etsy")) or m["a_lire"]))
    if f["page_etsy_a_lire"]:
        alertes.append(PAGE_ETSY_A_LIRE)
    if m["absente"]:   # autocollant impossible a imprimer : a verifier (« C'est verifie » si rien a coller)
        alertes.append(MENTION_ABSENTE)
    # sans doublon, dans l'ordre ; les alertes deja vues et levees par Mehdi sont mises a part
    vues = set(c.get("alertes_vues") or [])
    alertes = list(dict.fromkeys(alertes))
    f["alertes"] = [x for x in alertes if x not in vues]
    f["alertes_vues"] = [x for x in alertes if x in vues]
    # Deux mises en evidence demandees par Mehdi, cumulables sur une meme commande.
    f["a_message_cadeau"] = bool(f.get("message_cadeau"))
    f["mention_lignes"] = m["lignes"]            # a imprimer sur la planche d'autocollants
    f["mention_requise"] = bool(m["lignes"])
    f["mention_a_lire"] = m["a_lire"]
    f["mention_boite"] = _texte_mention(m)
    # Photo de chaque article (le numero d'annonce arrive a la lecture Etsy suivante
    # pour les commandes lues avant l'ajout des photos ; d'ici la, le titre suffit).
    articles = [dict(a) for a in f.get("articles") or []]
    noms = photos.libelles()
    courts = photos.libelles_courts()
    for a in articles:
        # Photo et nom reglés dans la page Produits (onglet Photos, « Dans les commandes »), nom affiche
        # tel quel ; a defaut, ceux de l'ancien module « Photos des produits », socle ajoute au nom.
        a["cle_combo"] = photos.cle_article(a.get("listing_id"), a.get("intitule", ""), a.get("variations"))
        infos = photos.infos_fiche(a.get("listing_id"), a.get("variations")) or {}
        a["photo"] = infos.get("photo") or a["cle_combo"]
        a["photo_presente"] = bool(a["photo"] and photos.fichier(a["photo"]))
        court = courts.get(a["cle_combo"]) or ""
        a["libelle_court"] = infos.get("nom") or " ".join(x for x in (court, photos.socle_de(a.get("variations"))) if x) if court else infos.get("nom") or ""
        a["nom_stock"] = court or a["libelle_court"]   # slide du stock : sans le socle quand on le connait
        a["libelle_prepa"] = a["libelle_court"] or noms.get(a["cle_combo"]) or " – ".join(
            x for x in (a.get("intitule", ""), a.get("variantes", "")) if x)
    f["articles"] = articles
    # Le recapitulatif compte par modele et variation (« Physique noir ») ; le socle n'y figure pas.
    f["articles_prepa"] = [{"l": a["nom_stock"] or a["libelle_prepa"], "q": int(a.get("quantite") or 0),
                            "p": a["photo"] if a["photo_presente"] else ""} for a in articles]
    f["statut"] = c["statut"]
    f["adresse_source"] = c.get("adresse_source")
    f["n_facture"] = c.get("n_facture")
    f["fichier_facture"] = c.get("fichier_facture")
    f["exporte_le"] = c.get("exporte_le")
    f["fichier_export"] = c.get("fichier_export")
    f["n_suivi"] = c.get("n_suivi")
    f["suivi_envoye_le"] = c.get("suivi_envoye_le")
    f["alerte_etsy"] = c.get("alerte_etsy")
    f["etiquette_imprimee_le"] = c.get("etiquette_imprimee_le")
    f["proforma_imprimee_le"] = c.get("proforma_imprimee_le")
    f["mention_imprimee_le"] = c.get("mention_imprimee_le")
    return f


def bloquants(f: dict) -> list[str]:
    """Ce qui empeche de valider."""
    b = []
    if f["service"] == "non_traite":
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
