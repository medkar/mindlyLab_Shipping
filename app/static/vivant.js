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

  // Remplace chaque zone data-vivant du document recu qui a change. Cases cochees des cartes et
  // <details> ouverts sont gardes. Renvoie les zones remplacees.
  function remplacerZones(doc) {
    const faites = [];
    doc.querySelectorAll("[data-vivant][id]").forEach(neuf => {
      const ancien = document.getElementById(neuf.id);
      if (!ancien || ancien.outerHTML === neuf.outerHTML) return;
      const coches = new Set([...ancien.querySelectorAll(".carte-cmd")].filter(c => c.querySelector(".coche")?.checked).map(c => c.dataset.rid));
      const ouverts = [...ancien.querySelectorAll("details")].map(d => d.open);
      const n = document.adoptNode(neuf);
      ancien.replaceWith(n);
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
