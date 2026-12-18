# Étape 12 — Relier tout dans le graphe

Issue : #12 · Branche : `feature/12-graphe-complet`

## Objectif

Relier dans Neo4j les clients, devis, chantiers et factures de Bruno au catalogue (produits, fournisseurs, accords, règles), pour répondre à des questions qui traversent ces données.

## Deux mondes à relier

- **Catalogue** (étape 2) : 14 produits de fabricants (K-Line, Deceuninck, Bubendorff…), leurs accords, règles de TVA et majorations.
- **Tarifs de Bruno** (étape 4) : 8 articles achetés chez 3 distributeurs (KPRO, FenêtrAlu, Menuiz'Ouest). Ce sont eux qu'on retrouve dans les devis, les poses et les factures.

Table de correspondance validée avec Bruno le 18/12/2026 (`ARTICLE_TO_PRODUCT`, `app/domain/graph_links.py`) :

| Article de Bruno | Produit du catalogue |
| --- | --- |
| FEN-PVC-2V | PVC-FEN-CONF-04 |
| PF-PVC | PVC-PORTE-FEN-05 |
| BAIE-ALU-240 | KL-BAIE-ALU-02 |
| PE-ALU | KL-PORTE-ALU-03 |
| VR-ELEC | VR-ELEC-SOMFY-09 |
| FEN-BOIS-2V | BOIS-FEN-CHENE-06 (chêne, fabriqué à l'atelier) |
| FEN-ALU-1V, VB-BOIS | aucun équivalent au catalogue |

## Modèle

![Modèle du graphe](../img/graphe-modele.svg)

| Nœud | Clé | Vient de |
| --- | --- | --- |
| `Client` | `cle` | `clients`, et les clients du planning sans devis |
| `Devis` | `numero` | `devis` |
| `Article` | `ref` | `tarifs_perso` |
| `Distributeur` | `nom` | fournisseur des tarifs et des factures |
| `Chantier` | `cle` = client + ville | `poses` |
| `Facture` | `fichier` | `factures_fournisseurs` |

Liens : `(Devis)-[:POUR]->(Client)`, `(Devis)-[:PREVOIT {lignes}]->(Article)`, `(Article)-[:ACHETE_CHEZ]->(Distributeur)`, `(Article)-[:CORRESPOND_A]->(Produit)`, `(Chantier)-[:CHEZ]->(Client)`, `(Chantier)-[:POSE {poses, heures_prevues, heures_prevues_mesurees, heures_reelles}]->(Article)`, `(Facture)-[:EMISE_PAR]->(Distributeur)`, `(Facture)-[:FACTURE {quantite, prix_unitaire_max_ht, ecart_max_pct}]->(Article)`.

Exemple autour d'un client (M. Drouet) :

![Exemple autour d'un client](../img/graphe-exemple-client.svg)

## Chargement

- `app/domain/graph_links.py` : lignes Postgres → nœuds et liens (fonctions pures, tests écrits d'abord). Ce qui ne peut pas être relié est écarté et signalé.
- `app/graph/links_loader.py` : écriture Cypher. Les nœuds de l'étape 12 sont supprimés puis réécrits dans une seule transaction : relancer ne duplique rien, un échec garde le graphe précédent. Les nœuds du catalogue ne sont jamais modifiés.
- `python -m scripts.load_graph_links --dry-run` : lecture et rapport ; sans `--dry-run`, écriture. Refus d'écrire si un produit de la table manque au catalogue.
- À lancer après les chargements Postgres (étapes 4 à 9) et le catalogue (étape 2).

Chargé le 18/12/2026 : 12 clients, 95 devis (175 liens vers les articles), 8 articles (6 reliés au catalogue), 3 distributeurs, 69 chantiers (99 liens de pose), 6 factures (19 liens), 0 ligne écartée. Catalogue inchangé : 14 produits, 6 fournisseurs, 5 accords.

## Requêtes transverses

`app/graph/cross_queries.py`, lancées par `python -m scripts.load_graph_links --queries` (lecture seule).

1. **Devis ouverts touchés par un accord inactif ou qui finit dans 30 jours.** Statut envoyé, en attente, relancé, à refaire ou absent ; les devis signés et perdus sont exclus. Au 18/12/2026 : 49 devis (75 lignes devis × article), car les accords K-Line, Deceuninck et Somfy/Bubendorff finissent tous le 31/12/2026. L'accord Millet, inactif, ne touche aucun devis (le FEN-BOIS-2V correspond au chêne fabriqué à l'atelier).
2. **Articles facturés au-dessus du tarif de Bruno (plus de 5 %, seuil de l'alerte factures), avec les chantiers où ils sont posés.** 4 lignes : FEN-ALU-1V chez Menuiz'Ouest +9,8 % ; PF-PVC chez KPRO +8,7 % et +6,5 %, chez Menuiz'Ouest +8,5 %.
3. **Poses plus longues que prévu, par chantier et article**, sur les seules poses dont les heures réelles sont connues. 40 couples chantier × article, de +1 h à +4 h ; par exemple la baie BAIE-ALU-240 (KL-BAIE-ALU-02) chez la Copro. Résidence du Lac à Avrillé : 12 h prévues, 16 h réelles.

## Tests

- `tests/test_graph_links.py` (27) : correspondance, distributeurs, regroupements, lignes écartées, entrées vides.
- `tests/test_graph_links_load.py` (19) : écriture Cypher avec un double (suppression limitée aux nœuds de l'étape, pas de `CREATE`, ordre des écritures), requêtes avec un faux pilote, lecture Postgres sur SQLite, refus d'écrire si le catalogue est incomplet.
- Les 12 requêtes Cypher ont été vérifiées sur Aura avec `EXPLAIN` (analyse sans exécution) avant l'écriture.

## Limites

- Les requêtes ne sont pas affichées dans l'interface : trop techniques pour Bruno en l'état. Elles servent au script et à la démonstration.
- Un chantier = un client dans une ville : deux chantiers du même client dans la même ville sont confondus.
- La requête 2 liste tous les chantiers où l'article est posé, pas seulement ceux livrés par cette facture (les factures ne citent pas de chantier).
