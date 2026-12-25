# Le réseau NNUE est intégré à l'exécutable du moteur

- **Date** : 25/12/2026
- **Type** : Décision + résultat
- **Statut** : En test
- **Branche / commit** : `release-ccrl` @ `5a6022c`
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

Vérifications sous Linux (conteneur `debian:bookworm-slim`, g++ 12.2, 64 bits, `x86-64-v3`, PGO + LTO), au commit
`5a6022c` :

| Compilation | Résultat |
|---|---|
| Dépôt complet, lien statique | réseau intégré, `bench 11` à 1 594 317 nœuds, joue depuis un dossier vide, aucune bibliothèque requise, 3,4 Mo |
| `engine/` seul, options de l'image de production | sans réseau intégré ; 1 594 317 nœuds avec le fichier ; `perft suite 4` OK |

## Lecture honnête

- Le jeu est identique : aucun gain d'Elo à attendre. La vitesse varie de 1,93 à 2,17 M n/s d'un essai à l'autre pour
  les deux moteurs, sans écart visible (4 essais chacun).
- L'image Docker complète (avec lichess-bot) n'a pas été reconstruite : seule la compilation du moteur est vérifiée.

## Conséquences et suite

- Compiler les exécutables 64 bits à publier : celui de Linux est prêt à refaire, celui de Windows reste à essayer.
- Jouer contre des moteurs classés au CCRL pour estimer le niveau.
- Au changement de réseau de production, mettre à jour `EMBED_NET` dans `engine/Makefile`.

## Liens

- Fichiers : `engine/src/embedded_net.S`, `engine/src/nnue.cpp`, `engine/src/uci_main.cpp`, `engine/Makefile`
- Commande : `make -C engine BUILD=build-release build-release/taudambot`
