# Atelier cubes (en développement, à part de l'outil)

**Chat avec le designer** : bouton « Atelier cubes » du menu de l'outil (démarre l'atelier si besoin, nouvel onglet), ou `atelier/lancer-atelier.bat` → http://127.0.0.1:8770/
(port 8764 = outil de la boutique, 8765 = retour de connexion Etsy). « Nouveau cube » :
un thème (et des précisions) ; le designer (Claude Code, `claude -p` sur l'abonnement,
sans fenêtre) écrit `design.py`, lance le rendu, regarde le résultat, se corrige et
répond. Les messages suivants reprennent la même session (`--resume`) : allers-retours.
À droite : cube 3D, feuille d'impression, bouton « Fichiers » (ouvre le dossier).
Choix de Mehdi (9 décembre) : textes du cube en anglais sauf demande contraire ; un seul
coloris par cube, choisi par le designer (couleurs libres, repère : une seule couleur et
noir et blanc se vendent le mieux) ; cube noir ou cube blanc, choisi par le designer
(`CUBE` dans `design.py`), avec une bascule « Cube noir / Cube blanc » dans l'aperçu.
- `serveur.py` : serveur (FastAPI) et pilotage de Claude, flux en direct (SSE).
- `interface/` : la page du chat.
- `consignes-designer.md` : partie technique des consignes du designer (fichiers, format, géométrie, polices, méthode).
- `PREPROMPT.md` : direction artistique (pré-prompt), **modifiable par Mehdi**. `serveur.py` met les deux bout à bout
  à chaque message (`projets/_consignes-envoyees.md`) et les passe à `claude --append-system-prompt-file` :
  une modification du pré-prompt vaut dès le message suivant. Partie 11 : règles données par Mehdi
  (le designer les annonce par « Règle à retenir : »).
- `modeles.txt` : modèles proposés dans la page (le premier est le modèle par défaut, Fable). Noms courts
  (`fable`, `opus`, `sonnet`) = dernière version de chaque famille, rien à changer quand une version sort ;
  « Autre… » dans la page pour taper n'importe quel nom. Le modèle se choisit à la création et à chaque message ;
  le nom complet du modèle utilisé s'affiche sous chaque réponse.
- Fichiers de référence : bouton « Joindre », glisser-déposer ou capture collée dans le champ (et zone de dépôt
  dans « Nouveau cube »). Rangés dans `projets/<id>/references/`, annoncés au designer dans le message.
  60 Mo au plus par message.
- `rendre.py <projet>` : rendu d'un projet (le designer lance `python rendre.py` dans son dossier). Pour sa relecture :
  `apercu-plat.png` et `face-0.png` à `face-5.png` (chaque face en grand), avec du gris entre les autocollants
  (la feuille d'impression reste blanche). Polices : Windows, polices installées pour l'utilisateur, `ressources/polices/`.
- `projets/<id>/` (hors dépôt) : `design.py`, `conversation.json`, `sorties/`.
- Page « Tous les cubes » (`/cubes`, bouton en haut du chat ; `interface/cubes.html`, `cubes.js`) : un petit cube
  en 3D CSS par projet (tourne au survol), fait de `sorties/vignette.webp` (les 6 faces côte à côte sur le plastique,
  refaite par le serveur quand la feuille est plus récente). Recherche, tri, ouvrir (`/?p=<id>`), renommer, dupliquer
  (dossier copié, et la session du designer recopiée sous un nouvel identifiant, chemins réécrits : la copie garde la
  mémoire des échanges), fichiers, supprimer. Supprimer = déplacer dans `projets/_corbeille/` (« Annuler » quelques
  secondes, puis « Restaurer » depuis la corbeille) ; « Supprimer définitivement » seulement depuis la corbeille, avec
  confirmation. Dupliquer et supprimer sont refusés pendant que le designer travaille.
- Versions : après chaque réponse du designer qui a changé `design.py`, l'état du cube (`design.py` + `sorties/`)
  est copié dans `projets/<id>/versions/v001/`, `v002/`… (libellé = le message de Mehdi, « Original » pour la
  première ; un cube d'avant les versions ou modifié à la main est gardé avant le message suivant). Dans le chat :
  liste des versions en haut à droite, lien « Version n » sous chaque réponse. Une ancienne version s'affiche avec un
  bandeau : « Revenir à cette version » (l'état actuel est gardé d'abord ; message « Retour à la version n » dans
  le fil, et le designer est prévenu en tête du message suivant), « Supprimer cette version » (confirmation ; pas la
  version actuelle). Aperçus servis par `page_apercu` avec des chemins absolus (une version est deux dossiers plus bas).
- Aperçu 3D : fond sombre par défaut (choix de Mehdi, 9 décembre), posé par `cube.js` : vaut aussi pour les
  aperçus rendus avant.

Génération de cubes à partir d'un thème : dessin des 6 faces en SVG, puis fichiers
de fabrication pour la Cricut (JPG d'impression + PNG de découpe), plus tard aperçu
3D et fiche produit. Rien ici n'est importé par l'outil (`app/`) : on peut le casser
sans gêner l'outil. Il y sera branché quand il sera au point.

- `gabarit.py` : géométrie de la feuille, mesurée sur le gabarit de Mehdi
  (`1-RUBIK'S CUBES/1-PI/V2/gabarit decoupe.png`, 5000 × 3338 px à 770,66 dpi).
  Le gabarit recalculé retombe sur l'original à 0,06 % des pixels près (bords des coins).
- `rendu.py` : feuille complète (fond de chaque face, dessin découpé aux carrés arrondis),
  coloris `noir`, `blanc`, `noir-et-blanc` (3 faces noires, 3 blanches, comme ses feuilles
  blackAndWhite), `noir-classique` (fond noir, trait de la couleur de la face, comme ses
  feuilles blackClassic), `classique` (blanc, bleu, orange, vert, jaune, rouge, trait noir) ;
  un dessin peut définir le sien (`PALETTES`, trait unique ou un trait par face).
- `apercu/cube.html` : aperçu 3D (three.js r149 dans `ressources/vendor/`, licence MIT), s'ouvre en double-clic.
  Cube de 57 mm, 27 petits cubes, autocollants affichés à 16,85 mm (marge noire comme sur ses cubes) ;
  palette classique de Mehdi, une face vue de face rend à peu près sa couleur ; glisser, molette, vues,
  rotation auto, fond clair/sombre, plastique noir ou blanc (`Cube.poserCorps`). Chaque autocollant est
  repéré (`Cube.autocollants[face][ligne][col]`) et porte son carré de la feuille.
- Chaque essai écrit aussi `sorties/<nom>/apercu.html` (double-clic) : le cube 3D avec le dessin
  posé sur les autocollants (boutons de coloris s'il y en a plusieurs). Faces : blanc dessus, jaune dessous,
  bleu devant, rouge à droite, vert derrière, orange à gauche (`rendu.FACES_CUBE`).
- `essais/` : un fichier par essai, `python atelier/essais/<nom>.py` avec le Python du venv.
- Sorties dans `atelier/sorties/<nom>/` (hors dépôt).

Composant en plus, installé à part pour ne pas toucher au venv de l'outil :
`python -m pip install --target "%LOCALAPPDATA%\mindly-expeditions\atelier-lib" resvg-py`
(`rendu.py` ajoute ce dossier au chemin).
