// Page Produits et creation pas a pas. Les ecouteurs sont poses une seule fois sur le document : ils
// valent aussi pour ce qui arrive par la mise a jour en direct (vivant.js remplace #corps).
(function () {
  if (window.__produits) return;
  window.__produits = true;

  // Navigation sans rechargement : fiche choisie, onglet, filtre, etape (etat dans l'adresse)
  let derniere = 0;   // seule la derniere navigation demandee s'affiche (clics rapides)
  async function aller(href, pousser) {
    const n = ++derniere;
    const u = new URL(href, location.href);
    u.searchParams.set("partiel", "1");
    const doc = await Vivant.charger(u.pathname + u.search);
    if (n !== derniere) return;
    if (!doc) { location.href = href; return; }
    if (pousser) history.pushState(null, "", href);
    Vivant.remplacerZones(doc);
  }
  document.addEventListener("click", ev => {
    const a = ev.target.closest("a[data-nav]");
    if (!a || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.button !== 0) return;
    ev.preventDefault();
    aller(a.href, true);
  });
  window.addEventListener("popstate", () => aller(location.href, false));
  document.addEventListener("keydown", ev => {
    if (ev.key !== "Escape" || ev.target.closest("input, textarea, select")) return;
    const fermer = document.querySelector(".fp-fermer");
    if (fermer) aller(fermer.href, true);
  });

  // Confirmation avant les actions qui touchent Etsy ou qui retirent quelque chose
  document.addEventListener("click", ev => {
    const b = ev.target.closest("button[data-confirmer]");
    if (b && !confirm(b.dataset.confirmer)) ev.preventDefault();
  }, true);

  // Enregistrement automatique : le champ quitte part tout seul dans l'outil (jamais sur Etsy)
  const statut = texte => { const s = document.querySelector(".fp-statut"); if (s) s.textContent = texte; };
  document.addEventListener("change", async ev => {
    const champ = ev.target, f = champ.closest("form.fp-form");
    if (!f || !champ.name) return;
    statut("Enregistrement…");
    try {
      const d = await (await fetch(f.dataset.auto, { method: "POST", body: new URLSearchParams(new FormData(f)) })).json();
      statut(d.ok ? "Enregistré dans l'outil." : d.erreur);
    } catch (err) { statut("Non enregistré : l'outil ne répond pas."); }
  });
  document.addEventListener("submit", async ev => {
    const f = ev.target;
    if (f.matches("form.fp-form")) { ev.preventDefault(); return; }   // Entree : l'enregistrement se fait au change
    if (!f.matches("form.fp-rapide")) return;
    ev.preventDefault();
    const corps = new URLSearchParams(new FormData(f));
    if (ev.submitter && ev.submitter.name) corps.set(ev.submitter.name, ev.submitter.value);
    const pc = ev.submitter && ev.submitter.closest(".fp-pc-ligne");
    if (pc) { choisirPhotoCommande(pc, ev.submitter, f.getAttribute("action"), corps); return; }
    try { await fetch(f.getAttribute("action"), { method: "POST", body: corps }); } catch (err) {}
  });

  // Photo des commandes : la selection s'affiche des le clic ; l'enregistrement (et la copie de la
  // photo depuis Etsy, qui peut prendre quelques secondes) suit en arriere-plan, dans l'ordre des clics.
  let filePc = Promise.resolve();
  function choisirPhotoCommande(ligne, bouton, url, corps) {
    const avant = ligne.querySelector(".fp-pc-img.on");
    const marquer = b => ligne.querySelectorAll(".fp-pc-img").forEach(x => {
      x.classList.toggle("on", x === b); x.setAttribute("aria-pressed", x === b ? "true" : "false");
    });
    const choisie = bouton.classList.contains("fp-pc-img") ? bouton : null;
    marquer(choisie);
    const etat = ligne.querySelector(".fp-pc-nom small");
    const texteAvant = etat ? etat.textContent : "";
    if (etat && choisie) { etat.textContent = "photo choisie"; etat.classList.remove("fp-pc-sans"); }
    filePc = filePc.then(async () => {
      let d;
      try { d = await (await fetch(url, { method: "POST", body: corps })).json(); }
      catch (err) { d = { erreur: "Non enregistré : l'outil ne répond pas." }; }
      if (!d.ok) {
        marquer(avant); if (etat) etat.textContent = texteAvant;
        statut(d.erreur || "Photo non enregistrée.");
      }
    });
  }

  // Photos : bouton ou glisser-deposer, envoyees une par une dans l'outil
  async function envoyer(url, fichiers) {
    for (const fichier of fichiers) {
      if (fichier.size > 20 * 1024 * 1024) { statut(`« ${fichier.name} » fait plus de 20 Mo.`); continue; }
      statut(`Envoi de « ${fichier.name} »…`);
      try {
        const d = await (await fetch(url + "?nom=" + encodeURIComponent(fichier.name), { method: "POST", body: fichier })).json();
        statut(d.ok ? "Photo ajoutée dans l'outil." : d.erreur);
      } catch (err) { statut("Photo non envoyée : l'outil ne répond pas."); }
    }
  }
  document.addEventListener("change", ev => {
    const i = ev.target.closest("input[type=file][data-photos]");
    if (i) { envoyer(i.dataset.photos, [...i.files]); i.value = ""; }
  });
  document.addEventListener("dragover", ev => { if (ev.target.closest(".fp-photos")) ev.preventDefault(); });
  document.addEventListener("drop", ev => {
    const zone = ev.target.closest(".fp-photos"), i = zone && zone.querySelector("input[data-photos]");
    if (!i) return;
    ev.preventDefault();
    envoyer(i.dataset.photos, [...ev.dataTransfer.files]);
  });
})();
