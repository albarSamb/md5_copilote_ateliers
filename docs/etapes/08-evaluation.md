# Étape 8 — Évaluation sur 10 questions de Bruno

Issue : #8 · Branche : `feature/8-evaluation`

## Objectif

Le kit demande de « vérifier sur 10 questions de Bruno que le copilote répond juste et cite sa source mieux qu'avec le tableur collé dans un prompt », et de choisir le modèle sur des mesures.

## Jeu d'évaluation

`eval/questions.json` (JSON plutôt que YAML : pas de dépendance ajoutée). Le pack ne fournit pas de questions : les 10 questions ont été rédigées à partir du référentiel puis validées par le porteur du projet ; chaque réponse attendue a été vérifiée avec le code de TVA et le classeur du référentiel.

| # | Sujet | Réponse attendue | Source attendue |
| --- | --- | --- | --- |
| Q1 | prix de vente fenêtre PVC Deceuninck | 435 | PVC-FEN-CONF-04 |
| Q2 | heures de pose baie coulissante K-Line | 4,5 h | KL-BAIE-ALU-02 |
| Q3 | TVA volet solaire Bubendorff (Delta R 0,22, pas > 0,22) | 10 % | TVA-RENO-STD-05 |
| Q4 | TVA volet motorisé Somfy | 5,5 % | RGE-VOLET-04 |
| Q5 | TVA porte chêne massif | 5,5 % | RGE-PORTE-03 |
| Q6 | TVA dressing sur mesure | 20 % | TVA-NEUF-AGENC-06 |
| Q7 | TVA fenêtre alu dans des bureaux | 20 % | TVA-NEUF-AGENC-06 |
| Q8 | accords en vigueur et remises | K-Line, Deceuninck, Bubendorff, 8 % | accord K-Line |
| Q9 | heures en plus, 3e étage sans ascenseur, porte chêne | 0,75 h | MAJ-CHNT-ACCES-08 |
| Q10 | mention obligatoire fenêtre bois chêne | « 278-0 bis A » | RGE-FEN-01 |

## Méthode

`python -m eval.run_eval` pose chaque question à trois configurations :

- le copilote (graphe Neo4j + outils, comme `/api/ask`) avec `openai/gpt-oss-120b` (modèle en production) ;
- le copilote avec `openai/gpt-oss-20b` ;
- la référence du kit : `openai/gpt-oss-120b` sans outil, avec les trois feuilles du référentiel collées dans le prompt.

Notation automatique :

- **réponse juste** : chaque valeur attendue figure dans la réponse (minuscules, espaces ignorés, tirets Unicode lus comme « - », virgule décimale lue comme un point) ;
- **source citée** : pour le copilote, la source attendue figure dans ses sources structurées (renvoyées par les outils, jamais écrites par le modèle) ; pour le tableur, qui n'a pas de sources structurées, la référence doit apparaître dans le texte.

`python -m eval.run_eval --rescore` renote les réponses enregistrées sans rappeler le LLM.

## Résultats (18/12/2026)

Tableau complet et réponses : `eval/results.md` (brut : `eval/results.json`).

| Configuration | Réponses justes | Source citée | Latence médiane | Tokens |
| --- | --- | --- | --- | --- |
| copilote · gpt-oss-120b | 9/10 | 9/10 | 15,4 s | 32 940 |
| copilote · gpt-oss-20b | 9/10 | 9/10 | 13,1 s | 32 472 |
| tableur dans le prompt · gpt-oss-120b | 10/10 | 10/10 | 6,5 s | 30 155 |

## Lecture honnête

- **Le kit attend « mieux qu'avec le tableur » : ce n'est pas démontré sur ce jeu.** Le référentiel est petit (14 produits, 6 règles, 3 majorations, 5 accords) et tient entièrement dans le prompt ; le modèle y trouve les bonnes lignes et applique bien les seuils.
- **Échec du copilote (Q6, les deux modèles)** : pour « un dressing sur mesure », il demande une référence produit au lieu de chercher le produit (`AGENC-DRESSING-10` existe). Défaut de consigne, pas de données.
- **Ce que le copilote apporte malgré tout** :
  - ses sources viennent des outils : il ne peut pas citer une référence inexistante ; celles du tableur sont du texte écrit par le modèle, que rien ne contrôle ;
  - la TVA est décidée par le code (`app/domain/vat.py`, testé), pas par le modèle ; avec le tableur, le seuil « Delta R > 0,22 » est appliqué par le modèle (juste ici, sans garantie) ;
  - il ne dépend pas de la taille du référentiel ; le tableur dans le prompt grossit avec le catalogue.
- **Choix du modèle** : `gpt-oss-20b` fait aussi bien que `gpt-oss-120b` sur ce jeu, un peu plus vite. On garde `gpt-oss-120b` en production : écart non significatif sur 10 questions, et le 120b avait été validé en réel à l'étape 3.

## Correction de Q6 (après l'évaluation)

Consigne ajoutée au copilote (`app/agent/copilot.py`) : « Si la question nomme un produit sans sa référence, cherche-le avec search_products avant de demander une précision à Bruno. » Corrigée **après** avoir vu la question : c'est un ajustement sur le jeu d'évaluation, à confirmer sur d'autres questions.

Relance de Q6 seule (le quota gratuit de `gpt-oss-120b`, 100 requêtes par jour, était épuisé) avec `gpt-oss-20b` : copilote juste et source citée (20 %, `TVA-NEUF-AGENC-06`) ; le tableur avec ce même modèle répond 10 % (faux). Une seule question : indication, pas mesure.

## Erreur de notation corrigée

Premier passage : Q8 et Q10 notées fausses alors que les réponses étaient justes. Le modèle écrit « K‑Line » et « 278‑0 bis A » avec un trait d'union insécable (U+2011). Test de non-régression ajouté (`test_normalize_reads_unicode_hyphens_as_hyphen`), montré en échec, puis normalisation corrigée et réponses renotées avec `--rescore`.

## Fichiers

| Fichier | Rôle |
| --- | --- |
| `eval/questions.json` | jeu d'évaluation |
| `eval/run_eval.py` | exécution, notation, rapport |
| `eval/results.md`, `eval/results.json` | résultats versionnés |

## Tests

`tests/test_eval.py` (sans réseau) : fichier de questions invalide, notation, copilote et tableur avec un LLM simulé, erreur du LLM qui n'arrête pas l'évaluation, rapport, renotation, clé absente.

## Limites

- 10 questions : un écart d'une question n'est pas significatif.
- Notation par présence de valeurs : une réponse contenant la bonne valeur pour une autre raison serait comptée juste ; les réponses complètes sont dans `eval/results.md` pour vérification à la main.
- Latences gonflées par les limites de débit de l'offre gratuite Groq (nombreuses réponses HTTP 429 suivies de relances).
- Quota gratuit de `gpt-oss-120b` : 100 requêtes par jour, partagé avec le copilote en ligne ; une évaluation complète en consomme environ 70. Ne pas la relancer le jour d'une démonstration.
- Résultats non strictement reproductibles : température 0, mais les modèles peuvent varier d'un passage à l'autre ; Q8 dépend de la date du jour.
