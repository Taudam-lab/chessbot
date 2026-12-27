# Continuation, LMR logarithmique et LMP en bloc : +13 Elo [+3 ; +24] contre la v46, déployées avant réglage

- **Date** : 26/12/2026
- **Type** : Décision + résultat
- **Statut** : Retenue, déployée le 27/12 (réglage SPSA à décider)
- **Branche / commit** : `recherche-calmes` @ `21d5670`, à partir de `881b771` (image `v46`)
- **Version concernée** : `v31-coups-calmes` / image `v47`

## Contexte

Essayées presque toujours séparément, ces techniques n'avaient rien donné : continuation −3 (tri seul), LMR selon
l'historique −7, LMR logarithmique −4, LMP −23. Or la LMR et la LMP dépendent de la qualité du tri. Hypothèse : elles ne
valent qu'ensemble, réglées ensemble.

## Décision / résultat

- `CONT_HIST_PLIES=2` : la continuation compte maintenant dans l'historique lu par la LMR, et elle est gardée d'un
  coup à l'autre (`CONT_HIST_KEEP_PCT`, 100) au lieu d'être effacée.
- `LMR_LOG=1` : départ aux valeurs du SPSA du 22/12, sauf `LMR_LOG_HIST` (100 au lieu de 198, l'historique étant plus large).
- `LMP_DEPTH=4` : quota de `4 + 1,5 d²` coups calmes cherchés, réduit à 60 % si l'éval ne s'améliore pas ; les échecs
  restent cherchés.

Tout désactivé, coups, scores et nœuds sont identiques à `881b771` (150 positions, profondeur 10, `net234l`).

| Réglage | Nœuds à profondeur 11, 150 positions [IC 95 %] |
|---|---|
| continuation + LMR log | ×1,002 [0,942 ; 1,066] |
| LMR log + LMP | ×0,605 [0,562 ; 0,652] |
| les trois | ×0,595 [0,553 ; 0,640] |

Vitesse (portable, 75 positions, profondeur 10, 3 passes) : 2,02 Mn/s désactivé, 1,95 avec la continuation seule, 1,49
avec le bloc ; temps total 5,3 s contre 4,3 s avec le bloc.

Contrôle de fonctionnement : 16 parties en 2+0.1, 3 V / 12 N / 1 D, aucune défaite au temps ni erreur. Un premier essai
en 1+0.02 est inutilisable (59 parties sur 60 perdues au temps, des deux côtés : 50 ms au moins par coup).

## Lecture honnête

- Les mesures ci-dessus ne disent rien de la force : les mesures hors ligne n'ont pas prédit l'Elo jusqu'ici, et 16 parties ne disent rien.
- La continuation ne réduit pas visiblement l'arbre ; la baisse vient surtout de la LMP, qui avait perdu son match.

## Suite (26/12/2026) : match contre la v46, SPRT accepté

| Match | Cadence | Parties | Score | Elo (IC 95 %) |
|---|---|---|---|---|
| bloc (valeurs de départ) vs `881b771` | 10+0.1 | 1 081 | 51,9 % (159 V / 804 N / 118 D) | +13 [+3 ; +24] |

`net234l-512-s8` et table de 256 Mo des deux côtés, sans ponder, 0 défaite au temps. SPRT [0 ; 10] : LLR +3,02 après 538
paires [7, 82, 321, 119, 9], H1 acceptée. VM Spot c2d-highcpu-56, 28 parties en parallèle, de 17 h 44 à 18 h 03 UTC environ.

- Un match arrêté sur un bon score le surestime un peu : le vrai gain est sans doute plus proche de +10 que de +20.
- Le match juge le bloc entier : il ne dit pas quelle brique rapporte.
- Une seule cadence, courte, et le moteur contre lui-même.

## Suite (27/12/2026) : déploiement

Décidé par l'utilisateur, avant le réglage SPSA. `CONT_HIST_PLIES=2`, `LMR_LOG=1` et `LMP_DEPTH=4` deviennent les valeurs
par défaut ; les mettre à 0 redonne la recherche de la v46. Image `v47`, en ligne le 27/12 à 06:30 UTC. Retour arrière :
image `v46`.

Contrôles sur l'image avant la bascule : `perft suite 4` correct, réglages lus par UCI, `ponderhit` et pendule courte
(0,8 s) sans erreur. Signature `bench 13` avec `net234l` : 1 660 078 nœuds (v46 : 2 939 612), la même à chaque passage. À
profondeur fixe par UCI, le nombre de nœuds varie d'un lancement à l'autre, sur la v46 aussi : la graine du mélange des
coups à la racine vient de l'horloge.

Reste non mesuré : la force à cadence plus longue et avec ponder, comme sur Lichess.

## Conséquences et suite

Le bloc vaut mieux que ses parties essayées séparément. Prochaine étape, avec l'accord de l'utilisateur : SPSA des 15
constantes (`tools/spsa.py`, prêt et essayé sur 6 paires), puis SPRT du bloc réglé contre la v47, et déploiement.

## Liens

- Journal : `gs://taudambot-chess-nnue/calmes/arena-20261226-184251/` (dernier fichier : `arena-20261226-180417.log`)
- Fichiers : `engine/src/search.cpp`, `engine/src/search.h`, `tools/spsa.py`
- Fiches liées : [continuation](2026-12-14-correction-continuation-singulieres.md), [LMR log](2026-12-13-lmr-logarithmique.md),
  [LMP](2026-12-13-diagnostic-lmp-prises-perdantes.md)
