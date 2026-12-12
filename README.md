# ClashPilot

Planificateur local d'améliorations pour Clash of Clans : un backend FastAPI (Python 3.13,
OR-Tools) qui sert aussi l'application React construite, le tout dans un seul processus. Le plan
tient compte de vos constructeurs et de vos horaires de jeu (pas de vos ressources, que vous
réunissez vous-même), et chaque résultat dit d'où vient la donnée (confirmée, estimée ou inconnue).

Projet non officiel, sans lien avec Supercell.

## Prérequis

- Node.js 22.14 (version vérifiée ; la migration vers Node 24 est un travail séparé, non fait)
- Python 3.13 (sous Windows : le lanceur `py -3.13`)

## Installation

```
npm run setup
```

Crée `backend/.venv`, installe les dépendances épinglées du backend et du frontend.
La commande peut être relancée sans risque : elle ne réinstalle rien si rien n'a changé.

## Démarrage

```
npm start      # construit le frontend puis sert l'API et l'application sur http://127.0.0.1:8000
npm run dev    # backend avec rechargement + serveur Vite (proxy /api vers le backend)
```

Ouvrez ensuite `http://127.0.0.1:8000`. Les données (base SQLite) sont rangées dans le dossier
`data/` ; le dossier peut être changé avec `CLASHPILOT_DATA_DIR`.

## Construire le pack de données

Aucune donnée de jeu réelle n'est livrée avec le dépôt. Le pack (noms, durées, coûts des
améliorations) se construit hors ligne, à partir d'une copie locale du jeu de données de la
communauté `clash-of-clans-data` (dossier `data/` du jeu de données) :

```
backend/.venv/Scripts/python -m clashpilot.gamedata.builder \
  --input chemin/vers/clash-of-clans-data/data \
  --output pack.json \
  --pack-id mon-pack --game-version 2026-11 \
  --as-of 2026-11-01 --retrieved-at 2026-11-11
```

(sous Linux ou macOS : `backend/.venv/bin/python`). L'outil ne touche pas au réseau. La base des
ouvriers est incluse : le pack contient le village principal (dossier `home`) et, quand il est
présent, le dossier `builder`, avec l'or et l'élixir des ouvriers. Un niveau illisible (par exemple
payable « en or ou en élixir » des ouvriers) n'est jamais deviné : il est écarté du pack et signalé.
Importez ensuite `pack.json` dans la page **Importer**, section « Données de jeu », puis activez-le.
Un pack ne doit pas dépasser 5 Mo.

## Importer un village

1. Dans le jeu, copiez l'export de votre village (JSON).
2. Page **Importer** : collez l'export et validez. Un export plus récent remplace le précédent et
   la page « Changements » montre ce qui a bougé. Si un boost était actif lors de l'export, **Que
   faire maintenant ?** vous le signale (et une potion d'ouvrier décrite par le pack de données
   avance les travaux d'ouvrier en cours) : réimportez votre village une fois le boost terminé.
3. Complétez la **Saisie manuelle** (nombre de constructeurs, objets magiques, événements du jeu ;
   le plan ne lit aucune ressource) : ce que l'export ne contient pas reste « inconnu » tant que vous ne le saisissez
   pas, jamais compté comme zéro.
   Si vous avez le **Pass or**, cochez « J'ai le Pass or » dans cette saisie : indiquez la réduction
   de durée des ouvriers et celle du laboratoire (en %, de 0 à 99) et la fin du Pass or, au format
   `AAAA-MM-JJTHH:MM` dans le fuseau de vos horaires. Le plan réduit alors, dans les deux villages,
   la durée des améliorations d'ouvriers et des recherches du laboratoire lancées avant cette date ;
   le Pass or ne réduit que des durées. Enregistrez d'abord vos horaires dans **Réglages** : la date
   de fin se lit dans leur fuseau.
4. Renseignez vos horaires dans **Réglages**, puis calculez votre plan dans **Que faire
   maintenant ?**.

## Base des ouvriers

La base des ouvriers se planifie à part du village principal : ses ouvriers et son labo des étoiles
ne sont pas partagés.

1. **Reconstruisez le pack de données** avec la commande ci-dessus, à partir d'un jeu de données qui
   contient le dossier `builder`, puis importez-le, activez-le et réimportez votre export. Un pack
   sans objet de la base des ouvriers donne un plan vide pour elle.
2. Page **Importer**, section « Saisie manuelle » : saisissez le nombre d'« Ouvriers de la base ».
   L'or des ouvriers et l'élixir des ouvriers ne se saisissent pas : le plan ne lit aucune
   ressource. Sans nombre d'ouvriers saisi, il est estimé d'après les améliorations de bâtiments
   en cours dans l'export, au moins 1, et marqué « Estimé ». Chaque événement du jeu saisi porte son
   village.
3. En haut de l'application, dans **Village affiché**, choisissez « Village principal » ou « Base
   des ouvriers ». Le choix est mémorisé dans ce navigateur. Le tableau de bord, Que faire
   maintenant ?, le calendrier, les constructeurs, l'historique, la page Stratégie (avec la liste
   des troupes pour la composition) et la page `/hdv` portent alors sur ce village : calculez un plan
   pour chacun.

Limites :

- les pages Scénarios et Objets magiques sont disponibles pour le village principal
  seulement ;
- les rappels et l'export vers l'agenda (`.ics`) suivent le plan du village principal ;
- sur le tableau de bord, le nombre de constructeurs reste celui du village principal ; les listes des éléments et des améliorations en cours couvrent les deux villages ;
- l'accélération de la Tour de l'horloge et l'effet des aides ne sont pas modélisés ;
- le Contrôle de B.O.B n'est pas relié au village principal : une fois l'ouvrier qu'il lui apporte
  débloqué, comptez-le vous-même dans « Nombre de constructeurs » ;
- les niveaux payables « en or ou en élixir » des ouvriers sont écartés du pack et signalés.

## Ce que ClashPilot ne gère plus : les ressources

Le plan ne suit pas vos ressources : c'est à vous de réunir ce qu'il faut pour chaque amélioration.

- Le plan ne retarde plus une amélioration faute de ressources : il ne demande ni stock ni revenu.
- Les remparts, qui n'ont pas de durée, sortent du plan et ne sont plus recommandés.
- Il n'y a plus de prévision de stock ni de « à farmer avant », et plus de page Ressources.
- Les runes sortent du conseiller d'objets magiques, comme le coût des assistants.
- Les événements et le Pass or ne portent que des durées : aucune réduction de coût.
- Le coût d'un niveau reste lisible dans la fiche d'un niveau (Données de jeu), et « Que faire maintenant ? » n'affiche aucun coût.

## Prérequis de stockage

Le plan ne suit pas vos ressources, mais il connaît la capacité de vos stockages. Quand le coût d'un
niveau (lu dans le pack de données, corrections de niveau comprises) dépasse la capacité de stockage
actuelle, ce niveau reçoit pour prérequis une ou plusieurs améliorations de stockage : le plan les
place avant lui, en choisissant d'abord celle qui augmente le plus la capacité, puis la plus courte,
parmi les stockages que vous possédez. **Que faire maintenant ?** l'explique : « Demande d'abord …
son coût dépasse la capacité de stockage actuelle. ». Si aucune amélioration de stockage ne suffit,
le niveau est écarté du plan avec la raison `exceeds_storage`.

## Préférences enregistrées

Les choix de la page **Stratégie** (stratégie, composition, options de l'Hôtel de Ville) sont
enregistrés comme préférences du village affiché, sur le serveur : le bouton de calcul de la page
Stratégie les enregistre avant de calculer. Chaque nouveau plan les reprend ensuite, y compris
celui du bouton « Calculer mon plan » de Que faire maintenant ?. Sans préférence enregistrée, tout
se calcule comme avant.

## Mise à jour de la base et copie de sauvegarde

Une mise à jour qui supprime des données de l'ancienne gestion des ressources (historique des
stocks saisis, revenus) copie d'abord la base : au premier démarrage sur une base
déjà utilisée, le fichier `clashpilot.before-0012_drop_resources.db` (modèle
`clashpilot.before-0012_*.db`) apparaît dans le dossier de données (`data/`, ou
`CLASHPILOT_DATA_DIR`). La copie n'est faite qu'une fois et n'est jamais écrasée.

Pour restaurer la base à la main : arrêtez ClashPilot, puis dans le dossier de données copiez
`clashpilot.before-0012_drop_resources.db` en `clashpilot.db` (remplacez le fichier, et supprimez
les fichiers `clashpilot.db-wal` et `clashpilot.db-shm` s'ils existent). Relancez ensuite une
version de ClashPilot d'avant cette mise à jour : la version actuelle migrerait de nouveau la base
restaurée.

## Date d'Hôtel de Ville et chemin critique

**La date au plus tôt.** Le tableau de bord estime quand le prochain Hôtel de Ville peut être fini.
Il distingue la date « au plus tôt », où l'Hôtel de Ville avance en parallèle des autres
améliorations, de la date obtenue s'il attend que tout le niveau actuel soit terminé. La date est
fixée soit par la plus longue chaîne d'améliorations dépendantes, soit par le travail restant d'une
file (ouvriers, laboratoire, forge, maison des animaux). Vos horaires de jeu sont pris en compte :
une amélioration ne se lance pas pendant que vous dormez.

**La marge.** La marge d'une amélioration est le retard qu'elle peut prendre sans repousser la date.
Une amélioration est « critique » quand sa marge ne dépasse pas cinq minutes, ou quand sa file ne
doit jamais s'arrêter. La page **Que faire maintenant ?** signale les actions critiques, la marge des
autres et les chaînes ou les files critiques à l'arrêt.

**L'option `critical_path`.** La case « Viser la date d'HDV au plus tôt » de la page **Stratégie**
envoie l'option `critical_path` avec le calcul du plan : les améliorations passent avant les autres
d'autant plus que leur marge est faible. L'option est désactivée par défaut et ne change que les
priorités du plan. La case « L'Hôtel de Ville n'attend pas le laboratoire » retire les recherches de
ce que l'Hôtel de Ville attend.

**La page « Quand lancer l'Hôtel de Ville ? » (`/hdv`).** Elle compare le lancement après tout le
reste, le lancement dès qu'un ouvrier resterait inactif et, quand une réduction de durée se termine
entre-temps, le lancement juste avant sa fin. Chaque option montre le lancement et la fin, le temps
d'inactivité des ouvriers, ce qui reste non fini à l'arrivée et le niveau des héros. La page ne
recommande aucune option, et rien n'est enregistré.

**Les limites.**

- La date d'une chaîne est calculée sans la capacité des files ni les ressources (que vous réunissez
  vous-même) : elle suppose un ouvrier libre à chaque étape. La capacité n'intervient que dans la
  borne de travail de chaque file : la date réelle peut être plus tardive.
- La marge est calculée sans les horaires de jeu.
- Toutes ces dates sont des estimations, qui changent avec votre export, votre saisie manuelle et
  vos horaires. La comparaison de la page `/hdv` repose sur des plans simulés, établis sur le dernier
  plan calculé.

## Modes de connexion et règle « aucun ouvrier inactif »

Les Réglages (section « Connexions ») et le formulaire de scénario proposent quatre modes :
« Interdire les fins pendant le sommeil », « Tolérer une inactivité limitée », « Priorité à la
progression » et « Minimiser les connexions ».

Seul le mode strict (« Interdire les fins pendant le sommeil ») garantit la règle « aucun ouvrier
inactif » : quand une amélioration prête peut être lancée tout de suite et finir éveillé, le plan la
lance. La garantie tolère 15 minutes d'attente évitable (par exemple pour rejoindre une connexion
déjà prévue).

Dans les trois autres modes (« Tolérer une inactivité limitée », « Priorité à la progression » et
« Minimiser les connexions »), un ouvrier peut attendre quand le plan simulé y gagne, par exemple pour
regrouper des connexions.

La garantie porte sur un lancement possible tout de suite, pas sur toute inactivité : même en mode
strict, un ouvrier peut attendre un prérequis ou la fin du sommeil.

## Accès depuis le réseau local (`CLASHPILOT_HOST`)

Par défaut le serveur n'écoute que `127.0.0.1` : seul cet ordinateur y accède. Pour l'ouvrir depuis
un téléphone du même réseau, lancez-le avec `CLASHPILOT_HOST=0.0.0.0` (le port se règle avec
`CLASHPILOT_PORT`).

Le serveur ne répond qu'aux noms `127.0.0.1` et `localhost` (et à `CLASHPILOT_HOST` s'il est
explicite). Pour l'atteindre sous un autre nom, par exemple via Tailscale Serve ou l'adresse IP de
l'ordinateur, listez ces noms dans `CLASHPILOT_ALLOWED_HOSTS`, séparés par des virgules (la liste
remplace alors les valeurs par défaut) : `CLASHPILOT_ALLOWED_HOSTS=192.168.1.20,localhost`. Avec
`CLASHPILOT_HOST=0.0.0.0` et sans liste, tous les noms sont acceptés. Dans tous les cas, une
écriture envoyée par la page d'un autre site est refusée.

**Attention, avertissement de sécurité : ClashPilot n'a aucune authentification.** Avec
`CLASHPILOT_HOST=0.0.0.0`, toute personne qui atteint le port lit et modifie vos données. Ne
l'utilisez que sur un réseau de confiance, jamais derrière une redirection de port vers Internet.

L'installation de l'application sur un téléphone (PWA) et le service worker exigent un contexte
sécurisé : `localhost` sur l'ordinateur, HTTPS sur le téléphone (par exemple Tailscale Serve ou un
certificat local). Sur `http://192.168.x.x`, l'application reste une simple page web.

## Rappels et agenda

Les rappels de fin d'amélioration (page **Réglages**, section Notifications) ne fonctionnent que
lorsque l'application est ouverte : il n'y a pas de notification en arrière-plan. Pour être prévenu
application fermée, exportez le plan vers l'agenda du téléphone (`Exporter vers mon agenda (.ics)`) :
chaque fin d'amélioration devient un événement avec une alarme.

## Limites de l'API officielle

La synchronisation avec l'API officielle de Clash of Clans est facultative et limitée :

- elle ne lit que les niveaux des troupes, des héros, des sorts et de l'équipement ; les bâtiments
  et les améliorations en cours viennent de l'export, le nombre de constructeurs de la saisie manuelle ;
- elle exige un jeton, lu uniquement dans la variable d'environnement `CLASHPILOT_COC_TOKEN` (il
  n'est jamais saisi dans l'interface ni enregistré) ; l'API officielle limite aussi le jeton à
  certaines adresses IP ;
- une valeur lue par l'API s'affiche avec sa source, sans toucher à l'export ; en cas de désaccord
  avec l'export, la page signale un conflit.

## Détection automatique des guerres

Pendant une guerre de clans ou une ligue de guerre de clans, les héros doivent rester disponibles
pour attaquer : le plan du village principal n'en améliore aucun entre le début de la préparation
et la fin de la guerre. Les dates viennent de l'API officielle, il n'y a rien à calculer.

1. Créez une clé sur le site développeur de Clash of Clans, <https://developer.clashofclans.com>
   (compte gratuit, menu « My Account », « Create New Key »). Indiquez comme adresse IP autorisée
   l'adresse IP publique de votre box internet, celle de la connexion du PC qui lance ClashPilot.
2. Placez la clé dans la variable d'environnement `CLASHPILOT_COC_TOKEN` avant `npm start`, par
   exemple sous PowerShell :

   ```
   $env:CLASHPILOT_COC_TOKEN = "votre-clé"
   npm start
   ```

   La clé n'est jamais saisie dans l'interface ni enregistrée.
3. Dans **Réglages**, section **Guerres**, cochez « Détecter automatiquement mes guerres et ma
   ligue (API officielle) ». À chaque calcul du plan, la guerre en cours et les manches de la ligue
   sont lues ; une manche pas encore publiée est estimée (fin de la manche précédente plus 24 h) et
   marquée « estimé ». « Que faire maintenant ? » indique alors « Héros réservés à la guerre
   jusqu'au … ».

La clé n'accepte que l'adresse IP déclarée. Si l'adresse IP de la box change (redémarrage, changement
d'opérateur), l'API refuse la clé : Réglages affiche « Détection impossible : jeton de l'API
officielle absent ou refusé ». Créez alors une nouvelle clé pour la nouvelle adresse IP, remplacez
`CLASHPILOT_COC_TOKEN` et relancez `npm start`. Sans clé, ou en attendant, ajoutez les guerres à la
main dans la même section (début et fin en heure locale) : elles s'appliquent de la même façon.

## Mesures avant/après

Le banc de planification (`backend/planbench`) a mesuré les scénarios figés avant le chantier
« sans ressources » et après lui, avec les mêmes moteurs et les mêmes empreintes de scénario. Le
rapport complet, mesure par mesure, est dans `docs/bench/RAPPORT.md` ; il est généré, ne l'éditez
pas à la main.

```
npm run bench -- run --quick                 # contrôle rapide
npm run bench -- run --out ma-mesure.json    # mesure complète, environ une heure
npm run bench -- compare docs/bench/before.json ma-mesure.json
npm run bench -- report                      # régénère docs/bench/RAPPORT.md
npm run bench -- report --check              # vérifie que le rapport est à jour
```

Ce qui a été gagné, et ce qui ne l'a pas été :

- **Performance** : seul gain au sens du banc (un temps n'est meilleur qu'à la moitié) : `rollout`
  sur `home-xlarge-progress`, de 21.474585 s à 9.860337 s. Les autres temps de `rollout` baissent
  aussi, mais de moins de la moitié : le banc les classe inchangés. `cpsat` et `auto` sont plus
  lents (jusqu'à x1.50), à cause du budget de calcul relevé, sans atteindre le double.
- **Qualité de planification** : 22 mesures de plan sont meilleures et aucune n'est moins bonne,
  surtout des écarts de preuve de `cpsat` plus serrés ; le plus net : `cpsat` planifie 59
  améliorations au lieu de 58 sur `home-events-strict`. Tous les autres plans sont inchangés.
- **Maintenabilité** : le code du moteur passe de 6525 à 5595 lignes ; le frontend en gagne 498,
  des lignes de test (le code de l'application en perd), et figure à ce titre dans les régressions
  du rapport, avec son explication.

## Vérification

```
npm run verify              # lint, types, tests unitaires et build (quelques minutes)
node scripts/test-one.mjs <fichier>   # un seul fichier de test (.mjs, .py, .ts, .tsx)
npm run e2e                 # parcours de bout en bout dans Chromium (Playwright, plus lent)
npm run verify:full         # verify + tests lents + parcours de bout en bout
npm run bench -- <commande> # banc de planification (voir « Mesures avant/après »)
npm run demo                # serveur de démonstration sur un village fictif
```

### Banc et serveur de démonstration

`npm run demo` construit le frontend puis sert, sur `http://127.0.0.1:8770/`, l'application sur un
village fictif (données de `e2e/fixtures`) avec un plan déjà calculé. Options : `--port N`,
`--fail-manual` (la lecture de la saisie manuelle échoue), `--no-build`, `--dry-run`.

Le banc et le serveur de démonstration ne suppriment rien : chaque lancement de `run` ou de `local`
du banc crée un dossier neuf sous `data/bench/tmp/`, chaque lancement de la démonstration un dossier
de données neuf sous `data/demo/`, et les deux restent en place. Ces dossiers sont ignorés par git ;
pour les vider, supprimez-les à la main, serveur arrêté.

## Mentions

> This material is unofficial and is not endorsed by Supercell. For more information see Supercell's Fan Content Policy: www.supercell.com/fan-content-policy.

## Licence

MIT, voir `LICENSE`.
