"""Construction de la fiche commande standard a partir d'une commande Etsy.

Etape 1 : champs venant d'Etsy et des regles. Les champs d'adresse decoupes
(nom, prenom, numero_voie, batiment...) seront remplis par l'analyse IA (etape 2).
"""
from __future__ import annotations

import datetime as dt
import html

from . import regles


def _montant(m: dict | None) -> tuple[float | None, str | None]:
    if not isinstance(m, dict) or m.get("amount") is None:
        return None, None
    div = m.get("divisor") or 100
    return round(m["amount"] / div, 2), m.get("currency_code")


def construire(r: dict) -> dict:
    articles = []
    for t in r.get("transactions") or []:
        prix, _ = _montant(t.get("price"))
        variantes = ", ".join(
            f"{v.get('formatted_name')}: {v.get('formatted_value')}"
            for v in (t.get("variations") or [])
            if v.get("formatted_value")
        )
        articles.append(
            {
                "intitule": t.get("title") or "",
                "quantite": int(t.get("quantity") or 0),
                "prix_unitaire": prix,
                "variantes": variantes,
                "sku": t.get("sku") or "",
                "listing_id": t.get("listing_id"),
                "variations": [[v.get("formatted_name") or "", v.get("formatted_value") or ""]
                               for v in (t.get("variations") or [])],
            }
        )
    nb = sum(a["quantite"] for a in articles)
    pays = (r.get("country_iso") or "").upper()
    service, proforma, alertes = regles.service_pour(pays)
    valeur, devise = _montant(r.get("subtotal"))
    port, _ = _montant(r.get("total_shipping_cost"))
    # Taxe collectee par Etsy aupres de l'acheteur (TVA britannique, GST, etc.) : c'est le
    # signe qu'une reference fiscale peut etre demandee sur la boite.
    taxe = (_montant(r.get("total_tax_cost"))[0] or 0) + (_montant(r.get("total_vat_cost"))[0] or 0)
    if devise and devise != "EUR":
        alertes.append(f"Montants en {devise} : la douane attend des euros.")
    if nb == 0:
        alertes.append("Aucun article lu dans la commande.")
    if r.get("message_from_buyer"):
        alertes.append("Message de l'acheteur à lire.")
    # L'API renvoie certains textes avec des entites HTML (&#39; pour l'apostrophe).
    message_cadeau = html.unescape(r.get("gift_message") or "").strip()
    ts = r.get("created_timestamp") or r.get("create_timestamp")
    date = dt.datetime.fromtimestamp(ts).strftime("%d/%m/%Y") if ts else ""
    return {
        "etsy_receipt_id": r.get("receipt_id"),
        "date_commande": date,
        "adresse_brute": r.get("formatted_address") or "",
        "etsy_nom": r.get("name") or "",
        "etsy_ligne1": r.get("first_line") or "",
        "etsy_ligne2": r.get("second_line") or "",
        "etsy_ville": r.get("city") or "",
        "etsy_etat": r.get("state") or "",
        "etsy_code_postal": r.get("zip") or "",
        "pays_iso": pays,
        "suffixe_pays_facture": regles.suffixe_pays_facture(pays),
        "email": r.get("buyer_email") or "",
        "telephone": "",
        "message_acheteur": html.unescape(r.get("message_from_buyer") or ""),
        "message_cadeau": message_cadeau,
        "expediteur_cadeau": html.unescape(r.get("gift_sender") or "").strip(),
        "articles": articles,
        "nb_cubes": nb,
        "poids_colis_kg": regles.poids_colis_kg(nb) if nb else None,
        "poids_net_douane_kg": regles.poids_net_douane_kg(nb) if nb else None,
        "valeur_articles": valeur,
        "frais_port": port,
        "taxe_collectee": round(taxe, 2),
        "devise": devise or "",
        "service": service,
        "service_libelle": regles.SERVICES[service],
        "proforma_requise": proforma,
        "alertes": alertes,
    }
