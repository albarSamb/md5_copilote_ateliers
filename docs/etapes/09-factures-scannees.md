# Étape 9 — Factures fournisseurs scannées (VLM contre OCR)

Issue : #9 · Branche : `feature/9-factures`

## Objectif

Lire les 6 factures fournisseurs scannées (`03-Factures-fournisseurs-scannees/`), contrôler ce qui est facturé contre les tarifs d'achat de Bruno et comparer deux lecteurs : un modèle de vision (VLM) et un OCR classique.

## Lecture

`app/ingest/invoices.py`. Image contrôlée avant lecture : existence, type `.jpg`, `.jpeg` ou `.png`, taille de 5 Mo au plus.

- **VLM** : `qwen/qwen3.8-27b` sur Groq (le seul modèle de la clé qui lit les images). Le prompt demande de recopier les valeurs imprimées en JSON, sans rien calculer. La réponse est validée par un schéma pydantic ; une réponse inutilisable lève `InvoiceReadError`.
- **OCR** : `rapidocr-onnxruntime` (dépendance de dev, scripts locaux seulement). Le tableau est reconstitué d'après la position des zones de texte : colonnes repérées par leurs titres, lignes associées par rang, car le scan est penché.

Les scans sont lus en local par `python -m eval.compare_invoices`, qui enregistre les deux lectures dans `eval/factures_extraites.json`. L'application déployée ne lit pas d'image : elle sert ce qui a été chargé.

## Contrôles

Fonctions pures dans `app/domain/invoices.py`, spécifiées par `tests/test_invoices.py`.

| Code | Se déclenche si |
| --- | --- |
| `champ_absent` | fournisseur, numéro, date, total HT, taux de TVA, TVA ou TTC illisible |
| `aucune_ligne` / `ligne_incomplete` | aucune ligne lue, ou quantité ou prix absent |
| `total_ht_incoherent`, `tva_incoherente`, `ttc_incoherent` | écart de plus de 0,01 € avec le recalcul |
| `reference_inconnue` | référence absente des tarifs de Bruno, après normalisation (`PF PVC` = `PF-PVC` = `PFPVC`) |
| `prix_au_dessus_tarif` | prix unitaire HT supérieur de plus de 5 % au prix d'achat du tarif |
| `mention_avoir` / `mention_paiement` | mention manuscrite « avoir » ou « payé » |
| `date_paiement_incoherente` | date de paiement notée antérieure à la date de facture |

La règle « accord fournisseur non appliqué » (#7) ne peut jamais se déclencher : aucune facture ne vient d'un fournisseur sous accord (K-Line, Deceuninck, Bubendorff, Somfy, Millet). Elle est remplacée par l'écart au tarif.

Le code `prix_au_dessus_tarif` alimente la règle d'alerte `prix_facture_au_dessus_tarif` de `/api/alertes`.

## VLM contre OCR

Vérité terrain saisie à la main depuis les images : `eval/factures_verite.json`. Le résultat complet est dans `eval/factures_comparaison.md`.

| Lecteur | Champs justes | Quantités | Totaux | Temps moyen |
| --- | --- | --- | --- | --- |
| VLM qwen3.8-27b | 99/99 | 19/19 | 18/18 | 13,8 s |
| OCR rapidocr | 79/99 | 0/19 | 17/18 | 2,3 s |

L'OCR lit les références, les prix et les mentions, mais aucune quantité : la colonne « Qté » n'est pas reconnue. Il lit aussi une TVA « 196364 » au lieu de « 1 963,64 ».

Le temps du VLM inclut 4 attentes après des réponses 429 de Groq (quota) : le temps d'une lecture seule est d'environ 2 s (sondage sur FA4288).

Conclusion : le VLM est retenu pour le chargement (`--reader vlm` par défaut).

## Résultat sur les 6 factures (lecture VLM)

9 anomalies :
- 4 prix au-dessus du tarif : PF-PVC facturé de +6,5 % à +8,7 % sur 3 factures, et FEN-ALU-1V à +9,8 % ;
- 2 avoirs mentionnés ;
- 2 paiements mentionnés ;
- 1 date de paiement incohérente : paiement noté le 12/03, sur une facture du 01/09/2026.

Tous les totaux sont cohérents avec les lignes.

## Données

| Table | Contenu |
| --- | --- |
| `factures_fournisseurs` | une ligne par facture : en-tête, totaux, total HT recalculé, mentions |
| `facture_lignes` | lignes, avec tarif correspondant et écart en % |
| `facture_anomalies` | anomalies, dans l'ordre du contrôle |
| `facture_comparaison` | scores VLM et OCR par famille de champs |

`GET /api/factures` renvoie les factures, avec leurs lignes et anomalies, et la comparaison. Base absente ou tables non chargées : 503. Écran : onglet « Factures fournisseurs ».

## Commandes

```bash
python -m eval.compare_invoices            # lit les 6 scans (6 appels VLM) et écrit la comparaison
python -m eval.compare_invoices --rescore  # recalcule les scores sans relire les scans
python -m scripts.load_invoices --dry-run  # contrôles et rapport, sans écrire
python -m scripts.load_invoices            # écriture dans Postgres (relançable, remplace le contenu)
```

## Limites

- 6 factures seulement : la comparaison montre une tendance, pas une mesure.
- La vérité terrain a été saisie à la main, par une seule personne.
- Une facture peut contenir une erreur de lecture du VLM non détectée si ses totaux restent cohérents.
