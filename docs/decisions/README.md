# Journal des décisions et des résultats

Une fiche par décision ou résultat, la plus récente en haut. Modèle et règles :
`.claude/skills/journal-decisions/SKILL.md`. Les déploiements eux-mêmes sont suivis dans `VERSIONS.md`.

| Date | Fiche | Type | Statut | En une ligne |
|---|---|---|---|---|
| 09/12/2026 | [net2 (gen 2) vs net1](2026-12-09-net2-gen2.md) | Résultat | Retenue | net2, 600 M positions, 4 époques sur GPU L4 : +357 Elo [+317 ; +405] contre net1, 400 parties en 10+0.1 |
| 09/12/2026 | [Pénalité d'historique + gravity](2026-12-09-historique-malus-gravity.md) | Résultat | Non concluante | Étape 1 de l'ordre des coups : +20 Elo [−6 ; +46] contre v20 ; avec countermove : −10 [−36 ; +17] |
| 09/12/2026 | [Datagen NNUE gen 2](2026-12-09-datagen-nnue-gen2.md) | Décision + résultat | Retenue | ~600 M positions jouées par le bot avec net1 (28 vCPU, 19 h, 8,4 Gio sur GCS), sans Stockfish |
| 08/12/2026 | [VM t2d-standard-1](2026-12-08-vm-t2d-standard-1.md) | Décision + résultat | Retenue | VM du bot e2-medium → t2d-standard-1 : ×1,44 n/s au banc, ≈×2,6 en partie, +6,4 €/mois |
