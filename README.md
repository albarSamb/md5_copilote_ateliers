# Copilote de l'atelier de Bruno

[![tests](https://github.com/albarSamb/md5_copilote_ateliers/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/albarSamb/md5_copilote_ateliers/actions/workflows/tests.yml)

Application web pour Bruno, menuisier RGE près d'Angers : ses devis, ses chantiers, ses factures fournisseurs et ses questions du quotidien au même endroit. Elle reprend le prototype n8n du CMO5 et le rend utilisable au quotidien.

- **En ligne** : https://md5-copilote-ateliers.onrender.com (accès réservé au compte de Bruno)
- **Vidéo de démonstration** (8 min, sans son, textes à l'écran) : https://drive.google.com/file/d/1AkGjPqD0l4wakvHIRacaZExHzt3LXD9E/view
- **Cas et données fictifs**, exercice pédagogique MD5 Data & IA (HETIC).

## Ce que fait l'application

| Écran | Ce que Bruno y trouve | Preuve |
| --- | --- | --- |
| Tableau de bord | CA signé, devis en cours, taux de signature, chantiers de la semaine, heures de pose | indicateurs recalculés à la main ([étape 5](docs/etapes/05-tableau-de-bord.md)) |
| Pré-devis | sa note de visite, collée ou dictée (transcrite par Whisper), devient une fiche chiffrée qu'il corrige puis valide | les 4 notes du pack lues en 2 à 25 s, contre environ 75 min pour un devis à la main ([étape 11](docs/etapes/11-pre-devis.md)) |
| Poser une question | TVA, prix, temps de pose, mentions obligatoires, majorations, accords fournisseurs, avec les sources | 9/10 réponses justes et sourcées ([étape 8](docs/etapes/08-evaluation.md)) |
| Alertes | devis à relancer, poses qui dépassent, accords qui expirent, factures au-dessus du tarif, vieux devis à TVA réduite douteuse | 111 alertes, chacune cite la donnée qui l'a déclenchée ([étape 7](docs/etapes/07-alertes-anomalies.md)) |
| Factures fournisseurs | les 6 factures scannées, vérifiées contre ses tarifs d'achat | lecture VLM 99/99 champs justes, contre 79/99 pour l'OCR ([étape 9](docs/etapes/09-factures-scannees.md)) |
| Comptabilité | signé, facturé et encaissé, et les écritures à revoir avec le cabinet | 219 écritures contrôlées, 64 à vérifier ([étape 6](docs/etapes/06-compta-planning.md)) |

Les 5 vieux devis PDF sont aussi contrôlés contre le suivi des devis et les tarifs : 15 anomalies, dont un numéro déjà attribué à un autre client et une TVA à 10 % pour une mairie ([étape 10](docs/etapes/10-vieux-devis.md)).

## Architecture

```mermaid
flowchart LR
  subgraph ACCES["Accès"]
    BRUNO["Bruno<br/>navigateur"]
    LOGIN["Connexion<br/>compte unique, cookie signé 12 h"]
  end

  subgraph RENDER["Hébergement Render · Francfort"]
    WEB["Service web FastAPI<br/>écrans HTML/JS + API /api"]
    PG[("Postgres<br/>devis, poses, compta,<br/>factures, vieux devis, pré-devis")]
  end

  subgraph AURA["Neo4j Aura Free · Francfort"]
    NEO[("Graphe<br/>catalogue, accords, règles TVA et RGE,<br/>clients, devis, chantiers, factures")]
  end

  subgraph GROQ["Groq · modèles ouverts"]
    LLM["gpt-oss-120b<br/>questions, lecture des notes"]
    STT["whisper-large-v3-turbo<br/>dictée des notes"]
    VLM["qwen3.8-27b<br/>lecture des factures scannées"]
  end

  subgraph SOURCES["Sources · pack fictif dans data/raw/, hors Git"]
    XLS["Tableurs de Bruno"]
    CSV["Export comptable"]
    SCANS["Factures scannées"]
    PDF["Vieux devis PDF"]
  end

  subgraph POSTE["Poste local"]
    LOAD["Scripts de chargement<br/>lecture à blanc, puis écriture"]
  end

  subgraph GITHUB["GitHub"]
    CI["Actions : tests<br/>à chaque push et PR"]
    KEEP["Actions : réveil quotidien<br/>de la base graphe"]
  end

  BRUNO --> LOGIN --> WEB
  WEB --> PG
  WEB --> NEO
  WEB -- "question, note de visite" --> LLM
  WEB -- "dictée" --> STT
  XLS --> LOAD
  CSV --> LOAD
  PDF --> LOAD
  SCANS --> VLM --> LOAD
  LOAD --> PG
  LOAD --> NEO
  KEEP --> WEB

  classDef acces fill:#e8f1fb,stroke:#3a6ea5,color:#14202b
  classDef heberg fill:#e6f4ee,stroke:#16805f,color:#14202b
  classDef ia fill:#fdf1e3,stroke:#b5651d,color:#14202b
  classDef source fill:#f3f0ea,stroke:#8a7f6a,color:#14202b
  classDef outil fill:#efeaf7,stroke:#6b4fa0,color:#14202b
  class BRUNO,LOGIN acces
  class WEB,PG,NEO heberg
  class LLM,VLM,STT ia
  class XLS,CSV,SCANS,PDF source
  class LOAD,CI,KEEP outil
```

**Principes** : le code calcule, le modèle lit · rien ne part chez un client sans la validation de Bruno · chaque réponse cite ses sources · données fictives uniquement.

### Comment les blocs travaillent ensemble

- **Un seul service web** sert les écrans (`frontend/`) et l'API (`app/`, montée sur `/api`) : une seule URL, pas de CORS. Toutes les routes exigent la session de Bruno, sauf `/api/health`, `/api/keepalive` (son propre jeton) et la connexion.
- **Postgres** garde ce qui vient des tableurs, de la comptabilité et des documents, après nettoyage. Chaque chargement remplace les tables en une transaction : le relancer ne duplique rien, et un échec laisse les données précédentes intactes.
- **Neo4j** porte le catalogue et ses liens : produit, fournisseur, accord, règle de TVA, majoration. Le copilote y lit les faits ; le taux de TVA est décidé par le code (`app/domain/vat.py`), pas par le modèle. Les clients, devis, chantiers et factures de Bruno y sont reliés au catalogue (voir *Le graphe*).
- **Le modèle de langage** ne fait que lire : il choisit des outils pour répondre à une question, ou transforme une note de visite en lignes structurées. Les prix, la TVA, les majorations et les totaux sont calculés par des fonctions pures testées.
- **Les documents** (tableurs, export comptable, scans, PDF) sont lus en local par des scripts, avec une lecture à blanc (`--dry-run`) avant toute écriture. L'application déployée ne lit pas de fichier : elle sert ce qui a été chargé.
- **GitHub Actions** lance la suite de tests à chaque push et PR, et réveille chaque jour la base graphe (Aura Free se met en pause après 72 h sans écriture).

### Le graphe

![Modèle du graphe](docs/img/graphe-modele.svg)

Les articles que Bruno achète chez ses distributeurs (KPRO, FenêtrAlu, Menuiz'Ouest) sont reliés aux produits des fabricants du catalogue par une table de correspondance validée avec lui. Le graphe répond alors à des questions qui traversent les données ([étape 12](docs/etapes/12-graphe-complet.md), [exemple autour d'un client](docs/img/graphe-exemple-client.svg)) :

- quels devis ouverts reposent sur un accord fournisseur qui finit bientôt (49 devis au 18/12/2026, accords au 31/12) ;
- quels articles sont facturés au-dessus du tarif, et sur quels chantiers ils sont posés ;
- quelles poses ont pris plus de temps que prévu, par chantier et par article.

### Choix techniques

| Besoin | Choix | Pourquoi |
| --- | --- | --- |
| API et écrans | FastAPI, HTML/JS sans framework | un seul service à déployer, entrées validées par pydantic |
| Données tabulaires | Postgres (Render), SQLAlchemy Core | agrégats du tableau de bord, chargements en transaction |
| Catalogue et règles | Neo4j Aura Free | produits, fournisseurs, accords et règles sont des liens à parcourir |
| Modèles | Groq : `openai/gpt-oss-120b`, `qwen/qwen3.8-27b` | modèles ouverts, offre gratuite, API compatible OpenAI (fournisseur remplaçable par variables d'environnement) |
| Hébergement | Render et Aura, région Francfort | offres gratuites, données en Europe |
| Connexion | scrypt et HMAC de la bibliothèque standard | aucune dépendance ajoutée pour un compte unique |

## Lancer en local

Python 3.13.

```bash
python -m venv .venv
.venv/Scripts/activate            # Windows ; source .venv/bin/activate ailleurs
pip install -r requirements-dev.txt
cp .env.example .env              # remplir les valeurs (tableau ci-dessous)
python -m scripts.hash_password   # haché du mot de passe de Bruno, à mettre dans APP_PASSWORD_HASH
uvicorn app.main:app --reload     # http://127.0.0.1:8000
```

| Variable | Rôle |
| --- | --- |
| `DATABASE_URL` | Postgres Render : URL externe en local, URL interne sur le service Render |
| `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, `NEO4J_DATABASE` | instance Neo4j Aura |
| `GROQ_API_KEY`, `LLM_MODEL`, `LLM_BASE_URL` | modèle de langage (par défaut Groq, `openai/gpt-oss-120b`) |
| `STT_MODEL` | facultatif : modèle de la dictée (par défaut `whisper-large-v3-turbo`, même clé) |
| `APP_USER`, `APP_PASSWORD_HASH`, `SESSION_SECRET` | compte de Bruno ; sans les trois, personne ne se connecte |
| `KEEPALIVE_TOKEN` | jeton partagé avec l'Action de réveil quotidien |
| `ASK_LIMIT_PER_CLIENT`, `ASK_LIMIT_GLOBAL`, `LOGIN_LIMIT_PER_CLIENT`, `TRANSCRIPTION_LIMIT_PER_CLIENT`, `SESSION_COOKIE_SECURE` | facultatifs : limites de débit, cookie en HTTP local |

Les ports 5432 (Postgres) et 7687 (Neo4j) doivent être ouverts en sortie : certains réseaux les bloquent.

### Charger les données

Les données du pack ne sont pas versionnées : les placer dans `data/raw/`, puis :

```bash
python -m scripts.load_graph --dry-run        # catalogue : lecture et validation seules
python -m scripts.load_graph                  # écriture dans Neo4j (relançable sans doublon)
python -m scripts.load_quotes --dry-run       # suivi des devis : nettoyage et rapport
python -m scripts.load_quotes                 # écriture dans Postgres (remplace le contenu)
python -m scripts.load_planning --dry-run     # planning des poses
python -m scripts.load_planning
python -m scripts.load_accounting --dry-run   # export comptable
python -m scripts.load_accounting
python -m eval.compare_invoices               # lecture des factures scannées, VLM contre OCR (appels Groq)
python -m scripts.load_invoices --dry-run     # factures lues, contrôlées contre les tarifs
python -m scripts.load_invoices
python -m scripts.load_old_quotes --dry-run   # vieux devis PDF
python -m scripts.load_old_quotes
python -m scripts.load_graph_links --dry-run  # relier clients, devis, chantiers et factures au catalogue (en dernier)
python -m scripts.load_graph_links
python -m scripts.load_graph_links --queries  # les 3 requêtes transverses, en lecture seule
```

### Tests et évaluation

```bash
python -m pytest                 # 808 tests, données fictives et doublures, sans réseau
python -m eval.run_eval          # 10 questions : copilote contre tableur dans le prompt (appels LLM)
python -m eval.time_pre_quotes   # chronométrage des 4 notes de chantier (appels LLM)
```

La même suite tourne dans GitHub Actions (`.github/workflows/tests.yml`) à chaque push et PR vers `develop` et `main`, sans secret. La logique métier (nettoyage, TVA, alertes, chiffrage, contrôles des factures et des vieux devis, connexion) a été écrite tests d'abord.

## Limites

- **Hébergement gratuit** : le service Render s'endort après 15 min sans visite (environ 1 min au réveil) ; le Postgres gratuit expire 30 jours après sa création.
- **Quotas Groq** : `gpt-oss-120b` est limité à 100 requêtes par jour sur l'offre gratuite ; une évaluation complète peut l'épuiser.
- **Copilote contre tableur** : sur un catalogue de 14 produits, le tableur collé dans le prompt répond aussi bien (10/10 contre 9/10). L'apport du copilote est ailleurs : sources contrôlées, TVA décidée par le code, catalogue de taille quelconque.
- **Sources** : une réponse peut lister toutes les majorations consultées, pas seulement celle qui s'applique.
- **Documents** : les factures et les vieux devis sont lus par des scripts locaux ; l'application ne permet pas encore d'en déposer de nouveaux.
- **Pré-devis** : la lecture de la note peut se tromper de produit ou de quantité ; c'est pourquoi la fiche reste un brouillon jusqu'à la validation de Bruno.
- **Comptabilité** : aucune facture ne correspond à un devis du suivi ; signé et facturé ne se comparent que par client.
- **Compte unique**, sans réinitialisation du mot de passe ; limites de débit en mémoire (une seule instance).
- **Écrans** sans tests automatiques : vérifiés à la main dans le navigateur.
- **Graphe** : les requêtes transverses se lancent par script, elles ne sont pas encore affichées à Bruno ; deux de ses articles (FEN-ALU-1V, VB-BOIS) n'ont pas d'équivalent au catalogue.

## Étapes

Une issue GitHub par étape, une branche par issue, une PR vers `develop`, puis `develop` vers `main` (déployé par Render).

| # | Étape | Doc |
| --- | --- | --- |
| 1 | Squelette et déploiement | [docs/etapes/01-squelette-deploiement.md](docs/etapes/01-squelette-deploiement.md) |
| 2 | Graphe du catalogue et TVA | [docs/etapes/02-graphe-referentiel.md](docs/etapes/02-graphe-referentiel.md) |
| 3 | Copilote : questions au catalogue (`/api/ask`) | [docs/etapes/03-agent-ask.md](docs/etapes/03-agent-ask.md) |
| 4 | Nettoyage du suivi des devis (`/api/devis`) | [docs/etapes/04-nettoyage-devis.md](docs/etapes/04-nettoyage-devis.md) |
| 5 | Tableau de bord et planning des poses (`/api/dashboard/*`) | [docs/etapes/05-tableau-de-bord.md](docs/etapes/05-tableau-de-bord.md) |
| 6 | Comptabilité, rapprochement, heures de pose | [docs/etapes/06-compta-planning.md](docs/etapes/06-compta-planning.md) |
| 7 | Alertes (`/api/alertes`) | [docs/etapes/07-alertes-anomalies.md](docs/etapes/07-alertes-anomalies.md) |
| 8 | Évaluation sur 10 questions | [docs/etapes/08-evaluation.md](docs/etapes/08-evaluation.md) |
| 9 | Factures scannées, VLM contre OCR (`/api/factures`) | [docs/etapes/09-factures-scannees.md](docs/etapes/09-factures-scannees.md) |
| 10 | Vieux devis PDF (`/api/devis-anciens`) | [docs/etapes/10-vieux-devis.md](docs/etapes/10-vieux-devis.md) |
| 11 | Pré-devis depuis une note de chantier (`/api/pre-devis`) | [docs/etapes/11-pre-devis.md](docs/etapes/11-pre-devis.md) |
| 12 | Graphe complet : clients, devis, chantiers, factures reliés au catalogue | [docs/etapes/12-graphe-complet.md](docs/etapes/12-graphe-complet.md) |
| #37 | Connexion : compte unique de Bruno (`/api/auth/*`) | [docs/etapes/37-authentification.md](docs/etapes/37-authentification.md) |
| #40 | Tests automatiques dans GitHub Actions | `.github/workflows/tests.yml` |
| #43 | Écrans sans vocabulaire technique | `frontend/` |
