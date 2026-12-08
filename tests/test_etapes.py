# Tests du rangement des commandes par etape. Fiches fictives, aucun acces a la base ni a Etsy.
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import etapes as ET

def fiche(**k):
    f = {"etsy_receipt_id": 1, "statut": "nouvelle", "service": "coliship", "alertes": [], "adresse_analysee": True,
         "nom": "Doe", "numero_voie": "1 Test St", "commune": "Testville", "poids_colis_kg": 0.25,
         "n_suivi": None, "suivi_envoye_le": None, "exporte_le": None, "a_message_cadeau": False,
         "mention_boite": "", "proforma_requise": False, "n_facture": None, "articles_prepa": []}
    f.update(k)
    return f

# etape
assert ET.etape(fiche()) == "preparer"
assert ET.etape(fiche(alertes=["Code postal vide."])) == "verifier"
assert ET.etape(fiche(adresse_analysee=False)) == "verifier"
assert ET.etape(fiche(service="non_traite")) == "verifier"
assert ET.etape(fiche(nom="")) == "verifier"
assert ET.etape(fiche(statut="préparée")) == "en_cours"
assert ET.etape(fiche(statut="préparée", n_suivi="CB123456789FR")) == "suivi"
assert ET.etape(fiche(n_suivi="CB123456789FR")) == "suivi"          # saisi a la main
assert ET.etape(fiche(n_suivi="CB1", suivi_envoye_le="2026-12-08T10:00:00")) == "expediee"
assert ET.etape(fiche(statut="ignorée")) == "ignoree"
assert ET.etape(fiche(statut="préparée", alertes=["x"])) == "en_cours"  # deja partie : l'alerte ne la ramene pas
print("etape ok")

# raisons de verification, sans doublon, alertes d'abord
r = ET.raisons(fiche(alertes=["Commune vide."], commune=""))
assert r[0] == "Commune vide." and "La commune est vide." in r, r
assert ET.raisons(fiche(adresse_analysee=False))[0] == "Adresse pas encore analysée par l'IA."
assert ET.raisons(fiche()) == []
print("raisons ok")

# rappels
assert ET.rappels(fiche()) == []
r = ET.rappels(fiche(a_message_cadeau=True, mention_boite="Gift", proforma_requise=True))
assert [x["genre"] for x in r] == ["cadeau", "boite", "proforma"], r
assert r[1]["texte"] == "Écrire sur la boîte : Gift"
print("rappels ok")

# fin du numero de suivi
assert ET.fin_suivi("CB123456789FR") == "6789"
assert ET.fin_suivi("6A12345678901") == "8901"
assert ET.fin_suivi("") == "" and ET.fin_suivi(None) == "" and ET.fin_suivi("AB12") == "AB12"
print("fin_suivi ok")

# stock a sortir : par modele, plus grande quantite d'abord, puis ordre alphabetique
fs = [fiche(articles_prepa=[{"l": "Modele B", "q": 2, "p": "b.jpg"}, {"l": "Modele A", "q": 1, "p": ""}]),
      fiche(articles_prepa=[{"l": "Modele A", "q": 1, "p": "a.jpg"}, {"l": "Modele C", "q": 2, "p": ""}])]
s = ET.stock(fs)
assert [(x["libelle"], x["quantite"]) for x in s] == [("Modele A", 2), ("Modele B", 2), ("Modele C", 2)], s
assert s[0]["photo"] == "a.jpg"   # la premiere photo connue
assert ET.total_cubes(fs) == 6
print("stock ok")

# ordre de preparation : etiquettes deja demandees d'abord (ordre d'impression), puis le reste, a verifier en dernier
a = fiche(etsy_receipt_id=10, statut="préparée", exporte_le="2026-12-08T09:00:00", n_suivi="CB1")
b = fiche(etsy_receipt_id=11, statut="préparée", exporte_le="2026-12-08T08:00:00")
c = fiche(etsy_receipt_id=5)
d = fiche(etsy_receipt_id=3, alertes=["x"])
e = fiche(etsy_receipt_id=4, statut="ignorée")
f = fiche(etsy_receipt_id=6, n_suivi="CB2", suivi_envoye_le="2026-12-08T10:00:00")
assert [x["etsy_receipt_id"] for x in ET.a_preparer([a, b, c, d, e, f])] == [11, 10, 5, 3]
print("ordre ok")

# colonnes : une liste par etape affichee, expediees dans la colonne suivi, ignorees a part
col = ET.colonnes([a, b, c, d, e, f])
assert [k for k, _ in ET.COLONNES] == ["verifier", "preparer", "en_cours", "suivi"]
assert [x["etsy_receipt_id"] for x in col["verifier"]] == [3]
assert [x["etsy_receipt_id"] for x in col["suivi"]] == [10, 6]
assert [x["etsy_receipt_id"] for x in col["ignoree"]] == [4]
print("TOUT OK")
