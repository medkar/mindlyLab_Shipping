"""Fausses commandes d'essai dans la vraie base, une ou deux par colonne de la page Commandes.

    python outils\\fausses_commandes.py creer     (recree les fausses commandes, remises a zero)
    python outils\\fausses_commandes.py douane    (ajoute 3 commandes hors UE avec douane, pour essayer proformas et impressions)
    python outils\\fausses_commandes.py retirer   (les retire de la base, avec leur journal et leurs messages)

Numeros 900000001 et suivants (app.base.fausse) : l'outil ne cree rien pour elles (etiquette, lot,
facture, suivi Etsy, message, annulation) et « Actualiser » ne les retire pas.
« douane » : leur proforma est une proforma « ESSAI » (exports/essais, hors de 99-FACTURES) ; « Tout traiter »
leur donne un numero de colis fictif dont l'etiquette est la copie d'une ancienne etiquette de
Telechargements, pour essayer les impressions. « retirer » range ces copies dans archives/fausses-commandes.
Noms, adresses et messages fictifs. Les articles reprennent de vraies fiches de la boutique (photos).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import shutil
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import config, etiquettes, fiche  # noqa: E402
from app.base import FAUSSE_MAX, FAUSSE_MIN, Base  # noqa: E402

PRODUITS = {
    "programmer": (1401242459, 8738932188, "Programmer Puzzle Cube – Coding 3x3 Geeky Decorative Puzzle", 2990, [("Stand / Socle", "Black / Noir")]),
    "programmer-blanc": (1401242459, 8738932188, "Programmer Puzzle Cube – Coding 3x3 Geeky Decorative Puzzle", 2990, [("Stand / Socle", "White / Blanc")]),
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
    (900000004, "FR", "Hugo", "Martin", "5 avenue du Test", "75011", "Paris", [("programmer", 2), ("programmer-blanc", 1)], {}),
    (900000005, "IT", "Giulia", "Rossi", "Via Esempio 21", "20121", "Milano", [("mendeleiev", 1)], {"statut": "préparée"}),
    (900000006, "ES", "Pablo", "García", "Calle Ficticia 9", "28001", "Madrid", [("physique", 1)],
     {"statut": "préparée", "suivi": "CB900000006FR", "imprimee": True}),
    (900000007, "FR", "Léa", "Bernard", "8 place du Modèle", "13001", "Marseille", [("chimie", 1)],
     {"statut": "préparée", "suivi": "8J90000000007"}),
]

# Hors UE, avec douane (action « douane ») : (... memes champs ..., reglages avec service, numero fictif, etiquette)
DOUANE = [
    (900000011, "GB", "Oliver", "Bennett", "14 Sample Road", "EC1A 1BB", "London", [("pi", 1), ("monde", 1)],
     {"service": "colissimo_pro", "essai_suivi": "8J90000000011", "source": "Z0*.pdf"}),
    (900000012, "CA", "Chloé", "Tremblay", "123 Example Street", "H2X 1Y4", "Montréal", [("mendeleiev", 1)],
     {"etat": "QC", "essai_suivi": "LL900000012FR", "source": "MyDelivengo*.pdf"}),
    (900000013, "GB", "Emily", "Clarke", "7 Test Lane", "M1 1AE", "Manchester", [("chimie", 1)],
     {"essai_suivi": "CB900000013FR", "source": "Colissimo_*.pdf"}),
]
TELECHARGEMENTS = Path.home() / "Downloads"
ARCHIVES = Path(__file__).resolve().parent.parent / "archives" / "fausses-commandes"
ESSAIS = Path(__file__).resolve().parent.parent / "exports" / "essais"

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
            "state": r.get("etat", ""), "zip": cp, "country_iso": pays,
            "formatted_address": f"{nom_complet}\n{rue}\n{cp} {commune}\n{pays}",
            "buyer_email": "", "buyer_user_id": rid, "status": "Paid", "is_paid": True, "is_shipped": False,
            "created_timestamp": int(time.time()) - abs(900000008 - rid) * 1800, "create_timestamp": int(time.time()),
            "subtotal": M(sous_total), "total_price": M(sous_total), "total_shipping_cost": M(650),
            "grandtotal": M(sous_total + 650), "total_tax_cost": M(0), "total_vat_cost": M(0),
            "message_from_buyer": r.get("message"), "is_gift": bool(r.get("cadeau")),
            "gift_message": r.get("cadeau", ""), "gift_sender": prenom if r.get("cadeau") else "",
            "transactions": transactions, "shipments": [], "refunds": []}


def adresse(prenom, nom, rue, cp, commune, r) -> dict:
    return {"civilite": "", "prenom": prenom, "nom": f"ESSAI {nom}", "societe": "", "professionnel": False,
            "numero_voie": rue, "batiment": "", "complement": "", "code_postal": cp, "commune": commune,
            "etat_province": r.get("etat", ""), "alertes_ia": r.get("alertes_ia", [])}


def retirer(cx: sqlite3.Connection, seule: int | None = None) -> None:
    plage = (seule, seule) if seule else (FAUSSE_MIN, FAUSSE_MAX)
    if not seule:
        _archiver_copies()
    cx.execute("DELETE FROM commandes WHERE etsy_receipt_id BETWEEN ? AND ?", plage)
    cx.execute("DELETE FROM journal WHERE etsy_receipt_id BETWEEN ? AND ?", plage)
    convs = [r[0] for r in cx.execute("SELECT id FROM conversations WHERE receipt_id BETWEEN ? AND ?", plage)]
    for cid in convs:
        cx.execute("DELETE FROM messages WHERE conv_id=?", (cid,))
        cx.execute("DELETE FROM conversations WHERE id=?", (cid,))


def _archiver_copies() -> None:
    """Range dans archives/ les etiquettes copiees et les proformas d'essai (rien n'est efface)."""
    fichiers = [etiquettes.dossier(s) / f"{r['essai_suivi']}.pdf" for *_, r in DOUANE
                for s in etiquettes.SOUS_DOSSIERS] + sorted(ESSAIS.glob("proforma-essai-*.pdf"))
    for p in fichiers:
        if p.exists():
            ARCHIVES.mkdir(parents=True, exist_ok=True)
            cible = ARCHIVES / f"{dt.datetime.now():%Y%m%d-%H%M%S}-{p.name}"
            shutil.move(str(p), str(cible))


def source_etiquette(motif: str) -> Path:
    """Ancienne etiquette de Telechargements, la plus recente du bon genre."""
    for p in sorted(TELECHARGEMENTS.glob(motif), key=lambda x: x.stat().st_mtime, reverse=True):
        from pypdf import PdfReader
        n = len(PdfReader(str(p)).pages)
        if motif.startswith("Colissimo_"):   # Coliship hors UE : une etiquette puis les 4 CN23 en A4
            if n == 5 and etiquettes.pages_documents(p) == [1, 2, 3, 4]:
                return p
        else:
            return p
    raise SystemExit(f"Aucune ancienne étiquette {motif} dans {TELECHARGEMENTS}")


def copier_etiquette(source: Path, service: str, numero: str) -> Path:
    """Copie sous le numero fictif ; d'un Colissimo Pro a plusieurs etiquettes, seule la premiere page."""
    from pypdf import PdfReader, PdfWriter
    cible = etiquettes.dossier(service) / f"{numero}.pdf"
    cible.parent.mkdir(parents=True, exist_ok=True)
    if service == "colissimo_pro":
        w = PdfWriter()
        w.add_page(PdfReader(str(source)).pages[0])
        with open(cible, "wb") as fh:
            w.write(fh)
    else:
        shutil.copyfile(source, cible)
    return cible


def inserer(cx: sqlite3.Connection, commandes: list) -> None:
    maintenant = dt.datetime.now().isoformat(timespec="seconds")
    for rid, pays, prenom, nom, rue, cp, commune, articles, r in commandes:
        b = brut(rid, pays, prenom, nom, rue, cp, commune, articles, r)
        f = fiche.construire(b)
        if r.get("essai_suivi"):
            f["essai_suivi"] = r["essai_suivi"]
        corrections = {"service": r["service"]} if r.get("service") else {}
        cx.execute("INSERT INTO commandes (etsy_receipt_id, statut, fiche, brut, a_expedier, n_suivi, cree_le, maj_le,"
                   " adresse, adresse_source, adresse_ia, corrections, email_etsy, exporte_le, etiquette_imprimee_le)"
                   " VALUES (?,?,?,?,1,?,?,?,?,?,?,?,?,?,?)",
                   (rid, r.get("statut", "nouvelle"), json.dumps(f), json.dumps(b), r.get("suivi"), maintenant, maintenant,
                    json.dumps(adresse(prenom, nom, rue, cp, commune, r)), "ia", None, json.dumps(corrections),
                    f"essai.{prenom.lower()}@example.com", maintenant if r.get("statut") else None,
                    maintenant if r.get("imprimee") else None))
        cx.execute("INSERT INTO journal (quand, etsy_receipt_id, action, detail) VALUES (?,?,?,?)",
                   (maintenant, rid, "recuperation", "Fausse commande d'essai créée (outils/fausses_commandes.py)"))


def douane(cx: sqlite3.Connection) -> None:
    """Ajoute (ou remet a zero) les 3 commandes hors UE ; les autres fausses commandes restent."""
    for rid, *_ in DOUANE:
        retirer(cx, rid)
    _archiver_copies()
    for *_, r in DOUANE:
        service = r.get("service") or ("delivengo" if r["essai_suivi"].startswith("LL") else "coliship")
        src = source_etiquette(r["source"])
        print(f"{r['essai_suivi']} ({service}) : copie de {src.name}")
        copier_etiquette(src, service, r["essai_suivi"])
    inserer(cx, DOUANE)


def creer(cx: sqlite3.Connection) -> None:
    retirer(cx)
    inserer(cx, COMMANDES)
    maintenant = dt.datetime.now().isoformat(timespec="seconds")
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
    if action not in ("creer", "douane", "retirer"):
        print(__doc__)
        sys.exit(1)
    base = Base(config.charger().fichier_base)
    base.initialiser()
    with base._cx() as cx:
        {"creer": creer, "douane": douane, "retirer": retirer}[action](cx)
        n = cx.execute("SELECT COUNT(*) FROM commandes WHERE etsy_receipt_id BETWEEN ? AND ?", (FAUSSE_MIN, FAUSSE_MAX)).fetchone()[0]
    print(f"{action} : {n} fausse(s) commande(s) dans la base.")


if __name__ == "__main__":
    main()
