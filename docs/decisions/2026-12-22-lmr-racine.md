# LMR à la racine : +16 Elo [+4 ; +28] contre la v38, SPRT accepté

- **Date** : 22/12/2026 (match lancé vers 12:20 UTC)
- **Type** : Décision + résultat
- **Statut** : Retenue (déployée)
- **Branche / commit** : `recherche-v39` @ `78114fb`, fusionnée dans `nnue`
- **Version concernée** : `v24-lmr-racine` / image `v39` (référence : `25d373f`, moteur de l'image `v38`)

## Contexte

La LMR ne s'appliquait qu'à partir du deuxième demi-coup : à la racine, tous les coups étaient cherchés à pleine
profondeur. `ROOT_LMR = 1` y applique la même règle qu'ailleurs : coup calme, sans échec, à partir de la profondeur 3 ;
un demi-coup de moins dès l'index `LMR_MIN_MOVE` (4), deux dès `LMR_DEEP_MOVE` (9) ; nouvelle recherche à pleine
profondeur si le coup dépasse alpha.

## Décision / résultat

| Match | Cadence | Parties | Score | Elo (IC 95 %) |
|---|---|---|---|---|
| `ROOT_LMR=1` vs `25d373f`, GCP c2d-highcpu-16 | 10+0.1 | 1 105 | 52,3 % (222 V / 712 N / 171 D) | +16 [+4 ; +28] |

SPRT [0 ; 10] : LLR +3,08 après 552 paires [9, 109, 278, 134, 22], H1 acceptée. `net23-512-s8` et table de 256 Mo des
deux côtés, 0 défaite au temps. Nœuds à profondeur 10 sur 160 positions : × 0,854 [0,801 ; 0,911]. Option à 0 :
coups, scores et nœuds identiques à la référence (160/160).

## Lecture honnête

- Un match arrêté par un SPRT accepté surestime en moyenne le gain : le vrai chiffre est sans doute un peu plus bas.
- Sans réflexion sur le temps adverse, et à une cadence plus courte que la plupart des parties sur Lichess.

## Conséquences et suite

Déployé le 22/12/2026 à 14:51 UTC à la demande de l'utilisateur (voir `VERSIONS.md`) ; retour arrière : image `v38`.
Dans la même série : [parades en quiescence](2026-12-22-parades-quiescence.md), non retenues, et LMR logarithmique
(`LMR_LOG`), dont le réglage SPSA tourne avec `ROOT_LMR` à 0 : ses valeurs seront à valider contre la `v39`.

## Liens

- Fichiers : `engine/src/search.cpp` (`search_root`)
- Journal : `gs://taudambot-chess-nnue/v39/arena-queue-20261222-131821/`
- Fiches liées : [LMR logarithmique](2026-12-13-lmr-logarithmique.md), [SPSA](2026-12-12-spsa-validation.md)
