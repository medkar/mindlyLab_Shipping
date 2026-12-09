"""Fiche effective d'une commande : Etsy + regles, puis adresse analysee,
puis corrections de Mehdi. C'est cette fiche que liront tous les services."""
from __future__ import annotations

import re
from pathlib import Path

from . import analyse, coliship, photos, regles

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
EMAIL_INTROUVABLE = "-"  # valeur de email_etsy quand Claude n'a pas trouve l'e-mail sur Etsy
FICHIER_MENTIONS = Path(__file__).parent.parent / "mentions_boite.toml"


def mentions_boite() -> dict[str, str]:
    """Texte a ecrire sur la boite, par pays. Relu a chaque affichage."""
    try:
        data = tomllib.loads(FICHIER_MENTIONS.read_text(encoding="utf-8-sig"))
    except Exception:  # noqa: BLE001  (fichier absent ou mal forme : pas de mention)
        return {}
    return {
        pays.upper(): str(v.get("texte", "")).strip()
        for pays, v in data.items()
        if isinstance(v, dict) and str(v.get("texte", "")).strip()
    }


def _mention(f: dict) -> str:
    """Mention a ecrire sur la boite. Le texte vient de mentions_boite.toml pour les pays
    connus. Pour un autre pays hors UE (Etats-Unis exclus) ou Etsy a collecte une taxe,
    l'outil previent seulement : Mehdi verifie sur la commande Etsy."""
    pays = f.get("pays_iso", "")
    texte = _remplir_mention(mentions_boite().get(pays, ""), f)
    taxe = f.get("taxe_collectee")  # None pour une commande lue avant l'ajout de ce champ
    if texte:
        if taxe == 0:
            texte += "   (Etsy n'a collecté aucune taxe sur cette commande : vérifie sur Etsy si la mention est demandée)"
        return texte
    if taxe and pays not in regles.UE and pays not in ("US", "FR"):
        return (f"Etsy a collecté {_prix(taxe, f.get('devise', ''))} de taxe pour ce pays : "
                "vérifie sur la commande Etsy si une mention est demandée sur la boîte.")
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
    corr = c.get("corrections") or {}
    if corr.get("pays_iso"):   # pays corrige : service, douane et alertes du nouveau pays
        f.update(regles_pays(c["fiche"], corr["pays_iso"]))
        avant = set(regles.service_pour(c["fiche"].get("pays_iso", ""))[2])
        alertes = [x for x in alertes if x not in avant] + regles.service_pour(corr["pays_iso"])[2]
    for k, v in corr.items():
        f[k] = v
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
    # sans doublon, dans l'ordre ; les alertes deja vues et levees par Mehdi sont mises a part
    vues = set(c.get("alertes_vues") or [])
    alertes = list(dict.fromkeys(alertes))
    f["alertes"] = [x for x in alertes if x not in vues]
    f["alertes_vues"] = [x for x in alertes if x in vues]
    # Deux mises en evidence demandees par Mehdi, cumulables sur une meme commande.
    f["a_message_cadeau"] = bool(f.get("message_cadeau"))
    f["mention_boite"] = _mention(f)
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
    return b
