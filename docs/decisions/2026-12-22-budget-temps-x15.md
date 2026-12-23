# Budget de temps ×1,5 par-dessus la v38 : +4 Elo [−4 ; +13] sur 2 000 parties, non concluant

- **Date** : 22/12/2026 (match de 10:49 à 17:00 UTC environ)
- **Type** : Résultat
- **Statut** : Non concluante (non déployée)
- **Branche / commit** : moteur `b0b55d0` des deux côtés, options UCI seulement
- **Version concernée** : aucune (référence : image `v38`)

## Contexte

Le bot est jugé trop rapide : sur Lichess, il prend en médiane 54 % de sa limite souple (`v35` et `v36`). Avant la
règle des 70 %, un budget ×1,5 avait donné +15 [+3 ; +27] contre la `v33` : reste-t-il un gain par-dessus ?

## Décision / résultat

| Match | Cadence | Parties | Score | Elo (IC 95 %) |
|---|---|---|---|---|
| `TIME_MTG_OPENING=30 TIME_MTG_LATE=17` vs 45 et 25 | 30+0.3 | 2 000 | 50,6 % (331 V / 1 363 N / 306 D) | +4 [−4 ; +13] |

SPRT [0 ; 10] : LLR −0,38 après 1 000 paires [16, 201, 548, 212, 23], plafond atteint sans verdict. `net23-512-s8`,
table de 256 Mo, sans réflexion sur le temps adverse, 0 défaite au temps.

## Lecture honnête

- Un gain de plus de 13 Elo est peu probable ; un petit gain ou aucun effet sont tous deux possibles.
- Le match ne dit rien des cadences longues ni du jeu avec réflexion sur le temps adverse.

## Conséquences et suite

Budget inchangé. Pistes, non décidées : plancher de stabilité `MIN_STABLE_FACTOR` de 0,5 à 0,7 ; temps selon la part
des nœuds passée sur le meilleur coup.

## Liens

- Journal : `gs://taudambot-chess-nnue/temps-x1.5/arena-20261222-114749/` (dernier fichier)
- Fiches liées : [nouvelle profondeur à 70 %](2026-12-21-gestion-temps-nouvelle-profondeur.md)
