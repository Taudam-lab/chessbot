# Une position déjà jouée ne compte comme nulle qu'à sa troisième occurrence

- **Date** : 01/01/2027
- **Type** : Décision + résultat
- **Statut** : Retenue, sans match (choix de l'utilisateur), déployée le 02/01/2027 à 12:29 UTC (image `v50`, tag `v34-fausses-nulles`)
- **Branche / commit** : `fausses-nulles` @ `c1c15e4`, depuis `main` @ `32336e9` (v49)
- **Version concernée** : `v34-fausses-nulles` / image `v50` (retour arrière : image `v49`) ; le défaut est dans toutes les images jusqu'à la v49 et dans la release v1.0

## Contexte

La recherche notait 0 toute position déjà vue une fois dans la partie : en position perdante, le moteur croyait pouvoir forcer une nulle
que l'adversaire pouvait refuser. Le générateur de données NNUE arrêtait aussi la partie en nulle à la première répétition.

## Décision / résultat

Correctif du 15/12 (`repetition` @ `368d819`) repris sur la v47. Position jouée avant la racine : nulle à la troisième occurrence. Position
vue depuis la racine : nulle à la deuxième, comme avant. `datagen` applique la règle (troisième occurrence).

| Contrôle | Avant | Après |
|---|---|---|
| 60 positions perdantes (−250 à −900), un aller-retour dans l'historique, profondeur 10 : scores à 0 | 60 | 0 |
| Les mêmes, score médian sans / avec l'aller-retour | −484,5 / 0 | −491 / −457,5 |
| `bench 13` (sans historique), nœuds | 1 660 078 | 1 660 078 |

`perft suite 5` : tout est OK, avec un contrôle des répétitions ajouté à `make test`.

Refait le 02/01/2027 sur la v49 (`net234m`) : 60 scores à 0 avant, 0 après (médiane 0 → −485,5), `bench 13` à 2 216 288 nœuds des deux
côtés, `perft suite 5` OK. Vitesse comparée sur la v48 seulement, sur le portable : 1,57 M n/s avant, 1,59 M après (médiane de 7), dans le bruit.

## Lecture honnête

- Aucun Elo mesuré sur la v47 ni sur la v49. Sur la v29, la même correction avait donné +3 [−16 ; +23].
- Les 19 coups relevés en ligne n'ont pas été rejoués : le journal ne garde que les coups du bot.
- `datagen` essayé 48 s seulement (une quarantaine de parties par version) : il fonctionne, l'effet sur les données n'est pas mesuré.

## Conséquences et suite

En ligne dans l'image `v50`. À utiliser pour la gen 5.

## Liens

- Fichiers : `engine/src/position.cpp` (`is_repetition`), `search.cpp` (`is_draw`), `datagen_main.cpp`, `perft_main.cpp`
