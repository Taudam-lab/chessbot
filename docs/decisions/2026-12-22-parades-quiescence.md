# Parades en quiescence : −9 Elo [−30 ; +11] contre la v38, match arrêté sans verdict

- **Date** : 22/12/2026
- **Type** : Résultat
- **Statut** : Non concluante (option gardée dans le code, désactivée)
- **Branche / commit** : `recherche-v39` (référence : `25d373f`, moteur de l'image `v38`)
- **Version concernée** : aucune

## Contexte

En quiescence, un camp mis en échec par une prise peut « ne rien faire » (l'éval statique sert de score), ce qui est
faux. `QS_EVASIONS = 1` cherche toutes ses parades à la place et reconnaît le mat.

## Décision / résultat

| Match | Cadence | Parties | Score | Elo (IC 95 %) |
|---|---|---|---|---|
| `QS_EVASIONS=1` vs `25d373f`, GCP c2d-highcpu-16 | 10+0.1 | 447 | 48,7 % (87 V / 261 N / 99 D) | −9 [−30 ; +11] |

SPRT [0 ; 10] : LLR −1,36 sur 223 paires [11, 53, 103, 49, 7], arrêté avant verdict à la demande de l'utilisateur.
0 défaite au temps. Nœuds à profondeur 10 sur 160 positions : × 1,025 [0,955 ; 1,101].

## Lecture honnête

L'intervalle contient 0 : le match ne prouve pas une perte, mais un gain net est peu probable. Testé sans `ROOT_LMR`.

## Conséquences et suite

Non retenu. Variante possible, non décidée : ne plus chercher toutes les parades calmes dès qu'une parade évite le mat.

## Liens

- Fichiers : `engine/src/search.cpp` (`quiescence`)
- Journal : `gs://taudambot-chess-nnue/v39/arena-queue-20261222-131821/arena-final.log`
- Fiches liées : [LMR à la racine](2026-12-22-lmr-racine.md)
