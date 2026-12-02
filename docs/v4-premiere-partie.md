# v4 (moteur C++) : première partie en production

Relevé du 01/12/2026, peu après le déploiement de l'image `v9` (tag `v4-moteur-cpp`).
Partie [`O9UM5Yzc`](https://lichess.org/O9UM5Yzc), blitz 3+1, Taudambot avec les Noirs.

## Les premiers coups joués par le moteur

Journal du moteur (lignes `[taudambot]` du conteneur), après la sortie du livre d'ouvertures :

| Coup | Pendule avant | Budget prévu | Temps passé | Profondeur | Vitesse | Score |
|---|---|---|---|---|---|---|
| 3… dxc4 | 180,0 s | 6,8 s | 16,8 s | 14 | 2,83 M n/s | −30 |
| 4… b5 | 164,1 s | 6,3 s | 13,2 s | 13 | 2,77 M n/s | −10 |
| 5… Cf6 | 151,9 s | 5,9 s | 14,1 s | 14 | 2,77 M n/s | 0 |
| 6… e6 | 138,8 s | 5,4 s | 9,3 s | 13 | 2,70 M n/s | +5 |
| 7… Fe7 | 130,5 s | 5,2 s | 9,9 s | 13 | 2,74 M n/s | +21 |
| 8… gxf6 | 121,5 s | 4,9 s | 7,1 s | 13 | 2,85 M n/s | +24 |
| 9… O-O | 115,4 s | 4,7 s | 9,0 s | 13 | 2,88 M n/s | +19 |
| 10… Fb7 | 107,4 s | 4,4 s | 6,3 s | 12 | 2,96 M n/s | +15 |

## Ce qui marche

- **La vitesse en production** est de 2,7 à 3 millions de nœuds/s sur la VM e2-medium, comme lors du test de
  l'image avant le déploiement.
- **La profondeur atteinte est de 12 à 14**, contre 6 à 7 pour la v3 (moteur Python sous PyPy).
- Il n'y a ni erreur, ni dépassement de la limite dure, et la partie se déroule normalement.

## Le point à surveiller : le moteur dépense environ deux fois son budget

Il passe en moyenne 1,5 à 2,5 fois le temps prévu (par exemple 16,8 s au lieu de 6,8 s au premier coup). Après
8 coups, il avait déjà consommé 73 s sur 180.

**D'où ça vient.** C'est hérité tel quel de la v3, puisque le portage est fidèle. Le moteur ne vérifie le
budget (la limite souple) qu'**entre deux profondeurs**. Quand il démarre une profondeur juste avant la limite,
il doit la finir, et chaque profondeur coûte 2 à 3 fois la précédente. Le seul garde-fou
(`NEXT_DEPTH_COST` dans `engine/src/search.cpp`, `_NEXT_DEPTH_COST` dans `app/bots/minimax.py`) porte sur la
limite dure (4 fois le budget), pas sur le budget lui-même.

**Pourquoi ce n'est pas grave tout de suite.** Le budget est une fraction du temps restant, donc le moteur
accélère de lui-même quand sa pendule baisse. Pendant le match de l'arène en 30+0.3 (moteur C++ contre la
version Python, 40 parties), il n'a jamais perdu au temps. Mais il finissait souvent avec 1 à 3 s seulement,
ce qui est risqué en bullet face au décalage réseau.

**La correction habituelle.** Ne pas commencer une nouvelle profondeur si on a déjà dépassé environ la moitié
du budget, puisque la suivante coûtera de toute façon 2 à 3 fois plus. Le temps passé redeviendrait proche du
budget, et le temps gagné servirait au milieu de partie.

## Suite proposée

1. Laisser tourner la v4 telle quelle pour accumuler des parties sur Lichess (`python -m tools.lichess_stats
   stats Taudambot`), en surveillant les défaites au temps.
2. Préparer à part la correction de la gestion du temps dans le moteur C++.
3. La valider dans l'arène, contre la v4, avant tout redéploiement.
