# Utiliser plus de pendule : nouvelle profondeur jusqu'à 70 % du budget (+20 Elo, déployé), budget ×1,5 (+15 Elo)

- **Date** : 21/12/2026 (heures en UTC)
- **Type** : Décision + résultat
- **Statut** : Retenue (70 %) ; budget ×1,5 non déployé
- **Branche / commit** : `gestion-temps` @ `dacb345` (fusionnée dans `nnue`)
- **Version concernée** : `v20-temps-70` / image `v35` (référence des matchs : image `v33`)

## Contexte

L'utilisateur trouve que le bot n'utilise pas assez son temps. Journaux Lichess de deux jours (images v31 à v33) :
en 10 min + incrément, il reste en moyenne 55 à 65 % de la pendule au coup 40 et environ 25 à 35 % en fin de partie
(médiane) ; en 1+2 et 1,5+5 la pendule ne baisse presque pas. Une recherche hors réflexion ne prend en médiane que
49 % de sa limite souple (5 849 recherches à partir du coup 12), car aucune profondeur n'est lancée après 50 % du
budget. L'essai du 13/12 (diviseur 30 → 20) était non concluant : +4 [−23 ; +31], 316 parties en 10+0.1.

## Options envisagées

- **Nouvelle profondeur jusqu'à 70 % du budget** au lieu de 50 % (`TIME_NEW_DEPTH_PCT=70`).
- **Budget de base ×1,5** : diviseur 45 → 25 remplacé par 30 → 17 (`TIME_MTG_OPENING=30`, `TIME_MTG_LATE=17`).

## Résultat

Contre `3473ae5`, `net23-512-s8`, Hash 256, ouvertures du livre, sans réflexion sur le temps adverse, SPRT [0 ; 10] :

| Variante | Cadence | Parties | Score | Elo [IC 95 %] | SPRT |
|---|---|---|---|---|---|
| Profondeur jusqu'à 70 % | 30+0.3 | 629 | 52,9 % (117 V / 432 N / 80 D) | +20 [+5 ; +36] | LLR +2,98, H1 acceptée |
| Budget ×1,5 | 30+0.3 | 953 | 52,2 % (167 V / 660 N / 126 D) | +15 [+3 ; +27] | LLR +3,00, H1 acceptée |

Aucune défaite au temps, d'un côté comme de l'autre.

## Lecture honnête

- Les deux variantes gagnent, mais rien ne permet de les départager : leurs intervalles se recouvrent largement.
- Un SPRT arrêté sur un succès surestime l'écart : le gain réel est sans doute un peu plus faible.
- Une seule cadence, courte, et sans réflexion sur le temps adverse, alors que le bot l'utilise sur Lichess.
- Les deux réglages n'ont pas été essayés ensemble : leurs gains ne s'additionnent pas forcément.

## Conséquences et suite

Une confirmation de la variante à 70 % en 120+2, avec réflexion des deux côtés, a été lancée à 19h39 puis arrêtée
après quelques parties à la demande de l'utilisateur, qui ne la juge pas utile : l'effet avec réflexion et à cadence
longue reste non mesuré.

Déployé à la demande de l'utilisateur le 21/12/2026 à 21h00 UTC (image `v35`, tag `v20-temps-70`), avec 70 % par
défaut, sur le moteur de la `v34` (grandes pages, PGO) : le gain a été mesuré contre la `v33`, pas avec la `v34`.
Retour arrière : image `v34`. Voir `VERSIONS.md`. Piste ouverte : les deux réglages combinés.

## Liens

- Fichiers : `engine/src/search.cpp` (`TIME_*`), worktree `chessbot-temps2`
- Commandes : `temps-launch.sh` et `temps-confirm.sh` (dossier parent du dépôt)
- Journaux : `gs://taudambot-chess-nnue/temps/arena-20261221-144338/` (70 %), `.../arena-20261221-145740/` (×1,5)
