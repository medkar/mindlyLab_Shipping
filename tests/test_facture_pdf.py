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
import sys, datetime as dt
sys.path.insert(0,P)
from app import facture_pro as F
V={"nom_commercial":"Mindly Lab","nom_legal":"Prénom Nom EI","adresse":"1 rue de l'Exemple\n69000 Lyon, France","siret":"000 000 000 00000","email":"contact@exemple.fr","telephone":"+33 0 00 00 00 00"}
d={"numero":"FP-2026-0001","date":dt.date(2026,12,8),"langue":"fr","genre":"facture","vendeur":V,
 "client":{"societe":"Laboratoires Exemple SAS","contact":"Camille Durand","adresse":"12 rue de l'Exemple\n31000 Toulouse\nFrance","identifiant":"000000000"},
 "livraison":"Laboratoires Exemple SAS\nService achats\n12 rue de l'Exemple\n31000 Toulouse\nFrance",
 "lignes":[{"designation":"Cube ADN, double hélice","detail":"Couleur : noir","quantite":1,"prix":29.9},{"designation":"Cube tableau périodique","detail":"","quantite":1,"prix":29.9},{"designation":"Frais de port","detail":"Suivi 6A00000000000","quantite":1,"prix":8.5}],
 "devise":"EUR","commande":3000000001,"date_vente":dt.date(2026,12,2)}
open(os.path.join(T,"fp_fr.pdf"),"wb").write(F.generer(d))
e={**d,"langue":"en","client":{"societe":"Beispiel Labor GmbH","contact":"Anna Müller","adresse":"Musterstraße 12\n69000 Musterstadt\nGermany","identifiant":"DE000000000"},"livraison":"","vendeur":{**V,"iban":"FR00 0000 0000 0000","bic":"XXXXFRPP"}}
open(os.path.join(T,"fp_en.pdf"),"wb").write(F.generer(e))
a={**d,"genre":"avoir","numero":"AV-2026-0001","origine":"FP-2026-0001","date_origine":dt.date(2026,12,8)}
open(os.path.join(T,"fp_av.pdf"),"wb").write(F.generer(a))
g={**d,"lignes":[{"designation":f"Cube modèle {i}","detail":"Casse-tête","quantite":2,"prix":10.0} for i in range(30)]}
open(os.path.join(T,"fp_long.pdf"),"wb").write(F.generer(g))
assert F.total(d["lignes"])==68.3
assert F.montant(1234.5,"EUR","fr")=="1 234,50 €" and F.montant(-5,"EUR","en")=="-€5.00"
assert F.libelle_identifiant("123456789","fr")=="SIREN 123 456 789" and F.libelle_identifiant("DE1","en")=="VAT ID DE1"
import tempfile, pathlib
t=pathlib.Path(tempfile.mkdtemp(dir=T))
n1,c1=F.creer(d,t); n2,c2=F.creer(d,t); n3,_=F.creer(a,t); n4,_=F.creer(d,t,deja=["FP-2026-0009"])
assert (n1,n2,n3,n4)==("FP-2026-0001","FP-2026-0002","AV-2026-0001","FP-2026-0010"),(n1,n2,n3,n4)
assert c1.parent.name=="FACTURES_PROS" and c1.name=="FP-2026-0001 - Laboratoires Exemple SAS.pdf", c1
print("ok pdf")
