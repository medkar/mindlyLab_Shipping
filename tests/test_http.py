import os
import os, sys, tempfile, pathlib
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),"test_expeditions.py")).read().split("def M(")[0])
from app import photos
c=TestClient(main.app)
photos.DOSSIER = pathlib.Path(tempfile.mkdtemp())/"photos"
r=c.get("/photos"); assert r.status_code==200 and "0</strong> photo(s) sur 24" in r.text, r.text[:500]
assert c.put("/photo/zzz",content=b"\xff\xd8\xff").status_code==404
assert c.put("/photo/globe-noir",content=b"hello").status_code==400
assert c.put("/photo/globe-noir",content=b"\xff\xd8\xff123").status_code==200
r=c.get("/photo/globe-noir"); assert r.status_code==200 and r.headers["content-type"]=="image/jpeg"
assert c.get("/photo/globe-classique").status_code==404
assert "1</strong> photo(s) sur 24" in c.get("/photos").text
print("http ok")
