"""Base locale SQLite : commandes et journal."""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS commandes (
    etsy_receipt_id INTEGER PRIMARY KEY,
    statut TEXT NOT NULL DEFAULT 'nouvelle',
    fiche TEXT NOT NULL,          -- champs venant d'Etsy et des regles (JSON)
    brut TEXT NOT NULL,           -- reponse Etsy telle quelle (JSON)
    a_expedier INTEGER NOT NULL DEFAULT 1,  -- vue a la derniere recuperation
    n_facture INTEGER,
    n_suivi TEXT,
    cree_le TEXT NOT NULL,
    maj_le TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS journal (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    quand TEXT NOT NULL,
    etsy_receipt_id INTEGER,
    action TEXT NOT NULL,
    detail TEXT
);
"""
# Colonnes ajoutees a l'etape 2.
COLONNES_PLUS = {
    "adresse": "TEXT",          # adresse decoupee en vigueur (JSON)
    "adresse_source": "TEXT",   # 'ia' ou 'manuel'
    "adresse_ia": "TEXT",       # derniere proposition de l'IA, gardee pour comparaison
    "corrections": "TEXT",      # champs hors adresse corriges par Mehdi (JSON)
    "erreur_analyse": "TEXT",
    "fichier_facture": "TEXT",  # nom du PDF de proforma dans 99-FACTURES (etape 3)
    "exporte_le": "TEXT",       # date de l'export vers le service d'expedition (etape 4)
    "fichier_export": "TEXT",   # nom du fichier d'import genere
    "suivi_envoye_le": "TEXT",  # date d'envoi du numero de suivi a Etsy (etape 6)
    # E-mail de l'acheteur lu par Claude sur la page de la commande (l'API Etsy ne le donne pas).
    # « - » : cherche, introuvable (pour ne pas relancer la recherche a chaque lecture).
    "email_etsy": "TEXT",
    # Telephone de l'acheteur lu par Claude sur la meme page, quand Etsy l'affiche (sinon NULL)
    "telephone_etsy": "TEXT",
    # Alertes que Mehdi a vues et levees (« C'est verifie »), JSON : elles ne retiennent plus la
    # commande dans « A verifier ». Une alerte nouvelle ou differente l'y renvoie.
    "alertes_vues": "TEXT",
    # Impressions lancees depuis l'outil (etiquette Colissimo Pro / Delivengo sur la VEVOR, proforma sur l'Epson)
    "etiquette_imprimee_le": "TEXT",
    "proforma_imprimee_le": "TEXT",
    # Suivi envoye mais commande encore ouverte sur Etsy a la verification : texte de l'alerte
    "alerte_etsy": "TEXT",
    # Mention a mettre sur la boite, recopiee par Claude du message d'Etsy sur la page de la commande
    # (JSON : liste des textes a ecrire, [] si Etsy n'en affiche pas ; NULL : pas encore lue).
    "mention_etsy": "TEXT",
    # Mention imprimee sur une planche d'autocollants (Avery J8163)
    "mention_imprimee_le": "TEXT",
}


# Fausses commandes d'essai (creees par outils/fausses_commandes.py) : numeros hors de la plage
# d'Etsy. L'outil les affiche mais ne cree rien pour elles (etiquette, lot, proforma, facture,
# suivi, message, annulation) et la lecture des commandes Etsy ne les retire pas.
FAUSSE_MIN, FAUSSE_MAX = 900_000_001, 900_000_999


def fausse(rid) -> bool:
    try:
        return FAUSSE_MIN <= int(rid) <= FAUSSE_MAX
    except (TypeError, ValueError):
        return False


def _maintenant() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


# Compteur de modifications : avance a chaque ecriture validee, quelle qu'en soit l'origine
# (page, fil d'analyse, releve des suivis...). La page Commandes s'en sert pour se mettre a jour.
GENERATION = [0]


class _Connexion(sqlite3.Connection):
    def __exit__(self, typ, val, tb):
        r = super().__exit__(typ, val, tb)
        if typ is None and self.total_changes:
            GENERATION[0] += 1
        return r


class Base:
    def __init__(self, chemin: Path):
        self.chemin = chemin

    def _cx(self) -> sqlite3.Connection:
        cx = sqlite3.connect(self.chemin, timeout=15, factory=_Connexion)
        cx.row_factory = sqlite3.Row
        return cx

    def initialiser(self) -> None:
        with self._cx() as cx:
            cx.executescript(SCHEMA)
            presentes = {r["name"] for r in cx.execute("PRAGMA table_info(commandes)")}
            for nom, typ in COLONNES_PLUS.items():
                if nom not in presentes:
                    cx.execute(f"ALTER TABLE commandes ADD COLUMN {nom} {typ}")

    def journal(self, action: str, detail: str = "", receipt_id: int | None = None) -> None:
        with self._cx() as cx:
            cx.execute(
                "INSERT INTO journal (quand, etsy_receipt_id, action, detail) VALUES (?,?,?,?)",
                (_maintenant(), receipt_id, action, detail),
            )

    def enregistrer_recuperation(self, fiches: list[tuple[dict, dict]]) -> tuple[int, int]:
        """fiches = [(fiche, brut)]. Renvoie (nouvelles, total). Ne touche ni au statut,
        ni a l'adresse analysee, ni aux corrections des commandes deja connues."""
        m = _maintenant()
        nouvelles = 0
        with self._cx() as cx:
            cx.execute("UPDATE commandes SET a_expedier = 0 WHERE etsy_receipt_id NOT BETWEEN ? AND ?",
                       (FAUSSE_MIN, FAUSSE_MAX))
            for fiche, brut in fiches:
                rid = fiche["etsy_receipt_id"]
                existe = cx.execute(
                    "SELECT 1 FROM commandes WHERE etsy_receipt_id = ?", (rid,)
                ).fetchone()
                if existe:
                    cx.execute(
                        "UPDATE commandes SET fiche=?, brut=?, a_expedier=1, maj_le=? "
                        "WHERE etsy_receipt_id=?",
                        (json.dumps(fiche), json.dumps(brut), m, rid),
                    )
                else:
                    nouvelles += 1
                    cx.execute(
                        "INSERT INTO commandes (etsy_receipt_id, fiche, brut, cree_le, maj_le) "
                        "VALUES (?,?,?,?,?)",
                        (rid, json.dumps(fiche), json.dumps(brut), m, m),
                    )
                    cx.execute(
                        "INSERT INTO journal (quand, etsy_receipt_id, action, detail) "
                        "VALUES (?,?,?,?)",
                        (m, rid, "recuperation", "Nouvelle commande lue sur Etsy"),
                    )
        return nouvelles, len(fiches)

    @staticmethod
    def _ligne(l: sqlite3.Row) -> dict:
        return {
            "etsy_receipt_id": l["etsy_receipt_id"],
            "statut": l["statut"],
            "fiche": json.loads(l["fiche"]),
            "adresse": json.loads(l["adresse"]) if l["adresse"] else None,
            "adresse_source": l["adresse_source"],
            "adresse_ia": json.loads(l["adresse_ia"]) if l["adresse_ia"] else None,
            "corrections": json.loads(l["corrections"]) if l["corrections"] else {},
            "erreur_analyse": l["erreur_analyse"],
            "n_facture": l["n_facture"],
            "fichier_facture": l["fichier_facture"],
            "exporte_le": l["exporte_le"],
            "fichier_export": l["fichier_export"],
            "n_suivi": l["n_suivi"],
            "suivi_envoye_le": l["suivi_envoye_le"],
            "email_etsy": l["email_etsy"] if "email_etsy" in l.keys() else None,
            "telephone_etsy": l["telephone_etsy"] if "telephone_etsy" in l.keys() else None,
            "alertes_vues": json.loads(l["alertes_vues"]) if "alertes_vues" in l.keys() and l["alertes_vues"] else [],
            "etiquette_imprimee_le": l["etiquette_imprimee_le"] if "etiquette_imprimee_le" in l.keys() else None,
            "proforma_imprimee_le": l["proforma_imprimee_le"] if "proforma_imprimee_le" in l.keys() else None,
            "alerte_etsy": l["alerte_etsy"] if "alerte_etsy" in l.keys() else None,
            "mention_etsy": json.loads(l["mention_etsy"]) if "mention_etsy" in l.keys() and l["mention_etsy"] else None,
            "mention_imprimee_le": l["mention_imprimee_le"] if "mention_imprimee_le" in l.keys() else None,
            "a_expedier": l["a_expedier"],
        }

    def commandes_a_expedier(self) -> list[dict]:
        with self._cx() as cx:
            lignes = cx.execute(
                "SELECT * FROM commandes WHERE a_expedier = 1 ORDER BY etsy_receipt_id"
            ).fetchall()
        return [self._ligne(l) for l in lignes]

    def commande(self, rid: int) -> dict | None:
        with self._cx() as cx:
            l = cx.execute("SELECT * FROM commandes WHERE etsy_receipt_id=?", (rid,)).fetchone()
        return self._ligne(l) if l else None

    def maj(self, rid: int, **champs) -> None:
        if not champs:
            return
        for k, v in list(champs.items()):
            if isinstance(v, (dict, list)):
                champs[k] = json.dumps(v, ensure_ascii=False)
        champs["maj_le"] = _maintenant()
        sets = ", ".join(f"{k}=?" for k in champs)
        with self._cx() as cx:
            cx.execute(f"UPDATE commandes SET {sets} WHERE etsy_receipt_id=?", (*champs.values(), rid))

    def dernier_journal(self, n: int = 30) -> list[dict]:
        with self._cx() as cx:
            return [
                dict(r)
                for r in cx.execute("SELECT * FROM journal ORDER BY id DESC LIMIT ?", (n,))
            ]
