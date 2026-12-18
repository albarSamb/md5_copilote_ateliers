# Étape 5 — Tableau de bord

Issue : #5 · Branche : `feature/5-tableau-de-bord`

## Objectif

Bruno voit d'un coup d'œil son activité : devis en cours, taux de signature, chiffre d'affaires signé et en cours, CA par mois, chantiers de la semaine. Données : devis nettoyés à l'étape 4 et planning des poses.

## Définition des indicateurs

Tous les montants sont **HT** (hypothèse prouvée à l'étape 4). Les devis `doublon_suspect` restent comptés : leur nombre est affiché à côté des totaux.

| Indicateur | Définition |
| --- | --- |
| Devis | nombre de devis retenus après nettoyage |
| Devis signés | statut `signe` (y compris les « ok », signalés `statut_interprete`) ; nombre et somme HT |
| Devis perdus | statut `perdu` ; nombre et somme HT |
| Devis en cours | statut `envoye`, `relance`, `en_attente` ou `a_refaire` ; nombre et somme HT (CA en cours, **non pondéré** : aucune probabilité inventée) |
| Devis à qualifier | sans statut ; nombre et somme HT ; exclus des taux et du CA en cours |
| Taux de signature (devis tranchés) | signés / (signés + perdus) |
| Taux de signature (devis avec statut) | signés / (tous les devis qui ont un statut) ; plus prudent, car les devis en cours peuvent encore être perdus |
| CA signé par mois | somme HT des devis signés, par mois de la **date du devis** (le fichier n'a pas de date de signature) ; avec le nombre de devis émis et signés du mois |
| Montant absent | devis sans montant : comptés dans les nombres, absents des sommes, leur nombre est affiché |
| Chantiers de la semaine | poses du planning dont la date tombe dans la semaine ISO choisie (lundi → dimanche), avec heures prévues et réelles |

Chaque taux est renvoyé avec son numérateur et son dénominateur, pour être vérifié à la main ; il vaut `null` si le dénominateur est nul.

## Planning des poses : hypothèses

`planning poses 2026.xlsx`, feuille « planning poses » : ligne 1 = titre, ligne 2 = en-têtes (semaine, jour, équipe, client, adresse, ouvrage, heures prévues, heures réelles, note), 109 poses de S2 à S49.

| Colonne | Lecture |
| --- | --- |
| semaine `S2` … `S49` | semaine ISO de **2026** (nom du fichier ; même année que les devis) |
| jour `lun`, `lundi`, `Mardi`, `mar`… | jour de la semaine, écrit en entier ou abrégé (au moins 3 lettres, majuscules ignorées) ; date = jour de la semaine ISO (S2 mercredi = 7 janvier 2026) |
| équipe `Kevin + Théo` | liste des poseurs |
| heures réelles vides | pose pas encore faite ou heures non saisies : laissées vides, jamais devinées |

Une ligne dont la semaine, le jour, le client ou les heures prévues sont illisibles est rejetée avec son motif, sans arrêter le chargement.

## Chargement du planning

`python -m scripts.load_planning --dry-run` lit et nettoie sans écrire ; sans l'option, il remplace les tables `poses` et `poses_ecartees` en une transaction (les tables des devis ne sont pas touchées).

Fichier réel : 109 lignes lues, 109 poses, 0 rejet, du 5/01 au 4/12/2026, 1 094 h prévues, 17 poses sans heures réelles, tous les ouvrages reconnus dans les tarifs perso. Relu dans Postgres (Render) : `poses` 109, `poses_ecartees` 0.

Vérification à la main, semaine 49 (30/11 → 6/12) : l'API renvoie mardi 1/12 Bruno chez Mme Pasquier (6 h prévues, 5 h réelles) et vendredi 4/12 Kevin + Théo chez SCI Les Tilleuls (16 h, 18 h), soit 22 h prévues : identique aux lignes 110 et 111 du fichier.

## Vérification des indicateurs (base Render, 18/12/2026)

| Indicateur | Valeur | Contrôle |
| --- | --- | --- |
| Devis signés | 30, 157 238 € HT | somme des 12 mois du CA mensuel = 157 238 € |
| Devis perdus | 7, 52 092 € HT | — |
| Devis en cours | 36, 255 606 € HT | 13 envoyés + 9 relancés + 8 en attente + 6 à refaire |
| À qualifier | 22, 164 549 € HT | 95 − 30 − 7 − 36 = 22 |
| Taux (devis tranchés) | 30 / 37 = 81,08 % | — |
| Taux (devis avec statut) | 30 / 73 = 41,1 % | 73 = 95 − 22 |

## Routes

| Route | Rôle |
| --- | --- |
| `GET /api/dashboard/kpis` | indicateurs ci-dessus ; chaque taux avec numérateur et dénominateur |
| `GET /api/dashboard/ca-mensuel?year=` | les 12 mois de l'année (2026 par défaut) : devis émis, signés, CA signé HT ; devis sans date à part |
| `GET /api/dashboard/chantiers?year=&week=` | poses d'une semaine ISO (semaine en cours par défaut), heures prévues totales |
| `GET /api/devis` | liste filtrable (étape 4) |

Base absente ou tables non chargées : 503. Année hors 2000-2100, semaine impossible (0, 54, ou 53 d'une année à 52 semaines) : 422.

## Écran « Tableau de bord »

- 5 tuiles : CA signé, CA en cours, les deux taux, devis à qualifier ; la définition s'affiche au survol ; une ligne rappelle le total, les perdus et les doublons suspects comptés.
- CA signé par mois : colonnes SVG sans bibliothèque, une seule couleur (`#16805f`, contrôlée avec le validateur de palette : bande de luminosité, saturation, contraste ≥ 3:1 sur fond blanc), seul le meilleur mois porte sa valeur ; détail au survol ou au clavier (chaque mois est focalisable et lu par les lecteurs d'écran) ; tableau des valeurs dépliable.
- Chantiers de la semaine : semaine en cours, boutons semaine précédente / suivante (passage d'année vérifié : S51 → S52 → S53 → S1 2027).
- Devis : filtres statut, client, période ; les « ok » s'affichent « Signé (« ok ») » ; les anomalies du nettoyage en clair (« date sans année », « doublon suspect »…).

Vérifié dans le navigateur sur le serveur local branché sur la base Render : chiffres identiques à l'API, survol de mars (28 784 € HT, 4 signés sur 9 devis), semaine 49 (2 poses, 22 h), filtre « signé » + « pasquier » → 2 devis, aucune erreur JavaScript.

## Fichiers

| Fichier | Rôle |
| --- | --- |
| `app/domain/planning.py` | règles de nettoyage du planning (fonctions pures) |
| `app/ingest/planning.py`, `scripts/load_planning.py` | lecture de la feuille, chargement, rapport `--dry-run` |
| `app/db_load.py` | tables `poses` et `poses_ecartees` |
| `app/dashboard_queries.py`, `app/routers/dashboard.py` | agrégats SQL et routes |
| `frontend/` | vue « Tableau de bord » |

## Tests

`python -m pytest -q` → 439 passed.

- `test_planning.py` et `test_dashboard.py` : écrits avant le code (spécification validée) ; jeu de 10 devis et 3 poses fictifs dont chaque chiffre se vérifie à la main ;
- `test_planning_load.py` : lecture du classeur, chargement relançable, script `--dry-run` ;
- `test_dashboard_api.py` : routes, semaine par défaut (date du jour injectée), paramètres invalides, base vide ou non chargée.

## Limites

- Le front n'a pas de tests automatiques (pas d'outillage JavaScript dans le dépôt) : vérifié à la main dans le navigateur.
- CA par mois selon la date du devis, faute de date de signature.
- CA en cours non pondéré ; les doublons suspects restent comptés (19).
- Le planning s'arrête en S49 : la semaine en cours (S51) est vide.
- Années du planning et des dates sans année supposées 2026.
- Les clients du planning et des devis ne sont rapprochés que par leur nom normalisé ; pas de lien en base entre une pose et un devis (prévu avec le graphe, #12).
- Pas de mode sombre ; routes sans authentification (#13).
