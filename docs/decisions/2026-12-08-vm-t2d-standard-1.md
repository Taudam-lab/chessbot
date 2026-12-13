# La VM du bot Lichess passe d'e2-medium à t2d-standard-1

- **Date** : 08/12/2026 (changement à 21:56 UTC)
- **Type** : Décision + résultat
- **Statut** : Retenue
- **Branche / commit** : aucun changement de code ; image déployée `v20` (commit `5cdd4ac`)
- **Version concernée** : `v7-ponder` / image `v20`, suivie sur Lichess sous le tag `v7-ponder-t2d`

## Contexte

Le moteur n'utilise qu'un fil d'exécution, et chaque doublement de vitesse vaut à peu près 50 à 80 Elo à ces
profondeurs. La VM `chessbot-lichess-bot` était une e2-medium (environ ½ cœur partagé, CPU Intel Broadwell).
La question était de savoir si une machine plus rapide valait son prix.

## Options envisagées

Prix à la demande dans europe-west1, 730 h par mois, sans l'IP ni le disque (API Cloud Billing Catalog) :

- **e2-medium** (actuelle) : 24,5 €/mois.
- **t2d-standard-1** : 30,9 €/mois, 1 cœur AMD Milan entier, sans hyperthreading. Disque pd-balanced conservé.
- **n2d-standard-2** : 61,8 €/mois (environ 49 € avec la remise d'usage continu).
- **c2d-standard-2** : 66,4 €/mois.
- **n4d-highcpu-2** : 52,3 €/mois, AMD Turin. Exige un disque Hyperdisk, donc une VM recréée.
- **c4d-standard-2 / c4d-highcpu-2** : environ 65,8 / 55,5 €/mois, AMD Turin. Exige aussi un disque Hyperdisk.

## Décision / résultat

Banc d'essai : le binaire de l'image v20 (NNUE `net1.bin`, Hash 64 Mo) est lancé sur une VM COS temporaire
de chaque type. Il cherche 15 s sur 4 positions (départ, deux milieux de partie, une finale de pions), en 2
passes. On relève les nœuds/s de la dernière ligne `info` de chaque position.

| Machine | CPU | €/mois | M nœuds/s (moyenne des 8 recherches) | Vitesse |
|---|---|---|---|---|
| e2-medium | Intel Xeon 2,20 GHz | 24,5 | 2,56 | ×1,00 |
| t2d-standard-1 | AMD EPYC 7B13 (Milan) | 30,9 | 3,70 | ×1,44 |
| n2d-standard-2 | AMD EPYC 7B13 (Milan) | 61,8 | 3,77 | ×1,47 |
| c2d-standard-2 | AMD EPYC 7B13 (Milan) | 66,4 | 4,03 | ×1,57 |
| n4d-highcpu-2 | AMD EPYC 9B45 (Turin) | 52,3 | 4,87 | ×1,90 |
| c4d-standard-2 | AMD EPYC 9B45 (Turin) | 65,8 | 5,83 | ×2,28 |

**Choix de l'utilisateur : t2d-standard-1**, le meilleur rapport prix/vitesse (+6,4 €/mois). Pour changer,
on a arrêté la VM entre deux parties, modifié son type puis redémarré la même VM, avec le même disque et la
même image v20. L'IP externe éphémère a changé, ce qui est sans effet.

En partie réelle (journaux lichess-bot, nœuds/s par coup) :

| VM | Coups | M nœuds/s moyen |
|---|---|---|
| e2-medium (Broadwell), 08/12 de 12:00 à 21:55 UTC | 300 | 1,38 |
| t2d-standard-1, après 21:57 UTC | 11 | 3,62 |

## Lecture honnête

- Le banc d'essai mesure la vitesse seule. Je n'ai pas fait de match d'arène : le gain en Elo (environ +30
  à +100 selon le facteur retenu) est une estimation tirée de la règle de doublement, pas une mesure.
- En production, l'écart (×2,6) dépasse celui du banc (×1,44). L'e2-medium de production tournait sur
  Broadwell et partageait son demi-cœur avec le ponder et Python. Mais 11 coups ne suffisent pas pour
  conclure ; il faut recompter sur quelques centaines de coups.
- La t2d-standard-1 n'a qu'un vCPU, partagé entre lichess-bot (Python) et le moteur. Risque possible de
  pertes au temps en bullet : non mesuré pour l'instant.

## Conséquences et suite

- Suivre `v7-ponder-t2d` contre `v7-ponder` : `venv\Scripts\python.exe -m tools.lichess_stats stats Taudambot`
  après 50 à 100 parties, en regardant les pertes au temps.
- Si on veut plus de vitesse un jour : la c4d-highcpu-2 (≈55,5 €/mois, ×2,28) est l'option suivante. Il
  faudra recréer la VM avec un disque Hyperdisk Balanced.

## Liens

- Scripts du banc (temporaires, hors dépôt) : startup-script COS qui fait `docker run -i --entrypoint
  /lichess-bot/engines/taudambot` sur l'image v20, résultats écrits sur le port série.
- Commandes : `gcloud compute instances stop` / `set-machine-type --machine-type t2d-standard-1` / `start`
- Déploiements : `VERSIONS.md`
