# Élagage des prises perdantes (SEE) : +34 Elo [+17 ; +52], déployé en v27

- **Date** : 13/12/2026 (match de 21:22 à 22:04 UTC environ, déploiement à 22:04 UTC)
- **Type** : Décision + résultat
- **Statut** : Retenue
- **Branche / commit** : `see`, fusionnée dans `nnue` @ `15f5fe8`
- **Version concernée** : `v12-prises-perdantes` / image `v27`

## Contexte

Près des feuilles, seules 3,3 % des prises perdantes cherchées provoquaient une coupure
([diagnostic](2026-12-13-diagnostic-lmp-prises-perdantes.md)). L'élagage en quiescence seul avait donné
+11 [−15 ; +38] sur la branche `elagage`, avec net1 et avant les autres élagages.

## Décision / résultat

`see_ge` calcule l'échange complet sur la case d'arrivée, sans jouer les coups. Deux usages :

- en quiescence, toute prise dont l'échange perd du matériel est ignorée ;
- jusqu'à la profondeur 4, hors PV et hors échec, une prise qui perd plus de 100 par demi-coup est sautée, sauf
  si elle donne échec.

| Match | Cadence | Parties | Score | Elo (IC 95 %) |
|---|---|---|---|---|
| avec vs sans (moteur de la `v25`, `a516670`), GCP c2d-highcpu-16 | 10+0.1 | 737 | 54,9 % (214 V / 381 N / 142 D) | +34 [+17 ; +52] |

net2-512 des deux côtés, 0 défaite au temps. Nœuds à profondeur 10 sur 150 positions : × 0,848.

Vérifications : `see_ge` concorde avec un calcul indépendant sur 493 659 comparaisons (hors promotions et prises en
passant). Après report sur la `v26`, coups, scores et nœuds sont identiques à la version du match sur 549 positions,
et identiques à la `v26` quand l'élagage est coupé.

## Lecture honnête

- Match prévu en 1 000 parties, arrêté à 737 après la décision de déployer, prise vers 300 parties (+43 à ce
  moment-là). Le gain réel est sans doute un peu plus faible que +34.
- Une seule cadence, courte. Les deux élagages n'ont pas été mesurés séparément.
- Mesuré contre la `v25` ; la `v26` joue à l'identique, en plus rapide.

## Conséquences et suite

- Retour arrière : image `v26`.
- Variante à tester : fou (330) prend cavalier (320) défendu passe pour une perte de 10 et est ignoré en quiescence.
- `SEE_MAX_DEPTH`, `SEE_MARGIN` et `QS_SEE` sont des options UCI ; les deux premières peuvent être réglées par SPSA.
- Constaté au passage, antérieur à ce changement : le moteur plante sur une FEN dont les droits de roque sont
  incohérents avec la place du roi (ex. `2k4r/1pp1b3/p4p2/6pp/3PN3/1P1K1P1P/P2P4/7R w k -`). Impossible en partie,
  mais gênant pour les outils qui lisent des FEN mal formées.

## Liens

- Code : `engine/src/search.cpp` (`see_ge`, `negamax`, `quiescence`)
- Journal : `data/see-match1-final.log` (worktree `chessbot-see`), copies dans `gs://taudambot-chess-nnue/see/`
- Déploiements : `VERSIONS.md`
