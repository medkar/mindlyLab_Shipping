/* Atelier cubes : page « Tous les cubes » (retrouver, ouvrir, renommer, dupliquer, supprimer). */
(function () {
  "use strict";
  const $ = id => document.getElementById(id);
  const grille = $("grille"), info = $("info");
  let projets = [], nbCorbeille = 0, corbeille = false, edition = null, signature = "";

  const echapper = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const sansAccents = s => String(s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

  function quand(iso) {
    if (!iso) return "";
    const d = new Date(iso), maintenant = new Date();
    const jour = d.toDateString() === maintenant.toDateString() ? "aujourd'hui"
      : d.toLocaleDateString("fr-FR", { day: "numeric", month: "short", year: d.getFullYear() === maintenant.getFullYear() ? undefined : "numeric" });
    return `${jour} à ${d.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" })}`;
  }
  const nomModele = m => !m ? "" : m.replace(/^claude-/, "").replace(/-(\d+)-(\d+)$/, " $1.$2").replace(/^./, c => c.toUpperCase());

  async function charger() {
    const r = await fetch(`/api/cubes${corbeille ? "?corbeille=1" : ""}`);
    const donnees = await r.json();
    const s = JSON.stringify(donnees);
    if (s === signature) return;
    signature = s;
    projets = donnees.projets;
    nbCorbeille = donnees.corbeille;
    afficher();
  }

  function trier(l) {
    const tri = $("tri").value;
    const cle = corbeille ? "supprime_le" : (tri === "cree" ? "cree_le" : "modifie_le");
    return l.sort((a, b) => tri === "nom" && !corbeille
      ? a.titre.localeCompare(b.titre, "fr", { sensitivity: "base" })
      : String(b[cle] || "").localeCompare(String(a[cle] || "")));
  }

  function carte(p) {
    const vignette = p.version
      ? `/api/projets/${p.id}/vignette?v=${p.version}${corbeille ? "&corbeille=1" : ""}`
      : null;
    const cube = vignette
      ? `<div class="cube ${p.cube === "blanc" ? "blanc" : "noir"}">${[0, 1, 2, 3, 4, 5].map(f =>
          `<i class="f${f}" style="background-image:url('${vignette}')"></i>`).join("")}</div>`
      : `<span class="sans-rendu">Pas encore de rendu</span>`;
    const meta = corbeille
      ? `Supprimé ${quand(p.supprime_le)}`
      : [quand(p.modifie_le), nomModele(p.modele), p.echanges > 1 ? `${p.echanges} échanges` : ""].filter(Boolean).join(" · ");
    const actions = corbeille
      ? `<button data-action="restaurer">Restaurer</button>
         <button data-action="effacer" class="danger">Supprimer définitivement</button>`
      : `<button data-action="ouvrir">Ouvrir</button>
         <button data-action="renommer">Renommer</button>
         <button data-action="dupliquer" ${p.en_cours ? "disabled title='Le designer travaille sur ce cube'" : ""}>Dupliquer</button>
         <button data-action="dossier">Fichiers</button>
         <button data-action="supprimer" class="danger" ${p.en_cours ? "disabled title='Le designer travaille sur ce cube'" : ""}>Supprimer</button>`;
    return `<article class="carte${corbeille ? " corbeille" : ""}" data-id="${p.id}">
      <div class="vitrine" ${corbeille ? "" : `data-action="ouvrir" title="Ouvrir dans le chat"`}>${cube}
        ${p.en_cours ? `<span class="badge"><i></i>Le designer travaille</span>` : ""}</div>
      <div class="corps">
        <p class="titre" ${corbeille ? "" : `data-action="ouvrir"`}>${echapper(p.titre)}</p>
        <div class="meta">${echapper(meta)}</div>
        ${p.theme && p.theme !== p.titre ? `<div class="meta">Thème : ${echapper(p.theme)}</div>` : ""}
      </div>
      <div class="actions">${actions}</div>
    </article>`;
  }

  function afficher() {
    if (edition) return;                    // renommage en cours : on ne redessine pas sous le curseur
    const q = sansAccents($("recherche").value.trim());
    const l = trier(projets.filter(p => !q || sansAccents(`${p.titre} ${p.theme} ${p.id}`).includes(q)));
    $("voirCorbeille").textContent = corbeille ? "Retour aux cubes" : `Corbeille${nbCorbeille ? ` (${nbCorbeille})` : ""}`;
    $("voirCorbeille").setAttribute("aria-pressed", corbeille);
    document.querySelector("h1").textContent = corbeille ? "Corbeille" : "Tous les cubes";
    info.textContent = corbeille
      ? (projets.length ? "Les cubes supprimés restent ici jusqu'à leur suppression définitive." : "")
      : `${projets.length} cube${projets.length > 1 ? "s" : ""}${q ? ` · ${l.length} trouvé${l.length > 1 ? "s" : ""}` : ""}`;
    grille.innerHTML = l.length ? l.map(carte).join("")
      : `<div class="vide">${corbeille ? "La corbeille est vide." : q ? "Aucun cube ne correspond." : "Aucun cube pour l'instant."}</div>`;
  }

  async function appel(url, corps) {
    const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corps || {}) });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) { alert(j.detail || "Action refusée."); return null; }
    return j;
  }

  let minuteur = null;
  function toast(texte, annuler) {
    $("toastTexte").textContent = texte;
    $("toastAnnuler").hidden = !annuler;
    $("toastAnnuler").onclick = async () => { $("toast").hidden = true; await annuler(); };
    $("toast").hidden = false;
    clearTimeout(minuteur);
    minuteur = setTimeout(() => { $("toast").hidden = true; }, 7000);
  }

  function renommer(article, p) {
    const titre = article.querySelector(".titre");
    edition = p.id;
    titre.innerHTML = `<input value="${echapper(p.titre)}" maxlength="120">`;
    const champ = titre.querySelector("input");
    champ.focus(); champ.select();
    let fini = false;
    const finir = async garder => {
      if (fini) return;
      fini = true;
      const nouveau = champ.value.trim();
      edition = null;
      if (garder && nouveau && nouveau !== p.titre) {
        const r = await appel(`/api/projets/${p.id}/renommer`, { titre: nouveau });
        if (r) p.titre = r.titre;
      }
      signature = "";
      afficher();
      charger();
    };
    champ.addEventListener("keydown", e => {
      if (e.key === "Enter") { e.preventDefault(); finir(true); }
      if (e.key === "Escape") finir(false);
    });
    champ.addEventListener("blur", () => finir(true));
  }

  grille.addEventListener("click", async e => {
    const b = e.target.closest("[data-action]");
    if (!b || b.disabled || e.target.closest("input")) return;
    const article = b.closest(".carte"), id = article.dataset.id;
    const p = projets.find(x => x.id === id);
    const action = b.dataset.action;
    if (action === "ouvrir") location.href = `/?p=${encodeURIComponent(id)}`;
    else if (action === "renommer") renommer(article, p);
    else if (action === "dossier") fetch(`/api/projets/${id}/dossier`, { method: "POST" });
    else if (action === "dupliquer") {
      b.disabled = true; b.textContent = "Copie…";
      const r = await appel(`/api/projets/${id}/dupliquer`);
      if (r) { toast(`« ${p.titre} » dupliqué.`); signature = ""; await charger(); }
      else { b.disabled = false; b.textContent = "Dupliquer"; }
    } else if (action === "supprimer") {
      const r = await appel(`/api/projets/${id}/supprimer`);
      if (r) {
        toast(`« ${p.titre} » mis à la corbeille.`, async () => {
          await appel(`/api/corbeille/${r.id}/restaurer`); signature = ""; charger();
        });
        signature = ""; charger();
      }
    } else if (action === "restaurer") {
      if (await appel(`/api/corbeille/${id}/restaurer`)) { toast(`« ${p.titre} » restauré.`); signature = ""; charger(); }
    } else if (action === "effacer") {
      if (!confirm(`Supprimer définitivement « ${p.titre} » ?\n\nLe dossier du cube (dessin, conversation, fichiers) est effacé. Ce n'est pas annulable.`)) return;
      if (await appel(`/api/corbeille/${id}/effacer`)) { signature = ""; charger(); }
    }
  });

  $("recherche").addEventListener("input", afficher);
  $("tri").addEventListener("change", () => { localStorage.setItem("atelier-tri", $("tri").value); afficher(); });
  $("voirCorbeille").addEventListener("click", () => { corbeille = !corbeille; signature = ""; charger(); });
  $("tri").value = localStorage.getItem("atelier-tri") || "modifie";

  charger();
  // Un cube en cours de dessin dans le chat change ici aussi (vignette, badge).
  setInterval(() => { if (!document.hidden) charger(); }, 4000);
})();
