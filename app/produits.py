"""Page Produits : liste des fiches + panneau lateral (proposition B), creation pas a pas.

Branche par produits.installer(main), apres gestion.installer (qui fournit page_cadre, mg, pret).
Rien n'est envoye a Etsy sans un clic : « Publier les modifications », « Creer sur Etsy »,
« Mettre en vente », « Desactiver », « Supprimer ».
"""
from __future__ import annotations

import datetime as dt
import re
import threading
from pathlib import Path
from urllib.parse import parse_qs, urlencode

from fastapi import Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse

from . import base as B
from . import catalogue as C
from . import photos as P

FILTRE_DEFAUT = "active"   # la page s'ouvre sur les fiches en ligne (choix de Mehdi)
FILTRES = [("toutes", "Toutes"), ("active", "En ligne"), ("draft", "Brouillons"), ("inactive", "Désactivées"),
           ("autres", "Épuisées, expirées"), ("modifiees", "Modifiées"), ("stock_bas", "Stock bas")]
ONGLETS = [("contenu", "Contenu"), ("prix", "Prix et stock"), ("photos", "Photos"), ("livraison", "Livraison")]
ETAPES = [("photos", "Photos"), ("titre", "Titre"), ("description", "Description"), ("prix", "Prix et variations"),
          ("tags", "Tags et matériaux"), ("livraison", "Livraison et catégorie"), ("verification", "Vérification")]
STOCK_BAS = 3
EXTENSIONS_PHOTO = {".jpg", ".jpeg", ".png", ".gif"}
# Champs repris de l'annonce choisie comme modele pour une fiche nouvelle (tout sauf textes et photos)
REPRIS_DU_MODELE = ("livraison", "retours", "section", "categorie", "preparation", "who_made", "when_made",
                    "materiaux", "poids", "unite_poids", "longueur", "largeur", "hauteur", "unite_dim", "proprietes")


def telecharger(url: str) -> bytes:
    """Photo Etsy (adresse publique du CDN d'Etsy). Remplacee dans les tests."""
    import httpx
    if not url.startswith("https://"):
        raise ValueError("adresse de photo absente")
    r = httpx.get(url, timeout=20, follow_redirects=True)
    r.raise_for_status()
    return r.content


def installer(M) -> None:
    app, E = M.app, M.E
    dossier_photos = M.DOSSIER_EXPORTS / "produits"
    etat = {"cat": None, "lu": False, "lu_le": None, "reglages": {}, "categories": {}, "verrou": threading.Lock()}

    def cat() -> C.Catalogue:
        if etat["cat"] is None or etat["cat"].base is not E.base:
            etat["cat"] = C.Catalogue(E.base)
        return etat["cat"]

    def journal(texte: str) -> None:
        E.base.journal("produit", texte)

    def noms_categories() -> dict:
        """{taxonomy_id: « Maison > Decoration > ... »}, lu une fois par lancement de l'outil."""
        if not etat["categories"]:
            noms, chemins = {}, {}
            def parcourir(noeuds):
                for n in noeuds or []:
                    noms[n["id"]] = n.get("name") or str(n["id"])
                    chemins[n["id"]] = n.get("full_path_taxonomy_ids") or [n["id"]]
                    parcourir(n.get("children"))
            try:
                parcourir(E.etsy.categories())
            except Exception:  # noqa: BLE001
                return {}
            etat["categories"] = {i: " › ".join(noms.get(x, str(x)) for x in p) for i, p in chemins.items()}
        return etat["categories"]

    def relire() -> None:
        with etat["verrou"]:
            n, nouvelles = cat().enregistrer_lecture(E.etsy.annonces_boutique())
            etat["reglages"] = E.etsy.reglages_boutique()
            noms_categories()
            etat["lu"], etat["lu_le"] = True, dt.datetime.now().strftime("%d/%m à %H:%M")
            journal(f"{n} fiche(s) lue(s) sur Etsy, dont {nouvelles} nouvelle(s)")

    def ventes_30j() -> dict:
        ventes: dict = {}
        limite = dt.date.today() - dt.timedelta(days=30)
        try:
            lignes = M.mg().lignes_commandes()
        except Exception:  # noqa: BLE001
            return ventes
        for l in lignes:
            try:
                if dt.datetime.strptime(l["fiche"].get("date_commande", ""), "%d/%m/%Y").date() < limite:
                    continue
            except ValueError:
                continue
            for a in l["fiche"].get("articles") or []:
                ventes[a.get("listing_id")] = ventes.get(a.get("listing_id"), 0) + int(a.get("quantite") or 0)
        return ventes

    def listes(f: dict | None, fiches: list[dict]) -> dict:
        """Choix proposes dans les listes deroulantes de la fiche."""
        r = etat["reglages"]
        cats = noms_categories() if etat["lu"] else {}
        utilisees = {x["categorie"] for x in fiches if x.get("categorie")} | ({f["categorie"]} if f and f.get("categorie") else set())
        return {
            "livraison": [(p["shipping_profile_id"], p.get("title") or str(p["shipping_profile_id"])) for p in r.get("livraison") or [] if p.get("shipping_profile_id") and not p.get("is_deleted")],
            "retours": [(p["return_policy_id"], ("Retours acceptés" if p.get("accepts_returns") else "Pas de retour") + (f", {p['return_deadline']} jours" if p.get("accepts_returns") and p.get("return_deadline") else "") + (", échanges acceptés" if p.get("accepts_exchanges") else "")) for p in r.get("retours") or [] if p.get("return_policy_id")],
            "sections": [(p["shop_section_id"], p.get("title") or "") for p in r.get("sections") or [] if p.get("shop_section_id")],
            "preparation": [(p["readiness_state_id"], p.get("processing_days_display_label") or f"{p.get('min_processing_days')} à {p.get('max_processing_days')} jours") for p in r.get("preparation") or [] if p.get("readiness_state_id")],
            "categories": sorted(((i, cats.get(i, f"Catégorie {i}")) for i in utilisees), key=lambda x: x[1]),
            "qui": list(C.QUI.items()), "quand": [(k, C.QUAND_LIBELLES[k]) for k in C.QUAND],
            "unites_poids": [(u, u) for u in C.UNITES_POIDS], "unites_dim": [(u, u) for u in C.UNITES_DIM],
        }

    # ----- nom et photo montres dans les commandes, par variante -----
    def index_photos() -> dict:
        """Variantes et photos Etsy de chaque annonce, et reglages par variante. Refait apres toute ecriture en base."""
        if etat.get("index_g") != B.GENERATION[0] or etat.get("index") is None:
            annonces = {}
            for r in cat().toutes():
                if r["listing_id"] and r["brut"]:
                    d = C.depuis_etsy(r["brut"])
                    annonces[r["listing_id"]] = {"lignes": [l["valeurs"] for l in d["lignes"]], "proprietes": d["proprietes"],
                                                 "titre": r["brut"].get("title") or "", "images": r["brut"].get("images") or []}
            etat["index"] = {"annonces": annonces, "choix": cat().choix_photos()}
            etat["index_g"] = B.GENERATION[0]
        return etat["index"]

    def infos_article(listing_id, variations) -> dict | None:
        """{"photo": cle « f-… » ou None, "nom": nom dans les commandes} pour un article commande, ou None."""
        try:
            lid = int(listing_id)
            idx = index_photos()
        except Exception:  # noqa: BLE001  (pas de base, numero absent : l'ancien module prend le relais)
            return None
        a = idx["annonces"].get(lid)
        combo = C.combinaison_article(a["lignes"], variations, a["proprietes"]) if a else None
        reg = idx["choix"].get((lid, combo)) if combo is not None else None
        if not reg:
            return None
        return {"photo": reg["photo"] if reg["photo"] and P.fichier(reg["photo"]) else None, "nom": reg["nom"]}

    P.infos_fiche = infos_article

    def photos_commandes(f: dict | None) -> dict | None:
        """Tableau « Dans les commandes » : une ligne par variante de l'annonce Etsy (produit, variation,
        socle), avec son nom et sa photo dans les commandes, et les photos Etsy proposees."""
        if not f or not f.get("listing_id"):
            return None
        a = index_photos()["annonces"].get(f["listing_id"])
        if not a:
            return None
        choix = index_photos()["choix"]
        i_socle = next((i for i, n in enumerate(a["proprietes"]) if "socle" in n.lower() or "stand" in n.lower()), None)
        courts = P.libelles_courts()
        lignes, vues = [], set()
        for valeurs in a["lignes"]:
            combo = C.combinaison(valeurs)
            if combo in vues:
                continue
            vues.add(combo)
            reg = choix.get((f["listing_id"], combo)) or {"photo": None, "nom": ""}
            ancienne = P.cle_article(f["listing_id"], a["titre"], list(zip(a["proprietes"], valeurs)))
            photo = reg["photo"] if reg["photo"] and P.fichier(reg["photo"]) else None
            source = "choisie" if photo else None
            if not photo and ancienne and P.fichier(ancienne):
                photo, source = ancienne, "ancienne"
            lignes.append({"combinaison": combo, "libelle": ", ".join(valeurs) or "toutes les commandes",
                           "variation": " · ".join(v for i, v in enumerate(valeurs) if i != i_socle),
                           "socle": valeurs[i_socle] if i_socle is not None and i_socle < len(valeurs) else "",
                           "nom": reg["nom"] or " ".join(x for x in (courts.get(ancienne) or "", P.socle_de(list(zip(a["proprietes"], valeurs)))) if x) if courts.get(ancienne) else reg["nom"],
                           "photo": photo, "source": source,
                           "choisie": (reg["photo"] or "")[2:]})
        images = [{"id": str(i["listing_image_id"]), "petite": i.get("url_170x135") or i.get("url_570xN") or ""}
                  for i in a["images"] if i.get("listing_image_id")]
        return {"produit": a["titre"], "socle": i_socle is not None, "lignes": lignes, "images": images}

    def toutes_les_fiches() -> list[dict]:
        ventes = ventes_30j()
        fiches = []
        for r in cat().toutes():
            f = C.effective(r)
            f["ventes"] = ventes.get(f["listing_id"], 0) if f["listing_id"] else 0
            fiches.append(f)
        return fiches

    def garde(f: dict, filtre: str) -> bool:
        if filtre == "active": return f["etat"] == "active"
        if filtre == "draft": return f["etat"] in ("draft", "local")
        if filtre == "inactive": return f["etat"] == "inactive"
        if filtre == "autres": return f["etat"] in ("sold_out", "expired")
        if filtre == "modifiees": return bool(f["nb_modifs"]) or f["nouvelle"]
        if filtre == "stock_bas": return f["etat"] == "active" and f["stock"] <= STOCK_BAS
        return True

    def lien(**params) -> str:
        # valeurs par defaut absentes de l'adresse : filtre « En ligne », onglet Contenu
        return "/produits?" + urlencode({k: v for k, v in params.items()
                                         if v not in (None, "", 0) and not (k == "filtre" and v == FILTRE_DEFAUT) and not (k == "o" and v == "contenu")})

    # ----- liste + panneau -----
    @app.get("/produits", response_class=HTMLResponse)
    def page_produits(request: Request, q: str = "", filtre: str = FILTRE_DEFAUT, f: int = 0, o: str = "contenu"):
        if not M.pret():
            return RedirectResponse("/commandes", status_code=303)
        partiel = request.query_params.get("partiel") == "1"
        if not partiel and not etat["lu"] and E.etsy.est_connecte():
            try:
                relire()
            except Exception as e:  # noqa: BLE001
                E.erreur = f"Lecture des fiches sur Etsy impossible : {e}"
        fiches = toutes_les_fiches()
        nb = {k: sum(garde(x, k) for x in fiches) for k, _ in FILTRES}
        visibles = [x for x in fiches if garde(x, filtre)]
        if q:
            mots = q.lower().split()
            visibles = [x for x in visibles if all(m in (x["titre"] + " " + " ".join(x["tags"])).lower() for m in mots)]
        visibles.sort(key=lambda x: (not x["nouvelle"], -x["ventes"], x["titre"].lower()))
        choisie = next((x for x in fiches if x["id"] == f), None)
        if o not in dict(ONGLETS):
            o = "contenu"
        return M.page_cadre(request, "produits.html", "produits", fiches=visibles, nb=nb, filtres=FILTRES, filtre=filtre, q=q,
                            choisie=choisie, onglet=o, onglets=ONGLETS, listes=listes(choisie, fiches), lien=lien,
                            lu_le=etat["lu_le"], droits_manquants=E.etsy.droits_manquants(), stock_bas=STOCK_BAS,
                            photos_commandes=photos_commandes(choisie) if o == "photos" else None,
                            C=C, vivante=True)

    @app.post("/produits/relire")
    async def relire_produits(request: Request):
        try:
            relire()
            E.message = "Fiches relues sur Etsy."
        except Exception as e:  # noqa: BLE001
            E.erreur = f"Lecture des fiches sur Etsy impossible : {e}"
        return RedirectResponse(await retour(request, "/produits"), status_code=303)

    async def formulaire(request: Request) -> dict:
        return {k: v[-1] for k, v in parse_qs((await request.body()).decode("utf-8"), keep_blank_values=True).items()}

    async def retour(request: Request, defaut: str) -> str:
        r = request.query_params.get("retour") or ""
        return r if r.startswith("/produits") else defaut

    def fiche_ou_404(fid: int):
        r = cat().une(fid)
        if not r:
            return None, JSONResponse({"ok": False, "erreur": "Fiche inconnue."}, status_code=404)
        return r, None

    # ----- enregistrement champ par champ (rien ne part sur Etsy) -----
    @app.post("/produits/fiche/{fid}/auto")
    async def enregistrer_fiche(request: Request, fid: int):
        r, err = fiche_ou_404(fid)
        if err:
            return err
        champs = C.lire_formulaire(await formulaire(request), C.effective(r))
        modifs = C.appliquer(r, champs)
        cat().maj(fid, modifs=modifs)
        f = C.effective(cat().une(fid))
        return JSONResponse({"ok": True, "nb_modifs": f["nb_modifs"], "problemes": f["problemes"]})

    # ----- photos -----
    @app.post("/produits/fiche/{fid}/photo")
    async def ajouter_photo(request: Request, fid: int, nom: str = ""):
        r, err = fiche_ou_404(fid)
        if err:
            return err
        ext = Path(nom).suffix.lower()
        if ext not in EXTENSIONS_PHOTO:
            return JSONResponse({"ok": False, "erreur": "Photo en JPG, PNG ou GIF seulement."}, status_code=400)
        if int(request.headers.get("content-length") or 0) > C.PHOTO_MAX_OCTETS:
            return JSONResponse({"ok": False, "erreur": "Photo trop lourde : 20 Mo au plus."}, status_code=413)
        donnees = await request.body()
        if not donnees or len(donnees) > C.PHOTO_MAX_OCTETS:
            return JSONResponse({"ok": False, "erreur": "Photo vide ou trop lourde (20 Mo au plus)."}, status_code=400)
        f = C.effective(r)
        if len(f["photos"]) >= C.PHOTOS_MAX:
            return JSONResponse({"ok": False, "erreur": f"{C.PHOTOS_MAX} photos au plus."}, status_code=400)
        propre = re.sub(r"[^\w.\-]", "_", Path(nom).stem)[:60] or "photo"
        d = dossier_photos / str(fid)
        d.mkdir(parents=True, exist_ok=True)
        cible = d / f"{dt.datetime.now():%Y%m%d-%H%M%S%f}-{propre}{ext}"
        cible.write_bytes(donnees)
        cat().maj(fid, modifs=C.appliquer(r, {"photos": f["photos"] + [f"l:{cible.name}"]}))
        return JSONResponse({"ok": True})

    @app.post("/produits/fiche/{fid}/photo-commande")
    async def regler_variante(request: Request, fid: int):
        """Nom et/ou photo d'une variante dans les commandes. Photo = une photo Etsy de l'annonce, copiee
        dans photos/fiches pour s'afficher sans connexion. Rien ne change sur Etsy."""
        r, err = fiche_ou_404(fid)
        if err:
            return err
        form = await formulaire(request)
        pc = photos_commandes(C.effective(r))
        ligne = next((l for l in (pc or {}).get("lignes", []) if l["combinaison"] == form.get("combinaison", "")), None)
        if not ligne:
            return JSONResponse({"ok": False, "erreur": "Variante inconnue."}, status_code=400)
        if "nom" in form:
            cat().regler_variante(r["listing_id"], ligne["combinaison"], nom=form["nom"][:60])
        if "image" not in form:
            return JSONResponse({"ok": True})
        image = form["image"]
        if not image:
            cat().regler_variante(r["listing_id"], ligne["combinaison"], photo=("aucune", None))
            return JSONResponse({"ok": True})
        brute = next((i for i in index_photos()["annonces"][r["listing_id"]]["images"] if str(i.get("listing_image_id")) == image), None)
        if not brute:
            return JSONResponse({"ok": False, "erreur": "Photo inconnue sur cette annonce."}, status_code=400)
        if not P.fichier(f"f-{image}"):
            try:
                contenu = telecharger(brute.get("url_570xN") or brute.get("url_fullxfull") or "")
            except Exception as e:  # noqa: BLE001
                return JSONResponse({"ok": False, "erreur": f"Photo non téléchargée depuis Etsy : {e}"}, status_code=502)
            if not P.enregistrer_fiche(image, contenu):
                return JSONResponse({"ok": False, "erreur": "Etsy n'a pas renvoyé une image JPG, PNG ou WebP."}, status_code=502)
        cat().regler_variante(r["listing_id"], ligne["combinaison"], photo=("etsy", int(image)))
        return JSONResponse({"ok": True})

    @app.post("/produits/fiche/{fid}/photo-commande/import")
    async def importer_photo_variante(request: Request, fid: int, combinaison: str = ""):
        """Photo importee (absente des photos de l'annonce) pour une variante dans les commandes."""
        r, err = fiche_ou_404(fid)
        if err:
            return err
        pc = photos_commandes(C.effective(r))
        if not any(l["combinaison"] == combinaison for l in (pc or {}).get("lignes", [])):
            return JSONResponse({"ok": False, "erreur": "Variante inconnue."}, status_code=400)
        contenu = await request.body()
        if not contenu or len(contenu) > 20 * 1024 * 1024:
            return JSONResponse({"ok": False, "erreur": "Photo vide ou trop lourde (20 Mo au plus)."}, status_code=400)
        nom = f"i-{dt.datetime.now():%Y%m%d-%H%M%S%f}"
        if not P.enregistrer_fiche(nom, contenu):
            return JSONResponse({"ok": False, "erreur": "Ce fichier n'est pas une image JPG, PNG ou WebP."}, status_code=400)
        cat().regler_variante(r["listing_id"], combinaison, photo=("fichier", nom))
        return JSONResponse({"ok": True})

    @app.get("/produits/annonce/{listing_id}")
    def aller_annonce(listing_id: int):
        """Depuis une commande : ouvre la fiche de l'annonce sur l'onglet Photos."""
        r = next((x for x in cat().toutes() if x["listing_id"] == listing_id), None)
        return RedirectResponse(f"/produits?f={r['id']}&o=photos" if r else "/produits", status_code=303)

    @app.post("/produits/fiche/{fid}/photos")
    async def ranger_photos(request: Request, fid: int):
        r, err = fiche_ou_404(fid)
        if err:
            return err
        form = await formulaire(request)
        jetons = list(C.effective(r)["photos"])
        t, action = form.get("jeton", ""), form.get("action", "")
        if t in jetons:
            i = jetons.index(t)
            if action == "retirer":
                jetons.pop(i)
            elif action == "gauche" and i > 0:
                jetons[i - 1], jetons[i] = jetons[i], jetons[i - 1]
            elif action == "droite" and i < len(jetons) - 1:
                jetons[i + 1], jetons[i] = jetons[i], jetons[i + 1]
            elif action == "premiere":
                jetons.insert(0, jetons.pop(i))
            cat().maj(fid, modifs=C.appliquer(r, {"photos": jetons}))
        return JSONResponse({"ok": True})

    @app.get("/produits/photo/{fid}/{nom}")
    def voir_photo(fid: int, nom: str):
        chemin = dossier_photos / str(fid) / Path(nom).name
        if not chemin.is_file():
            return HTMLResponse("Photo introuvable.", status_code=404)
        return FileResponse(chemin)

    # ----- actions qui touchent Etsy (un clic de Mehdi chacune) -----
    @app.post("/produits/fiche/{fid}/publier")
    async def publier_fiche(request: Request, fid: int):
        form = await formulaire(request)
        vente = form.get("mettre_en_vente") == "1"
        r = cat().une(fid)
        vers = await retour(request, lien(f=fid))
        if r and not r.get("listing_id"):
            vers = lien(f=fid)   # fiche nouvelle creee : on la retrouve dans la liste
        try:
            E.message = C.publier(cat(), E.etsy, fid, dossier_photos, mettre_en_vente=vente, journal=journal)
        except C.Publication as e:
            E.erreur = str(e)
            if r and not r.get("listing_id") and not cat().une(fid).get("listing_id"):
                vers = f"/produits/creer/{fid}?etape=verification"
        return RedirectResponse(vers, status_code=303)

    @app.post("/produits/fiche/{fid}/etat")
    async def changer_etat(request: Request, fid: int):
        form = await formulaire(request)
        r = cat().une(fid)
        vers = await retour(request, lien(f=fid))
        if not r or not r.get("listing_id") or form.get("etat") not in ("active", "inactive"):
            E.erreur = "Action impossible sur cette fiche."
            return RedirectResponse(vers, status_code=303)
        f = C.effective(r)
        try:
            E.etsy.modifier_annonce(r["listing_id"], {"state": form["etat"]})
            texte = "mise en vente" if form["etat"] == "active" else "désactivée"
            journal(f"Fiche « {f['titre'][:60]} » {texte} sur Etsy")
            E.message = f"Fiche {texte} sur Etsy."
            try:
                cat().maj(fid, brut=E.etsy.annonce_complete(r["listing_id"]))
            except Exception:  # noqa: BLE001
                pass
        except Exception as e:  # noqa: BLE001
            E.erreur = f"Etsy a refusé : {e}"
        return RedirectResponse(vers, status_code=303)

    @app.post("/produits/fiche/{fid}/annuler")
    async def annuler_modifs(request: Request, fid: int):
        r = cat().une(fid)
        if r and r.get("listing_id"):
            cat().maj(fid, modifs={}, erreur=None)
            E.message = "Modifications annulées : la fiche est revenue à ce qui est sur Etsy."
        return RedirectResponse(await retour(request, lien(f=fid)), status_code=303)

    @app.post("/produits/fiche/{fid}/supprimer")
    async def supprimer_fiche(request: Request, fid: int):
        r = cat().une(fid)
        if not r:
            return RedirectResponse("/produits", status_code=303)
        f = C.effective(r)
        if r.get("listing_id"):
            try:
                E.etsy.supprimer_annonce(r["listing_id"])
            except Exception as e:  # noqa: BLE001
                E.erreur = f"Etsy a refusé la suppression : {e}"
                return RedirectResponse(lien(f=fid), status_code=303)
            journal(f"Fiche « {f['titre'][:60]} » supprimée sur Etsy (annonce {r['listing_id']})")
            E.message = "Fiche supprimée sur Etsy."
        else:
            journal(f"Brouillon « {f['titre'][:60] or 'sans titre'} » retiré de l'outil")
            E.message = "Brouillon retiré de l'outil. Ses photos restent dans exports\\produits."
        cat().supprimer(fid)
        return RedirectResponse("/produits", status_code=303)

    # ----- creation -----
    @app.get("/produits/nouvelle", response_class=HTMLResponse)
    def page_nouvelle(request: Request):
        if not M.pret():
            return RedirectResponse("/commandes", status_code=303)
        modeles = [x for x in toutes_les_fiches() if x["listing_id"]]
        modeles.sort(key=lambda x: (-x["ventes"], x["titre"].lower()))
        return M.page_cadre(request, "produit_nouvelle.html", "produits", modeles=modeles)

    @app.post("/produits/nouvelle")
    async def creer_fiche(request: Request):
        form = await formulaire(request)
        modifs: dict = {}
        m = cat().une(int(form["modele"])) if form.get("modele", "").isdigit() else None
        if m and m.get("brut"):
            base = C.depuis_etsy(m["brut"])
            modifs = {k: base[k] for k in REPRIS_DU_MODELE}
            modifs["lignes"] = [{**l, "sku": "", "quantite": 0} for l in base["lignes"]]
            modifs["_refs"] = C._ref_proprietes(m["brut"])
            modifs["_modele"] = base["titre"]
        fid = cat().creer_locale(modifs)
        journal("Nouvelle fiche commencée" + (f" sur le modèle de « {modifs['_modele'][:60]} »" if m else ""))
        return RedirectResponse(f"/produits/creer/{fid}?etape=photos", status_code=303)

    @app.get("/produits/creer/{fid}", response_class=HTMLResponse)
    def page_creer(request: Request, fid: int, etape: str = "photos"):
        r = cat().une(fid)
        if not r:
            return RedirectResponse("/produits", status_code=303)
        if r.get("listing_id"):   # deja creee sur Etsy : elle se modifie dans le panneau
            return RedirectResponse(lien(f=fid), status_code=303)
        cles = [k for k, _ in ETAPES]
        if etape not in cles:
            etape = "photos"
        i = cles.index(etape)
        f = C.effective(r)
        return M.page_cadre(request, "produit_creer.html", "produits", f=f, etape=etape, etapes=ETAPES, i=i,
                            precedente=cles[i - 1] if i else None, suivante=cles[i + 1] if i < len(cles) - 1 else None,
                            listes=listes(f, toutes_les_fiches()), modele=(r["modifs"] or {}).get("_modele"), C=C,
                            vivante=True)

    M.relire_produits = relire
