# Nouveau mélange des données d'entraînement : des tranches tirées dans tous les fichiers

- **Date** : 27/12/2026 (heures en UTC)
- **Type** : Décision + résultat
- **Statut** : Retenue (codé et vérifié ; `net234l` prolongé de 4 époques : +6 [+0 ; +12] sur 4 000 parties, sans verdict SPRT ; mis en ligne le 01/01/2027 sur décision de l'utilisateur)
- **Branche / commit** : `melange-donnees`, créée depuis `a152ac6` (moteur de la `v47`)
- **Version concernée** : `v32-net234m` (image `v48`) pour le réseau ; le moteur ne change pas

## Contexte

L'entraînement chargeait 32 fichiers entiers à la fois, sur 5 381. Les 79 positions d'une partie (moyenne de la gen 4), qui se ressemblent
et ont le même résultat, passaient donc ensemble, en 0,6 % d'une époque. Après l'époque 1, `net234l` fait un quart d'erreur en moins sur les
fichiers qu'il vient de voir, et l'oublie en quelques groupes (diagnostic du 27/12, fiche pas
encore commitée).

## Options envisagées

- **Des groupes plus gros** (`--shuffle-files 256`) : rien à coder, mais 22 Go de mémoire au pic avec l'ancien code, et une partie reste
  concentrée dans 5 % de l'époque.
- **Des tranches tirées dans tous les fichiers** (retenue) : même mémoire qu'avant, une partie est dispersée sur toute l'époque.
- **Un mélange complet sur disque** : parfait, mais deux passes et deux fois plus de disque pendant la conversion.

## Décision / résultat

Chaque fichier est mélangé à la conversion et coupé en 64 tranches (`--slices`). À chaque époque, les tranches sont tirées dans tous les
fichiers, par groupes de `--shuffle-files` × 64. La validation garde les mêmes 200 000 positions qu'avant : les erreurs restent comparables aux
anciens journaux. `--slices 1` redonne l'ancien mélange.

| | Ancien | Nouveau |
|---|---|---|
| Fichiers dans un groupe (échelle de `net234l`) | 32 | 1 712 |
| Positions d'une même partie dans un groupe | 79 | 2,2 en moyenne (parties présentes) |
| Mémoire au pic pour un groupe de 82 Mo | 256 Mo | 100 Mo |
| Lecture sur le portable, fichiers en cache (3 passages) | 3,72 ; 4,34 ; 4,12 M positions/s | 8,77 ; 8,28 ; 8,64 M positions/s |

**Vérifications** : chaque position est vue une seule fois par époque (39 combinaisons de tranches, groupes et lots sur données
synthétiques) ; sur 3 fichiers réels (1 212 241 positions), positions, validation et entrées du réseau identiques à l'ancienne version ; une
lecture incomplète est signalée ; reprise (`--start-epoch`), arrêt après l'époque 1 (`--stop-above`) et fichier unique fonctionnent ; un petit
réseau entraîné puis exporté donne les mêmes scores en Python et dans le moteur (400 positions).

**Petit entraînement comparatif**, sur le portable : réseau à couches de 32 neurones, 20 fichiers gen 4 (8 090 228 positions), groupes de la
taille de 2 fichiers, 2 époques, 2 graines. Mêmes poids de départ, mêmes données, même nombre de pas. Validation sur 216 102 positions de
2 autres fichiers :

| Moment | Taux d'apprentissage | Ancien (graines 1 ; 2) | Nouveau | Écart |
|---|---|---|---|---|
| Époque 0,5 | 8,5e-4 | 0,01545 ; 0,01543 | 0,01501 ; 0,01501 | −2,8 % ; −2,7 % |
| Époque 1 | 5,1e-4 | 0,01427 ; 0,01434 | 0,01399 ; 0,01405 | −2,0 % ; −2,0 % |
| Époque 1,5 | 1,6e-4 | 0,01374 ; 0,01391 | 0,01366 ; 0,01366 | −0,6 % ; −1,8 % |
| **Réseau fini** | 1e-5 | 0,01353 ; 0,01363 | 0,01353 ; 0,01352 | **0,0 % ; −0,8 %** |

Après l'époque 1, l'ancien mélange fait 9 % d'erreur en moins sur les 2 derniers fichiers vus (0,01253 contre 0,01380 ; 0,01259 contre
0,01388). Sur le réseau fini, il n'en reste pas trace.

## Lecture honnête

- Le défaut est corrigé : plus d'apprentissage par cœur, et 2 à 3 % d'erreur en moins pendant la première moitié de l'entraînement.
- Mais la baisse du taux d'apprentissage efface presque tout : 0 et −0,8 % sur le réseau fini, trop peu pour conclure avec 2 graines.
- Petite échelle. Sur `net234l`, l'effet après l'époque 1 était plus fort (un quart d'erreur en moins sur les derniers fichiers, contre 9 %
  ici) : le gain réel peut être plus grand, rien ne le montre.
- La validation après l'époque 1 ne dit donc rien du réseau fini : `--stop-above 0.0107` n'arrêterait qu'un entraînement raté, il ne
  permet pas de savoir tôt si le mélange rapporte.
- Vitesse de lecture mesurée sur le portable, fichiers déjà en cache. Sur la VM, l'entraînement va à la même vitesse qu'avant (voir plus bas).

## Conséquences et suite

Un entraînement payant à l'identique, seulement pour ce mélange (environ 8 h, 7 $ en Spot, puis un match à 0,50 $), n'est pas conseillé : le
gain attendu est faible, sans doute sous ce qu'un SPRT [0 ; 10] peut confirmer. Le nouveau mélange est le réglage par défaut du script : le
prochain réseau entraîné (gen 5, couche plus large) en profitera sans surcoût. Aucun changement de commande : `--shuffle-files 32` garde sa
mémoire. Décision laissée à l'utilisateur.

**Idée de l'utilisateur (27/12 au soir) : repartir de `net234l` et faire 4 époques de plus avec ce mélange**, sur les mêmes données. Deux fois moins
cher qu'un entraînement complet : 4 × 57 min et environ 40 min de préparation, soit environ 4 h 30 et 3,60 $ en Spot, plus le match à 0,50 $.
**Lancé le 27/12 à 19h59 UTC** avec son accord : VM Spot `train-net234m-512-s8-20261227-205858` (g2-standard-16, europe-west1-b), fin prévue vers
00h30 UTC, supprimée par Google au plus tard à 02h59 UTC. Préparation :

- option `--from gs://…/RESEAU.pt` ajoutée à `tools/gcp_train.sh` (vérifiée par `--dry-run` ; avec `--continue`, elle ne sert que si aucune époque
  n'est encore déposée) ;
- `net234l-512-s8.pt` relu par le nouveau code donne 0,00960 sur les 200 000 positions de validation, comme dans son journal : la ligne
  « avant entrainement » de la VM devait afficher la même valeur, et c'est le cas ;
- petit essai : les 2 réseaux finis avec l'ancien mélange, repris pendant 1 époque (la moitié de plus) avec le nouveau. Validation après
  reprise, selon le taux de départ : −0,9 % et −0,9 % à 1e-4 ; −1,8 % et −1,9 % à 5e-4 ; −2,3 % et −2,4 % à 1e-3. D'où un départ à 1e-3,
  comme l'entraînement d'origine. Ces réseaux n'ont vu que 16 M de positions, contre 18 Md pour `net234l` : le gain réel sera plus faible.

```bash
tools/gcp_train.sh --name net234m-512-s8 --from gs://taudambot-chess-nnue/nets/net234l-512-s8/net234l-512-s8.pt \
  --data gs://taudambot-chess-nnue/gen2 --data gs://taudambot-chess-nnue/gen3 --data gs://taudambot-chess-nnue/gen4 \
  --disk 350 --hours 7 --detach -- --hidden 512 --buckets 8 --epochs 4 --lr 1e-3 --shuffle-files 32 --layers
```

La même option servirait pour une gen 5 : 4 époques depuis le meilleur réseau au lieu de 8 depuis zéro.

## Résultat des 4 époques de plus (28/12/2026) : aucun gain mesurable sur la validation

Entraînement fini le 28/12 à 00h30 UTC, 671 000 à 675 000 positions/s comme `net234l` (la lecture des données n'est pas le facteur limitant sur
la VM). VM et disque supprimés. Coût estimé : environ 4 $ (4 h 30 de GPU, plus le disque jusqu'à la suppression).

| | départ | époque 1 | époque 2 | époque 3 | époque 4 |
|---|---|---|---|---|---|
| Validation (200 000 positions) | 0,00960 | 0,00988 | 0,00977 | 0,00956 | 0,00958 |

Comparaison position par position de `net234m` et `net234l` sur les 403 553 positions du fichier de validation, jamais vues à l'entraînement
(intervalle à 95 %, par blocs de 400 positions) : **−0,09 % [−0,35 ; +0,17]**. Les deux réseaux diffèrent pourtant de 18 centipions en moyenne
(|score| < 600) : 4 époques de plus l'ont changé sans le rendre plus juste. La validation ne prédit pas exactement l'Elo (époque 7 de `net234l` :
erreur 2 % plus basse, mais −8 [−21 ; +6] en match), donc seul un match peut trancher ; gain attendu proche de zéro.

Neurones triés (`net234m-512-s8-tri.bin`) : 48 groupes actifs au lieu de 72, mêmes évaluations que le fichier brut sur 6 000 positions, moteur =
Python sur 500, même recherche à graine fixe. Match contre `net234l` lancé le 01/01/2027 avec l'accord de l'utilisateur.

## Match contre `net234l` (01/01/2027) : +6 [+0 ; +12], sans verdict

Même moteur (v47, `a152ac6`) des deux côtés, 10+0.1, ouvertures du livre, Hash 256, SPRT [0 ; 10] plafonné à 4 000 parties, VM Spot c2d-highcpu-56
(28 parties en parallèle), de 18h02 à 19h12 UTC, environ 0,50 $. Journal : `data/arena-20270101-190147-final.log`.

- `net234m` : 627 victoires, 559 défaites, 2 814 nulles, soit 50,8 % et **+6 Elo [+0 ; +12]** (probabilité d'être plus fort : 97,6 %).
- SPRT : 2 000 paires [27, 372, 1140, 428, 33], LLR +1,16 (maximum relevé +2,65 après 1 550 paires) : plafond atteint avant toute conclusion.
- Aucune défaite au temps. En cours de match : +10 à 447 parties, +11 à 902, +7 à 1 784, +5 à 2 285, +7 à 3 326.

Le gain est probable mais petit, et pas validé au seuil habituel. Le réseau a la même taille et la même architecture : ni code, ni coût en plus s'il
est mis en ligne. À retenir : une validation inchangée (−0,09 %) n'exclut pas un petit gain en match.

## Mise en ligne (01/01/2027, 19:18 UTC)

Décision de l'utilisateur au vu du match. Image `v48` = moteur et réglages de la `v47` (`a152ac6`), réseau `net234m-512-s8-tri.bin` à la place de
`net234l-512-s8-tri.bin`. Vitesse mesurée dans les deux images : −0,9 % de n/s (1,465 M contre 1,478 M, deux passages chacune), dans le bruit. Bascule entre deux parties par `bascule.sh`. Retour arrière : image `v47`.

## Liens

- Fichiers : `tools/train_nnue768.py` (`write_shuffled`, `read_slices`, `batches`), `tools/gcp_train.sh`, `README.md`
- Scripts et résultats des tests : `data/melange-20261227/` (hors git)
- Fiches liées : [gen 4](2026-12-24-datagen-gen4.md), [couches supplémentaires](2026-12-23-couches-vitesse.md)
