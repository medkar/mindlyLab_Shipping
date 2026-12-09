# Atelier cubes (en développement, à part de l'outil)

**Chat avec le designer** : `atelier/lancer-atelier.bat` → http://127.0.0.1:8770/
(port 8764 = outil de la boutique, 8765 = retour de connexion Etsy). « Nouveau cube » :
un thème (et des précisions) ; le designer (Claude Code, `claude -p` sur l'abonnement,
sans fenêtre) écrit `design.py`, lance le rendu, regarde le résultat, se corrige et
répond. Les messages suivants reprennent la même session (`--resume`) : allers-retours.
À droite : cube 3D, feuilles d'impression, bouton « Fichiers » (ouvre le dossier).
- `serveur.py` : serveur (FastAPI) et pilotage de Claude, flux en direct (SSE).
- `interface/` : la page du chat.
- `consignes-designer.md` : consignes données au designer (ajoutées au prompt système).
- `REGLES.md` : règles de dessin apprises avec Mehdi, lues par le designer à chaque cube.
- `rendre.py <projet>` : rendu d'un projet (le designer lance `python rendre.py` dans son dossier).
- `projets/<id>/` (hors dépôt) : `design.py`, `conversation.json`, `sorties/`.

Génération de cubes à partir d'un thème : dessin des 6 faces en SVG, puis fichiers
de fabrication pour la Cricut (JPG d'impression + PNG de découpe), plus tard aperçu
3D et fiche produit. Rien ici n'est importé par l'outil (`app/`) : on peut le casser
sans gêner l'outil. Il y sera branché quand il sera au point.

- `gabarit.py` : géométrie de la feuille, mesurée sur le gabarit de Mehdi
  (`1-RUBIK'S CUBES/1-PI/V2/gabarit decoupe.png`, 5000 × 3338 px à 770,66 dpi).
  Le gabarit recalculé retombe sur l'original à 0,06 % des pixels près (bords des coins).
- `rendu.py` : feuille complète (fond de chaque face, dessin découpé aux carrés arrondis),
  coloris `classique` (blanc, bleu, orange, vert, jaune, rouge, trait noir), `noir`, `blanc`.
- `apercu/cube.html` : aperçu 3D (three.js r149 dans `ressources/vendor/`, licence MIT), s'ouvre en double-clic.
  Cube de 57 mm, 27 petits cubes, autocollants affichés à 16,85 mm (marge noire comme sur ses cubes) ;
  palette classique de Mehdi, une face vue de face rend à peu près sa couleur ; glisser, molette, vues,
  rotation auto, fond clair/sombre. Couleurs unies pour l'instant ; chaque autocollant est repéré
  (`Cube.autocollants[face][ligne][col]`) et a ses coordonnées de texture prêtes pour la feuille.
- Chaque essai écrit aussi `sorties/<nom>/apercu.html` (double-clic) : le cube 3D avec le dessin
  posé sur les autocollants, boutons des coloris (classique, noir). Faces : blanc dessus, jaune dessous,
  bleu devant, rouge à droite, vert derrière, orange à gauche (`rendu.FACES_CUBE`).
- `essais/` : un fichier par essai, `python atelier/essais/<nom>.py` avec le Python du venv.
- Sorties dans `atelier/sorties/<nom>/` (hors dépôt).

Composant en plus, installé à part pour ne pas toucher au venv de l'outil :
`python -m pip install --target "%LOCALAPPDATA%\mindly-expeditions\atelier-lib" resvg-py`
(`rendu.py` ajoute ce dossier au chemin).
