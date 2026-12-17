# Copilote Ateliers Michel

Application web qui aide Bruno, menuisier RGE (cas et données fictifs, exercice pédagogique MD5 Data & IA), à piloter son atelier : questions au référentiel, tableau de bord, alertes, pré-devis.

> En construction. Ce README sera complété à chaque étape (issue #13 pour la version finale).

## Architecture

```
Navigateur ──> Render (1 service web)
                 ├── /        front HTML/JS (frontend/)
                 └── /api     FastAPI (app/)
                                ├── Postgres Render : devis, compta, poses
                                ├── Neo4j Aura : référentiel (produits, fournisseurs, règles RGE/TVA, accords)
                                └── LLM Groq (à partir de l'étape 3)
```

## Démarrage rapide

```bash
python -m venv .venv
.venv/Scripts/activate
pip install -r requirements-dev.txt
cp .env.example .env    # remplir les valeurs
uvicorn app.main:app --reload
python -m pytest
```

Les données du pack ne sont pas versionnées : les placer dans `data/raw/` pour lancer les scripts de chargement (étapes suivantes).

## Étapes

| # | Étape | Doc |
| --- | --- | --- |
| 1 | Squelette et déploiement | [docs/etapes/01-squelette-deploiement.md](docs/etapes/01-squelette-deploiement.md) |
