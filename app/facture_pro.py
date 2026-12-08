"""Factures pour clients professionnels (modele 7C valide par Mehdi le 8 decembre 2026).

Numerotation : FP-AAAA-NNNN, compteur continu qui repart a 0001 chaque annee, attribue
au moment de la creation seulement. Avoirs : AV-AAAA-NNNN. Le numero suivant est le plus
grand numero trouve dans le dossier des factures pro et dans la base, plus un. Un fichier
existant n'est jamais ecrase. Une facture creee ne se modifie pas : elle se corrige par un avoir.
"""
from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

ICI = Path(__file__).parent
POLICES = ICI / "static" / "polices"
LOGO = ICI / "static" / "logo-facture.png"
SOUS_DOSSIER = "FACTURES_PROS"
PREFIXES = {"facture": "FP", "avoir": "AV"}

MOIS = {"fr": ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
               "novembre", "décembre"],
        "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
               "November", "December"]}

TEXTES = {
    "fr": {"facture": "FACTURE", "avoir": "AVOIR", "numero": "NUMÉRO", "vendeur": "VENDEUR", "client": "CLIENT", "contact": "CONTACT", "email": "E-mail : ", "tel": "Téléphone : ",
           "designation": "DÉSIGNATION", "quantite": "QUANTITÉ", "pu": "PRIX UNITAIRE",
           "montant": "MONTANT", "ht": "Total hors taxes", "tva": "TVA", "na": "non applicable", "total": "Total",
           "acquittee": "Facture acquittée",
           "payee": "Payée via Etsy le {date}, commande n° {commande}. Aucun paiement à effectuer.",
           "payee_sans": "Payée le {date}. Aucun paiement à effectuer.",
           "avoir_titre": "Avoir sur la facture {origine}",
           "avoir_texte": "Cet avoir annule la facture n° {origine} du {date_origine}.",
           "mention": "TVA non applicable, art. 293 B du CGI. Nature de l'opération : livraison de biens.",
           "vente": " Date de la vente : {date}.", "tva_client": "N° TVA", "banque": "Coordonnées bancaires",
           "page": "Page {n}"},
    "en": {"facture": "INVOICE", "avoir": "CREDIT NOTE", "numero": "NUMBER", "vendeur": "SELLER", "client": "CUSTOMER", "contact": "CONTACT", "email": "Email: ", "tel": "Phone: ",
           "designation": "DESCRIPTION", "quantite": "QUANTITY", "pu": "UNIT PRICE",
           "montant": "AMOUNT", "ht": "Total excluding tax", "tva": "VAT", "na": "not applicable", "total": "Total",
           "acquittee": "Paid in full",
           "payee": "Paid via Etsy on {date}, order no. {commande}. No payment due.",
           "payee_sans": "Paid on {date}. No payment due.",
           "avoir_titre": "Credit note for invoice {origine}",
           "avoir_texte": "This credit note cancels invoice no. {origine} dated {date_origine}.",
           "mention": "TVA non applicable, art. 293 B du CGI (VAT not applicable, article 293 B of the French "
                      "General Tax Code). Nature of the transaction: supply of goods.",
           "vente": " Date of sale: {date}.", "tva_client": "VAT ID", "banque": "Bank details", "page": "Page {n}"},
}

NOIR, GRIS, CLAIR, TRAIT = (26, 29, 33), (91, 100, 112), (244, 245, 247), (227, 230, 234)
BANDE = (28, 28, 28)


class ErreurFacture(Exception):
    pass


# ---------- mise en forme ----------
def date_longue(d: dt.date, langue: str) -> str:
    return f"{d.day} {MOIS[langue][d.month - 1]} {d.year}"


def lire_date(texte: str) -> dt.date | None:
    """Accepte 2026-12-08 et 08/12/2026."""
    texte = (texte or "").strip()
    for modele in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return dt.datetime.strptime(texte, modele).date()
        except ValueError:
            pass
    return None


def montant(v: float, devise: str, langue: str) -> str:
    signe = "-" if v < -0.004 else ""
    brut = f"{abs(v):,.2f}"
    if langue == "fr":
        brut = brut.replace(",", " ").replace(".", ",")
        return f"{signe}{brut} {'€' if devise in ('EUR', '') else devise}"
    return f"{signe}€{brut}" if devise in ("EUR", "") else f"{signe}{devise} {brut}"


def nombre(texte) -> float:
    """Lit un nombre saisi a la francaise ou a l'anglaise. Vide = 0."""
    t = str(texte if texte is not None else "").replace(" ", "").replace(" ", "").replace("€", "").replace(",", ".")
    return float(t) if t else 0.0


def libelle_identifiant(ident: str, langue: str) -> str:
    """« SIREN 123 456 789 » pour neuf chiffres, « SIRET » pour quatorze, sinon numero de TVA."""
    ident = " ".join((ident or "").split())
    if not ident:
        return ""
    chiffres = re.sub(r"\s", "", ident)
    if re.fullmatch(r"\d{9}", chiffres):
        return f"SIREN {chiffres[:3]} {chiffres[3:6]} {chiffres[6:]}"
    if re.fullmatch(r"\d{14}", chiffres):
        return f"SIRET {chiffres[:3]} {chiffres[3:6]} {chiffres[6:9]} {chiffres[9:]}"
    if re.match(r"(?i)(siren|siret|tva|vat|ust|n°)", ident):
        return ident
    return f"{TEXTES[langue]['tva_client']} {ident}"


def total(lignes: list[dict]) -> float:
    return round(sum(round(l["quantite"] * l["prix"], 2) for l in lignes), 2)


def _lignes_texte(texte: str) -> list[str]:
    return [l.strip() for l in (texte or "").replace("\r", "").split("\n") if l.strip()]


# ---------- PDF ----------
def generer(d: dict) -> bytes:
    """Dessine la facture et renvoie le PDF.

    d : numero, date (date), langue, genre, vendeur {nom_commercial, nom_legal, adresse, siret, email,
    telephone, iban, bic}, client {societe, contact, adresse, identifiant}, lignes
    [{designation, detail, quantite, prix}], devise, commande, date_vente (date), origine, date_origine.
    """
    from fpdf import FPDF

    langue = d.get("langue") if d.get("langue") in TEXTES else "fr"
    T = TEXTES[langue]
    genre = d.get("genre") or "facture"
    v, c = d["vendeur"], d["client"]
    devise = d.get("devise") or "EUR"
    signe = -1 if genre == "avoir" else 1
    G, D, L = 16.0, 194.0, 178.0  # marges gauche et droite, largeur utile (mm)

    # pied de page : identite, contact, banque (si renseignee). Chaque bloc = (titre, lignes).
    pied = [(v.get("nom_commercial") or "", [x for x in (
        v.get("nom_legal"), f"SIRET {v['siret']}" if v.get("siret") else "", ", ".join(_lignes_texte(v.get("adresse", "")))) if x])]
    contact = [x for x in (T["email"] + v["email"] if v.get("email") else "", T["tel"] + v["telephone"] if v.get("telephone") else "") if x]
    if contact:
        pied.append((T["contact"], contact))
    if v.get("iban"):
        pied.append((T["banque"].upper(), [f"IBAN {v['iban']}"] + ([f"BIC {v['bic']}"] if v.get("bic") else [])))

    class Page(FPDF):
        def footer(self):
            self.set_y(-29)
            self.set_draw_color(*TRAIT)
            self.line(G, self.get_y(), D, self.get_y())
            y = self.get_y() + 3
            self.set_text_color(*GRIS)
            larg = L / max(len(pied), 1)
            for i, (titre, lignes) in enumerate(pied):
                self.set_xy(G + i * larg, y)
                self.set_font("Inter", "B", 7.5)
                self.multi_cell(larg - 4, 3.8, titre, new_x="LEFT", new_y="NEXT", align="L")
                self.set_font("Inter", "", 7.5)
                for texte in lignes:
                    self.set_x(G + i * larg)
                    self.multi_cell(larg - 4, 3.6, texte, new_x="LEFT", new_y="NEXT", align="L")
            if self.page_no() > 1 or self.pages_count > 1:
                self.set_xy(G, -8)
                self.set_font("Inter", "", 7)
                self.cell(L, 4, T["page"].format(n=self.page_no()), align="R")

    p = Page(format="A4", unit="mm")
    p.add_font("Inter", "", str(POLICES / "Inter-Regular.ttf"))
    p.add_font("Inter", "B", str(POLICES / "Inter-Bold.ttf"))
    p.set_margins(G, 14, 16)
    p.set_auto_page_break(True, margin=32)
    p.set_title(f"{T[genre].capitalize()} {d['numero']}")
    p.set_author(v.get("nom_commercial") or "")
    p.add_page()

    # bandeau : logo a gauche, titre au centre, numero et date a droite
    H = 42.0
    p.set_fill_color(*BANDE)
    p.rect(0, 0, 210, H, style="F")
    if LOGO.exists():
        p.image(str(LOGO), x=G, y=7, h=28)
    else:
        p.set_xy(G, 16)
        p.set_font("Inter", "B", 16)
        p.set_text_color(255, 255, 255)
        p.cell(50, 8, v.get("nom_commercial") or "")
    p.set_text_color(255, 255, 255)
    p.set_font("Inter", "B", 28 if len(T[genre]) < 9 else 22)
    p.set_xy(55, 14)
    p.cell(100, 14, T[genre], align="C")
    p.set_xy(150, 10)
    p.set_font("Inter", "B", 7.5)
    p.set_text_color(169, 176, 186)
    p.cell(D - 150, 4, T["numero"], align="R")
    p.set_xy(140, 15)
    p.set_font("Inter", "B", 15)
    p.set_text_color(255, 255, 255)
    p.cell(D - 140, 8, str(d["numero"]), align="R")
    p.set_xy(140, 24)
    p.set_font("Inter", "", 10)
    p.set_text_color(213, 217, 223)
    p.cell(D - 140, 5, date_longue(d["date"], langue), align="R")

    # trois blocs : vendeur, facture a, livre a
    def bloc(x, larg, titre, lignes, gras_premiere=True):
        p.set_xy(x, H + 10)
        p.set_font("Inter", "B", 7.5)
        p.set_text_color(*GRIS)
        p.cell(larg, 4, titre)
        p.set_xy(x, H + 15.5)
        for i, (texte, gris) in enumerate(lignes):
            p.set_font("Inter", "B" if (i == 0 and gras_premiere) else "", 9.5)
            p.set_text_color(*(GRIS if gris else NOIR))
            p.set_x(x)
            p.multi_cell(larg - 3, 4.8, texte, new_x="LEFT", new_y="NEXT")
        return p.get_y()

    vend = [(v.get("nom_commercial") or "", False), (v.get("nom_legal") or "", False)]
    vend += [(l, False) for l in _lignes_texte(v.get("adresse", ""))]
    if v.get("siret"):
        vend.append((f"SIRET {v['siret']}", True))
    cli = [(c.get("societe") or c.get("contact") or "", False)]
    if c.get("societe") and c.get("contact"):
        cli.append((c["contact"], False))
    cli += [(l, False) for l in _lignes_texte(c.get("adresse", ""))]
    ident = libelle_identifiant(c.get("identifiant", ""), langue)
    if ident:
        cli.append((ident, True))
    col = L / 2
    bas = max(bloc(G, col, T["vendeur"], [x for x in vend if x[0]]),
              bloc(G + col, col, T["client"], [x for x in cli if x[0]]))

    # tableau
    y = bas + 9
    lq, lpu, lm = 24.0, 32.0, 32.0
    ld = L - lq - lpu - lm

    def entete(y):
        p.set_fill_color(*CLAIR)
        p.rect(G, y, L, 8, style="F")
        p.set_font("Inter", "B", 7.5)
        p.set_text_color(*GRIS)
        p.set_xy(G + 2, y + 2)
        p.cell(ld - 2, 4, T["designation"])
        p.cell(lq, 4, T["quantite"], align="R")
        p.cell(lpu, 4, T["pu"], align="R")
        p.cell(lm - 2, 4, T["montant"], align="R")
        return y + 8

    y = entete(y)
    for l in d["lignes"]:
        p.set_font("Inter", "B", 9.5)
        h = 4.8 * len(p.multi_cell(ld - 4, 4.8, l["designation"], dry_run=True, output="LINES"))
        if l.get("detail"):
            p.set_font("Inter", "", 8)
            h += 4 * len(p.multi_cell(ld - 4, 4, l["detail"], dry_run=True, output="LINES"))
        if y + h + 6 > 297 - 32:
            p.add_page()
            y = entete(16)
        p.set_xy(G + 2, y + 3)
        p.set_font("Inter", "B" if l.get("detail") else "", 9.5)
        p.set_text_color(*NOIR)
        p.multi_cell(ld - 4, 4.8, l["designation"], new_x="LEFT", new_y="NEXT")
        if l.get("detail"):
            p.set_font("Inter", "", 8)
            p.set_text_color(*GRIS)
            p.multi_cell(ld - 4, 4, l["detail"], new_x="LEFT", new_y="NEXT")
        p.set_font("Inter", "", 9.5)
        p.set_text_color(*NOIR)
        p.set_xy(G + ld, y + 3)
        q = l["quantite"]
        p.cell(lq, 4.8, str(int(q)) if float(q).is_integer() else str(q).replace(".", "," if langue == "fr" else "."), align="R")
        p.cell(lpu, 4.8, montant(signe * l["prix"], devise, langue), align="R")
        p.cell(lm - 2, 4.8, montant(signe * round(q * l["prix"], 2), devise, langue), align="R")
        y += h + 6
        p.set_draw_color(*TRAIT)
        p.line(G, y, D, y)

    # encart de paiement a gauche, totaux a droite
    if y + 40 > 297 - 32:
        p.add_page()
        y = 16
    y += 8
    tot = signe * total(d["lignes"])
    lt = 76.0
    xt = D - lt
    p.set_font("Inter", "", 9.5)
    p.set_text_color(*NOIR)
    p.set_xy(xt, y)
    p.cell(lt / 2, 6, T["ht"])
    p.cell(lt / 2 - 2, 6, montant(tot, devise, langue), align="R")
    p.set_text_color(*GRIS)
    p.set_xy(xt, y + 6)
    p.cell(lt / 2, 6, T["tva"])
    p.cell(lt / 2 - 2, 6, T["na"], align="R")
    p.set_draw_color(*NOIR)
    p.set_line_width(0.4)
    p.line(xt, y + 14, D, y + 14)
    p.set_line_width(0.2)
    p.set_text_color(*NOIR)
    p.set_font("Inter", "B", 13)
    p.set_xy(xt, y + 16)
    p.cell(lt / 2, 8, T["total"])
    p.cell(lt / 2 - 2, 8, montant(tot, devise, langue), align="R")

    le = L - lt - 10
    if genre == "avoir":
        titre = T["avoir_titre"].format(origine=d.get("origine", ""))
        texte = T["avoir_texte"].format(origine=d.get("origine", ""),
                                        date_origine=date_longue(d["date_origine"], langue) if d.get("date_origine") else "")
        fond, encre = (255, 241, 232), (154, 52, 18)
    else:
        titre = T["acquittee"]
        jour = date_longue(d.get("date_vente") or d["date"], langue)
        texte = (T["payee"] if d.get("commande") else T["payee_sans"]).format(date=jour, commande=d.get("commande"))
        fond, encre = (230, 244, 236), (23, 97, 61)
    p.set_font("Inter", "", 8.5)
    nb = len(p.multi_cell(le - 8, 4.2, texte, dry_run=True, output="LINES"))
    hb = 5 + 5.5 + nb * 4.2 + 4
    p.set_fill_color(*fond)
    p.rect(G, y, le, hb, style="F", round_corners=True, corner_radius=2)
    p.set_text_color(*encre)
    p.set_xy(G + 4, y + 4)
    p.set_font("Inter", "B", 9.5)
    p.cell(le - 8, 5, titre)
    p.set_xy(G + 4, y + 9.5)
    p.set_font("Inter", "", 8.5)
    p.multi_cell(le - 8, 4.2, texte, new_x="LEFT", new_y="NEXT", align="L")

    y = max(y + hb, y + 26) + 8
    mention = T["mention"]
    if genre == "facture" and d.get("date_vente"):
        mention += T["vente"].format(date=date_longue(d["date_vente"], langue))
    p.set_xy(G, y)
    p.set_font("Inter", "", 8)
    p.set_text_color(*GRIS)
    p.multi_cell(L, 4, mention, align="L")
    return bytes(p.output())


# ---------- numerotation et fichiers ----------
def dossier_pro(dossier_factures: Path) -> Path:
    return Path(dossier_factures) / SOUS_DOSSIER


def prochain_numero(dossier: Path, genre: str, annee: int, deja: list[str] = ()) -> tuple[str, int]:
    """Numero suivant de la serie de l'annee : plus grand numero du dossier et de la base, plus un."""
    prefixe = PREFIXES[genre]
    modele = re.compile(rf"{prefixe}-{annee}-(\d{{4,}})")
    plus_grand = 0
    noms = list(deja)
    if dossier.is_dir():
        noms += [x.name for x in dossier.iterdir() if x.is_file()]
    for nom in noms:
        m = modele.match(nom)
        if m:
            plus_grand = max(plus_grand, int(m.group(1)))
    suivant = plus_grand + 1
    return f"{prefixe}-{annee}-{suivant:04d}", suivant


def nom_fichier(numero: str, client: str) -> str:
    client = re.sub(r'[\\/:*?"<>|\r\n\t]', " ", client or "")
    client = " ".join(client.split()).rstrip(". ")[:80]
    return f"{numero} - {client}.pdf" if client else f"{numero}.pdf"


def creer(d: dict, dossier_factures: Path, deja: list[str] = ()) -> tuple[str, Path]:
    """Attribue le numero, ecrit le PDF dans FACTURES_PROS. Renvoie (numero, chemin). N'ecrase jamais."""
    racine = Path(dossier_factures)
    if not racine.is_dir():
        raise ErreurFacture(f"Dossier des factures introuvable : {racine}")
    dossier = dossier_pro(racine)
    dossier.mkdir(exist_ok=True)
    genre = d.get("genre") or "facture"
    numero, _ = prochain_numero(dossier, genre, d["date"].year, deja)  # dossier relu juste avant la creation
    contenu = generer({**d, "numero": numero})
    c = d["client"]
    chemin = dossier / nom_fichier(numero, c.get("societe") or c.get("contact") or "")
    try:
        with open(chemin, "xb") as fh:
            fh.write(contenu)
    except FileExistsError as e:
        raise ErreurFacture(f"Le fichier {chemin.name} existe déjà : rien n'a été écrasé.") from e
    return numero, chemin
