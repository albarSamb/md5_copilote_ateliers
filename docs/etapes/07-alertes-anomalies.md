# Étape 7 — Alertes

Issue : #7 · Branche : `feature/7-alertes`

## Objectif

Prévenir Bruno avant que ça coûte : accord fournisseur qui expire, devis oublié, taux de TVA réduit à justifier, pose qui dérape. Les alertes sont calculées à chaque ouverture à partir des données déjà chargées (aucune table nouvelle) ; la date de référence est le jour même.

## Règles

Fonctions pures dans `app/domain/alerts.py`, seuils en constantes nommées (`AGREEMENT_NOTICE_DAYS = 30`, `QUOTE_FOLLOW_UP_DAYS = 10`, `OVERRUN_RATIO = 0,20`).

| Règle | Se déclenche si | Source |
| --- | --- | --- |
| `accord_expire` | accord inactif ou date de fin passée | graphe (accords fournisseurs) |
| `accord_bientot_expire` | accord en vigueur qui finit dans moins de 30 jours (le jour de fin compte 0 jour) | graphe |
| `devis_a_relancer` | statut envoyé, relancé ou en attente, devis de plus de 10 jours ; âge compté depuis la date du devis (le suivi n'a pas de date de dernière relance) ; devis sans date ignoré | suivi des devis |
| `tva_reduite_sans_rge` | TVA 5,5 % sans mention RGE dans le suivi, quel que soit le statut : **point à vérifier** (attestation), pas une erreur prouvée | suivi des devis |
| `pose_depassement` | heures réelles > heures prévues + 20 % (exactement +20 % : pas d'alerte) | planning des poses |
| `pose_sans_heures_reelles` | pose antérieure à aujourd'hui sans heures réelles | planning des poses |
| `prix_facture_au_dessus_tarif` | ligne de facture fournisseur à plus de 5 % au-dessus du tarif d'achat (ajoutée à l'étape 9) | factures scannées |
| `tva_reduite_sans_attestation` | vieux devis à 5,5 % dont l'attestation de TVA réduite n'est pas fournie (ajoutée à l'étape 10) | vieux devis PDF |
| `tva_reduite_client_non_particulier` | vieux devis à TVA réduite pour un client non particulier (ajoutée à l'étape 10) | vieux devis PDF |

Chaque alerte donne sa règle, la donnée qui l'a déclenchée (`ref` : fournisseur, n° de devis, ligne du planning), un message en français et les valeurs comparées (`facts`).

« Accord non appliqué sur une facture » a été remplacée à l'étape 9 par l'écart au tarif : aucune facture ne vient d'un fournisseur sous accord. « Devis à 5,5 % sans attestation » au sens strict est traitée sur les vieux devis PDF à l'étape 10.

## Route

`GET /api/alertes` : date de référence, total, groupes dans l'ordre du tableau ci-dessus (règle, libellé, nombre, alertes). Graphe injoignable ou non configuré : les autres alertes sont renvoyées et `unavailable_sources` vaut `["graphe"]`. Base absente ou tables non chargées : 503.

## Vérification sur les données réelles (18/12/2026)

Fichiers réels chargés dans une base SQLite en mémoire (le port Postgres était bloqué sur le réseau du poste), accords lus dans le classeur du référentiel :

| Règle | Alertes | Exemple |
| --- | --- | --- |
| Accords expirés | 1 | Millet Portes & Fenêtres, fin le 30/06/2026 |
| Accords qui expirent | 4 | Bubendorff, fin le 31/12/2026, dans 13 jours |
| Devis à relancer | 30 | D2026-015 (Copro. Résidence du Lac, 18 240 € HT) du 06/01/2026, 346 jours, en attente |
| TVA 5,5 % sans mention RGE | 20 | dont 5 devis signés |
| Dépassements > 20 % | 32 | pose du 07/01/2026 chez Mme Pasquier : 12 h au lieu de 8 h (+50 %) |
| Poses sans heures réelles | 17 | pose du 05/01/2026 chez SCI Les Tilleuls (16 h prévues) |
| **Total** | **104** | |

Les 30 devis ouverts ont tous plus de 10 jours (le plus récent : 29 jours) ; 32 dépassements et 17 poses sans réel sont cohérents avec l'étape 6 (42 dépassements au total, dont 32 au-delà de 20 % ; 17 poses sans réel).

Écran vérifié dans le navigateur (serveur local sur cette base SQLite, graphe injoignable) : 99 alertes, message « Source injoignable : le graphe (accords fournisseurs) ; ses alertes manquent », groupes dépliables, aucune erreur JavaScript (seuls `/api/health` 503, graphe absent, et `favicon.ico` 404).

## Écran « Alertes »

Entrée du menu (auparavant grisée). Un groupe par règle avec son nombre ; les groupes de 10 alertes ou moins sont dépliés ; chaque alerte affiche son message et sa référence.

## Fichiers

| Fichier | Rôle |
| --- | --- |
| `app/domain/alerts.py` | règles (fonctions pures), seuils, libellés |
| `app/alert_queries.py` | lecture des devis et des poses |
| `app/routers/alertes.py` | route, lecture des accords dans le graphe, mode dégradé |
| `frontend/` | vue « Alertes » |

## Tests

`python -m pytest -q` → 510 passed.

- `test_alerts.py` : écrit avant le code (spécification validée) ; seuils, bornes (30 jours, 10 jours, +20 %, aujourd'hui), ordres de tri, listes vides ;
- `test_alerts_api.py` : route sur le jeu du tableau de bord (8 alertes vérifiables à la main), graphe non configuré ou en erreur, données vides, base absente ou non chargée.

## Limites

- Alertes recalculées à chaque ouverture, sans historique ni « alerte traitée ».
- L'âge d'un devis part de sa date d'émission, faute de date de dernière relance.
- La règle TVA 5,5 % ne voit que la mention « RGE » du suivi, pas l'attestation elle-même.
- Pas de notification (mail, SMS) : Bruno consulte l'écran.
