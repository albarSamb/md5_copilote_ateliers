# Étape 11 — Pré-devis à partir des notes de chantier

Issue : #11 · Branche : `feature/11-pre-devis`

## Objectif

Bruno colle ou dicte sa note de visite et obtient une fiche chiffrée qu'il corrige puis valide. Aujourd'hui, un devis lui prend environ 75 minutes (kit).

Garde-fou : aucun prix n'est envoyé. La fiche reste un brouillon marqué « non validé » jusqu'à sa validation, qui fige les prix. L'impression n'est possible qu'après.

## Partage des rôles

| Étape | Qui | Fichier |
| --- | --- | --- |
| Lire la note : ouvrages, référence choisie dans la liste du référentiel, quantités, contexte, points à confirmer | LLM (`LLM_MODEL`), sortie validée par un schéma pydantic, une seconde tentative si la réponse est inutilisable | `app/agent/note_reader.py` |
| Prix, temps de pose, majorations, TVA, totaux | code, données du graphe | `app/domain/pre_quote.py` |
| Corriger et valider | Bruno, dans l'écran « Pré-devis » | `frontend/` |

Le lecteur ne calcule aucun montant. Une référence inventée par le modèle est signalée « référence inconnue » et n'est pas chiffrée.

## Règle de chiffrage (validée)

Spécification : `tests/test_pre_quote.py` (18 tests écrits avant le code).

- **Ligne HT** = quantité × (prix de vente de base HT + heures de pose × taux horaire × (1 + somme des majorations %)).
- **Majorations** : elles portent sur le temps de pose seulement.
  - Dépose totale : +25 %.
  - Étage sans ascenseur ou accès difficile : +15 %.
  - Hyper-centre ou zone ABF : +10 %.
- **TVA** :
  - le taux vient des règles de l'étape 3 (`vat_for`) ;
  - la TVA est additionnée par taux, chaque montant étant arrondi au centime ;
  - si l'âge du logement ou l'usage n'est pas connu, ni TVA ni TTC ne sont calculés.
- **Accords fournisseurs** : ils sont affichés mais jamais appliqués au prix client, car ils baissent le prix d'achat de Bruno.
- **Lignes non chiffrées**, gardées et signalées :
  - aucun produit correspondant ;
  - référence inconnue ;
  - quantité absente ou invalide ;
  - prix absent du référentiel.
- **Validation** : refusée (422) tant qu'une ligne n'a pas de prix ou de TVA.

## Routes

| Route | Rôle |
| --- | --- |
| `POST /api/pre-devis` `{note}` | lit la note (3 000 caractères au plus) et crée un brouillon ; limite de débit partagée avec `/api/ask` |
| `GET /api/pre-devis`, `GET /api/pre-devis/{id}` | liste les fiches, ou renvoie une fiche |
| `PUT /api/pre-devis/{id}` | corrections de Bruno, chiffrées de nouveau sans appel au LLM ; 409 si la fiche est validée |
| `POST /api/pre-devis/{id}/valider` | fige la fiche ; 422 si elle est incomplète, 409 si elle est déjà validée |

Erreurs : 502 si la réponse du modèle est inutilisable ; 503 si le LLM, le graphe ou la base est indisponible.

La table `pre_devis` (note, saisie et chiffrage en JSON, totaux, statut, modèle, durée) est la première écrite par l'application en ligne. Elle est créée au premier usage.

## Dictée

Le bouton « Dicter » enregistre le micro dans le navigateur (MediaRecorder, 2 min au plus) ; « Arrêter » envoie l'audio à `POST /api/transcription`, qui le transmet à Whisper (`whisper-large-v3-turbo` chez Groq, même clé, langue française) ; le texte s'ajoute à la note, que Bruno relit avant de préparer la fiche.

- Route protégée par la session ; audio brut seulement (webm, ogg, mp4, mpeg, wav : sinon 415), 5 Mo au plus (413), vide refusé (422), 10 dictées par minute et par client (429), panne du service : 503 « Transcription indisponible. ».
- Délai de 60 s par appel, 2 nouvelles tentatives sur erreur serveur ou réseau.
- Tests : `tests/test_transcription.py` (19, client avec transport simulé, route avec un faux transcripteur).
- Essai réel le 18/12/2026 : phrase synthétisée par la voix française de Windows, transcrite en 0,5 s ; les noms propres prononcés par la voix de synthèse sont mal reconnus (« Madame N'Bian » pour Nguyen) : relire reste nécessaire.

Première version (remplacée le 18/12/2026) : reconnaissance vocale du navigateur (Web Speech API), peu fiable à l'usage : rien n'était transcrit.

## Chronométrage sur les 4 notes

`python -m eval.time_pre_quotes` produit `eval/pre_devis_notes.md` (détail par note) et `eval/pre_devis_notes.json`. Le temps mesuré couvre la lecture de la note et le chiffrage, hors relecture par Bruno. Première série, avec `gpt-oss-20b` :

| Note | Temps | Ouvrages chiffrés | Ce qui reste à Bruno |
| --- | --- | --- | --- |
| 01 Gaudin | 2,4 s | 3 / 3 | dimensions, « dépose ok » à préciser |
| 02 Pasquier | 2,2 s | 1 / 1 (4 fenêtres) | fenêtre cintrée à faire chiffrer par KPRO, âge du logement |
| 03 SCI Tilleuls | 5,8 s | 1 / 2 | fenêtre alu 1 vantail absente du référentiel ; usage mixte (logements et local commercial), donc pas de TVA |
| 04 Rouxel | 25 s, attentes de quota comprises | 1 / 2 | volets battants absents du référentiel ; cuisine remise à plus tard |

Sur la note 1, la fiche a été corrigée (majoration d'accès cochée), recalculée puis validée dans le navigateur : 4 827,13 € HT.

À comparer aux 75 min d'un devis saisi à la main : la mise en forme et le calcul ne prennent plus que quelques secondes. Le gain réel dépend du temps de relecture, qui n'est pas mesuré.

## Limites

- **Choix des produits variable** : le modèle ne choisit pas toujours la même référence d'un passage à l'autre. Il a fallu ajouter au prompt un lexique des abréviations de Bruno pour qu'il relie correctement « baie 240 alu » et « fenêtre 2v pvc ».
- **Erreurs constatées** :
  - note 3 : une porte alu choisie alors que la note ne dit pas le matériau ;
  - note 2 : la fenêtre cintrée est chiffrée comme une fenêtre standard (elle est signalée, pas exclue).
  - C'est la raison du brouillon obligatoire.
- **Référentiel incomplet** : il ne contient ni volet battant, ni fenêtre alu 1 vantail, ni fenêtre cintrée. Ces ouvrages restent sans prix.
- **Contexte unique par fiche** : un chantier mixte (logements et local commercial) n'a pas de TVA tant que Bruno n'a pas tranché.
- **Pas d'authentification** : n'importe qui peut créer une fiche. La limite de débit protège le quota du LLM, pas les données.
