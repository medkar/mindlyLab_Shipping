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
    if (ev.key !== "Escape" || ev.target.closest("input, textarea, select") || document.querySelector("dialog[open]")) return;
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
    try { await fetch(f.getAttribute("action"), { method: "POST", body: corps }); } catch (err) {}
  });

  // « Dans les commandes » : nom et photo de chaque variante. L'affichage change des le clic ;
  // l'enregistrement (et la copie de la photo depuis Etsy, qui peut prendre quelques secondes) suit en
  // arriere-plan, dans l'ordre des actions. En cas d'echec, la vignette revient et un message s'affiche.
  let filePc = Promise.resolve();
  function envoyerPc(url, options, siEchec) {
    filePc = filePc.then(async () => {
      let d;
      try { d = await (await fetch(url, Object.assign({ method: "POST" }, options))).json(); }
      catch (err) { d = { erreur: "Non enregistré : l'outil ne répond pas." }; }
      if (d.ok) statut("Enregistré dans l'outil.");
      else { statut(d.erreur || "Non enregistré."); if (siEchec) siEchec(); }
    });
  }
  const lignePc = combo => [...document.querySelectorAll(".fp-pc-ligne")].find(l => l.dataset.combinaison === combo);
  function vignette(combo, src) {
    const l = lignePc(combo), v = l && l.querySelector(".fp-pc-vignette");
    if (!v) return "";
    const avant = v.innerHTML;
    v.innerHTML = src ? '<img alt="">' : '<span class="fp-pc-vide">aucune</span>';
    if (src) v.querySelector("img").src = src;
    const m = l.querySelector(".fp-pc-actions small");
    if (m) m.remove();
    return avant;
  }
  function remettre(combo, html) { const l = lignePc(combo); if (l) l.querySelector(".fp-pc-vignette").innerHTML = html; }

  document.addEventListener("change", ev => {
    const champ = ev.target;
    if (champ.name !== "pc_nom" || !champ.closest(".fp-pc")) return;
    envoyerPc(champ.closest(".fp-pc").dataset.url,
              { body: new URLSearchParams({ combinaison: champ.closest(".fp-pc-ligne").dataset.combinaison, nom: champ.value }) });
  });
  document.addEventListener("keydown", ev => {
    if (ev.key === "Enter" && ev.target.name === "pc_nom") { ev.preventDefault(); ev.target.blur(); }
  });

  document.addEventListener("click", ev => {
    const b = ev.target.closest("[data-pc-choisir]");
    if (!b) return;
    const ligne = b.closest(".fp-pc-ligne"), section = b.closest(".fp-pc");
    ouvrirChoix(section.dataset.url, ligne.dataset.combinaison, ligne.dataset.libelle, ligne.dataset.choisie,
                JSON.parse(section.querySelector(".fp-pc-images").textContent || "[]"));
  });

  // Fenetre de choix : posee sur <body>, hors des zones remplacees par la mise a jour en direct
  function ouvrirChoix(url, combo, libelle, choisie, images) {
    const d = document.createElement("dialog");
    d.className = "fp-pc-dialog";
    d.innerHTML = `<div class="fp-pc-cadre">
      <h3></h3>
      <div class="fp-pc-grille"></div>
      <label class="fp-ajout fp-pc-import"><input type="file" accept=".jpg,.jpeg,.png,.webp" hidden><span>+ Importer une autre photo</span><small>JPG, PNG ou WebP, 20 Mo au plus · ou glisse-la ici</small></label>
      <div class="fp-pc-pied"><button type="button" class="secondaire" data-retirer>Retirer la photo</button><button type="button" data-fermer>Fermer</button></div>
    </div>`;
    d.querySelector("h3").textContent = "Photo dans les commandes · " + libelle;
    const grille = d.querySelector(".fp-pc-grille");
    if (!images.length) grille.innerHTML = '<p class="discret">Cette fiche n\'a pas de photo sur Etsy.</p>';
    const fermer = () => { if (d.open) d.close(); d.remove(); };
    images.forEach((i, k) => {
      const bt = document.createElement("button");
      bt.type = "button";
      bt.className = "fp-pc-img" + (i.id === choisie ? " on" : "");
      bt.setAttribute("aria-pressed", i.id === choisie ? "true" : "false");
      bt.innerHTML = `<img alt="Photo ${k + 1}">`;
      bt.querySelector("img").src = i.petite;
      bt.addEventListener("click", () => {
        const avant = vignette(combo, i.petite);
        fermer();
        envoyerPc(url, { body: new URLSearchParams({ combinaison: combo, image: i.id }) }, () => remettre(combo, avant));
      });
      grille.appendChild(bt);
    });
    const retirer = d.querySelector("[data-retirer]");
    retirer.hidden = !choisie;
    retirer.addEventListener("click", () => {
      const avant = vignette(combo, "");
      fermer();
      envoyerPc(url, { body: new URLSearchParams({ combinaison: combo, image: "" }) }, () => remettre(combo, avant));
    });
    const importer = fichier => {
      if (!fichier) return;
      if (fichier.size > 20 * 1024 * 1024) { statut(`« ${fichier.name} » fait plus de 20 Mo.`); return; }
      const avant = vignette(combo, URL.createObjectURL(fichier));
      fermer();
      envoyerPc(url + "/import?combinaison=" + encodeURIComponent(combo), { body: fichier }, () => remettre(combo, avant));
    };
    d.querySelector("input[type=file]").addEventListener("change", e => importer(e.target.files[0]));
    d.addEventListener("dragover", e => e.preventDefault());
    d.addEventListener("drop", e => { e.preventDefault(); e.stopPropagation(); importer(e.dataTransfer.files[0]); });
    d.querySelector("[data-fermer]").addEventListener("click", fermer);
    d.addEventListener("close", () => d.remove());
    d.addEventListener("click", e => { if (e.target === d) fermer(); });   // clic a cote du cadre
    document.body.appendChild(d);
    d.showModal();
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
