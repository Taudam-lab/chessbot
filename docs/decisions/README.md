# Journal des décisions et des résultats

Une fiche par décision ou résultat, la plus récente en haut. Modèle et règles :
`.claude/skills/journal-decisions/SKILL.md`. Les déploiements eux-mêmes sont suivis dans `VERSIONS.md`.

| Date | Fiche | Type | Statut | En une ligne |
|---|---|---|---|---|
| 21/12/2026 | [Extensions en finale, prises](2026-12-21-extensions-finale-prises.md) | Résultat | Écartée (5 essais) | L'explosion de nœuds en finale vient de l'extension d'échec plus la singulière ; contre la prod : historique des prises −23 [−42 ; −3], razoring −29 [−51 ; −8] ; ProbCut ≈ +3 et plafond d'extensions ≈ −5, arrêtés sans verdict ; extension d'échec limitée −9 (v31) |
| 20/12/2026 | [Aspiration, IIR, historique](2026-12-20-aspiration-iir-historique.md) | Décision + résultat | Retenue (2 sur 4) | Déployé (image v33), +30 [+14 ; +46] contre la v32 ; SPRT contre la v31 : aspiration +31 [+12 ; +51], IIR +38 [+17 ; +60] retenues ; élagage par l'historique −27 [−49 ; −5] et LMR selon l'historique −7 [−20 ; +6] écartés |
| 20/12/2026 | [Null move selon l'avance, coup de la table](2026-12-20-null-move-avance-coup-table.md) | Décision + résultat | Retenue | Déployé (image v32) : null move réduit selon l'avance sur beta (+20 [+6 ; +34]) et coup de la table gardé sur un échec bas (+21 [+6 ; +36]) ; ensemble +33 [+20 ; +47] sur 1 000 parties contre la v31 |
| 18/12/2026 | [Données gen 3](2026-12-18-gen3-donnees.md) | Résultat | Retenue | Déployé (image v31) : données jouées par le moteur actuel contre `net2-512-s8` : gen 3 seule +54 [+40 ; +68], gen 2 + gen 3 +68 [+54 ; +82], 1 200 parties chacun |
| 15/12/2026 | [Réseau à 8 sorties par phase](2026-12-15-sorties-par-phase.md) | Décision + résultat | Retenue | Déployé (image v30) : 8 sorties selon le nombre de pièces contre `net2-512` : +13 [+3 ; +24] Elo, 2 054 parties ; erreur de validation −0,9 %, surtout en finale |
| 14/12/2026 | [Taille de la table de transposition](2026-12-14-taille-table-transposition.md) | Décision + résultat | Retenue | Déployé (image v29) : table de 256 Mo au lieu de 16, sans vidage : +44 Elo [+23 ; +64] contre la v28 en 60+1, 400 parties |
| 14/12/2026 | [Correction et singulières](2026-12-14-correction-continuation-singulieres.md) | Décision + résultat | Retenue | Déployé (image v28) : historique de correction + extensions singulières : +70 Elo [+48 ; +92] sur 500 parties contre la v27 ; historique de continuation écarté (−3 [−25 ; +18]) |
| 13/12/2026 | [Arène contre Lichess](2026-12-13-arene-contre-lichess.md) | Résultat | Retenue | Les gros gains d'arène se retrouvent sur Lichess, en plus petit : net1 +305 → +176 ± 78, net2 +357 → +92 ± 80 |
| 13/12/2026 | [Élagage des prises perdantes](2026-12-13-elagage-prises-perdantes.md) | Décision + résultat | Retenue | Déployé (image v27) : prises à échange perdant ignorées en quiescence et près des feuilles : +34 Elo [+17 ; +52] sur 737 parties contre la v25 |
| 13/12/2026 | [Choix des coups sans tri complet](2026-12-13-vitesse-choix-des-coups.md) | Décision + résultat | Retenue | Déployé (image v26) : +11,4 % de n/s sur la t2d du bot à jeu identique (tri, échec transmis, SCReLU AVX2) |
| 13/12/2026 | [Licence MIT](2026-12-13-licence-mit.md) | Décision | Retenue | Le dépôt public passe sous licence MIT (GPL v3 et absence de licence écartées) |
| 13/12/2026 | [LMR logarithmique](2026-12-13-lmr-logarithmique.md) | Résultat | Non concluante | Formule log + historique + `improving` : +5 Elo [−15 ; +24] sur 585 parties contre la LMR réglée par SPSA (match interrompu) |
| 13/12/2026 | [Diagnostic du LMP](2026-12-13-diagnostic-lmp-prises-perdantes.md) | Résultat | Écartée | LMP ne comptant que les coups calmes : −23 Elo [−45 ; 0] sur 428 parties (match interrompu), malgré 43 % de nœuds en moins |
| 12/12/2026 | [Validation du réglage SPSA](2026-12-12-spsa-validation.md) | Décision + résultat | Retenue | Déployé (image v24) : 11 constantes de recherche : +21 Elo [−3 ; +45] en 10+0.1 et +28 [+6 ; +50] en 30+0.3 contre v23, 400 parties chacun |
| 11/12/2026 | [Compilation AVX2](2026-12-11-compilation-avx2.md) | Décision + résultat | Retenue | Déployé (image v23) : moteur de production en x86-64-v3 au lieu de v2 : +12,8 % de n/s sur la t2d du bot, comportement identique |
| 11/12/2026 | [Réseau NNUE 512 (net2-512)](2026-12-11-net2-512.md) | Décision + résultat | Retenue | Couche cachée 512, 8 époques sur GPU L4 : +68 Elo [+42 ; +95] contre net2, 400 parties en 10+0.1, même moteur |
| 09/12/2026 | [net2 (gen 2) vs net1](2026-12-09-net2-gen2.md) | Résultat | Retenue | net2, 600 M positions, 4 époques sur GPU L4 : +357 Elo [+317 ; +405] contre net1, 400 parties en 10+0.1 |
| 09/12/2026 | [Pénalité d'historique + gravity](2026-12-09-historique-malus-gravity.md) | Décision + résultat | Retenue | Déployé le 13/12 (image v25) : +21,5 Elo [+6 ; +37] avec net1, +10 [−4 ; +23] par-dessus SPSA avec net2-512 (1 200 parties chacun) |
| 09/12/2026 | [Datagen NNUE gen 2](2026-12-09-datagen-nnue-gen2.md) | Décision + résultat | Retenue | ~600 M positions jouées par le bot avec net1 (28 vCPU, 19 h, 8,4 Gio sur GCS), sans Stockfish |
| 08/12/2026 | [VM t2d-standard-1](2026-12-08-vm-t2d-standard-1.md) | Décision + résultat | Retenue | VM du bot e2-medium → t2d-standard-1 : ×1,44 n/s au banc, ≈×2,6 en partie, +6,4 €/mois |
