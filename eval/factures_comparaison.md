# Factures scannées : VLM contre OCR classique — 18/12/2026

Généré par `python -m eval.compare_invoices` : ne pas modifier à la main.

VLM : `qwen/qwen3.8-27b` (Groq). OCR : `rapidocr-onnxruntime` + remise en forme par position (`app/ingest/invoices.py`). Vérité terrain : `eval/factures_verite.json`.

| Lecteur | Champs justes | En-tête | Totaux | Mentions | Références | Quantités | Prix unitaires | Temps moyen |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| VLM | 99/99 | 18/18 | 18/18 | 6/6 | 19/19 | 19/19 | 19/19 | 13.8 s |
| OCR | 79/99 | 18/18 | 17/18 | 6/6 | 19/19 | 0/19 | 19/19 | 2.3 s |

## Champs faux

- **20260156 · VLM** : aucun
- **20260156 · OCR** : ligne 1 quantité (attendu 6, lu None), ligne 2 quantité (attendu 6, lu None), ligne 3 quantité (attendu 7, lu None)
- **20260452 · VLM** : aucun
- **20260452 · OCR** : TVA (attendu 1963.64, lu None), ligne 1 quantité (attendu 2, lu None), ligne 2 quantité (attendu 8, lu None), ligne 3 quantité (attendu 6, lu None), ligne 4 quantité (attendu 4, lu None), ligne 5 quantité (attendu 3, lu None)
- **20260256 · VLM** : aucun
- **20260256 · OCR** : ligne 1 quantité (attendu 1, lu None), ligne 2 quantité (attendu 8, lu None), ligne 3 quantité (attendu 6, lu None)
- **20260569 · VLM** : aucun
- **20260569 · OCR** : ligne 1 quantité (attendu 8, lu None), ligne 2 quantité (attendu 1, lu None), ligne 3 quantité (attendu 4, lu None)
- **20260392 · VLM** : aucun
- **20260392 · OCR** : ligne 1 quantité (attendu 6, lu None), ligne 2 quantité (attendu 3, lu None)
- **20260695 · VLM** : aucun
- **20260695 · OCR** : ligne 1 quantité (attendu 4, lu None), ligne 2 quantité (attendu 7, lu None), ligne 3 quantité (attendu 7, lu None)
