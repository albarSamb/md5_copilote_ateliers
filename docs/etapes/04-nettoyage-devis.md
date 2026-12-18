# Étape 4 — Nettoyage du suivi des devis (Postgres)

Issue : #4 · Branche : `feature/4-nettoyage-devis`

## Objectif

Transformer le suivi des devis de Bruno (formats de numéros, dates et TVA mélangés, doublons, statuts libres) en tables Postgres propres et traçables, et les exposer en lecture : `GET /api/devis` et `GET /api/devis/qualite`. Base des étapes #5 (tableau de bord) et #7 (alertes).

## Source

`SUIVI DEVIS 2026 v3 FINAL (2).xlsx` (dossier `01-Tableurs-de-Bruno`) :

- feuille « suivi devis 2026 (vrai) » : ligne 1 = titre, ligne 2 = en-têtes, 98 lignes remplies (devis n° 1 à 95) et 3 lignes vides ;
- feuille « tarifs perso » : 8 articles de Bruno (FenêtrAlu, kpro, Menuiz'Ouest) ;
- feuille « Feuil3 » : notes personnelles (dont « code portail … pas ici ») — **non chargée**.

## Hypothèses de nettoyage et leurs preuves

Le fichier ne précise ni l'année de certaines dates, ni si les montants sont HT ou TTC. Ces deux points sont **déduits des données** ; chaque valeur nettoyée garde sa valeur d'origine (`*_source`) et son numéro de ligne Excel, pour que Bruno puisse vérifier.

### Dates sans année → 2026, lues jour/mois

| Indice | Constat dans le fichier |
| --- | --- |
| Nom du fichier et de la feuille | « SUIVI DEVIS **2026** », « suivi devis **2026** (vrai) » |
| Numérotation | `D2026-001`, `2026/7`, `2026/93` |
| Dates avec année | **toutes** en 2026 : dates Excel, `17-10-26`, `29-01-26`, `17/02/2026` ; aucune en 2025 ou 2027 |
| Ordre jour/mois | `30/11`, `31/10`, `22/03`, `26/07` ne peuvent être que jour/mois ; aucune valeur n'a un second nombre supérieur à 12 |

Risque résiduel : un devis de fin 2025 saisi sans année serait mal daté ; rien dans le fichier ne le suggère. Les dates complétées portent l'anomalie `date_sans_annee`.

### Montants → HT

Le fichier n'indique pas HT ou TTC. Il faut le savoir dès qu'on calcule un chiffre d'affaires, un montant de TVA ou qu'on rapproche la comptabilité (étape #6). Trois constats montrent que les montants sont **hors taxes** :

| Constat | Exemple |
| --- | --- |
| Même contenu, même montant, **taux de TVA différents** : impossible si c'était du TTC | « Fenêtre PVC 2 vantaux » = **1 836 €** à 5,5 % (`2026/68`), à 5,5 RGE (`2026/91`) et à 10 % (`D2026-094`) |
| Les montants sont des multiples des prix de vente des « tarifs perso » | 1 836 = 3 × 612 (fenêtre PVC) ; 2 160 = 4 × 540 (fenêtre alu) ; 1 780 = 2 × 890 (porte-fenêtre PVC) |
| Ces prix de vente sont HT : ils valent tous prix d'achat HT × le même coefficient | 379,44 × 1,613 = 612 ; 334,80 × 1,613 = 540 |

La colonne s'appelle donc `montant_ht`. L'étape #6 n'a pas pu le confirmer : aucune facture de la comptabilité n'a le montant d'un devis, ni HT ni TTC (voir [06-compta-planning.md](06-compta-planning.md)). L'hypothèse HT repose donc sur les trois constats ci-dessus.

### Autres règles validées

- **Statut `ok`** : compté comme signé ; `ok` reste dans `statut_source` avec l'anomalie `statut_interprete`.
- **Doublons** : seules les lignes marquées `DOUBLON` et identiques à une autre ligne sont écartées (listées dans le rapport). Les lignes « doublon ? » et les quasi-doublons (même client, même objet, même montant, autre numéro) sont gardés avec l'anomalie `doublon_suspect` : Bruno tranche.

## Chargement

`python -m scripts.load_quotes --dry-run` lit et nettoie sans écrire ; sans l'option, il écrit dans la base de `DATABASE_URL`. Tables : `clients`, `devis`, `devis_lignes`, `devis_anomalies`, `devis_ecartes` (doublons écartés et lignes rejetées), `tarifs_perso`. Chaque chargement remplace leur contenu dans une seule transaction : relancer donne la même base, un échec laisse la précédente intacte.

Modèle (`→` = clé étrangère) :

| Table | Clé | Liens et cardinalités |
| --- | --- | --- |
| `clients` | `cle` (nom normalisé) | 1 client — N devis |
| `devis` | `numero` (`D2026-NNN`) | `client_cle → clients` ; 1 devis — N lignes, 0..N anomalies |
| `devis_lignes` | (`numero`, `position`) | `numero → devis` ; `ref_tarif` vers `tarifs_perso.ref` quand le libellé est reconnu (0..1) |
| `devis_anomalies` | (`numero`, `code`) | `numero → devis` |
| `devis_ecartes` | `ligne_excel` | indépendante : lignes du fichier non retenues, avec motif |
| `tarifs_perso` | `ref` | 1 tarif — 0..N lignes de devis |

Lecture à blanc du fichier réel :

```text
Lignes lues : 98
Devis retenus : 95
Doublons écartés : 3       (lignes 30, 39, 45 : D2026-026, -034, -039)
Lignes rejetées : 0
Tarifs perso : 8
Anomalies : date_sans_annee 33, statut_absent 22, tva_inconnue 20,
            doublon_suspect 19, statut_interprete 9
```

Les 19 `doublon_suspect` : 15 lignes annotées « doublon ? » par Bruno, plus les paires de même contenu D2026-008/089, D2026-033/073 et D2026-068/094.

Chargement dans Postgres (Render), relu en base après écriture : `devis` 95, `devis_lignes` 175, `devis_anomalies` 103, `clients` 12, `devis_ecartes` 3, `tarifs_perso` 8. Répartition par statut : signé 30, sans statut 22, envoyé 13, relancé 9, en attente 8, perdu 7, à refaire 6.

## Routes

| Route | Rôle |
| --- | --- |
| `GET /api/devis` | devis nettoyés avec valeurs d'origine, ligne Excel, articles et anomalies ; filtres `status` (`absent` = sans statut), `client` (partie du nom, accents et majuscules ignorés), `date_from`, `date_to`, pagination `limit`/`offset` |
| `GET /api/devis/qualite` | rapport de nettoyage : nombre de devis, devis sans anomalie, devis par code d'anomalie, lignes écartées avec leur motif |

Base absente ou devis pas encore chargés : 503 « Base de données indisponible ». Paramètre invalide (statut inconnu, `date_from` après `date_to`) : 422.

## Fichiers

| Fichier | Rôle |
| --- | --- |
| `app/domain/quotes.py` | règles de nettoyage (fonctions pures) |
| `app/ingest/excel.py` | lecture d'une feuille ; ligne d'en-tête et numéro de ligne Excel en option |
| `app/ingest/quotes.py` | lecture des deux feuilles utiles (« Feuil3 » jamais ouverte) |
| `app/db_load.py`, `scripts/load_quotes.py` | schéma SQL, chargement en une transaction, rapport `--dry-run` |
| `app/quote_queries.py`, `app/routers/devis.py` | requêtes et routes en lecture seule |

## Tests

`python -m pytest -q` → 361 passed. Classeurs fictifs générés par les tests (`tests/fake_workbooks.py`), base SQLite en mémoire : aucune donnée du pack ni service réel.

- `test_quotes.py` : règles de nettoyage (spécification écrite avant le code) ;
- `test_quotes_ingest.py` : numéros de ligne, « Feuil3 » jamais lue, feuille absente, références de tarif en double ;
- `test_db_load.py` : contenu des tables, rechargement identique, échec sans perte des données précédentes ;
- `test_load_quotes_script.py` : `--dry-run` n'ouvre pas la base, base non configurée ;
- `test_devis_api.py` : filtres, pagination, rapport, paramètres invalides, base vide ou non chargée.

Vérification sur la base Render (18/12/2026) : `status=signe` → 30 devis, `client=pasquier` → 11, `status=absent` → 22 ; rapport : 95 devis dont 28 sans anomalie, 3 lignes écartées.

## Limites

- Montants HT et dates 2026 : hypothèses déduites des données ; la comptabilité (étape #6) ne permet ni de les confirmer ni de les infirmer.
- Les `doublon_suspect` ne sont pas tranchés : Bruno décide ; ils comptent dans les totaux.
- Le chargement remplace tout le contenu des tables : une correction faite directement en base serait perdue au prochain chargement (le fichier reste la source).
- Un client écrit de deux façons différentes (au-delà des accents, majuscules et ponctuation) compterait comme deux clients.
- Routes en lecture seule et sans authentification, comme le reste de l'API (authentification prévue en #13) : les noms de clients du pack fictif sont visibles par qui connaît l'URL.
- Les articles des devis sont rattachés aux « tarifs perso » par leur libellé exact ; le lien avec le référentiel officiel du graphe est prévu en #12.
