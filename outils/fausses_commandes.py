"""Fausses commandes d'essai dans la vraie base, une ou deux par colonne de la page Commandes.

    python outils\\fausses_commandes.py creer     (recree les fausses commandes, remises a zero)
    python outils\\fausses_commandes.py retirer   (les retire de la base, avec leur journal et leurs messages)

Numeros 900000001 et suivants (app.base.fausse) : l'outil ne cree rien pour elles (etiquette, lot,
proforma, facture, suivi Etsy, message, annulation) et « Actualiser » ne les retire pas.
Noms, adresses et messages fictifs. Les articles reprennent de vraies fiches de la boutique (photos).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import config, fiche  # noqa: E402
from app.base import FAUSSE_MAX, FAUSSE_MIN, Base  # noqa: E402

PRODUITS = {
    "programmer": (1401242459, 8738932188, "Programmer Puzzle Cube – Coding 3x3 Geeky Decorative Puzzle", 2990, [("Stand / Socle", "Black / Noir")]),
    "chimie": (1321798339, 7197415806, "Organic Chemistry Puzzle Cube – Science 3x3 Geeky Decorative Puzzle", 2990, [("Stickers color / Couleur autocollants", "Black / Noir"), ("Stand / Socle", "Black / Noir")]),
    "physique": (1312509091, 7197407096, "Physics Puzzle Cube – Science 3x3 Decorative Puzzle with Formulas", 2990, [("Stickers color / Couleur autocollants", "Black / Noir"), ("Stand / Socle", "White / Blanc")]),
    "mendeleiev": (1535018270, 7245376641, "Periodic Table Puzzle Cube – Science 3x3 Educational Decorative Puzzle", 2990, [("Stickers color / Couleur autocollants", "Black"), ("Stand / Socle", "White / Blanc")]),
    "pi": (1298507900, 7197378576, "Pi Puzzle Cube – Math 3x3 Geeky Science Decorative Puzzle", 2990, [("Stickers color / Couleur autocollants", "Black and white"), ("Stand / Socle", "Black / Noir")]),
    "monde": (1555886872, 7197351334, "World Map Puzzle Cube – 3x3 Decorative Globe Geography Puzzle", 3290, [("Colors / Couleurs", "Black")]),
}

# (numero, pays, prenom, nom, numero et rue, code postal, commune, articles [(produit, quantite)], reglages)
COMMANDES = [
    (900000001, "FR", "Camille", "Durand", "12 rue de l'Exemple", "69003", "Lyon", [("pi", 1)],
     {"alertes_ia": ["Numéro de rue à confirmer : « 12 » ou « 12 bis » ?"], "message": "Merci de bien protéger le socle !"}),
    (900000002, "BE", "Lucas", "Peeters", "Voorbeeldstraat 7", "2000", "", [("monde", 1)], {}),
    (900000003, "DE", "Lena", "Schmidt", "Musterweg 3", "10115", "Berlin", [("chimie", 1), ("physique", 1)],
     {"cadeau": "Alles Gute zum Geburtstag, Tom!"}),
    (900000004, "FR", "Hugo", "Martin", "5 avenue du Test", "75011", "Paris", [("programmer", 2)], {}),
    (900000005, "IT", "Giulia", "Rossi", "Via Esempio 21", "20121", "Milano", [("mendeleiev", 1)], {"statut": "préparée"}),
    (900000006, "ES", "Pablo", "García", "Calle Ficticia 9", "28001", "Madrid", [("physique", 1)],
     {"statut": "préparée", "suivi": "CB900000006FR"}),
    (900000007, "FR", "Léa", "Bernard", "8 place du Modèle", "13001", "Marseille", [("chimie", 1)],
     {"statut": "préparée", "suivi": "8J90000000007"}),
]

# Une fausse conversation, pour l'onglet Messages (le dernier message attend une reponse)
MESSAGES = {900000003: [
    ("recu", "Hallo! Könnten Sie das Paket bitte als Geschenk verpacken? Danke!", "Bonjour ! Pourriez-vous emballer le colis en cadeau ? Merci !"),
    ("envoye", "Hallo Lena, sehr gerne! Viele Grüße, Patrice", "Bonjour Lena, avec plaisir ! Bien cordialement, Patrice"),
    ("recu", "Super, und kann ich noch eine Karte dazulegen lassen?", "Super, et est-ce que je peux faire ajouter une carte ?"),
]}


def M(montant: int) -> dict:
    return {"amount": montant, "divisor": 100, "currency_code": "EUR"}


def brut(rid, pays, prenom, nom, rue, cp, commune, articles, r) -> dict:
    nom_complet = f"ESSAI {prenom} {nom}"
    transactions = []
    for cle, q in articles:
        lid, img, titre, prix, variantes = PRODUITS[cle]
        transactions.append({"title": titre, "quantity": q, "price": M(prix), "shipping_cost": M(0),
                             "listing_id": lid, "listing_image_id": img,
                             "variations": [{"formatted_name": n, "formatted_value": v} for n, v in variantes],
                             "expected_ship_date": int(time.time()) + 2 * 86400})
    sous_total = sum(PRODUITS[c][3] * q for c, q in articles)
    return {"receipt_id": rid, "name": nom_complet, "first_line": rue, "second_line": "", "city": commune,
            "state": "", "zip": cp, "country_iso": pays,
            "formatted_address": f"{nom_complet}\n{rue}\n{cp} {commune}\n{pays}",
            "buyer_email": "", "buyer_user_id": rid, "status": "Paid", "is_paid": True, "is_shipped": False,
            "created_timestamp": int(time.time()) - (900000008 - rid) * 1800, "create_timestamp": int(time.time()),
            "subtotal": M(sous_total), "total_price": M(sous_total), "total_shipping_cost": M(650),
            "grandtotal": M(sous_total + 650), "total_tax_cost": M(0), "total_vat_cost": M(0),
            "message_from_buyer": r.get("message"), "is_gift": bool(r.get("cadeau")),
            "gift_message": r.get("cadeau", ""), "gift_sender": prenom if r.get("cadeau") else "",
            "transactions": transactions, "shipments": [], "refunds": []}


def adresse(prenom, nom, rue, cp, commune, r) -> dict:
    return {"civilite": "", "prenom": prenom, "nom": f"ESSAI {nom}", "societe": "", "professionnel": False,
            "numero_voie": rue, "batiment": "", "complement": "", "code_postal": cp, "commune": commune,
            "etat_province": "", "alertes_ia": r.get("alertes_ia", [])}


def retirer(cx: sqlite3.Connection) -> None:
    plage = (FAUSSE_MIN, FAUSSE_MAX)
    cx.execute("DELETE FROM commandes WHERE etsy_receipt_id BETWEEN ? AND ?", plage)
    cx.execute("DELETE FROM journal WHERE etsy_receipt_id BETWEEN ? AND ?", plage)
    convs = [r[0] for r in cx.execute("SELECT id FROM conversations WHERE receipt_id BETWEEN ? AND ?", plage)]
    for cid in convs:
        cx.execute("DELETE FROM messages WHERE conv_id=?", (cid,))
        cx.execute("DELETE FROM conversations WHERE id=?", (cid,))


def creer(cx: sqlite3.Connection) -> None:
    retirer(cx)
    maintenant = dt.datetime.now().isoformat(timespec="seconds")
    for rid, pays, prenom, nom, rue, cp, commune, articles, r in COMMANDES:
        b = brut(rid, pays, prenom, nom, rue, cp, commune, articles, r)
        f = fiche.construire(b)
        cx.execute("INSERT INTO commandes (etsy_receipt_id, statut, fiche, brut, a_expedier, n_suivi, cree_le, maj_le,"
                   " adresse, adresse_source, adresse_ia, corrections, email_etsy, exporte_le) VALUES (?,?,?,?,1,?,?,?,?,?,?,?,?,?)",
                   (rid, r.get("statut", "nouvelle"), json.dumps(f), json.dumps(b), r.get("suivi"), maintenant, maintenant,
                    json.dumps(adresse(prenom, nom, rue, cp, commune, r)), "ia", None, "{}",
                    f"essai.{prenom.lower()}@example.com", maintenant if r.get("statut") else None))
        cx.execute("INSERT INTO journal (quand, etsy_receipt_id, action, detail) VALUES (?,?,?,?)",
                   (maintenant, rid, "recuperation", "Fausse commande d'essai créée (outils/fausses_commandes.py)"))
    for rid, msgs in MESSAGES.items():
        cid = f"essai-{rid}"
        cx.execute("INSERT INTO conversations (id, url, acheteur, receipt_id, langue, statut, dernier_le, maj_le)"
                   " VALUES (?,?,?,?,?,?,?,?)", (cid, "", "ESSAI fictif (à archiver)", rid, "de", "archive", maintenant, maintenant))
        for i, (sens, texte, fr) in enumerate(msgs):
            cx.execute("INSERT INTO messages (conv_id, sens, texte, traduction_fr, quand, pieces, cle) VALUES (?,?,?,?,?,?,?)",
                       (cid, sens, texte, fr, f"aujourd'hui {9 + i * 3}:00", "[]",
                        hashlib.sha1(f"{cid}|{sens}|{texte}".encode()).hexdigest()))


def main() -> None:
    action = (sys.argv[1:] or [""])[0]
    if action not in ("creer", "retirer"):
        print(__doc__)
        sys.exit(1)
    base = Base(config.charger().fichier_base)
    base.initialiser()
    with base._cx() as cx:
        creer(cx) if action == "creer" else retirer(cx)
        n = cx.execute("SELECT COUNT(*) FROM commandes WHERE etsy_receipt_id BETWEEN ? AND ?", (FAUSSE_MIN, FAUSSE_MAX)).fetchone()[0]
    print(f"{action} : {n} fausse(s) commande(s) dans la base.")


if __name__ == "__main__":
    main()
