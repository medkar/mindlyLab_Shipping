/* Aperçu 3D du cube (three.js r149, sans module : la page s'ouvre en double-clic).

   Dimensions en millimètres : cube de 57 mm, 27 petits cubes au pas de 19 mm,
   autocollants de 17,4 mm à coins arrondis de 1,35 mm (mesurés sur le gabarit).

   Chaque autocollant est rangé dans Cube.autocollants[face][ligne][colonne],
   vu de l'extérieur de la face (ligne 0 en haut). Faces : U dessus, D dessous,
   F avant, B arrière, R droite, L gauche. Pour U, l'avant est en bas ; pour D,
   l'avant est en haut. Les coordonnées de texture de chaque autocollant vont de
   0 à 1, haut de l'image en haut : on pourra y poser les carrés de la feuille. */
(function () {
  "use strict";

  // Autocollant affiché un peu plus petit que sur la feuille (17,4 mm) : sur les vrais
  // cubes de Mehdi, la marge noire autour est plus large (remarque du 9 décembre).
  const PAS = 19, PETIT = 18.85, ARRONDI_CORPS = 1.2;
  const AUTOCOLLANT = 16.85, ARRONDI_AUTOCOLLANT = 1.3, RELIEF = 0.06;

  // Palette des cubes classiques de Mehdi (mesurée sur ses feuilles, voir rendu.py).
  const COULEURS = { U: "#ffffff", F: "#124eea", R: "#ff0000", B: "#00bb00", L: "#ff6400", D: "#ffff00" };

  // Plastique du cube : Mehdi a des cubes noirs et des cubes blancs. Le blanc est un peu
  // moins clair que le papier des autocollants, comme en vrai : on devine leur bord.
  const CORPS = {
    noir: { couleur: "#0a0a0b", rugosite: 0.5, reflets: 0.5, fente: "#000000" },
    blanc: { couleur: "#e9e8e4", rugosite: 0.55, reflets: 0.3, fente: "#77766f" },
  };

  // Couleurs données en sRGB (comme à l'impression), converties pour l'éclairage.
  THREE.ColorManagement.legacyMode = false;

  // ---------- Scène ----------
  const rendu = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  rendu.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  rendu.outputEncoding = THREE.sRGBEncoding;
  rendu.toneMapping = THREE.NoToneMapping;   // couleurs fidèles à l'impression
  document.body.appendChild(rendu.domElement);

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(26, 1, 1, 3000);
  camera.position.set(0, 6, 300);
  camera.lookAt(0, 0, 0);

  // Reflets doux : environnement fabriqué à partir d'une petite « pièce » éclairée.
  (function environnement() {
    const piece = new THREE.Scene();
    const murs = new THREE.Mesh(new THREE.BoxGeometry(100, 100, 100),
      new THREE.MeshBasicMaterial({ color: 0x3a3a3a, side: THREE.BackSide }));
    piece.add(murs);
    const panneau = (x, y, z, l, h, force) => {
      const m = new THREE.Mesh(new THREE.PlaneGeometry(l, h),
        new THREE.MeshBasicMaterial({ color: new THREE.Color(force, force, force) }));
      m.position.set(x, y, z); m.lookAt(0, 0, 0); piece.add(m);
    };
    panneau(0, 49, 0, 60, 60, 3.2);     // plafond
    panneau(-49, 10, 20, 40, 50, 1.8);  // gauche
    panneau(49, 20, -10, 30, 40, 1.2);  // droite
    panneau(0, 15, 49, 50, 30, 1.0);    // face
    const pmrem = new THREE.PMREMGenerator(rendu);
    scene.environment = pmrem.fromScene(piece, 0.04).texture;
  })();

  // Lumière principale venant du haut, plus une lumière douce depuis l'appareil :
  // une face vue de face garde à peu près sa couleur d'impression.
  const lumiere = new THREE.DirectionalLight(0xffffff, 0.7);
  lumiere.position.set(-30, 220, 60);
  scene.add(lumiere);
  const face = new THREE.DirectionalLight(0xffffff, 0.8);
  face.position.set(-0.7, 0.6, 1);   // décalée : pas de reflet blanc renvoyé droit vers l'appareil
  camera.add(face);
  scene.add(camera);
  scene.add(new THREE.HemisphereLight(0xffffff, 0x888888, 0.38));

  // Ombre douce posée sous le cube (dégradé radial), la même sous tous les angles.
  const sol = (function () {
    const c = document.createElement("canvas"); c.width = c.height = 256;
    const x = c.getContext("2d"), g = x.createRadialGradient(128, 128, 0, 128, 128, 128);
    g.addColorStop(0, "rgba(0,0,0,1)"); g.addColorStop(0.45, "rgba(0,0,0,.55)"); g.addColorStop(1, "rgba(0,0,0,0)");
    x.fillStyle = g; x.fillRect(0, 0, 256, 256);
    const m = new THREE.Mesh(new THREE.PlaneGeometry(105, 105),
      new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(c), transparent: true, opacity: 0.22, depthWrite: false }));
    m.rotation.x = -Math.PI / 2;
    m.position.y = -52;   // sous le coin le plus bas, quel que soit l'angle (rayon 49,4 mm)
    scene.add(m);
    return m;
  })();

  // ---------- Géométries ----------
  function boiteArrondie(taille, r, seg) {
    const g = new THREE.BoxGeometry(taille, taille, taille, seg, seg, seg);
    const p = g.attributes.position, v = new THREE.Vector3(), c = new THREE.Vector3();
    const m = taille / 2 - r;
    for (let i = 0; i < p.count; i++) {
      v.fromBufferAttribute(p, i);
      c.set(THREE.MathUtils.clamp(v.x, -m, m), THREE.MathUtils.clamp(v.y, -m, m), THREE.MathUtils.clamp(v.z, -m, m));
      v.sub(c);
      if (v.lengthSq() > 0) v.setLength(r);
      v.add(c);
      p.setXYZ(i, v.x, v.y, v.z);
    }
    g.computeVertexNormals();
    return g;
  }

  function carreArrondi(t, r) {
    const s = new THREE.Shape(), d = t / 2;
    s.moveTo(-d + r, -d);
    s.lineTo(d - r, -d); s.quadraticCurveTo(d, -d, d, -d + r);
    s.lineTo(d, d - r); s.quadraticCurveTo(d, d, d - r, d);
    s.lineTo(-d + r, d); s.quadraticCurveTo(-d, d, -d, d - r);
    s.lineTo(-d, -d + r); s.quadraticCurveTo(-d, -d, -d + r, -d);
    const g = new THREE.ShapeGeometry(s, 8);
    const p = g.attributes.position, uv = g.attributes.uv;
    for (let i = 0; i < p.count; i++) uv.setXY(i, p.getX(i) / t + 0.5, p.getY(i) / t + 0.5);
    return g;
  }

  const geoCorps = boiteArrondie(PETIT, ARRONDI_CORPS, 14);
  const geoAutocollant = carreArrondi(AUTOCOLLANT, ARRONDI_AUTOCOLLANT);
  const matCorps = new THREE.MeshStandardMaterial({ color: CORPS.noir.couleur, roughness: 0.5, metalness: 0, envMapIntensity: 0.5 });
  // Cœur sombre, un peu en retrait : c'est lui qu'on voit au fond des fentes entre les
  // petits cubes (sur un cube blanc, les fentes restent des lignes grises, comme en vrai).
  const matFente = new THREE.MeshBasicMaterial({ color: CORPS.noir.fente });

  // Orientation de chaque face : normale, droite et haut de l'autocollant vu de l'extérieur.
  const V = (x, y, z) => new THREE.Vector3(x, y, z);
  const FACES = {
    F: { n: V(0, 0, 1), d: V(1, 0, 0), h: V(0, 1, 0) },
    B: { n: V(0, 0, -1), d: V(-1, 0, 0), h: V(0, 1, 0) },
    R: { n: V(1, 0, 0), d: V(0, 0, -1), h: V(0, 1, 0) },
    L: { n: V(-1, 0, 0), d: V(0, 0, 1), h: V(0, 1, 0) },
    U: { n: V(0, 1, 0), d: V(1, 0, 0), h: V(0, 0, -1) },
    D: { n: V(0, -1, 0), d: V(1, 0, 0), h: V(0, 0, 1) },
  };

  // ---------- Le cube ----------
  const cube = new THREE.Group();
  scene.add(cube);
  const COEUR = 3 * PAS - (PAS - PETIT) - 2 * ARRONDI_CORPS;   // affleure le fond des fentes
  cube.add(new THREE.Mesh(new THREE.BoxGeometry(COEUR, COEUR, COEUR), matFente));
  const autocollants = {};
  for (const f in FACES) autocollants[f] = [[], [], []];

  for (let i = -1; i <= 1; i++) for (let j = -1; j <= 1; j++) for (let k = -1; k <= 1; k++) {
    const petit = new THREE.Group();
    petit.position.set(i * PAS, j * PAS, k * PAS);
    const corps = new THREE.Mesh(geoCorps, matCorps);
    petit.add(corps);
    for (const nom in FACES) {
      const F = FACES[nom], pos = V(i, j, k);
      if (pos.dot(F.n) !== 1) continue;                  // face intérieure : pas d'autocollant
      const col = Math.round(pos.dot(F.d)) + 1;
      const ligne = 1 - Math.round(pos.dot(F.h));
      const mat = new THREE.MeshPhysicalMaterial({
        color: COULEURS[nom], roughness: 0.8, clearcoat: 0.0, specularIntensity: 0.25, clearcoatRoughness: 0.3, envMapIntensity: 0.05,
        polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -1,
      });
      const a = new THREE.Mesh(geoAutocollant, mat);
      a.matrixAutoUpdate = false;
      a.matrix.makeBasis(F.d, F.h, F.n).setPosition(F.n.clone().multiplyScalar(PETIT / 2 + RELIEF));
      a.userData = { face: nom, ligne, col };
      petit.add(a);
      autocollants[nom][ligne][col] = a;
    }
    cube.add(petit);
  }

  // ---------- Vues ----------
  const qAxe = (x, y, z, angle) => new THREE.Quaternion().setFromAxisAngle(V(x, y, z), angle);
  const VUES = {
    "trois-quarts": qAxe(1, 0, 0, 0.55).multiply(qAxe(0, 1, 0, -Math.PI / 4)),
    avant: new THREE.Quaternion(),
    dessus: qAxe(1, 0, 0, Math.PI / 2),
    dessous: qAxe(1, 0, 0, -Math.PI / 2),
  };
  cube.quaternion.copy(VUES["trois-quarts"]);

  let anim = null;
  function allerVers(q) {
    anim = { de: cube.quaternion.clone(), vers: q.clone(), t0: performance.now(), duree: 650 };
    vitesse.set(0, 0);
  }

  // ---------- Manipulation ----------
  const el = rendu.domElement;
  const vitesse = new THREE.Vector2();   // inertie après un lâcher (radians par image)
  let saisi = null, auto = false;
  const SENS = 0.0085;

  function tourner(dx, dy) {
    const q = qAxe(0, 1, 0, dx).multiply(qAxe(1, 0, 0, dy));
    cube.quaternion.premultiply(q).normalize();
  }

  el.addEventListener("pointerdown", e => {
    el.setPointerCapture(e.pointerId);
    saisi = { x: e.clientX, y: e.clientY, t: performance.now() };
    anim = null; vitesse.set(0, 0);
    el.classList.add("saisi");
  });
  el.addEventListener("pointermove", e => {
    if (!saisi) return;
    const dx = (e.clientX - saisi.x) * SENS, dy = (e.clientY - saisi.y) * SENS;
    tourner(dx, dy);
    vitesse.set(dx, dy);
    saisi.x = e.clientX; saisi.y = e.clientY; saisi.t = performance.now();
  });
  const lacher = () => {
    if (!saisi) return;
    if (performance.now() - saisi.t > 80) vitesse.set(0, 0);   // arrêt avant le lâcher : pas d'élan
    saisi = null; el.classList.remove("saisi");
  };
  el.addEventListener("pointerup", lacher);
  el.addEventListener("pointercancel", lacher);
  el.addEventListener("dblclick", () => allerVers(VUES["trois-quarts"]));
  el.addEventListener("wheel", e => {
    e.preventDefault();
    camera.position.multiplyScalar(Math.exp(e.deltaY * 0.001));
    const d = THREE.MathUtils.clamp(camera.position.length(), 150, 700);
    camera.position.setLength(d);
  }, { passive: false });

  document.querySelectorAll("[data-vue]").forEach(b =>
    b.addEventListener("click", () => allerVers(VUES[b.dataset.vue])));
  const boutonAuto = document.getElementById("auto");
  boutonAuto.addEventListener("click", () => {
    auto = !auto; boutonAuto.setAttribute("aria-pressed", auto);
  });
  const boutonFond = document.getElementById("fond");
  function poserFond(sombre) {
    document.body.classList.toggle("sombre", sombre);
    boutonFond.textContent = sombre ? "Fond clair" : "Fond sombre";
    sol.material.opacity = sombre ? 0.5 : 0.22;
  }
  boutonFond.addEventListener("click", () => poserFond(!document.body.classList.contains("sombre")));
  // Fond sombre par défaut (choix de Mehdi, 9 décembre). Posé ici aussi pour les aperçus
  // rendus avant ce choix (leur apercu.html est une copie de l'ancien cube.html), sans
  // l'animation du fond clair vers le sombre à l'ouverture.
  document.body.style.transition = "none";
  poserFond(true);
  void document.body.offsetHeight;
  document.body.style.transition = "";

  // ---------- Boucle ----------
  function taille() {
    const l = window.innerWidth, h = window.innerHeight;
    rendu.setSize(l, h);
    camera.aspect = l / h;
    camera.updateProjectionMatrix();
  }
  window.addEventListener("resize", taille);
  taille();

  const adoucir = t => t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
  function image(maintenant) {
    if (anim) {
      const t = Math.min(1, (maintenant - anim.t0) / anim.duree);
      cube.quaternion.slerpQuaternions(anim.de, anim.vers, adoucir(t));
      if (t === 1) anim = null;
    } else if (!saisi) {
      if (vitesse.lengthSq() > 1e-8) { tourner(vitesse.x, vitesse.y); vitesse.multiplyScalar(0.94); }
      if (auto) cube.quaternion.premultiply(qAxe(0, 1, 0, 0.006));
    }
    rendu.render(scene, camera);
    requestAnimationFrame(image);
  }
  requestAnimationFrame(image);

  // ---------- Dessin posé sur les autocollants ----------
  // donnees : { nom, feuilles: {coloris: image data:}, carres: {face: [ligne][col] = [x, y, l, h]} }
  // (coordonnées des carrés en fraction de la feuille, voir rendu.apercu).
  const textures = {};
  function poserCouleurs(coloris) {
    const tex = textures[coloris];
    for (const f in autocollants) for (let l = 0; l < 3; l++) for (let c = 0; c < 3; c++) {
      const a = autocollants[f][l][c], m = a.material;
      if (m.map) m.map.dispose();
      if (tex) {
        const [x, y, w, h] = Cube.design.carres[f][l][c];
        const t = tex.clone();
        t.repeat.set(w, h);
        t.offset.set(x, 1 - y - h);
        t.needsUpdate = true;
        m.map = t;
        m.color.set("#ffffff");
      } else {
        m.map = null;
        m.color.set(COULEURS[f]);
      }
      m.needsUpdate = true;
    }
    document.querySelectorAll("[data-coloris]").forEach(b =>
      b.setAttribute("aria-pressed", b.dataset.coloris === coloris));
  }

  // Couleur du plastique : "noir" ou "blanc".
  function poserCorps(nom) {
    const c = CORPS[nom] || CORPS.noir;
    matCorps.color.set(c.couleur);
    matCorps.roughness = c.rugosite;
    matCorps.envMapIntensity = c.reflets;
    matFente.color.set(c.fente);
    Cube.corps = CORPS[nom] ? nom : "noir";
    document.querySelectorAll("[data-corps]").forEach(b =>
      b.setAttribute("aria-pressed", b.dataset.corps === Cube.corps));
  }
  document.querySelectorAll("[data-corps]").forEach(b =>
    b.addEventListener("click", () => poserCorps(b.dataset.corps)));

  function poserDesign(donnees) {
    Cube.design = donnees;
    document.getElementById("soustitre").textContent = donnees.nom + " · modèle 57 mm";
    poserCorps(donnees.cube || "noir");     // le cube pour lequel le dessin a été pensé
    const zone = document.getElementById("coloris");
    const noms = Object.keys(donnees.feuilles);
    let reste = noms.length;
    noms.forEach(c => {
      const img = new Image();
      img.onload = () => {
        const t = new THREE.Texture(img);
        t.encoding = THREE.sRGBEncoding;
        t.anisotropy = rendu.capabilities.getMaxAnisotropy();
        t.needsUpdate = true;
        textures[c] = t;
        if (--reste === 0) poserCouleurs(noms[0]);
      };
      img.src = donnees.feuilles[c];
      const b = document.createElement("button");
      b.dataset.coloris = c;
      b.textContent = c.charAt(0).toUpperCase() + c.slice(1);
      b.addEventListener("click", () => poserCouleurs(c));
      zone.appendChild(b);
    });
    zone.hidden = noms.length < 2;          // un seul coloris : rien à choisir
  }

  window.Cube = { THREE, scene, camera, rendu, cube, autocollants, FACES, VUES, allerVers, poserDesign, poserCouleurs, poserCorps, corps: "noir" };
})();
