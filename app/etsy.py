"""Client Etsy Open API v3 : connexion OAuth 2.0 + PKCE, commandes, envoi du suivi, fiches produits.

Seuls l'envoi du suivi et les fonctions des fiches produits modifient la boutique, et seulement
apres un clic de Mehdi.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import time
from urllib.parse import urlencode

import httpx

from .config import Config

URL_AUTORISATION = "https://www.etsy.com/oauth/connect"
URL_JETON = "https://api.etsy.com/v3/public/oauth/token"
API = "https://api.etsy.com/v3/application"
# transactions_w : envoi du suivi. listings_r / listings_w / listings_d : gestion des fiches produits
# (brouillons, creation, modification, suppression), ajoutes le 9 decembre 2026.
DROITS = "transactions_r transactions_w shops_r listings_r listings_w listings_d"
# Droits des connexions faites avant que l'outil note les droits accordes
DROITS_ANCIENS = "transactions_r transactions_w shops_r"


class ErreurEtsy(Exception):
    pass


class NonConnecte(ErreurEtsy):
    """Pas de jeton valable : Mehdi doit (re)faire l'autorisation dans Etsy."""


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


class Etsy:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self._attente: dict[str, str] = {}  # state -> code_verifier
        self._jetons: dict | None = None

    # ---------- jetons ----------
    def _lire_jetons(self) -> dict | None:
        if self._jetons is None and self.cfg.fichier_jetons.exists():
            try:
                self._jetons = json.loads(self.cfg.fichier_jetons.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                self._jetons = None
        return self._jetons

    def _ecrire_jetons(self, rep: dict) -> None:
        anciens = self._lire_jetons() or {}
        j = {
            "access_token": rep["access_token"],
            "refresh_token": rep.get("refresh_token") or anciens.get("refresh_token"),
            "expire_a": time.time() + int(rep.get("expires_in", 3600)),
            "shop_id": anciens.get("shop_id"),
            "user_id": anciens.get("user_id"),
            "droits": anciens.get("droits"),   # garde au renouvellement du jeton
        }
        tmp = self.cfg.fichier_jetons.with_suffix(".tmp")
        tmp.write_text(json.dumps(j), encoding="utf-8")
        os.replace(tmp, self.cfg.fichier_jetons)
        self._jetons = j

    def _maj_jetons(self, **champs) -> None:
        j = dict(self._lire_jetons() or {})
        j.update(champs)
        tmp = self.cfg.fichier_jetons.with_suffix(".tmp")
        tmp.write_text(json.dumps(j), encoding="utf-8")
        os.replace(tmp, self.cfg.fichier_jetons)
        self._jetons = j

    def est_connecte(self) -> bool:
        j = self._lire_jetons()
        return bool(j and j.get("refresh_token"))

    # ---------- OAuth ----------
    def url_autorisation(self) -> str:
        verif = _b64(secrets.token_bytes(32))
        etat = _b64(secrets.token_bytes(16))
        self._attente = {etat: verif}
        defi = _b64(hashlib.sha256(verif.encode()).digest())
        return URL_AUTORISATION + "?" + urlencode(
            {
                "response_type": "code",
                "client_id": self.cfg.keystring,
                "redirect_uri": self.cfg.redirect_uri,
                "scope": DROITS,
                "state": etat,
                "code_challenge": defi,
                "code_challenge_method": "S256",
            }
        )

    def terminer_autorisation(self, code: str, etat: str) -> None:
        verif = self._attente.pop(etat, None)
        if not verif:
            raise ErreurEtsy("Retour Etsy inattendu (état inconnu). Relance la connexion.")
        r = httpx.post(
            URL_JETON,
            data={
                "grant_type": "authorization_code",
                "client_id": self.cfg.keystring,
                "redirect_uri": self.cfg.redirect_uri,
                "code": code,
                "code_verifier": verif,
            },
            headers=self._entetes_cle(),
            timeout=30,
        )
        if r.status_code != 200:
            raise ErreurEtsy(f"Etsy a refusé la connexion ({r.status_code}) : {r.text[:300]}")
        self._ecrire_jetons(r.json())
        self._maj_jetons(droits=DROITS)

    def droits_manquants(self) -> list[str]:
        """Droits demandes par l'outil mais pas accordes lors de la derniere connexion a Etsy :
        il faut alors se reconnecter (lien /connexion) pour qu'Etsy les accorde."""
        j = self._lire_jetons() or {}
        if not j.get("refresh_token"):
            return []
        accordes = set((j.get("droits") or DROITS_ANCIENS).split())
        return [d for d in DROITS.split() if d not in accordes]

    def _rafraichir(self) -> None:
        j = self._lire_jetons()
        if not j or not j.get("refresh_token"):
            raise NonConnecte("Pas de connexion Etsy enregistrée.")
        r = httpx.post(
            URL_JETON,
            data={
                "grant_type": "refresh_token",
                "client_id": self.cfg.keystring,
                "refresh_token": j["refresh_token"],
            },
            headers=self._entetes_cle(),
            timeout=30,
        )
        if r.status_code != 200:
            raise NonConnecte(
                f"La connexion Etsy a expiré ({r.status_code}). Il faut refaire l'autorisation."
            )
        self._ecrire_jetons(r.json())

    # ---------- appels ----------
    def _entetes_cle(self) -> dict:
        return {"x-api-key": f"{self.cfg.keystring}:{self.cfg.shared_secret}"}

    def _get(self, chemin: str, params: dict | None = None) -> dict:
        j = self._lire_jetons()
        if not j:
            raise NonConnecte("Pas de connexion Etsy enregistrée.")
        if j.get("expire_a", 0) < time.time() + 120:
            self._rafraichir()
        for essai in (1, 2):
            j = self._lire_jetons()
            r = httpx.get(
                API + chemin,
                params=params,
                headers={**self._entetes_cle(), "Authorization": f"Bearer {j['access_token']}"},
                timeout=30,
            )
            if r.status_code == 401 and essai == 1:
                self._rafraichir()
                continue
            if r.status_code == 429:
                time.sleep(1.5)
                continue
            break
        if r.status_code != 200:
            raise ErreurEtsy(f"Etsy a répondu {r.status_code} sur {chemin} : {r.text[:300]}")
        return r.json()

    def _post(self, chemin: str, donnees: dict) -> dict:
        j = self._lire_jetons()
        if not j:
            raise NonConnecte("Pas de connexion Etsy enregistrée.")
        if j.get("expire_a", 0) < time.time() + 120:
            self._rafraichir()
        for essai in (1, 2):
            j = self._lire_jetons()
            r = httpx.post(
                API + chemin,
                data=donnees,
                headers={**self._entetes_cle(), "Authorization": f"Bearer {j['access_token']}"},
                timeout=30,
            )
            if r.status_code == 401 and essai == 1:
                self._rafraichir()
                continue
            break
        if r.status_code not in (200, 201):
            raise ErreurEtsy(f"Etsy a répondu {r.status_code} sur {chemin} : {r.text[:300]}")
        return r.json()

    def envoyer_suivi(self, receipt_id: int, numero: str, transporteur: str, date_envoi: str | None = None,
                      note: str | None = None) -> dict:
        """Enregistre le numero de suivi sur la commande : Etsy la marque expediee
        et previent l'acheteur. Ne se rattrape pas.
        date_envoi : jour ou le colis est ou sera remis au transporteur, au format
        ISO 8601 UTC (« 2026-03-30T10:00:00Z »). Etsy ignore sans rien dire une date mal ecrite."""
        donnees = {"tracking_code": numero, "carrier_name": transporteur}
        if date_envoi:
            donnees["ship_date"] = date_envoi
        if note and note.strip():  # message joint a la notification d'expedition recue par l'acheteur
            donnees["note_to_buyer"] = note.strip()
        return self._post(f"/shops/{self.shop_id()}/receipts/{receipt_id}/tracking", donnees)

    def shop_id(self) -> int:
        j = self._lire_jetons() or {}
        if j.get("shop_id"):
            return int(j["shop_id"])
        moi = self._get("/users/me")
        if not moi.get("shop_id"):
            raise ErreurEtsy("Etsy n'a renvoyé aucune boutique pour ce compte.")
        self._maj_jetons(shop_id=moi["shop_id"], user_id=moi.get("user_id"))
        return int(moi["shop_id"])

    def commandes_a_expedier(self) -> list[dict]:
        """Commandes payees, non expediees, non annulees (lecture seule)."""
        sid = self.shop_id()
        toutes: list[dict] = []
        debut = 0
        while True:
            page = self._get(
                f"/shops/{sid}/receipts",
                {
                    "was_paid": "true",
                    "was_shipped": "false",
                    "was_canceled": "false",
                    "limit": 100,
                    "offset": debut,
                },
            )
            lot = page.get("results", [])
            toutes.extend(lot)
            debut += len(lot)
            if not lot or debut >= int(page.get("count", 0)) or debut >= 2000:
                break
        return toutes

    def commandes_expediees_recentes(self, nombre: int = 20) -> list[dict]:
        """Dernieres commandes deja expediees (lecture seule), pour le banc d'essai."""
        sid = self.shop_id()
        page = self._get(
            f"/shops/{sid}/receipts",
            {
                "was_paid": "true",
                "was_shipped": "true",
                "was_canceled": "false",
                "limit": max(1, min(int(nombre), 100)),
                "offset": 0,
                "sort_on": "created",
                "sort_order": "desc",
            },
        )
        return page.get("results", [])

    def commande(self, receipt_id: int) -> dict:
        """Une commande precise (lecture seule)."""
        return self._get(f"/shops/{self.shop_id()}/receipts/{int(receipt_id)}")

    def paiements(self, receipt_id: int) -> dict:
        """Paiement(s) d'une commande (lecture seule) : montants et devises acheteur/boutique."""
        return self._get(f"/shops/{self.shop_id()}/receipts/{int(receipt_id)}/payments")

    # ---------- fiches produits (droits listings_r / listings_w / listings_d) ----------
    def _requete(self, methode: str, chemin: str, *, params=None, data=None, json_=None, files=None) -> dict:
        """Appel qui peut modifier la boutique : seuls les clics de Mehdi y menent (page Produits)."""
        j = self._lire_jetons()
        if not j:
            raise NonConnecte("Pas de connexion Etsy enregistrée.")
        if j.get("expire_a", 0) < time.time() + 120:
            self._rafraichir()
        for essai in (1, 2, 3):
            j = self._lire_jetons()
            r = httpx.request(methode, API + chemin, params=params, data=data, json=json_, files=files,
                              headers={**self._entetes_cle(), "Authorization": f"Bearer {j['access_token']}"},
                              timeout=60)
            if r.status_code == 401 and essai == 1:
                self._rafraichir()
                continue
            if r.status_code == 429 and essai < 3:
                time.sleep(1.5)
                continue
            break
        if r.status_code not in (200, 201, 204):
            raise ErreurEtsy(f"Etsy a répondu {r.status_code} sur {chemin} : {r.text[:300]}")
        return r.json() if r.content else {}

    def annonces_boutique(self) -> list[dict]:
        """Toutes les annonces de la boutique (en ligne, brouillons, desactivees, epuisees, expirees),
        avec photos et variantes (lecture seule)."""
        sid = self.shop_id()
        toutes: list[dict] = []
        for etat in ("active", "draft", "inactive", "sold_out", "expired"):
            debut = 0
            while True:
                page = self._get(f"/shops/{sid}/listings", {"state": etat, "limit": 100, "offset": debut,
                                                             "includes": "Images,Inventory"})
                lot = page.get("results", [])
                toutes.extend(lot)
                debut += len(lot)
                if not lot or debut >= int(page.get("count", 0)) or debut >= 1000:
                    break
        return toutes

    def annonce_complete(self, listing_id: int) -> dict:
        """Une annonce relue apres publication : champs, photos et variantes."""
        a = self._get(f"/listings/{int(listing_id)}", {"includes": "Images"})
        a["inventory"] = self._get(f"/listings/{int(listing_id)}/inventory")
        return a

    def creer_brouillon(self, donnees: dict) -> dict:
        """Cree une annonce en brouillon sur Etsy (gratuit, invisible des acheteurs)."""
        return self._requete("POST", f"/shops/{self.shop_id()}/listings", data=donnees)

    def modifier_annonce(self, listing_id: int, donnees: dict) -> dict:
        """Modifie une annonce. state=active met en vente (frais de mise en vente d'Etsy pour un brouillon)."""
        return self._requete("PATCH", f"/shops/{self.shop_id()}/listings/{int(listing_id)}", data=donnees)

    def supprimer_annonce(self, listing_id: int) -> None:
        self._requete("DELETE", f"/listings/{int(listing_id)}")

    def maj_inventaire(self, listing_id: int, corps: dict) -> dict:
        """Remplace les variantes (prix, stock, SKU) de l'annonce."""
        return self._requete("PUT", f"/listings/{int(listing_id)}/inventory", json_=corps)

    def envoyer_photo(self, listing_id: int, chemin: str) -> dict:
        with open(chemin, "rb") as f:
            contenu = f.read()
        nom = os.path.basename(chemin)
        return self._requete("POST", f"/shops/{self.shop_id()}/listings/{int(listing_id)}/images",
                             files={"image": (nom, contenu, "image/png" if nom.lower().endswith(".png") else "image/jpeg")})

    def supprimer_photo(self, listing_id: int, image_id: int) -> None:
        self._requete("DELETE", f"/shops/{self.shop_id()}/listings/{int(listing_id)}/images/{int(image_id)}")

    def reglages_boutique(self) -> dict:
        """Ce que les fiches choisissent dans des listes : profils de livraison, politiques de retour,
        sections, profils de preparation (delais)."""
        sid = self.shop_id()
        def lire(chemin):
            try:
                return self._get(f"/shops/{sid}/{chemin}").get("results", [])
            except Exception:  # noqa: BLE001
                return []
        return {"livraison": lire("shipping-profiles"), "retours": lire("policies/return"),
                "sections": lire("sections"), "preparation": lire("readiness-state-definitions")}

    def categories(self) -> list[dict]:
        """Arbre des categories vendeur d'Etsy (lecture seule, public)."""
        return self._get("/seller-taxonomy/nodes").get("results", [])

    def annonces_actives(self) -> list[dict]:
        """Annonces actives de la boutique (lecture seule)."""
        sid = self.shop_id()
        page = self._get(f"/shops/{sid}/listings/active", {"limit": 100})
        return page.get("results", [])

    def annonce(self, listing_id: int) -> dict:
        """Une annonce avec ses variantes (lecture seule)."""
        return self._get(f"/listings/{int(listing_id)}", {"includes": "Inventory"})

    def commandes_recentes(self, nombre: int = 200) -> list[dict]:
        """Dernieres commandes payees, expediees ou non (lecture seule)."""
        sid = self.shop_id()
        toutes: list[dict] = []
        while len(toutes) < nombre:
            page = self._get(f"/shops/{sid}/receipts", {
                "was_paid": "true", "limit": 100, "offset": len(toutes),
                "sort_on": "created", "sort_order": "desc"})
            lot = page.get("results", [])
            toutes.extend(lot)
            if len(lot) < 100:
                break
        return toutes[:nombre]
