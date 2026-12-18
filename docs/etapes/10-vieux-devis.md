# Étape 10 — Vieux devis PDF

Issue : #10 · Branche : `feature/10-vieux-devis`

## Objectif

Lire les 5 anciens devis PDF (`04-Devis-anciens/`) et contrôler ce qui a été imprimé contre le suivi des devis et les tarifs de Bruno. Les deux règles de TVA réduite complètent les alertes de #7.

## Lecture

`app/ingest/old_quotes.py`. Les PDF contiennent du texte : `pypdf` (dépendance de dev, scripts locaux seulement) suffit, sans OCR ni modèle. Fichier contrôlé avant lecture : existence, type `.pdf`, taille de 2 Mo au plus, PDF lisible.

Le texte est découpé ligne par ligne : numéro, client et ville, lignes `quantité x désignation montant €`, pose, totaux, mention d'attestation. Un montant n'accepte que des groupes de milliers (`9 520.00`) : dans `Baie coulissante alu 240 9 520.00 €`, le `240` reste dans la désignation (test de non-régression dans `tests/test_old_quote_ingest.py`).

## Contrôles

Fonctions pures dans `app/domain/old_quotes.py`, spécifiées par `tests/test_old_quotes.py`. Pas de tolérance : un devis imprimé est juste au centime ou faux.

| Code | Se déclenche si |
| --- | --- |
| `numero_illisible`, `numero_format_inconnu` | pas de numéro, ou format hors suivi (`DV90`) ; `D98` est lu comme `D2026-098` |
| `numero_absent_du_suivi` | numéro inconnu du suivi des devis |
| `numero_en_conflit` | même numéro dans le suivi pour un autre client ou un autre total HT |
| `fichier_autre_client` | le nom du fichier ne contient pas le nom du client imprimé |
| `aucune_ligne`, `ligne_incomplete` | aucune ligne lue, ou quantité ou montant absent |
| `designation_hors_tarif`, `prix_different_du_tarif` | désignation absente des tarifs, ou prix unitaire différent du prix de vente |
| `pose_non_chiffree` | ligne de pose sans montant (`Pose incluse ? -`) |
| `total_ht_incoherent`, `tva_incoherente`, `ttc_incoherent` | total imprimé différent du recalcul |
| `tva_reduite_sans_attestation` | TVA 5,5 % alors que l'attestation de TVA réduite n'est pas fournie |
| `tva_reduite_client_non_particulier` | TVA réduite pour une mairie, une commune, une SARL, une SAS, une société ou une entreprise |

Les deux derniers codes sont aussi deux règles de `/api/alertes`.

## Chargement et API

- `python -m scripts.load_old_quotes --dry-run` : lecture, contrôle et rapport ; sans `--dry-run`, écriture dans Postgres (tables `devis_anciens`, `devis_ancien_lignes`, `devis_ancien_anomalies`, remplacées en une transaction).
- `GET /api/devis-anciens` : devis lus, lignes et anomalies.

## Résultat sur les 5 devis

15 anomalies, dont :
- 5 fichiers nommés d'après un autre client que celui du devis ;
- 2 numéros au format inconnu (`DV90`, `DV31`), 2 absents du suivi (`D2026-099`, `D98`), 1 en conflit (`D2026-018`, déjà attribué à un autre client) ;
- 2 devis à 5,5 % sans attestation, 1 devis à 10 % pour une mairie ;
- 1 TTC faux d'un centime, 1 pose non chiffrée.

Toutes les lignes correspondent aux prix de vente des tarifs.
