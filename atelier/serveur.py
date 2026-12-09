"""Atelier cubes : chat avec le designer (Claude Code) et aperçu du cube.

Lancer : lancer-atelier.bat, ou python atelier/serveur.py avec le Python du venv.
Interface : http://127.0.0.1:8770/  (l'outil de la boutique reste sur 8764 : rien de commun.)

Chaque cube est un projet (dossier projets/<id>/) : design.py écrit par Claude,
conversation.json, sorties/. Un message lance `claude -p` dans le dossier du projet,
sans fenêtre, en reprenant la même session (--resume) : Claude garde le fil des
allers-retours. Son avancement arrive dans la page en direct (Server-Sent Events).
"""
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
import uuid
import webbrowser
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

ICI = Path(__file__).resolve().parent
PROJETS = ICI / "projets"
PORT = 8770      # 8764 : outil de la boutique, 8765 : retour de connexion Etsy
MODELE = "opus"
PYTHON = Path(os.environ.get("LOCALAPPDATA", "")) / "mindly-expeditions" / "venv" / "Scripts" / "python.exe"

app = FastAPI()


@app.middleware("http")
async def sans_cache(request, suite):
    # Les rendus changent sous le même nom : le navigateur doit toujours redemander.
    r = await suite(request)
    r.headers["Cache-Control"] = "no-cache"
    return r


app.mount("/a", StaticFiles(directory=str(ICI)), name="atelier")

# État des conversations en cours, par projet : événements (pour le flux) et processus.
etats = {}
verrou = threading.Lock()


# ---------- Projets ----------

def ident(theme):
    t = unicodedata.normalize("NFKD", theme).encode("ascii", "ignore").decode().lower()
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:40] or "cube"
    return datetime.now().strftime("%Y%m%d-%H%M") + "-" + t


def dossier(pid):
    if not re.fullmatch(r"[\w-]+", pid):
        raise HTTPException(404)
    d = PROJETS / pid
    if not (d / "conversation.json").exists():
        raise HTTPException(404)
    return d


def lire(d):
    return json.loads((d / "conversation.json").read_text(encoding="utf-8"))


def ecrire(d, conv):
    (d / "conversation.json").write_text(json.dumps(conv, ensure_ascii=False, indent=1), encoding="utf-8")


DESIGN_VIDE = '''"""Cube : {theme}"""
import gabarit as G
import rendu

TITRE = {titre!r}
CUBE = "noir"
COLORIS = "noir"
PALETTES = {{}}


def dessin(face, encre, fond):
    return ""
'''

STUB_RENDRE = '''"""Rendu de ce cube : python rendre.py (lance le rendu de l'atelier avec le bon Python)."""
import os, subprocess, sys
ici = os.path.dirname(os.path.abspath(__file__))
py = os.path.join(os.environ["LOCALAPPDATA"], "mindly-expeditions", "venv", "Scripts", "python.exe")
sys.exit(subprocess.call([py, "-X", "utf8", {rendre!r}, ici]))
'''


def creer(theme, precisions):
    pid = ident(theme)
    d = PROJETS / pid
    d.mkdir(parents=True)
    (d / "design.py").write_text(DESIGN_VIDE.format(theme=theme, titre=theme[:40]), encoding="utf-8")
    (d / "rendre.py").write_text(STUB_RENDRE.format(rendre=str(ICI / "rendre.py")), encoding="utf-8")
    ecrire(d, {"theme": theme, "titre": theme, "session": str(uuid.uuid4()), "demarre": False,
               "cree_le": datetime.now().isoformat(timespec="seconds"), "messages": [], "version": 0})
    texte = f"Nouveau cube. Thème : {theme}"
    if precisions.strip():
        texte += f"\nPrécisions de Mehdi : {precisions.strip()}"
    return pid, texte


def version_sorties(d):
    a = d / "sorties" / "apercu.js"
    return int(a.stat().st_mtime) if a.exists() else 0


# ---------- Conversation avec Claude ----------

def evenement(pid, **e):
    with verrou:
        etats[pid]["evenements"].append(e)


def resume_outil(nom, entree):
    if nom in ("Edit", "Write", "MultiEdit"):
        f = Path(entree.get("file_path", "")).name
        return f"Modifie {f}" if nom != "Write" else f"Écrit {f}"
    if nom == "Read":
        f = Path(entree.get("file_path", "")).name
        return "Regarde le rendu" if f.endswith(".png") else f"Lit {f}"
    if nom == "Bash":
        return "Lance le rendu" if "rendre" in entree.get("command", "") else "Lance une commande"
    return nom


def lancer_claude(pid, texte):
    d = PROJETS / pid
    conv = lire(d)
    conv["messages"].append({"role": "mehdi", "texte": texte, "le": datetime.now().isoformat(timespec="seconds")})
    ecrire(d, conv)
    exe = shutil.which("claude")
    cmd = [exe, "-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages",
           "--model", MODELE, "--permission-mode", "acceptEdits",
           "--append-system-prompt-file", str(ICI / "consignes-designer.md"),
           "--add-dir", str(ICI),
           "--allowedTools", "Read", "Edit", "Write", "Glob", "Grep",
           "Bash(python rendre.py)", "Bash(python rendre.py:*)"]
    cmd += ["--resume", conv["session"]] if conv["demarre"] else ["--session-id", conv["session"]]
    with verrou:
        etats[pid] = {"evenements": [], "proc": None, "en_cours": True}
    evenement(pid, type="debut")

    def suivre():
        texte_final, partiel, erreur = "", "", None
        try:
            proc = subprocess.Popen(cmd, cwd=str(d), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            etats[pid]["proc"] = proc
            proc.stdin.write(texte.encode("utf-8"))
            proc.stdin.close()
            for ligne in proc.stdout:
                try:
                    m = json.loads(ligne)
                except ValueError:
                    continue
                t = m.get("type")
                if t == "system" and m.get("subtype") == "init":
                    conv2 = lire(d)
                    if not conv2["demarre"]:
                        conv2["demarre"] = True
                        ecrire(d, conv2)
                elif t == "stream_event":
                    ev = m.get("event", {})
                    if ev.get("type") == "content_block_delta" and ev.get("delta", {}).get("type") == "text_delta":
                        partiel += ev["delta"]["text"]
                        evenement(pid, type="texte", texte=ev["delta"]["text"])
                    elif ev.get("type") == "message_start" and partiel:
                        partiel = ""
                        evenement(pid, type="nouveau_bloc")
                elif t == "assistant":
                    for c in m.get("message", {}).get("content", []):
                        if c.get("type") == "tool_use":
                            evenement(pid, type="outil", texte=resume_outil(c.get("name"), c.get("input", {})))
                elif t == "user":
                    # Résultat d'un outil : si c'était le rendu, l'aperçu peut se recharger.
                    v = version_sorties(d)
                    evenement(pid, type="version", version=v)
                elif t == "result":
                    texte_final = m.get("result", "") or partiel
                    if m.get("is_error"):
                        erreur = texte_final or "Claude Code a renvoyé une erreur."
            proc.wait()
            if proc.returncode and not texte_final:
                erreur = proc.stderr.read().decode("utf-8", "replace")[-800:] or f"code {proc.returncode}"
        except Exception as e:  # noqa: BLE001
            erreur = str(e)
        conv3 = lire(d)
        if texte_final:
            conv3["messages"].append({"role": "claude", "texte": texte_final,
                                      "le": datetime.now().isoformat(timespec="seconds")})
        if erreur:
            conv3["messages"].append({"role": "erreur", "texte": erreur,
                                      "le": datetime.now().isoformat(timespec="seconds")})
        conv3["version"] = version_sorties(d)
        ecrire(d, conv3)
        with verrou:
            etats[pid]["en_cours"] = False
        evenement(pid, type="fin", version=conv3["version"])

    threading.Thread(target=suivre, daemon=True).start()


def en_cours(pid):
    e = etats.get(pid)
    return bool(e and e["en_cours"])


# ---------- Routes ----------

@app.get("/")
def accueil():
    return FileResponse(ICI / "interface" / "atelier.html")


@app.get("/api/projets")
def liste():
    PROJETS.mkdir(exist_ok=True)
    out = []
    for d in sorted(PROJETS.iterdir(), reverse=True):
        if (d / "conversation.json").exists():
            c = lire(d)
            out.append({"id": d.name, "titre": c.get("titre") or c.get("theme"), "cree_le": c.get("cree_le")})
    return out


@app.post("/api/projets")
async def nouveau(req: Request):
    f = await req.json()
    theme = (f.get("theme") or "").strip()
    if not theme:
        raise HTTPException(400, "Thème vide")
    pid, texte = creer(theme, f.get("precisions") or "")
    lancer_claude(pid, texte)
    return {"id": pid}


@app.get("/api/projets/{pid}")
def projet(pid: str):
    d = dossier(pid)
    c = lire(d)
    sorties = d / "sorties"
    feuilles = sorted(p.stem for p in sorties.glob("*.jpg")) if sorties.exists() else []
    try:
        # Le dernier rendu dit quel coloris le dessin a choisi : on ne montre que celui-là,
        # même si d'anciennes feuilles restent dans le dossier.
        choisis = json.loads((sorties / "etat.json").read_text(encoding="utf-8"))["coloris"]
        feuilles = [x for x in choisis if x in feuilles] or feuilles
    except (OSError, ValueError, KeyError):
        pass
    e = etats.get(pid)
    return {"id": pid, "titre": c.get("titre"), "messages": c["messages"], "en_cours": en_cours(pid),
            "version": version_sorties(d), "evenements": len(e["evenements"]) if e else 0,
            "feuilles": feuilles}


@app.post("/api/projets/{pid}/message")
async def message(pid: str, req: Request):
    d = dossier(pid)
    if en_cours(pid):
        raise HTTPException(409, "Claude travaille encore sur le message précédent.")
    texte = ((await req.json()).get("texte") or "").strip()
    if not texte:
        raise HTTPException(400, "Message vide")
    lancer_claude(d.name, texte)
    return {"ok": True}


@app.post("/api/projets/{pid}/arreter")
def arreter(pid: str):
    dossier(pid)
    e = etats.get(pid)
    if e and e.get("proc") and e["proc"].poll() is None:
        subprocess.run(["taskkill", "/PID", str(e["proc"].pid), "/T", "/F"], capture_output=True)
    return {"ok": True}


@app.post("/api/projets/{pid}/dossier")
def ouvrir_dossier(pid: str):
    d = dossier(pid)
    os.startfile(d / "sorties" if (d / "sorties").exists() else d)
    return {"ok": True}


@app.get("/api/projets/{pid}/flux")
async def flux(pid: str, request: Request, depuis: int = 0):
    dossier(pid)

    async def gen():
        i = depuis
        yield "retry: 1500\n\n"
        while not await request.is_disconnected():
            e = etats.get(pid)
            evs = e["evenements"] if e else []
            while i < len(evs):
                yield "data: " + json.dumps(evs[i], ensure_ascii=False) + "\n\n"
                i += 1
            await asyncio.sleep(0.25)

    return StreamingResponse(gen(), media_type="text/event-stream")


@app.get("/projets/{pid}/apercu")
def apercu(pid: str):
    d = dossier(pid)
    a = d / "sorties" / "apercu.html"
    if not a.exists():
        return HTMLResponse("<body style='font:15px Segoe UI;color:#888;display:grid;place-items:center;"
                            "height:100vh;margin:0;background:#ecebe7'>L'aperçu apparaîtra après le premier rendu.</body>")
    # Servi sous /a/... pour que les chemins relatifs (three.js, cube.js) se résolvent.
    return HTMLResponse(f"<script>location.replace('/a/projets/{pid}/sorties/apercu.html?v={int(time.time())}')</script>")


if __name__ == "__main__":
    import uvicorn
    PROJETS.mkdir(exist_ok=True)
    if "--sans-navigateur" not in sys.argv:
        threading.Timer(1.2, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}/")).start()
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
