# Deux cœurs au lieu d'un : +63 Elo [+52 ; +75] contre la v47

- **Date** : 27/12/2026 (heures en UTC)
- **Type** : Résultat
- **Statut** : En test (code non commité, non déployé)
- **Branche / commit** : `smp-v47` @ `a152ac6`, plus les modifications non commitées
- **Version concernée** : aucune ; référence `v31-coups-calmes` / image `v47`

## Contexte

Le moteur ne cherchait que sur un cœur. La branche `smp-v47` ajoute l'option UCI `Threads` (Lazy SMP) : des recherches
auxiliaires tournent en parallèle et remplissent la table de transposition partagée, sans verrou ; seul le thread
principal gère le temps et choisit le coup. Question : combien vaut un second cœur ?

## Décision / résultat

| Match | Cadence | Parties | Score | Elo (IC 95 %) |
|---|---|---|---|---|
| `Threads=2` vs v47 (1 thread) | 10+0.1 | 1 000 | 59,0 % (238 V / 704 N / 58 D) | +63 [+52 ; +75] |

`net234l-512-s8` et table de 256 Mo des deux côtés, ouvertures du livre, sans ponder, 0 défaite au temps. Nombre de parties
fixé d'avance, pas de SPRT. VM Spot c2d-highcpu-56 (28 cœurs physiques, AMD Milan), 13 parties en parallèle, de 18 h 16 à
18 h 53 environ.

Vitesse sur la même VM, avant le match (4 positions × 3 s, Hash 256, un thread par cœur physique) :

| Threads | n/s | Facteur | Profondeur moyenne |
|---|---|---|---|
| 1 | 2 296 747 | ×1,00 | 19,8 |
| 2 | 4 492 942 | ×1,96 | 20,2 |
| 4 | 9 140 278 | ×3,98 | 20,5 |

## Lecture honnête

- Le gain est net : l'intervalle est loin de 0, et le nombre de parties était fixé d'avance.
- Une seule cadence, courte, sans ponder, et le moteur contre lui-même : le gain sur Lichess n'est pas mesuré.
- Pendant le match, les threads n'étaient pas attachés à des cœurs : deux d'entre eux ont pu partager un cœur par moments.
- La vitesse de `Threads=1` n'a pas été comparée ici à celle de la v47, alors que la table est maintenant lue et écrite
  par accès atomiques.
- 4 threads : vitesse seule, aucun match.

## Conséquences et suite

La VM du bot (t2d-standard-1) n'a qu'un cœur : `Threads=2` n'y apporterait rien. Il faudrait une t2d-standard-2 (2 cœurs
entiers), environ le double des 30,9 €/mois actuels (prix à vérifier), et `Threads: 2` dans `config.yml`. Avant de
déployer : commiter la branche et contrôler la vitesse de `Threads=1`. Décision à prendre par l'utilisateur.

## Liens

- Journal : `gs://taudambot-chess-nnue/smp/arena-20261227-191409/` (dernier fichier : `arena-20261227-185324.log`)
- Fichiers : `engine/src/search.cpp`, `engine/src/search.h`, `engine/src/thread.h`, `engine/src/uci_main.cpp`
- Contrôles : `tools/check_threads.sh`, `tools/smp_bench.sh`
- Fiches liées : [VM du bot](2026-12-08-vm-t2d-standard-1.md), [coups calmes en bloc](2026-12-26-coups-calmes-en-bloc.md)
