# L'explosion de nœuds en finale vient de l'extension d'échec plus la singulière ; la limiter coûte −9 Elo

- **Date** : 21/12/2026 (heures en UTC)
- **Type** : Résultat
- **Statut** : Écartée (les 5 essais ; voir « Suite » du 21/12)
- **Branche / commit** : `recherche-v33` (non commitée), partie de `73d15c4` (v31)
- **Version concernée** : aucune (rien de déployé). À ne pas confondre avec l'image v33 (aspiration + IIR)

## Contexte

Le 20/12, une position de finale demandait de 0,9 M à 845 M nœuds pour la profondeur 13 selon la graine
(`8/1Kp3P1/5p1B/1P6/8/6r1/8/4k3 b - - 0 20`). On pensait que les extensions doubles en étaient la cause. La branche
`recherche-v33` ajoute des options UCI, toutes désactivées par défaut. Tout désactivé, la recherche est identique
à la v31 sur 151 positions en profondeur 9 : mêmes coups, scores et nombres de nœuds. Les options :
`DOUBLE_EXT_MAX`, `EXT_TOTAL_MAX`, `CHECK_EXT_ROOT_LIMIT`, `PLY_LIMIT`, `CAPT_HIST`, `PROBCUT_DEPTH` et `RAZOR_DEPTH`.

## Décision / résultat

**Diagnostic** sur la position, en profondeur 12, net23, graine 1 :

| Réglage | Nœuds |
|---|---|
| v31 | 7,0 M |
| sans extensions doubles (`SINGULAR_DOUBLE_MARGIN=400`) | 14,8 M |
| `DOUBLE_EXT_MAX=1` | 12,7 M |
| `CHECK_EXT_ROOT_LIMIT=1` (extension d'échec coupée au-delà de 2 × la profondeur de la racine) | 0,47 M |
| `EXT_TOTAL_MAX=6` (6 demi-coups d'extension au plus par branche) | 0,16 M |
| sans extensions singulières | 0,07 M |

Avec `DOUBLE_EXT_MAX=3` ou `6` sur 6 graines, en profondeur 13 et 15 s par recherche, rien ne change. La cause est
une suite d'échecs : l'échec est prolongé, la parade forcée l'est aussi (singulière), et la branche ne consomme plus
de profondeur.

**Matchs** : 10+0.1, net23 des deux côtés, Hash 256, livre d'ouvertures, SPRT [0 ; 10] plafonné à 2 000 parties,
contre la v31. VM `arena-queue-20261220-214232` (t2d-standard-8, 6 parties en parallèle).

| Essai | Parties | V / D / N (de A) | Elo (IC 95 %) | Verdict |
|---|---|---|---|---|
| `CHECK_EXT_ROOT_LIMIT=1` | 1 055 | 198 / 224 / 633 | −9 [−22 ; +5] | H0 acceptée (LLR −2,98) |
| `CAPT_HIST=1` | 750 (interrompu) | paires [12, 90, 167, 93, 13] | non calculé (≈ +2 d'après les paires) | aucun (LLR −0,44) |

La VM Spot a été préemptée à 23:12 UTC pendant le 2e match. ProbCut (`PROBCUT_DEPTH=5`), razoring
(`RAZOR_DEPTH=3`) et `EXT_TOTAL_MAX=10` n'ont pas été joués.

## Lecture honnête

Limiter l'extension d'échec règle la position pathologique, mais coûte en moyenne : ces finales sont rares, alors
que l'extension d'échec sert partout ailleurs. Le −9 a un intervalle qui contient 0, mais le SPRT exclut un gain de
10. Pour l'historique des prises, 750 parties ne permettent aucune conclusion. Le plafond total des extensions
(`EXT_TOTAL_MAX`) est plus sélectif, puisqu'il ne touche que les branches très prolongées, et reste à mesurer. Ces
essais partent de la v31, or la production a reçu depuis le null move selon l'avance, le coup de la table (v32),
l'aspiration et l'IIR (v33).

## Conséquences et suite

- `CHECK_EXT_ROOT_LIMIT` reste désactivé. `DOUBLE_EXT_MAX` est inutile et ne sera pas testé.
  `PLY_LIMIT=128` ne change aucun coup sur les positions de test et ne sera pas mesuré en match.
- À refaire sur la base de production actuelle (`nnue` 3473ae5) : `CAPT_HIST`, `PROBCUT_DEPTH`, `RAZOR_DEPTH`
  et `EXT_TOTAL_MAX`.
- Corrige la piste notée le 20/12 (« plafonner les extensions doubles ») : ce n'est pas le bon levier.

## Liens

- Fichiers : `engine/src/search.cpp`, `engine/src/search.h`, `engine/src/uci_main.cpp` (dossier `chessbot-v33`)
- Journaux : `gs://taudambot-chess-nnue/v33/arena-queue-20261220-214232/` (dernier fichier : `arena-20261220-230358.log`)
- Fiches liées : [Null move selon l'avance, coup de la table](2026-12-20-null-move-avance-coup-table.md),
  [Correction et singulières](2026-12-14-correction-continuation-singulieres.md)

## Suite (21/12/2026) : les 4 autres essais contre la production

Les 4 options ont été reportées sur la production actuelle (`nnue` @ `3473ae5`, image v33 : aspiration, IIR, null
move selon l'avance, coup de la table). La branche s'appelle `recherche-v34` et n'est pas commitée. Tout désactivé,
la recherche est identique à la production sur 151 positions (profondeur 9, net23). Mêmes conditions de match
qu'au-dessus, contre `--ref 3473ae5`, sur 2 VM c2d-highcpu-16 (8 parties en parallèle) : `arena-queue-20261221-135436`
et `arena-queue-20261221-135737`.

| Essai | Parties | V / D / N (de A) | Elo (IC 95 %) | Verdict |
|---|---|---|---|---|
| `CAPT_HIST=1` | 445 | 67 / 96 / 282 | −23 [−42 ; −3] | H0 acceptée (LLR −3,03) |
| `RAZOR_DEPTH=3` (marge 300) | 403 | 66 / 100 / 237 | −29 [−51 ; −8] | H0 acceptée (LLR −2,98) |
| `PROBCUT_DEPTH=5` (marge 200, réduction 4) | ~1 060 jouées, 300 paires comptées | paires [6, 59, 164, 66, 5] | ≈ +3 [−12 ; +18] | arrêté, LLR −0,37 |
| `EXT_TOTAL_MAX=10` | ~1 000 jouées, 300 paires comptées | paires [6, 75, 149, 62, 8] | ≈ −5 [−21 ; +11] | arrêté, LLR −1,58 |

Les deux derniers matchs ont été arrêtés vers 14:00 UTC à la demande de l'utilisateur, faute de verdict à mi-parcours.
Leurs Elo sont calculés à partir des paires (pentanomial), le journal n'ayant pas encore de bilan. Aucune défaite au
temps.

**Lecture** : l'historique des prises et le razoring perdent nettement. Ils recoupent ce que font déjà l'élagage des
prises perdantes, la futility et le RFP réglés par SPSA. ProbCut et le plafond d'extensions sont proches de zéro : un
petit gain reste possible, mais les intervalles ne permettent aucune conclusion et le SPRT ne penchait pas vers H1.
Aucune option n'est retenue ; elles restent désactivées sur la branche. Logs :
`gs://taudambot-chess-nnue/v34/arena-queue-20261221-135436/` et `.../arena-queue-20261221-135737/`.
