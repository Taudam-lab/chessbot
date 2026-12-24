# Plus de temps avec la réflexion sur le temps adverse : déployé (v41), +5 Elo [−5 ; +16] sur 1 000 parties

- **Date** : 23/12/2026 (match lancé à 11:10 UTC, déploiement à 19:30 UTC)
- **Type** : Décision + résultat
- **Statut** : Non concluante (déployée avant la fin du match, terminé sans verdict)
- **Branche / commit** : `temps-reflexion` @ `2cf5bf3`, fusionnée dans `nnue` ; match joué avec `9aebf0e`
- **Version concernée** : `v26-temps-ponder` / image `v41` (référence du match : moteur de l'image `v39`)

## Contexte

En partie rapide sur Lichess, la `v39` finit avec environ 30 % de sa pendule. Un coup deviné n'utilise que 40 % de son
budget : tout le temps réfléchi chez l'adversaire est compté, donc la réponse part presque aussitôt.

## Décision / résultat

- `TIME_PONDER_CREDIT_PCT=50` : la limite souple ne compte que la moitié du temps réfléchi avant le ponderhit.
- `TIME_PONDER_BONUS_PCT=25` : budget +25 % dans une partie où l'on réfléchit sur le temps adverse.

| Match | Cadence | Parties | Score | Elo (IC 95 %) |
|---|---|---|---|---|
| 50 / 25 vs v39, ponder des deux côtés | 60+0.6 | 746 (en cours, plafond 1 000) | 51,3 % (92 V / 581 N / 73 D) | +9 [−3 ; +21] |

SPRT [0 ; 10] : LLR +0,73 après 350 paires. 0 défaite au temps. Pendule finale médiane (418 parties) : 11,4 s contre
29,7 s pour la `v39`. Déployé pendant le match, à la demande de l'utilisateur.

## Suite (23/12/2026) : fin du match, sans verdict

| Match | Cadence | Parties | Score | Elo (IC 95 %) |
|---|---|---|---|---|
| 50 / 25 vs v39, ponder des deux côtés | 60+0.6 | 1 000 (plafond) | 50,7 % (125 V / 765 N / 110 D) | +5 [−5 ; +16] |

SPRT [0 ; 10] : LLR +0,08 à 500 paires, aucune conclusion. 0 défaite au temps. Le +9 vu à 746 parties a baissé.

## Lecture honnête

- Gain non confirmé : l'intervalle contient 0. Ce qui est établi, c'est que le bot utilise bien plus son temps.
- 11 % des parties finissent avec moins de 5 s : à surveiller sur Lichess, surtout sans incrément.
- L'effet des deux réglages n'a pas été séparé. Le livre corrigé de la `v40` n'était pas dans le match.

## Conséquences et suite

Retour arrière : image `v40`. Reste à relever la pendule en fin de partie sur Lichess.
Piste, le gain n'étant pas confirmé : garder 50 % sans le budget en plus.

## Liens

- Journal : `gs://taudambot-chess-nnue/temps-reflexion/arena-20261223-121014/`
- Fiches liées : [temps selon les nœuds](2026-12-23-temps-selon-les-noeuds.md), [budget de temps ×1,5](2026-12-22-budget-temps-x15.md)
