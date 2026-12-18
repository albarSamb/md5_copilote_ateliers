# Pré-devis sur les 4 notes de chantier — 18/12/2026

Généré par `python -m eval.time_pre_quotes` : ne pas modifier à la main.

Modèle de lecture : `openai/gpt-oss-20b`. Chiffrage par le code (référentiel du graphe). Temps mesuré : lecture de la note + chiffrage, hors relecture de Bruno. Référence : 75 min par devis saisi à la main (kit).

| Note | Client | Ouvrages | Chiffrés | Total HT | Total TTC | Points à confirmer | Temps |
| --- | --- | --- | --- | --- | --- | --- | --- |
| note_01 | Gaudin | 3 | 3 | 4 724,00 € | 4 983,82 € | 7 | 2.4 s |
| note_02 | Pasquier | 1 | 1 | 2 246,00 € | — | 5 | 2.2 s |
| note_03 | SCI Tilleuls | 2 | 1 | 13 500,00 € | — | 7 | 5.8 s |
| note_04 | Rouxel | 2 | 1 | 2 250,00 € | — | 6 | 24.9 s |

## note_01

- baie 240 alu RAL 7016 (anthracite) remplace ancienne bois, dépose ok → `KL-BAIE-ALU-02` × 1.0 : 1 717,50 €
- fenêtre 2v pvc blanc 115x125 env. → `PVC-FEN-CONF-04` × 1.0 : 545,00 €
- 3 VR élec, motorisation somfy demandée → `VR-ELEC-SOMFY-09` × 3.0 : 2 461,50 €
- Contexte : logement > 2 ans True, usage residential, majorations aucune
- À confirmer : Confirm dimensions for baie 240 (reference 215x210).
- À confirmer : Confirm if dépose ok means full removal of old.
- À confirmer : Confirm dimensions for fenêtre 115x125 vs reference 125x120.
- À confirmer : Confirm color of fenêtre (pvc blanc).
- À confirmer : Confirm motorisation somfy required.
- Alerte du chiffrage : Taux réduit : attestation TVA du client à obtenir avant facturation.
- Alerte du chiffrage : Facteur solaire Sw ≥ 0,3 non renseigné dans le référentiel : à vérifier.

## note_02

- fenêtre pvc 2v → `PVC-FEN-CONF-04` × 4.0 : 2 246,00 €
- Contexte : logement > 2 ans None, usage residential, majorations MAJ-CHNT-ACCES-08
- À confirmer : Dimensions et référence de la fenêtre pvc 2v cintrée
- À confirmer : Confirmation que les 4 fenêtres sont bien PVC 2v
- À confirmer : Budget maximum 6000€
- À confirmer : Installation fin janvier
- Alerte du chiffrage : Âge du logement non précisé : TVA non calculée.

## note_03

- 12 fenêtres aluminium 1 vantail → `aucun produit` × 12.0 : —
- 6 portes d'entrée → `KL-PORTE-ALU-03` × 6.0 : 13 500,00 €
- Contexte : logement > 2 ans None, usage None, majorations aucune
- À confirmer : TVA 20 sur le local commercial
- À confirmer : facturation en 2 fois
- À confirmer : contact syndic M. ??? numéro perdu
- À confirmer : usage du local commercial
- Alerte du chiffrage : ligne 1 : aucun produit du référentiel ne correspond à « 12 fenêtres aluminium 1 vantail »
- Alerte du chiffrage : Âge du logement non précisé : TVA non calculée.
- Alerte du chiffrage : Usage du local (habitation ou professionnel) non précisé : TVA non calculée.

## note_04

- porte d'entrée en alu gris → `KL-PORTE-ALU-03` × 1.0 : 2 250,00 €
- volets battants en bois → `aucun produit` × ? : —
- Contexte : logement > 2 ans None, usage residential, majorations aucune
- À confirmer : Quel type de volet battant en bois ?
- À confirmer : Dimensions des volets battants en bois ?
- À confirmer : Couleur de la porte d'entrée en alu ?
- À confirmer : Cuisines à prévoir plus tard
- Alerte du chiffrage : ligne 2 : aucun produit du référentiel ne correspond à « volets battants en bois »
- Alerte du chiffrage : Âge du logement non précisé : TVA non calculée.
