# Fenêtres d'aspiration et IIR retenues ; élagage par l'historique et LMR selon l'historique écartés

- **Date** : 20/12/2026 (matchs de 17:31 à 20:40 UTC)
- **Type** : Décision + résultat
- **Statut** : Retenue (aspiration, IIR) ; Écartée (élagage par l'historique, LMR selon l'historique)
- **Branche / commit** : `recherche-v32` @ `0d34491` (options testées une à une), puis `88c4353` (fusion de `nnue`
  157414a, aspiration et IIR actives par défaut)
- **Version concernée** : `v18-aspiration-iir` / image `v33` (déployée le 21/12/2026 à 12:39 UTC)

## Contexte

Quatre techniques de recherche absentes du moteur, ou essayées sur une recherche bien plus ancienne : fenêtres
d'aspiration (+12 [−15 ; +39] sur la v15, jamais reprises), IIR (−15 à l'époque), élagage des coups calmes par
l'historique, et historique dans la LMR. Elles sont ajoutées derrière des options UCI, toutes à 0 par défaut :
la recherche est alors identique à la v31 (149 positions, profondeur 9 : mêmes coups, scores et nœuds).
Les extensions doubles et négatives, aussi envisagées, existaient déjà (extensions singulières).

## Décision / résultat

Chaque option seule contre la v31 (`73d15c4`), 10+0.1, `net23-512-s8` et Hash 256 des deux côtés, ouvertures du
livre, SPRT [0 ; 10] (α = β = 0,05, pentanomial sur les paires), plafond 2 000 parties, VM Spot GCP :

| Option | Parties | V / D / N (A) | Elo (IC 95 %) | SPRT |
|---|---|---|---|---|
| `ASPIRATION_DELTA=25` (dès la profondeur 5, fenêtre doublée à chaque échec) | 531 | 143 / 95 / 293 | +31 [+12 ; +51] | H1 acceptée (LLR +2,97) |
| `IIR_MIN_DEPTH=4` (un demi-coup de moins sans coup de la table) | 403 | 104 / 60 / 239 | +38 [+17 ; +60] | H1 acceptée (LLR +2,97) |
| `HIST_PRUNE_DEPTH=3` (coups calmes d'historique < −2000 × profondeur ignorés) | 415 | 73 / 105 / 237 | −27 [−49 ; −5] | H0 acceptée (LLR −3,02) |
| `LMR_HIST_DIVISOR=8192` (réduction ±1 demi-coup par 8192 d'historique) | 1 145 | 233 / 255 / 657 | −7 [−20 ; +6] | H0 acceptée (LLR −3,01) |

Aucune défaite au temps. Nœuds à profondeur 10 sur 149 positions : 54,6 M (v31) → 48,1 M (aspiration),
35,6 M (IIR), 49,7 M (historique), 53,4 M (LMR) ; 28,7 M pour l'ensemble avec les changements de la v32.

## Lecture honnête

- Aspiration et IIR : intervalles nettement au-dessus de 0, mais mesurés séparément ; les gains ne
  s'additionnent pas forcément (les deux jouent sur l'ordre des coups et la table).
- Élagage par l'historique : perte nette avec cette marge ; une marge plus large n'a pas été essayée.
- LMR selon l'historique : rejoint l'essai de la LMR logarithmique (+5 [−15 ; +24]) ; l'historique seul ne suffit
  pas à mieux classer les coups calmes ici.
- Le SPRT conclut vite sur les écarts nets (400 à 530 parties) mais a demandé 1 145 parties pour l'option neutre.

## Conséquences et suite

- `ASPIRATION_DELTA = 25` et `IIR_MIN_DEPTH = 4` par défaut sur `recherche-v32`, qui contient aussi la v32
  (null move selon l'avance, coup de la table gardé). Les deux options écartées restent dans le code, à 0.
- En cours depuis 20:48 UTC : l'ensemble contre la v31, 1 000 parties (VM `arena-20261220-214849`), et un
  réglage SPSA de 8 constantes (singulières, correction, aspiration, IIR, null move), 5 000 paires
  (VM `spsa-20261220-215054`). Journaux dans `gs://taudambot-chess-nnue/v32/`.

## Suite (21/12/2026)

L'ensemble (`recherche-v32` @ `88c4353` : aspiration, IIR, null move selon l'avance, coup de la table gardé) contre
la v31, mêmes conditions, 1 000 parties sans SPRT : **325 / 116 / 559, +74 Elo [+60 ; +88]**, aucune défaite au
temps (VM `arena-20261220-214849`). La v32 seule faisait +33 [+20 ; +47] contre la v31 : l'apport de l'aspiration et
de l'IIR par-dessus la v32 serait de l'ordre de +40, à mesurer directement contre la v32.

La SPSA a été interrompue par une préemption Spot à 23:08 UTC après 1 213 paires ; reprise le 21/12 à 12:13 UTC
depuis θ à 1 200 paires (VM `spsa-20261221-131343`, t2d-standard-16, 16 paires en parallèle).

Déployé à la demande de l'utilisateur le 21/12/2026 à 12:39 UTC (image `v33`, commit `e34a982` = fusion de
`recherche-v32` dans `nnue`, tag `v18-aspiration-iir`), pendant le match direct contre la v32 (`88c4353` contre
`157414a`, 1 000 parties, VM `arena-20261221-132537`, journaux dans `gs://taudambot-chess-nnue/v33/`), arrêté à la demande
de l'utilisateur après 686 parties : **159 / 100 / 427, +30 Elo [+14 ; +46]** contre la v32, aucune défaite au
temps (journal final : `chessbot-v32/data/arena-20261221-132537-final.log`). Retour arrière : image `v32`.

## Liens

- Fichiers : `engine/src/search.cpp`, `tools/arena.py` (`--sprt`), `tools/arena_queue.py`, `tools/spsa.py`
- Journaux : `gs://taudambot-chess-nnue/v32/arena-queue-20261220-183106/` (aspiration, IIR) et
  `gs://taudambot-chess-nnue/v32/arena-queue-20261220-195549/` (historique, LMR)
- Fiches liées : [Null move selon l'avance, coup de la table](2026-12-20-null-move-avance-coup-table.md),
  [LMR logarithmique](2026-12-13-lmr-logarithmique.md), [Validation du réglage SPSA](2026-12-12-spsa-validation.md)
