# Étape 1 — Squelette et déploiement

Issue : #1 · PR : #14 (→ `develop`), #15 (→ `main`)

## Objectif

Mettre en ligne dès le départ une application minimale, pour ne pas découvrir les problèmes de déploiement le dernier jour.

## Fichiers

| Fichier | Rôle |
| --- | --- |
| `app/config.py` | Variables d'environnement (ou `.env` local), aucune valeur en dur |
| `app/db.py` | Connexion Postgres (SQLAlchemy + psycopg 3) |
| `app/graph/neo4j_client.py` | Connexion Neo4j Aura, vérification, heartbeat |
| `app/routers/health.py` | `GET /api/health`, `POST /api/keepalive` |
| `app/main.py` | API montée sur `/api`, front servi sur `/` |
| `frontend/` | Page d'accueil avec l'état des services (HTML/JS natif) |
| `.github/workflows/keepalive.yml` | Appel quotidien de `/api/keepalive` |
| `tests/` | 18 tests avec doublures, sans appel réel à Postgres ou Neo4j |

## Choix

- **Un seul service Render** pour l'API et le front : une URL, pas de CORS (décision D3).
- **API montée sur `/api`** : sinon une route inconnue renvoyait la page HTML du front au lieu d'une erreur JSON (test `test_keepalive_rejects_get`).
- **Heartbeat Neo4j** : Aura Free se met en pause après 72 h sans écriture ; la GitHub Action écrit un nœud `Heartbeat` chaque jour (décision D4). `GET /api/health` n'écrit rien.

## Problèmes rencontrés

| Symptôme | Cause | Solution |
| --- | --- | --- |
| `failed to resolve host 'dpg-…-a'` | URL **Internal** de Render utilisée en local | En local : **External Database URL** ; sur Render : Internal |
| Délai dépassé vers Neo4j et Postgres | Réseau local bloquant les ports 7687 et 5432 | Autre réseau (partage de connexion) ; aucun effet en production |
| `CERTIFICATE_VERIFY_FAILED` vers Aura | Racine SSL.com absente du magasin Windows | Contexte TLS basé sur `certifi` pour `neo4j+s://`, vérification maintenue ; test `tests/test_neo4j_client.py` |

## Déployer sur Render

1. **New > Web Service**, dépôt `md5_copilote_ateliers`, branche `main`, région **Frankfurt** (comme la base), runtime **Python 3**, instance **Free**.
2. Build : `pip install -r requirements.txt` · Start : `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
3. Variables : `DATABASE_URL` (**Internal** URL), `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, `NEO4J_DATABASE`, `PYTHON_VERSION=3.13.2`.
4. Health Check Path : vide (`/api/health` renvoie 503 si Neo4j est en pause, ce qui ferait redémarrer le service en boucle).
5. GitHub : **Settings > Secrets and variables > Actions > Variables > Repository variables**, créer `APP_URL` = URL Render sans `/` final. Puis **Actions > keepalive > Run workflow**.
6. Depuis l'étape 3 : `GROQ_API_KEY` et `KEEPALIVE_TOKEN` dans les variables Render, et le même `KEEPALIVE_TOKEN` en **secret** GitHub (*Secrets* et non *Variables*) ; le keep-alive refuse tout appel sans ce jeton.

## Tests

`python -m pytest` → `18 passed`.

## Preuves (17/12/2026)

- URL publique : https://md5-copilote-ateliers.onrender.com
- En ligne : `GET /api/health` → `200 {"postgres":true,"neo4j":true,"status":"ok"}` ; `GET /` → 200.
- Workflow keepalive lancé à la main : succès ; heartbeat Neo4j écrit à `2026-12-17T20:19:31.854Z`.

## Limites

- Service gratuit : veille après 15 min sans trafic, environ 1 min au réveil.
- Postgres gratuit : expire 30 jours après sa création (+14 jours de grâce).
- Le cron GitHub ne tourne que depuis la branche par défaut du dépôt (`develop`).
