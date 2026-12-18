# Étape 2 — Graphe du référentiel et règles de TVA

Issue : #2 · Branche : `feature/2-graphe-referentiel`

## Objectif

Charger le référentiel officiel (`2-Referentiels-Ateliers-Michel.xlsx`) dans Neo4j et exposer en lecture les produits, le taux de TVA applicable et les accords fournisseurs. Ces routes serviront d'outils à l'agent de l'étape 3 : le taux de TVA est calculé par le code, jamais par le LLM, et chaque réponse cite sa source réglementaire.

## Modèle du graphe

```
(:Produit {ref, designation, prix_achat_ht, coef_marge, prix_vente_base_ht,
           temps_pose_h, taux_horaire_ht, perf_valeur, perf_indicateur, source})
   -[:APPARTIENT_A]->(:Categorie {nom})
   -[:FOURNI_PAR]->(:Fournisseur {nom})-[:A_NEGOCIE]->(:AccordCadre {actif, remise_pct, date_fin})
(:RegleTVA {code, libelle, taux, seuil, mention, source})-[:S_APPLIQUE_A]->(:Categorie)
(:Majoration {code, pct_temps_pose, condition, mention, source})
```

Chargé le 18/12/2026 : 14 produits, 7 catégories, 6 fournisseurs, 5 accords, 6 règles TVA, 3 majorations.

## Fichiers

| Fichier | Rôle |
| --- | --- |
| `app/domain/parsing.py` | Lecture des valeurs au format français (`"1 470,00 €"`, `"2,5 h"`, `"5,5%"`, `"Oui"`) |
| `app/domain/catalog.py` | Lignes Excel → produits, accords, règles TVA, majorations |
| `app/domain/vat.py` | Taux de TVA applicable (seuils et taux en constantes nommées) |
| `app/domain/agreements.py` | Accord en vigueur à une date donnée |
| `app/ingest/excel.py`, `app/ingest/referentiel.py` | Lecture du classeur, contrôles de cohérence |
| `app/graph/loader.py`, `scripts/load_graph.py` | Écriture dans Neo4j (contraintes d'unicité + `MERGE`) |
| `app/graph/queries.py`, `app/routers/referentiel.py` | Requêtes Cypher de lecture et routes `/api/referentiel/*` |

## Pièges du référentiel et choix

- **Colonne `Coef_Uw_Thermique`** : son titre dit Uw, mais la feuille `Regles_RGE_2026` montre que c'est un Ud pour les portes et un Delta R pour les volets. Le chargeur la stocke en `perf_valeur` + `perf_indicateur` (Uw, Ud, DeltaR, ou rien pour l'agencement).
- **Volet `VR-SOLAIRE-BUB-08`** : Delta R = 0,22, la règle exige > 0,22 → non éligible, TVA 10 %.
- **Règles 07 à 09** : ce sont des majorations de temps de pose ; le « 5,5 % » de leur ligne n'est pas une règle de TVA. Elles sont chargées comme `Majoration`.
- **Correspondance catégorie → règle** (absente de l'Excel, déduite des libellés des règles) : fenêtres et portes-fenêtres → RGE-FEN-01, baies → RGE-BAIE-02, portes d'entrée → RGE-PORTE-03, volets → RGE-VOLET-04, agencement → TVA-NEUF-AGENC-06.
- **Ordre de décision** : agencement, logement de moins de 2 ans ou local professionnel → 20 % ; seuil RGE atteint → 5,5 % ; sinon → 10 %.
- **Alertes** : « Sw à vérifier » pour les fenêtres (donnée absente du référentiel) ; « attestation TVA du client » pour tout taux réduit.
- **Cohérence** : le chargement échoue si les taux de l'Excel diffèrent de ceux du code, ou en cas de référence en double.
- **Fournisseur « Atelier Michel (Fabrication) »** : valeur d'origine de l'Excel, désigne la fabrication dans l'atelier de Bruno (pas de fournisseur externe, donc pas d'accord).

## Routes

| Route | Rôle |
| --- | --- |
| `GET /api/referentiel/produits?q=&limit=` | Recherche (référence, désignation, catégorie, fournisseur) |
| `GET /api/referentiel/produits/{ref}` | Fiche produit, 404 si inconnu |
| `GET /api/referentiel/produits/{ref}/tva?dwelling_over_2_years=&usage=` | Taux, règle, mention, source, alertes (`usage` : `residential` ou `professional`) |
| `GET /api/referentiel/accords?date=` | Accords avec `in_force` à la date donnée (aujourd'hui par défaut) |

Neo4j indisponible → `503 {"detail": "Neo4j indisponible"}`.

## Charger le graphe

```bash
python -m scripts.load_graph --dry-run   # lit et valide sans écrire
python -m scripts.load_graph             # écrit dans Neo4j (settings du .env)
```

## Tests

`python -m pytest` → `132 passed`. Les tests de TVA, de lecture des valeurs et d'accords ont été écrits avant le code ; le chargeur et les routes sont testés avec des doublures, sans Neo4j réel.

## Preuves (18/12/2026)

- Chargement lancé deux fois : mêmes comptes de nœuds et de relations (pas de doublon).
- `GET /api/referentiel/produits/VR-SOLAIRE-BUB-08/tva?dwelling_over_2_years=true&usage=residential` → `rate 10.0`, `TVA-RENO-STD-05`, source `CGI Art. 279-0 bis`.
- `GET /api/referentiel/produits/KL-FEN-ALU-01/tva?...` → `rate 5.5`, `RGE-FEN-01`, alertes Sw et attestation.
- `GET /api/referentiel/accords?date=2026-12-18` → Millet `in_force: false`, les 4 autres `true`.

## Limites

- Le référentiel ne contient pas le facteur solaire Sw : l'éligibilité des fenêtres reste à confirmer (alerte).
- Recherche par sous-chaîne, sensible aux accents ; les références écrites autrement dans les tableurs de Bruno seront rapprochées à l'étape #12.
- Routes sans authentification (données fictives) ; les prix d'achat et marges seraient à protéger avec de vraies données.
- Date « aujourd'hui » des accords : date du serveur (UTC).
