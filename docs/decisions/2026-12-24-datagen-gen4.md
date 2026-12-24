# Gen 4 : départs à moins de 300 cp, 487 778 nouvelles ouvertures, 3 500 nœuds par coup

- **Date** : 24/12/2026 (heures en UTC)
- **Type** : Décision
- **Statut** : En test (génération lancée, ni entraînement ni match)
- **Branche / commit** : `nnue` @ `840824b` (moteur de la `v42`), plus `tools/gcp_datagen.sh` modifié, non commité
- **Version concernée** : aucune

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
- c2d-highcpu-16, -16 et -8 : lancement automatique depuis le portable quand le match des couches
  (`arena-20261224-100628`, 56 vCPU sur un quota de 64) sera fini, 30 h aussi.
- Débit sur la première VM, après une minute : 176 à 184 positions/s par vCPU (119 à 128 avec 5 000 nœuds, 216 en gen 3).
  Attendu avec 44 vCPU : environ 860 M de positions, pour 8 à 10 $ (estimation).

## Lecture honnête

- Aucun gain n'est mesuré : seul un match contre `net23` dira si ces données valent mieux.
- Cinq réglages changent d'un coup : on ne saura pas lequel a compté.
- Environ 40 % des départs sont jetés (plus de 300 cp après les coups au hasard), pour le prix d'une recherche chacun.
- Première minute de la VM : 68 % des positions sous 300 cp, 98 % sous 1 000 cp.

## Conséquences et suite

Entraînement `--hidden 512 --buckets 8` sur gen 2 + 3 + 4, puis match contre `net23-512-s8`. À lancer avec l'accord de
l'utilisateur (environ 8 $ de plus selon les [idées](../idees.md)).

## Liens

- Données : `gs://taudambot-chess-nnue/gen4/`
- Commandes et ouvertures, hors dépôt : `data/datagen4/` (`launch.sh`, `wait-and-launch.sh`, `openings.txt`)
- Fiche liée : [Données gen 3](2026-12-18-gen3-donnees.md)
