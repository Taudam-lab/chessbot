# Temps selon les nœuds, budget +25 % : −14 Elo [−34 ; +5] sur 244 parties, match arrêté

- **Date** : 23/12/2026 (match de 10:19 à 11:05 UTC environ)
- **Type** : Résultat
- **Statut** : Non concluante (non déployée)
- **Branche / commit** : `temps-noeuds` @ `3dbbf2c`, référence `55b1830`
- **Version concernée** : aucune (référence : image `v39`)

## Contexte

Le bot garde beaucoup de pendule en partie rapide. Le budget ×1,5 partout n'avait donné que +4 [−4 ; +13]. Essai :
réfléchir plus quand le meilleur coup prend une faible part des nœuds, moins quand il en prend presque tous.

## Décision / résultat

Options : `TIME_NODE_SLOPE=150 TIME_STABLE_MIN_PCT=70 TIME_MTG_OPENING=36 TIME_MTG_LATE=20`.

| Match | Cadence | Parties | Score | Elo (IC 95 %) |
|---|---|---|---|---|
| nouvelle version vs v39 | 30+0.3 | 244 | 48,0 % (20 V / 194 N / 30 D) | −14 [−34 ; +5] |

SPRT [0 ; 10] : LLR −1,43 après 100 paires [0, 21, 64, 15, 0]. Match arrêté à la demande de l'utilisateur.
0 défaite au temps. `net23-512-s8`, table de 256 Mo, sans réflexion sur le temps adverse.

Pendule dans les parties Lichess de la v39 (22/12 15h – 23/12 11h UTC, avec réflexion sur le temps adverse),
14 parties de 10 min ou plus : il reste en médiane 74 % au coup 30, 58 % au coup 40, 30 % à la fin.
Un coup joué après une réflexion utile (56 % des coups) prend 40 % de son budget sur la pendule, contre 70 % sinon.

## Lecture honnête

- Arrêté sans verdict : une perte est probable, pas démontrée. Répartition et budget n'ont pas été séparés.
- L'arène sans réflexion ne reproduit pas la réserve de pendule vue sur Lichess, qui vient en partie des coups devinés.
- 14 parties Lichess seulement : ordre de grandeur.

## Conséquences et suite

Code gardé sur la branche, désactivé par défaut. Pistes proposées, non décidées : budget plus grand seulement quand la
réflexion sur le temps adverse est active ; ne plus compter en entier le temps réfléchi chez l'adversaire. À tester avec
réflexion des deux côtés.

## Liens

- Journal : `gs://taudambot-chess-nnue/temps-noeuds/arena-20261223-111804/arena-final.log`
- Fiches liées : [budget de temps ×1,5](2026-12-22-budget-temps-x15.md)
