# Étape 6 — Comptabilité, rapprochement avec les devis, heures de pose

Issue : #6 · Branche : `feature/6-compta`

## Objectif

Charger l'export comptable du cabinet, signaler ses écritures incohérentes, comparer ce que Bruno a signé, facturé et encaissé, et mesurer l'écart entre heures de pose prévues et réelles.

## Source

`export_compta_2026_cabinet.csv` (dossier `02-Comptabilite`) : encodage latin-1, séparateur `;`, décimales à virgule, dates AAAAMMJJ, ligne 1 = bandeau « DONNÉES FICTIVES », ligne 2 = en-têtes (`JournalCode;EcritureDate;CompteNum;CompteLib;PieceRef;EcritureLib;Debit;Credit`). 219 écritures : 85 ventes (VE, compte 706), 86 achats (AC, compte 607), 48 banque (BQ, compte 512).

## Constat : les factures ne viennent pas des devis du suivi

| Contrôle | Résultat |
| --- | --- |
| Total facturé (706) / total des devis signés | 408 199,30 € / 157 238 € HT |
| Facture de même montant qu'un devis (± 0,02 €), sous 7 hypothèses : HT, TTC 5,5 %, 10 %, 20 %, TTC au taux du devis, acompte 30 %, solde 70 % | **0 correspondance** |
| Clients dont le facturé dépasse le total de **tous** leurs devis | 4 (ex. SCI Les Tilleuls : 35 454 € facturés, 13 170 € de devis) |

Le rapprochement facture ↔ devis est donc impossible ; il se fait **par client** (signé, facturé, écart), sans conclure qu'une facture règle un devis. L'hypothèse « montants des devis HT » (étape 4) n'est ni confirmée ni infirmée par la comptabilité ; seul indice concordant : le compte 706 enregistre par convention des montants HT.

## Règles de lecture

| Élément | Lecture |
| --- | --- |
| Date `20261022` | 22/10/2026 ; autre format → écriture rejetée avec son motif |
| Montant `7525,08` | 7 525,08 € ; vide → pas de montant |
| Journal | `VE`, `AC` ou `BQ` ; autre → écriture rejetée |
| Client d'une vente | libellé après « Fact » (`Fact Mme Pasquier`), normalisé comme les clients des devis |

## Anomalies (écritures gardées, listées, exclues de toutes les sommes)

| Code | Règle |
| --- | --- |
| `debit_et_credit` | débit et crédit renseignés sur la même ligne |
| `montant_absent` | ni débit ni crédit |
| `avoir_au_debit` | achat dont le libellé contient « avoir », passé au débit (un avoir fournisseur se passe au crédit) |
| `sens_douteux` | vente au débit ; en banque (512, débit = entrée d'argent) : sortie connue (URSSAF, loyer atelier, carburant, frais bancaires) au débit, ou virement client au crédit |
| `libelle_incertain` | libellé contenant « ? » (`VIR CLIENT ?`) |
| `client_inconnu` | vente sans client lisible après « Fact » |

## Indicateurs

| Indicateur | Définition |
| --- | --- |
| CA facturé | somme des crédits des ventes (706) sans anomalie |
| Encaissé identifié | somme des virements clients (`VIR CLIENT`) au débit de la banque, sans anomalie ; les lignes de banque ne nomment pas le client : pas de rattachement à une facture |
| Rapprochement par client | devis signés HT, CA facturé, nombre de factures, écart (facturé − signé) ; clients ayant du signé ou du facturé |
| Heures de pose | heures prévues de toutes les poses ; sur les poses qui ont des heures réelles : prévues, réelles, écart, nombre et heures de dépassement (réel > prévu) ; poses sans heures réelles comptées à part |

## Chargement

`python -m scripts.load_accounting --dry-run` lit et contrôle sans écrire ; sans l'option, il remplace les tables `ecritures`, `ecriture_anomalies` et `ecritures_rejetees` en une transaction (les autres tables ne sont pas touchées). Fichier limité à 5 Mo.

Fichier réel : 219 lignes lues, 219 écritures (AC 86, BQ 48, VE 85), 0 rejet ; 64 écritures en anomalie, 69 motifs (une écriture peut en avoir deux) : `avoir_au_debit` 28, `debit_et_credit` 10, `libelle_incertain` 8, `montant_absent` 9, `sens_douteux` 14. Relu dans Postgres (Render) : `ecritures` 219, `ecriture_anomalies` 69, `ecritures_rejetees` 0.

## Vérification des indicateurs (base Render, 18/12/2026)

| Indicateur | Valeur | Contrôle |
| --- | --- | --- |
| Signé | 157 238 € HT | identique au tableau de bord ; somme des 12 clients du rapprochement = 157 238 € |
| Facturé | 408 199,30 €, 85 factures | identique à la lecture à blanc (85 ventes sans anomalie) |
| Encaissé identifié | 18 455,62 €, 4 virements | REL5 2 518,08 + REL24 3 434,41 + REL59 3 787,42 + REL77 8 715,71 ; les 14 autres `VIR CLIENT` portent une anomalie (3 débit et crédit, 3 libellé « ? », 3 au crédit, 5 sans montant) |
| Heures de pose | 1 094 h prévues, 109 poses | identique à l'étape 5 |
| Écart réel − prévu | 1 005 − 908 = +97 h, sur 92 poses | 17 poses sans heures réelles, hors écart |
| Dépassements | 42 poses, 124 h | — |

## Routes

| Route | Rôle |
| --- | --- |
| `GET /api/dashboard/rapprochement` | signé, facturé, encaissé identifié ; tableau par client (signé HT, facturé, factures, écart) |
| `GET /api/dashboard/heures` | heures de pose (indicateur ci-dessus) |
| `GET /api/compta/qualite` | écritures et écritures en anomalie, détail par motif (ligne du fichier, journal, pièce, libellé, débit, crédit), lignes rejetées |

Base absente ou tables non chargées : 503.

## Écrans

- **Comptabilité** (nouvelle entrée du menu) : tuiles signé / facturé / encaissé identifié, avec la définition au survol ; texte expliquant pourquoi les factures ne se rattachent pas aux devis ; tableau par client ; écritures à vérifier avec le cabinet, regroupées par motif (dépliables).
- **Tableau de bord** : carte « Heures de pose sur l'année » (prévues, réel / prévu, écart, dépassements, réel non saisi).

Vérifié dans le navigateur sur le serveur local branché sur la base Render : chiffres identiques à l'API, somme des signés par client = 157 238 €, motif « sens douteux » déplié (14 lignes : 3 `VIR CLIENT ?` au crédit, 11 sorties de banque au débit), aucune erreur JavaScript (seul `favicon.ico` répond 404, comme avant).

## Fichiers

| Fichier | Rôle |
| --- | --- |
| `app/domain/accounting.py` | lecture du CSV et règles d'anomalie (fonctions pures) |
| `app/ingest/accounting.py`, `scripts/load_accounting.py` | lecture du fichier, chargement, rapport `--dry-run` |
| `app/db_load.py` | tables `ecritures`, `ecriture_anomalies`, `ecritures_rejetees` |
| `app/accounting_queries.py` | rapprochement et qualité |
| `app/dashboard_queries.py` | heures de pose |
| `app/routers/dashboard.py`, `app/routers/compta.py` | routes |
| `frontend/` | vue « Comptabilité », carte « Heures de pose » |

## Tests

`python -m pytest -q` → 488 passed.

- `test_accounting.py` et `test_reconciliation.py` : écrits avant le code (spécification validée) ; 15 écritures fictives couvrant chaque motif, avec des sommes vérifiables à la main ;
- `test_accounting_load.py` : lecture d'un fichier latin-1, fichier absent, chargement relançable, script `--dry-run`, base absente ;
- `test_compta_api.py` : les trois routes, tables non chargées et base absente (503).

## Limites

- Aucune facture ne se rattache à un devis : la comparaison n'est faite que par client, et l'écart ne dit pas ce qui reste à facturer.
- Les virements reçus ne nomment pas le client : l'encaissé n'est pas réparti par client ni rapproché des factures.
- Les écritures en anomalie sont signalées, jamais corrigées : les sommes les excluent, elles sont donc des minimums.
- L'hypothèse HT des devis reste non confirmée par la comptabilité.
- Le front n'a pas de tests automatiques : vérifié à la main dans le navigateur.
