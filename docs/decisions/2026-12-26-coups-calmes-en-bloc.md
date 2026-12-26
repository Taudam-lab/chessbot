# Continuation, LMR logarithmique et LMP codées en bloc, à régler puis à juger ensemble

- **Date** : 26/12/2026
- **Type** : Décision + résultat (hors ligne)
- **Statut** : En test (aucun match de force joué)
- **Branche / commit** : `recherche-calmes`, non commitée, à partir de `881b771` (image `v46`)
- **Version concernée** : aucune ; tout est désactivé par défaut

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

- Rien ici ne mesure la force : les mesures hors ligne n'ont pas prédit l'Elo jusqu'ici, et 16 parties ne disent rien.
- La continuation ne réduit pas visiblement l'arbre ; la baisse vient surtout de la LMP, qui avait perdu son match.

## Conséquences et suite

SPSA de 15 constantes (`tools/spsa.py`, prêt et essayé sur 6 paires), puis SPRT contre `881b771`, avec l'accord de
l'utilisateur.

## Liens

- Fichiers : `engine/src/search.cpp`, `engine/src/search.h`, `tools/spsa.py`
- Fiches liées : [continuation](2026-12-14-correction-continuation-singulieres.md), [LMR log](2026-12-13-lmr-logarithmique.md),
  [LMP](2026-12-13-diagnostic-lmp-prises-perdantes.md)
