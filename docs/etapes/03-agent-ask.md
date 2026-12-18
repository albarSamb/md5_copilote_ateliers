# Étape 3 — Copilote : question au référentiel

Issue : #3 · Branche : `feature/3-agent-ask`

## Objectif

Bruno pose une question en français ; un agent LLM (Groq) choisit des outils qui interrogent le graphe, le code calcule, et la réponse cite ses sources. Le LLM ne calcule ni prix, ni TVA, ni durée.

```
POST /api/ask {question, context}
  └─> agent ─> LLM choisit un outil ─> outil : Neo4j + code métier (vat_for, majorations…)
        └─> LLM rédige à partir des résultats
  └─> réponse + sources (issues des outils) + alertes + trace des outils + modèle, latence, tokens
```

## Outils de l'agent

| Outil | Rôle | Source citée |
| --- | --- | --- |
| `search_products` | recherche mot par mot (accents et majuscules ignorés), classée par nombre de mots trouvés | produits au meilleur score |
| `get_product_vat` | taux de TVA, règle, mention, alertes ; **contexte du chantier lu dans la requête** | règle + mention exacte |
| `list_agreements` | accords en vigueur à une date | chaque accord |
| `list_surcharges` | majorations ; avec un produit, heures en plus calculées par le code | majorations (+ produit) |
| `get_vat_rules` | règles, seuils, mentions obligatoires, sources | règles |

## Choix

- **Contexte du chantier hors du LLM** : « logement de plus de 2 ans » et « habitation / local professionnel » viennent de deux listes du front. S'il manque pour une question de TVA, l'agent s'arrête et renvoie un message fixe (`missing_context`) : le LLM ne peut pas le deviner.
- **Sources** : construites à partir des résultats d'outils, jamais du texte du LLM. Réponse sans outil → `grounded: false`. La mention obligatoire est affichée mot pour mot sous la réponse (le LLM peut la reformuler).
- **Garde-fous** : 4 tours d'outils maximum ; arguments d'outil validés (erreur renvoyée au LLM, pas d'exception) ; question de 500 caractères maximum.
- **Client LLM** (`app/llm/client.py`) : API compatible OpenAI via `httpx`, délai 30 s, 3 relances (429, 5xx, `tool_use_failed`) avec attente progressive plafonnée à 20 s ; seul le code d'erreur du fournisseur est journalisé.
- **Modèle** : `openai/gpt-oss-120b` par défaut (`LLM_MODEL`). Les modèles Llama ne sont plus proposés par Groq pour cette clé (`model_not_found`). Comparaison des modèles : étape #8.
- **Protection du quota** : 5 questions/min par client et 15/min pour tout le service (`ASK_LIMIT_PER_CLIENT`, `ASK_LIMIT_GLOBAL`), réponse 429. La limite globale protège même si l'adresse du client est falsifiée.
- **Keep-alive protégé** : `POST /api/keepalive` exige l'en-tête `X-Keepalive-Token` (secret `KEEPALIVE_TOKEN` côté Render et GitHub) ; sans jeton configuré, la route refuse tout (503).

## Fichiers

| Fichier | Rôle |
| --- | --- |
| `app/agent/tools.py`, `app/agent/copilot.py` | outils et boucle de l'agent |
| `app/llm/client.py` | client LLM remplaçable |
| `app/routers/ask.py`, `app/rate_limit.py` | route et limite de débit |
| `app/services.py` | TVA d'un produit et accords, partagés entre routes et outils |
| `app/domain/text.py` | normalisation pour la recherche (texte stocké au chargement du graphe) |
| `frontend/` | page « Question au référentiel » |

## Configuration (Render et `.env`)

`GROQ_API_KEY`, `KEEPALIVE_TOKEN` (et le secret GitHub du même nom) ; facultatifs : `LLM_MODEL`, `LLM_BASE_URL`, `ASK_LIMIT_PER_CLIENT`, `ASK_LIMIT_GLOBAL`. Le graphe doit être rechargé une fois (`python -m scripts.load_graph`) pour stocker le texte de recherche.

## Tests

`python -m pytest` → `227 passed`. Les tests de l'agent et des outils ont été écrits avant le code (faux LLM scripté, faux référentiel) ; le client LLM est testé contre un faux serveur HTTP (relances, délai, clé absente, réponse invalide).

## Preuves (18/12/2026, serveur local, Groq + Aura réels)

| Question | Résultat |
| --- | --- |
| TVA du volet solaire Bubendorff, maison > 2 ans, habitation | 10 %, TVA-RENO-STD-05, mention et alerte attestation ; sources : le volet + la règle |
| Même question sans contexte | demande du contexte, aucune source |
| Accords en vigueur | 4 accords, Millet exclu |
| Porte chêne massif, 3e étage sans ascenseur | +0,75 h (5 h × 15 %, calculé par le code) |
| Mention obligatoire porte d'entrée RGE | mention de RGE-PORTE-03 |
| Météo à Angers | refus, aucune source |

Page testée dans le navigateur : contexte manquant (champs surlignés), puis réponse avec sources et mention exacte, sans erreur dans la console.

## Limites

- Latence de 1 à 17 s : `gpt-oss-120b` produit parfois un appel d'outil mal formé (`tool_use_failed`), relancé automatiquement.
- 1 700 à 4 700 tokens par question : les quotas gratuits de Groq (par minute et par jour) peuvent être atteints pendant une démo intensive.
- Une question à la fois, sans mémoire de conversation.
- Recherche sans synonymes ni tolérance aux fautes de frappe.
- Les majorations sont données séparément : leur cumul n'est pas défini par le référentiel.
- Questions sur les devis, la comptabilité ou le planning : pas encore d'outil (étapes #4 à #6).
