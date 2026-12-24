# Idées de recherche : nettes hors ligne, aucun gain prouvé en match

- **Date** : 23/12/2026
- **Type** : Résultat
- **Statut** : Écartées en match : reverse futility selon l'amélioration, clé de prise en passant. Non concluante :
  élagage des coups calmes perdants (+4 Elo [−5 ; +12]), retenu ensuite avec le [réglage SPSA](2026-12-23-spsa-elagages-null-move-see.md)
- **Branche / commit** : mesures sur un prototype jetable ; matchs sur `recherche-v40` et `prise-en-passant` (non
  commitées, à partir de `aed726e`, moteur de l'image `v40`)
- **Version concernée** : aucune

## Contexte

Recherche d'idées peu coûteuses. Chaque piste a été codée en option dans une copie du moteur, puis comparée au moteur
actuel sur 60 positions (parties de la gen 2, éval à ±300 cp), avec `net23-512-s8` et 16 Mo de table, sur le portable.

## Décision / résultat

Coût pour atteindre la même profondeur, moyenne géométrique par position, IC 95 % :

| Piste | Nœuds (profondeur 12) | Temps (profondeur 11) |
|---|---|---|
| Élaguer les coups calmes dont l'échange perd plus de 50 cp par demi-coup restant, profondeur ≤ 6 | ×0,769 [0,687 ; 0,862] | ×0,866 [0,772 ; 0,968] |
| Idem, avec la futility testée avant `make_move` | identique | ×0,796 [0,711 ; 0,886] |
| Reverse futility : un demi-coup de marge en moins si la position s'améliore (`improving`) | ×0,774 [0,680 ; 0,884] | ×0,713 [0,629 ; 0,803] |
| Prises tardives (rang ≥ 4, profondeur ≥ 3) réduites d'un demi-coup | ×0,917 [0,826 ; 1,011] | non mesuré proprement |
| Case de prise en passant retenue seulement si un pion peut prendre | ×0,924 [0,847 ; 1,007] | non mesuré proprement |
| Échec prolongé seulement si SEE ≥ 0 | ×0,970 [0,875 ; 1,072] | non mesuré proprement |

Autres mesures :

- **Coups calmes perdants**, profondeurs 1 à 6 : 20 à 27 % des coups calmes ; 0,01 à 0,23 % provoquent une coupure,
  contre 0,45 à 3,24 % des autres.
- **Boucle de coups** : un seul parcours des scores, puis futility avant `make_move`. Recherche identique, n/s ×1,002
  et ×1,005 : aucun gain mesurable.
- **Table plus grande** : 270 positions successives de 9 parties, 120 000 nœuds par coup, table aussi remplie que
  celle du bot après environ 16 s de recherche. Table ×2 : −0,07 demi-coup [−0,16 ; +0,03] ; ×4 : −0,10
  [−0,19 ; −0,01]. Doubler les nœuds donne +1,10 [1,01 ; 1,19].
- **Ouvertures de l'arène** (37 lignes) : pas de biais visible sur 14 matchs (F de 0,64 à 1,46). Les lignes
  déséquilibrées ne sont pas plus informatives de façon démontrée : signal/bruit par paire 0,136 [0,086 ; 0,186]
  contre 0,121 [0,070 ; 0,171].
- **Préparation des lots d'entraînement** (numpy, un fil, portable) : 892 000 positions/s à elle seule, dont 84 % du
  temps pour la conversion et la vue des Noirs. L'entraînement complet tournait à 440 000 positions/s (net2, VM).

## Lecture honnête

- Un arbre plus petit ne prouve pas un gain d'Elo : la LMR logarithmique coûtait ×0,83 hors ligne et a fait −4 en
  match. Seul un SPRT tranche.
- Pour `improving`, rien ici ne dit si les coupures en plus sont justes.
- La simulation de table mesure la profondeur, pas l'Elo.
- 60 positions, binaire 32 bits, portable bruité : un écart de moins de 10 % n'est pas significatif.

## Conséquences et suite

- À tester en SPRT, une option à la fois : élagage des coups calmes perdants, puis `improving`.
- Ensuite, SPSA des 11 constantes du 12/12, réglées avec l'ancien réseau net2, et des marges SEE, jamais réglées.
- Clé de prise en passant : à corriger de toute façon, avec un match de non-régression. Une répétition dont la première
  occurrence suit un double pas de pion n'est pas reconnue.
- Fermées sauf élément nouveau : entrées de 16 octets et `Hash` 512, futility avant `make_move` pour elle-même (pistes
  de la fiche du 21/12), échec prolongé selon la SEE.

## Suite (23/12/2026) : trois matchs, aucun gain prouvé

10+0.1, Hash 256, ouvertures du livre, contre `aed726e`, GCP, 0 défaite au temps :

| Match | Parties | Score | Elo (IC 95 %) | SPRT |
|---|---|---|---|---|
| `QUIET_SEE_MAX_DEPTH=6` (marge 50) | 2 000 | 50,5 % (314 V / 1 393 N / 293 D) | +4 [−5 ; +12] | [0 ; 10], LLR −0,82, sans conclusion |
| `RFP_IMPROVING=71` | 629 | 48,4 % (88 V / 433 N / 108 D) | −11 [−26 ; +4] | [0 ; 10], LLR −3,00, rejeté |
| Clé de prise en passant corrigée | 442 | 46,8 % (55 V / 304 N / 83 D) | −22 [−40 ; −4] | [−5 ; 5], LLR −2,96, rejeté |

Paires (0 à 2 points) : [12, 208, 545, 217, 18], [6, 77, 165, 63, 3] et [4, 61, 118, 35, 3].

- **Le hors ligne ne prédit toujours pas l'Elo** : ×0,80 en temps donne +4, ×0,71 donne −11. Même constat que pour la
  LMR logarithmique et la LMR apprise.
- **Prise en passant** : aucune cause trouvée. Perft égal à python-chess (9 617 positions, profondeur 3), clés
  cohérentes, pendules égales (écart −0,05 s ± 0,06), et la clé ne sert qu'à la table et aux répétitions. Un changement
  neutre serait rejeté aussi vite 1 fois sur 100 (simulation) : malchance ou effet non compris. Non retenue ; le bug
  (répétition manquée après un double pas) reste donc dans le moteur, sans conséquence visible.
- Un score lu à l'arrêt d'un SPRT est exagéré dans le sens de l'arrêt : −22 et −11 ne sont pas à prendre à la lettre.
- **Moyenne des poids de `net23`** (idée E2, sans réentraîner), sur 395 064 positions jamais vues, contre l'époque 8 en
  ligne : e7+e8 −0,14 % d'erreur (± 0,12), e6 à e8 −0,14 % (± 0,16), e5 à e8 −0,09 % (± 0,19). Les 8 sorties avaient
  donné −0,9 % et +13 Elo : on peut espérer environ +2 Elo, invisible en match. Pas de match.
- **Lancé le 23/12 vers 16 h UTC** : SPSA de 16 constantes (`tools/spsa.py`, 5 000 paires, r_end 0,004), les 11 du 12/12,
  les 3 marges SEE et les 2 de l'élagage des coups calmes, que le réglage peut éteindre. Résultat : [+20 Elo, SPRT accepté](2026-12-23-spsa-elagages-null-move-see.md).

## Liens

- Fichiers : `engine/src/search.cpp`, `engine/src/position.cpp`, `tools/train_nnue768.py`
- Journaux : `gs://taudambot-chess-nnue/v40/` (`calmes`, `ameliore`, `prise-en-passant`)
- Fiches liées : [vitesse et table](2026-12-21-vitesse-compilation-table.md), [LMR apprise](2026-12-23-lmr-apprise.md),
  [premier SPSA](2026-12-12-spsa-validation.md)
