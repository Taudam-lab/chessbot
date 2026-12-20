# Un gain en arène se retrouve sur Lichess, mais en plus petit

- **Date** : 13/12/2026
- **Type** : Résultat
- **Statut** : Retenue
- **Branche / commit** : `nnue` @ `2987939` (aucun code modifié)
- **Version concernée** : v1 à v9

## Contexte

L'arène oppose deux versions du même moteur. La question : un gain contre soi-même est-il aussi un gain contre
d'autres bots ? Le score brut sur Lichess ne répond pas, car les adversaires montent avec le bot.

## Décision / résultat

Performance Elo de chaque version, calculée sur ses parties Lichess standard (toutes cadences, amicales
comprises) à partir du classement des adversaires et du score. Les sous-versions (`v7-ponder`,
`v7-ponder-t2d`…) sont regroupées. Marges à 95 %.

| Version | Parties | Adversaire moyen | Score | Performance |
|---|---|---|---|---|
| v3 | 188 | 1833 | 48,4 % | 1821 ± 47 |
| v4 | 352 | 1892 | 74,6 % | 2116 ± 38 |
| v5 | 106 | 2151 | 64,6 % | 2292 ± 68 |
| v7 | 145 | 2203 | 65,2 % | 2342 ± 55 |
| v8 | 111 | 2294 | 65,8 % | 2434 ± 58 |
| v9 | 142 | 2342 | 63,0 % | 2459 ± 50 |

| Passage | Arène | Lichess |
|---|---|---|
| v3 → v4 (moteur C++) | au moins +400 | +295 ± 60 |
| v4 → v5 (NNUE net1) | +305 | +176 ± 78 |
| v7 → v8 (net2) | +357 | +92 ± 80 |
| v8 → v9 (net2-512, puis AVX2) | +68 (net2-512 seul) | +25 ± 77 |

v6, v10, v11 et v12 ont 7 parties ou moins : inexploitables.

## Lecture honnête

- Les trois gros gains d'arène se retrouvent sur Lichess, nettement réduits. Pour v8 → v9, l'intervalle contient 0.
- Les conditions ne sont pas constantes : part de chaque cadence, VM (t2d depuis le 08/12), livre d'ouvertures,
  classements des bots adverses. L'écart ne vient donc pas uniquement de l'auto-jeu.
- Un gain d'arène de 10 à 20 Elo n'est pas vérifiable ainsi : il faudrait des milliers de parties par version.

## Conséquences et suite

- L'arène reste l'outil de tri des changements ; ses chiffres ne doivent pas être lus comme des Elo Lichess.
- Piste : un match contre plusieurs moteurs open source de force proche, avant et après un changement important.

## Liens

- Source : API Lichess, 1 875 parties de Taudambot ; dates des versions dans `tools/lichess_versions.json`
- Fiches liées : [net2 (gen 2) vs net1](2026-12-09-net2-gen2.md), [net2-512](2026-12-11-net2-512.md)
