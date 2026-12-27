# Gen 4 : départs à moins de 300 cp, 487 778 nouvelles ouvertures, 3 500 nœuds par coup

- **Date** : 24/12/2026 (heures en UTC)
- **Type** : Décision + résultat
- **Statut** : Retenue, déployée le 26/12
- **Branche / commit** : `nnue` @ `840824b` (moteur de la `v42`), plus `tools/gcp_datagen.sh` modifié, non commité
- **Version concernée** : `v30-donnees-gen4` / image `v46`

## Contexte

`net23-512-s8` vient des gen 2 et 3 (1,26 Md de positions), jouées depuis les mêmes 175 034 départs. En gen 3, environ
19 % des parties partaient entre 300 et 500 cp ([idées](../idees.md)). L'utilisateur veut des départs à moins de 300 cp
et beaucoup de positions.

## Décision

| Réglage | Gen 3 | Gen 4 |
|---|---|---|
| Réseau | `net2-512-s8` | `net23-512-s8` |
| Départs | 175 034, demi-coups 6 à 12 | 487 778 nouveaux, demi-coups 8 à 24, ceux des gen 2 et 3 retirés |
| `--random-plies` | 4 (4 ou 5 coups) | 2 (2 ou 3 coups) |
| `--max-opening-score` | 500 | 300 |
| `--win-score` | 1500 | 1000 |
| `--nodes` | 5000 | 3500 |

- La limite de 300 cp porte sur le **départ** des parties. Les positions plus déséquilibrées qui suivent sont gardées :
  le réseau doit savoir les noter, et le score écrit sur chaque ligne permet de filtrer à l'entraînement.
- **3 500 nœuds** : le moteur actuel dépasse plus sa limite souple que celui de la gen 3. Essais sur le portable
  (45 à 48 s chacun, 1 200 à 2 000 recherches) :

| Moteur | `--nodes` | Nœuds par recherche | Profondeur moyenne |
|---|---|---|---|
| gen 3 (`418205e`) | 5000 | 8 042 | 5,79 |
| actuel (`840824b`) | 5000 | 11 279 | 7,56 |
| actuel | 3500 | 7 947 | 7,22 |
| actuel | 2500 | 5 613 | 6,48 |

- `gcp_datagen.sh` dépose maintenant le journal de chaque tranche dans le bucket (idée G10).

## Lancement

- VM Spot `datagen-20261224-101755` (c2d-highcpu-4), 30 h à partir de 09:19 le 24/12.
- `datagen-20261224-104356` et `-104403` (c2d-highcpu-16), `-104410` (c2d-highcpu-8) : lancées vers 09:44, après la fin
  du match des couches qui occupait le quota ; fin de génération le 25/12 à 15:45.
- Débit sur la première VM, après une minute : 176 à 184 positions/s par vCPU (119 à 128 avec 5 000 nœuds, 216 en gen 3).
  Sur les trois suivantes, au démarrage : 222 à 224. Attendu avec 44 vCPU : environ 1 Md de positions, pour 8 à 10 $
  (estimation).

## Suite (25/12/2026) : génération terminée

2 640 tranches, 15,5 Go, dernier dépôt à 15:44 : **1 035 804 908 positions**, 13 195 864 parties gardées, 8 605 590 jetées
(39 %), d'après le total de chaque journal. Aucune VM restante. Deux tranches relues : 67 % des positions sous 300 cp.

Entraînement décidé par l'utilisateur le 25/12 : `net234l-512-s8`, sur gen 2 + 3 + 4 (environ 2,3 Md de positions), avec
l'architecture à couches de `net23l` et les mêmes réglages (`--hidden 512 --buckets 8 --epochs 8 --shuffle-files 32
--layers`), pour que seules les données changent. Estimation : 8 h, 7,50 $. Disque de 350 Go au lieu de 200 (nouvelle
option `--disk` de `tools/gcp_train.sh`). Premiers essais de lancement refusés, plus de GPU L4 libre en `europe-west1`.

La validation se fait sur le dernier fichier, donc sur la gen 4 : elle **ne se compare pas** à celle de `net23l`
(0,01021), faite sur la gen 3. Juge de paix : un match contre `net23l`, le réseau en ligne.

Premier entraînement (25/12, 18:37) perdu : VM Spot reprise par Google après 24 min, avant la première époque.
Relancé le 26/12 à 07:07 à la demande de l'utilisateur, toujours en Spot, mêmes réglages. `tools/gcp_train.sh` a une nouvelle
option `--continue` : après une interruption, la même commande repart de la dernière époque déposée dans GCS.

Terminé le 26/12 à 15:28, sans interruption : 2 307 271 671 positions, 8 époques de 57 min, disque rempli à 205 Go.

| Époque | Entraînement | Validation (gen 4) |
|---|---|---|
| 1 | 0,01009 | 0,01070 |
| 2 | 0,00976 | 0,01075 |
| 3 | 0,00971 | 0,01136 |
| 4 | 0,00969 | 0,00993 |
| 5 | 0,00967 | 0,00986 |
| 6 | 0,00968 | 0,01007 |
| 7 | 0,00970 | 0,00941 |
| 8 | 0,00974 | 0,00960 |

Neurones triés par `tools/sort_neurons.py` : 51 groupes actifs au lieu de 76, mêmes scores sur 1 000 positions.
Match lancé à 15:32 contre `net23l`, avec l'époque 8 (choix fait avant de voir sa validation) : moteur `nnue` 6b57086 des
deux côtés, 10+0.1, table de 256 Mo, SPRT [0 ; 10], 4 000 parties au plus.

## Suite (26/12/2026) : match gagné contre `net23l`

| Match | Cadence | Parties | Score | Elo (IC 95 %) | SPRT [0 ; 10] |
|---|---|---|---|---|---|
| `net234l-512-s8` contre `net23l-512-s8` | 10+0.1 | 302 | 56,5 % (76 V / 189 N / 37 D) | +45 [+21 ; +69] | LLR +3,03, H1 acceptée |

0 défaite au temps. Paires : [3, 20, 68, 53, 6]. VM `arena-20261226-163221` (c2d-highcpu-56), terminé à 15:44, VM supprimée.

## Suite (26/12/2026) : époque 7 contre époque 8

L'époque 7 avait la meilleure validation (0,00941 contre 0,00960). Neurones triés aussi (51 groupes actifs), mêmes réglages.

| Match | Cadence | Parties | Score | Elo (IC 95 %) | SPRT [0 ; 10] |
|---|---|---|---|---|---|
| époque 7 contre époque 8 | 10+0.1 | 764 | 48,9 % (109 V / 529 N / 126 D) | −8 [−21 ; +6] | LLR −3,00, H0 acceptée |

0 défaite au temps. VM `arena-20261226-165007`, terminé à 16:07, VM supprimée. **L'époque 8 est gardée** : la 7 n'apporte pas
les 10 Elo cherchés. L'intervalle contient 0, donc la 8 n'est pas prouvée plus forte que la 7.

## Suite (26/12/2026) : déploiement

Décidé par l'utilisateur. Image `v46` : moteur de la `v45` (`nnue` 6b57086), réseau `net234l-512-s8-tri`. Vitesse comparée à la
`v45` en alternance sur deux VM Spot t2d-standard-1 (6 positions × 2 s, 4 manches) : **−1,4 % de n/s** [−2,8 ; −0,1].
En ligne à 16:23 UTC. Retour arrière : image `v45`.

La bascule a eu lieu **en pleine partie** (`AV3vaESR`, 66e coup), par erreur : `users/status` de Lichess n'indiquait pas
« playing ». Le bot a repris la partie en quelques secondes, avec une table vide. Il était déjà perdant avant (−350 à −500 cp
depuis le 53e coup). Partie à cheval sur les deux versions.
Corrigé le jour même : `lichess-bot-service/gcp/bascule.sh` interroge maintenant `api/account/playing` avec le jeton du bot.

## Lecture honnête

- Le gain est établi, sa taille beaucoup moins : 302 parties, et un SPRT arrêté tôt surestime en moyenne l'écart.
- Mesuré à 10+0.1 seulement, pas à cadence longue ni avec réflexion.
- La validation ne départage pas deux époques voisines : la 7, 2 % meilleure, n'a pas gagné son match.
- Cinq réglages changent d'un coup : on ne saura pas lequel a compté.
- Environ 40 % des départs sont jetés (plus de 300 cp après les coups au hasard), pour le prix d'une recherche chacun.
- Première minute de la VM : 68 % des positions sous 300 cp, 98 % sous 1 000 cp.

## Conséquences et suite

`net234l-512-s8` remplace `net23l` en ligne. L'exécutable autonome (`engine/Makefile`, `EMBED_NET`) intègre encore `net23l`, le
réseau du match CCRL.

Prévu au départ : entraînement `--hidden 512 --buckets 8` sur gen 2 + 3 + 4, puis match contre `net23-512-s8` (remplacé
par la suite ci-dessus). À lancer avec l'accord de
l'utilisateur (environ 8 $ de plus selon les [idées](../idees.md)).

## Liens

- Données : `gs://taudambot-chess-nnue/gen4/`
- Réseau : `gs://taudambot-chess-nnue/nets/net234l-512-s8/`, version triée `lichess-bot-service/net234l-512-s8-tri.bin`
- Journaux des matchs : `gs://taudambot-chess-nnue/gen4-match/` (`arena-20261226-163221`, puis `-165007` pour l'époque 7)
- Commandes et ouvertures, hors dépôt : `data/datagen4/` (`launch.sh`, `wait-and-launch.sh`, `openings.txt`)
- Fiche liée : [Données gen 3](2026-12-18-gen3-donnees.md)
