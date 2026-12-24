# Deux réseaux (gros et petit) : aucun gain de vitesse avec nos tailles

- **Date** : 23/12/2026
- **Type** : Résultat
- **Statut** : Écartée avec les réseaux actuels (aucun match)
- **Branche / commit** : prototype jetable à partir du moteur de `55b1830`, non versionné
- **Version concernée** : aucune

## Contexte

Stockfish évalue avec un petit réseau rapide les positions au matériel très déséquilibré, et avec un gros les autres.
Essai sans entraînement : `net23-512-s8` (512 neurones) et `net2` (256) comme petit réseau.

## Décision / résultat

Précision, 100 000 positions du jeu d'évaluations Lichess (Stockfish), erreur quadratique sur la probabilité de gain :

| Déséquilibre (cp) | Positions | Erreur du petit / du gros |
|---|---|---|
| 0-100 | 57,2 % | ×1,12 |
| 100-300 | 31,6 % | ×1,14 |
| 300-500 | 7,5 % | ×1,08 |
| 500-800 | 2,5 % | ×1,08 |
| 800-1200 | 1,0 % | ×1,35 |

Vitesse, 119 positions (éval à ±300 cp), profondeur 9, portable, meilleur temps de 3 passes, IC 95 % :

| Configuration | Évals par le petit | n/s | Temps pour la même profondeur |
|---|---|---|---|
| Gros seul (actuel) | 0 % | 2,235 M | ×1 |
| Petit seul | 100 % | 2,526 M | ×1,061 [0,979 ; 1,153] |
| Petit dès 300 cp, gros si score < 250 | 15,2 % | 2,194 M | ×1,050 [0,984 ; 1,116] |
| Petit dès 500 cp, gros si score < 250 | 7,7 % | 2,099 M | ×1,069 [0,996 ; 1,153] |
| Petit dès 900 cp, gros si score < 250 | 3,2 % | 1,927 M | ×1,183 [1,113 ; 1,260] |

## Lecture honnête

- Tout évaluer avec le petit ne donne que +13 % de n/s ; pour 15 % des évals, le plafond est donc d'environ +2 %, que
  le second accumulateur et le tri des positions annulent.
- Binaire 32 bits, chronométrage bruité (portable), prototype non optimisé : les écarts entre seuils ne sont pas à lire
  finement. Le plafond ne dépend pas de ces défauts, mais le +13 % pourrait différer sur la VM.
- `net2` vient de données plus anciennes que `net23` : un petit réseau entraîné exprès serait plus précis, pas plus rapide.

## Conséquences et suite

À reprendre seulement avec un gros réseau nettement plus large (1024 ou plus), où l'écart de coût serait important.

## Liens

- Fichiers : `engine/src/nnue.cpp`, `engine/src/eval.cpp` ; idées R2 et R3 de [idees.md](../idees.md)
- Fiche liée : [net2-512](2026-12-11-net2-512.md)
