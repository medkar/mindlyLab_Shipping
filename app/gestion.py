"""Gestion de la boutique au-dela de l'expedition : accueil « Aujourd'hui », historique et
recherche des commandes, annulation, messagerie, reponses types, produits.

Ce que l'API Etsy ne sait pas faire (messagerie, annulation) passe par Claude dans Chrome :
l'app ecrit un fichier de consignes dans exports/, ouvre une fenetre Claude, et Claude depose
son resultat dans messages/a-importer/. Rien ne part vers un acheteur sans un clic de Mehdi.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, quote

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from . import analyse, facture_pro, lots, regles
from .base import GENERATION, fausse

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,            -- identifiant de la conversation sur Etsy
    url TEXT, acheteur TEXT, receipt_id INTEGER,
    langue TEXT, sujet TEXT, urgence TEXT, type_id INTEGER,
    proposition TEXT, proposition_fr TEXT, erreur_analyse TEXT,
    statut TEXT NOT NULL DEFAULT 'a_repondre',   -- a_repondre, envoi, repondu, sans_suite, archive
    dernier_le TEXT, maj_le TEXT
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conv_id TEXT NOT NULL, sens TEXT NOT NULL,   -- recu ou envoye
    texte TEXT NOT NULL, traduction_fr TEXT, quand TEXT, pieces TEXT,
    cle TEXT UNIQUE
);
CREATE TABLE IF NOT EXISTS reponses_types (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nom TEXT NOT NULL, quand TEXT NOT NULL, texte_fr TEXT NOT NULL,
    fidelite TEXT NOT NULL DEFAULT 'exact',      -- exact ou adapter
    actif INTEGER NOT NULL DEFAULT 1, utilisations INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS actions_chrome (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    genre TEXT NOT NULL,            -- releve, reponse, annulation
    cible TEXT, contenu TEXT, fichier TEXT,
    statut TEXT NOT NULL DEFAULT 'en_attente',   -- en_attente, fait, echec
    cree_le TEXT, fait_le TEXT, detail TEXT
);
CREATE TABLE IF NOT EXISTS factures_pro (
    numero TEXT PRIMARY KEY,        -- FP-AAAA-NNNN ou AV-AAAA-NNNN
    genre TEXT NOT NULL,            -- facture ou avoir
    receipt_id INTEGER, client TEXT, total REAL, devise TEXT,
    date_facture TEXT, fichier TEXT, donnees TEXT,
    origine TEXT,                   -- pour un avoir : la facture annulee
    annulee_par TEXT,               -- pour une facture : l'avoir qui l'annule
    cree_le TEXT
);
CREATE TABLE IF NOT EXISTS reglages (cle TEXT PRIMARY KEY, valeur TEXT);
"""

# Informations du vendeur imprimees sur les factures pro, modifiables dans la page Factures.
VENDEUR_DEFAUT = {"nom_commercial": "Mindly Lab", "nom_legal": "Mehdi Patrice KARIM EI", "adresse": "29 rue Viala\n69003 Lyon\nFrance",
                  "siret": "814 351 383 00033", "email": "mindlylab@gmail.com", "telephone": "+33 7 52 07 32 87",
                  "iban": "", "bic": ""}
PAYS_FRANCOPHONES = {"FR", "BE", "LU", "MC"}
MESSAGES_FACTURE = {
    "fr": "Bonjour,\n\nVous trouverez ci-joint la facture n° {numero} correspondant à votre commande n° {commande}.\n\nBelle journée,\nPatrice, Mindly Lab",
    "en": "Hello,\n\nPlease find attached invoice no. {numero} for your order no. {commande}.\n\nBest regards,\nPatrice, Mindly Lab",
}
LIBELLES_FACTURE = {"fr": {"port": "Frais de port", "suivi": "Suivi", "remise": "Remise", "cadeau": "Emballage cadeau"},
                    "en": {"port": "Shipping", "suivi": "Tracking", "remise": "Discount", "cadeau": "Gift wrapping"}}

# Types de depart : Mehdi les modifie ou les archive dans « Reponses types ».
TYPES_DEPART = [
    ("Papier cadeau", "L'acheteur demande un emballage cadeau, un papier cadeau ou un mot à glisser dans le colis.",
     "Bonjour [prénom], merci pour votre message ! Malheureusement je ne propose pas de papier cadeau. "
     "Le cube est toutefois livré dans une jolie boîte, qui se prête bien à un cadeau. Bien cordialement, Patrice", "exact"),
    ("Où est mon colis", "L'acheteur demande où en est son colis ou dit que le suivi ne bouge pas.",
     "Bonjour [prénom], merci pour votre message. Votre colis a été remis à La Poste le [date d'envoi], "
     "numéro de suivi [n° de suivi] : [lien de suivi]. Le suivi peut rester quelques jours sans mouvement "
     "pendant le transport international. N'hésitez pas à me réécrire s'il ne bouge toujours pas d'ici quelques jours. "
     "Bien cordialement, Patrice", "adapter"),
    ("Remerciement", "L'acheteur remercie, dit qu'il a bien reçu sa commande ou qu'il en est content.",
     "Bonjour [prénom], merci beaucoup pour votre message, il me fait très plaisir ! "
     "Si vous avez un instant, un avis sur Etsy m'aiderait beaucoup. Bien cordialement, Patrice", "exact"),
]


def prompt_depuis_texte(texte: str, fidelite: str) -> str:
    """Ancien texte modele d'un type (avant les prompts, 8 decembre) transforme en consigne equivalente."""
    if fidelite == "adapter":
        return f"Inspire-toi de ce texte et adapte-le au message du client : « {texte} »"
    return f"Reprends ce texte mot pour mot, traduit dans la langue du client : « {texte} »"


TYPES_DEPART = [(nom, quand, prompt_depuis_texte(texte, fid), fid) for nom, quand, texte, fid in TYPES_DEPART]

# Message propose a l'acheteur lors d'une annulation : le texte par defaut d'Etsy, par langue.
MESSAGES_ANNULATION = {
    "fr": "Bonjour ! Je vous confirme que votre commande a bien été annulée. Vous recevrez un email d'Etsy contenant davantage d'informations. Cependant, si vous avez besoin de quoi que ce soit d'ici là, n'hésitez pas à me contacter.",
    "en": "Hello! I confirm that your order has been cancelled. You will receive an email from Etsy with more information. If you need anything in the meantime, feel free to contact me.",
    "de": "Hallo! Ich bestätige, dass Ihre Bestellung storniert wurde. Sie erhalten eine E-Mail von Etsy mit weiteren Informationen. Wenn Sie in der Zwischenzeit etwas benötigen, schreiben Sie mir gerne.",
    "it": "Buongiorno! Le confermo che il suo ordine è stato annullato. Riceverà un'email da Etsy con maggiori informazioni. Se nel frattempo ha bisogno di qualcosa, non esiti a contattarmi.",
    "es": "¡Hola! Le confirmo que su pedido ha sido cancelado. Recibirá un correo de Etsy con más información. Si necesita cualquier cosa mientras tanto, no dude en escribirme.",
    "nl": "Hallo! Ik bevestig dat uw bestelling is geannuleerd. U ontvangt een e-mail van Etsy met meer informatie. Als u in de tussentijd iets nodig heeft, neem dan gerust contact met mij op.",
}
# Commandes americaines (choix de Mehdi, 10 decembre) : son message habituel, explication comprise,
# pour eviter qu'on lui redemande un autre transporteur. Motif choisi d'avance.
MESSAGE_ANNULATION_US = """Hello,

Thank you for your order. Unfortunately, I cannot ship to the US at the moment, so I have to cancel it.

My cubes are considered toys by customs, even though they are clearly not meant for kids. The recent changes in US customs regulations have made it much harder to import toys to the US, so most carriers, including mine, no longer accept them. The few that still do would also require me to have my cubes certified by an independent company. I run a very small shop as a side business, so that would cost too much and take too much time.

Etsy doesn't let me close a single destination, which is why you were able to place the order. You will receive a full refund from Etsy.

Sorry for the inconvenience.

Sincerely,
Patrice"""
MESSAGE_ANNULATION_US_FR = ("Bonjour, merci pour votre commande. Malheureusement, je ne peux pas expédier aux États-Unis pour le moment, "
                            "je dois donc l'annuler. Mes cubes sont considérés comme des jouets par la douane, même s'ils ne sont "
                            "clairement pas destinés aux enfants. Les récents changements de la réglementation douanière américaine ont "
                            "rendu l'importation de jouets beaucoup plus difficile : la plupart des transporteurs, dont le mien, ne les "
                            "acceptent plus. Les rares qui les acceptent encore m'obligeraient aussi à faire certifier mes cubes par un "
                            "organisme indépendant. Je tiens une toute petite boutique en activité secondaire : ce serait trop cher et "
                            "trop long. Etsy ne me permet pas de fermer une seule destination, c'est pourquoi vous avez pu commander. "
                            "Vous serez intégralement remboursé par Etsy. Désolé pour le désagrément. Cordialement, Patrice")
MOTIF_ANNULATION_US = "Le vendeur ne peut compléter la transaction"
LANGUE_PAYS = {"FR": "fr", "BE": "fr", "LU": "fr", "MC": "fr", "DE": "de", "AT": "de", "IT": "it", "ES": "es", "NL": "nl"}
NOMS_LANGUES = {"fr": "français", "en": "anglais", "de": "allemand", "it": "italien", "es": "espagnol", "nl": "néerlandais"}
# Langue d'un premier message a un client qui n'a jamais ecrit, d'apres son pays
LANGUE_PAYS = {"FR": "fr", "BE": "fr", "LU": "fr", "MC": "fr", "DE": "de", "AT": "de", "CH": "de", "IT": "it",
               "ES": "es", "NL": "nl"}
PIECE_MAX_OCTETS = 20 * 1024 * 1024   # limite d'Etsy pour une piece jointe
MOTIFS_ANNULATION = [
    "L'acheteur et le vendeur ont accepté d'annuler la transaction",
    "Le vendeur refuse la vente",
    "Le vendeur ne peut compléter la transaction",
    "Article égaré durant l'envoi",
    "Article retourné au vendeur, remboursement versé à l'acheteur",
]
DEPOT = "messages/a-importer"   # dossier ou Claude depose ses resultats, a la racine de l'outil

CONSIGNE_MESSAGE = """Tu aides un vendeur français (boutique Etsy Mindly Lab, cubes de type Rubik à thème scientifique, signature « Patrice ») à répondre à ses clients. Tu reçois une conversation, la commande liée si elle est connue, et la liste de ses réponses types.

Ce que tu fais :
1. Tu détectes la langue du dernier message du client.
2. Tu résumes sa demande en quelques mots, en français.
3. Tu regardes si une réponse type correspond, en comparant la demande à la description « quand » de chaque type. Si « type_impose » est donné, tu prends ce type sans discuter. Si aucun type ne correspond, tu rédiges une réponse libre, courte, polie et honnête, sans rien promettre que le vendeur n'a pas écrit (pas de délai, pas de geste commercial, pas de remboursement).
4. Tu écris la réponse dans la langue du client en suivant les consignes du vendeur, écrites en français :
   - « prompt » du type retenu : la consigne pour rédiger cette réponse. S'il demande de reprendre un texte mot pour mot, tu le traduis fidèlement sans rien ajouter.
   - « prompt_commun » : la consigne qui vaut pour toutes les réponses, réponses libres comprises.
   - « prompt_negatif » du type retenu et « prompt_negatif_commun » : ce que la réponse ne doit pas contenir ni faire. Ils priment sur tout le reste, y compris sur un texte à reprendre mot pour mot : tu retires ou reformules le passage concerné plutôt que d'enfreindre un interdit.
   Tu remplaces les champs entre crochets ([prénom], [n° de commande], [n° de suivi], [lien de suivi], [date d'envoi], [produit]) par les valeurs fournies. Si une valeur manque, tu reformules la phrase pour t'en passer, sans laisser de crochets.
5. Tu donnes la traduction française de ta réponse, et la traduction française de chaque message du client.
6. Tu dis si le dernier message du client appelle une réponse du vendeur (« appelle_reponse »). Règles :
   - Si c'est le client qui a ouvert la conversation et que le vendeur n'y a encore jamais répondu, c'est toujours true : un premier message reçoit toujours une réponse. Un message du client qui fait suite à un message du vendeur (annonce d'annulation, confirmation d'envoi, réponse précédente) n'est pas un premier message.
   - Dans tous les autres cas, c'est true seulement si le message contient une question, une demande, un problème, une réclamation ou attend une suite d'une manière ou d'une autre. C'est false pour un simple remerciement, un accusé de réception, un « d'accord », « pas de souci », « bonne journée », ou toute phrase qui clôt l'échange.
   - Dans le doute, true.
   Quand c'est false, « reponse » et « reponse_fr » peuvent rester vides.

Tu n'utilises aucun outil et tu ne poses aucune question. Termine par une ligne contenant uniquement RESULTAT_JSON, suivie d'un tableau JSON à un seul objet, sans bloc de code :
[{"langue": "code ISO à deux lettres", "sujet": "résumé court en français", "urgence": "normale ou haute", "type_id": identifiant du type retenu ou null, "reponse": "réponse dans la langue du client", "reponse_fr": "sa traduction française", "appelle_reponse": true ou false, "raison_classement": "pourquoi, en quelques mots, en français", "traductions": {"identifiant du message": "traduction française"}}]"""

CONSIGNE_TRADUCTION = """Traduis fidèlement ce texte d'un vendeur français vers la langue indiquée, pour l'envoyer à un client. Garde le ton, la mise en forme et la signature. N'ajoute rien. Tu n'utilises aucun outil. Termine par une ligne contenant uniquement RESULTAT_JSON, suivie d'un tableau JSON à un seul objet : [{"texte": "la traduction"}]"""


def _maintenant() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def _joli(iso: str | None) -> str:
    """« 08/12 à 13:40 » a partir d'une date ISO ; rend le texte tel quel s'il n'en est pas une."""
    if not iso:
        return ""
    try:
        return dt.datetime.fromisoformat(iso).strftime("%d/%m à %H:%M")
    except ValueError:
        return iso


def langue_pays(pays: str) -> str:
    return LANGUE_PAYS.get((pays or "").upper(), "en")


def remplir_champs(texte: str, valeurs: dict) -> str:
    """Remplace les champs entre crochets par leur valeur ; un champ sans valeur reste tel quel."""
    for cle, v in valeurs.items():
        if v:
            texte = texte.replace(f"[{cle}]", str(v))
    return texte


class Magasin:
    """Acces aux tables de gestion, dans la meme base SQLite que les commandes."""

    def __init__(self, base):
        self.base = base
        with base._cx() as cx:
            cx.executescript(SCHEMA)
            presentes = {r["name"] for r in cx.execute("PRAGMA table_info(conversations)")}
            for nom, typ in (("appelle_reponse", "INTEGER"), ("raison_classement", "TEXT"), ("piece", "TEXT")):
                if nom not in presentes:
                    cx.execute(f"ALTER TABLE conversations ADD COLUMN {nom} {typ}")
            if "a_eviter" not in {r["name"] for r in cx.execute("PRAGMA table_info(reponses_types)")}:
                # 8 decembre : chaque type a un prompt (colonne texte_fr) et un prompt negatif (a_eviter).
                # Les anciens textes modeles deviennent des prompts equivalents.
                cx.execute("ALTER TABLE reponses_types ADD COLUMN a_eviter TEXT")
                for r in cx.execute("SELECT id, texte_fr, fidelite FROM reponses_types").fetchall():
                    cx.execute("UPDATE reponses_types SET texte_fr=? WHERE id=?",
                               (prompt_depuis_texte(r["texte_fr"], r["fidelite"]), r["id"]))
            if "envoi" not in {r["name"] for r in cx.execute("PRAGMA table_info(factures_pro)")}:
                cx.execute("ALTER TABLE factures_pro ADD COLUMN envoi TEXT")  # en cours, envoyée le…, échec : …
            if not cx.execute("SELECT 1 FROM reponses_types LIMIT 1").fetchone():
                cx.executemany("INSERT INTO reponses_types (nom, quand, texte_fr, fidelite) VALUES (?,?,?,?)", TYPES_DEPART)

    def _tous(self, sql: str, args=()) -> list[dict]:
        with self.base._cx() as cx:
            return [dict(r) for r in cx.execute(sql, args)]

    def _un(self, sql: str, args=()) -> dict | None:
        l = self._tous(sql, args)
        return l[0] if l else None

    def _faire(self, sql: str, args=()) -> int:
        with self.base._cx() as cx:
            return cx.execute(sql, args).lastrowid

    # ----- commandes (historique) -----
    _cache_lignes: tuple = (None, None, [])   # (base, generation, lignes) : relire ~3 000 commandes coute

    def lignes_commandes(self) -> list[dict]:
        """Toutes les commandes de la base, fiche et reponse Etsy decodees. Gardees en memoire tant que
        rien n'a ete ecrit en base (compteur GENERATION) ; chaque appel recoit des copies des lignes."""
        base_, gen, lignes = Magasin._cache_lignes
        if base_ is not self.base.chemin or gen != GENERATION[0]:
            gen = GENERATION[0]
            lignes = []
            for r in self._tous("SELECT etsy_receipt_id, statut, fiche, brut, a_expedier, n_suivi, suivi_envoye_le, "
                                "n_facture, fichier_facture, cree_le FROM commandes ORDER BY etsy_receipt_id DESC"):
                r["fiche"], r["brut"] = json.loads(r["fiche"]), json.loads(r["brut"])
                lignes.append(r)
            Magasin._cache_lignes = (self.base.chemin, gen, lignes)
        return [dict(r) for r in lignes]

    def enregistrer_historique(self, fiches: list[tuple[dict, dict]]) -> int:
        """Ajoute les commandes passees inconnues et rafraichit la reponse Etsy des autres,
        sans toucher au drapeau « a expedier » ni au travail deja fait dessus."""
        m, ajoutees = _maintenant(), 0
        with self.base._cx() as cx:
            for fiche, brut in fiches:
                rid = fiche["etsy_receipt_id"]
                if cx.execute("SELECT 1 FROM commandes WHERE etsy_receipt_id=?", (rid,)).fetchone():
                    cx.execute("UPDATE commandes SET brut=?, maj_le=? WHERE etsy_receipt_id=?", (json.dumps(brut), m, rid))
                else:
                    ajoutees += 1
                    cx.execute("INSERT INTO commandes (etsy_receipt_id, statut, fiche, brut, a_expedier, cree_le, maj_le) "
                               "VALUES (?,?,?,?,0,?,?)", (rid, "historique", json.dumps(fiche), json.dumps(brut), m, m))
        return ajoutees

    def journal_de(self, rid: int) -> list[dict]:
        return self._tous("SELECT quand, action, detail FROM journal WHERE etsy_receipt_id=? ORDER BY id", (rid,))

    # ----- reponses types -----
    def types(self, actifs: bool = True) -> list[dict]:
        return self._tous("SELECT * FROM reponses_types" + (" WHERE actif=1" if actifs else "") + " ORDER BY actif DESC, nom")

    def type(self, tid) -> dict | None:
        return self._un("SELECT * FROM reponses_types WHERE id=?", (tid,))

    def enregistrer_type(self, tid, nom: str, quand: str, prompt: str, prompt_negatif: str = "") -> int:
        """Un type = une situation (quand), un prompt (colonne texte_fr), un prompt negatif (colonne a_eviter)."""
        negatif = prompt_negatif.strip() or None
        if tid:
            self._faire("UPDATE reponses_types SET nom=?, quand=?, texte_fr=?, a_eviter=?, actif=1 WHERE id=?",
                        (nom, quand, prompt, negatif, tid))
            return int(tid)
        return self._faire("INSERT INTO reponses_types (nom, quand, texte_fr, fidelite, a_eviter) VALUES (?,?,?,'adapter',?)",
                           (nom, quand, prompt, negatif))

    # Prompt et prompt negatif communs a toutes les reponses de l'IA, reponses libres comprises
    def consignes(self) -> dict:
        v = {r["cle"]: r["valeur"] or "" for r in self._tous(
            "SELECT cle, valeur FROM reglages WHERE cle IN ('messages_prompt', 'messages_a_eviter')")}
        return {"prompt": v.get("messages_prompt", ""), "prompt_negatif": v.get("messages_a_eviter", "")}

    def enregistrer_consignes(self, prompt: str, prompt_negatif: str) -> None:
        with self.base._cx() as cx:
            for cle, val in (("messages_prompt", prompt), ("messages_a_eviter", prompt_negatif)):
                cx.execute("INSERT INTO reglages (cle, valeur) VALUES (?,?) ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur",
                           (cle, val.strip()))

    # ----- conversations -----
    def conversations(self, filtre: str = "a_repondre", q: str = "") -> list[dict]:
        convs = self._tous("SELECT * FROM conversations ORDER BY dernier_le DESC")
        if filtre == "a_repondre":
            convs = [c for c in convs if c["statut"] in ("a_repondre", "envoi")]
        elif filtre == "archive":
            convs = [c for c in convs if c["statut"] == "archive"]
        else:
            convs = [c for c in convs if c["statut"] != "archive"]
        if q:
            ql = q.lower()
            gardees = []
            for c in convs:
                textes = " ".join(m["texte"] for m in self.messages(c["id"]))
                if ql in f"{c['acheteur']} {c['receipt_id'] or ''} {c['sujet'] or ''} {textes}".lower():
                    gardees.append(c)
            convs = gardees
        for c in convs:
            dernier = self._un("SELECT texte FROM messages WHERE conv_id=? ORDER BY id DESC LIMIT 1", (c["id"],))
            c["extrait"] = (dernier or {}).get("texte", "")[:90]
        return convs

    def conversation(self, cid: str) -> dict | None:
        return self._un("SELECT * FROM conversations WHERE id=?", (cid,))

    def messages(self, cid: str) -> list[dict]:
        ms = self._tous("SELECT * FROM messages WHERE conv_id=? ORDER BY id", (cid,))
        for m in ms:
            m["pieces"] = json.loads(m["pieces"]) if m["pieces"] else []
        return ms

    def maj_conversation(self, cid: str, **champs) -> None:
        champs["maj_le"] = _maintenant()
        self._faire(f"UPDATE conversations SET {', '.join(k + '=?' for k in champs)} WHERE id=?", (*champs.values(), cid))

    def nb_a_repondre(self) -> int:
        return self._un("SELECT COUNT(*) AS n FROM conversations WHERE statut IN ('a_repondre','envoi')")["n"]

    def importer_releve(self, donnees: dict) -> list[str]:
        """Enregistre les conversations relevees par Claude. Renvoie celles qui ont un nouveau
        message du client : elles repassent « a repondre » et seront analysees."""
        nouvelles = []
        for c in donnees.get("conversations") or []:
            cid = str(c.get("id") or "").strip()
            if not cid:
                continue
            recu = False
            with self.base._cx() as cx:
                if not cx.execute("SELECT 1 FROM conversations WHERE id=?", (cid,)).fetchone():
                    cx.execute("INSERT INTO conversations (id, url, acheteur, maj_le) VALUES (?,?,?,?)",
                               (cid, c.get("url") or "", c.get("acheteur") or "", _maintenant()))
                dernier_sens, dernier_quand = None, None
                for m in c.get("messages") or []:
                    texte = (m.get("texte") or "").strip()
                    sens = "envoye" if m.get("sens") == "envoye" else "recu"
                    if not texte:
                        continue
                    cle = hashlib.sha1(f"{cid}|{sens}|{texte}".encode("utf-8")).hexdigest()
                    avant = cx.total_changes
                    cx.execute("INSERT OR IGNORE INTO messages (conv_id, sens, texte, quand, pieces, cle) VALUES (?,?,?,?,?,?)",
                               (cid, sens, texte, m.get("quand") or "", json.dumps(m.get("pieces") or [], ensure_ascii=False), cle))
                    if cx.total_changes > avant and sens == "recu":
                        recu = True
                    dernier_sens, dernier_quand = sens, m.get("quand") or ""
                # Un message du client auquel le vendeur a deja repondu sur Etsy n'attend plus rien.
                recu = recu and dernier_sens == "recu"
                champs = {"dernier_le": _maintenant()}
                if c.get("acheteur"):
                    champs["acheteur"] = c["acheteur"]
                if c.get("url"):
                    champs["url"] = c["url"]
                numero = re.sub(r"\D", "", str(c.get("commande") or ""))
                if numero:
                    champs["receipt_id"] = int(numero)
                if recu:
                    champs.update(statut="a_repondre", proposition=None, proposition_fr=None, erreur_analyse=None,
                                  appelle_reponse=None, raison_classement=None)
                elif dernier_sens == "envoye":
                    champs["statut"] = "repondu"
                cx.execute(f"UPDATE conversations SET {', '.join(k + '=?' for k in champs)} WHERE id=?", (*champs.values(), cid))
            if recu:
                nouvelles.append(cid)
        return nouvelles

    # ----- actions confiees a Claude dans Chrome -----
    # ----- factures pro -----
    def vendeur(self) -> dict:
        v = dict(VENDEUR_DEFAUT)
        for r in self._tous("SELECT cle, valeur FROM reglages WHERE cle LIKE 'vendeur_%'"):
            v[r["cle"][8:]] = r["valeur"] or ""
        return v

    def enregistrer_vendeur(self, valeurs: dict) -> None:
        with self.base._cx() as cx:
            for cle in VENDEUR_DEFAUT:
                if cle in valeurs:
                    cx.execute("INSERT INTO reglages (cle, valeur) VALUES (?,?) ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur",
                               ("vendeur_" + cle, valeurs[cle].strip()))

    def factures(self) -> list[dict]:
        return self._tous("SELECT * FROM factures_pro ORDER BY cree_le DESC, numero DESC")

    # ----- reglage simple (cle -> texte) -----
    def reglage(self, cle: str, defaut: str = "") -> str:
        r = self._un("SELECT valeur FROM reglages WHERE cle=?", (cle,))
        return r["valeur"] if r and r["valeur"] is not None else defaut

    def regler(self, cle: str, valeur: str) -> None:
        self._faire("INSERT INTO reglages (cle, valeur) VALUES (?,?) ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur",
                    (cle, valeur))

    def facture(self, numero: str) -> dict | None:
        return self._un("SELECT * FROM factures_pro WHERE numero=?", (numero,))

    def facture_de(self, rid: int) -> dict | None:
        """La facture en vigueur d'une commande (non annulee par un avoir)."""
        return self._un("SELECT * FROM factures_pro WHERE receipt_id=? AND genre='facture' AND annulee_par IS NULL "
                        "ORDER BY cree_le DESC", (rid,))

    def enregistrer_facture(self, numero: str, genre: str, rid, d: dict, fichier: str, origine: str | None = None) -> None:
        c = d["client"]
        signe = -1 if genre == "avoir" else 1
        with self.base._cx() as cx:
            cx.execute("INSERT INTO factures_pro (numero, genre, receipt_id, client, total, devise, date_facture, fichier, "
                       "donnees, origine, cree_le) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                       (numero, genre, rid, c.get("societe") or c.get("contact") or "", signe * facture_pro.total(d["lignes"]),
                        d.get("devise") or "EUR", d["date"].isoformat(), fichier,
                        json.dumps(d, default=lambda x: x.isoformat(), ensure_ascii=False), origine, _maintenant()))
            if origine:
                cx.execute("UPDATE factures_pro SET annulee_par=? WHERE numero=?", (numero, origine))

    def creer_action(self, genre: str, cible: str, contenu: dict) -> int:
        return self._faire("INSERT INTO actions_chrome (genre, cible, contenu, cree_le) VALUES (?,?,?,?)",
                           (genre, cible, json.dumps(contenu, ensure_ascii=False), _maintenant()))

    def action(self, aid) -> dict | None:
        a = self._un("SELECT * FROM actions_chrome WHERE id=?", (aid,))
        if a:
            a["contenu"] = json.loads(a["contenu"] or "{}")
        return a

    def actions_en_attente(self) -> list[dict]:
        return self._tous("SELECT * FROM actions_chrome WHERE statut='en_attente' ORDER BY id")

    def terminer_action(self, aid, statut: str, detail: str = "") -> None:
        self._faire("UPDATE actions_chrome SET statut=?, fait_le=?, detail=? WHERE id=?", (statut, _maintenant(), detail, aid))


# ---------- commandes : etat et recherche ----------
def etat_commande(l: dict) -> str:
    brut = l["brut"]
    if str(brut.get("status") or "").lower() in ("canceled", "cancelled", "fully refunded"):
        return "annulee"
    if brut.get("is_shipped") or l.get("suivi_envoye_le"):
        return "expediee"
    if l.get("a_expedier"):
        return "a_expedier"
    return "autre"


LIBELLES_ETAT = {"a_expedier": "à expédier", "expediee": "expédiée", "annulee": "annulée", "autre": "à vérifier"}


def suivi_commande(l: dict) -> str:
    if l.get("n_suivi"):
        return l["n_suivi"]
    for s in l["brut"].get("shipments") or []:
        if s.get("tracking_code"):
            return s["tracking_code"]
    return ""


def resume_commande(l: dict) -> dict:
    f = l["fiche"]
    arts = f.get("articles") or []
    etat = etat_commande(l)
    echeance = None
    for t in l["brut"].get("transactions") or []:
        ts = t.get("expected_ship_date")
        if ts and (echeance is None or ts < echeance):
            echeance = ts
    return {
        "rid": l["etsy_receipt_id"], "date": f.get("date_commande", ""), "nom": f.get("etsy_nom", ""),
        "pays": f.get("pays_iso", ""), "ville": f.get("etsy_ville", ""),
        "articles": ", ".join(f"{a.get('quantite', 1)} × {a.get('intitule', '')}"[:60] for a in arts),
        "articles_liste": [f"{a.get('quantite', 1)} × {a.get('intitule', '')}"[:60] for a in arts],   # un produit par ligne a l'ecran
        "service": f.get("service", ""), "service_libelle": f.get("service_libelle", ""),
        "etat": etat, "etat_libelle": LIBELLES_ETAT[etat], "suivi": suivi_commande(l),
        "total": f.get("valeur_articles"), "port": f.get("frais_port"), "devise": f.get("devise", ""),
        "echeance": dt.date.fromtimestamp(echeance) if echeance else None,
        "acheteur_id": l["brut"].get("buyer_user_id"), "adresse": f.get("adresse_brute", ""),
        "message": f.get("message_acheteur", ""), "email": f.get("email", ""),
        "suivi_envoye_le": l.get("suivi_envoye_le"), "n_facture": l.get("n_facture"),
        "texte": " ".join(str(x) for x in (
            l["etsy_receipt_id"], f.get("etsy_nom", ""), f.get("adresse_brute", ""), f.get("email", ""),
            suivi_commande(l), f.get("date_commande", ""), f.get("pays_iso", ""),
            " ".join(f"{a.get('intitule', '')} {a.get('variantes', '')}" for a in arts))).lower(),
    }


def chercher(resumes: list[dict], q: str) -> list[dict]:
    """Tous les mots de la recherche doivent se trouver dans la commande."""
    mots = [m for m in re.split(r"\s+", (q or "").lower().strip()) if m]
    return [r for r in resumes if all(m in r["texte"] for m in mots)]


# ---------- IA ----------
def ia_json(invite: str, dossier: Path, modele: str = "opus") -> dict:
    """Appelle Claude Code en ligne de commande et renvoie le premier objet du tableau JSON."""
    import shutil
    import subprocess
    exe = shutil.which("claude")
    if not exe:
        raise analyse.ErreurAnalyse("Claude Code (commande « claude ») est introuvable sur cet ordinateur.")
    cmd = [exe, "-p", "--output-format", "json", "--disallowedTools", "*", "--no-session-persistence"]
    if modele:
        cmd += ["--model", modele]
    try:
        r = subprocess.run(cmd, input=invite.encode("utf-8"), capture_output=True, cwd=str(dossier), timeout=300)
    except subprocess.TimeoutExpired as e:
        raise analyse.ErreurAnalyse("Claude Code n'a pas répondu en 5 minutes.") from e
    sortie = r.stdout.decode("utf-8", errors="replace")
    try:
        enveloppe = json.loads(sortie)
    except json.JSONDecodeError:
        raise analyse.ErreurAnalyse(f"Claude Code a échoué : {(r.stderr.decode('utf-8', errors='replace') or sortie)[:300]}")
    if isinstance(enveloppe, list):
        enveloppe = next((m for m in reversed(enveloppe) if m.get("type") == "result"), {})
    if enveloppe.get("is_error") or "result" not in enveloppe:
        raise analyse.ErreurAnalyse(f"Claude Code a renvoyé une erreur : {str(enveloppe.get('result', enveloppe))[:300]}")
    rep = analyse._extraire_json(enveloppe["result"])
    if not rep or not isinstance(rep[0], dict):
        raise analyse.ErreurAnalyse("Réponse de l'IA vide.")
    return rep[0]


def invite_message(conv: dict, messages: list[dict], commande: dict | None, types: list[dict], type_impose=None,
                   consignes: dict | None = None) -> str:
    donnees = {
        "client": conv.get("acheteur") or "",
        "messages": [{"id": str(m["id"]), "de": "client" if m["sens"] == "recu" else "vendeur",
                      "quand": m["quand"], "texte": m["texte"]} for m in messages],
        "commande": commande,
        "reponses_types": [{"id": t["id"], "nom": t["nom"], "quand": t["quand"], "prompt": t["texte_fr"],
                            **({"prompt_negatif": t["a_eviter"]} if t.get("a_eviter") else {})}
                           for t in types],
    }
    for cle in ("prompt", "prompt_negatif"):
        if ((consignes or {}).get(cle) or "").strip():
            donnees[cle + "_commun"] = consignes[cle].strip()
    if type_impose:
        donnees["type_impose"] = int(type_impose)
    return CONSIGNE_MESSAGE + "\n\nDonnées :\n" + json.dumps(donnees, ensure_ascii=False, indent=1)


# ---------- installation des pages ----------
def installer(M) -> None:
    """Branche les pages de gestion sur l'application. M est le module principal."""
    app, E, gabarits = M.app, M.E, M.gabarits
    racine = M.ICI.parent
    etat = {"magasin": None, "historique_en_cours": False, "historique_le": None, "analyses": set(),
            "avis": None, "avis_le": 0.0, "produits": None, "produits_le": 0.0}
    gabarits.env.filters["joli"] = _joli
    gabarits.env.globals["noms_langues"] = NOMS_LANGUES

    def mg() -> Magasin:
        if etat["magasin"] is None or etat["magasin"].base is not E.base:
            etat["magasin"] = Magasin(E.base)
        return etat["magasin"]

    def pret() -> bool:
        return bool(E.base and E.etsy and E.etsy.est_connecte())

    def compteurs() -> dict:
        if not E.base:
            return {"commandes": 0, "a_annuler": 0, "messages": 0}
        try:
            importer_depot()  # ce que Claude a depose depuis le dernier affichage
        except Exception:  # noqa: BLE001
            pass
        nb_annuler = len(commandes_a_annuler())
        return {"commandes": len(E.base.commandes_a_expedier()) - nb_annuler, "a_annuler": nb_annuler,
                "messages": mg().nb_a_repondre()}

    def commandes_a_annuler() -> list[dict]:
        """Commandes americaines : onglet « A annuler » (choix de Mehdi, 10 decembre)."""
        return [f for f in (M.vue.effective(c) for c in E.base.commandes_a_expedier())
                if M.etapes.etape(f) == "annuler"]

    M.commandes_a_annuler = commandes_a_annuler

    M.compteurs_menu = compteurs
    gabarits.env.globals["compteurs_menu"] = compteurs

    def page(request: Request, gabarit: str, entree_menu: str, **ctx) -> HTMLResponse:
        importer_depot()
        base = {"message": E.message, "erreur": E.erreur, "derniere_recup": E.derniere_recup, "menu": entree_menu,
                "version": E.version, "travail_en_cours": bool(etat["analyses"]) or etat["historique_en_cours"],
                "signature": M.signature()}
        base.update(ctx)
        if request.query_params.get("partiel") != "1":   # la version partielle (mise a jour en direct) ne consomme rien
            E.message = E.erreur = None
        return gabarits.TemplateResponse(request, gabarit, base)

    M.page_cadre, M.mg, M.pret = page, mg, pret   # pour app/produits.py

    @app.get("/menu", response_class=HTMLResponse)
    def menu_seul(request: Request, entree: str = ""):
        """Menu seul, avec ses compteurs : les pages qui ne se mettent pas a jour en entier le remplacent en direct."""
        return gabarits.TemplateResponse(request, "_menu.html", {"menu": entree})

    async def formulaire(request: Request) -> dict:
        brut = (await request.body()).decode("utf-8")
        return {k: v[-1] for k, v in parse_qs(brut, keep_blank_values=True).items()}

    def retour(chemin: str) -> RedirectResponse:
        return RedirectResponse(chemin, status_code=303)

    def lancer_claude(consigne: str, outils: str = ""):
        """Ouvre une fenetre Claude Code reliee a Chrome avec une consigne en ASCII simple.
        outils : outils permis sans demander a Mehdi (« --allowedTools »).
        Renvoie le processus (pour fermer la fenetre une fois le resultat importe)."""
        exe = lots.shutil.which("claude")
        if not exe:
            raise RuntimeError("Claude Code (commande « claude ») est introuvable sur cet ordinateur.")
        options = {"creationflags": lots.subprocess.CREATE_NEW_CONSOLE} if lots.sys.platform == "win32" else {}
        # La consigne avant les options : --allowedTools prend une liste et avalerait ce qui suit.
        return lots.subprocess.Popen([exe, consigne, "--chrome"] + (["--allowedTools", outils] if outils else []),
                                     cwd=str(racine), **options)

    # Fenetres Claude ouvertes par cet outil, par action. Claude est lance en mode conversation : sa
    # fenetre reste ouverte une fois le travail fini. Pour ces genres, elle est fermee quelques secondes
    # apres l'import du resultat. Annulation : laissee ouverte, au cas ou Claude pose une question.
    # Lots La Poste (lances par lots.py) : fermes par main.fermer_fenetres_lots une fois les etiquettes recues. Une fenetre ouverte avant un redemarrage de l'outil n'est plus connue.
    FERMER_APRES_RESULTAT = ("releve", "emails", "reponse", "annulations")
    DELAI_FERMETURE = 5
    fenetres: dict[int, object] = {}

    def fermer_fenetre(aid: int, genre: str) -> None:
        proc = fenetres.pop(aid, None)
        if proc is None or genre not in FERMER_APRES_RESULTAT or not hasattr(proc, "poll"):
            return

        def fermer() -> None:
            time.sleep(DELAI_FERMETURE)
            if proc.poll() is not None:
                return   # deja fermee a la main
            try:
                if lots.sys.platform == "win32":   # la fenetre entiere : cmd, claude et sa console
                    lots.subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True,
                                        creationflags=lots.subprocess.CREATE_NO_WINDOW)
                else:
                    proc.terminate()
            except Exception:  # noqa: BLE001
                pass

        threading.Thread(target=fermer, daemon=True).start()

    M.fenetres_claude = fenetres

    def confier(genre: str, cible: str, contenu: dict, consigne: str, outils: str = "") -> int | None:
        """Ecrit le fichier de consignes d'une action et ouvre Claude dessus."""
        m = mg()
        aid = m.creer_action(genre, cible, contenu)
        nom = f"{genre}-{aid}.json"
        M.DOSSIER_EXPORTS.mkdir(parents=True, exist_ok=True)
        (racine / DEPOT).mkdir(parents=True, exist_ok=True)
        contenu = dict(contenu, action=genre, action_id=aid, procedure=lots.PROCEDURE,
                       deposer_le_resultat_dans=f"{DEPOT}/{genre}-{aid}.json")
        (M.DOSSIER_EXPORTS / nom).write_text(json.dumps(contenu, ensure_ascii=False, indent=2), encoding="utf-8")
        m._faire("UPDATE actions_chrome SET fichier=? WHERE id=?", (nom, aid))
        try:
            proc = lancer_claude(f"Lis le fichier consignes-claude.md et suis-le a la lettre. {consigne} "
                                 f"Fichier de consignes : exports/{nom}.", outils)
            if proc is not None:
                fenetres[aid] = proc
        except Exception as e:  # noqa: BLE001
            m.terminer_action(aid, "echec", str(e))
            E.erreur = f"Impossible de lancer Claude : {e}"
            return None
        return aid

    # ----- e-mails des acheteurs, lus par Claude sur Etsy (l'API ne les donne pas) -----
    ATTENTE_MAX = dt.timedelta(hours=2)

    def en_cours(*genres: str) -> bool:
        """Une fenetre Claude de ce genre tourne-t-elle encore ? Sans resultat au bout de 2 h,
        elle est consideree comme abandonnee et ne bloque plus une nouvelle releve."""
        limite = dt.datetime.now() - ATTENTE_MAX
        for a in mg().actions_en_attente():
            if a["genre"] in genres:
                try:
                    if dt.datetime.fromisoformat(a["cree_le"]) >= limite:
                        return True
                except (TypeError, ValueError):
                    return True
        return False

    def emails_manquants() -> list[dict]:
        """Commandes dont la page Etsy est a lire : e-mail de l'acheteur absent, ou mention de la
        boite pas encore relevee (pays ou Etsy l'affiche sur la commande, montant compris)."""
        manquants = []
        for c in E.base.commandes_a_expedier():
            f = M.vue.effective(c)
            if c["statut"] == "ignorée" or f.get("service") == "non_traite" or fausse(c["etsy_receipt_id"]):
                continue
            # meme regle que l'alerte de vue.effective ; en plus, telephone jamais cherche
            # (sans alerte : le telephone n'est pas obligatoire)
            telephone_a_lire = c.get("telephone_etsy") is None and not f.get("telephone")
            if not f.get("page_etsy_a_lire") and not telephone_a_lire:
                continue
            manquants.append({"commande": c["etsy_receipt_id"],
                              "page": lots.URL_COMMANDE_ETSY.format(c["etsy_receipt_id"])})
        return manquants

    def relever_emails() -> None:
        """Apres une lecture des commandes : une fenetre Claude lit sur Etsy l'e-mail des
        commandes a expedier qui n'en ont pas. Une seule releve a la fois."""
        if not E.base or en_cours("emails", "releve"):
            return
        manquants = emails_manquants()
        if manquants:
            if confier("emails", "", {"commandes": manquants},
                       "Releve les e-mails des acheteurs sur Etsy, sans rien modifier ni envoyer."):
                E.base.journal("emails", f"Relève des e-mails confiée à Claude : {len(manquants)} commande(s)")

    def contenu_releve() -> dict:
        return {"boite": "https://www.etsy.com/messages?ref=seller-platform-mcnav",
                "a_relever": "les conversations non lues, plus les 15 plus récentes",
                "deja_connues": [c["id"] for c in mg().conversations("toutes")][:200]}

    def relever_messages() -> bool:
        """Bouton « Actualiser » : une seule fenetre Claude releve la messagerie Etsy, puis les
        e-mails des acheteurs manquants (meme resultat, voir consignes-claude.md)."""
        if not E.base or en_cours("releve"):
            return False
        contenu = contenu_releve()
        if not en_cours("emails"):
            manquants = emails_manquants()
            if manquants:
                contenu["commandes"] = manquants
        consigne = ("Releve la messagerie Etsy" + (", puis les e-mails des acheteurs listes dans commandes" if "commandes" in contenu else "")
                    + ", sans rien envoyer ni modifier.")
        if confier("releve", "", contenu, consigne):
            E.base.journal("messages", "Relève des messages confiée à Claude" +
                           (f", avec les e-mails de {len(contenu['commandes'])} commande(s)" if "commandes" in contenu else ""))
            return True
        return False

    M.relever_emails = relever_emails
    M.relever_messages = relever_messages

    # ----- Coliship UE : etiquettes qui ne sortent pas, diagnostic et relance par Claude -----
    # Choix de Mehdi (10 decembre) : Claude diagnostique ET relance le Module Coliship, demande a
    # Mehdi si les etiquettes sont sorties, puis le dit a l'outil, qui fait passer les commandes en
    # « Suivi a envoyer ». Fenetre visible, laissee ouverte.
    OUTILS_DIAGNOSTIC = "Bash PowerShell Read Write Glob Grep"

    M.diagnostic_coliship_en_cours = lambda: en_cours("coliship")

    @app.post("/coliship/diagnostic")
    def diagnostic_coliship():
        if en_cours("coliship"):
            E.message = "Claude diagnostique déjà Coliship dans sa fenêtre."
            return retour(M.URL_COMMANDES)
        fiches = [M.vue.effective(c) for c in E.base.commandes_a_expedier()]
        retard = M.coliship_en_retard(fiches)
        if not retard:
            E.message = "Aucune étiquette Coliship en retard."
            return retour(M.URL_COMMANDES)
        appdata = Path(os.environ.get("APPDATA", ""))
        contenu = {
            "commandes": [{"commande": f["etsy_receipt_id"], "fichier_depose": f.get("fichier_export"),
                           "depose_le": f.get("exporte_le"), "n_suivi_connu": f.get("n_suivi") or "",
                           "constat_de_l_outil": M.cause_coliship(f, M.etiquettes.module_coliship_ouvert())}
                          for f in retard],
            "dossier_surveille": str(M.DOSSIER_COLISHIP_SURVEILLE),
            "dossier_suivi": str(M.DOSSIER_COLISHIP_SUIVI),
            "module": str(M.etiquettes.module_coliship() or ""),
            "print_json": [str(x) for x in M.etiquettes.fichiers_print()],
            "journaux_du_module": str(appdata / "coliship"),
            "imprimante_etiquettes": E.cfg.imprimante_etiquettes,
        }
        if confier("coliship", "", contenu, "Diagnostique et relance le Module Coliship : des etiquettes ne sont pas sorties.",
                   OUTILS_DIAGNOSTIC):
            E.base.journal("etiquette", f"Diagnostic Coliship confié à Claude : {len(retard)} commande(s)")
            E.message = "Fenêtre Claude ouverte : il cherche pourquoi les étiquettes ne sortent pas, relance le Module Coliship, puis te demande si elles sont sorties."
        return retour(M.URL_COMMANDES)

    def importer_diagnostic(a: dict, donnees: dict) -> None:
        """Resultat du diagnostic : si Mehdi a confirme que les etiquettes sont sorties, elles sont
        notees imprimees, avec les numeros de colis que Claude a retrouves."""
        if not donnees.get("imprime"):
            E.base.journal("etiquette", "Diagnostic Coliship : étiquettes toujours pas sorties. " + str(donnees.get("detail") or ""))
            return
        numeros = {}
        for x in donnees.get("colis") or []:
            try:
                numeros[int(str(x.get("commande", "")).strip())] = str(x.get("numero") or "").strip().upper()
            except ValueError:
                continue
        maintenant = _maintenant()
        for x in a["contenu"].get("commandes") or []:
            rid = int(x["commande"])
            c = E.base.commande(rid)
            if not c or c.get("suivi_envoye_le"):
                continue
            champs = {"etiquette_imprimee_le": c.get("etiquette_imprimee_le") or maintenant}
            n = numeros.get(rid, "")
            if n and M.etiquettes.MOTIF_COLIS.match(n) and not c.get("n_suivi"):
                champs["n_suivi"] = n
            E.base.maj(rid, **champs)
            E.base.journal("etiquette", "Étiquette Coliship sortie après diagnostic et relance par Claude (confirmé par Mehdi)"
                           + (f", colis {champs['n_suivi']}" if champs.get("n_suivi") else ""), rid)
        M.relever_suivi()

    def messages_commande(rid) -> list[dict]:
        """Conversations reliees a une commande, avec leurs messages (fiches en surimpression)."""
        try:
            m = mg()
            convs = m._tous("SELECT * FROM conversations WHERE receipt_id=? ORDER BY dernier_le", (int(rid),))
            for c in convs:
                c["messages"] = m.messages(c["id"])
            return [c for c in convs if c["messages"]]
        except Exception:  # noqa: BLE001  l'affichage de la fiche ne doit pas tomber pour ca
            return []

    def resume_messages(rid) -> dict:
        """Pour l'onglet et le bandeau de la fiche : nombre de messages echanges, dernier message s'il vient du client."""
        tous = [x for c in messages_commande(rid) for x in c["messages"]]
        dernier = tous[-1] if tous else None
        return {"nb": len(tous), "attend": dernier if dernier and dernier["sens"] == "recu" else None}

    M.gabarits.env.globals["messages_commande"] = messages_commande
    M.gabarits.env.globals["resume_messages"] = resume_messages
    M.gabarits.env.globals["fausse"] = fausse

    def importer_emails(donnees: dict) -> None:
        trouves = 0
        for e in donnees.get("emails") or []:
            try:
                rid = int(str(e.get("commande", "")).strip())
            except ValueError:
                continue
            email = str(e.get("email") or "").strip()
            if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                email = ""
            c = E.base.commande(rid)
            if not c:
                continue
            tel = " ".join(str(e.get("telephone") or "").split())
            if re.fullmatch(r"\+?[\d\s().\-/]{6,30}", tel) and len(re.sub(r"\D", "", tel)) >= 6:
                if tel != c.get("telephone_etsy"):
                    E.base.maj(rid, telephone_etsy=tel)
                    E.base.journal("emails", "Téléphone de l'acheteur lu sur Etsy", rid)
            elif c.get("telephone_etsy") is None:
                E.base.maj(rid, telephone_etsy="")   # page lue, pas de telephone : ne plus le chercher
            if isinstance(e.get("mention_colis"), list):   # message d'Etsy « a indiquer sur votre colis »
                lignes = [" ".join(str(x).split()) for x in e["mention_colis"] if str(x).strip()]
                E.base.maj(rid, mention_etsy=lignes)
                E.base.journal("emails", ("Mention pour la boîte lue sur Etsy : " + " · ".join(lignes)) if lignes
                               else "Aucune mention pour la boîte sur la commande Etsy", rid)
            if not email and c.get("email_etsy") not in (None, "", M.vue.EMAIL_INTROUVABLE):
                continue   # page relue pour la mention : l'e-mail deja connu reste
            E.base.maj(rid, email_etsy=email or M.vue.EMAIL_INTROUVABLE)
            if email:
                trouves += 1
                E.base.journal("emails", "E-mail de l'acheteur lu sur Etsy", rid)
            else:
                E.base.journal("emails", "E-mail de l'acheteur introuvable sur Etsy", rid)
        E.base.journal("emails", f"Relève des e-mails : {trouves} trouvé(s)")

    # ----- depot des resultats de Claude -----
    verrou_depot = threading.Lock()

    def importer_depot() -> None:
        with verrou_depot:   # pages et fil de surveillance : un fichier n'est importe qu'une fois
            _importer_depot()

    def _importer_depot() -> None:
        dossier = racine / DEPOT
        if not E.base or not dossier.is_dir():
            return
        m = mg()
        for fichier in sorted(dossier.glob("*.json")):
            try:
                donnees = json.loads(fichier.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue  # fichier encore en cours d'ecriture : il sera repris au passage suivant
            traiter_resultat(m, donnees)
            try:
                aid = int(donnees.get("action_id"))
                action = m._un("SELECT genre, statut FROM actions_chrome WHERE id=?", (aid,))
                if action and action["statut"] != "en_attente":   # lot d'annulations : seulement une fois fini
                    fermer_fenetre(aid, action["genre"])
            except (TypeError, ValueError):
                pass
            faits = dossier / "faits"
            faits.mkdir(exist_ok=True)
            fichier.replace(faits / f"{dt.datetime.now().strftime('%Y%m%d-%H%M%S')}-{fichier.name}")
            E.version += 1

    M.importer_depot = importer_depot   # aussi appele chaque seconde par le fil de surveillance

    def traiter_resultat(m: Magasin, donnees: dict) -> None:
        aid = donnees.get("action_id")
        a = m.action(aid) if aid else None
        if donnees.get("conversations") is not None:
            nouvelles = m.importer_releve(donnees)
            E.base.journal("messages", f"Relève : {len(donnees['conversations'])} conversation(s), {len(nouvelles)} à traiter")
            for cid in nouvelles:
                lancer_analyse_message(cid)
        if donnees.get("emails") is not None:
            importer_emails(donnees)
        if not a:
            return
        reussi = str(donnees.get("resultat") or "fait").lower() not in ("echec", "échec", "erreur")
        detail = str(donnees.get("detail") or "")
        if a["genre"] == "annulations":   # plusieurs commandes dans une seule fenetre : un resultat par commande
            importer_annulations(m, a, donnees, reussi, detail)
            return
        m.terminer_action(aid, "fait" if reussi else "echec", detail)
        n_facture = a["contenu"].get("facture") if a["genre"] == "reponse" else None
        if n_facture:
            m._faire("UPDATE factures_pro SET envoi=? WHERE numero=?",
                     (f"envoyée le {_joli(_maintenant())}" if reussi else f"échec : {detail or 'raison inconnue'}", n_facture))
            if a["contenu"].get("commande"):
                E.base.journal("facture", (f"Facture {n_facture} envoyée au client par la messagerie Etsy." if reussi
                                           else f"Facture {n_facture} non envoyée : {detail or 'raison inconnue'}"), int(a["contenu"]["commande"]))
            if not reussi:
                E.erreur = f"La facture {n_facture} n'a pas été envoyée : {detail or 'raison inconnue'}"
        if a["genre"] == "reponse":
            cid = a["cible"]
            if reussi:
                texte = a["contenu"].get("texte", "")
                cle = hashlib.sha1(f"{cid}|envoye|{texte}".encode("utf-8")).hexdigest()
                m._faire("INSERT OR IGNORE INTO messages (conv_id, sens, texte, traduction_fr, quand, cle) VALUES (?,?,?,?,?,?)",
                         (cid, "envoye", texte, a["contenu"].get("texte_fr") or None, _joli(_maintenant()), cle))
                m.maj_conversation(cid, statut="repondu", proposition=None, proposition_fr=None, piece=None)
                if a["contenu"].get("type_id"):
                    m._faire("UPDATE reponses_types SET utilisations = utilisations + 1 WHERE id=?", (a["contenu"]["type_id"],))
            else:
                m.maj_conversation(cid, statut="a_repondre", erreur_analyse=f"Envoi non fait : {detail or 'raison inconnue'}")
        elif a["genre"] == "coliship":
            importer_diagnostic(a, donnees)
        elif a["genre"] == "annulation":
            resultat_annulation(int(a["cible"]), reussi, detail)

    # ----- analyse des messages -----
    def contexte_commande(rid) -> dict | None:
        c = E.base.commande(int(rid)) if rid else None
        if not c:
            return None
        f = M.vue.effective(c)
        suivi = f.get("n_suivi") or ""
        return {"numero": f["etsy_receipt_id"], "date": f.get("date_commande"), "pays": f.get("pays_iso"),
                "prenom": (f.get("prenom") if f.get("prenom") != M.vue.PRENOM_INCONNU else "") or (f.get("etsy_nom") or "").split(" ")[0],
                "produit": ", ".join(a.get("intitule", "") for a in f.get("articles") or []),
                "service": f.get("service_libelle"), "numero_suivi": suivi,
                "lien_suivi": f"https://www.laposte.fr/outils/suivre-vos-envois?code={quote(suivi)}" if suivi else "",
                "date_envoi": _joli(f.get("suivi_envoye_le")) or "", "expediee": bool(f.get("suivi_envoye_le"))}

    def rattacher_commande(m: Magasin, conv: dict) -> None:
        """Relie la conversation a une commande par le nom de l'acheteur, si une seule correspond."""
        if conv.get("receipt_id") or not conv.get("acheteur"):
            return
        nom = conv["acheteur"].lower().strip()
        trouvees = [l["etsy_receipt_id"] for l in m.lignes_commandes()
                    if nom and nom == (l["fiche"].get("etsy_nom") or "").lower().strip()]
        if trouvees:
            m.maj_conversation(conv["id"], receipt_id=max(trouvees))

    verrou_ia = threading.Semaphore(3)  # pas plus de trois analyses en meme temps

    def analyser_message(cid: str, type_impose=None, classer: bool = True) -> None:
        m = mg()
        verrou_ia.acquire()
        try:
            conv = m.conversation(cid)
            rattacher_commande(m, conv)
            conv = m.conversation(cid)
            messages = m.messages(cid)[-12:]
            rep = ia_json(invite_message(conv, messages, contexte_commande(conv.get("receipt_id")), m.types(), type_impose, m.consignes()),
                          E.cfg.dossier, E.cfg.modele_ia)
            for mid, trad in (rep.get("traductions") or {}).items():
                if str(mid).isdigit() and trad:
                    m._faire("UPDATE messages SET traduction_fr=? WHERE id=? AND conv_id=?", (trad, int(mid), cid))
            tid = rep.get("type_id")
            m.maj_conversation(cid, langue=(rep.get("langue") or "")[:5].lower(), sujet=rep.get("sujet") or "",
                               urgence=rep.get("urgence") or "normale",
                               type_id=int(tid) if str(tid or "").isdigit() and m.type(tid) else None,
                               proposition=rep.get("reponse") or "", proposition_fr=rep.get("reponse_fr") or "",
                               erreur_analyse=None, appelle_reponse=0 if rep.get("appelle_reponse") is False else 1,
                               raison_classement=str(rep.get("raison_classement") or "")[:200])
            # Tri automatique : un message qui n'appelle pas de reponse quitte « Sans reponse ».
            # Une proposition demandee a la main ne deplace jamais la conversation.
            if classer and rep.get("appelle_reponse") is False and m.conversation(cid)["statut"] == "a_repondre":
                m.maj_conversation(cid, statut="sans_suite")
        except Exception as e:  # noqa: BLE001
            m.maj_conversation(cid, erreur_analyse=str(e)[:300])
        finally:
            verrou_ia.release()
            etat["analyses"].discard(cid)
            E.version += 1

    def lancer_analyse_message(cid: str, type_impose=None, classer: bool = True) -> None:
        if cid in etat["analyses"]:
            return
        etat["analyses"].add(cid)
        threading.Thread(target=analyser_message, args=(cid, type_impose, classer), daemon=True).start()

    M.lancer_analyse_message = lancer_analyse_message

    # ----- historique -----
    def synchroniser_historique(nombre: int) -> None:
        try:
            bruts = E.etsy.commandes_recentes(nombre)
            ajoutees = mg().enregistrer_historique([(M.fiche.construire(b), b) for b in bruts])
            etat["historique_le"] = _maintenant()
            E.base.journal("historique_complet" if nombre > 1000 else "historique",
                           f"{len(bruts)} commande(s) lue(s) sur Etsy, {ajoutees} ajoutée(s) à l'historique")
        except Exception as e:  # noqa: BLE001
            E.erreur = f"Historique non mis à jour : {e}"
        finally:
            etat["historique_en_cours"] = False
            E.version += 1

    def lancer_historique(nombre: int = 300) -> None:
        """Lit les dernieres commandes sur Etsy. La toute premiere fois, lit tout l'historique
        de la boutique : cela ne se fait qu'une fois, ensuite seules les dernieres sont relues."""
        if etat["historique_en_cours"] or not pret():
            return
        if not mg()._un("SELECT 1 AS x FROM journal WHERE action='historique_complet' LIMIT 1"):
            nombre = 50000
        etat["historique_en_cours"] = True
        threading.Thread(target=synchroniser_historique, args=(nombre,), daemon=True).start()

    M.apres_recuperation = lancer_historique   # apres chaque lecture des commandes (demarrage, Actualiser)

    # ----- page Aujourd'hui (l'accueil « / » est la page Commandes, choix de Mehdi le 9 decembre) -----
    @app.get("/")
    def accueil():
        return retour("/commandes")

    @app.get("/aujourdhui", response_class=HTMLResponse)
    def aujourdhui(request: Request):
        if E.erreur_config or not pret():
            return retour("/commandes")
        if not E.deja_recupere and request.query_params.get("partiel") != "1":
            E.deja_recupere = True
            try:
                M.recuperer()
            except M.NonConnecte as e:
                E.erreur = str(e)
                return retour("/commandes")
            except Exception as e:  # noqa: BLE001
                E.erreur = f"Récupération impossible : {e}"
        M.relever_suivi()
        commandes = [f for f in (M.vue.effective(c) for c in E.base.commandes_a_expedier())
                     if M.etapes.etape(f) != "annuler"]
        par_service: dict[str, int] = {}
        cubes: dict[str, dict] = {}
        for c in commandes:
            par_service[c["service_libelle"]] = par_service.get(c["service_libelle"], 0) + 1
            for a in c["articles_prepa"]:
                x = cubes.setdefault(a["l"], {"l": a["l"], "q": 0, "p": a["p"]})
                x["q"] += a["q"]
        m = mg()
        lignes = {l["etsy_receipt_id"]: resume_commande(l) for l in m.lignes_commandes()}
        demain = dt.date.today() + dt.timedelta(days=1)
        en_retard = [lignes[c["etsy_receipt_id"]] for c in commandes
                     if not c.get("suivi_envoye_le") and (lignes.get(c["etsy_receipt_id"]) or {}).get("echeance")
                     and lignes[c["etsy_receipt_id"]]["echeance"] <= demain]
        lundi = dt.date.today() - dt.timedelta(days=dt.date.today().weekday())
        semaine = []
        for r in lignes.values():
            try:
                if dt.datetime.strptime(r["date"], "%d/%m/%Y").date() >= lundi and r["etat"] != "annulee":
                    semaine.append(r)
            except ValueError:
                pass
        convs = m.conversations("a_repondre")
        return page(request, "aujourdhui.html", "accueil",
                    commandes=commandes, par_service=par_service, cubes=sorted(cubes.values(), key=lambda x: -x["q"]),
                    a_envoyer=[c for c in commandes if c.get("n_suivi") and not c.get("suivi_envoye_le")],
                    a_preparer=[c for c in commandes if not c.get("n_suivi")],
                    en_retard=en_retard, convs=convs,
                    semaine={"n": len(semaine), "ventes": round(sum(float(r["total"] or 0) for r in semaine), 2)},
                    avis=avis_recents(), lots_chrome=M._lots_chrome(), actions=m.actions_en_attente(),
                    aujourdhui=dt.date.today(), vivante=True)

    def avis_recents() -> list[dict]:
        """Derniers avis de la boutique, relus au plus une fois par heure. Jamais bloquant."""
        if time.time() - etat["avis_le"] < 3600 and etat["avis"] is not None:
            return etat["avis"]
        etat["avis_le"] = time.time()
        try:
            rep = E.etsy._get(f"/shops/{E.etsy.shop_id()}/reviews", {"limit": 10})
            etat["avis"] = [{"note": a.get("rating"), "texte": (a.get("review") or "")[:160],
                             "date": dt.date.fromtimestamp(a["create_timestamp"]).strftime("%d/%m") if a.get("create_timestamp") else ""}
                            for a in rep.get("results") or []]
        except Exception:  # noqa: BLE001
            etat["avis"] = etat["avis"] or []
        return etat["avis"]

    # ----- journal (deplace de la page Commandes vers le pied du menu) -----
    @app.get("/journal", response_class=HTMLResponse)
    def journal(request: Request):
        if not E.base:
            return retour("/commandes")
        return page(request, "journal.html", "journal", journal=E.base.dernier_journal(300),
                    dossier=str(E.cfg.dossier) if E.cfg else "", vivante=True)

    # ----- atelier cubes (à part de l'outil, ouvert dans un nouvel onglet) -----
    @app.get("/atelier")
    def ouvrir_atelier():
        from . import atelier
        pret_, message = atelier.demarrer()
        if pret_:
            if message and E.base:
                E.base.journal("atelier", message)
            return RedirectResponse(atelier.URL, status_code=303)
        return HTMLResponse("<!DOCTYPE html><meta charset='utf-8'><title>Atelier cubes</title>"
                            "<body style='font:15px Segoe UI,sans-serif;margin:40px;max-width:640px'>"
                            f"<h2>L'atelier n'a pas démarré</h2><p>{message}</p>"
                            "<p><a href='/atelier'>Réessayer</a></p></body>", status_code=500)

    # ----- historique et recherche -----
    @app.get("/commandes/historique", response_class=HTMLResponse)
    def historique(request: Request, onglet: str = "expediees", q: str = "", rid: int = 0):
        if not pret():
            return retour("/commandes")
        m = mg()
        if not etat["historique_en_cours"] and not m._un("SELECT 1 AS x FROM journal WHERE action='historique_complet' LIMIT 1"):
            lancer_historique()   # tout premier affichage : l'historique complet n'a jamais ete lu
        resumes = [resume_commande(l) for l in m.lignes_commandes()]
        nb = {"expediees": sum(r["etat"] == "expediee" for r in resumes),
              "annulees": sum(r["etat"] == "annulee" for r in resumes), "toutes": len(resumes)}
        if q:
            onglet = "toutes" if onglet not in ("expediees", "annulees", "toutes") else onglet
        filtre = {"expediees": "expediee", "annulees": "annulee"}.get(onglet)
        visibles = [r for r in resumes if not filtre or r["etat"] == filtre]
        visibles = chercher(visibles, q)
        ailleurs = len(chercher(resumes, q)) - len(visibles) if q else 0
        # La fiche d'une commande s'ouvre en surimpression (/commande/{rid}/vue, script de _cadre.html)
        return page(request, "historique.html", "commandes", onglet=onglet, q=q, lignes=visibles[:200], total=len(visibles),
                    nb=nb, ailleurs=ailleurs, vue_rid=rid, en_cours=etat["historique_en_cours"],
                    historique_le=etat["historique_le"], vivante=True)

    @app.get("/commandes/a-annuler", response_class=HTMLResponse)
    def a_annuler(request: Request, rid: int = 0):
        """Onglet « A annuler » : commandes americaines, pas traitees pour l'instant. L'annulation
        se fait par Claude, commande par commande ou toutes a la suite (bouton)."""
        if not pret():
            return retour("/commandes")
        m = mg()
        en_attente = {str(r) for r in rids_en_cours_d_annulation()}
        lignes = {l["etsy_receipt_id"]: l for l in m.lignes_commandes()}
        resumes = []
        for f in sorted(commandes_a_annuler(), key=lambda f: -int(f["etsy_receipt_id"])):
            l = lignes.get(f["etsy_receipt_id"])
            r = resume_commande(l) if l else {"rid": f["etsy_receipt_id"], "date": f.get("date_commande", ""),
                                               "nom": f.get("etsy_nom", ""), "pays": f.get("pays_iso", ""), "articles": "", "articles_liste": [],
                                               "total": f.get("valeur_articles"), "devise": f.get("devise", ""), "echeance": None}
            r["annulation_en_cours"] = str(f["etsy_receipt_id"]) in en_attente
            resumes.append(r)
        return page(request, "a_annuler.html", "commandes", lignes=resumes, vue_rid=rid, vivante=True)

    @app.get("/commande/{rid}/vue", response_class=HTMLResponse)
    def vue_commande(request: Request, rid: int):
        """Fiche d'une commande en surimpression, pour tous les liens de commande hors page Commandes."""
        if not pret():
            return HTMLResponse("Outil pas prêt.", status_code=503)
        m = mg()
        lignes = m.lignes_commandes()
        l = next((x for x in lignes if x["etsy_receipt_id"] == rid), None)
        if not l:
            return HTMLResponse("Commande inconnue.", status_code=404)
        choisie = resume_commande(l)
        autres = [resume_commande(x) for x in lignes if choisie["acheteur_id"]
                  and x["brut"].get("buyer_user_id") == choisie["acheteur_id"] and x["etsy_receipt_id"] != rid]
        conv = m._un("SELECT id FROM conversations WHERE receipt_id=? ORDER BY dernier_le DESC", (rid,))
        c = E.base.commande(rid)
        articles = M.vue.effective(c)["articles"] if c else []
        detail = {"journal": m.journal_de(rid), "autres": autres, "conv": conv, "facture_pro": m.facture_de(rid),
                  "url_etsy": lots.URL_COMMANDE_ETSY.format(rid), "articles": articles}
        return M.gabarits.TemplateResponse(request, "_vue_commande.html", {"choisie": choisie, "detail": detail})

    @app.get("/commande/{rid}/messages", response_class=HTMLResponse)
    def onglet_messages(request: Request, rid: int):
        """Contenu de l'onglet Messages d'une fiche : le fil, puis la zone de reponse."""
        if not E.base:
            return HTMLResponse("Outil pas prêt.", status_code=503)
        c = E.base.commande(rid)
        if not c:
            return HTMLResponse("Commande inconnue.", status_code=404)
        importer_depot()   # resultat d'un envoi ou d'une releve par Claude
        m = mg()
        convs = messages_commande(rid)
        # Conversation a laquelle on repond : la plus recente qui a des messages, sinon celle ouverte
        # par l'app (« commande-<n> », creee au premier enregistrement), sinon une nouvelle.
        conv = convs[-1] if convs else (m.conversation(f"commande-{rid}") or None)
        f = c.get("fiche") or {}
        if not conv:
            conv = {"id": f"commande-{rid}", "acheteur": f.get("etsy_nom", ""), "statut": "repondu",
                    "langue": LANGUE_PAYS.get(f.get("pays_iso", ""), "en"), "proposition": "", "proposition_fr": "", "piece": ""}
        releve = m._un("SELECT MAX(fait_le) AS le FROM actions_chrome WHERE genre='releve' AND statut='fait'")
        return M.gabarits.TemplateResponse(request, "_onglet_messages.html", {
            "rid": rid, "convs": convs, "conv": conv, "nouvelle": not convs, "types": m.types(),
            "noms_langues": NOMS_LANGUES, "analyse_en_cours": conv["id"] in etat["analyses"],
            "type_choisi": m.type(conv.get("type_id")) if conv.get("type_id") else None,
            "releve_le": (releve or {}).get("le"), "piece_max_mo": PIECE_MAX_OCTETS // 1048576})

    @app.post("/piece")
    async def deposer_piece(request: Request, nom: str = ""):
        """Piece jointe glissee dans l'onglet Messages : rangee dans exports/pieces (Claude n'a acces
        qu'au dossier de l'outil). 20 Mo au plus, la limite d'Etsy."""
        taille = int(request.headers.get("content-length") or 0)
        if taille > PIECE_MAX_OCTETS:
            return JSONResponse({"erreur": f"Fichier trop lourd ({taille / 1048576:.1f} Mo) : Etsy accepte 20 Mo au plus."}, status_code=413)
        donnees = await request.body()
        if len(donnees) > PIECE_MAX_OCTETS:
            return JSONResponse({"erreur": "Fichier trop lourd : Etsy accepte 20 Mo au plus."}, status_code=413)
        if not donnees:
            return JSONResponse({"erreur": "Fichier vide."}, status_code=400)
        propre = re.sub(r"[^\w.\- ]", "_", Path(nom or "piece").name).strip() or "piece"
        dossier = M.DOSSIER_EXPORTS / "pieces"
        dossier.mkdir(parents=True, exist_ok=True)
        cible = dossier / f"{dt.datetime.now():%Y%m%d-%H%M%S}-{propre}"
        cible.write_bytes(donnees)
        return JSONResponse({"chemin": str(cible.resolve()), "nom": propre, "taille": len(donnees)})

    @app.post("/commandes/historique/actualiser")
    async def actualiser_historique(request: Request):
        f = await formulaire(request)
        lancer_historique()
        E.message = "Lecture des commandes sur Etsy en cours, la page se met à jour toute seule."
        return retour("/commandes/historique")

    # ----- annulation -----
    @app.get("/commande/{rid}/annuler", response_class=HTMLResponse)
    def page_annulation(request: Request, rid: int):
        m = mg()
        l = next((x for x in m.lignes_commandes() if x["etsy_receipt_id"] == rid), None)
        if not l:
            E.erreur = f"Commande {rid} inconnue."
            return retour("/commandes/historique")
        r = resume_commande(l)
        langue = langue_pays(r["pays"])
        c = E.base.commande(rid)
        us = r["pays"] == "US"
        return page(request, "annulation.html", "commandes", c=r, motifs=MOTIFS_ANNULATION, langue=langue,
                    texte=MESSAGE_ANNULATION_US if us else MESSAGES_ANNULATION[langue],
                    texte_fr=MESSAGE_ANNULATION_US_FR if us else MESSAGES_ANNULATION["fr"],
                    motif_defaut=MOTIF_ANNULATION_US if us else "",
                    etiquette=bool(c and c.get("exporte_le")), suivi_envoye=bool(c and c.get("suivi_envoye_le")),
                    en_attente=[a for a in m.actions_en_attente() if a["genre"] == "annulation" and a["cible"] == str(rid)])

    @app.post("/commande/{rid}/annuler")
    async def preparer_annulation(request: Request, rid: int):
        f = await formulaire(request)
        motif = f.get("motif", "")
        if motif not in MOTIFS_ANNULATION:
            E.erreur = "Choisis un motif d'annulation."
            return retour(f"/commande/{rid}/annuler")
        if fausse(rid):
            E.erreur = "Commande d'essai fictive : rien n'est confié à Claude."
            return retour(f"/commande/{rid}/annuler")
        if confier_annulation(rid, motif, f.get("texte", ""), f.get("retour") == "oui"):
            E.message = (f"Fenêtre Claude ouverte : il annule la commande {rid} sur Etsy et valide lui-même. "
                         "La commande quitte la liste une fois l'annulation vue sur Etsy.")
        return retour(f"/commandes/historique?onglet=toutes&rid={rid}")

    def confier_annulation(rid: int, motif: str, texte: str, renvoi: bool = False) -> int | None:
        contenu = {"commande": rid, "page_commande": lots.URL_COMMANDE_ETSY.format(rid), "motif": motif,
                   "acheteur_renvoie_des_articles": "Oui" if renvoi else "Non",
                   "message_pour_l_acheteur": texte.strip(),
                   "fin": "Cliquer sur « Annuler la commande » pour valider (choix de Mehdi, 10 décembre), puis vérifier que la commande est annulée."}
        aid = confier("annulation", str(rid), contenu,
                      "Annule une commande sur Etsy : remplis la page d'annulation puis valide-la avec le bouton Annuler la commande.")
        if aid:
            E.base.journal("annulation", f"Annulation confiée à Claude, motif : {motif}", rid)
        return aid

    # ----- annulations a la suite (bouton de l'onglet « A annuler », choix de Mehdi le 10 decembre) -----
    # Rien ne part tout seul : Mehdi lance quand il a le temps (la fenetre de Claude prend le clavier).
    # Une seule fenetre Claude pour toutes les commandes ; il depose un resultat apres chacune
    # (annulations-<action>-<commande>.json), l'outil verifie alors celle-ci sur Etsy sans attendre la fin.
    def deja_annulee(rid: int) -> bool:
        """Annulee par Claude, l'outil attend encore de le voir sur Etsy."""
        return bool(mg()._un("SELECT 1 AS x FROM journal WHERE action='annulation' AND etsy_receipt_id=? "
                             "AND detail LIKE 'Annulation validée%'", (rid,)))

    def lot_en_cours() -> dict | None:
        m = mg()
        for a in m.actions_en_attente():
            if a["genre"] == "annulations" and en_cours("annulations"):
                return m.action(a["id"])
        return None

    def rids_en_cours_d_annulation() -> set[int]:
        rids = {int(a["cible"]) for a in mg().actions_en_attente() if a["genre"] == "annulation"}
        lot = lot_en_cours()
        if lot:
            rids |= {int(c["commande"]) for c in lot["contenu"].get("commandes", [])} - set(lot["contenu"].get("faites", []))
        return rids

    gabarits.env.globals["annulations_en_cours"] = lambda: lot_en_cours() is not None

    def annuler_tout() -> int | None:
        if en_cours("annulations", "annulation"):
            E.erreur = "Une annulation est déjà en cours dans une fenêtre Claude : attends qu'elle finisse."
            return None
        rids = [int(f["etsy_receipt_id"]) for f in sorted(commandes_a_annuler(), key=lambda f: int(f["etsy_receipt_id"]))]
        rids = [r for r in rids if not fausse(r) and not deja_annulee(r)]
        if not rids:
            E.message = "Aucune commande à annuler."
            return None
        contenu = {"commandes": [{"commande": r, "page_commande": lots.URL_COMMANDE_ETSY.format(r), "motif": MOTIF_ANNULATION_US,
                                  "acheteur_renvoie_des_articles": "Non", "message_pour_l_acheteur": MESSAGE_ANNULATION_US.strip()}
                                 for r in rids],
                   "fin": "Annuler les commandes une par une ; après chacune, déposer son résultat (voir consignes-claude.md)."}
        aid = confier("annulations", "", contenu,
                      "Annule plusieurs commandes sur Etsy, une par une, et depose un resultat apres chacune.")
        if aid:
            for r in rids:
                E.base.journal("annulation", f"Annulation à la suite confiée à Claude, motif : {MOTIF_ANNULATION_US}", r)
        return aid

    M.annuler_tout = annuler_tout

    @app.post("/commandes/a-annuler/chaine")
    async def lancer_chaine_annulation(request: Request):
        await formulaire(request)
        if annuler_tout():
            E.message = "Fenêtre Claude ouverte : il annule les commandes une par une. Chacune quitte la liste dès que l'outil voit l'annulation sur Etsy."
        return retour("/commandes/a-annuler")

    def importer_annulations(m: Magasin, a: dict, donnees: dict, reussi: bool, detail: str) -> None:
        contenu = a["contenu"]
        du_lot = [int(c["commande"]) for c in contenu.get("commandes", [])]
        if donnees.get("commande") is not None:   # resultat d'une commande
            rid = int(donnees["commande"])
            if rid not in du_lot or rid in contenu.get("faites", []):
                return
            resultat_annulation(rid, reussi, detail)
            contenu["faites"] = contenu.get("faites", []) + [rid]
            m._faire("UPDATE actions_chrome SET contenu=? WHERE id=?", (json.dumps(contenu, ensure_ascii=False), a["id"]))
            if set(du_lot) - set(contenu["faites"]):
                return   # il en reste : le lot continue
        restantes = [r for r in du_lot if r not in contenu.get("faites", [])]
        m.terminer_action(a["id"], "fait", detail or "lot terminé")
        E.base.journal("annulation", f"Annulations à la suite terminées ({len(du_lot) - len(restantes)} sur {len(du_lot)} traitées)"
                       + (f", non faites : {', '.join(map(str, restantes))}" if restantes else ""))

    ATTENTES_ANNULATION = (2, 10, 30, 90)

    def resultat_annulation(rid: int, reussi: bool, detail: str) -> None:
        E.base.journal("annulation", ("Annulation validée sur Etsy par Claude. " if reussi else "Annulation non faite. ") + detail, rid)
        if reussi:
            verifier_annulation(rid)
        else:
            E.erreur = f"La commande {rid} n'a pas été annulée : {detail or 'raison inconnue'}"

    def verifier_annulation(rid: int) -> None:
        """Apres l'annulation par Claude : relit la commande sur Etsy ; annulee, elle quitte « A annuler »."""
        def relire() -> None:
            for attente in ATTENTES_ANNULATION:
                time.sleep(attente)
                try:
                    statut = (E.etsy.commande(rid).get("status") or "").lower()
                except Exception:  # noqa: BLE001
                    continue
                if statut in ("canceled", "fully refunded"):
                    E.base.maj(rid, a_expedier=0)
                    E.base.journal("etsy", "Annulation confirmée par Etsy : commande passée dans « Annulées »", rid)
                    return

        threading.Thread(target=relire, daemon=True).start()

    # ----- messagerie -----
    @app.get("/messages", response_class=HTMLResponse)
    def messagerie(request: Request, c: str = "", filtre: str = "a_repondre", q: str = ""):
        if not E.base:
            return retour("/commandes")
        m = mg()
        # Conversations en attente jamais triees (relevees avant l'ajout du tri) : on les fait trier une fois.
        for x in [] if request.query_params.get("partiel") == "1" else m._tous("SELECT id FROM conversations WHERE statut='a_repondre' AND appelle_reponse IS NULL AND erreur_analyse IS NULL"):
            lancer_analyse_message(x["id"])
        convs = m.conversations(filtre, q)
        conv = m.conversation(c) if c else (convs[0] if convs else None)
        detail = None
        if conv:
            commande = None
            if conv.get("receipt_id"):
                l = next((x for x in m.lignes_commandes() if x["etsy_receipt_id"] == conv["receipt_id"]), None)
                commande = resume_commande(l) if l else None
            detail = {"messages": m.messages(conv["id"]), "commande": commande, "facture_pro": m.facture_de(commande["rid"]) if commande else None, "type": m.type(conv["type_id"]) if conv.get("type_id") else None,
                      "analyse_en_cours": conv["id"] in etat["analyses"]}
        return page(request, "messages.html", "messages", convs=convs, conv=conv, detail=detail, filtre=filtre, q=q,
                    types=m.types(), nb_a_repondre=m.nb_a_repondre(),
                    releve=[a for a in m.actions_en_attente() if a["genre"] == "releve"], vivante=True)

    @app.post("/messages/relever")
    async def relever_messages(request: Request):
        contenu = contenu_releve()
        if confier("releve", "", contenu, "Releve la messagerie Etsy sans rien envoyer ni modifier."):
            E.message = "Fenêtre Claude ouverte : il relève les messages sur Etsy. Ils apparaîtront ici dès qu'il aura fini."
        return retour("/messages")

    @app.post("/messages/{cid}/action")
    async def action_message(request: Request, cid: str):
        f = await formulaire(request)
        m = mg()
        conv = m.conversation(cid)
        if not conv and re.fullmatch(r"commande-\d+", cid) and E.base.commande(int(cid.split("-")[1])):
            conv = m.conversation(conversation_commande(int(cid.split("-")[1])))   # premier message a ce client
        en_json = f.get("json") == "1"   # appel depuis l'onglet Messages d'une fiche : pas de redirection
        if not conv:
            return JSONResponse({"erreur": "Conversation inconnue."}, status_code=404) if en_json else retour("/messages")
        action = f.get("action", "")
        vers = f"/messages?c={quote(cid)}&filtre={quote(f.get('filtre', 'a_repondre'))}"
        texte = f.get("texte", "").strip()
        piece = f.get("piece", "").strip().strip('"')
        if action == "envoyer":
            if not texte:
                E.erreur = "La réponse est vide."
            elif cid.startswith("essai-") or fausse(conv.get("receipt_id")):
                E.erreur = "Conversation d'essai fictive : rien n'est envoyé."
            elif piece and not Path(piece).is_file():
                E.erreur = f"Pièce jointe introuvable : {piece}"
            elif piece and Path(piece).stat().st_size > PIECE_MAX_OCTETS:
                E.erreur = f"Pièce jointe trop lourde ({Path(piece).stat().st_size / 1048576:.1f} Mo) : Etsy accepte 20 Mo au plus."
            elif conv["statut"] == "envoi":
                E.erreur = "Un envoi est déjà en cours pour cette conversation."
            else:
                facture = next((x for x in m.factures() if piece and x["genre"] == "facture"
                                and x["fichier"] == re.split(r"[\\/]", piece)[-1]), None)
                sans_fil = cid.startswith("commande-")
                contenu = {"conversation": "" if sans_fil else (conv["url"] or f"https://www.etsy.com/messages/{cid}"), "acheteur": conv["acheteur"],
                           "commande": conv.get("receipt_id"),
                           "page_commande": lots.URL_COMMANDE_ETSY.format(conv["receipt_id"]) if conv.get("receipt_id") else "",
                           "facture": facture["numero"] if facture else "",
                           "texte": texte, "texte_fr": conv.get("proposition_fr") if texte == (conv.get("proposition") or "").strip() else "",
                           "type_id": conv.get("type_id"), "piece_jointe": copie_piece(piece),
                           "fin": "Envoyer ce message exactement tel quel, une seule fois, puis déposer le résultat."}
                if confier("reponse", cid, contenu,
                           "Envoie une reponse dans la messagerie Etsy, exactement le texte du fichier, une seule fois."):
                    m.maj_conversation(cid, statut="envoi", proposition=texte, piece=piece or None)
                    if facture:
                        m._faire("UPDATE factures_pro SET envoi='en cours' WHERE numero=?", (facture["numero"],))
                    E.message = f"Fenêtre Claude ouverte : il envoie ta réponse à {conv['acheteur']} sur Etsy."
        elif action == "enregistrer":
            m.maj_conversation(cid, proposition=texte, proposition_fr=None, piece=piece or None)
            E.message = "Brouillon enregistré."
        elif action == "analyser":
            m.maj_conversation(cid, erreur_analyse=None)
            lancer_analyse_message(cid, f.get("type_id") or None, classer=False)
        elif action == "traduire":
            if not texte:
                E.erreur = "Écris d'abord ta réponse en français."
            else:
                try:
                    langue = NOMS_LANGUES.get(conv.get("langue") or "", conv.get("langue") or "anglais")
                    rep = ia_json(CONSIGNE_TRADUCTION + f"\n\nLangue : {langue}\n\nTexte :\n{texte}", E.cfg.dossier, E.cfg.modele_ia)
                    m.maj_conversation(cid, proposition=rep.get("texte", ""), proposition_fr=texte)
                except Exception as e:  # noqa: BLE001
                    E.erreur = f"Traduction impossible : {e}"
        elif action == "archiver":
            m.maj_conversation(cid, statut="archive")
            vers = "/messages"
        elif action == "rouvrir":
            m.maj_conversation(cid, statut="a_repondre")
        elif action == "repondu":
            m.maj_conversation(cid, statut="repondu")
            vers = "/messages"
        elif action == "commande":
            numero = re.sub(r"\D", "", f.get("receipt_id", ""))
            m.maj_conversation(cid, receipt_id=int(numero) if numero else None)
        if en_json:
            erreur, message = E.__dict__.pop("erreur", None), E.__dict__.pop("message", None)
            E.erreur = E.message = None
            return JSONResponse({"ok": not erreur, "erreur": erreur, "message": message, "cid": cid})
        return retour(vers)

    # ----- reponses types -----
    @app.get("/reponses", response_class=HTMLResponse)
    def reponses(request: Request, t: int = 0, nouveau: int = 0):
        if not E.base:
            return retour("/commandes")
        m = mg()
        types = m.types(actifs=False)
        choisi = None if nouveau else (m.type(t) if t else (types[0] if types else None))
        # Resultat d'un essai : montre au chargement complet, puis garde par les mises a jour en direct
        if request.query_params.get("partiel") != "1":
            etat["essai_affiche"] = E.__dict__.pop("essai_type", None)
        return page(request, "reponses.html", "reponses", types=types, t=choisi, essai=etat.get("essai_affiche"),
                    consignes=m.consignes(), vivante=True)

    @app.post("/reponses/consignes")
    async def enregistrer_consignes(request: Request):
        f = await formulaire(request)
        mg().enregistrer_consignes(f.get("prompt", ""), f.get("prompt_negatif", ""))
        E.message = "Prompts communs enregistrés : ils valent pour toutes les réponses proposées par l'IA."
        return retour(f"/reponses?t={f['t']}" if f.get("t", "").isdigit() else "/reponses")

    @app.post("/reponses")
    async def enregistrer_reponse(request: Request):
        f = await formulaire(request)
        m = mg()
        tid = f.get("id") or None
        action = f.get("action", "enregistrer")
        if action == "archiver" and tid:
            m._faire("UPDATE reponses_types SET actif=0 WHERE id=?", (tid,))
            E.message = "Type archivé : il n'est plus proposé. Il se réactive en l'enregistrant de nouveau."
            return retour("/reponses")
        nom, quand, prompt = f.get("nom", "").strip(), f.get("quand", "").strip(), f.get("prompt", "").strip()
        if not (nom and quand and prompt):
            E.erreur = "Le nom, la situation et le prompt sont tous les trois nécessaires."
            return retour(f"/reponses?t={tid}" if tid else "/reponses?nouveau=1")
        tid = m.enregistrer_type(tid, nom, quand, prompt, f.get("prompt_negatif", ""))
        E.message = f"Type « {nom} » enregistré."
        if action == "essayer" and f.get("essai", "").strip():
            conv = {"acheteur": "Client d'essai"}
            messages = [{"id": 1, "sens": "recu", "quand": "", "texte": f["essai"].strip()}]
            try:
                rep = ia_json(invite_message(conv, messages, None, m.types(), consignes=m.consignes()), E.cfg.dossier, E.cfg.modele_ia)
                reconnu = m.type(rep.get("type_id")) if rep.get("type_id") else None
                E.essai_type = {"message": f["essai"].strip(), "type": reconnu["nom"] if reconnu else None,
                                "langue": rep.get("langue"), "reponse": rep.get("reponse"), "reponse_fr": rep.get("reponse_fr")}
            except Exception as e:  # noqa: BLE001
                E.erreur = f"Essai impossible : {e}"
        return retour(f"/reponses?t={tid}")

    # ----- produits : app/produits.py (fiches, creation, publication) -----

    # ----- factures pour clients professionnels -----
    def _argent(m) -> float:
        if not isinstance(m, dict) or m.get("amount") is None:
            return 0.0
        return round(m["amount"] / (m.get("divisor") or 100), 2)

    def facture_proposee(rid: int, langue: str) -> dict | None:
        """Ce que la commande permet de preremplir : client, adresses, lignes."""
        c = E.base.commande(rid)
        if not c:
            return None
        f = M.vue.effective(c)
        brut = json.loads((mg()._un("SELECT brut FROM commandes WHERE etsy_receipt_id=?", (rid,)) or {}).get("brut") or "{}")
        lib = LIBELLES_FACTURE[langue]
        adresse = [l.strip() for l in (f.get("adresse_brute") or "").splitlines() if l.strip()]
        contact = " ".join(x for x in (f.get("prenom"), f.get("nom")) if x and x != M.vue.PRENOM_INCONNU) or f.get("etsy_nom", "")
        lignes = []
        for a in f.get("articles") or []:
            nom = (a.get("libelle_prepa") or a.get("intitule") or "").strip()
            detail = a.get("variantes") or ""
            if detail and detail in nom:
                detail = ""
            lignes.append({"designation": nom[:110], "detail": detail[:110], "quantite": a.get("quantite") or 1,
                           "prix": a.get("prix_unitaire") or 0.0})
        cadeau = _argent(brut.get("gift_wrap_price"))
        if cadeau:
            lignes.append({"designation": lib["cadeau"], "detail": "", "quantite": 1, "prix": cadeau})
        if f.get("frais_port"):
            suivi = suivi_commande({"n_suivi": f.get("n_suivi"), "brut": brut})
            lignes.append({"designation": lib["port"], "detail": f"{lib['suivi']} {suivi}" if suivi else "",
                           "quantite": 1, "prix": f["frais_port"]})
        remise = _argent(brut.get("discount_amt"))
        if remise:
            lignes.append({"designation": lib["remise"], "detail": "", "quantite": 1, "prix": -remise})
        taxes = round(_argent(brut.get("total_tax_cost")) + _argent(brut.get("total_vat_cost")), 2)
        return {"societe": f.get("societe") or "", "contact": contact, "adresse": "\n".join(adresse[1:]),
                "lignes": lignes, "devise": f.get("devise") or "EUR",
                "date_vente": f.get("date_commande") or "", "pays": f.get("pays_iso") or "",
                "paye_etsy": _argent(brut.get("grandtotal")) or None, "taxes_etsy": taxes}

    def facture_saisie(rid: int, f: dict) -> tuple[dict | None, str | None]:
        """Lit le formulaire. Renvoie (donnees de la facture, erreur)."""
        m = mg()
        langue = f.get("langue") if f.get("langue") in ("fr", "en") else "fr"
        date = facture_pro.lire_date(f.get("date", "")) or dt.date.today()
        lignes = []
        try:
            for i in range(1, int(f.get("nb") or 0) + 1):
                nom = f.get(f"d{i}", "").strip()
                if not nom:
                    continue
                q = facture_pro.nombre(f.get(f"q{i}")) or 1
                lignes.append({"designation": nom, "detail": f.get(f"x{i}", "").strip(), "quantite": q,
                               "prix": round(facture_pro.nombre(f.get(f"p{i}")), 2)})
        except ValueError:
            return None, "Une quantité ou un prix est mal écrit."
        client = {"societe": f.get("societe", "").strip(), "contact": f.get("contact", "").strip(),
                  "adresse": f.get("adresse", "").strip(), "identifiant": f.get("identifiant", "").strip()}
        if not (client["societe"] or client["contact"]):
            return None, "Le nom du client est vide."
        if not client["adresse"]:
            return None, "L'adresse de facturation est vide."
        if not lignes:
            return None, "La facture n'a aucune ligne."
        v = m.vendeur()
        if not (v["nom_legal"] and v["adresse"] and v["siret"]):
            return None, "Complète d'abord tes informations de vendeur dans la page Factures."
        return {"numero": "", "date": date, "langue": langue, "genre": "facture", "vendeur": v, "client": client,
                "lignes": lignes, "devise": f.get("devise") or "EUR",
                "commande": rid or None, "date_vente": facture_pro.lire_date(f.get("date_vente", ""))}, None

    def _donnees_enregistrees(ligne: dict) -> dict:
        d = json.loads(ligne["donnees"])
        for cle in ("date", "date_vente", "date_origine"):
            d[cle] = dt.date.fromisoformat(d[cle]) if d.get(cle) else None
        return d

    @app.get("/factures", response_class=HTMLResponse)
    def page_factures(request: Request):
        if not E.base:
            return retour("/commandes")
        m = mg()
        importer_depot()  # resultat d'un envoi depose par Claude
        dossier = facture_pro.dossier_pro(E.cfg.dossier_factures)
        return page(request, "factures.html", "factures", factures=m.factures(), vendeur=m.vendeur(), dossier=str(dossier), vivante=True)

    @app.post("/factures/reglages")
    async def reglages_factures(request: Request):
        f = await formulaire(request)
        mg().enregistrer_vendeur(f)
        E.message = "Informations du vendeur enregistrées. Elles s'appliquent aux prochaines factures."
        return retour("/factures")

    @app.get("/commande/{rid}/facture", response_class=HTMLResponse)
    def formulaire_facture(request: Request, rid: int, langue: str = ""):
        m = mg()
        existante = m.facture_de(rid)
        pays = (E.base.commande(rid) or {}).get("fiche") or {}
        if langue not in ("fr", "en"):
            langue = "fr" if (pays.get("pays_iso") or "FR") in PAYS_FRANCOPHONES else "en"
        p = facture_proposee(rid, langue)
        if not p:
            E.erreur = f"Commande {rid} inconnue."
            return retour("/commandes/historique")
        numero, _ = facture_pro.prochain_numero(facture_pro.dossier_pro(E.cfg.dossier_factures), "facture",
                                                dt.date.today().year, [x["numero"] for x in m.factures()])
        return page(request, "facture_form.html", "factures", rid=rid, p=p, langue=langue, existante=existante,
                    numero=numero, aujourdhui=dt.date.today().isoformat(),
                    date_vente=(facture_pro.lire_date(p["date_vente"]) or dt.date.today()).isoformat(),
                    lignes=p["lignes"] + [{"designation": "", "detail": "", "quantite": "", "prix": ""}] * 2,
                    total=facture_pro.total(p["lignes"]))

    @app.post("/commande/{rid}/facture")
    async def creer_facture(request: Request, rid: int):
        f = await formulaire(request)
        d, err = facture_saisie(rid, f)
        apercu = f.get("action") == "apercu"
        envoyer = f.get("action") == "creer_envoyer"
        if not err and not apercu and fausse(rid):
            err = "Commande d'essai fictive : pas de facture (elle prendrait un vrai numéro). L'aperçu reste possible."
        if err:
            if apercu:
                return HTMLResponse(f"Aperçu impossible : {err}", status_code=400)
            E.erreur = err
            return retour(f"/commande/{rid}/facture")
        if apercu:
            try:
                pdf = facture_pro.generer({**d, "numero": "APERÇU"})
            except Exception as e:  # noqa: BLE001
                return HTMLResponse(f"Aperçu impossible : {e}", status_code=400)
            return M.Response(pdf, media_type="application/pdf",
                              headers={"Content-Disposition": "inline; filename=apercu-facture.pdf"})
        m = mg()
        with E.verrou:
            existante = m.facture_de(rid)
            if existante:
                E.erreur = (f"La facture {existante['numero']} existe déjà pour cette commande. "
                            "Pour la corriger, crée d'abord un avoir depuis la page Factures.")
                return retour("/factures")
            try:
                numero, chemin = facture_pro.creer(d, E.cfg.dossier_factures, [x["numero"] for x in m.factures()])
            except Exception as e:  # noqa: BLE001
                E.erreur = f"Facture non créée : {e}"
                return retour(f"/commande/{rid}/facture")
            m.enregistrer_facture(numero, "facture", rid, {**d, "numero": numero}, chemin.name)
        E.base.journal("facture", f"Facture pro {numero} créée : {chemin.name}", rid)
        E.message = f"Facture {numero} créée : {chemin}"
        if envoyer:
            vers = preparer_message_facture(numero)
            if vers:
                E.message = f"Facture {numero} créée. " + E.message
                return retour(vers)
        return retour("/factures")

    def copie_piece(piece: str) -> str:
        """Claude n'a acces qu'au dossier de l'outil : une piece jointe situee ailleurs y est copiee
        (exports/pieces) et c'est cette copie qu'il joint. L'original n'est pas touche."""
        if not piece:
            return ""
        source = Path(piece).resolve()
        if racine.resolve() in source.parents:
            return str(source)
        dossier = M.DOSSIER_EXPORTS / "pieces"
        dossier.mkdir(parents=True, exist_ok=True)
        copie = dossier / source.name
        lots.shutil.copyfile(source, copie)
        return str(copie.resolve())

    def conversation_commande(rid: int) -> str:
        """Aucune conversation relevee pour cette commande : on en ouvre une dans l'app (id « commande-<n> »).
        Claude l'ouvrira sur Etsy depuis la page de la commande au moment de l'envoi."""
        m = mg()
        cid = f"commande-{rid}"
        if not m.conversation(cid):
            f = ((E.base.commande(rid) or {}).get("fiche") or {})
            m._faire("INSERT INTO conversations (id, url, acheteur, receipt_id, langue, statut, dernier_le, maj_le) VALUES (?,?,?,?,?,?,?,?)",
                     (cid, "", f.get("etsy_nom", ""), rid, LANGUE_PAYS.get(f.get("pays_iso", ""), "en"), "repondu",
                      _maintenant(), _maintenant()))
        return cid

    def preparer_message_facture(numero: str) -> str | None:
        """Prepare, dans la page Messages, le message qui accompagne la facture, avec le PDF en piece
        jointe. Rien ne part : c'est Mehdi qui clique sur « Envoyer ». Renvoie l'adresse de la conversation."""
        m = mg()
        ligne = m.facture(numero)
        if not ligne or ligne["genre"] != "facture" or not ligne["receipt_id"]:
            E.erreur = f"Facture {numero} inconnue, ou sans commande Etsy."
            return None
        if ligne["annulee_par"]:
            E.erreur = f"La facture {numero} est annulée par l'avoir {ligne['annulee_par']} : elle ne s'envoie plus."
            return None
        chemin = facture_pro.dossier_pro(E.cfg.dossier_factures) / ligne["fichier"]
        if not chemin.exists():
            E.erreur = f"Fichier introuvable : {chemin}"
            return None
        rid = ligne["receipt_id"]
        d = json.loads(ligne["donnees"])
        langue = d.get("langue") if d.get("langue") in MESSAGES_FACTURE else "en"
        texte = MESSAGES_FACTURE[langue].format(numero=numero, commande=rid)
        conv = m._un("SELECT * FROM conversations WHERE receipt_id=? AND statut != 'archive' ORDER BY dernier_le DESC", (rid,))
        if conv and conv["statut"] == "envoi":
            E.erreur = "Un envoi est déjà en cours pour cette conversation."
            return None
        cid = conv["id"] if conv else conversation_commande(rid)
        m.maj_conversation(cid, proposition=texte, piece=str(chemin), erreur_analyse=None,
                           proposition_fr=MESSAGES_FACTURE["fr"].format(numero=numero, commande=rid) if langue != "fr" else None)
        E.message = f"Message prêt, avec la facture {numero} en pièce jointe. Relis-le, puis clique sur « Envoyer »."
        return f"/messages?c={quote(cid)}&filtre=toutes"

    @app.post("/facture-pro/{numero}/envoyer")
    async def message_facture(request: Request, numero: str):
        return retour(preparer_message_facture(numero) or "/factures")

    @app.get("/facture-pro/{numero}")
    def ouvrir_facture_pro(numero: str):
        ligne = mg().facture(numero)
        if not ligne:
            return HTMLResponse("Facture inconnue.", status_code=404)
        chemin = facture_pro.dossier_pro(E.cfg.dossier_factures) / ligne["fichier"]
        if not chemin.exists():
            return HTMLResponse(f"Fichier introuvable : {chemin}", status_code=404)
        return M.Response(chemin.read_bytes(), media_type="application/pdf",
                          headers={"Content-Disposition": f"inline; filename={numero}.pdf"})

    @app.post("/facture-pro/{numero}/avoir")
    async def creer_avoir(request: Request, numero: str):
        f = await formulaire(request)
        m = mg()
        if f.get("confirme") != "oui":
            E.erreur = "Coche la case de confirmation pour créer l'avoir."
            return retour("/factures")
        with E.verrou:
            ligne = m.facture(numero)
            if not ligne or ligne["genre"] != "facture":
                E.erreur = f"Facture {numero} inconnue."
                return retour("/factures")
            if ligne["annulee_par"]:
                E.erreur = f"La facture {numero} est déjà annulée par l'avoir {ligne['annulee_par']}."
                return retour("/factures")
            d = _donnees_enregistrees(ligne)
            d.update(genre="avoir", origine=numero, date_origine=d["date"], date=dt.date.today())
            try:
                n_avoir, chemin = facture_pro.creer(d, E.cfg.dossier_factures, [x["numero"] for x in m.factures()])
            except Exception as e:  # noqa: BLE001
                E.erreur = f"Avoir non créé : {e}"
                return retour("/factures")
            m.enregistrer_facture(n_avoir, "avoir", ligne["receipt_id"], {**d, "numero": n_avoir}, chemin.name, origine=numero)
        if ligne["receipt_id"]:
            E.base.journal("facture", f"Avoir {n_avoir} créé, il annule la facture {numero}", ligne["receipt_id"])
        E.message = f"Avoir {n_avoir} créé : {chemin}. La facture {numero} est annulée, tu peux en refaire une pour la commande."
        return retour("/factures")

    # ----- recherche globale -----
    @app.get("/recherche")
    def recherche(q: str = ""):
        return retour(f"/commandes/historique?onglet=toutes&q={quote(q)}")

    @app.get("/etat/bandeau", response_class=HTMLResponse)
    def etat_bandeau():
        """Bandeau « travail en cours » du cadre, remplace en direct sur les pages qui ne le sont pas en entier."""
        travail = bool(etat["analyses"]) or etat["historique_en_cours"]
        texte = '<p class="bandeau info">Travail en cours en arrière-plan, la page se met à jour toute seule.</p>' if travail else ""
        return HTMLResponse(f'<div id="bandeau-travail" data-vivant>{texte}</div>')

    @app.get("/etat/gestion")
    def etat_gestion():
        importer_depot()
        return JSONResponse({"version": E.version, "travail_en_cours": bool(etat["analyses"]) or etat["historique_en_cours"]})
