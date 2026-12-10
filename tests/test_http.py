import os
import os, sys, tempfile, pathlib
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),"test_expeditions.py")).read().split("def M(")[0])
from app import photos
c=TestClient(main.app)
photos.DOSSIER_FICHES = pathlib.Path(tempfile.mkdtemp(dir=T))/"fiches"
assert c.get("/photos").status_code==404 and c.put("/photo/globe-noir",content=bytes([255,216,255])).status_code==405
assert photos.enregistrer_fiche("123", bytes([255,216,255])+b"1")
r=c.get("/photo/f-123"); assert r.status_code==200 and r.headers["content-type"]=="image/jpeg"
assert c.get("/photo/f-456").status_code==404 and c.get("/photo/globe-classique").status_code==404
assert "Photos des produits" not in c.get("/journal").text and 'class="eteindre"' in c.get("/journal").text
print("http ok")
