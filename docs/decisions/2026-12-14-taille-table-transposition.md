# Table de transposition de 256 Mo au lieu de 16, déployée en v29 : +44 Elo [+23 ; +64]

- **Date** : 14/12/2026 (résultat final le 15/12/2026)
- **Type** : Décision + résultat
- **Statut** : Retenue (confirmée par le match complet)
- **Branche / commit** : `nnue` @ `c4aa5f4` (sondage initial sur `2987939`)
- **Version concernée** : `v14-hash-256` / image `v29`

## Contexte

`config.yml` garde 16 Mo (524 288 entrées) parce que la table est vidée à chaque coup, ce qui coûterait trop en
bullet. Ce choix date du 06/12. En rapide, une recherche dépasse 10 millions de nœuds : la table est saturée.

## Décision / résultat

6 positions (5 de milieu de partie, 1 finale de pions), `go movetime 15000`, net2-512, une passe par taille, portable
(binaire 32 bits, `-march=haswell`). Comparaison à la plus grande profondeur atteinte par les trois tailles, moyennes
géométriques par rapport à 16 Mo. Vidage : médiane de 15 `go depth 1`.

| Hash | Nœuds | Temps | Vidage par coup |
|---|---|---|---|
| 16 Mo | 1 | 1 | 2,2 ms |
| 64 Mo | × 0,879 | × 0,886 | 9,2 ms |
| 128 Mo | non mesuré | non mesuré | 15,6 ms |
| 256 Mo | × 0,627 | × 0,624 | 32,6 ms |

## Lecture honnête

- 6 positions, une seule passe, et l'ordre des coups à la racine est aléatoire : l'ordre de grandeur est fragile.
  À 64 Mo, 3 positions sur 6 demandent plus de nœuds qu'à 16 Mo ; à 256 Mo, toutes en demandent moins.
- Le gain en Elo n'est pas mesuré. L'arène en 10+0.1 ne peut pas le montrer : les recherches y sont trop courtes.
- Temps relevés sur le portable, pas sur la t2d du bot.

## Conséquences et suite

Match 16 contre 128 ou 256 Mo à une cadence longue (60+1 au moins), puis contrôle en bullet, où le vidage pèse.
Garder la table d'un coup à l'autre (branche `tt-persistante`) supprimerait le vidage.

## Suite (14/12/2026)

- **Banc sur GCP** (t2d-standard-8, moteur de la `v27` sans vidage, 60 positions, 25 s), arrêté à 348 recherches sur
  600 pour lancer le match. Temps pour atteindre la même profondeur, par rapport à 16 Mo :

| Réflexion | 64 Mo | 128 Mo | 256 Mo | 512 Mo |
|---|---|---|---|---|
| 2 s | × 0,64 [0,54 ; 0,76] | × 0,62 [0,53 ; 0,72] | × 0,51 [0,42 ; 0,61] | × 0,53 [0,44 ; 0,63] |
| 5 s | × 0,42 [0,35 ; 0,51] | × 0,40 [0,33 ; 0,47] | × 0,33 [0,27 ; 0,40] | × 0,34 [0,28 ; 0,41] |

- **Vidage supprimé** (branche `hash`, reporté sur `nnue`) : chaque entrée porte le numéro de la recherche qui l'a écrite.
  Coup, score et nœuds identiques à la `v28` sur 60 positions (profondeur 11). Avec le vidage, 256 Mo faisait tomber
  le moteur à la profondeur 1 sous 2 s de pendule sans incrément ; sans vidage, il atteint 7 à 8, comme à 16 Mo.
- **Taille retenue pour le match : 256 Mo.** La règle fixée avant le banc (la plus petite taille que doubler n'améliore
  pas nettement entre 2 et 5 s) désignait à la lettre 64 Mo, car 128 contre 64 n'est pas net. Elle était mal posée :
  256 bat nettement 128. 512 Mo gagne encore à 5 s contre 256, pas à 2 s.
- **Match** : 256 Mo contre la `v28` à 16 Mo, 400 parties en 60+1 avec réflexion sur le temps adverse (résultat plus bas).

## Déploiement (14/12/2026)

Déployé à la demande de l'utilisateur, alors que le match tournait encore. Score à ce moment-là (copie des logs de
22 h 00 UTC) : **+52 Elo [+16 ; +90]**, 114 parties (28 victoires, 75 nulles, 11 défaites), 57,5 %.

- **À lire avec prudence** : regarder un match en cours et s'arrêter sur un bon score surestime le gain. Seul le
  résultat sur 400 parties comptera.
- Code reporté sur `nnue` : coups, scores et nœuds identiques à la `v28` sur 300 positions (profondeur 9, même taille
  de table). À 1,5 s de pendule sans incrément, profondeur moyenne 7,9 avec 256 Mo, 8,0 pour la `v28`
  (30 positions, portable).
- Retour arrière : image `v28`, qui contient aussi son `config.yml` à 16 Mo. Ne pas mettre `Hash: 256` sur une image
  antérieure à la `v29` : le vidage y coûterait trop.

## Résultat final (15/12/2026)

VM `arena-20261214-212851` (t2d-standard-8 Spot, 4 parties en parallèle), ouvertures du livre jouées avec les deux
couleurs, réflexion sur le temps adverse des deux côtés. A = moteur sans vidage (branche `hash`, même code que
`c4aa5f4`), B = moteur de la `v28`. Fin entre 02 h 31 et 02 h 41 UTC, VM supprimée.

| Match | Cadence | Parties | Score | Elo (IC 95 %) |
|---|---|---|---|---|
| 256 Mo sans vidage vs `v28` à 16 Mo | 60+1 | 400 | 56,2 % (97 V / 256 N / 47 D) | +44 [+23 ; +64] |

- Aucune défaite au temps, d'un côté comme de l'autre.
- Sur les 286 parties jouées après le déploiement : 69 victoires, 181 nulles, 36 défaites (55,8 %). Le score
  provisoire n'était donc pas un pic passager ; il a seulement un peu baissé, comme attendu.
- La borne basse (+23) est bien au-dessus du seuil fixé avant le match (environ −10 à −15 Elo) : la `v29` reste en
  production.
- Ce que le match ne dit pas : il ne teste que le 60+1. Le bullet sans incrément (1+0, 3+0) n'a été vérifié que par
  la profondeur atteinte (7 à 8 sous 2 s de pendule, comme à 16 Mo), pas par des parties. 512 Mo n'a pas été joué.
- Journal : `gs://taudambot-chess-nnue/hash/arena-20261214-212851/arena-20261215-032058.log`.

## Liens

- Fichiers : `lichess-bot-service/config.yml`, `engine/src/uci_main.cpp` (`DEFAULT_HASH_MB`)
