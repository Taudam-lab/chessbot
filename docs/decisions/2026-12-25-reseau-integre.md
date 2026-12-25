# Le réseau NNUE est intégré à l'exécutable du moteur

- **Date** : 25/12/2026
- **Type** : Décision + résultat
- **Statut** : En test
- **Branche / commit** : `release-ccrl` @ `6b57086`
- **Version concernée** : aucune (rien n'est déployé ; l'image de production n'est pas concernée)

## Contexte

Le but est de proposer Taudambot aux testeurs du CCRL. Le moteur et son réseau étaient deux fichiers : sans
l'option `EvalFile`, `taudambot` jouait avec l'évaluation classique, bien plus faible, sans le signaler. Un
testeur pouvait donc mesurer le mauvais moteur.

## Options envisagées

- **Livrer deux fichiers avec un mode d'emploi** : rien à coder, mais un oubli fausse le classement.
- **Copier le réseau dans l'exécutable** : un seul fichier, environ 0,9 Mo de plus. Retenue.

## Décision / résultat

- `engine/src/embedded_net.S` copie `net23l-512-s8-tri.bin` dans `taudambot` à la compilation (`EMBED_NET` du
  `Makefile`), et le moteur le charge au démarrage.
- `EvalFile` vaut `<internal>` par défaut. Vide ou `<empty>` désigne aussi le réseau intégré, car des interfaces
  renvoient la valeur par défaut de chaque option ; l'évaluation classique se demande par `<classical>`.
- Sans le dossier `lichess-bot-service/` (image Docker, VM de `tools/gcp_*.sh`), rien n'est intégré et le moteur se
  comporte comme avant.

Vérifications sous Windows (MinGW 32 bits, `-O3 -march=native`), contre le moteur de `nnue` @ `6b57086` :

| Vérification | Résultat |
|---|---|
| `bench 11`, réseau intégré, ancien moteur avec le fichier | 1 594 317 nœuds et mêmes coups dans les deux cas |
| `bench 9` avec l'ancien réseau `net23-512-s8.bin` | identique |
| 10 cas d'`EvalFile` (défaut, vide, fichier, absent, invalide…) | conformes |
| `tools.check_uci`, 2 parties | tout est OK |
| Compilation PGO + LTO | 1 594 317 nœuds |

## Lecture honnête

- Le jeu est identique : aucun gain d'Elo à attendre. La vitesse varie de 1,93 à 2,17 M n/s d'un essai à l'autre pour
  les deux moteurs, sans écart visible (4 essais chacun).
- **La compilation sous Linux n'a pas été testée** (Docker arrêté), alors que l'assembleur a une partie propre à
  Linux.

## Conséquences et suite

- Tester la compilation sous Linux, puis compiler des exécutables 64 bits à publier.
- Jouer contre des moteurs classés au CCRL pour estimer le niveau.
- Au changement de réseau de production, mettre à jour `EMBED_NET` dans `engine/Makefile`.

## Liens

- Fichiers : `engine/src/embedded_net.S`, `engine/src/nnue.cpp`, `engine/src/uci_main.cpp`, `engine/Makefile`
- Commande : `make -C engine BUILD=build-release build-release/taudambot`
