// Onglets « Fiche » et « Messages » des fiches de commande : page Commandes et surimpression des
// autres pages. Le contenu de l'onglet Messages vient de /commande/<n>/messages ; les actions
// (proposer, traduire, brouillon, envoyer) passent par /messages/<conversation>/action en JSON.
(function () {
  const MO = 1048576;

  async function charger(zone) {
    clearTimeout(zone._minuteur);
    try {
      const r = await fetch(zone.dataset.messages, { cache: "no-store" });
      zone.innerHTML = r.ok ? await r.text() : '<p class="bandeau ko">Messages indisponibles.</p>';
    } catch (e) {
      zone.innerHTML = '<p class="bandeau ko">Messages indisponibles.</p>';
    }
    const fil = zone.querySelector(".om-fil");
    if (fil) fil.scrollTop = fil.scrollHeight;
    // Proposition de l'IA ou envoi par Claude en cours : on revient voir toutes les 3 secondes
    if (zone.querySelector("[data-attente]")) zone._minuteur = setTimeout(() => { if (!zone.hidden) charger(zone); }, 3000);
  }

  function montrer(p, onglet) {
    p.classList.toggle("mode-messages", onglet === "messages");
    p.querySelectorAll(".pn-onglets [data-onglet]").forEach(b => b.classList.toggle("on", b.dataset.onglet === onglet));
    const zone = p.querySelector(".pn-vue-messages");
    if (!zone) return;
    zone.hidden = onglet !== "messages";
    if (!zone.hidden) charger(zone);
  }

  function etat(form, texte, ko) {
    const e = form.querySelector(".om-etat");
    if (e) { e.textContent = texte || ""; e.classList.toggle("ko", !!ko); }
  }

  // Les envois d'un meme formulaire partent l'un apres l'autre, dans l'ordre (brouillon puis traduction...)
  function poster(form, action) {
    form._file = (form._file || Promise.resolve()).then(async () => {
      const corps = new URLSearchParams(new FormData(form));
      corps.set("action", action);
      corps.set("json", "1");
      etat(form, action === "envoyer" ? "Ouverture de Claude…" : action === "enregistrer" ? "Enregistrement…" : "…");
      let d;
      try {
        const r = await fetch(form.getAttribute("action"), { method: "POST", body: corps });
        d = await r.json();
      } catch (e) { d = { erreur: "Pas de réponse de l'outil." }; }
      if (d.erreur) { etat(form, d.erreur, true); return; }
      if (action === "enregistrer") { etat(form, "Brouillon enregistré."); return; }
      const zone = form.closest(".pn-vue-messages");
      await charger(zone);
      const nouveau = zone.querySelector(".om-reponse");
      if (nouveau && d.message) etat(nouveau, d.message);
    });
    return form._file;
  }

  async function joindre(form, fichier) {
    const max = (+form.dataset.pieceMax || 20) * MO;
    if (fichier.size > max) {
      etat(form, `« ${fichier.name} » fait ${(fichier.size / MO).toFixed(1)} Mo : Etsy accepte ${form.dataset.pieceMax} Mo au plus.`, true);
      return;
    }
    etat(form, "Fichier en cours d'ajout…");
    let d;
    try {
      const r = await fetch("/piece?nom=" + encodeURIComponent(fichier.name), { method: "POST", body: fichier });
      d = await r.json();
    } catch (e) { d = { erreur: "Le fichier n'a pas pu être ajouté." }; }
    if (d.erreur) { etat(form, d.erreur, true); return; }
    form.elements.piece.value = d.chemin;
    form.querySelector(".om-piece-nom").textContent = fichier.name;
    form.querySelector(".om-piece").hidden = false;
    poster(form, "enregistrer");
  }

  document.addEventListener("click", ev => {
    const onglet = ev.target.closest("[data-onglet]");
    if (onglet && onglet.closest(".panneau")) { ev.preventDefault(); montrer(onglet.closest(".panneau"), onglet.dataset.onglet); return; }
    const j = ev.target.closest(".om-joindre");
    if (j) { j.closest("form").querySelector(".om-fichier").click(); return; }
    const x = ev.target.closest(".om-retirer");
    if (x) {
      const form = x.closest("form");
      form.elements.piece.value = "";
      form.querySelector(".om-piece").hidden = true;
      poster(form, "enregistrer");
    }
  });

  document.addEventListener("change", ev => {
    if (ev.target.matches(".om-fichier") && ev.target.files[0]) { joindre(ev.target.closest("form"), ev.target.files[0]); ev.target.value = ""; }
    else if (ev.target.matches(".om-reponse textarea")) poster(ev.target.closest("form"), "enregistrer");
  });

  document.addEventListener("submit", ev => {
    const form = ev.target.closest(".om-reponse");
    if (!form) return;
    ev.preventDefault();
    poster(form, ev.submitter ? ev.submitter.value : "enregistrer");
  });

  // Glisser-deposer d'une piece jointe sur la zone de reponse. Ailleurs dans une fiche, un fichier
  // lache ne doit pas ouvrir le fichier dans le navigateur (on perdrait la page).
  document.addEventListener("dragover", ev => {
    if (!ev.target.closest || !ev.target.closest(".panneau")) return;
    ev.preventDefault();
    const zone = ev.target.closest(".om-reponse");
    document.querySelectorAll(".om-reponse.depot").forEach(z => { if (z !== zone) z.classList.remove("depot"); });
    if (zone) zone.classList.add("depot");
  });
  document.addEventListener("dragleave", ev => {
    const zone = ev.target.closest && ev.target.closest(".om-reponse");
    if (zone && !zone.contains(ev.relatedTarget)) zone.classList.remove("depot");
  });
  document.addEventListener("drop", ev => {
    if (!ev.target.closest || !ev.target.closest(".panneau")) return;
    ev.preventDefault();
    const zone = ev.target.closest(".om-reponse");
    document.querySelectorAll(".om-reponse.depot").forEach(z => z.classList.remove("depot"));
    if (zone && ev.dataTransfer.files[0]) joindre(zone, ev.dataTransfer.files[0]);
  });
})();
