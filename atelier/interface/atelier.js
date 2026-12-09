/* Atelier cubes : chat avec le designer et aperçu du cube. */
(function () {
  "use strict";
  const $ = id => document.getElementById(id);
  const fil = $("fil"), texte = $("texte"), envoyer = $("envoyer"), arreter = $("arreter");
  const choix = $("projets"), vue = $("vue");
  let pid = null, flux = null, version = -1, vueActive = "cube", feuilles = [];
  let bulle = null, etapes = null, travail = null;

  const echapper = s => s.replace(/[&<>]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
  const enForme = s => echapper(s).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");

  function ajouter(role, t) {
    const vide = fil.querySelector(".vide");
    if (vide) vide.remove();
    const d = document.createElement("div");
    d.className = "msg " + role;
    d.innerHTML = enForme(t);
    fil.appendChild(d);
    fil.scrollTop = fil.scrollHeight;
    return d;
  }

  function occupe(oui) {
    envoyer.disabled = oui || !pid;
    texte.disabled = !pid;
    arreter.hidden = !oui;
    if (oui && !travail) {
      etapes = document.createElement("div");
      etapes.className = "etapes";
      fil.appendChild(etapes);
      travail = document.createElement("div");
      travail.className = "travail";
      travail.innerHTML = "<i></i><span>Le designer travaille…</span>";
      fil.appendChild(travail);
      fil.scrollTop = fil.scrollHeight;
    }
    if (!oui && travail) { travail.remove(); travail = null; }
  }

  // ---------- Vue de droite ----------
  function afficherVue() {
    document.querySelectorAll("#onglets [data-vue]").forEach(b =>
      b.setAttribute("aria-pressed", b.dataset.vue === vueActive));
    if (!pid) { vue.innerHTML = ""; return; }
    if (vueActive === "cube") {
      vue.innerHTML = `<iframe src="/projets/${pid}/apercu?v=${version}"></iframe>`;
    } else {
      vue.innerHTML = `<div class="feuille"><img src="/a/projets/${pid}/sorties/${vueActive}.jpg?v=${version}" alt=""></div>`;
    }
    $("ouvrir3d").hidden = !version;
    $("ouvrir3d").href = `/projets/${pid}/apercu`;
    $("dossier").hidden = !version;
  }

  function ongletsFeuilles() {
    $("ongletsFeuilles").innerHTML = feuilles.map(c =>
      `<button data-vue="${c}">Feuille ${c}</button>`).join("");
    if (vueActive !== "cube" && !feuilles.includes(vueActive)) vueActive = "cube";
  }

  $("onglets").addEventListener("click", e => {
    const b = e.target.closest("[data-vue]");
    if (!b) return;
    vueActive = b.dataset.vue;
    afficherVue();
  });
  $("dossier").addEventListener("click", e => {
    e.preventDefault();
    fetch(`/api/projets/${pid}/dossier`, { method: "POST" });
  });

  // ---------- Projets ----------
  async function liste(selection) {
    const l = await (await fetch("/api/projets")).json();
    choix.innerHTML = l.length ? l.map(p => `<option value="${p.id}">${echapper(p.titre)}</option>`).join("")
      : `<option value="">Aucun cube</option>`;
    const cible = selection || localStorage.getItem("atelier-projet");
    if (cible && l.some(p => p.id === cible)) choix.value = cible;
    if (choix.value) ouvrir(choix.value);
  }

  async function ouvrir(id) {
    pid = id;
    localStorage.setItem("atelier-projet", id);
    if (flux) flux.close();
    bulle = etapes = null;
    if (travail) { travail.remove(); travail = null; }
    const p = await (await fetch(`/api/projets/${id}`)).json();
    fil.innerHTML = "";
    p.messages.forEach(m => ajouter(m.role, m.texte));
    if (!p.messages.length) fil.innerHTML = `<div class="vide">Pas encore de message.</div>`;
    feuilles = p.feuilles;
    version = p.version;
    ongletsFeuilles();
    afficherVue();
    occupe(p.en_cours);
    flux = new EventSource(`/api/projets/${id}/flux?depuis=${p.en_cours ? 0 : p.evenements}`);
    flux.onmessage = e => recevoir(JSON.parse(e.data));
  }

  function recevoir(e) {
    if (e.type === "debut") { occupe(true); bulle = null; }
    else if (e.type === "texte") {
      if (!bulle) { bulle = ajouter("claude", ""); if (travail) fil.appendChild(travail); }
      bulle.textContent += e.texte;
      fil.scrollTop = fil.scrollHeight;
    } else if (e.type === "nouveau_bloc") {
      // Texte intermédiaire (entre deux actions) : on le garde discret.
      if (bulle) { bulle.style.opacity = ".65"; bulle = null; }
    } else if (e.type === "outil") {
      if (!etapes) occupe(true);
      const s = document.createElement("span");
      s.textContent = e.texte;
      etapes.appendChild(s);
      fil.scrollTop = fil.scrollHeight;
    } else if (e.type === "version") {
      if (e.version && e.version !== version) rafraichir();
    } else if (e.type === "fin") {
      occupe(false);
      rafraichir(true);
    }
  }

  async function rafraichir(messages) {
    const p = await (await fetch(`/api/projets/${pid}`)).json();
    if (messages) {
      fil.innerHTML = "";
      p.messages.forEach(m => ajouter(m.role, m.texte));
      bulle = etapes = null;
    }
    feuilles = p.feuilles;
    ongletsFeuilles();
    if (p.version !== version) { version = p.version; afficherVue(); }
    else if (messages) afficherVue();
  }

  choix.addEventListener("change", () => choix.value && ouvrir(choix.value));

  // ---------- Envoi ----------
  async function envoi() {
    const t = texte.value.trim();
    if (!t || !pid || envoyer.disabled) return;
    texte.value = "";
    ajouter("mehdi", t);
    occupe(true);
    const r = await fetch(`/api/projets/${pid}/message`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ texte: t }) });
    if (!r.ok) { ajouter("erreur", (await r.json()).detail || "Envoi refusé."); occupe(false); }
  }
  envoyer.addEventListener("click", envoi);
  texte.addEventListener("keydown", e => { if (e.key === "Enter" && e.ctrlKey) { e.preventDefault(); envoi(); } });
  arreter.addEventListener("click", () => fetch(`/api/projets/${pid}/arreter`, { method: "POST" }));

  // ---------- Nouveau cube ----------
  const dlg = $("dlg");
  $("nouveau").addEventListener("click", () => { $("formNouveau").reset(); dlg.showModal(); $("theme").focus(); });
  dlg.addEventListener("close", async () => {
    if (dlg.returnValue !== "ok") return;
    const theme = $("theme").value.trim();
    if (!theme) return;
    const r = await fetch("/api/projets", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ theme, precisions: $("precisions").value }) });
    const { id } = await r.json();
    await liste(id);
  });

  liste();
})();
