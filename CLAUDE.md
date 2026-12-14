# Outil de gestion de la boutique Etsy Mindly Lab

Fichier de passation écrit le 8 décembre 2026. Le projet a été construit jusqu'ici dans une conversation Claude en ligne, il continue maintenant dans Claude Code sur le PC. Ce fichier dit où on en est. À tenir à jour quand l'état change.

Mehdi vend des cubes « scientifiques » sur Etsy (boutique Mindly Lab, Lyon, micro-entreprise). Il signe « Patrice » auprès des acheteurs. L'outil lui évite d'aller sur Etsy : expéditions, messages, annulations, factures.

## Règles de Mehdi (à respecter sans exception)

- **Ne jamais rien supprimer** dans `2-ENTREPRISE` sans son accord explicite préalable. Ce qui est à retirer va dans un dossier `archives/`. Le dossier est dans une Dropbox : une suppression ici supprime aussi la sauvegarde.
- **Ne jamais ouvrir `config.toml` ni `tokens.json`** (dossier `~/.mindly-expeditions`, hors dépôt). Mehdi y place lui-même la clé et le secret Etsy. Ne jamais lui demander de les coller dans la conversation.
- **Ne jamais saisir de mot de passe ni de code.** Si une session expire, s'arrêter et le dire.
- **Ne jamais rien envoyer à sa place** : pas de clic sur « Envoyer » dans la fenêtre d'envoi du suivi, pas de message à un client (sauf celui joint à une annulation, voir « Choix arrêtés »), pas de création d'étiquette ni de paiement, pas de vraie proforma ni de vraie facture. Préparer, puis le laisser cliquer. Ne pas ouvrir la fenêtre d'envoi du suivi sur ses vraies commandes pour « vérifier ».
- **Ne pas recopier les coordonnées de vrais clients** dans le code, les tests, les maquettes ou les messages. Données fictives uniquement.
- Pas de service payant en plus (pas de MakeBox, pas de clé API Claude : l'IA passe par la commande `claude` de son abonnement). États-Unis hors périmètre : ces commandes sont annulées.
- **Commits** : les faire de soi-même à chaque étape qui fonctionne, sans demander. Auteur `medkar` (déjà réglé dans le dépôt).
- **Style de réponse** : français, direct, sans compliments. Répondre d'abord à la question posée. Ne pas implémenter quand il demande seulement un avis (« réponds juste »). Une objection seulement si elle change la conclusion. Dire franchement ce qui a été vérifié en réel et ce qui ne l'a pas été.

## Lancer, redémarrer, tester

- Lancement : `lancer.bat` (crée un venv dans `%LOCALAPPDATA%\mindly-expeditions\venv`, installe `requirements.txt`, lance `python -m app.main`). Interface : http://localhost:8764/
- Raccourci « Mindly Lab » (logo du cube, `app/static/mindly.ico`) dans le menu Démarrer, épinglé par Mehdi à la barre des tâches. Créé ou mis à jour par `python outils/raccourci.py` (met aussi à jour la copie épinglée). Il lance l'outil **sans terminal** (`pythonw.exe -X utf8 -B -m app.main`) : messages et erreurs dans `%LOCALAPPDATA%\mindly-expeditions\outil.log`. Arrêt : bouton rond avec l'icône d'arrêt, à droite de « Redémarrer l'outil » en bas du menu (`/arreter`, avec confirmation). `lancer.bat` reste possible (avec terminal, et installation des composants). Si l'outil tourne déjà (`main._deja_lance`), le lancement ouvre seulement l'onglet de l'outil. Au vrai démarrage : Chrome profil « Mindly Lab » (dossier `Profile 4`, `config.PROFIL_CHROME`, autre valeur possible : `[navigateur] profil = "..."` dans config.toml) avec l'outil, Etsy (commandes), Colissimo Pro et Delivengo (`app/navigateur.py`), et le Module ColiShip s'il n'est pas ouvert (`etiquettes.lancer_module_coliship`). Redémarrage depuis l'outil : rien de tout ça, et l'instance reste sans terminal si elle l'était.
- Après une modification du code ou d'un gabarit : ouvrir http://localhost:8764/redemarrer et attendre une dizaine de secondes.
- Tests : `python tests\test_gestion.py`, etc., avec le Python du venv, un fichier à la fois. Chaque test copie l'outil dans un dossier temporaire avec une fausse configuration et de fausses commandes : rien ne touche le vrai dossier, la vraie base ni Etsy. Ils ont été écrits et passés sous Linux, **jamais encore lancés sous Windows**. `test_gestion.py` a une course rare sur le tri des messages (relancer une fois avant de conclure). Depuis le 10 décembre, chaque test efface sa copie à la fin (`atexit`), ne copie plus `atelier/` et efface au démarrage les restes de plus d'une heure (base SQLite verrouillée par Windows à la sortie). Avant, les copies s'accumulaient dans `%TEMP%\mindly-test-*` : 647 dossiers, 24 Go, disque C: plein le 10 décembre (effacés avec l'accord de Mehdi).
- La base `mindly.db` est dans `~/.mindly-expeditions`. Les tables s'ajoutent toutes seules au démarrage (`Base.initialiser`, `Magasin.__init__`).

## Architecture

Python, FastAPI, Jinja2, SQLite, httpx. Formulaires lus avec `parse_qs` (pas de `python-multipart`).

| Fichier | Rôle |
|---|---|
| `app/main.py` | Page « Commandes à expédier » (`/commandes`), proformas, lots Coliship / Colissimo Pro / Delivengo, « Tout traiter », envoi du suivi sur Etsy, diagnostic, redémarrage |
| `app/gestion.py` | Tout le reste, branché par `gestion.installer(main)` : page « Aujourd'hui » (`/aujourdhui` ; l'accueil `/` mène à Commandes depuis le 9 décembre, ordre du menu inchangé), historique et recherche, annulation, messagerie, réponses types, factures pro |
| `app/facture_pro.py` | PDF des factures pro (fpdf2, police Inter et logo dans `app/static`), numérotation |
| `app/proforma.py` | Proformas de douane : remplit `modele_proforma.pdf`, numéros simples dans `99-FACTURES` |
| `app/etsy.py` | API Etsy v3 (OAuth, commandes, envoi du suivi, avis, fiches) |
| `app/produits.py`, `app/catalogue.py` | Page Produits : liste et fiche en panneau, modifications gardées dans l'outil puis publiées sur Etsy, création pas à pas |
| `app/analyse.py` | Découpage des adresses par l'IA (`claude -p`) |
| `app/etapes.py` | Étape de chaque commande (colonnes de la page Commandes), rappels, stock à sortir, ordre de préparation |
| `app/etiquettes.py` | Copie des étiquettes Coliship au vol, réimpression |
| `app/telechargements.py` | Numéros de colis lus sur les étiquettes PDF de Téléchargements |
| `app/fiche.py`, `vue.py`, `regles.py` | Fiche standard d'une commande, vue effective avec corrections, règles par pays et service |
| `app/coliship.py`, `lots.py`, `xlsx.py` | Fichiers d'import et consignes pour les sites de La Poste |
| `consignes-claude.md` | Mode d'emploi suivi par la fenêtre Claude qui pilote Chrome |

### Ce que l'API Etsy ne fait pas

Vérifié dans la spécification officielle (`https://www.etsy.com/openapi/generated/oas/3.0.0.json`) : aucune fonction pour la messagerie, ni pour annuler ou rembourser. Ces actions passent donc par une fenêtre Claude Code reliée à Chrome :

1. l'app écrit `exports/<genre>-<id>.json` (genres : `releve`, `reponse`, `annulation`) ;
2. elle lance `claude --chrome "<consigne en ASCII>"` dans une nouvelle console, dossier courant = dossier de l'outil ;
3. Claude suit `consignes-claude.md` et dépose son résultat dans `messages/a-importer/<genre>-<id>.json` ;
4. l'app l'importe au prochain affichage et le déplace dans `messages/a-importer/faits/`.

Claude est lancé en mode conversation : sa fenêtre resterait ouverte après le travail. Depuis le 9 décembre, l'outil la ferme 5 s après l'import du résultat (`fermer_fenetre` dans `gestion.py`, `taskkill /T`) pour les relèves (messages, e-mails) et les envois de réponse. Annulation et lots La Poste : laissées ouvertes (Claude peut poser une question). Depuis le 10 décembre, Claude laisse aussi l'onglet du site ouvert sur le panier à la fin d'un lot La Poste (avant, la règle générale lui faisait fermer son onglet) : Mehdi termine la commande dedans. Une fenêtre ouverte avant un redémarrage de l'outil n'est plus connue : à fermer à la main. Test : `tests	est_fenetres.py`.

Cette fenêtre Claude n'a accès qu'au dossier de l'outil. Une pièce jointe située ailleurs est copiée dans `exports/pieces/` avant l'envoi (`copie_piece` dans `gestion.py`).

`exports/`, `messages/`, `coliship/` et `archives/` contiennent des données de clients : ils sont dans `.gitignore`.

## État au 8 décembre 2026

### Fait et vérifié en réel par Mehdi

- Expéditions : étiquettes Coliship (dépôt dans le dossier surveillé par le Module Coliship, numéros de colis relus dans `coliship/suivi`), Colissimo Pro et Delivengo remplis par Claude jusqu'au panier, proformas.
- Envoi du suivi sur Etsy avec date d'envoi et message à l'acheteur, en français pour une commande française, en anglais sinon (`NOTE_FR`, `NOTE_EN` dans `main.py`).
- Historique complet (lu une seule fois, puis les 300 dernières commandes), recherche, avis, fiches produits en lecture seule.
- Relève de la messagerie par Claude, analyse par l'IA, tri « appelle une réponse » (premier message d'un client : toujours ; ensuite seulement s'il y a une question, une demande ou un problème).
- Factures pro : création (FP-2026-0001 existe), puis envoi au client par la messagerie Etsy avec le PDF en pièce jointe, pour une commande sans conversation préalable.
- Delivengo de bout en bout (11 décembre, Canada et Australie) : lot rempli par Claude jusqu'au paiement, étiquette enregistrée à la main, numéros `LL…FR` lus, étiquettes imprimées, suivi envoyé à Etsy avec le transporteur `la-poste-colissimo`, expédition confirmée par Etsy.

### Fait mais jamais essayé en réel

- Annulation d'une commande sur Etsy par Claude, validation comprise (depuis le 10 décembre). Mehdi a annulé lui-même la première commande américaine (4275025145) : jamais essayé en réel.
- Création d'un avoir (AV-AAAA-NNNN).
- « Tout traiter » qui écarte les commandes déjà traitées : vérifié seulement avec de fausses commandes.

### Étiquettes Coliship conservées et réimpression (fait le 8 décembre, pas encore vu en réel)

Le Module Coliship ne garde aucune étiquette : il écrit `%TEMP%\coliship-<n>.pdf`, l'imprime avec `PDFtoPrinter.exe`, puis l'efface ; il note ensuite le numéro de colis dans `%APPDATA%\Module ColiShip\store_644760\print.json` (code du module lu, fonction `printPDFOnWindows`). Dans ses réglages, « Office » veut dire impression PDF (et non thermique ZPL/DPL).

- `app/etiquettes.py` : tant que l'outil tourne, un fil copie chaque `coliship-*.pdf` avant son effacement, puis le range sous `etiquettes/coliship/<colis>.pdf` quand `print.json` change (CN23 éventuelle : `<colis>-document-2.pdf`). Copie non attribuable : `etiquettes/coliship/en-attente/`. Un sous-dossier par service dans `etiquettes/` (hors dépôt) : `coliship`, `colissimo-pro`, `delivengo`. Mesuré : fichiers de 0,2 s copiés 5 fois sur 5.
- Boutons « Voir l'étiquette » et « Réimprimer l'étiquette » dans la fiche et dans l'encadré des commandes déjà traitées. Réimpression avec le `PDFtoPrinter.exe` du module sur la VEVOR Y468BT (`config.IMPRIMANTE_ETIQUETTES`, autre nom possible dans `config.toml` : `[imprimantes] etiquettes = "..."`). Proformas : EPSON ET-8500.
- Les étiquettes imprimées avant, ou pendant que l'outil est fermé, ne sont pas récupérables (SSD avec TRIM) : site Coliship.
- Vérifié en réel le 11 décembre : copie rangée sous le bon numéro (CB616175363FR), réimpression qui marche (Mehdi).
- **Coliship hors UE avec le Module** (vu en réel le 14 décembre, 2 colis britanniques saisis par Claude, déclarations justes) : depuis l'installation du Module (7 décembre au soir), « Tout imprimer » sur le site ne télécharge plus de PDF `Colissimo_<date>.pdf`, il passe par le Module. Celui-ci sort l'étiquette sur la VEVOR et note la CN23 imprimée dans `print.json`, mais rien n'arrive sur aucune imprimante (compteurs Windows ; son imprimante CN23 se règle sur le site Coliship, réglage pas vu). L'outil a la copie (`<colis>-document-2.pdf`, 4 pages A4) : `a_imprimer()["douanes"]`, bouton « Imprimer n déclarations en douane » (3 exemplaires sur l'Epson), qui note la commande imprimée ; lien « Voir la déclaration en douane » dans la fiche. Si Mehdi règle un jour l'Epson pour la CN23 sur le site Coliship, elle sortirait deux fois.
- Corrigé le 9 décembre au soir : `module_coliship_ouvert` décodait la sortie de `tasklist` en UTF-8 (espace insécable 0xFF de la console) et plantait. L'outil croyait le module fermé et en relançait une copie à chaque vrai démarrage. Le reste orphelin de cette copie captait les demandes d'impression de Coliship sans rien imprimer : deux CSV importés sans erreur (commande 4273206279, 18 h 07), aucune étiquette sortie. Sortie lue en octets maintenant.

Tests sous Windows (8 décembre) : tous passent avec `PYTHONUTF8=1` (comme `lancer.bat`). `test_expeditions.py` a besoin d'`openpyxl`, absent du venv (outil de test seulement) : l'installer à part et le passer par `PYTHONPATH`.

### Numéros de colis lus sur les étiquettes téléchargées (fait le 8 décembre, pas encore vu en réel)

Rien ne relisait les numéros Colissimo Pro : il fallait les saisir. Les étiquettes arrivent dans Téléchargements : `Z0<n>.pdf` = Colissimo Pro (France, A4, numéro `8J…`), `Colissimo_<date>.pdf` = Coliship (10×15, CN23 en A4, numéro `CB…FR`, `CA…FR`, `6A…`). `MyDelivengo*.pdf` = Delivengo (numéro `LL…FR`) : vu en réel le 11 décembre, numéros repérés par l'outil. Delivengo ne télécharge pas l'étiquette tout seul (elle s'ouvre dans un onglet) : Mehdi l'enregistre dans Téléchargements.

- `telechargements.py`, appelé par `relever_suivi` (affichage de Commandes et du mode préparation) : lit les PDF de moins de 14 jours (une seule fois par fichier, cache en mémoire), un numéro par page, et le donne à la seule commande « préparée » sans numéro dont le nom et le code postal sont sur la page. Plusieurs candidates : rien n'est attribué, une ligne dans le journal. Copie de l'étiquette (avec sa CN23) dans `etiquettes/<service de la commande>/<numéro>.pdf`. Bouton « Lire les numéros de suivi » dans la colonne « Étiquette en cours » (`POST /suivis/lire`) pour relire tout de suite. Les fichiers de Téléchargements ne sont ni déplacés ni effacés.
- Essai à blanc sur les vraies étiquettes des 40 derniers jours (copie de la base) : 77 numéros sur 78 lus et retrouvés dans l'historique ; 73 reliés à la bonne commande par nom et code postal, aucun à une mauvaise, 4 non reconnus (mot du nom absent de l'étiquette, ou pas de code postal). Ces anciennes commandes n'avaient pas de nom découpé par l'IA : pour les commandes en cours, le nom découpé est celui imprimé sur l'étiquette.
- Tests : le prélude remplace `shutil.which` pour simuler `claude` ; pypdf s'en sert aussi (`jbig2dec`). pypdf doit donc être importé dans les fonctions, pas en tête de module.

### E-mails des acheteurs (fait le 8 décembre, pas encore vu en réel)

L'API Etsy ne donne pas `buyer_email` : la spécification dit « accès au cas par cas, soumis à approbation », et les 3 097 commandes en base l'ont vide. Choix de Mehdi : passer par Chrome.

- Après chaque lecture des commandes (`recuperer`), `relever_emails` (dans `gestion.py`) confie à Claude une action `emails` : il lit l'e-mail sur la page Etsy de chaque commande à expédier qui n'en a pas (hors ignorées et non traitées), une seule relève à la fois. Consigne : section « Relève des e-mails » de `consignes-claude.md`.
- Résultat stocké dans la colonne `email_etsy` (`-` = cherché, introuvable : pas de nouvelle recherche). `vue.effective` le prend quand Etsy ne donne rien. Une correction à la main reste prioritaire. Il passe ensuite dans Coliship, Delivengo et Colissimo Pro.
- Limite levée le 13 décembre : une commande dont la page Etsy n’est pas encore lue reste « À vérifier » (voir « Pays dans la fiche »).
- Bouton « Actualiser » (depuis le 8 décembre au soir) : relit les commandes, puis ouvre **une seule** fenêtre Claude qui relève la messagerie et, dans la même action `releve`, les e-mails manquants (champ `commandes` du fichier, résultat `conversations` + `emails`). Une fenêtre sans résultat au bout de 2 h ne bloque plus une nouvelle relève (`en_cours` dans `gestion.py`).
- Les messages relevés s'affichent dans la fiche de la commande quand la conversation est reliée à la commande (nom d'acheteur identique ; client à plusieurs commandes : seulement la plus récente).

### Onglet Messages des fiches (fait le 8 décembre au soir, proposition 1 des maquettes, pas encore vu en réel)

- Fiche élargie à 780 px, deux onglets : « Fiche » (inchangé, pour vérifier l'autocomplétion) et « Messages » avec le nombre de messages échangés (orange si le dernier vient du client, gris si 0). Bandeau « Dernier message du client, sans réponse » en haut de l'onglet Fiche. Gabarits `_onglets_fiche.html`, `_bandeau_message.html`, `_onglet_messages.html` (chargé par `GET /commande/{rid}/messages`), script `static/fiche-messages.js`. Même chose dans le panneau de Commandes et dans la surimpression des autres pages.
- Réponse sans quitter la fiche : Proposer, Traduire mon texte français, brouillon enregistré à la volée, « Envoyer · Claude le poste sur Etsy » (même action que la page Messages, en JSON : `json=1`). Sans conversation, une conversation `commande-<n>` est créée au premier enregistrement.
- Pièce jointe par bouton ou glisser-déposer : `POST /piece` la range dans `exports/pieces/`. 20 Mo au plus (limite d'Etsy), vérifié dans le navigateur, à la réception et à l'envoi.
- Toute conversation `essai-…` refuse l'envoi (la conversation d'essai sur une vraie commande a été retirée le 8 décembre).

### Refonte de la page Commandes (fait le 8 décembre 2026, à vérifier en réel par Mehdi)

Maquettes retenues : https://claude.ai/artifact/VAbjnzL6j2DhCEByRvFqBH. Quatre colonnes par étape (`etapes.py`) : à vérifier, à préparer, étiquette en cours, suivi à envoyer ; plus récentes en haut. Fiche en panneau latéral (`_panneau.html`, carte : `_carte.html`) enregistrée champ par champ par `POST /commande/{rid}/auto` : plus de bouton « Enregistrer » ni « Enregistrer le suivi ». Pas d'avertissement pour un téléphone absent (normal). Filtres par pays et service retirés. Mode préparation `/preparation` : d'abord ce qu'il faut sortir du stock (photos, quantité en pastille), puis un colis à la fois dans l'ordre d'impression des étiquettes (adresse en gros, 4 derniers chiffres de l'étiquette), « emballé » gardé dans le navigateur pour la journée. Ancien gabarit : `archives/avant-refonte-commandes-2026-12-08/accueil.html`.

### Parcours des colonnes et impressions (10 décembre, pas encore vu en réel)

Demande de Mehdi : une commande ne passe en « Suivi à envoyer » qu'une fois son étiquette imprimée **et** son numéro connu.

- Règles (`etapes.etape`) : expédiée → ignorée → colonne 4 si numéro et imprimée (`imprime` : `etiquette_imprimee_le`, plus `proforma_imprimee_le` si proforma) → colonne 2 si Coliship UE en attente (`attente_coliship`) → colonne 3 si préparée ou numéro → colonne 1 si alerte → colonne 2.
- Colonne 3 : bouton « Imprimer n étiquettes et m proformas » (`/impressions`, ancien bouton de la barre du haut) ; « Lire les numéros de suivi » grisé quand tous les numéros sont connus ; lien « Marquer comme imprimée » sur une carte (Delivengo, ou étiquette imprimée hors de l'outil, `POST /commande/{rid}/imprimee`).
- Coliship UE : passe directement de la colonne 2 à la 4. La carte reste en colonne 2 (« impression en cours… », sans case) jusqu'à ce que le Module note le numéro dans `print.json` : le capteur d'`etiquettes.py` ajoute alors le numéro à `etiquettes/coliship/imprimes-par-le-module.txt` (print.json ne garde que la dernière impression), puis `main.noter_coliship_imprimees` pose `etiquette_imprimee_le`. Une copie dans `etiquettes/coliship/` ne compte pas (les étiquettes téléchargées y sont rangées aussi). Un numéro saisi à la main va en colonne 3.
- Au bout d'une minute (`etapes.DELAI_COLISHIP`) : avertissement sur la carte (`main.cause_coliship` : fichier pas pris, pris sans étiquette, créée mais pas imprimée, imprimée sans numéro, Module fermé) et bouton en bas de la colonne 2 : `POST /coliship/diagnostic` ouvre une fenêtre Claude visible (`--allowedTools Bash PowerShell Read Write Glob Grep`, laissée ouverte). Claude diagnostique, relance le Module (et vide la file de la seule imprimante d'étiquettes), ne redépose aucun fichier, ne crée aucune étiquette, puis demande à Mehdi si les étiquettes sont sorties (section de `consignes-claude.md`). Résultat `imprime: true` : commandes notées imprimées, numéros retrouvés gardés, passage en colonne 4 (`gestion.importer_diagnostic`). Fausses commandes : jamais d'avertissement.
- Test : `tests\test_coliship_attente.py` (Claude simulé). Jamais essayé sur une vraie panne Coliship.

### Onglet « À annuler » (10 décembre)

- Commandes américaines (`etapes.a_annuler` : pays US et service `non_traite`) : étape `annuler`, hors des colonnes et des compteurs « À expédier » (menu, page Commandes, Aujourd'hui). Onglet « À annuler » entre « Expédiées » et « Annulées » (`/commandes/a-annuler`, `a_annuler.html`, fiche en surimpression) avec « Annuler la commande » (page d'annulation) ou « Annulation en cours par Claude ». Lien sur Aujourd'hui. Ni analyse d'adresse ni relève d'e-mail (c'était déjà le cas pour `non_traite`). Un service choisi à la main dans la fiche la remet dans le circuit normal. Page d'annulation d'une commande américaine : message habituel de Mehdi (`MESSAGE_ANNULATION_US` dans `gestion.py`, avec sa traduction) et motif « Le vendeur ne peut compléter la transaction » choisis d'avance. Claude valide l'annulation ; l'outil relit ensuite la commande sur Etsy (`verifier_annulation`, 2, 10, 30 et 90 s) et la retire dès qu'elle est annulée. Test : `tests\test_a_annuler.py`.
- Bouton « Tout annuler à la suite (n) » dans l'onglet (`POST /commandes/a-annuler/chaine`, `gestion.annuler_tout`) : **une seule fenêtre Claude** (action `annulations`, liste `commandes`) annule toutes les commandes américaines une par une, avec le message et le motif habituels (section « Annuler plusieurs commandes » de `consignes-claude.md`). Claude dépose un résultat après chaque commande (`annulations-<action>-<commande>.json`, champ `commande`) : l'outil la vérifie aussitôt sur Etsy (`resultat_annulation`, `importer_annulations`, commandes traitées notées dans `contenu.faites`). Le lot se termine au fichier final ou quand toutes ses commandes ont leur résultat ; la fenêtre est alors fermée (pas avant). Pour arrêter : fermer la fenêtre. Une commande déjà annulée par Claude, en attente de confirmation par Etsy, est sautée au lot suivant. Refusé si une annulation tourne déjà. Choix de Mehdi le 10 décembre : **rien ne part tout seul**, parce que la fenêtre de Claude prend le clavier ; il lance la chaîne quand il n'utilise pas l'ordinateur. Un interrupteur d'annulation automatique à la lecture d'Etsy a existé une heure, retiré à sa demande (`archives/interrupteur-annulation-auto-2026-12-10/`). Jamais essayé en réel.
- Toutes les pages en pleine largeur, texte agrandi au-delà de 1500 px de large (fin de `style.css`, demande de Mehdi le 10 décembre).

### Mentions pour la boîte sur planche d'autocollants (11 décembre, impression vérifiée en réel)

Demande de Mehdi : ne plus écrire à la main les mentions de douane sur la boîte, sans gâcher une feuille pour une petite étiquette.

- Planches Avery J8163 (2 colonnes × 7 lignes, 99,1 × 38,1 mm), laissées dans le bac arrière de l'Epson. File d'impression Windows « EPSON ET-8500 Planches » créée le 11 décembre (même pilote et même port que la « Copie 2 », source par défaut « Alimentation papier à l'arrière » ; `config.IMPRIMANTE_PLANCHES`, autre nom : `[imprimantes] planches`). Cases numérotées comme Mehdi : 1-2 sur la première ligne, 3-4 sur la deuxième… Marges (`etiquettes.PLANCHE` : haut 15,15 mm, gauche 4,65 mm, pas 101,6 × 38,1 mm) = gabarit Avery habituel, pas trouvé sur une source officielle : vérifiées par Mehdi le 11 décembre avec « Essai de planche » (cadres numérotés sur feuille blanche, contre la lumière) : léger décalage, sans risque au centre des étiquettes. Mehdi glisse la planche tête-bêche : la page est tournée de 180° à l'impression (`etiquettes.PLANCHE_RETOURNEE`).
- Quelle mention (`vue.mention`, `mentions_boite.toml`) : 1) le message qu'Etsy affiche sur la page de la commande (« Pensez à indiquer ces informations sur votre colis »), recopié mot pour mot par Claude pendant la relève des e-mails (champ `mention_colis`, colonne `mention_etsy` : `[]` = pas de message, NULL = pas encore lue), montant dans la devise du pays compris ; 2) sinon texte fixe pour l'Australie (« Etsy ARN 3000 0920 7152 – GST paid ») et la Nouvelle-Zélande (« Etsy IRD 122-669-181 – GST paid »), seulement si Etsy a collecté la taxe ; 3) Royaume-Uni et Singapour (`sur_la_commande`) : rien tant que Claude n'a pas lu la page. La relève des e-mails repasse sur une commande qui a déjà son e-mail si sa mention est à lire. L'ancien avertissement « Etsy a collecté une taxe, vérifie… » est retiré. Suisse et Norvège : numéros d'Etsy à transmettre électroniquement au transporteur, pas sur la boîte (pas fait).
- Royaume-Uni, libellés (14 décembre, demande de Mehdi) : Etsy n'affiche que « 370 6004 28 » et « 23,45 £GB ». L'autocollant porte « VAT paid », « Etsy VAT number: 370 6004 28 », « Price: £23.45 » (`modele` dans `mentions_boite.toml`, `vue._selon_modele`) ; `mention_etsy` garde le texte brut. Numéro ou montant non reconnu : texte d'Etsy tel quel. Première lecture réelle par Claude : 2 commandes, le 13 décembre.
- Impression : avec le bouton « Imprimer … et k mentions pour la boîte » de la colonne 3 (commandes traitées), sur des cases qui se suivent à partir de « prochaine case » (champ sous le bouton, réglage `planche_case` ; Mehdi le remet à 1 quand il charge une planche neuve). Planche pleine : ce qui tient part, message « Planche terminée », le reste au clic suivant. Bouton « Imprimer l'autocollant » dans la fiche. Une commande avec mention ne passe en « Suivi à envoyer » qu'une fois l'autocollant imprimé (`mention_imprimee_le`, aussi posé par « Marquer comme imprimée »). Nom du destinataire en petit sous la mention. Essai réel le 11 décembre sur la commande australienne 4276483133 (remise un moment à expédier, puis dans « Expédiées ») : autocollant imprimé depuis l'outil dans la bonne case, validé par Mehdi. Pas encore vu : la lecture de la mention par Claude sur une vraie commande britannique ou singapourienne. Test : `tests\test_mention.py`.

### Pages en direct (9 décembre, étapes 1 à 3 faites)

- Plus besoin de recharger : la page reste branchée sur `/evenements` (Server-Sent Events). L'outil envoie une signature (`main.signature()` : instance, compteur d'écritures `base.GENERATION`, `E.version`, analyse en cours) dès qu'elle change. La page redemande alors `/commandes?partiel=1` (ne consomme ni les bandeaux ni la liste « déjà traitées ») et remplace sur place les zones `data-vivant` (menu, compteur, barre d'impression, lots Chrome, bandeau d'analyse, colonnes, ignorées, journal) et les fiches. Cases cochées et `<details>` ouverts sont gardés.
- Fiche ouverte : le formulaire est remplacé, puis onglet (Fiche / Messages), défilement, champ actif avec son curseur et saisies pas encore enregistrées sont remis. Une fiche fermée est remplacée telle quelle. Écouteurs posés une seule fois sur le document.
- Compteur d'écritures : `base._Connexion` (fabrique des connexions SQLite) l'avance à chaque `with base._cx()` qui a modifié quelque chose. Tout ce qui écrit en base est donc vu, d'où que ça vienne.
- Ce qui vient de l'extérieur : le fil `_surveiller` (lancé par `main()`, pas dans les tests) relit chaque seconde les numéros de colis (`relever_suivi`, sous verrou) et le dépôt de la fenêtre Claude (`importer_depot`, sous verrou). Mesuré : un numéro Coliship déposé apparaît sur la page en 0,2 à 0,3 s.
- Après un redémarrage de l'outil, la signature change d'instance : la page se recharge en entier (nouveau code).
- Tests : `tests\test_vivant.py` (signature, page partielle, vrai serveur et flux). Essai Edge piloté par Playwright (hors dépôt) : saisie en cours, curseur, case cochée, onglet Messages et fenêtre d'envoi du suivi conservés pendant les mises à jour, aucune erreur JavaScript.
- Code commun : `static/vivant.js` (`Vivant.ecouter`, `charger`, `remplacerZones`), utilisé par `accueil.html` (Commandes, plus la gestion des fiches) et par `_cadre.html` (toutes les autres pages).
- Étape 2 : la page Aujourd'hui est « vivante » (`vivante=True` dans `aujourdhui`) : tout son corps (`#corps`) est remplacé depuis `/?partiel=1`. Les autres pages du cadre remplacent en direct le menu et ses compteurs (`/menu?entree=…`) et le bandeau « travail en cours » (`/etat/bandeau`) ; elles gardent pour l'instant leur ancien rechargement complet sur `/etat/gestion` quand un travail de fond avance. Fiche en surimpression ouverte sur l'onglet Fiche : rafraîchie en direct (lecture seule).
- Essai Edge : Aujourd'hui « suivis à envoyer » 1 → 2 en 0,27 s sans rechargement, surimpression gardée ouverte ; page Factures, compteur Commandes du menu 2 → 1 en 0,24 s.
- Étape 3 : Messages, Historique, Factures, Réponses types et Produits sont « vivantes » aussi (corps entier remplacé depuis `?partiel=1`). `Vivant.remplacerZones` garde, pour toute zone : saisies pas encore envoyées (champ repéré par action du formulaire + nom), champ actif et curseur, défilement interne, traductions affichées. La version partielle ne relance pas le tri des conversations (Messages), ne relit pas Etsy (Produits) et garde le résultat d'un essai affiché (Réponses, `etat["essai_affiche"]`). Annulation et formulaire de facture : menu et bandeau seulement. L'ancien rechargement complet sur `/etat/gestion` est retiré. Boutons « Traduire » : écouteur posé sur le document.
- Essai Chrome et Edge (Playwright, profil vierge, hors dépôt) : nouveau message affiché dans Messages en 0,2 s, réponse en cours de frappe, curseur et traduction ouverte gardés, aucune erreur JavaScript. Pas de page de suivi d'avancement pour ce chantier.

### Vérification sur Etsy après l'envoi du suivi (9 décembre, pas encore vue en réel)

- L'envoi du suivi passe directement par l'API Etsy (pas par Claude). Avant, la carte restait grisée dans « Suivi à envoyer » jusqu'au prochain « Actualiser ».
- Maintenant, après chaque envoi, un fil relit chaque commande sur Etsy (`main.verifier_expediees`, attentes `ATTENTES_VERIFICATION` : 2, 5, 10, 20, 40 s). Si Etsy la dit expédiée (`is_shipped` ou statut `completed`), elle passe à `a_expedier=0` : elle sort de la page et apparaît dans « Expédiées », avec une ligne dans le journal. Annulée ou remboursée chez Etsy : elle est retirée aussi. Encore ouverte à la dernière relecture : alerte rouge sur la carte (colonne `alerte_etsy`), le suivi redevient à envoyer (case à cocher). Une lecture d'Etsy qui échoue ne conclut rien. Même vérification au démarrage de l'outil (3, 10, 30 s).
- Pendant la vérification, la carte affiche « suivi envoyé, vérification sur Etsy… ». Fausses commandes : expédiées tout de suite, sans appel à Etsy. Test : `tests\test_verification_suivi.py`.

### Pays dans la fiche (9 décembre)

- Champ « Pays » (liste `regles.NOMS_PAYS`, nom et code ISO) à côté de « État » : correction `pays_iso` dans `corrections`. Le service et la case douane reprennent alors ceux du nouveau pays (`vue.regles_pays`), alertes du pays comprises ; un service choisi ensuite à la main reste. La fiche se recharge au changement de pays. Proforma (`proforma.nom_pays`) et fichier Delivengo (`lots._pays`) prennent le nom du pays corrigé au lieu de la dernière ligne de l'adresse Etsy. Coliship utilise le code ISO.
- En haut de l'adresse de la fiche : l'adresse formatée par Etsy (`adresse_brute`), pour la comparer aux champs remplis. Elle remplace l'encadré « Reçu de l'API Etsy » (champs bruts) et le repli du bas.
- Région masquée : Etsy envoie parfois une région (champ `state`, ex. un Land allemand) qu'il n'imprime pas dans son adresse formatée. L'IA ne la recopie plus (consigne), `analyse.retirer_region` la retire de « Complément » et « État » après l'analyse (pays à code d'État exceptés : CA, AU, US), et la fiche l'affiche sous l'adresse formatée (« Région envoyée par Etsy, absente de l'adresse formatée »).
- Une commande passe seule dans « À préparer » quand l'adresse est analysée par l'IA, sans aucune alerte (doute de l'IA, contrôles, message d'acheteur, pays à confirmer…) et sans champ obligatoire vide (`etapes.raisons`).
- Depuis le 13 décembre (Mehdi : une commande allemande était passée « À préparer » 1 min 25 avant que Claude lise son e-mail) : alerte `vue.PAGE_ETSY_A_LIRE` tant que la page Etsy de la commande n'est pas lue (e-mail jamais cherché, ou mention à lire pour le Royaume-Uni et Singapour), donc « À vérifier ». Même règle que la relève (`f["page_etsy_a_lire"]`, repris par `emails_manquants`). « C'est vérifié » la lève si la relève n'aboutit pas. Fausses commandes et commandes `non_traite` : pas d'alerte.
- Règle générale de Mehdi (13 décembre) : « À préparer » seulement quand tout ce qui s'imprime pour le colis est prêt. En plus : hors UE, valeur des articles, nombre de cubes et poids net (proforma et douane, `vue.bloquants` et `etapes._manques`) ; alerte `vue.MENTION_ABSENTE` quand Etsy a collecté la taxe d'un pays « sur la commande » mais que Claude n'y a lu aucune mention (levable).
- Code postal luxembourgeois (11 décembre, Mehdi) : 4 chiffres seuls (« 4140 »). Une commande avec « L-4140 » n'était pas passée chez La Poste. Consigne de l'IA précisée, préfixe retiré après l'analyse (`analyse.analyser`), et « L-… » signalé par le contrôle du format (`FORMATS_CP`).

### Journal (9 décembre)

- Retiré de la page Commandes : page à part `/journal` (`journal.html`, 300 dernières lignes, en direct, n° de commande cliquable vers la fiche en surimpression), lien dans le pied du menu. Le chemin des données locales y est affiché.

### Produits : gestion des fiches (9 décembre, phase 1 sans IA)

Choix de Mehdi : maquette B (liste + fiche en panneau à onglets) et création pas à pas. « Nouvelle fiche » : fiche classique (produit déjà là). La voie « nouveau produit avec l'IA » a été retirée le 9 décembre au soir (Mehdi : externalisée dans l'atelier cubes) ; la page renvoie vers l'atelier. Maquettes : artefact des 3 interfaces produits.

- Droits Etsy ajoutés (`etsy.DROITS`) : `listings_r listings_w listings_d`. **Mehdi doit se reconnecter** (`/connexion`) : sans cela Etsy répond 403 et la page Produits reste vide (bandeau qui le dit). `etsy.droits_manquants()`.
- `catalogue.py` : table `fiches` (copie brute Etsy `brut` + modifications locales `modifs`). Une modification égale à la valeur Etsy est retirée. Relire Etsy garde les modifications ; une annonce disparue d'Etsy est retirée sauf si elle a des modifications. Validation (`problemes`) : titre 140 caractères, 13 tags de 20 caractères, 20 photos, prix, quantité, etc.
- `produits.py` : `/produits` (filtres, recherche, fiche `?f=` en panneau, onglets Contenu, Prix et stock, Photos, Livraison ; onglet « IA · bientôt » grisé). Enregistrement champ par champ dans l'outil (`/produits/fiche/{id}/auto`), rien ne part sur Etsy avant « Publier sur Etsy ». Photos ajoutées (bouton ou glisser-déposer) rangées dans `exports/produits/<id>/`, ordre et vignette réglables. Mettre en vente / désactiver, annuler les modifications, supprimer (confirmation ; brouillon local : photos gardées dans `exports/produits`).
- Création : `/produits/nouvelle` (option : reprendre les réglages d'une fiche existante comme modèle), puis `/produits/creer/{id}` en étapes : photos, titre, description, prix et variantes, tags, livraison, vérification avec aperçu. Deux boutons : « Créer en brouillon sur Etsy » (gratuit) ou « Créer et mettre en vente » (0,20 $ de frais Etsy, une photo exigée).
- Publication (`catalogue.publier`) : brouillon créé (son n° est gardé tout de suite, une reprise après échec ne recrée pas l'annonce), champs (PATCH), photos (envoi, suppression, ordre par `image_ids`), inventaire (prix, quantités, variantes, PUT JSON), mise en vente éventuelle, puis relecture.
- Tests : `tests\test_produits.py` (faux Etsy). Essai Chrome piloté par Playwright (hors dépôt) : panneau sans rechargement, enregistrement, saisie gardée pendant une mise à jour en direct, photo ajoutée puis mise en vignette, prix et livraison, confirmation, création pas à pas.
- Vérifié en réel par Mehdi le 9 décembre : reconnexion avec les nouveaux droits (17 fiches lues), puis une modification de description, un tag ajouté, l'ordre des photos (nouvelle vignette), une nouvelle photo envoyée depuis l'outil, un prix ou un stock sur une fiche à variantes, publiés sur Etsy.
- **Pas encore vérifié sur le vrai Etsy** : matériaux, variantes personnalisées (propriétés 513/514) avec de nouvelles valeurs, exigences d'Etsy (profil de livraison, délai de préparation) à la création. Premier essai conseillé : une modification de titre sur une fiche, puis la création d'un brouillon.
- Nom et photo dans les commandes (9 décembre, essayé en réel par Mehdi, photo importée comprise) : onglet Photos de la fiche, tableau « Dans les commandes », une ligne par variante de l'annonce Etsy (colonnes Produit, Variation, Socle si la fiche a une variante de socle, Nom dans les commandes, Photo). Le nom est affiché **tel quel** partout (cartes, fiche de commande, mode préparation) : Mehdi y met lui-même le socle (« Code socle noir »). Pré-rempli avec le nom court de l'ancien module + socle. Slide « à sortir du stock » : nom court de l'ancien module sans socle quand il existe, sinon le nom saisi. Photo : bouton « Choisir une photo », fenêtre avec les photos Etsy de l'annonce et un import (JPG, PNG, WebP, 20 Mo). Sélection affichée dès le clic, enregistrement en arrière-plan. Table `photos_commandes` (nom, image_id ou fichier importé), copies locales dans `photos/fiches/` (hors dépôt, clé `f-<image_id>` ou `f-i-<horodatage>` servie par `/photo/`). Rien ne change sur Etsy. Article commandé relié à la variante par le texte de ses variations (`catalogue.combinaison_article`, casse et personnalisation ignorées). Sans réglage : nom et photo de l'ancien module « Photos des produits ». « Photo à choisir » dans la fiche de commande mène à `/produits/annonce/<listing_id>`. L'ancien module « Photos des produits » (page `/photos`, ses 24 photos et `photos.html`) est rangé dans `archives/photos-produits-2026-12-09/` depuis le 9 décembre, à la demande de Mehdi (toutes les fiches en ligne avaient leurs photos choisies). La table `photos.MODELES` reste pour les noms par défaut et la reconnaissance du modèle.
- Corrigé le 13 décembre (Mehdi : « Physique classique » affiché avec la photo du noir) : l'article était relié à la variante par ses valeurs seules, et le « Black / Noir » du socle valait aussi pour les autocollants. « Classique, socle noir » prenait la photo de « Noir, socle noir », et « Noir, socle blanc » aussi. Chaque valeur de la commande ne sert plus qu'une fois, pour la propriété du même nom (`catalogue.combinaison_article`, test `tests\test_combinaison.py`).
- Corrigé au passage : `fetch(form.action)` envoyait vers « [object RadioNodeList] » quand un bouton du formulaire s'appelle `action`. Touchait aussi l'onglet Messages des fiches (`fiche-messages.js` : Proposer, Traduire, brouillon, Envoyer). Utiliser `getAttribute("action")`.

### Mode préparation (9 décembre)

- Une slide à la fois (`.ecran[hidden]`), à la taille de la fenêtre, contenu centré ; pastilles du bas = slide affichée seulement (plus de suivi « emballé »). Cases « sorti » : aide-mémoire, rien ne les lit.
- Slide du stock : regroupée par modèle et variation, **sans le socle** (Mehdi sort les cubes, il ajoute le socle en emballant). Slides de colis : une photo par article, donc par socle, avec sa quantité. Quantité supérieure à 1 en rouge vif sur les commandes (cartes, fiches, slides de colis), pas sur la slide du stock.

### Fausses commandes d'essai (8 décembre au soir)

- `outils\fausses_commandes.py creer` / `retirer` (Python du venv) : 7 commandes fictives « ESSAI … » (n° 900000001 à 900000007) réparties dans les 4 colonnes, plus une fausse conversation sur 900000003. Créées dans la vraie base le 8 décembre pour ses essais, retirées le soir même (le script et les garde-fous restent).
- Garde-fous (`base.fausse`) : « Actualiser » ne les retire pas ; « Tout traiter » les passe à « Étiquette en cours » sans fichier ni fenêtre Claude ; l'envoi du suivi les passe en expédiées sans appel à Etsy ; facture pro, annulation, message et relève d'e-mail refusés. Test : `tests\test_fausses.py`.
- `outils\fausses_commandes.py douane` : 3 commandes hors UE avec douane, en plus des autres : 900000011 Colissimo Pro vers le Royaume-Uni (service corrigé à la main), 900000012 Delivengo vers le Canada, 900000013 Coliship vers le Royaume-Uni. Leur proforma est une proforma « ESSAI » sans numéro, rangée dans `exports/essais/` (jamais dans `99-FACTURES`). « Tout traiter » leur donne un numéro de colis fictif (`essai_suivi` dans la fiche) dont l'étiquette est la copie d'une ancienne étiquette de Téléchargements (`Z0…` 1re page, `MyDelivengo…`, `Colissimo_…` à 5 pages avec ses 4 CN23), pour essayer le bouton « Imprimer ». `retirer` range ces copies et proformas dans `archives/fausses-commandes/` (rien n'est effacé).

### Réponses types : prompt et prompt négatif (8 décembre au soir)

- Chaque type a un **prompt** (consigne en français que l'IA suit pour rédiger, colonne `texte_fr`) et un **prompt négatif** (ce que la réponse ne doit pas contenir ni faire, colonne `a_eviter`). En haut de la page, un prompt et un prompt négatif communs à toutes les réponses, réponses libres comprises (`reglages` : `messages_prompt`, `messages_a_eviter`). Les prompts négatifs priment sur tout le reste (`CONSIGNE_MESSAGE`).
- Le choix « traduire tel quel / adapter » a disparu : les anciens textes modèles ont été convertis une fois en prompts équivalents (« Reprends ce texte mot pour mot… » ou « Inspire-toi de ce texte… »).

### Impressions depuis l'outil (8 décembre au soir)

- Étiquettes sur la VEVOR en 10 × 15 (`etiquettes.en_10x15`, `imprimer_etiquette`) : Colissimo Pro = page A4 à l'italienne dont seul le cadre de l'étiquette est gardé (`CADRE_COLISSIMO_PRO_MM`, x 19,75–120,15 mm, y 31,75–152,15 mm depuis le haut gauche, mesuré sur les 20 étiquettes de Téléchargements, toujours au même endroit), à la largeur du papier ; Delivengo (`MyDelivengo*.pdf`, 146 × 97 mm tournée de 90°) redressée et centrée ; Coliship inchangée. Proformas sur l'Epson (`config.IMPRIMANTE_DOCUMENTS` = « EPSON ET-8500 Series (Copie 2) », celle qui a le pilote Epson ; autre nom possible : `[imprimantes] documents`).
- Bouton « Imprimer n étiquettes et m proformas » (en bas de la colonne 3 depuis le 10 décembre, `POST /impressions`) : étiquettes Colissimo Pro / Delivengo conservées et proformas pas encore imprimées (colonnes `etiquette_imprimee_le`, `proforma_imprimee_le`). Boutons par fiche : « Imprimer l'étiquette (10 × 15) » (tous services) et « Imprimer la proforma ». Les étiquettes Coliship UE restent imprimées par le Module Coliship. Coliship hors UE (fichier `Colissimo_<date>.pdf` téléchargé du site : étiquette 10 × 15 puis 4 exemplaires de la CN23 en A4) : l'étiquette part sur la VEVOR et les pages A4 en portrait (`etiquettes.pages_documents`) partent telles quelles sur l'Epson, aussi bien par le bouton « Imprimer » que par celui de la fiche. Exemplaires imprimés (choix de Mehdi, `EXEMPLAIRES_DOUANE`, `EXEMPLAIRES_PROFORMA` dans `etiquettes.py`) : 3 CN23 sur les 4 du fichier, 2 feuillets de proforma sur 3 ; les fichiers restent complets.
- Essai réel le 8 décembre : une ancienne étiquette Colissimo Pro et une Delivengo sur la VEVOR, une proforma « APERÇU » sur l'Epson, envoyées sans erreur. Résultat papier à confirmer par Mehdi.

### Atelier cubes (9 décembre, en cours, à part de l'outil)

- Idée de Mehdi : un thème tapé → dessin des 6 faces → aperçu sur un cube 3D → s'il valide, fichiers Cricut (JPG d'impression + PNG de découpe, même format que ses fichiers) et fiche produit. Pas de Gemini : les faces sont dessinées en SVG par Claude (texte exact, coloris calculés). Pas limité aux cubes scientifiques, polices libres.
- Développé dans `atelier/` (voir `atelier/README.md`), jamais importé par `app/` tant que ce n'est pas au point : Mehdi utilise l'outil pendant ce temps.
- Fait : gabarit mesuré, rendu, essai `molecules` (son modèle des groupes fonctionnels redessiné), aperçu 3D du cube (`atelier/apercu/cube.html`) ; chaque essai donne `atelier/sorties/<nom>/apercu.html`, le cube avec son dessin, coloris au choix.

- Chat de l'atelier (9 décembre) : `atelier/lancer-atelier.bat` → http://127.0.0.1:8770/ ; le designer est `claude -p` (abonnement, sans fenêtre, `--resume` pour les allers-retours), consignes `atelier/consignes-designer.md` + pré-prompt `atelier/PREPROMPT.md` (règles de Mehdi en partie 11). Essai « musique » : thème surprise fait à la main.
- Choix de Mehdi le 9 décembre au soir : textes du cube **en anglais par défaut** (autre langue seulement s'il la précise) ; **un seul coloris par cube**, celui qui va le mieux au dessin, plus de variantes « noir et classique » ; le designer est libre des couleurs, avec ce repère : les cubes d'une seule couleur et le noir et blanc sont ce qui se vend le mieux à ce jour (meilleure vente : le cube code, loin devant la physique en noir, puis pi et chimie organique ; Minecraft presque rien, globe faible) ; Mehdi a aussi des **cubes blancs** : le dessin dit sur quel plastique il va (`CUBE = "noir"` ou `"blanc"` dans `design.py`) et l'aperçu a une bascule « Cube noir / Cube blanc ».
- Pré-prompt v4 branché le 9 décembre au soir (`atelier/PREPROMPT.md`, ancien `REGLES.md`). Mehdi : ses modèles servaient à montrer la fabrication, pas un style ; le succès du noir et blanc est un biais du survivant ; un cube est une déco de bureau qui doit avoir du sens et **se résoudre par la connaissance** (cube Code : on reconstitue le code en connaissant les syntaxes) ; cohérence libre (face par face, par 2 ou 3 faces, cube entier) ; pré-prompt pas restrictif. Essais Guitare : Fable « bien bien meilleur » (manche qui fait le tour du cube, 16 min) qu'Opus (6 min). Les essais précédents (v1 à v3) jugés moches par Mehdi : trop simplistes, pas assez graphiques.
- Modèle au choix dans la page (`atelier/modeles.txt`, Fable par défaut, « Autre… »), fichiers de référence joignables, faces en grand pour la relecture. Corrigé au passage : après un deuxième message, la page ne voyait ni la réponse ni la fin (liste d'événements remise à zéro côté serveur).
- Les 10 cubes d'essai du pré-prompt (`projets/*essai*`) ont été copiés du banc d'essai (hors dépôt) avec leur session Claude.
- Bouton « Atelier cubes » dans le menu de l'outil (sous Produits, choix de Mehdi : pas d'intégration dans l'app) : `GET /atelier` (`app/atelier.py`) démarre l'atelier s'il ne répond pas sur 8770 (processus à part, sans fenêtre, journal `%LOCALAPPDATA%\mindly-expeditions\atelier.log`), puis l'ouvre dans un nouvel onglet. L'atelier continue de tourner si l'outil redémarre ou s'arrête. Essayé le 9 décembre : démarrage en 3 s depuis l'outil.
- Gestion des cubes (9 décembre au soir) : page « Tous les cubes » de l'atelier (`/cubes`) avec un aperçu 3D de chaque cube, recherche, renommer, dupliquer (avec la mémoire du designer), supprimer (corbeille `projets/_corbeille/`, restaurable ; suppression définitive seulement depuis la corbeille, confirmée par Mehdi). Aperçu 3D sur fond sombre par défaut. La création « nouveau produit avec l'IA » est retirée de Produits : elle passe par l'atelier.
- Choix de Mehdi (9 décembre au soir) : aucun cube existant ne sert de modèle au designer (l'essai `essais/molecules.py`, jugé « pourri », n'est plus donné en exemple ; consigne de ne lire ni les autres projets, ni `essais/`, ni `sorties/`). Seuls la géométrie (`gabarit.py`) et le gabarit de découpe restent.
- Versions des cubes (9 décembre au soir, demande de Mehdi) : chaque modification du designer garde une version (`projets/<id>/versions/`), on peut revoir une version, y revenir (l'original compris) et supprimer les versions. Essayé sur une copie avec Haiku : versions créées, retour, suppression, designer prévenu du retour.
- Piste évoquée par Mehdi : imprimante UV (xTool O1 Omni, fluo possible sur la version à deux têtes) pour imprimer directement sur les cubes, gabarits imprimés en 3D, encre jusqu'à 2 € par cube acceptable. Il faudrait alors sortir 6 images de faces au lieu de la feuille d'autocollants.

### À faire ensuite, évoqué par Mehdi

- Produits phase 2 : assistance IA dans l'onglet « IA » de la fiche (toujours grisé). À concevoir avec Mehdi. La création d'un produit par l'IA passe par l'atelier.
- Définir avec lui les cas de réponses types (trois de départ : papier cadeau, où est mon colis, remerciement).
- À archiver par Mehdi : la conversation d'essai « ESSAI fictif (à archiver) » dans Messages.

## Choix arrêtés avec Mehdi

- **Annulation** : depuis le 10 décembre (choix de Mehdi), Claude remplit la page d'annulation d'Etsy **et valide** (« Annuler la commande »), avec le message relu par Mehdi dans l'outil, pour toutes les annulations. Avant, le dernier clic était le sien.
- **Messages** : rien ne part sans son clic sur « Envoyer » dans la page Messages. Un bouton qui « prépare » ne doit jamais envoyer.
- **Factures pro** : modèle à bandeau noir (logo à gauche, « FACTURE » ou « INVOICE » au centre, numéro et date à droite), un seul bloc client, pas d'adresse de livraison, pied de page avec « Mindly Lab », le nom légal suivi de « EI » sur la ligne suivante, SIRET, adresse, et une section « Contact ». Pas de coordonnées bancaires. Français pour un client français, anglais sinon. Mention « TVA non applicable, art. 293 B du CGI » toujours présente.
- **Numérotation** : `FP-AAAA-NNNN`, continue, attribuée à la création seulement, fichiers dans `99-FACTURES\FACTURES_PROS`. Une facture créée ne se modifie pas, elle s'annule par un avoir. La série des proformas de douane reste à part.
- **« Préparer le message au client »** (facture) : ouvre la conversation dans Messages avec le texte (`MESSAGES_FACTURE`) et le PDF en pièce jointe.
- **Relève des messages** : à la demande, pas en tâche de fond : bouton « Relever les messages » de la page Messages, ou « Actualiser » (choix de Mehdi le 8 décembre).

## Documents

- Spécification détaillée et historique des décisions : https://claude.ai/artifact/Gny3pnwpCaaNvRcUnfrfu4
- Maquettes de l'interface et des factures : https://claude.ai/artifact/2PEMWtYi6PPo3L1KUXNEzT
- État du code avant la refonte du 8 décembre : `archives/avant-refonte-2026-12-08/` (non versionné).
