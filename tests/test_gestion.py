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
shutil.rmtree(os.path.join(T,"cfg3"), ignore_errors=True); shutil.copytree(os.path.join(T,"cfg"),os.path.join(T,"cfg3"))
try: os.remove(os.path.join(T,"cfg3/mindly.db"))
except OSError: pass
os.environ["MINDLY_CONFIG_DIR"]=os.path.join(T,"cfg3")
sys.path.insert(0,P)
from app import main, etsy, analyse, gestion
from app import lots as L
lances=[]
L.shutil.which=lambda n: "/x/claude"; L.subprocess.Popen=lambda cmd, **k: lances.append(cmd)
from fastapi.testclient import TestClient
main.demarrer_etat(); assert main.E.cfg, main.E.erreur_config
def M(a,cur="EUR"): return {"amount":a,"divisor":100,"currency_code":cur}
def rec(i,pays,q,nom="TEST JANE DOE",**plus):
    d={"receipt_id":i,"name":nom,"first_line":"1 Test St","second_line":"","city":"Testville","state":"","zip":"12345","country_iso":pays,"formatted_address":nom+"\n1 Test St\n12345 Testville\n"+pays,"buyer_email":"","buyer_user_id":900+i%2,"created_timestamp":int(time.time())-3600,"subtotal":M(2500*q),"total_shipping_cost":M(600),"message_from_buyer":None,"is_gift":False,
      "transactions":[{"title":"Cube test","quantity":q,"price":M(2500),"variations":[],"expected_ship_date":int(time.time())+3600}]}
    d.update(plus); return d
A_EXP=[rec(1,"FR",1),rec(2,"DE",3,nom="Anna Keller")]
PASSE=[rec(10,"IT",1,nom="Luca Moretti",is_shipped=True,status="Completed",shipments=[{"tracking_code":"CB000000010FR"}]),
       rec(11,"IT",2,nom="Giulia Moretti",status="Canceled"), rec(12,"GB",1,nom="James Wright",is_shipped=True,status="Completed",shipments=[{"tracking_code":"LX000000012FR"}])]
def fake_get(self,chemin,params=None):
    if chemin=="/users/me": return {"user_id":1,"shop_id":42}
    if chemin.endswith("/reviews"): return {"results":[{"rating":5,"review":"Super","create_timestamp":1796000000},{"rating":2,"review":"Abîmé","create_timestamp":1796000000}]}
    if chemin.endswith("/listings"): return {"count":1,"results":[{"listing_id":77,"state":"active","title":"Cube Code","quantity":2,"price":M(2990),"views":120,"num_favorers":8}]} if (params or {}).get("state")=="active" else {"count":0,"results":[]}
    if any(x in chemin for x in ("shipping-profiles","policies/return","/sections","readiness-state","seller-taxonomy")): return {"count":0,"results":[]}
    if (params or {}).get("was_shipped")=="false": return {"count":2,"results":A_EXP}
    return {"count":5,"results":A_EXP+PASSE}
etsy.Etsy._get=fake_get
analyse.appeler_claude=lambda entrees, d, modele="": [{"id":e["id"],"civilite":"Madame","prenom":"Jane","nom":"Doe","societe":"","professionnel":False,"numero_voie":e["ligne1"],"batiment":"","complement":"","code_postal":e["code_postal"],"commune":e["ville"],"etat_province":"","alertes":[]} for e in entrees]
ia=[]
def fake_ia(invite, dossier, modele="opus"):
    ia.append(invite)
    if "Traduis fidèlement" in invite: return {"texte":"Hallo, übersetzt"}
    d=json.loads(invite.split("Données :\n",1)[1])
    cadeau=any("Geschenk" in m["texte"] or "gift" in m["texte"] for m in d["messages"])
    tid=d.get("type_impose") or (next(t["id"] for t in d["reponses_types"] if t["nom"]=="Papier cadeau") if cadeau else None)
    return {"langue":"de","sujet":"papier cadeau" if cadeau else "question","urgence":"normale","type_id":tid,"reponse":"Guten Tag, leider nein. Patrice","reponse_fr":"Bonjour, malheureusement non. Patrice","traductions":{m["id"]:"Traduction de "+m["id"] for m in d["messages"] if m["de"]=="client"}}
gestion.ia_json=fake_ia
main.E.etsy._ecrire_jetons({"access_token":"1.x","refresh_token":"r","expires_in":3600})
c=TestClient(main.app, follow_redirects=False)
def attendre(cond):
    for _ in range(80):
        if cond(): return
        time.sleep(0.05)
    raise AssertionError("delai depasse")
def suivre(r):
    assert r.status_code==303, (r.status_code, r.text[:500]); return c.get(r.headers["location"])

# --- accueil
assert c.get("/",follow_redirects=False).headers["location"]=="/commandes"   # accueil = Commandes
r=c.get("/aujourdhui"); assert r.status_code==200, r.text[:1500]
attendre(lambda: not main.E.analyse_en_cours)
t=c.get("/aujourdhui").text
for s in ["Aujourd'hui","commande(s) à préparer","message(s) sans réponse","suivi(s) à envoyer","Anna Keller","avis 2/5","d'ici demain",'href="/messages"','class="menu"']:
    assert s in t, s
assert "<strong>2</strong> commande(s) à préparer" in t and "<strong>2</strong> commande(s) à expédier d'ici demain" in t, t[t.find("taches"):][:1500]
# --- page des commandes a expedier : menu et onglets
t=c.get("/commandes").text
assert 'class="menu"' in t and "/commandes/historique?onglet=expediees" in t and "Envoyer le suivi sur Etsy" in t or "Créer les proformas" in t
# --- historique et recherche
t=c.get("/commandes/historique").text
attendre(lambda: main.E.base.commande(10) is not None)
t=c.get("/commandes/historique").text
assert "Luca Moretti" in t and "James Wright" in t and "Giulia Moretti" not in t.split("<aside")[0], "onglet expediees"
assert "CB000000010FR" in t
t=c.get("/commandes/historique?onglet=annulees").text; assert "Giulia Moretti" in t and "James Wright" not in t
t=c.get("/commandes/historique?onglet=toutes&q=moretti").text; assert "Luca Moretti" in t and "Giulia Moretti" in t and "James Wright" not in t and "Anna Keller" not in t
t=c.get("/commandes/historique?onglet=toutes&q=LX000000012").text; assert "James Wright" in t and "Luca Moretti" not in t
t=c.get("/commandes/historique?onglet=toutes&q=keller+de").text; assert "Anna Keller" in t
import re as _re; _rk=_re.search(r"rid=(\d+)\">n° \1</a></td>\s*<td>[^<]*</td><td>Anna Keller", t).group(1)
v=c.get(f"/commande/{_rk}/vue").text; assert "Préparer l&#39;envoi" in v or "Préparer l'envoi" in v
t=c.get("/commandes/historique?onglet=expediees&q=giulia").text; assert "1 résultat(s) dans" in t, t[:3000]
t=c.get("/commande/12/vue").text; assert "Autres commandes de ce client" in t and "Annuler la commande" in t
assert c.get("/recherche?q=abc").headers["location"].endswith("q=abc")
# les commandes a expedier n'ont pas bouge
assert len(main.E.base.commandes_a_expedier())==2 and main.E.base.commande(10)["statut"]=="historique"
# --- annulation
t=c.get("/commande/2/annuler").text
assert "Ich bestätige" in t and "allemand" in t and "Le vendeur refuse la vente" in t and "Traduire" in t
t=c.get("/commande/10/annuler").text; assert "Le confermo" in t
r=c.post("/commande/2/annuler",data={"motif":"","texte":"x"}); assert "/annuler" in r.headers["location"]
n=len(lances)
r=c.post("/commande/2/annuler",data={"motif":"Le vendeur refuse la vente","retour":"non","texte":"Hallo storniert"})
assert len(lances)==n+1 and "--chrome" in lances[-1] and "annulation-" in lances[-1][1] and "valide-la" in lances[-1][1]
assert all(ord(x)<128 for x in lances[-1][1]), "consigne en ASCII"
f=json.load(open(main.DOSSIER_EXPORTS/ lances[-1][1].split("exports/")[1].rstrip(".").strip()))
assert f["motif"]=="Le vendeur refuse la vente" and f["acheteur_renvoie_des_articles"]=="Non" and f["message_pour_l_acheteur"]=="Hallo storniert" and f["commande"]==2 and "Cliquer sur « Annuler la commande »" in f["fin"]
assert "Fenêtre Claude ouverte" in suivre(r).text and "Annulation confiée" in c.get("/commande/2/vue").text
# --- messagerie : releve
r=c.post("/messages/relever"); assert "releve-" in lances[-1][1] and "sans rien envoyer" in lances[-1][1]
aid=int(lances[-1][1].split("releve-")[1].split(".")[0])
depot=main.ICI.parent/"messages"/"a-importer"; assert depot.is_dir()
json.dump({"action_id":aid,"resultat":"fait","conversations":[
  {"id":"555","url":"https://www.etsy.com/messages/555","acheteur":"Anna Keller","messages":[{"sens":"recu","quand":"8 déc. 08:41","texte":"Guten Tag, können Sie den Würfel als Geschenk verpacken?"}]},
  {"id":"556","acheteur":"Inconnu Quelconque","commande":"n° 12","messages":[{"sens":"recu","quand":"hier","texte":"Hello?"},{"sens":"envoye","quand":"hier","texte":"Hi, yes."}]}]},
  open(depot/f"releve-{aid}.json","w"))
t=c.get("/messages").text
attendre(lambda: main.E.base and gestion.Magasin(main.E.base).conversation("555")["proposition"])
t=c.get("/messages").text
assert "Anna Keller" in t and "Guten Tag, leider nein. Patrice" in t and "type : Papier cadeau" in t and "Traduction de" in t and "allemand" in t, t[:200]
assert "Bonjour, malheureusement non" in t and 'data-traduire="trad-reponse"' in t
assert "n° 2" in t, "commande reliee par le nom"
assert not list(depot.glob("*.json")) and list((depot/"faits").glob("*.json"))
mg=gestion.Magasin(main.E.base)
assert mg.conversation("556")["statut"]=="repondu" and mg.conversation("556")["receipt_id"]==12 and mg.nb_a_repondre()==1
assert "<b>1</b>" in c.get("/aujourdhui").text
# --- messages dans les fiches en surimpression
# onglets Fiche / Messages : nombre de messages echanges, orange si le dernier vient du client, gris si aucun
v=c.get("/commande/12/vue").text; assert 'data-onglet="messages">Messages <b class="">2</b>' in v and "pn-attend" not in v and 'data-messages="/commande/12/messages"' in v, v[:3000]
v=c.get("/commande/2/vue").text; assert '<b class="attend">1</b>' in v and "Dernier message du client, sans réponse :</b> « Traduction de 1 »" in v
assert '<b class="vide">0</b>' in c.get("/commande/10/vue").text
assert '<b class="attend">1</b>' in c.get("/commandes").text            # panneau de la page Commandes aussi
o=c.get("/commande/12/messages").text; assert "Hello?" in o and "Hi, yes." in o and 'class="msg envoye"' in o and 'action="/messages/556/action"' in o and 'data-piece-max="20"' in o, o[:2000]
o=c.get("/commande/10/messages").text; assert "Aucun message échangé" in o and 'action="/messages/commande-10/action"' in o and "Proposer" not in o
# repondre depuis l'onglet : conversation creee pour la commande, reponses JSON sans redirection
n=len(lances); r=c.post("/messages/commande-10/action",data={"action":"enregistrer","texte":"Bonjour","json":"1"})
assert r.status_code==200 and r.json()["erreur"] is None and r.json()["cid"]=="commande-10" and len(lances)==n, r.text
cv=mg.conversation("commande-10"); assert cv["receipt_id"]==10 and cv["proposition"]=="Bonjour"
assert "Bonjour</textarea>" in c.get("/commande/10/messages").text
# piece jointe glissee : rangee dans exports/pieces, 20 Mo au plus (limite d'Etsy)
r=c.post("/piece?nom=photo cube.jpg",content=b"JPEGDATA"); d=r.json(); assert os.path.isfile(d["chemin"]) and "exports" in d["chemin"] and d["nom"]=="photo cube.jpg", d
r=c.post("/piece?nom=gros.pdf",content=b"0"*(20*1024*1024+1)); assert r.status_code==413 and "20 Mo" in r.json()["erreur"]
assert "erreur" in c.post("/piece?nom=vide.pdf",content=b"").json()
r=c.post("/messages/commande-10/action",data={"action":"enregistrer","texte":"Bonjour","piece":d["chemin"],"json":"1"}); assert mg.conversation("commande-10")["piece"]==d["chemin"]
assert "photo cube.jpg" in c.get("/commande/10/messages").text
gros=main.DOSSIER_EXPORTS/"pieces"/"gros.bin"; open(gros,"wb").truncate(20*1024*1024+1)
r=c.post("/messages/commande-10/action",data={"action":"envoyer","texte":"Bonjour","piece":str(gros),"json":"1"}); assert "20 Mo" in r.json()["erreur"] and len(lances)==n
mg._faire("DELETE FROM conversations WHERE id='commande-10'")
# conversation d'essai fictive : visible, mais rien ne part
mg._faire("INSERT INTO conversations (id,url,acheteur,receipt_id,statut,dernier_le) VALUES ('essai-10','','ESSAI fictif',10,'archive','2026-12-08')")
mg._faire("INSERT INTO messages (conv_id,sens,texte,quand,cle) VALUES ('essai-10','recu','Faux message','hier','essai10')")
o=c.get("/commande/10/messages").text; assert "Faux message" in o and "essai fictif : rien ne part" in o and "om-reponse" in o
r=c.post("/messages/essai-10/action",data={"action":"envoyer","texte":"Hallo","json":"1"}); assert "rien n'est envoyé" in r.json()["erreur"] and len(lances)==n
mg._faire("DELETE FROM messages WHERE conv_id='essai-10'"); mg._faire("DELETE FROM conversations WHERE id='essai-10'")
# --- « Actualiser » : une seule fenetre Claude pour les messages (et les e-mails manquants), une a la fois
n=len(lances); c.post("/actualiser")
assert len(lances)==n+1 and "releve-" in lances[-1][1] and "sans rien envoyer" in lances[-1][1], lances[n:]
fr=json.load(open(main.DOSSIER_EXPORTS/lances[-1][1].split("exports/")[1].split(" ")[0].rstrip(".")))
assert fr["action"]=="releve" and "deja_connues" in fr
c.post("/actualiser"); assert len(lances)==n+1, "pas de seconde fenetre pendant la releve"
mg._faire("UPDATE actions_chrome SET cree_le='2000-01-01T00:00:00' WHERE statut='en_attente'")
c.post("/actualiser"); assert len(lances)==n+2, "releve sans resultat depuis plus de 2 h : on peut relancer"
mg._faire("UPDATE actions_chrome SET statut='fait' WHERE genre='releve' AND statut='en_attente'")
# meme releve une seconde fois : pas de doublon, pas de nouvelle analyse
k=len(ia); json.dump({"conversations":[{"id":"555","acheteur":"Anna Keller","messages":[{"sens":"recu","texte":"Guten Tag, können Sie den Würfel als Geschenk verpacken?"}]}]},open(depot/"releve-x.json","w"))
c.get("/messages"); time.sleep(0.3); assert len(mg.messages("555"))==1 and len(ia)==k
# --- changer de type, traduire son texte, brouillon
autre=next(t for t in mg.types() if t["nom"]=="Remerciement")
suivre(c.post("/messages/555/action",data={"action":"analyser","type_id":str(autre["id"])})); attendre(lambda: mg.conversation("555")["type_id"]==autre["id"])
r=c.post("/messages/555/action",data={"action":"traduire","texte":"Bonjour, non merci."}); x=mg.conversation("555"); assert x["proposition"]=="Hallo, übersetzt" and x["proposition_fr"]=="Bonjour, non merci."
c.post("/messages/555/action",data={"action":"enregistrer","texte":"Mon brouillon"}); assert mg.conversation("555")["proposition"]=="Mon brouillon"
# --- envoi : rien ne part sans le clic, puis Claude confirme
n=len(lances)
r=c.post("/messages/555/action",data={"action":"envoyer","texte":""}); assert len(lances)==n
r=c.post("/messages/555/action",data={"action":"envoyer","texte":"Guten Tag, nein. Patrice","piece":""})
assert len(lances)==n+1 and "reponse-" in lances[-1][1] and "une seule fois" in lances[-1][1]
aid=int(lances[-1][1].split("reponse-")[1].split(".")[0])
f=json.load(open(main.DOSSIER_EXPORTS/f"reponse-{aid}.json")); assert f["texte"]=="Guten Tag, nein. Patrice" and f["conversation"]=="https://www.etsy.com/messages/555" and f["deposer_le_resultat_dans"]==f"messages/a-importer/reponse-{aid}.json"
assert mg.conversation("555")["statut"]=="envoi"
r=c.post("/messages/555/action",data={"action":"envoyer","texte":"encore"}); assert len(lances)==n+1, "pas de double envoi"
json.dump({"action_id":aid,"resultat":"fait"},open(depot/f"reponse-{aid}.json","w"))
t=c.get("/messages?c=555&filtre=toutes").text
x=mg.conversation("555"); assert x["statut"]=="repondu" and mg.messages("555")[-1]["sens"]=="envoye" and mg.messages("555")[-1]["texte"]=="Guten Tag, nein. Patrice"
assert mg.nb_a_repondre()==0 and mg.type(autre["id"])["utilisations"]==1
# echec d'envoi : la conversation revient a repondre
mg.maj_conversation("555",statut="a_repondre"); c.post("/messages/555/action",data={"action":"envoyer","texte":"Re"})
aid=int(lances[-1][1].split("reponse-")[1].split(".")[0]); json.dump({"action_id":aid,"resultat":"echec","detail":"session expirée"},open(depot/f"reponse-{aid}.json","w"))
c.get("/messages"); x=mg.conversation("555"); assert x["statut"]=="a_repondre" and "session expirée" in x["erreur_analyse"] and len(mg.messages("555"))==2
c.post("/messages/555/action",data={"action":"archiver"}); assert mg.conversation("555")["statut"]=="archive" and "Anna Keller" in c.get("/messages?filtre=archive").text
# --- reponses types
t=c.get("/reponses").text; assert "Papier cadeau" in t and "Où est mon colis" in t and "[n° de suivi]" in t
assert "Reprends ce texte mot pour mot" in mg.types()[0]["texte_fr"] or "Inspire-toi" in mg.types()[0]["texte_fr"]   # anciens textes devenus prompts
c.post("/reponses/consignes",data={"prompt":"Ton chaleureux, tutoiement interdit","prompt_negatif":"Jamais de délai chiffré"})
t=c.get("/reponses").text; assert "Ton chaleureux, tutoiement interdit" in t and "Jamais de délai chiffré" in t and "Prompt négatif" in t
r=c.post("/reponses",data={"nom":"Facture","quand":"Le client demande une facture","prompt":"Dis-lui que la facture est en pièce jointe.","prompt_negatif":"Ne pas proposer de remboursement","action":"essayer","essai":"could you gift wrap it"})
t=suivre(r).text; assert "Facture" in t and "type reconnu : Papier cadeau" in t and "Guten Tag, leider nein" in t
d=json.loads(ia[-1].split("Données :\n",1)[1])
assert d["prompt_commun"]=="Ton chaleureux, tutoiement interdit" and d["prompt_negatif_commun"]=="Jamais de délai chiffré", d
fa=next(x for x in d["reponses_types"] if x["nom"]=="Facture"); assert fa["prompt"]=="Dis-lui que la facture est en pièce jointe." and fa["prompt_negatif"]=="Ne pas proposer de remboursement", fa
tid=next(x["id"] for x in mg.types() if x["nom"]=="Facture"); assert mg.type(tid)["a_eviter"]=="Ne pas proposer de remboursement"
c.post("/reponses",data={"id":str(tid),"action":"archiver"}); assert not any(x["nom"]=="Facture" for x in mg.types()) and "archivé" in c.get("/reponses").text
r=c.post("/reponses",data={"nom":"","quand":"","prompt":""}); assert "nouveau=1" in r.headers["location"]
assert gestion.remplir_champs("Bonjour [prénom], suivi [n° de suivi]",{"prénom":"Anna","n° de suivi":""})=="Bonjour Anna, suivi [n° de suivi]"
# --- produits
t=c.get("/produits").text; assert "Cube Code" in t and 'class="fp-bas">2<' in t and "29,90" in t, t[:3000]
# --- pages existantes toujours servies
for u in ("/essai","/diagnostic","/etat","/etat/gestion"): assert c.get(u).status_code==200, u
assert c.get("/photos").status_code==404   # ancien module « Photos des produits » retire le 9 decembre
# --- tri : un message qui n'appelle pas de reponse quitte « Sans reponse », sauf premier message
def ia_tri(invite, dossier, modele="opus"):
    d=json.loads(invite.split("Données :\n",1)[1]); merci=any("Thank you" in m["texte"] for m in d["messages"])
    assert "appelle_reponse" in invite and "premier message" in invite
    return {"langue":"en","sujet":"remerciement" if merci else "question","urgence":"normale","type_id":None,"reponse":"" if merci else "Yes.","reponse_fr":"" if merci else "Oui.","appelle_reponse":not merci,"raison_classement":"simple remerciement" if merci else "question","traductions":{}}
gestion.ia_json=ia_tri
json.dump({"conversations":[
 {"id":"701","acheteur":"Merci Client","messages":[{"sens":"envoye","texte":"Your order is cancelled."},{"sens":"recu","texte":"Okay. Thank you."}]},
 {"id":"702","acheteur":"Question Client","messages":[{"sens":"envoye","texte":"Shipped."},{"sens":"recu","texte":"When will it arrive?"}]}]},open(depot/"releve-tri.json","w"))
c.get("/messages"); attendre(lambda: mg.conversation("701")["appelle_reponse"]==0 and mg.conversation("702")["appelle_reponse"]==1)
assert mg.conversation("701")["statut"]=="sans_suite" and mg.conversation("702")["statut"]=="a_repondre" and mg.nb_a_repondre()==1
t=c.get("/messages").text; assert "Question Client" in t and "Merci Client" not in t
t=c.get("/messages?filtre=toutes&c=701").text; assert "Merci Client" in t and "simple remerciement" in t and "Remettre dans" in t
c.post("/messages/701/action",data={"action":"rouvrir"}); assert mg.conversation("701")["statut"]=="a_repondre"
# une proposition demandee a la main ne reclasse pas
c.post("/messages/701/action",data={"action":"analyser"}); time.sleep(0.4); assert mg.conversation("701")["statut"]=="a_repondre"
# conversation en attente jamais triee : triee au prochain affichage
mg.maj_conversation("701",appelle_reponse=None); c.get("/messages"); attendre(lambda: mg.conversation("701")["statut"]=="sans_suite")
print("gestion ok")

# --- factures pro
import pathlib, tempfile
from app import facture_pro
fd=pathlib.Path(tempfile.mkdtemp(dir=T)); main.E.cfg.dossier_factures=fd
t=c.get("/factures").text
for s_ in ["Aucune facture pro","Tes informations sur la facture","EI",'href="/factures" class="on"']: assert s_ in t, s_
t=c.get("/commande/2/facture").text
for s_ in ["FP-2026-0001","Jane Doe","Shipping",'value="en" selected',"Cube test","25,00","6,00","81,00"]: assert s_ in t, s_
assert "Frais de port" in c.get("/commande/1/facture").text and 'value="fr" selected' in c.get("/commande/1/facture").text
assert "Frais de port" in c.get("/commande/2/facture?langue=fr").text
form={"nb":"3","devise":"EUR","langue":"en","societe":"Beispiel GmbH","contact":"Anna Keller","adresse":"1 Test St\n12345 Testville\nGermany","identifiant":"DE000000000","date":"2026-12-08","date_vente":"2026-12-02",
      "d1":"Cube test","x1":"","q1":"3","p1":"25,00","d2":"Shipping","x2":"","q2":"1","p2":"6,00","d3":"","q3":"","p3":""}
r=c.post("/commande/2/facture",data={**form,"action":"apercu"}); assert r.status_code==200 and r.content[:4]==b"%PDF", r.text[:300]
assert not (fd/"FACTURES_PROS").exists()
r=c.post("/commande/2/facture",data={**form,"action":"creer","societe":"","contact":""}); assert "nom du client est vide" in suivre(r).text
t=suivre(c.post("/commande/2/facture",data={**form,"action":"creer"})).text
assert "Facture FP-2026-0001 créée" in t and "81,00" in t and "Beispiel GmbH" in t, t[:3000]
f1=fd/"FACTURES_PROS"/"FP-2026-0001 - Beispiel GmbH.pdf"; assert f1.exists()
r=c.get("/facture-pro/FP-2026-0001"); assert r.content==f1.read_bytes()
assert "existe déjà pour cette commande" in suivre(c.post("/commande/2/facture",data={**form,"action":"creer"})).text
assert len(list((fd/"FACTURES_PROS").iterdir()))==1
t=suivre(c.post("/commande/1/facture",data={**form,"action":"creer","langue":"fr","societe":"Labo Exemple SAS"})).text
assert "FP-2026-0002" in t
assert "Facture FP-2026-0001" in c.get("/commande/2/vue").text
assert "Créer une facture pro" in c.get("/commande/10/vue").text
assert "Coche la case" in suivre(c.post("/facture-pro/FP-2026-0001/avoir",data={})).text
t=suivre(c.post("/facture-pro/FP-2026-0001/avoir",data={"confirme":"oui"})).text
assert "Avoir AV-2026-0001 créé" in t and "annulée par AV-2026-0001" in t and "-81,00" in t, t[:3000]
assert "déjà annulée" in suivre(c.post("/facture-pro/FP-2026-0001/avoir",data={"confirme":"oui"})).text
t=suivre(c.post("/commande/2/facture",data={**form,"action":"creer"})).text; assert "FP-2026-0003" in t
suivre(c.post("/factures/reglages",data={"nom_legal":"Test EI","iban":"FR00 TEST"})); assert main.gestion.Magasin(main.E.base).vendeur()["nom_legal"]=="Test EI"
from pypdf import PdfReader
txt=PdfReader(str(f1)).pages[0].extract_text()
for s_ in ["INVOICE","FP-2026-0001","Beispiel GmbH","VAT ID DE000000000","€81.00","293 B","Paid via Etsy on 2 December 2026, order no. 2"]: assert s_ in txt, (s_, txt)
print("ok factures")

# --- message au client avec la facture en piece jointe : prepare dans l'app, rien ne part
M_=main.gestion.Magasin(main.E.base); lances.clear()
t=c.get("/factures").text; assert "Préparer le message au client" in t
r=c.post("/facture-pro/FP-2026-0003/envoyer",data={}); assert r.status_code==303 and r.headers["location"]=="/messages?c=commande-2&filtre=toutes", r.headers
t=c.get(r.headers["location"]).text
assert "Message prêt, avec la facture FP-2026-0003" in t and "invoice no. FP-2026-0003 for your order no. 2" in t and "FP-2026-0003 - Beispiel GmbH.pdf" in t, t[:3000]
assert len(lances)==0 and not [x for x in M_.actions_en_attente() if x["genre"]=="reponse"]
assert M_.facture("FP-2026-0003")["envoi"] is None
cv=M_.conversation("commande-2"); assert cv["piece"].endswith("FP-2026-0003 - Beispiel GmbH.pdf") and cv["statut"]=="repondu"
# Mehdi clique sur Envoyer dans la page Messages
r=suivre(c.post("/messages/commande-2/action",data={"action":"envoyer","filtre":"toutes","texte":cv["proposition"],"piece":cv["piece"]}))
assert len(lances)==1 and "Envoi en cours" in r.text
a=[x for x in M_.actions_en_attente() if x["genre"]=="reponse"][-1]
k=json.loads((main.DOSSIER_EXPORTS/a["fichier"]).read_text())
assert k["facture"]=="FP-2026-0003" and k["conversation"]=="" and k["commande"]==2 and "order_id=2" in k["page_commande"] and k["piece_jointe"].replace("\\","/").endswith("exports/pieces/FP-2026-0003 - Beispiel GmbH.pdf") and os.path.isfile(k["piece_jointe"]), k
assert M_.facture("FP-2026-0003")["envoi"]=="en cours"
depot=main.ICI.parent/gestion.DEPOT; depot.mkdir(parents=True,exist_ok=True)
(depot/"reponse-x.json").write_text(json.dumps({"action_id":k["action_id"],"resultat":"fait"}))
t=c.get("/factures").text; assert "envoyée le" in t, t[:2500]
cv=M_.conversation("commande-2"); assert cv["statut"]=="repondu" and not cv["piece"] and not cv["proposition"]
r=c.post("/facture-pro/FP-2026-0001/envoyer",data={}); assert r.headers["location"]=="/factures" and "envoie plus" in c.get("/factures").text
# echec de l'envoi : la facture le dit
r=c.post("/facture-pro/FP-2026-0002/envoyer",data={}); cid=r.headers["location"].split("c=")[1].split("&")[0]
cv=M_.conversation(cid); assert "facture n° FP-2026-0002" in cv["proposition"] and cv["proposition_fr"] is None
suivre(c.post(f"/messages/{cid}/action",data={"action":"envoyer","filtre":"toutes","texte":cv["proposition"],"piece":cv["piece"]}))
a2=[x for x in M_.actions_en_attente() if x["genre"]=="reponse"][-1]
(depot/"reponse-y.json").write_text(json.dumps({"action_id":a2["id"],"resultat":"echec","detail":"pièce jointe refusée"}))
t=c.get("/factures").text; assert "a pas été envoyée : pièce jointe refusée" in t and "échec : pièce jointe refusée" in t
# creer et preparer le message
r=c.post("/commande/10/facture",data={**form,"action":"creer_envoyer"}); assert r.status_code==303 and r.headers["location"].startswith("/messages?c=commande-10"), r.headers
t=c.get(r.headers["location"]).text; assert "FP-2026-0004 créée" in t and "Message prêt" in t
print("ok message facture")
