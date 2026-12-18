# Évaluation du copilote — 18/12/2026

Généré par `python -m eval.run_eval` : ne pas modifier à la main.

| Configuration | Réponses justes | Source citée | Erreurs | Latence médiane | Tokens |
| --- | --- | --- | --- | --- | --- |
| openai/gpt-oss-120b | 9/10 | 9/10 | 0 | 15.4 s | 32940 |
| openai/gpt-oss-20b | 9/10 | 9/10 | 0 | 13.1 s | 32472 |
| tableur · openai/gpt-oss-120b | 10/10 | 10/10 | 0 | 6.5 s | 30155 |

## Détail (juste / source citée)

| Question | openai/gpt-oss-120b | openai/gpt-oss-20b | tableur · openai/gpt-oss-120b |
| --- | --- | --- | --- |
| Q1 Quel est le prix de vente HT de la fenêtre PVC 2 vantaux Deceuninck ? | ✔ / ✔ | ✔ / ✔ | ✔ / ✔ |
| Q2 Combien d'heures de pose pour la baie coulissante 2 vantaux alu K-Line ? | ✔ / ✔ | ✔ / ✔ | ✔ / ✔ |
| Q3 Quelle TVA pour le volet roulant solaire Bubendorff ? | ✔ / ✔ | ✔ / ✔ | ✔ / ✔ |
| Q4 Quelle TVA pour le volet roulant motorisé radio Somfy ? | ✔ / ✔ | ✔ / ✔ | ✔ / ✔ |
| Q5 Quelle TVA pour la porte d'entrée chêne massif fermette ? | ✔ / ✔ | ✔ / ✔ | ✔ / ✔ |
| Q6 Quelle TVA pour un dressing sur mesure ? | ✘ / ✘ | ✘ / ✘ | ✔ / ✔ |
| Q7 Quelle TVA pour la fenêtre 2 vantaux alu K-Line posée dans des bureaux ? | ✔ / ✔ | ✔ / ✔ | ✔ / ✔ |
| Q8 Quels accords fournisseurs sont en vigueur aujourd'hui, avec quelle remise ? | ✔ / ✔ | ✔ / ✔ | ✔ / ✔ |
| Q9 Chantier au 3e étage sans ascenseur pour la porte d'entrée chêne massif : combien d'heures de pose en plus ? | ✔ / ✔ | ✔ / ✔ | ✔ / ✔ |
| Q10 Quelle mention obligatoire mettre sur le devis pour la fenêtre bois chêne gueule-de-loup ? | ✔ / ✔ | ✔ / ✔ | ✔ / ✔ |

## Réponses

- **Q1 · openai/gpt-oss-120b** : Le prix de vente HT de la fenêtre PVC 2 vantaux Deceuninck (réf. **PVC-FEN-CONF-04**) est **435 € HT**.
- **Q2 · openai/gpt-oss-120b** : La baie coulissante 2 vantaux alu K‑Line (réf. KL‑BAIE‑ALU‑02) nécessite **4,5 heures de pose**.
- **Q3 · openai/gpt-oss-120b** : La TVA applicable au volet roulant solaire Bubendorff (référence **VR‑SOLAIRE‑BUB‑08**) est **10 %** (règle **TVA‑RENO‑STD‑05**). Mention obligatoire au devis : *« Travaux d'amélioration de l'habitat achevé depuis plus de 2 ans – TVA intermédiaire à 10 % selon art. 279‑0 bis du CGI »* (voir source CGI Art. 279‑0 bis). ⚠️ Une attestation TVA du client doit être obtenue avant facturation.
- **Q4 · openai/gpt-oss-120b** : La TVA applicable au volet roulant motorisé radio Somfy (réf. **VR‑ELEC‑SOMFY‑09**) est **5,5 %**. - **Code de la règle** : RGE‑VOLET‑04 - **Mention obligatoire au devis** : « Volets roulants isolants Delta R > 0,22 m²K/W – TVA 5,5 % – Conforme réglementation thermique ». - **Source** : CGI Annexe 4 Art. 18 bis. > ⚠️ Il faut obtenir l’attestation TVA du client avant facturation.
- **Q5 · openai/gpt-oss-120b** : **TVA applicable : 5,5 %** - **Code de la règle** : RGE‑PORTE‑03 - **Mention obligatoire au devis** : « Bloc porte d'entrée isolant Ud ≤ 1,4 W/m²K – TVA réduite 5,5 % – Entreprise titulaire RGE ». - **Source** : CGI Art. 278‑0 bis A. > ⚠️ Attestation TVA du client à obtenir avant facturation (voir alerte).
- **Q6 · openai/gpt-oss-120b** : Pour pouvoir vous indiquer le taux de TVA applicable, j’ai besoin de la référence exacte du produit (ou du type de dressing) que vous envisagez. Pouvez‑vous me la communiquer ?
- **Q7 · openai/gpt-oss-120b** : **TVA applicable : 20 %** - **Code de la règle** : TVA-NEUF-AGENC-06 - **Mention obligatoire au devis** : « Prestation d'agencement intérieur sur mesure / travaux neufs – TVA au taux normal de 20 % » Cette TVA s’applique à la fenêtre 2 vantaux alu K‑Line (réf. KL‑FEN‑ALU‑01) installée dans des bureaux.
- **Q8 · openai/gpt-oss-120b** : Aujourd’hui, les accords fournisseurs en vigueur sont : \| Fournisseur \| Remise négociée \| \|-------------\|-----------------\| \| Bubendorff \| 6 % \| \| Deceuninck \| 5 % \| \| K‑Line \| 8 % \| \| Somfy / Bubendorff \| 6 % \| (Le contrat avec Millet Portes & Fenêtres n’est plus actif.)
- **Q9 · openai/gpt-oss-120b** : Pour la porte d’entrée chêne massif (réf. BOIS‑PORTE‑MASSIF‑07) : * Temps de pose de base : **5 h** * Majoration « Étage sans ascenseur » (3ᵉ étage) : **+0,75 h** (45 minutes) **Heures de pose supplémentaires : 0,75 h**.
- **Q10 · openai/gpt-oss-120b** : Pour la fenêtre **BOIS‑FEN‑CHENE‑06** (fenêtre bois chêne gueule‑de‑loup), la mention obligatoire à faire figurer sur le devis est : **« Fourniture et pose de fenêtres certifiées RGE – Uw ≤ 1,3 W/m²K, Sw ≥ 0,3 – TVA 5,5 % art. 278‑0 bis A du CGI »** *(voir règle RGE‑FEN‑01)*
- **Q1 · openai/gpt-oss-20b** : Le prix de vente HT de la fenêtre PVC 2 vantaux Deceuninck (profil Elegant ThermoFibra) est : **435 € HT**.
- **Q2 · openai/gpt-oss-20b** : La pose d’une baie coulissante 2 vantaux alu K‑Line (réf KL‑BAIE‑ALU‑02) nécessite **4,5 heures**.
- **Q3 · openai/gpt-oss-20b** : **TVA applicable au volet roulant solaire Bubendorff (VR‑SOLAIRE‑BUB‑08)** - Taux : **10 %** - Règle : *TVA Rénovation Non‑RGE* (code TVA‑RENO‑STD‑05) - Mention obligatoire : « Travaux d’amélioration de l’habitat achevé depuis plus de 2 ans – TVA intermédiaire à 10 % selon art. 279‑0 bis du CGI » - Source : CGI art. 279‑0 bis - Avertissement : attestation TVA du client à obtenir avant facturation.
- **Q4 · openai/gpt-oss-20b** : **TVA applicable au volet roulant motorisé radio Somfy (VR‑ELEC‑SOMFY‑09)** - **Taux** : 5,5 % - **Code règle** : RGE‑VOLET‑04 - **Mention obligatoire** : « Volets roulants isolants Delta R > 0,22 m² K/W – TVA 5,5 % – Conforme réglementation thermique » - **Source** : CGI Annexe 4 Art. 18 bis *À noter : obtenir l’attestation TVA du client avant facturation.*
- **Q5 · openai/gpt-oss-20b** : TVA : 5,5 % Code règle : **RGE-PORTE-03** – « Eligibilité RGE Portes d’Entrée » Mention obligatoire : « Bloc porte d’entrée isolant Ud ≤ 1,4 W/m²K – TVA réduite 5,5 % – Entreprise titulaire RGE » Source : CGI Art. 278‑0 bis A.
- **Q6 · openai/gpt-oss-20b** : Je ne dispose pas d’une référence précise pour votre dressing sur mesure. Pour connaître le taux de TVA applicable, merci de me communiquer la référence exacte du produit (ex. : DR-SURM-01).
- **Q7 · openai/gpt-oss-20b** : TVA : 20 % (règle TVA‑NEUF‑AGENC‑06 – “TVA Taux Normal 20 %”). Mention obligatoire : *Prestation d’agencement intérieur sur mesure / travaux neufs – TVA au taux normal de 20 %*. Source : CGI Art. 256 et 278.
- **Q8 · openai/gpt-oss-20b** : **Accords fournisseurs en vigueur aujourd’hui (18 / 12 / 2026)** \| Fournisseur \| Remise négociée \| \|-------------\|-----------------\| \| Bubendorff \| 6 % \| \| Deceuninck \| 5 % \| \| K‑Line \| 8 % \| \| Somfy / Bubendorff \| 6 % \| *(Millet Portes & Fenêtres n’est plus en vigueur.)*
- **Q9 · openai/gpt-oss-20b** : Pour un chantier au 3ᵉ étage sans ascenseur, la porte d’entrée chêne massif (ref : BOIS‑PORTE‑MASSIF‑07) bénéficie d’une majoration logistique de **0,75 h** supplémentaire (15 % du temps de pose). *Mention à inclure dans le devis : “Supplément logistique et manutention étage élevé sans ascenseur (+15 % temps MO)”.*
- **Q10 · openai/gpt-oss-20b** : **Mention obligatoire à inscrire sur le devis :** > *Fourniture et pose de fenêtres certifiées RGE – Uw ≤ 1,3 W/m²K, Sw ≥ 0,3 – TVA 5,5 % art. 278‑0 bis A du CGI.* Cette mention est exigée pour toute fenêtre bois (fenêtre chêne gueule‑de‑loup) qui remplit les critères RGE (Uw ≤ 1,3 W/m²K, Sw ≥ 0,3).
- **Q1 · tableur · openai/gpt-oss-120b** : Le prix de vente HT de la fenêtre PVC 2 vantaux Deceuninck (réf. **PVC-FEN-CONF-04**) est **435,00 €**【Grille_Tarifs_Fournisseurs】.
- **Q2 · tableur · openai/gpt-oss-120b** : La baie coulissante 2 vantaux alu K‑Line (réf KL‑BAIE‑ALU‑02) nécessite **4,5 heures de pose** (colonne *Temps_Pose_Heures* – Grille_Tarifs_Fournisseurs).
- **Q3 · tableur · openai/gpt-oss-120b** : La TVA applicable est **10 %** (règle **TVA-RENO-STD-05** – « Travaux d'amélioration… logement > 2 ans ne répondant pas aux critères RGE », CGI art. 279‑0 bis). Le volet roulant solaire Bubendorff (VR‑SOLAIRE‑BUB‑08) ne dépasse pas le seuil ΔR > 0,22 m²K/W (coef = 0,22), donc il n’est pas éligible à la TVA réduite de 5,5 % réservée aux volets isolants.
- **Q4 · tableur · openai/gpt-oss-120b** : TVA : **5,5 %** – règle **RGE‑VOLET‑04** (volet roulant isolant avec ΔR = 0,25 > 0,22 m²K/W).
- **Q5 · tableur · openai/gpt-oss-120b** : La porte d’entrée « BOIS‑PORTE‑MASSIF‑07 » a un coefficient thermique de 1,25 W/m²·K (≤ 1,40 W/m²·K) ; elle répond donc aux critères de la règle **RGE‑PORTE‑03** (Eligibilité RGE Portes d’Entrée). **TVA applicable : 5,5 %** (taux réduit RGE).
- **Q6 · tableur · openai/gpt-oss-120b** : La TVA applicable est le taux normal de **20 %** (règle **TVA-NEUF-AGENC-06** – « TVA Taux Normal 20 % » pour les prestations d’agencement mobilier sur mesure, comme un dressing, même dans un logement de plus de 2 ans).
- **Q7 · tableur · openai/gpt-oss-120b** : Pour un local professionnel (bureaux) : la TVA applicable est le taux normal de **20 %**. → Règle : **TVA-NEUF-AGENC-06** – « TVA Taux Normal 20 % », qui s’applique aux locaux professionnels ou aux travaux d’agencement ne relevant pas du régime de TVA réduit réservé aux logements résidentiels.
- **Q8 · tableur · openai/gpt-oss-120b** : **Accords fournisseurs en vigueur le 18 / 12 / 2026 :** \| Fournisseur \| Remise négociée \| \|-------------\|-----------------\| \| K‑Line \| **8 %** \| \| Deceuninck \| **5 %** \| \| Bubendorff \| **6 %** \| \| Somfy / Bubendorff \| **6 %** \| *Source : feuille **Accords_Fournisseurs** (colonne *Accord_Actif* = « Oui » et *Date_Fin_Accord* ≥ 2026‑12‑18).*
- **Q9 · tableur · openai/gpt-oss-120b** : Pour la porte d’entrée chêne massif (réf. **BOIS-PORTE-MASSIF-07**, temps de pose de base = 5 h) la majoration « Étage sans ascenseur » s’applique : +15 % de temps (règle **MAJ-CHNT-ACCES-08**). **Heures supplémentaires = 5 h × 15 % ≈ 0,75 h**.
- **Q10 · tableur · openai/gpt-oss-120b** : **Mention obligatoire à inscrire :** « Fourniture et pose de fenêtres certifiées RGE – Uw ≤ 1,30 W/m²·K, Sw ≥ 0,3 – TVA 5,5 % (art. 278‑0 bis A du CGI) » *Référence produit :* **BOIS-FEN-CHENE-06** (fenêtre bois chêne gueule‑de‑loup) *Règle appliquée :* **RGE‑FEN‑01** (Eligibilité RGE Fenêtres).
