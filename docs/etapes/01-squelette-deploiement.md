# Étape 1 — Squelette et déploiement

Issue : #1 · Branche : `feature/squelette-deploiement`

## Objectif

Mettre en ligne dès le départ une application minimale, pour ne pas découvrir les problèmes de déploiement le dernier jour.

## Ce qui a été fait

| Élément | Fichier | Rôle |
| --- | --- | --- |
| Configuration | `app/config.py` | Lit les variables d'environnement (ou un `.env` local). Aucune valeur en dur. |
| Base SQL | `app/db.py` | Connexion SQLAlchemy. Convertit l'URL Render `postgresql://` vers le pilote psycopg 3. |
| Graphe | `app/graph/neo4j_client.py` | Connexion à Neo4j Aura, vérification, écriture du heartbeat. |
| API | `app/routers/health.py` | `GET /api/health` et `POST /api/keepalive`. |
| Point d'entrée | `app/main.py` | L'API est une sous-application montée sur `/api` ; le front est servi sur `/`. |
| Front | `frontend/` | Page d'accueil qui affiche l'état des services. HTML/JS natif, sans compilation. |
| Keep-alive | `.github/workflows/keepalive.yml` | Appel quotidien de `/api/keepalive`. |
| Tests | `tests/` | 13 tests, avec doublures (aucun appel réel à Postgres ou Neo4j). |

## Choix et raisons

- **Un seul service Render** sert l'API et le front : une URL, pas de CORS, un déploiement (décision D3).
- **API montée comme sous-application sur `/api`** : sinon, une route inconnue ou une mauvaise méthode HTTP retombait sur le service des fichiers du front et renvoyait une page HTML 404 au lieu d'une erreur JSON. Constaté par le test `test_keepalive_rejects_get`.
- **Heartbeat Neo4j** : Aura Free met l'instance en pause après 72 h sans écriture (les lectures ne comptent pas) et seul le propriétaire peut la relancer. La GitHub Action écrit un nœud `Heartbeat` chaque jour (décision D4).
- **`GET /api/health` n'écrit rien** ; l'écriture passe par `POST /api/keepalive` (un GET ne doit pas modifier de données).

## Problèmes rencontrés et solutions

| Symptôme | Cause | Solution |
| --- | --- | --- |
| `failed to resolve host 'dpg-…-a'` | `DATABASE_URL` contenait l'URL **interne** de Render, joignable seulement entre services Render | En local : **External Database URL** (hôte en `.frankfurt-postgres.render.com`) ; sur Render : Internal |
| Neo4j et Postgres : délai de connexion dépassé | Le réseau utilisé bloquait les ports sortants 7687 (Bolt) et 5432 (Postgres) ; 443 ouvert. Vérifié aussi vers portquiz.net | Développer sur un autre réseau (partage de connexion du téléphone). Sans effet en production : Render n'a pas ce blocage |
| `CERTIFICATE_VERIFY_FAILED: self-signed certificate in certificate chain` | Le magasin de certificats de Windows ne contenait pas la racine SSL.com qui signe le certificat d'Aura (certificat vérifié comme légitime : émis par SSL.com pour `neo4j.io`) | `resolve_driver_target()` : pour `neo4j+s://`, le pilote reçoit un contexte TLS basé sur `certifi`. La vérification reste active, mais ne dépend plus du système. Test de non-régression : `tests/test_neo4j_client.py` |

## Routes

| Route | Réponse |
| --- | --- |
| `GET /api/health` | `200 {"postgres": true, "neo4j": true, "status": "ok"}` ou `503` avec `"status": "degraded"` |
| `POST /api/keepalive` | `200 {"heartbeat_at": "..."}` ou `503 {"detail": "Neo4j indisponible"}` |
| `GET /api/docs` | Documentation OpenAPI interactive |

## Lancer en local

```bash
python -m venv .venv
.venv/Scripts/activate            # Windows ; source .venv/bin/activate sous Linux/macOS
pip install -r requirements-dev.txt
cp .env.example .env              # puis remplir les valeurs
uvicorn app.main:app --reload
```

Ouvrir http://127.0.0.1:8000 (front) et http://127.0.0.1:8000/api/docs (API).

## Tests

```bash
python -m pytest
```

Résultat au moment de l'étape : `18 passed`.

## Déployer sur Render

1. **New > Web Service**, connecter le dépôt `md5_copilote_ateliers`, branche `main`.
2. Région **Frankfurt (EU Central)**, la même que la base Postgres.
3. Runtime **Python 3**.
   - Build command : `pip install -r requirements.txt`
   - Start command : `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - Instance : **Free**
4. Variables d'environnement :
   - `DATABASE_URL` = **Internal Database URL** de la base Render
   - `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, `NEO4J_DATABASE`
   - `PYTHON_VERSION` = `3.13.2`
5. Health Check Path : laisser vide (ne pas mettre `/api/health`, qui renvoie 503 si Neo4j est en pause et ferait redémarrer le service en boucle).
6. Une fois déployé, dans GitHub : **Settings > Secrets and variables > Actions > Variables**, créer `APP_URL` = l'URL Render (sans `/` final), puis **Actions > keepalive > Run workflow** pour un premier essai.

## Preuve

- Tests : `18 passed`.
- Lancement local sans `.env` : `/` → 200, `/api/docs` → 200, `/api/health` → 503 `degraded`, `/api/keepalive` → 503 : comportement attendu sans configuration.
- Lancement local avec `.env` (2026-12-17) : `/api/health` → `200 {"postgres": true, "neo4j": true, "status": "ok"}` ; `/api/keepalive` → `200 {"heartbeat_at": "2026-12-17T16:27:11.36Z"}`.
- À compléter après déploiement : URL Render et réponse de `/api/health` en ligne.

## Limites

- Service gratuit : mise en veille après 15 min sans trafic, environ 1 min d'attente au réveil.
- Postgres gratuit : expire 30 jours après sa création (+14 jours de grâce).
- Les workflows planifiés GitHub ne tournent que depuis la branche par défaut (`main`).
