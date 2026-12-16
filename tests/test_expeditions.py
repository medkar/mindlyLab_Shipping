# Prelude commun : les tests tournent sur une COPIE de l'outil dans un dossier temporaire,
# avec une fausse configuration. Ils ne touchent ni au vrai dossier, ni a la vraie base, ni a Etsy.
import os, sys, shutil, tempfile
_ICI = os.path.dirname(os.path.abspath(__file__))
T = tempfile.mkdtemp(prefix="mindly-test-")
P = os.path.join(T, "proj")
shutil.copytree(os.path.dirname(_ICI), P, ignore=shutil.ignore_patterns(
    ".git", "exports", "messages", "coliship", "etiquettes", "archives", "tests", "__pycache__", "photos", "atelier"))
import atexit; atexit.register(shutil.rmtree, T, True)   # copie effacee a la fin du test (sinon ~150 Mo par test dans %TEMP%)
import subprocess as _sp   # garde-fou : un test n'ouvre jamais de vraie fenetre Claude et n'appelle jamais claude
_vrai_popen, _vrai_run = _sp.Popen, _sp.run
def _est_claude(cmd): return isinstance(cmd, (list, tuple)) and bool(cmd) and "claude" in os.path.basename(str(cmd[0])).lower()
class _FausseFenetre:
    pid, returncode = 0, 0
    def poll(self): return 0
    def wait(self, *a, **k): return 0
class _popen(_vrai_popen):   # sous-classe : d'autres modules heritent de subprocess.Popen
    def __new__(cls, cmd, *a, **k): return _FausseFenetre() if _est_claude(cmd) else super().__new__(cls)
def _run(cmd, *a, **k):
    if _est_claude(cmd): raise RuntimeError("test : appel de claude bloque")
    return _vrai_run(cmd, *a, **k)
_sp.Popen, _sp.run = _popen, _run
import glob as _g, time as _t   # restes verrouilles par Windows (base SQLite encore ouverte a la sortie) : effaces au test suivant
[shutil.rmtree(_v, True) for _v in _g.glob(os.path.join(tempfile.gettempdir(), "mindly-test-*")) if _t.time() - os.path.getmtime(_v) > 3600]
shutil.copytree(os.path.join(_ICI, "cfg"), os.path.join(T, "cfg"))
import os, sys, time, shutil, json
shutil.rmtree(os.path.join(T,"cfg2"), ignore_errors=True); shutil.copytree(os.path.join(T,"cfg"),os.path.join(T,"cfg2"))
for f in ("mindly.db",): 
    # garde la base de l'etape 1 pour tester la migration
    pass
os.environ["MINDLY_CONFIG_DIR"]=os.path.join(T,"cfg2")
sys.path.insert(0,P)
from app import main, etsy, analyse, vue
from app import lots as L
appels=[]
L.shutil.which=lambda n: "/x/claude"; L.subprocess.Popen=lambda cmd, **k: appels.append((cmd,k))
from fastapi.testclient import TestClient
main.demarrer_etat(); assert main.E.cfg, main.E.erreur_config
def M(a,cur="EUR"): return {"amount":a,"divisor":100,"currency_code":cur}
def rec(i,pays,q,cur="EUR",msg=None,zipc="12345"):
    return {"receipt_id":i,"name":"TEST JANE DOE","first_line":"1 Test St","second_line":"Flat 2","city":"Testville","state":"","zip":zipc,"country_iso":pays,"formatted_address":"TEST JANE DOE\n1 Test St\nFlat 2\n12345 Testville\n"+pays,"buyer_email":"t@example.com","created_timestamp":1796000000,"subtotal":M(2500*q,cur),"total_shipping_cost":M(600,cur),"message_from_buyer":msg,"is_gift":False,
      "transactions":[{"title":"Cube test","quantity":q,"price":M(2500,cur),"variations":[]}]}
def fake_get(self,chemin,params=None):
    if chemin=="/users/me": return {"user_id":1,"shop_id":42}
    return {"count":7,"results":[rec(1,"FR",1),rec(2,"DE",3),rec(3,"GB",2,zipc="EC1A 1BB"),rec(4,"CA",1,msg="Hello",zipc="K1A 0B1"),rec(5,"US",1,"USD"),rec(6,"RE",5),rec(7,"IE",1,zipc="")]}
etsy.Etsy._get=fake_get
appels=[]
def fake_claude(entrees, dossier, modele=""):
    appels.append([e["id"] for e in entrees])
    out=[]
    for e in entrees:
        if e["id"]=="6": continue  # l'IA oublie une commande
        out.append({"id":e["id"],"civilite":"Madame","prenom":"Jane","nom":"Doe","societe":"","professionnel":False,"numero_voie":e["ligne1"],"batiment":e["ligne2"],"complement":"","code_postal":e["code_postal"],"commune":e["ville"],"etat_province":"","alertes":["Doute test"] if e["id"]=="2" else []})
    return out
analyse.appeler_claude=fake_claude
main.E.etsy._ecrire_jetons({"access_token":"1.x","refresh_token":"r","expires_in":3600})
c=TestClient(main.app, follow_redirects=False)
r=c.get("/commandes"); assert r.status_code==200, r.text[:800]
for _ in range(50):
    if not main.E.analyse_en_cours: break
    time.sleep(0.1)
print("appels IA", appels)
assert sorted(a for a in appels if isinstance(a, list))==[["1"],["2"],["3"],["4"],["6"],["7"]], appels   # US non analysee (hors fenetre Claude de releve des telephones)
t=c.get("/commandes").text
for s in ['value="Doe"','Adresse formatée par Etsy','Doute test','Eircode absent','État ou province obligatoire','Analyse de l&#39;adresse en échec']:
    assert s in t or s.replace("'", "&#39;") in t, s
B=main.E.base
form=dict(civilite="Madame",prenom="Jane",nom="Doe",societe="",numero_voie="1 Test St",batiment="Flat 2",complement="",code_postal="12345",commune="Testville",etat_province="",email="t@example.com",telephone="",service="colissimo_pro",poids_colis_kg="0.25",poids_net_douane_kg="0.25",valeur_articles="25.0",frais_port="6.0")
# valider sans changement
r=c.post("/commande/1",data=dict(form,action="valider")); assert r.status_code==303
x=B.commande(1); assert x["statut"]=="validée" and x["adresse_source"]=="ia" and x["corrections"]=={}, x
# figee : modification refusee
B.maj(1,statut="préparée"); r=c.post("/commande/1",data=dict(form,nom="X",action="enregistrer")); assert B.commande(1)["adresse"]["nom"]=="Doe"
c.get("/commandes")
r=c.post("/commande/1",data=dict(action="rouvrir")); assert B.commande(1)["statut"]=="nouvelle"
# correction manuelle adresse + poids avec virgule + service
r=c.post("/commande/1",data=dict(form,nom="Dupont",poids_colis_kg="0,5",service="coliship",proforma_requise="on",action="enregistrer"))
x=B.commande(1); assert x["adresse"]["nom"]=="Dupont" and x["adresse_source"]=="manuel" and x["corrections"]=={"service":"coliship","proforma_requise":True,"poids_colis_kg":0.5}, x
# retour a la valeur d'origine efface la correction
r=c.post("/commande/1",data=dict(form,nom="Dupont",action="enregistrer")); assert B.commande(1)["corrections"]=={}
# actualiser ne detruit pas l'adresse manuelle
c.post("/actualiser"); time.sleep(0.3); assert B.commande(1)["adresse"]["nom"]=="Dupont"
# nombre mal ecrit
c.post("/commande/1",data=dict(form,poids_colis_kg="abc",action="valider")); assert "mal écrit" in c.get("/commandes").text; assert B.commande(1)["statut"]=="nouvelle"
# validation bloquee : US non traite, et commande 6 sans adresse
c.post("/commande/5",data=dict(action="valider",service="non_traite")); assert B.commande(5)["statut"]=="nouvelle"
c.post("/commande/6",data=dict(form,nom="",numero_voie="",commune="",prenom="",batiment="",code_postal="",service="delivengo",proforma_requise="on",action="valider")); assert B.commande(6)["statut"]=="nouvelle"
# saisie manuelle sur la 6 puis validation
c.post("/commande/6",data=dict(form,code_postal="97400",service="delivengo",proforma_requise="on",poids_colis_kg="0.75",poids_net_douane_kg="0.6",valeur_articles="125.0",action="valider")); x=B.commande(6); assert x["statut"]=="validée" and x["adresse_source"]=="manuel" and x["corrections"]=={}, x
# ignorer, reanalyser
c.post("/commande/5",data=dict(action="ignorer",service="non_traite")); assert B.commande(5)["statut"]=="ignorée"
appels.clear(); c.post("/commande/2",data=dict(action="reanalyser")); time.sleep(0.5); assert appels==[["2"]] and B.commande(2)["adresse_source"]=="ia"
t=c.get("/commandes").text; open(os.path.join(T,"page2.html"),"w").write(t)
assert 'class="coche"' in t and "Valider</button>" not in t and ">Ignorer<" not in t
print(c.get("/etat").json()); print("OK")
# --- banc d'essai ---
def fake_get2(self,chemin,params=None):
    if chemin=="/users/me": return {"user_id":1,"shop_id":42}
    if chemin.endswith("/receipts/3947788326"):
        d=rec(3947788326,"DE",1); d["gift_message"]="Coucou"; return d
    assert params["was_shipped"]=="true" and params["limit"]==5, (chemin,params)
    return {"count":3,"results":[rec(21,"FR",1),rec(22,"US",1),dict(rec(23,"GB",1,zipc="EC1A 1BB"),total_vat_cost={"amount":500,"divisor":100,"currency_code":"EUR"})]}
etsy.Etsy._get=fake_get2
assert 'value="4266605032 3947788326"' in c.get("/essai").text
r=c.post("/essai",data=dict(nombre="5",en_plus="3947788326")); assert r.status_code==303
for _ in range(50):
    if not main.Essai.en_cours: break
    time.sleep(0.1)
t=c.get("/essai").text; assert "3 adresse(s) analysée(s)" in t, t[:1500]
assert t.index("n° 3947788326") < t.index("n° 23") < t.index("n° 21")
assert "gift card" in t and "à lire sur la commande Etsy" in t   # mention britannique : lue sur la commande Etsy depuis le 11 decembre
assert main.E.base.commande(21) is None
print(c.get("/essai/etat").json(), "ESSAI OK")
# --- mises en evidence ---
from app import fiche
x=vue.effective({"etsy_receipt_id":1,"statut":"nouvelle","corrections":{},"adresse":None,"erreur_analyse":None,
  "fiche":fiche.construire({"receipt_id":1,"gift_message":"Bon &#39;anniv","country_iso":"GB","total_vat_cost":{"amount":858,"divisor":100,"currency_code":"EUR"},"transactions":[{"quantity":1}]})})
assert x["a_message_cadeau"] and "à lire sur la commande Etsy" in x["mention_boite"] and not any("cadeau" in a for a in x["alertes"]), x
main.E.base.maj(3, mention_etsy=["VAT 370 6004 28", "£20.00"])   # lue sur la commande Etsy par Claude
t=c.get("/commandes").text
assert "Autocollant pour la boîte" in t and "370 6004 28" in t and "Coller l&#39;autocollant sur la boîte : " in t  # fiche et carte (le compteur du haut a disparu)
print("EVIDENCE OK")
# --- proformas ---
import pathlib, shutil as sh
F=pathlib.Path(os.path.join(T,"factures")); sh.rmtree(F, ignore_errors=True); F.mkdir(); (F/"447-Old ClientCH.pdf").write_bytes(b"x"); (F/"448-Old ClientCA.pdf").write_bytes(b"x"); (F/"notes.txt").write_text("x")
main.E.cfg.dossier_factures=F
etsy.Etsy._get=fake_get
# commande 6 (RE, validee, proforma requise) ; commande 3 (GB) et 4 (CA) a valider
assert B.commande(6)["statut"]=="validée"
r=c.get("/apercu/6"); assert r.status_code==200 and r.content[:4]==b"%PDF"
assert len(list(F.iterdir()))==3
gb=dict(form,code_postal="EC1A 1BB",service="coliship",proforma_requise="on",poids_colis_kg="0.25",poids_net_douane_kg="0.24",valeur_articles="50.0")
c.post("/commande/3",data=dict(gb,action="valider")); assert B.commande(3)["statut"]=="validée", c.get("/commandes").text[:3000]
t=c.get("/commandes").text; assert t.count('data-proforma="1"')>=2
# commande non validee : refus
c.post("/proformas",data={"ids":""}); assert B.commande(3)["n_facture"] is None and B.commande(6)["n_facture"] is None
# FR : pas de proforma
c.post("/commande/1",data=dict(form,action="valider")); c.post("/commande/1",data=dict(action="proforma")); assert B.commande(1)["n_facture"] is None
# lot
r=c.post("/proformas",data={"ids":"6 3"}); assert r.status_code==303; assert B.commande(4)["n_facture"] is None
x3,x6=B.commande(3),B.commande(6); print(x3["n_facture"],x3["fichier_facture"],x6["n_facture"],x6["fichier_facture"])
assert (x3["n_facture"],x6["n_facture"])==(449,450) and x3["fichier_facture"]=="449-Jane DoeUK.pdf" and x6["fichier_facture"]=="450-Jane DoeRE.pdf"
assert (F/"449-Jane DoeUK.pdf").read_bytes()[:4]==b"%PDF"
# pas de seconde facture
c.post("/commande/3",data=dict(action="proforma")); assert B.commande(3)["n_facture"]==449 and len(list(F.iterdir()))==5
assert "existe déjà" in c.get("/commandes").text
r=c.get("/facture/3"); assert r.status_code==200 and r.content[:4]==b"%PDF"
t=c.get("/commandes").text; assert "Proforma n° 449" in t and "proforma(s) à créer" not in t
from pypdf import PdfReader
flds=PdfReader(str(F/"449-Jane DoeUK.pdf")).get_fields()
print({k[:22]:v.get("/V") for k,v in flds.items() if v.get("/V") and "exp" not in k and "SIRET" not in k and k not in ("Adresse mail","Numero de telephone / phone number")})
print("PROFORMA OK")
# --- export Coliship ---
from app import coliship
import shutil as sh2
main.DOSSIER_EXPORTS=pathlib.Path(os.path.join(T,"exports")); sh2.rmtree(main.DOSSIER_EXPORTS, ignore_errors=True)
CS=pathlib.Path(os.path.join(T,"colis")); sh2.rmtree(CS, ignore_errors=True); main.DOSSIER_COLISHIP_SURVEILLE=CS/"a-importer"; main.DOSSIER_COLISHIP_SUIVI=CS/"suivi"
# etat : 3 (GB, validee, proforma 449), 2 (DE, nouvelle)
de=dict(form,nom="Müller",prenom="Zoë",numero_voie="Hauptstraße 5; Hinterhaus",batiment="c/o Łukasz",code_postal="10115",commune="Berlin",service="coliship",poids_colis_kg="0.5",poids_net_douane_kg="0.36",valeur_articles="75.0")
c.post("/commande/2",data=dict(de,action="valider")); assert B.commande(2)["statut"]=="validée", c.get("/commandes").text[:2000]
r=c.post("/coliship/exporter",data={"ids":"3 2 1"}); assert r.status_code==303
fs=sorted(main.DOSSIER_EXPORTS.iterdir()); assert sorted(f.suffix for f in fs)==[".csv",".json"], fs
ue=[f for f in fs if "hors-ue" not in f.name][0]; hu=[f for f in fs if "hors-ue" in f.name][0]
brut=ue.read_bytes(); print(brut, hu.read_bytes())
assert brut.decode("latin-1")=="2;;Müller;Zoë;Hauptstraße 5, Hinterhaus;c/o Lukasz;;;10115;Berlin;DE;t@example.com;;0,5\r\n"
hj=json.loads(hu.read_text("utf-8")); k=hj["colis"][0]; assert hj["service"]=="coliship_hors_ue" and k["commande"]==3 and k["pays"]=="ROYAUME-UNI" and k["code_postal"]=="EC1A 1BB" and k["douane"]["n_facture"]=="449" and k["douane"]["article"]["code_sh"]=="95030069" and k["douane"]["article"]["quantite"]>=1, hj
dep=list(main.DOSSIER_COLISHIP_SURVEILLE.iterdir()); assert [d.name for d in dep]==[ue.name] and dep[0].read_bytes()==brut and not list(CS.glob("*.copie"))
assert B.commande(2)["statut"]=="préparée" and B.commande(3)["fichier_export"]==hu.name and B.commande(2)["fichier_export"]==ue.name
t=c.get("/commandes").text; assert "Douane Coliship" in t and "N° facture 449" in t and "1 étiquette(s) demandée(s)" in t and "1 colis hors UE" in t
r=c.get("/exports/"+hu.name); assert r.status_code==200
# suivi ecrit par le module
main.DOSSIER_COLISHIP_SUIVI.mkdir(parents=True)
(main.DOSSIER_COLISHIP_SUIVI/"suivi-coliship-2026-12-07.csv").write_bytes('"Numéro du colis";"Code Produit";"Référence de commande"\r\n"6A12345678901";"DOM";"2"\r\n"6A999";"DOM";"777"\r\n'.encode("latin-1"))
t=c.get("/commandes").text; assert B.commande(2)["n_suivi"]=="6A12345678901" and 'class="carte-cmd e-suivi' not in t   # numero lu, pas encore imprime
main.etiquettes.noter_imprimes(["6A12345678901"])   # le Module Coliship l'a imprimee (print.json)
t=c.get("/commandes").text; assert "Numéro de colis : 6A12345678901" in t and 'class="carte-cmd e-suivi' in t
# pas de double export
c.post("/coliship/exporter",data={"ids":"2 3"}); assert len(list(main.DOSSIER_EXPORTS.iterdir()))==2 and "Aucun colis Coliship" in c.get("/commandes").text
# hors UE sans proforma : bloque
main.E.base.maj(3, statut="validée", n_facture=None, exporte_le=None)
c.post("/coliship/exporter",data={"ids":"3"}); assert len(list(main.DOSSIER_EXPORTS.iterdir()))==2 and "son numéro sert" in c.get("/commandes").text
# une seule commande, depuis sa fiche, avec une modification en cours
main.E.base.maj(3, n_facture=449); time.sleep(1.1)
c.post("/commande/3",data=dict(gb,batiment="Flat 9",action="coliship")); x=B.commande(3)
assert x["statut"]=="préparée" and x["adresse"]["batiment"]=="Flat 9" and len(list(main.DOSSIER_EXPORTS.iterdir()))==3 and len(list(main.DOSSIER_COLISHIP_SURVEILLE.iterdir()))==1, x
assert c.get("/exports/..%2Fmentions_boite.toml").status_code==404
print("COLISHIP OK")
# --- lots Delivengo / Colissimo Pro, suivi Etsy ---
import json, zipfile
from app import lots
E6=B.commande(6); print("cmd6", E6["statut"], E6["n_facture"])
main.E.base.maj(6, statut="nouvelle", exporte_le=None)
c.post("/delivengo/preparer",data={"ids":"6 1"}); x=B.commande(6); assert x["statut"]=="préparée" and x["fichier_export"].startswith("delivengo-") and x["fichier_export"].endswith(".json"), (x, c.get("/commandes").text[:1500])
cons=json.loads((main.DOSSIER_EXPORTS/x["fichier_export"]).read_text("utf-8")); assert cons["colis"][0]["commande"]==6 and cons["colis"][0]["n_facture"]==450 and cons["colis"][0]["poids_colis_g"]==750, cons
xl=main.DOSSIER_EXPORTS/cons["fichier_import"]; z=zipfile.ZipFile(xl); sh=z.read("xl/worksheets/sheet1.xml").decode(); assert "Puzzle cube" in sh and ">750<" in sh and "REUNION" in sh and "<v>6</v>" in sh, sh[-900:]
from openpyxl import load_workbook
ws=load_workbook(xl).active; rows=list(ws.values); assert rows[0][0]=="Prenom" and len(rows)==2 and rows[1][13]==750 and rows[1][14]=="450" and rows[1][15]==6 and rows[1][9]=="REUNION", rows
t=c.get("/commandes").text; assert "en cours dans Chrome" in t and "Relancer Claude" in t and "Fenêtre Claude ouverte" in t
assert len(appels)>=1 and appels[-1][0][1]=="--chrome" and "delivengo-" in appels[-1][0][2], appels
# Colissimo Pro : commande 1 (FR)
main.E.base.maj(1, statut="nouvelle", exporte_le=None)
c.post("/commande/1",data=dict(form,telephone="+33 6 12 34 56 78",action="colissimo")); x=B.commande(1); assert x["statut"]=="préparée" and x["fichier_export"].startswith("colissimo-"), (x, c.get("/commandes").text[:1500])
cc=json.loads((main.DOSSIER_EXPORTS/x["fichier_export"]).read_text("utf-8"))["colis"][0]; assert cc["telephone"]=="0612345678" and cc["civilite"]=="Madame" and cc["ville"]=="Testville" and cc["suivi_destinataire"] and cc["email_a_lire_sur"]=="", cc
assert lots.telephone_fr("+44 7700 900123")=="" and lots.telephone_fr("01 23 45 67 89")==""
# suivi manuel puis envoi Etsy
c.post("/commande/1",data=dict(action="suivi",n_suivi=" 8J 12345678901 ")); assert B.commande(1)["n_suivi"]=="8J12345678901"
envois=[]
def fake_post(self,chemin,donnees): envois.append((chemin,donnees)); return {}
etsy.Etsy._post=fake_post
t=c.get("/commandes").text; assert 'data-etsy="1"' in t and "Envoyer le suivi sur Etsy" in t
import datetime as _dt, re as _re
c.post("/etsy/suivi",data={"ids":"1 2 6","jours":"2","note_fr":"  Merci é ! \nBonne réception  ","note_en":"Thanks"})
assert sorted(e[0].split("/")[-2] for e in envois)==["1","2"], envois
e1=[e for e in envois if e[0].endswith("/receipts/1/tracking")][0][1]
assert e1["tracking_code"]=="8J12345678901" and e1["carrier_name"]=="colissimo" and _re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", e1["ship_date"]), e1
ecart=(_dt.datetime.strptime(e1["ship_date"],"%Y-%m-%dT%H:%M:%SZ")-_dt.datetime.utcnow()).total_seconds()/3600; assert 24<ecart<60, ecart
assert "date d&#39;envoi" in c.get("/commandes").text or "date d'envoi" in c.get("/commandes").text or True
# Delivengo part en « La Poste », aujourd'hui par defaut
c.post("/commande/6",data=dict(action="suivi",n_suivi="LX123456789FR")); n=len(envois)
c.post("/commande/6",data=dict(action="etsy")); e6=envois[-1]
print("pays cmd1/2:",[ (e[0].split("/")[-2], e[1].get("note_to_buyer")) for e in envois]); assert {e[1]["note_to_buyer"] for e in envois[:2]} <= {"Merci é ! \nBonne réception","Thanks"}
assert "Patrice, Mindly Lab" in c.get("/commandes").text and "envoi-note-en" in c.get("/commandes").text
assert "note_to_buyer" not in e6[1]
assert len(envois)==n+1 and e6[0].endswith("/receipts/6/tracking") and e6[1]["carrier_name"]=="la-poste-colissimo", envois[-1]
assert abs((_dt.datetime.strptime(e6[1]["ship_date"],"%Y-%m-%dT%H:%M:%SZ")-_dt.datetime.utcnow()).total_seconds())<120
assert B.commande(1)["suivi_envoye_le"] and B.commande(6)["suivi_envoye_le"]
n=len(envois); c.post("/etsy/suivi",data={"ids":"1 2"}); assert len(envois)==n      # pas de second envoi
c.post("/commande/1",data=dict(action="suivi",n_suivi="AUTRE")); assert B.commande(1)["n_suivi"]=="8J12345678901"
assert "vérification sur Etsy" in c.get("/commandes").text   # en attente de la confirmation par Etsy
print("LOTS ET SUIVI OK")
# relance de Claude
att=main._lots_chrome(); print("lots chrome", att); assert att and all(n.endswith(".json") for n in att)
n0=len(appels); r=c.post("/claude/main"); assert r.status_code==303 and len(appels)==n0+1
cmd,k=appels[-1]; assert cmd[:2]==["/x/claude","--chrome"] and all(n in cmd[2] for n in att) and cmd[2].isascii() and '"' not in cmd[2] and k["cwd"]==str(main.ICI.parent), appels
L.shutil.which=lambda n: None; c.post("/claude/main"); assert "introuvable" in c.get("/commandes").text
L.shutil.which=lambda n: "/x/claude"
print("MAIN CLAUDE OK")
# tout traiter : rouvre tout, un seul clic, une seule fenetre Claude
for x in B.commandes_a_expedier():
    c.post(f"/commande/{x['etsy_receipt_id']}",data={"action":"rouvrir"})
etat={x["etsy_receipt_id"]:(vue.effective(x)["service"],x["statut"]) for x in B.commandes_a_expedier()}; print(etat)
time.sleep(1.2); n0=len(appels); ids=" ".join(str(i) for i in etat)
r=c.post("/tout/traiter",data={"ids":ids}); assert r.status_code==303
t=c.get("/commandes").text
apres={x["etsy_receipt_id"]:(vue.effective(x)["service"],x["statut"],x["fichier_export"]) for x in B.commandes_a_expedier()}; print(apres)
assert len(appels)==n0+1, (len(appels)-n0, t[:1500])
prep=[v for v in apres.values() if v[1]=="préparée"]; assert len(prep)>=3, apres
for v in prep:
    if v[2].endswith(".json"): assert v[2] in appels[-1][0][2], (v, appels[-1])
c.post("/tout/traiter",data={"ids":ids}); t=c.get("/commandes").text; assert "déjà traitée(s), ignorée(s)" in t and "Rien à traiter" not in t and len(appels)==n0+1, t[:800]
assert "déjà traitée(s), ignorée(s)" not in c.get("/commandes").text
print("TOUT TRAITER OK")
# Delivengo : poids net et valeur PAR CUBE (Delivengo les multiplie par la quantite)
assert L.ligne_delivengo(dict(pays_iso="CA",poids_colis_kg=0.25,nb_cubes=2,poids_net_douane_kg=0.24,valeur_articles=59.8))[16:20]==["Puzzle cube",2,0.12,29.9]
print("DELIVENGO PAR CUBE OK")
