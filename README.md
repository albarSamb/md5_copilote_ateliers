# Copilote Ateliers Michel

[![tests](https://github.com/albarSamb/md5_copilote_ateliers/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/albarSamb/md5_copilote_ateliers/actions/workflows/tests.yml)

Application web qui aide Bruno, menuisier RGE (cas et données fictifs, exercice pédagogique MD5 Data & IA), à piloter son atelier : questions au référentiel, tableau de bord, alertes, pré-devis.

> En construction. Ce README sera complété à chaque étape (issue #13 pour la version finale).

## Architecture

```
Navigateur ──> Render (1 service web)
                 ├── /        front HTML/JS (frontend/), page de connexion
                 └── /api     FastAPI (app/), session de Bruno exigée sauf /api/health, /api/keepalive, /api/auth/*
                                ├── Postgres Render : devis, compta, poses
                                ├── Neo4j Aura : référentiel (produits, fournisseurs, règles RGE/TVA, accords)
                                └── LLM Groq (openai/gpt-oss-120b) : agent à outils, /api/ask
```

## Démarrage rapide

```bash
python -m venv .venv
.venv/Scripts/activate
pip install -r requirements-dev.txt
cp .env.example .env    # remplir les valeurs
python -m scripts.hash_password   # haché du mot de passe de Bruno, à mettre dans APP_PASSWORD_HASH
uvicorn app.main:app --reload
python -m pytest
```

La même suite tourne dans GitHub Actions (`.github/workflows/tests.yml`) à chaque push et PR vers `develop` et `main`, sans secret : données fictives et doublures uniquement.

Les données du pack ne sont pas versionnées : les placer dans `data/raw/`, puis charger le référentiel dans Neo4j et les devis dans Postgres :

```bash
python -m scripts.load_graph --dry-run   # lecture et validation seules
python -m scripts.load_graph             # écriture dans Neo4j (relançable sans doublon)
python -m scripts.load_quotes --dry-run  # nettoyage du suivi des devis et rapport
python -m scripts.load_quotes            # écriture dans Postgres (relançable, remplace le contenu)
python -m scripts.load_planning --dry-run  # nettoyage du planning des poses et rapport
python -m scripts.load_planning            # écriture dans Postgres (relançable, remplace le contenu)
python -m scripts.load_accounting --dry-run  # contrôle de l'export comptable et rapport
python -m scripts.load_accounting            # écriture dans Postgres (relançable, remplace le contenu)
python -m eval.compare_invoices               # lecture des factures scannées, VLM contre OCR (appels Groq)
python -m scripts.load_invoices --dry-run     # contrôle des factures lues contre les tarifs
python -m scripts.load_invoices               # écriture dans Postgres (relançable, remplace le contenu)
python -m scripts.load_old_quotes --dry-run   # lecture des vieux devis PDF et contrôle
python -m scripts.load_old_quotes             # écriture dans Postgres (relançable, remplace le contenu)
python -m eval.time_pre_quotes                # chronométrage des 4 notes de chantier (appels LLM)
```

## Étapes

| # | Étape | Doc |
| --- | --- | --- |
| 1 | Squelette et déploiement | [docs/etapes/01-squelette-deploiement.md](docs/etapes/01-squelette-deploiement.md) |
| 2 | Graphe du référentiel et TVA | [docs/etapes/02-graphe-referentiel.md](docs/etapes/02-graphe-referentiel.md) |
| 3 | Copilote : question au référentiel (`/api/ask`) | [docs/etapes/03-agent-ask.md](docs/etapes/03-agent-ask.md) |
| 4 | Nettoyage du suivi des devis (`/api/devis`) | [docs/etapes/04-nettoyage-devis.md](docs/etapes/04-nettoyage-devis.md) |
| 5 | Tableau de bord et planning des poses (`/api/dashboard/*`) | [docs/etapes/05-tableau-de-bord.md](docs/etapes/05-tableau-de-bord.md) |
| 6 | Comptabilité, rapprochement, heures de pose (`/api/compta/qualite`, `/api/dashboard/rapprochement`, `/api/dashboard/heures`) | [docs/etapes/06-compta-planning.md](docs/etapes/06-compta-planning.md) |
| 7 | Alertes (`/api/alertes`) | [docs/etapes/07-alertes-anomalies.md](docs/etapes/07-alertes-anomalies.md) |
| 8 | Évaluation sur 10 questions (`python -m eval.run_eval`) | [docs/etapes/08-evaluation.md](docs/etapes/08-evaluation.md) |
| 9 | Factures scannées, VLM contre OCR (`/api/factures`) | [docs/etapes/09-factures-scannees.md](docs/etapes/09-factures-scannees.md) |
| 10 | Vieux devis PDF contrôlés contre le suivi et les tarifs (`/api/devis-anciens`) | [docs/etapes/10-vieux-devis.md](docs/etapes/10-vieux-devis.md) |
| 11 | Pré-devis depuis une note de chantier, validé par Bruno (`/api/pre-devis`) | [docs/etapes/11-pre-devis.md](docs/etapes/11-pre-devis.md) |
| #37 | Authentification : compte unique de Bruno (`/api/auth/*`) | [docs/etapes/37-authentification.md](docs/etapes/37-authentification.md) |
