/* Atelier cubes : chat avec le designer et aperçu du cube. */
(function () {
  "use strict";
  const $ = id => document.getElementById(id);
  const fil = $("fil"), texte = $("texte"), envoyer = $("envoyer"), arreter = $("arreter");
  const choix = $("projets"), vue = $("vue");
  let pid = null, flux = null, version = -1, vueActive = "cube", feuillesActuelles = [];
  let bulle = null, etapes = null, travail = null, enCours = false;
  // Versions du cube : versionVue = version regardée (null = l'état actuel).
  let versions = [], versionCourante = null, versionVue = null;
  const nomVersion = n => "v" + String(n).padStart(3, "0");

  const echapper = s => s.replace(/[&<>]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
  const enForme = s => echapper(s).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");

  const estImage = n => /\.(png|jpe?g|gif|webp|bmp|svg)$/i.test(n);

  function ajouter(role, t, m) {
    const vide = fil.querySelector(".vide");
    if (vide) vide.remove();
    const d = document.createElement("div");
    d.className = "msg " + role;
    d.innerHTML = enForme(t);
    const refs = (m && m.references) || [];
    if (refs.length) {
      const r = document.createElement("div");
      r.className = "refs";
      r.innerHTML = refs.map(n => {
        const url = `/api/projets/${pid}/references/${encodeURIComponent(n)}`;
        return estImage(n) ? `<a href="${url}" target="_blank" title="${echapper(n)}"><img src="${url}" alt=""></a>`
          : `<a href="${url}" target="_blank">${echapper(n)}</a>`;
      }).join("");
      d.appendChild(r);
    }
    if (m && (m.modele || m.version_cube) && role === "claude") {
      const q = document.createElement("span");
      q.className = "qui";
      q.textContent = m.modele || "";
      if (m.version_cube) {
        const a = document.createElement("a");
        a.href = "#"; a.dataset.version = m.version_cube;
        a.textContent = `Version ${m.version_cube}`;
        a.title = "Voir le cube tel qu'il était après cette réponse";
        q.appendChild(a);
      }
      d.appendChild(q);
    }
    fil.appendChild(d);
    fil.scrollTop = fil.scrollHeight;
    return d;
  }

  function occupe(oui) {
    enCours = oui;
    $("revenir").disabled = $("supprimerVersion").disabled = oui;
    envoyer.disabled = oui || !pid;
    texte.disabled = !pid;
    $("joindre").disabled = !pid;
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
    if (!pid) { vue.innerHTML = ""; $("bandeauVersion").hidden = true; return; }
    const v = versionVue && versions.find(x => x.n === versionVue);
    $("bandeauVersion").hidden = !v;
    if (v) {
      $("bandeauTexte").textContent = `Version ${v.n} · ${v.libelle} · ${new Date(v.le).toLocaleString("fr-FR", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}`
        + ` — le designer travaille sur la version actuelle (${versionCourante ? "v" + versionCourante : "dernier état"}).`;
    }
    const racine = v ? `/a/projets/${pid}/versions/${nomVersion(v.n)}/sorties` : `/a/projets/${pid}/sorties`;
    if (vueActive === "cube") {
      vue.innerHTML = v ? `<iframe src="/projets/${pid}/versions/${v.n}/apercu"></iframe>`
        : `<iframe src="/projets/${pid}/apercu?v=${version}"></iframe>`;
    } else {
      vue.innerHTML = `<div class="feuille"><img src="${racine}/${vueActive}.jpg?v=${version}" alt=""></div>`;
    }
    $("ouvrir3d").hidden = !version;
    $("ouvrir3d").href = `/projets/${pid}/apercu`;
    $("dossier").hidden = !version;
  }

  function majVersions(p) {
    versions = p.versions || [];
    versionCourante = p.version_courante || null;
    if (versionVue && (versionVue === versionCourante || !versions.some(v => v.n === versionVue))) versionVue = null;
    const sel = $("versions");
    sel.hidden = !versions.length;
    sel.innerHTML = versions.slice().reverse().map(v =>
      `<option value="${v.n}">Version ${v.n}${v.n === versionCourante ? " (actuelle)" : ""} · ${echapper(v.libelle.length > 40 ? v.libelle.slice(0, 40) + "…" : v.libelle)}</option>`).join("");
    sel.value = String(versionVue || versionCourante || "");
  }

  function voirVersion(n) {
    versionVue = n && n !== versionCourante ? n : null;
    $("versions").value = String(versionVue || versionCourante || "");
    ongletsFeuilles();
    afficherVue();
  }

  function ongletsFeuilles() {
    const v = versionVue && versions.find(x => x.n === versionVue);
    const feuilles = v ? (v.feuilles || []) : feuillesActuelles;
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
    else if (pid) {           // plus aucun cube (tous supprimés)
      pid = null; if (flux) flux.close();
      fil.innerHTML = `<div class="vide">Donne un thème au designer avec « Nouveau cube ».</div>`;
      occupe(false); afficherVue();
    }
  }

  async function ouvrir(id) {
    pid = id;
    localStorage.setItem("atelier-projet", id);
    if (flux) flux.close();
    bulle = etapes = null;
    if (travail) { travail.remove(); travail = null; }
    const p = await (await fetch(`/api/projets/${id}`)).json();
    fil.innerHTML = "";
    p.messages.forEach(m => ajouter(m.role, m.texte, m));
    if (p.modele) choisirModele($("modeleChat"), $("autreChat"), p.modele);
    if (!p.messages.length) fil.innerHTML = `<div class="vide">Pas encore de message.</div>`;
    feuillesActuelles = p.feuilles;
    version = p.version;
    versionVue = null;
    majVersions(p);
    ongletsFeuilles();
    afficherVue();
    occupe(p.en_cours);
    flux = new EventSource(`/api/projets/${id}/flux?depuis=${p.en_cours ? p.debut_tour : p.evenements}`);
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
      p.messages.forEach(m => ajouter(m.role, m.texte, m));
      bulle = etapes = null;
    }
    feuillesActuelles = p.feuilles;
    if (messages) versionVue = null;        // fin d'un tour : on montre le nouveau résultat
    majVersions(p);
    ongletsFeuilles();
    if (p.version !== version) { version = p.version; afficherVue(); }
    else if (messages) afficherVue();
  }

  choix.addEventListener("change", () => choix.value && ouvrir(choix.value));

  // ---------- Versions ----------
  $("versions").addEventListener("change", e => voirVersion(+e.target.value));
  fil.addEventListener("click", e => {
    const a = e.target.closest("a[data-version]");
    if (!a) return;
    e.preventDefault();
    voirVersion(+a.dataset.version);
  });
  $("voirActuelle").addEventListener("click", () => voirVersion(null));
  $("revenir").addEventListener("click", async () => {
    const n = versionVue;
    const r = await fetch(`/api/projets/${pid}/versions/${n}/restaurer`, { method: "POST" });
    if (!r.ok) { alert((await r.json().catch(() => ({}))).detail || "Retour refusé."); return; }
    versionVue = null;
    rafraichir(true);
  });
  $("supprimerVersion").addEventListener("click", async () => {
    const n = versionVue;
    if (!confirm(`Supprimer la version ${n} ? Son dessin et ses rendus sont effacés.`)) return;
    const r = await fetch(`/api/projets/${pid}/versions/${n}/supprimer`, { method: "POST" });
    if (!r.ok) { alert((await r.json().catch(() => ({}))).detail || "Suppression refusée."); return; }
    versionVue = null;
    rafraichir(true);
  });

  // Retour sur l'onglet après « Tous les cubes » (renommé, dupliqué, supprimé ailleurs) :
  // la liste est remise à jour ; le cube ouvert n'est rouvert que s'il a disparu.
  document.addEventListener("visibilitychange", async () => {
    if (document.hidden) return;
    const l = await (await fetch("/api/projets")).json();
    if (pid && !l.some(p => p.id === pid)) { liste(); return; }
    choix.innerHTML = l.length ? l.map(p => `<option value="${p.id}">${echapper(p.titre)}</option>`).join("")
      : `<option value="">Aucun cube</option>`;
    if (pid) choix.value = pid;
  });

  // ---------- Envoi ----------
  async function envoi() {
    const t = texte.value.trim();
    if ((!t && !joints.length) || !pid || envoyer.disabled) return;
    const modele = valeurModele($("modeleChat"), $("autreChat"));
    if (!modele) { $("autreChat").focus(); return; }
    const fichiers = joints.map(j => ({ nom: j.nom, donnees: j.donnees }));
    texte.value = "";
    joints = [];
    montrerJoints($("joints"), joints);
    ajouter("mehdi", t || "Voici des fichiers de référence.");
    occupe(true);
    const r = await fetch(`/api/projets/${pid}/message`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ texte: t, modele, fichiers }) });
    if (!r.ok) { ajouter("erreur", (await r.json().catch(() => ({}))).detail || "Envoi refusé."); occupe(false); }
  }

  // ---------- Modèles ----------
  async function chargerModeles() {
    const l = await (await fetch("/api/modeles")).json();
    for (const [sel, autre] of [[$("modeleChat"), $("autreChat")], [$("modeleNouveau"), $("autreNouveau")]]) {
      sel.innerHTML = l.map(m => `<option value="${echapper(m.nom)}">${echapper(m.libelle)}</option>`).join("")
        + `<option value="__autre">Autre…</option>`;
      sel.addEventListener("change", () => { autre.hidden = sel.value !== "__autre"; if (!autre.hidden) autre.focus(); });
    }
  }
  function valeurModele(sel, autre) {
    return sel.value === "__autre" ? autre.value.trim() : sel.value;
  }
  function choisirModele(sel, autre, nom) {
    if ([...sel.options].some(o => o.value === nom)) { sel.value = nom; autre.hidden = true; }
    else if (/^claude-/.test(nom)) { /* nom complet renvoyé par Claude : on garde le choix affiché */ }
    else { sel.value = "__autre"; autre.value = nom; autre.hidden = false; }
  }

  // ---------- Fichiers de référence ----------
  let joints = [], jointsNouveau = [];
  function lire(fichier) {
    return new Promise((ok, ko) => {
      const r = new FileReader();
      r.onload = () => ok({ nom: fichier.name || "capture.png", donnees: r.result, image: /^image\//.test(fichier.type) });
      r.onerror = ko;
      r.readAsDataURL(fichier);
    });
  }
  async function ajouterFichiers(liste, cible, zone) {
    for (const f of liste) {
      if (f.size > 50 * 1024 * 1024) { alert(`${f.name} : plus de 50 Mo, refusé.`); continue; }
      cible.push(await lire(f));
    }
    montrerJoints(zone, cible);
  }
  function montrerJoints(zone, liste) {
    zone.innerHTML = liste.map((j, i) => `<span class="joint">${j.image ? `<img src="${j.donnees}" alt="">` : ""}`
      + `<span title="${echapper(j.nom)}">${echapper(j.nom)}</span><button type="button" data-i="${i}" title="Retirer">×</button></span>`).join("");
  }
  function brancherDepot(element, cible, zone) {
    element.addEventListener("dragover", e => { e.preventDefault(); element.classList.add("survol"); });
    element.addEventListener("dragleave", e => { if (!element.contains(e.relatedTarget)) element.classList.remove("survol"); });
    element.addEventListener("drop", e => {
      e.preventDefault(); element.classList.remove("survol");
      if (e.dataTransfer.files.length) ajouterFichiers(e.dataTransfer.files, cible(), zone);
    });
  }
  $("joints").addEventListener("click", e => {
    const b = e.target.closest("button[data-i]"); if (!b) return;
    joints.splice(+b.dataset.i, 1); montrerJoints($("joints"), joints);
  });
  $("jointsNouveau").addEventListener("click", e => {
    const b = e.target.closest("button[data-i]"); if (!b) return;
    jointsNouveau.splice(+b.dataset.i, 1); montrerJoints($("jointsNouveau"), jointsNouveau);
  });
  $("joindre").addEventListener("click", () => $("fichiersChat").click());
  $("fichiersChat").addEventListener("change", e => { ajouterFichiers(e.target.files, joints, $("joints")); e.target.value = ""; });
  $("depotNouveau").addEventListener("click", () => $("fichiersNouveau").click());
  $("fichiersNouveau").addEventListener("change", e => { ajouterFichiers(e.target.files, jointsNouveau, $("jointsNouveau")); e.target.value = ""; });
  brancherDepot(document.querySelector("aside"), () => pid ? joints : [], $("joints"));
  brancherDepot($("depotNouveau"), () => jointsNouveau, $("jointsNouveau"));
  texte.addEventListener("paste", e => {
    const f = [...(e.clipboardData && e.clipboardData.files || [])];
    if (f.length) { e.preventDefault(); ajouterFichiers(f, joints, $("joints")); }
  });
  envoyer.addEventListener("click", envoi);
  texte.addEventListener("keydown", e => { if (e.key === "Enter" && e.ctrlKey) { e.preventDefault(); envoi(); } });
  arreter.addEventListener("click", () => fetch(`/api/projets/${pid}/arreter`, { method: "POST" }));

  // ---------- Nouveau cube ----------
  const dlg = $("dlg");
  $("nouveau").addEventListener("click", () => {
    $("formNouveau").reset();
    $("autreNouveau").hidden = true;
    jointsNouveau = []; montrerJoints($("jointsNouveau"), jointsNouveau);
    dlg.showModal(); $("theme").focus();
  });
  dlg.addEventListener("close", async () => {
    if (dlg.returnValue !== "ok") return;
    const theme = $("theme").value.trim();
    if (!theme) return;
    const modele = valeurModele($("modeleNouveau"), $("autreNouveau"));
    const r = await fetch("/api/projets", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ theme, precisions: $("precisions").value, modele,
        fichiers: jointsNouveau.map(j => ({ nom: j.nom, donnees: j.donnees })) }) });
    if (!r.ok) { alert((await r.json().catch(() => ({}))).detail || "Création refusée."); return; }
    const { id } = await r.json();
    choisirModele($("modeleChat"), $("autreChat"), modele);
    await liste(id);
  });

  // Arrivée depuis « Tous les cubes » : ?p=<cube> ouvre ce cube, ?nouveau=1 la fenêtre de création.
  const demande = new URLSearchParams(location.search);
  if (demande.has("p") || demande.has("nouveau")) history.replaceState(null, "", "/");
  chargerModeles().then(() => {
    liste(demande.get("p"));
    if (demande.has("nouveau")) $("nouveau").click();
  });
})();
