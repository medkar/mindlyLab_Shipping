"""Outil d'expedition Etsy Mindly Lab - interface locale.

Etape 1 : connexion Etsy et affichage des commandes a expedier (lecture seule).
Etape 2 : analyse des adresses par IA, fiche modifiable, validation.
Lancement : lancer.bat (ou `python -m app.main` depuis ce dossier).
"""
from __future__ import annotations

import datetime as dt
import re
import sys
import threading
from pathlib import Path
from urllib.parse import parse_qs

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import analyse, certificat, coliship, config, etapes, etiquettes, fiche, lots, navigateur, photos, proforma, regles, telechargements, vue
from . import base as base_donnees
from .base import Base, fausse
from .etsy import ErreurEtsy, Etsy, NonConnecte

ICI = Path(__file__).parent
URL_INTERFACE = f"http://localhost:{config.PORT_INTERFACE}/"
URL_COMMANDES = URL_INTERFACE + "commandes"  # page des commandes à expédier

app = FastAPI(title="Expéditions Mindly Lab", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=ICI / "static"), name="static")
gabarits = Jinja2Templates(directory=ICI / "templates")
# Numero de version ajoute a l'adresse de la feuille de style, pour que le navigateur
# ne garde pas une ancienne version en memoire apres une mise a jour.
gabarits.env.globals["v"] = int((ICI / "static" / "style.css").stat().st_mtime)
gabarits.env.globals["v_icone"] = int((ICI / "static" / "favicon.ico").stat().st_mtime)


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    """Icone de l'onglet : le logo violet (copie de mindly.ico ; l'atelier a le meme en vert, demande de Mehdi le 13 decembre)."""
    return FileResponse(ICI / "static" / "favicon.ico", media_type="image/x-icon")


class Etat:
    cfg: config.Config | None = None
    erreur_config: str | None = None
    etsy: Etsy | None = None
    base: Base | None = None
    deja_recupere = False  # recuperation automatique a l'ouverture
    message: str | None = None
    erreur: str | None = None
    derniere_recup: str | None = None
    dernier_export: dict | None = None  # dernier fichier Coliship genere pendant cette session
    dernier_lot: dict | None = None     # dernier lot Delivengo ou Colissimo Pro prepare
    deja_traitees: list | None = None   # commandes cochees ignorees par « Tout traiter » car deja faites
    analyse_en_cours = False
    version = 0  # augmente quand l'analyse a change des donnees
    verrou = threading.Lock()


E = Etat()


def demarrer_etat() -> None:
    try:
        E.cfg = config.charger()
    except config.ErreurConfig as e:
        E.erreur_config = str(e)
        return
    E.etsy = Etsy(E.cfg)
    E.base = Base(E.cfg.fichier_base)
    E.base.initialiser()


# ---------- recuperation Etsy ----------
def recuperer(emails: bool = True) -> None:
    """Lit les commandes a expedier sur Etsy et met la base a jour."""
    assert E.etsy and E.base
    bruts = E.etsy.commandes_a_expedier()
    fiches = [(fiche.construire(b), b) for b in bruts]
    nouvelles, total = E.base.enregistrer_recuperation(fiches)
    E.base.journal("recuperation", f"{total} commande(s) à expédier, dont {nouvelles} nouvelle(s)")
    E.derniere_recup = dt.datetime.now().strftime("%d/%m/%Y à %H:%M")
    E.message = f"{total} commande(s) à expédier sur Etsy, dont {nouvelles} nouvelle(s)."
    E.erreur = None
    lancer_analyse()
    if emails:
        relever_emails()
    apres_recuperation()


def apres_recuperation() -> None:
    """Remplacee par gestion.installer : relit en fond les dernieres commandes (onglets Expediees, Annulees)."""


def relever_emails() -> None:
    """Remplacee par gestion.installer : confie a Claude la lecture des e-mails manquants."""


def relever_messages() -> bool:
    """Remplacee par gestion.installer : une fenetre Claude releve les messages et les e-mails manquants."""
    return False


# ---------- analyse des adresses ----------
def _a_analyser(c: dict, forcer: bool) -> bool:
    if c["adresse"] or c["statut"] in vue.STATUTS_FIGES:
        return False
    if c["fiche"].get("service") == "non_traite":
        return False
    return forcer or not c["erreur_analyse"]


def lancer_analyse(ids: list[int] | None = None) -> None:
    """Analyse en arriere-plan les commandes sans adresse decoupee."""
    assert E.base
    with E.verrou:
        if E.analyse_en_cours:
            return
        if ids is None:
            cibles = [c for c in E.base.commandes_a_expedier() if _a_analyser(c, False)]
        else:
            cibles = [c for c in (E.base.commande(i) for i in ids) if c]
        if not cibles:
            return
        E.analyse_en_cours = True
    threading.Thread(target=_analyser, args=(cibles,), daemon=True).start()


def _analyser(cibles: list[dict]) -> None:
    def sur_resultat(f: dict, adresse: dict | None, erreur: str | None) -> None:
        rid = f["etsy_receipt_id"]
        if adresse:
            E.base.maj(rid, adresse=adresse, adresse_ia=adresse,
                       adresse_source="ia", erreur_analyse=None)
            E.base.journal("analyse", "Adresse découpée par l'IA", rid)
        else:
            E.base.maj(rid, erreur_analyse=erreur)
            E.base.journal("analyse", f"Échec : {erreur}", rid)
        E.version += 1

    try:
        analyse.analyser_chacune([c["fiche"] for c in cibles], E.cfg.dossier,
                                 E.cfg.modele_ia, sur_resultat)
    finally:
        E.analyse_en_cours = False
        E.version += 1


# ---------- pages ----------
def _page(request: Request, partiel: bool = False, **ctx) -> HTMLResponse:
    base = {"message": E.message, "erreur": E.erreur, "derniere_recup": E.derniere_recup,
            "analyse_en_cours": E.analyse_en_cours, "version": E.version, "signature": signature()}
    base.update(ctx)
    if not partiel:   # la page partielle (mise a jour en direct) laisse les bandeaux a la vraie page
        E.message = None
        E.erreur = None
    base["note_fr"], base["note_en"] = NOTE_FR, NOTE_EN
    base["menu"] = "commandes"
    return gabarits.TemplateResponse(request, "accueil.html", base)


def _prendre_deja_traitees() -> list | None:
    """La liste ne s'affiche qu'une fois, juste apres le clic sur « Tout traiter »."""
    liste, E.deja_traitees = E.deja_traitees, None
    return liste


@app.get("/commandes", response_class=HTMLResponse)
def accueil(request: Request):
    if E.erreur_config:
        return _page(request, vue="config", erreur_config=E.erreur_config)
    assert E.etsy and E.base
    if not E.etsy.est_connecte():
        return _page(request, vue="connexion", redirect_uri=E.cfg.redirect_uri)
    partiel = request.query_params.get("partiel") == "1"   # mise a jour en direct : rien de consomme
    if not E.deja_recupere and not partiel:
        E.deja_recupere = True
        try:
            recuperer()
        except NonConnecte as e:
            E.erreur = str(e)
            return _page(request, vue="connexion", redirect_uri=E.cfg.redirect_uri)
        except (ErreurEtsy, Exception) as e:  # noqa: BLE001
            E.erreur = f"Récupération impossible : {e}"
    relever_suivi()
    commandes = []
    for c in E.base.commandes_a_expedier():
        f = vue.effective(c)
        f["etape"] = etapes.etape(f)
        f["raisons"] = etapes.raisons(f) if f["etape"] == "verifier" else []
        f["rappels"] = etapes.rappels(f)
        f["attente_coliship"] = etapes.attente_coliship(f)
        commandes.append(f)
    en_retard = {f["etsy_receipt_id"] for f in coliship_en_retard(commandes)}
    if en_retard:
        ouvert = etiquettes.module_coliship_ouvert()
        for f in commandes:
            if f["etsy_receipt_id"] in en_retard:
                f["alerte_coliship"] = cause_coliship(f, ouvert)
    commandes.sort(key=lambda f: -int(f["etsy_receipt_id"]))  # plus recentes en haut de chaque colonne
    a_annuler = [f for f in commandes if f["etape"] == "annuler"]   # onglet « A annuler »
    commandes = [f for f in commandes if f["etape"] != "annuler"]
    return _page(
        request,
        partiel=partiel,
        vue="commandes",
        commandes=commandes,
        a_annuler=a_annuler,
        colonnes=etapes.colonnes(commandes),
        titres_colonnes=etapes.COLONNES,
        nb_cubes=etapes.total_cubes(etapes.a_preparer(commandes)),
        dernier_export=E.dernier_export,
        dernier_lot=E.dernier_lot,
        deja_traitees=None if partiel else _prendre_deja_traitees(),
        lots_chrome=_lots_chrome(),
        services=regles.SERVICES,
        dossier=str(E.cfg.dossier),
        impressions=a_imprimer(),
        case_planche=case_planche() if E.base else 1, cases_planche=etiquettes.CASES_PLANCHE,
        diagnostic_coliship=bool(globals().get("diagnostic_coliship_en_cours", lambda: False)()),
    )


# ---------- Coliship UE : etiquette qui ne sort pas ----------
def _age_secondes(iso: str | None) -> float:
    try:
        return (dt.datetime.now() - dt.datetime.fromisoformat(iso)).total_seconds()
    except (TypeError, ValueError):
        return 0.0


def coliship_en_retard(fiches: list[dict]) -> list[dict]:
    """Colis Coliship UE traites dont l'etiquette n'est pas sortie (numero et impression) au bout
    d'une minute. Les fausses commandes d'essai n'ont jamais d'etiquette : pas d'avertissement."""
    return [f for f in fiches if etapes.attente_coliship(f) and not fausse(f["etsy_receipt_id"])
            and _age_secondes(f.get("exporte_le")) > etapes.DELAI_COLISHIP]


def cause_coliship(f: dict, module_ouvert: bool) -> str:
    """Ce que l'outil voit de la panne, pour l'avertissement de la carte."""
    if f.get("etiquette_imprimee_le") and not f.get("n_suivi"):
        return "Étiquette imprimée, mais son numéro de colis n'a pas été retrouvé : saisis-le dans la fiche."
    if f.get("n_suivi"):
        cause = f"Étiquette créée par Coliship (n° {f['n_suivi']}), mais pas imprimée."
    elif f.get("fichier_export") and (DOSSIER_COLISHIP_SURVEILLE / f["fichier_export"]).exists():
        cause = "Le Module Coliship n'a pas pris le fichier."
    else:
        cause = "Le Module Coliship a pris le fichier, mais aucune étiquette n'est sortie."
    if not module_ouvert:
        cause += " Le Module Coliship est fermé."
    return cause + " Relance le Module Coliship, ou laisse Claude diagnostiquer et relancer (bouton en bas de la colonne)."


def noter_coliship_imprimees() -> int:
    """Coliship UE : l'etiquette est sortie quand le Module Coliship a note son numero dans
    print.json. La commande passe alors en « Suivi a envoyer »."""
    n = 0
    for c in E.base.commandes_a_expedier():
        if not c.get("n_suivi") or c.get("etiquette_imprimee_le") or c.get("suivi_envoye_le"):
            continue
        if etapes.coliship_auto(vue.effective(c)) and etiquettes.imprime_par_le_module(c["n_suivi"]):
            E.base.maj(c["etsy_receipt_id"], etiquette_imprimee_le=dt.datetime.now().isoformat(timespec="seconds"))
            E.base.journal("etiquette", f"Étiquette Coliship {c['n_suivi']} imprimée par le Module Coliship", c["etsy_receipt_id"])
            n += 1
    return n


@app.post("/commande/{rid}/imprimee")
def marquer_imprimee(rid: int):
    """Lien « Marquer comme imprimée » d'une carte : etiquette (et proforma) imprimees hors de l'outil,
    ou etiquette que l'outil ne sait pas encore lire (Delivengo)."""
    c = E.base.commande(rid) if E.base else None
    if not c:
        E.erreur = f"Commande {rid} inconnue."
        return RedirectResponse(URL_COMMANDES, status_code=303)
    maintenant = dt.datetime.now().isoformat(timespec="seconds")
    champs = {"etiquette_imprimee_le": c.get("etiquette_imprimee_le") or maintenant}
    f = vue.effective(c)
    if f.get("proforma_requise"):
        champs["proforma_imprimee_le"] = c.get("proforma_imprimee_le") or maintenant
    if f.get("mention_requise"):
        champs["mention_imprimee_le"] = c.get("mention_imprimee_le") or maintenant
    E.base.maj(rid, **champs)
    E.base.journal("etiquette", "Marquée comme imprimée à la main", rid)
    return RedirectResponse(URL_COMMANDES + f"#c{rid}", status_code=303)


@app.get("/preparation", response_class=HTMLResponse)
def preparation(request: Request):
    """Mode preparation : ce qu'il faut sortir du stock, puis un colis a la fois."""
    if not E.base:
        return RedirectResponse(URL_COMMANDES, status_code=303)
    relever_suivi()
    fiches = [vue.effective(c) for c in E.base.commandes_a_expedier()]
    colis = etapes.a_preparer(fiches)
    for f in colis:
        f["etape"] = etapes.etape(f)
        f["rappels"] = etapes.rappels(f)
        f["fin_suivi"] = etapes.fin_suivi(f.get("n_suivi"))
        f["raisons"] = etapes.raisons(f) if f["etape"] == "verifier" else []
    compte = {g: sum(1 for f in colis for r in f["rappels"] if r["genre"] == g) for g in ("cadeau", "boite", "proforma")}
    return gabarits.TemplateResponse(request, "preparation.html", {
        "colis": colis, "stock": etapes.stock(colis), "total": etapes.total_cubes(colis),
        "compte": compte, "nb_verifier": sum(1 for f in colis if f["etape"] == "verifier")})


# ---------- mise a jour en direct de la page Commandes ----------
INSTANCE = f"{dt.datetime.now():%H%M%S%f}"   # change a chaque redemarrage : la page se recharge alors en entier


def signature() -> str:
    """Change des que quelque chose a change : ecriture en base, analyse, depot de Claude."""
    return f"{INSTANCE}:{base_donnees.GENERATION[0]}-{E.version}-{int(bool(E.analyse_en_cours))}"


def _surveiller(intervalle: float = 1.0) -> None:
    """Fil de fond : va chercher ce qui arrive de l'exterieur (numeros de colis du Module Coliship
    et de Telechargements, resultats deposes par la fenetre Claude) pour que la page le montre."""
    import time
    retard_vu: frozenset = frozenset()
    while True:
        time.sleep(intervalle)
        try:
            relever_suivi()
            fermer_fenetres_lots()
            importer = globals().get("importer_depot")   # installe par gestion
            if importer:
                importer()
            # Une carte Coliship passe le delai d'une minute sans etiquette : rien n'a change en base,
            # la page doit quand meme se mettre a jour pour afficher l'avertissement.
            retard = frozenset(f["etsy_receipt_id"] for f in
                               coliship_en_retard([vue.effective(c) for c in E.base.commandes_a_expedier()]))
            if retard != retard_vu:
                retard_vu = retard
                E.version += 1
        except Exception:  # noqa: BLE001  le prochain passage reessaiera
            pass


@app.get("/evenements")
async def evenements(request: Request):
    """Flux d'evenements (Server-Sent Events) : envoie la signature chaque fois qu'elle change."""
    import asyncio

    async def flux():
        dernier, calme = None, 0.0
        yield "retry: 1000\n\n"
        while not await request.is_disconnected():
            s = signature()
            if s != dernier:
                dernier, calme = s, 0.0
                yield f"data: {s}\n\n"
            elif calme >= 15:
                calme = 0.0
                yield ": attente\n\n"
            await asyncio.sleep(0.25)
            calme += 0.25

    return StreamingResponse(flux(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@app.get("/etat")
def etat():
    return JSONResponse({"analyse_en_cours": E.analyse_en_cours, "version": E.version})


@app.post("/actualiser")
def actualiser():
    if E.etsy and E.etsy.est_connecte():
        try:
            recuperer(emails=False)  # la releve des messages ci-dessous lit aussi les e-mails manquants
        except NonConnecte as e:
            E.erreur = str(e)
        except (ErreurEtsy, Exception) as e:  # noqa: BLE001
            E.erreur = f"Récupération impossible : {e}"
        if not E.erreur and relever_messages():
            E.message = (E.message or "") + " Fenêtre Claude ouverte : il relève les messages sur Etsy."
    return RedirectResponse(URL_COMMANDES, status_code=303)


def _nombre(txt: str) -> float | None:
    txt = (txt or "").strip().replace(",", ".").replace(" ", "")
    if not txt:
        return None
    return round(float(txt), 3)


def _enregistrer(c: dict, form: dict[str, str]) -> list[str]:
    """Applique le formulaire a la commande. Renvoie les noms des champs modifies."""
    rid = c["etsy_receipt_id"]
    modifies: list[str] = []
    # 1. adresse
    actuelle = c["adresse"] or {}
    nouvelle = {}
    for champ in analyse.CHAMPS_ADRESSE:
        if champ == "professionnel":
            nouvelle[champ] = form.get(champ) == "on"
        else:
            nouvelle[champ] = " ".join(form.get(champ, "").split())
    avant = {k: actuelle.get(k, False if k == "professionnel" else "") for k in analyse.CHAMPS_ADRESSE}
    # La civilite n'est affichee que pour Colissimo Pro : absente du formulaire, elle ne change pas.
    if nouvelle["civilite"] not in ("Madame", "Monsieur"):
        nouvelle["civilite"] = avant["civilite"]
    diff = [k for k in analyse.CHAMPS_ADRESSE if nouvelle[k] != avant[k]]
    if diff == ["civilite"] and not c["adresse"]:
        diff = []  # civilite par defaut sur une fiche encore vide : rien a enregistrer
    if diff:
        nouvelle["alertes_ia"] = []
        E.base.maj(rid, adresse=nouvelle, adresse_source="manuel", erreur_analyse=None)
        modifies += diff
    # 2. autres champs : une correction n'est gardee que si elle differe d'Etsy / des regles
    corr = dict(c["corrections"])
    defauts = {}
    for champ, typ in vue.CHAMPS_CORRIGEABLES.items():
        origine = defauts.get(champ, c["fiche"].get(champ))
        if typ is bool:
            val = form.get(champ) == "on"
        elif typ is float:
            val = _nombre(form.get(champ, ""))
            if val is None:
                val = origine
        else:
            val = form.get(champ, "").strip()
        if champ == "service" and val not in regles.SERVICES:
            val = origine
        if champ == "pays_iso":
            val = val.upper()
            if val not in regles.NOMS_PAYS:
                val = origine
            # service et douane par defaut : ceux du pays ; quand le pays change, ils les reprennent
            defauts = vue.regles_pays(c["fiche"], val)
            if val != corr.get("pays_iso", origine):
                form["service"] = defauts["service"]
                if defauts["proforma_requise"]:
                    form["proforma_requise"] = "on"
                else:
                    form.pop("proforma_requise", None)
        ancien = corr.get(champ, origine)
        if val == origine:
            corr.pop(champ, None)
        else:
            corr[champ] = val
        if val != ancien:
            modifies.append(champ)
    if corr != c["corrections"]:
        E.base.maj(rid, corrections=corr)
    if modifies:
        E.base.journal("correction", "Champs modifiés : " + ", ".join(modifies), rid)
    return modifies


@app.post("/commande/{rid}")
async def action_commande(rid: int, request: Request):
    assert E.base
    brut = (await request.body()).decode("utf-8")
    form = {k: v[-1] for k, v in parse_qs(brut, keep_blank_values=True).items()}
    action = form.get("action", "enregistrer")
    c = E.base.commande(rid)
    retour = RedirectResponse(f"{URL_COMMANDES}#c{rid}", status_code=303)
    if not c:
        E.erreur = f"Commande {rid} inconnue."
        return retour
    try:
        if action in ("proforma", "coliship", "delivengo", "colissimo") and c["statut"] not in vue.STATUTS_FIGES and "nom" in form:
            _enregistrer(c, form)  # les modifications en cours de la fiche comptent
        if action == "suivi":
            numero = re.sub(r"\s+", "", form.get("n_suivi", ""))
            if numero != (c.get("n_suivi") or ""):
                if c.get("suivi_envoye_le"):
                    E.erreur = f"Commande {rid} : le suivi est déjà parti sur Etsy, il ne se modifie plus ici."
                else:
                    E.base.maj(rid, n_suivi=numero or None)
                    E.base.journal("suivi", f"Numéro de suivi saisi : {numero}" if numero else "Numéro de suivi effacé", rid)
        elif action == "etsy":
            _envoyer_suivis([rid], _jours(form), _notes(form))
        elif action == "delivengo":
            _lancer_claude([_preparer_lot("delivengo", [rid])])
        elif action == "colissimo":
            _lancer_claude([_preparer_lot("colissimo_pro", [rid])])
        elif action == "coliship":
            f = vue.effective(E.base.commande(rid))
            if f["proforma_requise"] and not f["n_facture"]:
                numero, err = _creer_proforma(rid)
                if not numero:
                    E.erreur = f"Commande {rid} : {err}"
                    return retour
            _lancer_claude([_exporter_coliship([rid])])
        elif action == "proforma":
            numero, err = _creer_proforma(rid)
            if numero:
                E.message = f"Proforma n° {numero} créée dans {E.cfg.dossier_factures}"
            else:
                E.erreur = f"Commande {rid} : {err}"
        elif action == "rouvrir":
            E.base.maj(rid, statut="nouvelle", exporte_le=None, fichier_export=None)
            E.base.journal("statut", "Commande rouverte" + (" (elle avait déjà été exportée)" if c["exporte_le"] else ""), rid)
        elif action == "reanalyser":
            if c["statut"] in vue.STATUTS_FIGES:
                E.erreur = "Rouvre la commande avant de relancer l'analyse."
            elif E.analyse_en_cours:
                E.erreur = "Une analyse est déjà en cours."
            else:
                E.base.maj(rid, adresse=None, adresse_source=None, erreur_analyse=None)
                lancer_analyse([rid])
        elif c["statut"] in vue.STATUTS_FIGES:
            E.erreur = "Cette commande est figée. Clique sur « Rouvrir » pour la modifier."
        elif action == "ignorer":
            _enregistrer(c, form)
            E.base.maj(rid, statut="ignorée")
            E.base.journal("statut", "Commande ignorée", rid)
        else:
            _enregistrer(c, form)
            if action == "valider":
                f = vue.effective(E.base.commande(rid))
                bloc = vue.bloquants(f)
                if bloc:
                    E.erreur = f"Commande {rid} non validée : " + " ".join(bloc)
                else:
                    E.base.maj(rid, statut="validée")
                    E.base.journal("statut", "Commande validée", rid)
    except ValueError:
        E.erreur = f"Commande {rid} : un nombre est mal écrit (poids ou montant)."
    return retour


@app.post("/commande/{rid}/auto")
async def enregistrer_auto(rid: int, request: Request):
    """Enregistrement automatique de la fiche latérale : appelé à chaque champ quitté.
    Champ « n_suivi » seul : le numéro de suivi. Sinon : les champs de la fiche."""
    assert E.base
    brut = (await request.body()).decode("utf-8")
    form = {k: v[-1] for k, v in parse_qs(brut, keep_blank_values=True).items()}
    c = E.base.commande(rid)
    if not c:
        return JSONResponse({"ok": False, "erreur": f"Commande {rid} inconnue."}, status_code=404)
    try:
        if "n_suivi" in form:
            numero = re.sub(r"\s+", "", form["n_suivi"])
            if numero != (c.get("n_suivi") or ""):
                if c.get("suivi_envoye_le"):
                    return JSONResponse({"ok": False, "erreur": "Le suivi est déjà parti sur Etsy, il ne se modifie plus ici."},
                                        status_code=409)
                E.base.maj(rid, n_suivi=numero or None)
                E.base.journal("suivi", f"Numéro de suivi saisi : {numero}" if numero else "Numéro de suivi effacé", rid)
        if "nom" in form:
            if c["statut"] in vue.STATUTS_FIGES:
                return JSONResponse({"ok": False, "erreur": "Commande figée : clique sur « Rouvrir pour modifier »."},
                                    status_code=409)
            for champ, typ in vue.CHAMPS_CORRIGEABLES.items():
                if typ is float:
                    _nombre(form.get(champ, ""))  # leve ValueError avant toute ecriture
            _enregistrer(c, form)
    except ValueError:
        return JSONResponse({"ok": False, "erreur": "Un nombre est mal écrit (poids ou montant)."}, status_code=400)
    return JSONResponse(_etat_fiche(rid))


def _etat_fiche(rid: int) -> dict:
    """Etape et raisons a jour, pour rafraichir la fiche laterale sans recharger la page."""
    f = vue.effective(E.base.commande(rid))
    e = etapes.etape(f)
    return {"ok": True, "etape": e, "etape_libelle": dict(etapes.COLONNES).get(e, ""),
            "alertes": f["alertes"], "raisons": etapes.raisons(f) if e == "verifier" else []}


@app.post("/commande/{rid}/verifie")
def alertes_verifiees(rid: int):
    """« C'est verifie » : les alertes affichees sont levees. Les champs vides, eux, restent a remplir."""
    assert E.base
    c = E.base.commande(rid)
    if not c:
        return JSONResponse({"ok": False, "erreur": f"Commande {rid} inconnue."}, status_code=404)
    f = vue.effective(c)
    if f["alertes"]:
        E.base.maj(rid, alertes_vues=list(dict.fromkeys((c.get("alertes_vues") or []) + f["alertes"])))
        E.base.journal("verification", "Vérifié : " + " ; ".join(f["alertes"]), rid)
    return JSONResponse(_etat_fiche(rid))


# ---------- proformas (etape 3) ----------
def _proforma_possible(f: dict) -> str | None:
    """Renvoie la raison qui empeche de creer la proforma, ou None."""
    if not f["proforma_requise"]:
        return "Cette commande n'a pas besoin de proforma."
    if f["n_facture"]:
        return f"La proforma n° {f['n_facture']} existe déjà pour cette commande."
    if f["statut"] == "ignorée":
        return "Commande ignorée : rouvre-la d'abord."
    bloc = vue.bloquants(f)
    if bloc:
        return " ".join(bloc)
    return None


def _creer_proforma(rid: int) -> tuple[int | None, str | None]:
    """Cree la proforma d'une commande. Renvoie (numero, erreur)."""
    with E.verrou:
        c = E.base.commande(rid)
        if not c:
            return None, f"Commande {rid} inconnue."
        f = vue.effective(c)
        raison = _proforma_possible(f)
        if raison:
            return None, raison
        if fausse(rid):   # commande d'essai : proforma « ESSAI », sans numero, hors de 99-FACTURES
            try:
                DOSSIER_ESSAIS.mkdir(parents=True, exist_ok=True)
                chemin = DOSSIER_ESSAIS / f"proforma-essai-{rid}.pdf"
                chemin.write_bytes(proforma.generer(f, "ESSAI"))
            except Exception as e:  # noqa: BLE001
                return None, f"Création impossible : {e}"
            E.base.maj(rid, n_facture=rid % 1000, fichier_facture=chemin.name)
            E.base.journal("facture", f"Proforma d'essai créée (sans numéro, hors de 99-FACTURES) : {chemin.name}", rid)
            return rid % 1000, None
        try:
            numero, chemin = proforma.creer(f, E.cfg.dossier_factures)
        except proforma.ErreurProforma as e:
            return None, str(e)
        except Exception as e:  # noqa: BLE001
            return None, f"Création impossible : {e}"
        E.base.maj(rid, n_facture=numero, fichier_facture=chemin.name)
        E.base.journal("facture", f"Proforma n° {numero} créée : {chemin.name}", rid)
        return numero, None


async def _ids_coches(request: Request) -> list[int] | None:
    """Numeros des commandes cochees envoyes par la page. None si la page n'en envoie pas."""
    brut = (await request.body()).decode("utf-8")
    valeurs = parse_qs(brut, keep_blank_values=True).get("ids")
    if valeurs is None:
        return None
    return [int(x) for x in re.findall(r"\d+", " ".join(valeurs))]


@app.post("/proformas")
async def creer_proformas(request: Request):
    """Cree les proformas des commandes cochees qui en ont besoin, dans l'ordre des numeros de commande."""
    ids = await _ids_coches(request)
    faits, erreurs = [], []
    for c in E.base.commandes_a_expedier():
        rid = c["etsy_receipt_id"]
        if ids is not None and rid not in ids:
            continue
        f = vue.effective(c)
        if not f["proforma_requise"] or f["n_facture"]:
            continue
        numero, err = _creer_proforma(rid)
        if numero:
            faits.append(str(numero))
        else:
            erreurs.append(f"commande {rid} : {err}")
    if faits:
        E.message = "Proforma(s) créée(s) : n° " + ", ".join(faits) + f" dans {E.cfg.dossier_factures}"
    if erreurs:
        E.erreur = "Proforma non créée, " + " ; ".join(erreurs)
    if not faits and not erreurs:
        E.message = "Aucune proforma à créer parmi les commandes cochées."
    return RedirectResponse(URL_COMMANDES, status_code=303)


@app.get("/apercu/{rid}")
def apercu_proforma(rid: int):
    """Apercu de la proforma, sans numero et sans rien enregistrer."""
    c = E.base.commande(rid)
    if not c:
        return HTMLResponse("Commande inconnue.", status_code=404)
    try:
        pdf = proforma.generer(vue.effective(c), "APERÇU")
    except Exception as e:  # noqa: BLE001
        return HTMLResponse(f"Aperçu impossible : {e}", status_code=400)
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": "inline; filename=apercu-proforma.pdf"})


@app.get("/facture/{rid}")
def ouvrir_facture(rid: int):
    c = E.base.commande(rid)
    if not c or not c["fichier_facture"]:
        return HTMLResponse("Pas de proforma pour cette commande.", status_code=404)
    chemin = _proforma_fichier(c)
    if not chemin:
        return HTMLResponse(f"Fichier introuvable : {c['fichier_facture']}", status_code=404)
    return Response(chemin.read_bytes(), media_type="application/pdf",
                    headers={"Content-Disposition": "inline; filename=proforma.pdf"})


# ---------- export Coliship (etape 4) ----------
DOSSIER_EXPORTS = ICI.parent / "exports"
# Dossiers regles dans Coliship (Parametres > Import en lot et Export) avec le Module Coliship :
# un fichier depose dans le premier cree les etiquettes ; le second recoit les numeros de colis.
DOSSIER_COLISHIP_SURVEILLE = ICI.parent / "coliship" / "a-importer"
DOSSIER_COLISHIP_SUIVI = ICI.parent / "coliship" / "suivi"


_verrou_suivi = threading.Lock()


def relever_suivi() -> int:
    """Reporte sur les commandes les numeros de colis (Module Coliship, Telechargements). Appelee par
    les pages et par le fil de surveillance : un seul passage a la fois."""
    with _verrou_suivi:
        return _relever_suivi()


def _relever_suivi() -> int:
    if not E.base:
        return 0
    try:
        suivis = coliship.lire_suivi(DOSSIER_COLISHIP_SUIVI)
    except Exception:  # noqa: BLE001
        return 0
    n = 0
    for ref, numero in suivis.items():
        if not ref.isdigit():
            continue
        c = E.base.commande(int(ref))
        if c and c.get("n_suivi") != numero:
            E.base.maj(int(ref), n_suivi=numero)
            E.base.journal("suivi", f"Numéro de colis Coliship : {numero}", int(ref))
            n += 1
    return n + relever_telechargements() + noter_coliship_imprimees()


@app.post("/suivis/lire")
def lire_suivis():
    """Bouton de la colonne « Etiquette en cours » : relit les numeros de colis tout de suite."""
    n = relever_suivi()
    E.message = (f"{n} numéro{'s' if n > 1 else ''} de suivi trouvé{'s' if n > 1 else ''}." if n else
                 "Aucun nouveau numéro de suivi : étiquette pas encore téléchargée, ou nom et code postal "
                 "introuvables sur l'étiquette (numéro à saisir dans la fiche).")
    return RedirectResponse(URL_COMMANDES, status_code=303)


def relever_telechargements() -> int:
    """Numeros de colis lus sur les etiquettes PDF du dossier Telechargements (voir telechargements.py)."""
    if not E.base:
        return 0
    try:
        fiches = [vue.effective(c) for c in E.base.commandes_a_expedier()]
        attributions, ambigus = telechargements.relever(fiches)
    except Exception:  # noqa: BLE001
        return 0
    for rid, numero, nom in attributions:
        E.base.maj(rid, n_suivi=numero)
        E.base.journal("suivi", f"Numéro de colis lu sur l'étiquette {nom} : {numero}", rid)
    for texte in ambigus:
        E.base.journal("suivi", texte)
    return len(attributions)


# ---------- etiquettes Coliship conservees (copiees a l'impression, voir etiquettes.py) ----------
gabarits.env.globals["noms_pays"] = regles.NOMS_PAYS
gabarits.env.globals["etiquette_conservee"] = lambda n: etiquettes.chemin(n) is not None


def _nb_documents(n) -> int:
    p = etiquettes.chemin(n)
    try:
        pages = sum(len(etiquettes.pages_documents(x)) for x in [p, *etiquettes.fichiers_douane(n)]) if p else 0
        return min(pages, etiquettes.EXEMPLAIRES_DOUANE)
    except Exception:  # noqa: BLE001  fichier illisible : la fiche s'affiche quand meme
        return 0


gabarits.env.globals["etiquette_documents"] = _nb_documents


@app.get("/etiquette/{numero}")
def voir_etiquette(numero: str):
    p = etiquettes.chemin(numero)
    if not p:
        return HTMLResponse("Étiquette non conservée pour ce colis.", status_code=404)
    return FileResponse(p, media_type="application/pdf", filename=p.name, content_disposition_type="inline")


gabarits.env.globals["douane_a_part"] = lambda n: bool(etiquettes.fichiers_douane(n))


@app.get("/etiquette/{numero}/douane")
def voir_douane(numero: str):
    docs = etiquettes.fichiers_douane(numero)
    if not docs:
        return HTMLResponse("Pas de déclaration en douane conservée à part pour ce colis.", status_code=404)
    return FileResponse(docs[0], media_type="application/pdf", filename=docs[0].name, content_disposition_type="inline")


@app.post("/etiquette/{numero}/reimprimer")
async def reimprimer_etiquette(numero: str, request: Request):
    form = {k: v[0] for k, v in parse_qs((await request.body()).decode("utf-8")).items()}
    rid = form.get("rid", "")
    p = etiquettes.chemin(numero)
    imprimante = E.cfg.imprimante_etiquettes if E.cfg else config.IMPRIMANTE_ETIQUETTES
    if not p:
        E.erreur = f"Étiquette du colis {numero} non conservée : réimpression impossible depuis l'outil."
    else:
        try:
            # en 10 x 15 (Colissimo Pro : cadre de l'etiquette seul) ; CN23 eventuelle en A4 sur l'Epson
            docs = etiquettes.imprimer_colis(numero, imprimante, E.cfg.imprimante_documents if E.cfg else config.IMPRIMANTE_DOCUMENTS)
            E.message = f"Étiquette du colis {numero} envoyée à l'imprimante {imprimante}." + (
                f" Déclaration en douane ({docs} exemplaire{'s' if docs > 1 else ''} A4) envoyée à {E.cfg.imprimante_documents}." if docs else "")
            if E.base:
                E.base.journal("etiquette", f"Étiquette {numero} imprimée sur {imprimante}",
                               int(rid) if rid.isdigit() else None)
                if rid.isdigit():
                    E.base.maj(int(rid), etiquette_imprimee_le=dt.datetime.now().isoformat(timespec="seconds"))
        except Exception as e:  # noqa: BLE001
            E.erreur = f"Impression du colis {numero} : {e}"
    ancre = f"#c{rid}" if rid.isdigit() else ""
    return RedirectResponse(URL_COMMANDES + ancre, status_code=303)


# ---------- impressions lancees depuis l'outil ----------
DOSSIER_ESSAIS = ICI.parent / "exports" / "essais"   # proformas des fausses commandes d'essai


def _proforma_fichier(c: dict) -> Path | None:
    if not E.cfg or not c.get("fichier_facture"):
        return None
    dossier = DOSSIER_ESSAIS if fausse(c["etsy_receipt_id"]) else E.cfg.dossier_factures
    p = dossier / c["fichier_facture"]
    return p if p.exists() else None


def a_imprimer() -> dict:
    """Etiquettes conservees et proformas pas encore imprimees depuis l'outil : Colissimo Pro, Delivengo,
    et Coliship hors UE (telechargee du site, avec sa CN23). Les etiquettes Coliship UE sont
    imprimees par le Module Coliship lui-meme. « douanes » : Coliship hors UE dont le Module a deja sorti
    l'etiquette, sans la declaration en douane (voir etiquettes.fichiers_douane) : elle seule reste a imprimer."""
    etiq, prof, ment, doua = [], [], [], []
    if not E.base:
        return {"etiquettes": etiq, "proformas": prof, "mentions": ment, "douanes": doua}
    for c in E.base.commandes_a_expedier():
        if c.get("suivi_envoye_le") or c["statut"] == "ignorée":   # fausses commandes comprises : imprimer ne part nulle part
            continue
        f = vue.effective(c)
        service = f["service"]
        if (f.get("mention_requise") and not c.get("mention_imprimee_le")
                and (c["statut"] == "préparée" or c.get("n_suivi"))):
            ment.append(c)
        p = etiquettes.chemin(c["n_suivi"]) if c.get("n_suivi") and not c.get("etiquette_imprimee_le") else None
        if p and (service in ("colissimo_pro", "delivengo") or (service == "coliship" and etiquettes.pages_documents(p))):
            etiq.append(c)
        elif p and service == "coliship" and etiquettes.fichiers_douane(c["n_suivi"]):
            (doua if etiquettes.imprime_par_le_module(c["n_suivi"]) else etiq).append(c)
        if c.get("n_facture") and not c.get("proforma_imprimee_le") and _proforma_fichier(c):
            prof.append(c)
    return {"etiquettes": etiq, "proformas": prof, "mentions": ment, "douanes": doua}


# ---------- mentions a coller sur la boite : planches d'autocollants Avery J8163 ----------
# Choix de Mehdi (11 decembre) : la planche reste dans le bac arriere de l'Epson (file d'impression
# « planches »). L'outil retient la prochaine case libre ; Mehdi la corrige a la main quand il charge
# une nouvelle planche. Les mentions d'un lot partent ensemble, sur des cases qui se suivent.
def case_planche() -> int:
    with E.base._cx() as cx:
        cx.execute("CREATE TABLE IF NOT EXISTS reglages (cle TEXT PRIMARY KEY, valeur TEXT)")
        r = cx.execute("SELECT valeur FROM reglages WHERE cle='planche_case'").fetchone()
    try:
        n = int(r[0]) if r else 1
    except ValueError:
        n = 1
    return n if 1 <= n <= etiquettes.CASES_PLANCHE else 1


def regler_case_planche(n: int) -> None:
    with E.base._cx() as cx:
        cx.execute("CREATE TABLE IF NOT EXISTS reglages (cle TEXT PRIMARY KEY, valeur TEXT)")
        cx.execute("INSERT INTO reglages (cle, valeur) VALUES ('planche_case', ?) "
                   "ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur", (str(n),))


def _nom_destinataire(f: dict) -> str:
    return " ".join(x for x in (f.get("prenom"), f.get("nom")) if x) or f.get("etsy_nom", "")


def _imprimer_mentions(cs: list[dict]) -> tuple[int, int, int]:
    """Imprime les mentions a partir de la prochaine case libre, autant que la planche en contient.
    Renvoie (imprimees, restantes faute de place, premiere case utilisee)."""
    debut = case_planche()
    lot = cs[: etiquettes.CASES_PLANCHE - debut + 1]
    fiches = [vue.effective(c) for c in lot]
    etiquettes.imprimer_planche([(debut + i, f["mention_lignes"], _nom_destinataire(f)) for i, f in enumerate(fiches)],
                                E.cfg.imprimante_planches)
    maintenant = dt.datetime.now().isoformat(timespec="seconds")
    for i, c in enumerate(lot):
        E.base.maj(c["etsy_receipt_id"], mention_imprimee_le=maintenant)
        E.base.journal("etiquette", f"Mention de la boîte imprimée case {debut + i} de la planche ({E.cfg.imprimante_planches})",
                       c["etsy_receipt_id"])
    suivante = debut + len(lot)
    regler_case_planche(suivante if suivante <= etiquettes.CASES_PLANCHE else 1)
    return len(lot), len(cs) - len(lot), debut


def _avis_planche(n: int, reste: int, debut: int) -> str:
    cases = f"case {debut}" if n == 1 else f"cases {debut} à {debut + n - 1}"
    texte = f"{n} mention{'s' if n > 1 else ''} pour la boîte sur la planche ({cases})."
    if case_planche() == 1:
        texte += " Planche terminée : mets-en une neuve dans le bac arrière de l'Epson"
        texte += (f", puis clique de nouveau sur « Imprimer » pour les {reste} mention{'s' if reste > 1 else ''} restante{'s' if reste > 1 else ''}."
                  if reste else ".")
    return texte


@app.post("/commande/{rid}/mention/imprimer")
def imprimer_mention(rid: int):
    """Bouton de la fiche : (re)imprime la mention de cette commande sur la prochaine case."""
    c = E.base.commande(rid) if E.base else None
    try:
        if not c or not vue.effective(c).get("mention_requise"):
            raise RuntimeError("pas de mention à imprimer pour cette commande")
        E.message = _avis_planche(*_imprimer_mentions([c]))
    except Exception as e:  # noqa: BLE001
        E.erreur = f"Impression de la mention de la commande {rid} : {e}"
    return RedirectResponse(URL_COMMANDES + f"#c{rid}", status_code=303)


@app.post("/planche/case")
async def choisir_case_planche(request: Request):
    """Champ « prochaine case » : surtout quand Mehdi charge une nouvelle planche (case 1)."""
    form = parse_qs((await request.body()).decode())
    try:
        n = int((form.get("case") or [""])[0])
        if not 1 <= n <= etiquettes.CASES_PLANCHE:
            raise ValueError
        regler_case_planche(n)
    except ValueError:
        E.erreur = f"Case de la planche : un nombre de 1 à {etiquettes.CASES_PLANCHE}."
    return RedirectResponse(URL_COMMANDES, status_code=303)


@app.post("/planche/essai")
def essai_planche():
    """Cadres numerotes des 14 cases, sur une feuille blanche du bac arriere, pour verifier le calage."""
    try:
        etiquettes.imprimer_planche([], E.cfg.imprimante_planches, essai=True)
        E.message = (f"Essai de planche envoyé à {E.cfg.imprimante_planches} : pose la feuille sur une planche, "
                     "contre la lumière, les cadres doivent tomber sur les étiquettes.")
    except Exception as e:  # noqa: BLE001
        E.erreur = f"Essai de planche : {e}"
    return RedirectResponse(URL_COMMANDES, status_code=303)


def _imprimer_proforma(c: dict) -> None:
    p = _proforma_fichier(c)
    if not p:
        raise RuntimeError("fichier de la proforma introuvable")
    n = etiquettes.imprimer_proforma(p, E.cfg.imprimante_documents)
    rid = c["etsy_receipt_id"]
    E.base.maj(rid, proforma_imprimee_le=dt.datetime.now().isoformat(timespec="seconds"))
    E.base.journal("facture", f"Proforma n° {c['n_facture']} imprimée sur {E.cfg.imprimante_documents} ({n} exemplaires)", rid)


@app.post("/proforma/{rid}/imprimer")
def imprimer_proforma(rid: int):
    c = E.base.commande(rid) if E.base else None
    try:
        if not c:
            raise RuntimeError("commande inconnue")
        _imprimer_proforma(c)
        E.message = f"Proforma n° {c['n_facture']} envoyée à l'imprimante {E.cfg.imprimante_documents}."
    except Exception as e:  # noqa: BLE001
        E.erreur = f"Impression de la proforma de la commande {rid} : {e}"
    return RedirectResponse(URL_COMMANDES + f"#c{rid}", status_code=303)


@app.post("/impressions")
def tout_imprimer():
    """Bouton « Imprimer » de la page Commandes : etiquettes sur la VEVOR, proformas sur l'Epson,
    mentions de la boite sur la planche d'autocollants (bac arriere de l'Epson)."""
    lot = a_imprimer()
    faits, erreurs = [], []
    for c in lot["etiquettes"]:
        try:
            docs = etiquettes.imprimer_colis(c["n_suivi"], E.cfg.imprimante_etiquettes, E.cfg.imprimante_documents)
            E.base.maj(c["etsy_receipt_id"], etiquette_imprimee_le=dt.datetime.now().isoformat(timespec="seconds"))
            E.base.journal("etiquette", f"Étiquette {c['n_suivi']} imprimée sur {E.cfg.imprimante_etiquettes}"
                           + (f", déclaration en douane ({docs} exemplaires A4) sur {E.cfg.imprimante_documents}" if docs else ""),
                           c["etsy_receipt_id"])
            faits.append(f"étiquette {c['n_suivi']}" + (f" et sa déclaration en douane ({docs} A4)" if docs else ""))
        except Exception as e:  # noqa: BLE001
            erreurs.append(f"étiquette {c['n_suivi']} : {e}")
    for c in lot["douanes"]:
        try:
            docs = etiquettes.imprimer_colis(c["n_suivi"], E.cfg.imprimante_etiquettes, E.cfg.imprimante_documents, sans_etiquette=True)
            E.base.maj(c["etsy_receipt_id"], etiquette_imprimee_le=dt.datetime.now().isoformat(timespec="seconds"))
            E.base.journal("etiquette", f"Déclaration en douane du colis {c['n_suivi']} imprimée ({docs} exemplaires A4) sur "
                           f"{E.cfg.imprimante_documents} ; étiquette déjà imprimée par le Module Coliship", c["etsy_receipt_id"])
            faits.append(f"déclaration en douane du colis {c['n_suivi']} ({docs} A4)")
        except Exception as e:  # noqa: BLE001
            erreurs.append(f"déclaration en douane du colis {c['n_suivi']} : {e}")
    for c in lot["proformas"]:
        try:
            _imprimer_proforma(c)
            faits.append(f"proforma n° {c['n_facture']}")
        except Exception as e:  # noqa: BLE001
            erreurs.append(f"proforma de la commande {c['etsy_receipt_id']} : {e}")
    avis = ""
    if lot["mentions"]:
        try:
            avis = _avis_planche(*_imprimer_mentions(lot["mentions"]))
        except Exception as e:  # noqa: BLE001
            erreurs.append(f"mentions pour la boîte : {e}")
    if faits or avis:
        E.message = " ".join(x for x in ("Envoyé à l'impression : " + ", ".join(faits) + "." if faits else "", avis) if x)
    if erreurs:
        E.erreur = "Non imprimé, " + " ; ".join(erreurs)
    if not faits and not avis and not erreurs:
        E.erreur = "Rien à imprimer."
    return RedirectResponse(URL_COMMANDES, status_code=303)



def _simuler_essais(lot: list[dict], service: str) -> list[dict]:
    """Retire du lot les fausses commandes d'essai : elles passent a « Etiquette en cours » sans
    qu'aucun fichier ne soit ecrit ni depose. Celles qui ont un numero de colis prevu (copie d'une
    ancienne etiquette, outils/fausses_commandes.py douane) le recoivent tout de suite, comme si
    l'etiquette venait d'arriver. Renvoie le lot des vraies commandes."""
    for f in lot:
        if fausse(f["etsy_receipt_id"]):
            rid = f["etsy_receipt_id"]
            E.base.maj(rid, statut="préparée", exporte_le=dt.datetime.now().isoformat(timespec="seconds"))
            E.base.journal("export", f"Commande d'essai fictive : rien n'a été envoyé à {service}", rid)
            if f.get("essai_suivi"):
                E.base.maj(rid, n_suivi=f["essai_suivi"])
                E.base.journal("suivi", f"Numéro de colis fictif : {f['essai_suivi']} (copie d'une ancienne étiquette)", rid)
    return [f for f in lot if not fausse(f["etsy_receipt_id"])]


def _coliship_exportable(f: dict) -> str | None:
    """Renvoie la raison qui empeche d'exporter la commande vers Coliship, ou None."""
    if f["service"] != "coliship":
        return "Cette commande ne part pas par Coliship."
    if f["statut"] == "préparée":
        return "Déjà exportée : rouvre-la pour l'exporter à nouveau."
    if f["statut"] == "ignorée":
        return "Commande ignorée : rouvre-la d'abord."
    bloc = vue.bloquants(f)
    if bloc:
        return " ".join(bloc)
    if f["proforma_requise"] and not f["n_facture"]:
        return "Crée d'abord la proforma : son numéro sert à la douane."
    return None


def _exporter_coliship(ids: list[int] | None, silencieux: bool = False) -> str | None:
    """Ecrit le fichier Coliship des commandes donnees (toutes si None) et les marque preparees."""
    with E.verrou:
        fiches = [vue.effective(c) for c in E.base.commandes_a_expedier()]
        if ids is not None:
            fiches = [f for f in fiches if f["etsy_receipt_id"] in ids]
        candidates = [f for f in fiches if f["service"] == "coliship" and f["statut"] != "préparée"]
        lot = [f for f in candidates if _coliship_exportable(f) is None]
        refus = [f"commande {f['etsy_receipt_id']} : {_coliship_exportable(f)}" for f in candidates
                 if _coliship_exportable(f)]
        essais = len(lot)
        lot = _simuler_essais(lot, "Coliship")
        essais -= len(lot)
        # Colis UE : deposes dans le dossier surveille, Coliship cree et imprime les etiquettes.
        # Colis hors UE : la douane ne passe pas par le fichier. L'app ecrit des consignes,
        # Claude saisit chaque colis dans Coliship et l'ajoute au panier, Mehdi imprime.
        quand = dt.datetime.now()
        info = {"auto": 0, "douane": 0, "fichier": None, "fichier_douane": None}
        for cle, groupe, suffixe in (("auto", [f for f in lot if not f["proforma_requise"]], ""),
                                     ("douane", [f for f in lot if f["proforma_requise"]], "-hors-ue")):
            if not groupe:
                continue
            try:
                if suffixe:
                    chemin = lots.ecrire_coliship_douane(groupe, DOSSIER_EXPORTS, quand)
                else:
                    chemin = coliship.ecrire(groupe, DOSSIER_EXPORTS, quand, suffixe)
                    coliship.deposer(chemin, DOSSIER_COLISHIP_SURVEILLE)
            except Exception as e:  # noqa: BLE001
                E.erreur = f"Export Coliship impossible : {e}"
                return None
            for f in groupe:
                rid = f["etsy_receipt_id"]
                E.base.maj(rid, statut="préparée", exporte_le=quand.isoformat(timespec="seconds"),
                           fichier_export=chemin.name)
                E.base.journal("export", ("Coliship, étiquette demandée : " if cle == "auto"
                                          else "Coliship hors UE, à saisir dans Chrome : ") + chemin.name, rid)
            info[cle] = len(groupe)
            info["fichier" if cle == "auto" else "fichier_douane"] = chemin.name
        if lot:
            E.dernier_export = info
        if refus:
            E.erreur = "Non exporté, " + " ; ".join(refus)
        elif not lot and not essais and not silencieux:
            E.erreur = "Aucun colis Coliship à exporter parmi les commandes cochées."
        return info["fichier_douane"]


@app.post("/coliship/exporter")
async def exporter_coliship(request: Request):
    _lancer_claude([_exporter_coliship(await _ids_coches(request))])
    return RedirectResponse(URL_COMMANDES, status_code=303)


# ---------- Delivengo et Colissimo Pro : lots prepares pour le navigateur (etape 5) ----------
def _lot_possible(f: dict, service: str) -> str | None:
    if f["service"] != service:
        return "Cette commande ne part pas par ce service."
    if f["statut"] == "préparée":
        return "Déjà préparée : rouvre-la pour la préparer à nouveau."
    if f["statut"] == "ignorée":
        return "Commande ignorée : rouvre-la d'abord."
    bloc = vue.bloquants(f)
    if bloc:
        return " ".join(bloc)
    if f["proforma_requise"] and not f["n_facture"]:
        return "Crée d'abord la proforma : son numéro sert à la douane."
    return None


def _preparer_lot(service: str, ids: list[int] | None, silencieux: bool = False) -> str | None:
    """Ecrit les fichiers du lot dans exports et marque les commandes preparees.
    Le remplissage du site jusqu'au panier est fait ensuite par Claude dans Chrome."""
    with E.verrou:
        fiches = [vue.effective(c) for c in E.base.commandes_a_expedier()]
        if ids is not None:
            fiches = [f for f in fiches if f["etsy_receipt_id"] in ids]
        candidates = [f for f in fiches if f["service"] == service and f["statut"] != "préparée"]
        lot = [f for f in candidates if _lot_possible(f, service) is None]
        refus = [f"commande {f['etsy_receipt_id']} : {_lot_possible(f, service)}" for f in candidates
                 if _lot_possible(f, service)]
        nom_service = regles.SERVICES[service]
        essais = len(lot)
        lot = _simuler_essais(lot, nom_service)
        essais -= len(lot)
        chemin = None
        if lot:
            quand = dt.datetime.now()
            try:
                if service == "delivengo":
                    _, chemin = lots.ecrire_delivengo(lot, DOSSIER_EXPORTS, quand)
                else:
                    chemin = lots.ecrire_colissimo(lot, DOSSIER_EXPORTS, quand)
            except Exception as e:  # noqa: BLE001
                E.erreur = f"Préparation {nom_service} impossible : {e}"
                return None
            for f in lot:
                rid = f["etsy_receipt_id"]
                E.base.maj(rid, statut="préparée", exporte_le=quand.isoformat(timespec="seconds"),
                           fichier_export=chemin.name)
                E.base.journal("export", f"{nom_service}, lot préparé : {chemin.name}", rid)
            E.dernier_lot = {"service": nom_service, "nombre": len(lot), "fichier": chemin.name}
        if refus:
            E.erreur = "Non préparé, " + " ; ".join(refus)
        elif not lot and not essais and not silencieux:
            E.erreur = f"Aucun colis {nom_service} à préparer parmi les commandes cochées."
        return chemin.name if lot else None


def _lots_chrome() -> list[str]:
    """Fichiers de consignes des commandes preparees qui attendent encore leur numero de suivi."""
    noms = {c["fichier_export"] for c in E.base.commandes_a_expedier()
            if c["statut"] == "préparée" and not c.get("n_suivi")
            and (c.get("fichier_export") or "").endswith(".json")}
    return sorted(n for n in noms if (DOSSIER_EXPORTS / n).exists())


# Fenetres Claude des lots La Poste : laissees ouvertes tant que Mehdi n'a pas paye (Claude peut
# poser une question, l'onglet du panier reste ouvert). Choix de Mehdi (16 decembre) : une fois les
# etiquettes recues (numero de colis connu pour toutes les commandes du lot), l'outil ferme la
# fenetre Claude et son terminal. Une fenetre ouverte avant un redemarrage de l'outil n'est plus connue.
FENETRES_LOTS: list[dict] = []
DELAI_FERMETURE_LOT = 5


def _tuer(proc) -> None:
    """Ferme la fenetre entiere (console, claude et ses enfants)."""
    if proc.poll() is not None:
        return   # deja fermee a la main
    try:
        if sys.platform == "win32":
            import subprocess
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            proc.terminate()
    except Exception:  # noqa: BLE001
        pass


def fermer_fenetres_lots(delai: float = DELAI_FERMETURE_LOT) -> None:
    """Appelee par le fil de fond : ferme la fenetre Claude d'un lot dont toutes les etiquettes sont recues."""
    for fen in list(FENETRES_LOTS):
        if fen["proc"].poll() is not None:
            FENETRES_LOTS.remove(fen)   # fermee a la main
            continue
        if all((E.base.commande(r) or {}).get("n_suivi") or not E.base.commande(r) for r in fen["commandes"]):
            FENETRES_LOTS.remove(fen)
            E.base.journal("export", "Étiquettes reçues : fenêtre Claude fermée (" + ", ".join(fen["lots"]) + ")")
            proc = fen["proc"]
            threading.Thread(target=lambda: (__import__("time").sleep(delai), _tuer(proc)), daemon=True).start()


def _lancer_claude(noms: list[str]) -> None:
    """Ouvre la fenetre Claude pour les lots donnes. Sans lot, ne fait rien."""
    noms = [n for n in noms if n]
    if not noms:
        return
    try:
        proc = lots.lancer_claude(ICI.parent, noms)
        rids = {c["etsy_receipt_id"] for c in E.base.commandes_a_expedier() if c.get("fichier_export") in noms}
        if hasattr(proc, "poll") and rids:
            FENETRES_LOTS.append({"proc": proc, "commandes": rids, "lots": noms})
        E.message = ((E.message + " " if E.message else "")
                     + f"Fenêtre Claude ouverte pour {len(noms)} lot(s) : il remplit les sites dans Chrome "
                       "et s'arrête aux paniers. Tu dois être connecté aux sites et à Etsy.")
        E.base.journal("export", "Main donnée à Claude pour : " + ", ".join(noms))
    except Exception as e:  # noqa: BLE001
        E.erreur = ((E.erreur + " " if E.erreur else "")
                    + f"Lot prêt, mais impossible de lancer Claude : {e} Utilise « Relancer Claude ».")


@app.post("/claude/main")
async def donner_la_main():
    """Relance Claude sur les lots encore en attente (fenetre fermee, session expiree...)."""
    _lancer_claude(_lots_chrome())
    return RedirectResponse(URL_COMMANDES, status_code=303)


@app.post("/delivengo/preparer")
async def preparer_delivengo(request: Request):
    _lancer_claude([_preparer_lot("delivengo", await _ids_coches(request))])
    return RedirectResponse(URL_COMMANDES, status_code=303)


@app.post("/colissimo/preparer")
async def preparer_colissimo(request: Request):
    _lancer_claude([_preparer_lot("colissimo_pro", await _ids_coches(request))])
    return RedirectResponse(URL_COMMANDES, status_code=303)


@app.post("/tout/traiter")
async def tout_traiter(request: Request):
    """Toutes les commandes cochees, quel que soit le service : proformas manquantes,
    etiquettes Coliship, lots Delivengo et Colissimo Pro, puis une seule fenetre Claude."""
    ids = await _ids_coches(request)
    problemes: list[str] = []

    def _retenir() -> None:
        if E.erreur:
            problemes.append(E.erreur)
            E.erreur = None

    # Avant tout : les commandes cochees deja traitees (etiquette demandee, lot prepare, ou numero
    # de colis deja connu) sont ecartees et signalees. Rien n'est refait pour elles.
    relever_suivi()
    deja, restantes = [], []
    for c in E.base.commandes_a_expedier():
        rid = c["etsy_receipt_id"]
        if ids is not None and rid not in ids:
            continue
        f = vue.effective(c)
        if f["statut"] == "préparée" or f.get("n_suivi"):
            quand = f.get("exporte_le") or ""
            deja.append({"rid": rid, "nom": " ".join(x for x in (f.get("prenom"), f.get("nom")) if x) or f.get("etsy_nom", ""),
                         "service": f["service"], "service_libelle": f["service_libelle"], "n_suivi": f.get("n_suivi") or "",
                         "quand": f"{quand[8:10]}/{quand[5:7]} à {quand[11:16]}" if len(quand) >= 16 else ""})
        else:
            restantes.append(rid)
    ids = restantes
    E.deja_traitees = deja or None

    faits = []
    for c in E.base.commandes_a_expedier():
        rid = c["etsy_receipt_id"]
        f = vue.effective(c)
        if rid not in ids or f["statut"] in vue.STATUTS_FIGES:
            continue
        if f["proforma_requise"] and not f["n_facture"] and not vue.bloquants(f):
            numero, err = _creer_proforma(rid)
            if numero:
                faits.append(str(numero))
            else:
                problemes.append(f"Proforma non créée, commande {rid} : {err}")
    avant = E.dernier_export
    fichiers = [_exporter_coliship(ids, silencieux=True)]
    coliship_fait = E.dernier_export is not avant
    _retenir()
    for service in ("delivengo", "colissimo_pro"):
        fichiers.append(_preparer_lot(service, ids, silencieux=True))
        _retenir()
    E.message = ("Proforma(s) créée(s) : n° " + ", ".join(faits) + ".") if faits else None
    essais = [str(r) for r in ids if fausse(r) and (E.base.commande(r) or {}).get("statut") == "préparée"]
    if essais:
        E.message = ((E.message + " ") if E.message else "") + \
            f"Commande(s) d'essai fictive(s) passée(s) à « Étiquette en cours » sans rien créer : {', '.join(essais)}."
    _lancer_claude(fichiers)
    _retenir()
    if problemes:
        E.erreur = " ".join(problemes)
    elif not any(fichiers) and not faits and not coliship_fait and not deja and not essais:
        E.erreur = "Rien à traiter parmi les commandes cochées."
    return RedirectResponse(URL_COMMANDES, status_code=303)


# ---------- envoi du suivi sur Etsy (etape 6) ----------
# Nom du transporteur attendu par Etsy, par service.
# Valeurs de la colonne carrier_name du tableau des transporteurs Etsy (tutoriel
# « Fulfillment », lu le 8 decembre 2026) : « Colissimo » = colissimo, « La Poste » = la-poste-colissimo.
TRANSPORTEUR_ETSY = {"coliship": "colissimo", "colissimo_pro": "colissimo", "delivengo": "la-poste-colissimo"}
TRANSPORTEUR_PAR_DEFAUT = "la-poste-colissimo"


def _date_envoi(jours: int) -> tuple[str, str]:
    """(date pour Etsy en ISO 8601 UTC, date lisible). jours = 0 aujourd'hui, 1 demain, etc."""
    jours = max(0, min(int(jours or 0), 7))
    maintenant = dt.datetime.now().astimezone()
    if jours == 0:
        quand = maintenant
    else:  # depot prevu un autre jour : en fin de matinee, heure locale
        quand = (maintenant + dt.timedelta(days=jours)).replace(hour=11, minute=0, second=0, microsecond=0)
    return quand.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), quand.strftime("%d/%m/%Y")


def _jours(form: dict) -> int:
    try:
        return int(str(form.get("jours", "0")).strip() or 0)
    except ValueError:
        return 0


# Messages proposes par defaut dans la fenetre d'envoi du suivi (valides par Mehdi le 8 decembre 2026).
# Francais pour les commandes livrees en France, anglais pour les autres pays.
NOTE_FR = (
    "Bonjour,\n\n"
    "Merci beaucoup pour votre commande ! Votre cube est emballé avec soin et confié à La Poste. "
    "Le suivi peut mettre 24 à 48 h à s'activer.\n\n"
    "Si vous avez la moindre question ou le moindre souci à la réception, écrivez-moi ici, je réponds rapidement.\n\n"
    "Bonne réception,\nPatrice, Mindly Lab"
)
NOTE_EN = (
    "Hello,\n\n"
    "Thank you so much for your order! Your cube has been carefully packed and handed over to La Poste "
    "(French postal service). Tracking can take 24 to 48 hours to become active.\n\n"
    "If you have any question or any issue on delivery, just message me here and I will reply quickly.\n\n"
    "Enjoy your cube,\nPatrice, Mindly Lab"
)


def _notes(form: dict) -> dict:
    """Messages a l'acheteur saisis dans la fenetre : {"fr": ..., "en": ...}. Vide = pas de message."""
    return {"fr": str(form.get("note_fr", "")).strip(), "en": str(form.get("note_en", "")).strip()}


def _envoyer_suivis(ids: list[int] | None, jours: int = 0, notes: dict | None = None) -> None:
    """Envoie a Etsy le numero de suivi des commandes donnees. Etsy marque alors la
    commande comme expediee et previent l'acheteur : seul un clic de Mehdi lance cet envoi."""
    if not E.etsy or not E.etsy.est_connecte():
        E.erreur = "Non connecté à Etsy."
        return
    faits, erreurs = [], []
    date_etsy, date_lisible = _date_envoi(jours)
    for c in E.base.commandes_a_expedier():
        rid = c["etsy_receipt_id"]
        if (ids is not None and rid not in ids) or not c.get("n_suivi") or c.get("suivi_envoye_le"):
            continue
        f = vue.effective(c)
        note = (notes or {}).get("fr" if (f.get("pays_iso") or "").upper() == "FR" else "en", "")
        if fausse(rid):   # commande d'essai : on fait comme si, sans rien envoyer a Etsy, et elle passe en expediee
            E.base.maj(rid, suivi_envoye_le=dt.datetime.now().isoformat(timespec="seconds"), a_expedier=0, alerte_etsy=None)
            E.base.journal("etsy", "Commande d'essai fictive : rien n'a été envoyé à Etsy", rid)
            faits.append(str(rid))
            continue
        try:
            E.etsy.envoyer_suivi(rid, c["n_suivi"], TRANSPORTEUR_ETSY.get(f["service"], TRANSPORTEUR_PAR_DEFAUT), date_etsy, note)
        except Exception as e:  # noqa: BLE001
            erreurs.append(f"commande {rid} : {e}")
            E.base.journal("etsy", f"Envoi du suivi refusé : {e}", rid)
            continue
        E.base.maj(rid, suivi_envoye_le=dt.datetime.now().isoformat(timespec="seconds"), alerte_etsy=None)
        E.base.journal("etsy", f"Suivi {c['n_suivi']} envoyé à Etsy, date d'envoi {date_lisible}, " + ("avec message à l'acheteur, " if note.strip() else "") + "commande marquée expédiée", rid)
        faits.append(str(rid))
    if faits:
        E.message = f"Suivi envoyé à Etsy (date d'envoi {date_lisible}) pour : " + ", ".join(faits)
    if erreurs:
        E.erreur = "Suivi non envoyé, " + " ; ".join(erreurs)
    if not faits and not erreurs:
        E.erreur = "Aucune commande cochée n'a de numéro de suivi à envoyer."
    if faits:
        lancer_verification()


# ---------- verification sur Etsy apres l'envoi du suivi ----------
ATTENTES_VERIFICATION = (2, 5, 10, 20, 40)   # secondes entre deux relectures d'Etsy
ALERTE_NON_EXPEDIEE = ("Suivi envoyé, mais Etsy montre encore la commande ouverte : "
                       "le suivi n'est pas passé. Renvoie-le, ou vérifie la commande sur Etsy.")
_verrou_verification = threading.Lock()
_relancer_verification = [False]


def verifier_expediees(conclure: bool) -> int:
    """Relit sur Etsy chaque commande dont le suivi a ete envoye et qui est encore « a expedier ».
    Expediee chez Etsy : elle sort de « A expedier » (onglet Expediees). Encore ouverte et conclure :
    alerte sur la carte, et le suivi redevient a envoyer. Renvoie le nombre de commandes encore a confirmer.
    Une lecture d'Etsy qui echoue ne conclut rien."""
    if not (E.etsy and E.base and E.etsy.est_connecte()):
        return 0
    restantes = 0
    for c in E.base.commandes_a_expedier():
        rid = c["etsy_receipt_id"]
        if not c.get("suivi_envoye_le") or fausse(rid):
            continue
        try:
            b = E.etsy.commande(rid)
        except Exception:  # noqa: BLE001
            restantes += 1
            continue
        statut = (b.get("status") or "").lower()
        if b.get("is_shipped") or statut == "completed":
            E.base.maj(rid, a_expedier=0, alerte_etsy=None)
            E.base.journal("etsy", "Expédition confirmée par Etsy : commande passée dans « Expédiées »", rid)
        elif statut in ("canceled", "fully refunded"):
            E.base.maj(rid, a_expedier=0)
            E.base.journal("etsy", f"Commande {statut} sur Etsy : retirée de « À expédier »", rid)
        elif conclure:
            E.base.maj(rid, suivi_envoye_le=None, alerte_etsy=ALERTE_NON_EXPEDIEE)
            E.base.journal("etsy", "Vérification : la commande est encore ouverte sur Etsy, le suivi n'est pas passé", rid)
            E.erreur = "Suivi pas passé sur Etsy pour au moins une commande : voir la carte en rouge dans « Suivi à envoyer »."
        else:
            restantes += 1
    return restantes


def _verifier_en_fond(attentes: tuple) -> None:
    import time
    if not _verrou_verification.acquire(blocking=False):
        _relancer_verification[0] = True   # une verification tourne : elle repartira de zero pour les nouvelles
        return
    try:
        while True:
            _relancer_verification[0] = False
            for i, attente in enumerate(attentes):
                time.sleep(attente)
                if not verifier_expediees(conclure=i == len(attentes) - 1) or _relancer_verification[0]:
                    break
            if not _relancer_verification[0]:
                break
            attentes = ATTENTES_VERIFICATION
    finally:
        _verrou_verification.release()


def lancer_verification(attentes: tuple | None = None) -> None:
    """Verification en fond : la page se met a jour seule quand Etsy confirme."""
    threading.Thread(target=_verifier_en_fond, args=(attentes or ATTENTES_VERIFICATION,), daemon=True).start()


@app.post("/etsy/suivi")
async def envoyer_suivi_etsy(request: Request):
    brut = (await request.body()).decode("utf-8")
    form = {k: v[-1] for k, v in parse_qs(brut, keep_blank_values=True).items()}
    ids = [int(x) for x in re.findall(r"\d+", form["ids"])] if "ids" in form else None
    _envoyer_suivis(ids, _jours(form), _notes(form))
    return RedirectResponse(URL_COMMANDES, status_code=303)


@app.get("/exports/{nom}")
def telecharger_export(nom: str):
    chemin = DOSSIER_EXPORTS / Path(nom).name
    if not chemin.is_file():
        return HTMLResponse("Fichier introuvable.", status_code=404)
    types = {".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".json": "application/json"}
    return Response(chemin.read_bytes(), media_type=types.get(chemin.suffix, "text/csv"),
                    headers={"Content-Disposition": f'attachment; filename="{chemin.name}"'})


# ---------- banc d'essai : analyse rejouee sur des commandes deja expediees ----------
class Essai:
    en_cours = False
    erreur: str | None = None
    resultats: list[dict] = []   # garde en memoire seulement, jamais enregistre
    fait = 0
    total = 0
    # Exemples donnes par Mehdi : Royaume-Uni (mention sur la boite) et message cadeau.
    en_plus = "4266605032 3947788326"


def _essai(nombre: int, en_plus: list[int]) -> None:
    try:
        bruts = E.etsy.commandes_expediees_recentes(nombre) if nombre > 0 else []
        vus = {b.get("receipt_id") for b in bruts}
        for rid in en_plus:  # commandes precises a inclure dans l'essai
            if rid not in vus:
                bruts.insert(0, E.etsy.commande(rid))
        fiches = [fiche.construire(b) for b in bruts]
        fiches = [f for f in fiches if f["service"] != "non_traite"]
        Essai.total = len(fiches)

        def sur_resultat(f: dict, adresse: dict | None, erreur: str | None) -> None:
            c = {"etsy_receipt_id": f["etsy_receipt_id"], "statut": "essai", "fiche": f,
                 "adresse": adresse, "corrections": {}, "erreur_analyse": erreur}
            Essai.resultats.append(vue.effective(c))
            Essai.fait = len(Essai.resultats)

        analyse.analyser_chacune(fiches, E.cfg.dossier, E.cfg.modele_ia, sur_resultat)
    except Exception as e:  # noqa: BLE001
        Essai.erreur = f"Essai interrompu : {e}"
    finally:
        Essai.en_cours = False


@app.get("/essai", response_class=HTMLResponse)
def page_essai(request: Request):
    if not E.etsy or not E.etsy.est_connecte():
        return RedirectResponse(URL_COMMANDES)
    return gabarits.TemplateResponse(request, "essai.html", {
        "en_cours": Essai.en_cours, "erreur": Essai.erreur, "resultats": Essai.resultats,
        "fait": Essai.fait, "total": Essai.total,
        "nb_alertes": sum(1 for r in Essai.resultats if r["alertes"]),
        "nb_cadeaux": sum(1 for r in Essai.resultats if r["a_message_cadeau"]),
        "nb_mentions": sum(1 for r in Essai.resultats if r["mention_boite"]),
        "resultats_tries": sorted(Essai.resultats, key=lambda r: (
            not r["a_message_cadeau"], not r["mention_boite"], not r["alertes"])),
        "en_plus": Essai.en_plus,
    })


@app.post("/essai")
async def lancer_essai(request: Request):
    form = {k: v[-1] for k, v in parse_qs((await request.body()).decode()).items()}
    try:
        nombre = max(0, min(int(form.get("nombre", "0") or 0), 100))
    except ValueError:
        nombre = 0
    with E.verrou:
        if not Essai.en_cours and E.etsy and E.etsy.est_connecte():
            Essai.en_cours, Essai.erreur, Essai.resultats = True, None, []
            Essai.fait = Essai.total = 0
            Essai.en_plus = form.get("en_plus", "").strip()
            extras = [int(x) for x in re.findall(r"\d{6,}", Essai.en_plus)][:10]
            threading.Thread(target=_essai, args=(nombre, extras), daemon=True).start()
    return RedirectResponse(URL_INTERFACE + "essai", status_code=303)


@app.get("/essai/apercu/{rid}")
def apercu_essai(rid: int):
    """Apercu de proforma pour une commande de l'essai (rien n'est enregistre)."""
    f = next((r for r in Essai.resultats if r["etsy_receipt_id"] == rid), None)
    if not f:
        return HTMLResponse("Commande absente de l'essai en cours.", status_code=404)
    try:
        pdf = proforma.generer(f, "APERÇU")
    except Exception as e:  # noqa: BLE001
        return HTMLResponse(f"Aperçu impossible : {e}", status_code=400)
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": "inline; filename=apercu-proforma.pdf"})


@app.get("/essai/etat")
def etat_essai():
    return JSONResponse({"en_cours": Essai.en_cours, "fait": Essai.fait})


# ---------- diagnostic : ce que l'API Etsy renvoie pour une commande ----------
MOTS_DIAG = ("gift", "message", "note", "personal", "wrap", "file", "pdf", "url", "print",
             "tax", "vat", "gst", "ioss", "customs", "duty")


def _montants(objet, chemin: str, sortie: list) -> None:
    """Tous les montants et devises d'une reponse Etsy (aucune donnee personnelle)."""
    if isinstance(objet, dict):
        if "amount" in objet and "divisor" in objet:
            sortie.append((chemin, f"{objet['amount'] / (objet['divisor'] or 100):.2f} {objet.get('currency_code', '')}"))
            return
        for k, v in objet.items():
            ici = f"{chemin}.{k}" if chemin else k
            if isinstance(v, (dict, list)):
                _montants(v, ici, sortie)
            elif "currency" in k.lower() or k.lower().startswith(("amount", "posted", "adjusted")):
                sortie.append((ici, v))
    elif isinstance(objet, list):
        for i, x in enumerate(objet[:5]):
            _montants(x, f"{chemin}[{i}]", sortie)


def _diag(objet, chemin: str, trouves: list, cles: set) -> None:
    if isinstance(objet, dict):
        for k, v in objet.items():
            ici = f"{chemin}.{k}" if chemin else k
            cles.add(ici)
            if any(m in k.lower() for m in MOTS_DIAG) and not isinstance(v, (dict, list)):
                trouves.append((ici, v))
                if isinstance(v, str) and "gift" in k.lower():
                    # Caracteres inhabituels, avec leur code Unicode, pour comprendre un texte illisible.
                    rares = sorted({ch for ch in v if ord(ch) > 0x7E or (ord(ch) < 0x20 and ch not in "\n\r\t")})
                    if rares:
                        trouves.append((ici + " (codes des caractères spéciaux)",
                                        "  ".join(f"U+{ord(ch):04X}" for ch in rares)))
                        trouves.append((ici + " (texte avec codes)",
                                        "".join(ch if ch not in rares else f"[{ord(ch):04X}]" for ch in v)))
            _diag(v, ici, trouves, cles)
    elif isinstance(objet, list):
        for x in objet[:5]:
            _diag(x, chemin + "[]", trouves, cles)


_CLES_FISCALES = re.compile(r"tax|vat|gst|cost|price|total|discount|country_iso|payment|currency|is_|status", re.I)


def _champs_fiscaux(objet, chemin: str, sortie: dict) -> None:
    """Garde les champs de montants, taxes et etats d'une commande brute. Aucune donnee
    personnelle : ni nom, ni adresse, ni e-mail, ni message."""
    if isinstance(objet, dict):
        if set(objet) >= {"amount", "divisor"}:
            sortie[chemin] = f"{objet['amount'] / (objet['divisor'] or 1):.2f} {objet.get('currency_code', '')}".strip()
            return
        for k, v in objet.items():
            if isinstance(v, (dict, list)) or _CLES_FISCALES.search(k):
                _champs_fiscaux(v, f"{chemin}.{k}" if chemin else k, sortie)
    elif isinstance(objet, list):
        for i, v in enumerate(objet):
            _champs_fiscaux(v, f"{chemin}[{i}]", sortie)
    elif _CLES_FISCALES.search(chemin.rsplit(".", 1)[-1]):
        sortie[chemin] = objet


@app.get("/diagnostic/fiscal")
def diagnostic_fiscal(recentes: int = 0):
    """Champs fiscaux de toutes les commandes de la base, pour chercher ce qui distingue
    les pays ou Etsy collecte la taxe."""
    import json as _json
    if recentes:
        # Lecture seule chez Etsy : les dernieres commandes, expediees ou non.
        bruts = E.etsy.commandes_recentes(min(int(recentes), 300))
    else:
        with E.base._cx() as cx:
            bruts = [_json.loads(l["brut"]) for l in
                     cx.execute("SELECT brut FROM commandes ORDER BY etsy_receipt_id").fetchall()]
    sortie = []
    for brut in bruts:
        l = {"etsy_receipt_id": brut.get("receipt_id")}
        champs: dict = {}
        _champs_fiscaux(brut, "", champs)
        sortie.append({"commande": l["etsy_receipt_id"], "pays": brut.get("country_iso"),
                       "cles": sorted(brut), "champs": champs})
    return JSONResponse(sortie)


@app.get("/diagnostic", response_class=HTMLResponse)
def diagnostic(request: Request, n: str = ""):
    if not E.etsy or not E.etsy.est_connecte():
        return RedirectResponse(URL_COMMANDES)
    ctx = {"n": n, "erreur": None, "trouves": [], "cles": [], "montants": []}
    if n.strip():
        try:
            brut = E.etsy.commande(int(n.strip()))
            trouves: list = []
            cles: set = set()
            _diag(brut, "", trouves, cles)
            ctx["trouves"], ctx["cles"] = trouves, sorted(cles)
            montants: list = []
            _montants(brut, "commande", montants)
            try:
                _montants(E.etsy.paiements(int(n.strip())), "paiement", montants)
            except Exception as e:  # noqa: BLE001
                montants.append(("paiement", f"lecture impossible : {e}"))
            ctx["montants"] = montants
        except ValueError:
            ctx["erreur"] = "Le numéro de commande doit être un nombre."
        except (ErreurEtsy, Exception) as e:  # noqa: BLE001
            ctx["erreur"] = str(e)
    return gabarits.TemplateResponse(request, "diagnostic.html", ctx)


# ---------- photos montrees dans les commandes ----------
# Choisies dans la page Produits (onglet Photos), copiees dans photos/fiches (cle « f-… »).
# L'ancien module « Photos des produits » (page /photos) est range dans archives/ depuis le 9 decembre.
@app.get("/photo/{cle}")
def photo(cle: str):
    p = photos.fichier(cle) if (cle.startswith("f-") or cle in photos.cles_valides()) else None
    if not p:
        return Response(status_code=404)
    return FileResponse(p, media_type=photos.TYPES[p.suffix.lower()], headers={"Cache-Control": "no-cache"})


# ---------- inventaire des produits et variantes (pour associer les photos) ----------
@app.get("/produits.json")
def produits_json(commandes: int = 200):
    """Annonces actives avec leurs variantes, et combinaisons vues dans les commandes recentes.
    Aucune donnee de client."""
    if not E.etsy or not E.etsy.est_connecte():
        return JSONResponse({"erreur": "non connecté"}, status_code=400)
    sortie: dict = {"annonces": [], "combinaisons_commandees": [], "erreurs": []}
    try:
        for a in E.etsy.annonces_actives():
            ligne = {"listing_id": a.get("listing_id"), "titre": a.get("title"), "variantes": {}}
            try:
                inv = (E.etsy.annonce(a["listing_id"]).get("inventory") or {})
                for prod in inv.get("products") or []:
                    for pv in prod.get("property_values") or []:
                        ligne["variantes"].setdefault(pv.get("property_name"), [])
                        for v in pv.get("values") or []:
                            if v not in ligne["variantes"][pv.get("property_name")]:
                                ligne["variantes"][pv.get("property_name")].append(v)
            except Exception as e:  # noqa: BLE001
                sortie["erreurs"].append(f"annonce {a.get('listing_id')} : {e}")
            sortie["annonces"].append(ligne)
    except Exception as e:  # noqa: BLE001
        sortie["erreurs"].append(f"annonces : {e}")
    try:
        vus: dict = {}
        for r in E.etsy.commandes_recentes(commandes):
            for t in r.get("transactions") or []:
                cle = (t.get("listing_id"), t.get("title"),
                       tuple((v.get("formatted_name"), v.get("formatted_value")) for v in t.get("variations") or []))
                vus[cle] = vus.get(cle, 0) + int(t.get("quantity") or 0)
        for (lid, titre, var), n in sorted(vus.items(), key=lambda x: (str(x[0][1]), str(x[0][2]))):
            sortie["combinaisons_commandees"].append(
                {"listing_id": lid, "titre": titre, "variantes": dict(var), "quantite": n})
    except Exception as e:  # noqa: BLE001
        sortie["erreurs"].append(f"commandes : {e}")
    return JSONResponse(sortie)


# ---------- connexion Etsy ----------
@app.get("/connexion")
def connexion():
    if not E.etsy:
        return RedirectResponse(URL_COMMANDES)
    return RedirectResponse(E.etsy.url_autorisation())


@app.get("/callback")
def retour_etsy(code: str | None = None, state: str | None = None,
                error: str | None = None, error_description: str | None = None):
    if not E.etsy:
        return RedirectResponse(URL_COMMANDES)
    if error or not code or not state:
        E.erreur = f"Etsy n'a pas autorisé la connexion : {error_description or error or 'réponse incomplète'}"
    else:
        try:
            E.etsy.terminer_autorisation(code, state)
            E.base.journal("connexion", "Connexion Etsy autorisée")
            E.message = "Connexion Etsy réussie."
            E.deja_recupere = False
        except ErreurEtsy as e:
            E.erreur = str(e)
    return RedirectResponse(URL_COMMANDES)


# ---------- redemarrage de l'outil (pour prendre en compte une mise a jour du code) ----------
@app.api_route("/redemarrer", methods=["GET", "POST"], response_class=HTMLResponse)
def redemarrer():
    import os
    import subprocess
    import sys
    import time

    def relancer() -> None:
        time.sleep(0.7)  # laisse partir la reponse
        env = dict(os.environ, MINDLY_REDEMARRAGE="1", PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
        options = {}
        # lance sans terminal (pythonw, icone Mindly Lab) : la nouvelle instance reste sans terminal
        if os.name == "nt" and not sys.executable.lower().endswith("pythonw.exe"):
            options["creationflags"] = subprocess.CREATE_NEW_CONSOLE
        subprocess.Popen([sys.executable, "-m", "app.main"], cwd=str(ICI.parent), env=env, **options)
        os._exit(0)

    threading.Thread(target=relancer, daemon=True).start()
    return HTMLResponse("""<!doctype html><meta charset="utf-8"><title>Redémarrage</title>
<body style="font:16px Segoe UI,sans-serif;padding:40px">Redémarrage de l'outil en cours…
<script>
async function attendre(){ try{ const r=await fetch("/etat",{cache:"no-store"}); if(r.ok){ location.href="/commandes"; return; } }catch(e){} setTimeout(attendre,1000); }
setTimeout(attendre,2500);
</script></body>""")


@app.get("/arreter", response_class=HTMLResponse)
def arreter():
    """Arrete l'outil (lance sans terminal depuis l'icone, il n'y a pas de fenetre a fermer)."""
    import os
    import time

    def finir() -> None:
        time.sleep(0.7)  # laisse partir la reponse
        os._exit(0)

    threading.Thread(target=finir, daemon=True).start()
    return HTMLResponse("""<!doctype html><meta charset="utf-8"><title>Outil arrêté</title>
<body style="font:16px Segoe UI,sans-serif;padding:40px">L'outil est arrêté. Pour le relancer : icône Mindly Lab.
<p style="color:#666;font-size:14px">Tant qu'il est arrêté, les étiquettes Coliship imprimées ne sont pas copiées et les résultats de Claude attendent le prochain lancement.</p>
</body>""")


def _serveur_retour_https() -> None:
    """Petit serveur https local, uniquement pour recevoir le retour d'Etsy."""
    cert, cle = certificat.assurer(E.cfg.dossier)
    conf = uvicorn.Config(
        app, host="127.0.0.1", port=E.cfg.port_retour,
        ssl_certfile=str(cert), ssl_keyfile=str(cle), log_level="warning",
    )
    uvicorn.Server(conf).run()


def _installer_composants_manquants() -> None:
    """Apres une mise a jour du code, installe les composants ajoutes a requirements.txt."""
    import importlib.util
    import subprocess
    import sys

    if importlib.util.find_spec("pypdf") is None or importlib.util.find_spec("fpdf") is None:
        print("  Installation d'un nouveau composant...")
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check",
                        "-r", str(ICI.parent / "requirements.txt")], check=False)


from . import gestion  # noqa: E402

gestion.installer(sys.modules[__name__])

from . import produits  # noqa: E402

produits.installer(sys.modules[__name__])


def _deja_lance() -> bool:
    """L'outil tourne-t-il deja sur ce PC ? (icone cliquee alors qu'il est ouvert)"""
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{config.PORT_INTERFACE}/etat", timeout=2) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def _journal_sans_terminal() -> None:
    """Lance sans terminal (pythonw) : messages et erreurs vont dans outil.log, a cote du venv
    (%LOCALAPPDATA%/mindly-expeditions), pour comprendre un demarrage qui echoue."""
    import os
    if sys.stdout is not None and sys.stderr is not None:
        return
    d = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "mindly-expeditions"
    d.mkdir(parents=True, exist_ok=True)
    f = d / "outil.log"
    if f.exists() and f.stat().st_size > 1_000_000:
        f.replace(d / "outil.ancien.log")
    sortie = open(f, "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = sortie
    print(f"--- démarrage {dt.datetime.now():%Y-%m-%d %H:%M:%S}")


def main() -> None:
    import os
    import time

    _journal_sans_terminal()
    redemarrage = os.environ.pop("MINDLY_REDEMARRAGE", None) == "1"
    if not redemarrage and _deja_lance():
        print(f"  L'outil tourne déjà : ouverture de {URL_INTERFACE}")
        try:
            profil = config.charger().profil_chrome
        except Exception:  # noqa: BLE001
            profil = config.PROFIL_CHROME
        navigateur.ouvrir([URL_INTERFACE], profil)
        return
    _installer_composants_manquants()
    if redemarrage:
        time.sleep(1.5)  # attend que l'ancienne instance ait libere les ports
    demarrer_etat()
    if E.cfg:
        threading.Thread(target=_serveur_retour_https, daemon=True).start()
    # Copie des etiquettes Coliship au moment de leur impression (le module les efface ensuite).
    etiquettes.demarrer(journal=lambda texte: E.base.journal("etiquette", texte) if E.base else print("  " + texte))
    if E.base:   # numeros de colis et depots de Claude relus chaque seconde : la page Commandes se met a jour seule
        threading.Thread(target=_surveiller, daemon=True).start()
        if E.cfg:   # suivis envoyes avant un redemarrage, pas encore confirmes par Etsy
            lancer_verification((3, 10, 30))
    if not redemarrage:
        profil = E.cfg.profil_chrome if E.cfg else config.PROFIL_CHROME

        def module_coliship() -> None:
            texte = etiquettes.lancer_module_coliship()
            if texte and E.base:
                E.base.journal("etiquette", texte)
        threading.Thread(target=module_coliship, daemon=True).start()
        threading.Timer(1.5, lambda: navigateur.ouvrir(navigateur.onglets_demarrage(URL_INTERFACE), profil)).start()
    print(f"\n  Outil d'expédition Mindly Lab : {URL_INTERFACE}")
    print("  Laisse cette fenêtre ouverte. Ferme-la pour arrêter l'outil.\n")
    uvicorn.run(app, host="127.0.0.1", port=config.PORT_INTERFACE, log_level="warning")


if __name__ == "__main__":
    main()
