# Idées à essayer

Carnet d'idées, écrit le 23/12/2026 (bot en v39, réseau `net23-512-s8`). Rien ici n'est décidé ni mesuré, sauf
mention contraire : les gains sont des paris. Une idée essayée donne une fiche dans [decisions/](decisions/README.md).

## Gen 4 : coût estimé

| | ~660 M positions | ~1 Md positions |
|---|---|---|
| Génération, 28 vCPU Spot | ~30 h, 5-7 $ | ~46 h, 8-10 $ |
| Entraînement gen 2 + 3 + 4 (L4 Spot, 8 époques) | ~13 h, ~6 $ | ~15 h, ~8 $ |
| Total avec le match | ~12 $ | ~17 $ |

Tarif GPU supposé (~0,50 $/h), non vérifié : compter 10 à 25 $. Pari : +10 à +40 Elo en arène. Le quota de 32 vCPU
bloque les autres essais pendant la génération.

## Mesure sur la gen 3 (23/12)

Trois tranches de la VM `datagen-20261215-231003` : 15 790 parties, 1,18 M positions, 75 positions par partie. Score
de la première position enregistrée de chaque partie :

| Avantage au départ | Parties | Le camp devant gagne | Nulles |
|---|---|---|---|
| 0-50 cp | 26,4 % | 38,8 % | 28,4 % |
| 50-100 cp | 19,5 % | 47,4 % | 25,1 % |
| 100-200 cp | 22,6 % | 56,4 % | 22,0 % |
| 200-300 cp | 11,4 % | 71,2 % | 16,2 % |
| 300-400 cp | 9,7 % | 84,5 % | 8,2 % |
| 400-500 cp | 9,7 % | 89,5 % | 5,0 % |

Environ 19 % des parties partent entre 300 et 500 cp, et 30 % de toutes les positions dépassent 500 cp.

## Générer de meilleures données

- **G1. Départs moins déséquilibrés** : `--max-opening-score` 500 → 300, et 2-3 demi-coups au hasard au lieu de 4-5.
- **G2. Nouvelles ouvertures** : les gen 2 et 3 partagent les mêmes 175 034 départs. Viser 500 000 à 1 M, d'autres
  mois de Lichess Elite, dont une part prise aux demi-coups 16 à 30.
- **G3. Arrêter plus tôt les parties gagnées** : `--win-score` vaut 1500 par défaut. Essayer ~1000, ou ne garder
  qu'une partie des positions au-delà de 500 cp.
- **G4. Parties ciblées sur les erreurs** (~30 %) : partir des positions où réseau et recherche se contredisent, et
  des défaites sur Lichess. D'abord mesurer où `net23` se trompe.
- **G5. Hasard en milieu de partie** : jouer parfois le 2e ou 3e coup, s'il est presque aussi bon.
- **G6. Réseaux différents l'un contre l'autre** (`net23` contre `net3`).
- **G7. Moins de positions, mieux notées** : 10 000 nœuds par coup au lieu de 5 000.
- **G8. Départs en finale** : positions de 4 à 10 pièces tirées de vraies parties.
- **G9. Résultats exacts en finale** : tables Syzygy à 5 pièces ou moins. Source extérieure : à valider.
- **G10. Garder les journaux** : compteurs de parties gardées et jetées, absents du stockage de la gen 3.

## Mieux entraîner, avec les données actuelles

- **E1. Réseau professeur** : un réseau de 2048 renote les positions, celui de 512 apprend de lui. ~10-20 $.
- **E2. Moyenner les poids** pendant l'entraînement.
- **E3. Poids du résultat** (`--wdl`, 0,3 aujourd'hui) : autres valeurs, ou poids plus fort en fin de partie. Seul un
  match peut départager, car la cible change aussi l'erreur de validation.
- **E4. Symétrie gauche-droite** pour les positions sans droit de roque.
- **E5. Repartir de `net23`** (`--resume`) au lieu de zéro.
- **E6. Régler la dernière couche par SPSA**, en parties : ajuster les 8 biais de sortie, puis quelques poids.

## Changer le réseau

- **R1. Zones du roi, échelle des scores** : `net23kb-e7` valide mieux que `net23` mais perd 12 Elo
  ([fiche](decisions/2026-12-23-reseau-zones-du-roi.md)). Comparer les deux échelles, puis corriger d'un facteur.
- **R2. Petites couches en plus** : 512 → 16 → 32 → 1 au lieu d'une seule couche de sortie.
- **R3. Couche de 768** (essai C), plutôt après la gen 4.

## Moteur

- **M1. Éval amortie par la règle des 50 coups** : rapprocher le score de 0 quand le compteur monte, pour pousser le
  bot à progresser. La recherche ne regarde ce compteur qu'à 100. Quelques lignes, coût nul.
- **M2. Tables de finales en partie** : Syzygy est désactivé dans `config.yml`. 3-4-5 pièces ≈ 1 Go.
- **M3. Processeur plus rapide** : c4d-highcpu-2, ×1,58 en nœuds/s sur la t2d actuelle, ~25 €/mois de plus
  ([fiche](decisions/2026-12-08-vm-t2d-standard-1.md)).

## Autour du bot

- **B1. Livre écrit la nuit** : entre 0 h et 7 h UTC, analyser longuement les sorties de livre où le bot score mal.
- **B2. Mépris de la nulle variable** : l'éviter contre les plus faibles, l'accepter contre les plus forts.
- **B3. Arène contre d'autres moteurs** : quelques moteurs libres de niveau proche, pour vérifier que les gains contre
  soi-même valent aussi contre d'autres.
- **B4. Tri automatique des défaites** : classer chaque défaite (ouverture, tactique, finale, temps) pour choisir les
  prochains essais.

## Ordre proposé

1. R1 et M1, presque gratuits.
2. E2 et E3 sur les données actuelles, puis E1.
3. Gen 4 avec G1, G2, G3, G10, et G4 si les erreurs de `net23` se concentrent sur certains types de positions.
4. R2 ou R3 sur l'ensemble des données.
