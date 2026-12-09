// Mise a jour en direct des pages. L'outil envoie une signature sur /evenements des que quelque chose
// change (ecriture en base, analyse, numero de colis, depot de Claude). La page redemande alors sa
// version partielle et remplace sur place les zones marquees data-vivant (meme id), sans se recharger.
// Apres un redemarrage de l'outil (autre instance), la page se recharge en entier pour prendre le nouveau code.
window.Vivant = (function () {
  const instance = s => (s || "").split(":")[0];

  // Ecoute le flux ; quandChange() est appele a chaque changement, jamais deux fois en meme temps.
  function ecouter(signature, quandChange) {
    let enCours = false, encore = false;
    async function lancer() {
      if (enCours) { encore = true; return; }
      enCours = true;
      try { await quandChange(); } catch (err) {}
      enCours = false;
      if (encore) { encore = false; lancer(); }
    }
    const flux = new EventSource("/evenements");
    flux.onmessage = ev => {
      if (signature && instance(ev.data) !== instance(signature)) { location.reload(); return; }
      if (ev.data !== signature) { signature = ev.data; lancer(); }
    };
  }

  async function charger(url) {
    const r = await fetch(url, { cache: "no-store" });
    return r.ok ? new DOMParser().parseFromString(await r.text(), "text/html") : null;
  }

  // Cle d'un champ de formulaire : action du formulaire + nom (+ rang si plusieurs champs portent la meme cle).
  function cles(zone) {
    const vus = {}, res = [];
    zone.querySelectorAll("input[name], textarea[name], select[name]").forEach(el => {
      if (el.type === "hidden" || el.type === "file") return;
      const k = (el.form ? el.form.getAttribute("action") || "" : "") + "|" + el.name + (el.type === "radio" || el.type === "checkbox" ? "|" + el.value : "");
      vus[k] = (vus[k] || 0) + 1;
      res.push([k + "#" + vus[k], el]);
    });
    return res;
  }
  function modifie(el) {
    if (el.type === "checkbox" || el.type === "radio") return el.checked !== el.defaultChecked;
    if (el.tagName === "SELECT") return [...el.options].some(o => o.selected !== o.defaultSelected);
    return el.value !== el.defaultValue;
  }
  // Chemin d'un element dans sa zone (rangs parmi les freres), pour retrouver son equivalent.
  function chemin(el, zone) {
    const p = [];
    for (; el && el !== zone; el = el.parentElement) p.unshift([...el.parentElement.children].indexOf(el));
    return p;
  }
  function suivre(zone, p) {
    let el = zone;
    for (const i of p) { el = el && el.children[i]; }
    return el || null;
  }

  // Saisies pas encore envoyees, champ actif et son curseur, defilement interne, traductions affichees :
  // releves avant le remplacement, remis apres.
  function releverSaisie(ancien) {
    const actif = ancien.contains(document.activeElement) ? document.activeElement : null;
    const etat = { champs: [], actif: null, defile: [], trads: [] };
    cles(ancien).forEach(([k, el]) => {
      if (modifie(el)) etat.champs.push([k, el.type === "checkbox" || el.type === "radio" ? el.checked
        : el.tagName === "SELECT" ? [...el.options].map(o => o.selected) : el.value]);
      if (el === actif) etat.actif = [k, el.selectionStart, el.selectionEnd];
    });
    ancien.querySelectorAll("*").forEach(el => { if (el.scrollTop > 0) etat.defile.push([chemin(el, ancien), el.scrollTop]); });
    ancien.querySelectorAll("[data-traduire]").forEach(b => {
      const c = document.getElementById(b.dataset.traduire);
      if (c && !c.hidden) etat.trads.push(b.dataset.traduire);
    });
    return etat;
  }
  function remettreSaisie(n, etat) {
    const parCle = new Map(cles(n));
    etat.champs.forEach(([k, v]) => {
      const el = parCle.get(k);
      if (!el) return;
      if (el.type === "checkbox" || el.type === "radio") el.checked = v;
      else if (el.tagName === "SELECT") [...el.options].forEach((o, i) => { o.selected = !!v[i]; });
      else el.value = v;
    });
    etat.defile.forEach(([p, h]) => { const el = suivre(n, p); if (el) el.scrollTop = h; });
    etat.trads.forEach(id => {
      const c = n.querySelector("#" + CSS.escape(id));
      if (!c) return;
      c.hidden = false;
      n.querySelectorAll('[data-traduire="' + id + '"]').forEach(b => { b.textContent = "Masquer la traduction"; });
    });
    if (etat.actif) {
      const el = parCle.get(etat.actif[0]);
      if (el) {
        el.focus({ preventScroll: true });
        try { if (etat.actif[1] !== null) el.setSelectionRange(etat.actif[1], etat.actif[2]); } catch (x) {}
      }
    }
  }

  // Remplace chaque zone data-vivant du document recu qui a change. Cases cochees des cartes,
  // <details> ouverts et saisies en cours sont gardes. Renvoie les zones remplacees.
  function remplacerZones(doc) {
    const faites = [];
    doc.querySelectorAll("[data-vivant][id]").forEach(neuf => {
      const ancien = document.getElementById(neuf.id);
      if (!ancien || ancien.outerHTML === neuf.outerHTML) return;
      const coches = new Set([...ancien.querySelectorAll(".carte-cmd")].filter(c => c.querySelector(".coche")?.checked).map(c => c.dataset.rid));
      const ouverts = [...ancien.querySelectorAll("details")].map(d => d.open);
      const saisie = releverSaisie(ancien);
      const n = document.adoptNode(neuf);
      ancien.replaceWith(n);
      remettreSaisie(n, saisie);
      n.querySelectorAll(".carte-cmd").forEach(c => {
        const k = c.querySelector(".coche");
        if (k && coches.has(c.dataset.rid)) { k.checked = true; c.classList.add("cochee"); }
      });
      const details = n.querySelectorAll("details");
      if (details.length === ouverts.length) details.forEach((d, i) => { d.open = ouverts[i]; });
      faites.push(n);
    });
    return faites;
  }

  return { ecouter, charger, remplacerZones };
})();
