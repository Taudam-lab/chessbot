# Le dépôt passe sous licence MIT

- **Date** : 13/12/2026
- **Type** : Décision
- **Statut** : Retenue
- **Branche / commit** : `nnue`, à partir de `a516670`
- **Version concernée** : aucune

## Contexte

Le dépôt est public sur GitHub, sans licence : on pouvait lire le code, mais pas légalement le réutiliser. La
question s'est posée en préparant la description du compte Lichess du bot, qui peut renvoyer vers le dépôt.

## Options envisagées

- **Aucune licence** : rien à faire, mais personne ne peut réutiliser le code.
- **GPL v3** : celle de Stockfish ; oblige à publier le code des versions modifiées qui sont distribuées.
- **MIT** : réutilisation libre, y compris dans un programme fermé, à condition de garder la mention de
  copyright et le texte de la licence.

## Décision / résultat

MIT, choisie par l'utilisateur. Fichier `LICENSE` à la racine, section « Licence » dans `README.md`.

## Lecture honnête

- La licence ne couvre que le contenu du dépôt. Deux dépendances, installées à part et non copiées ici, gardent
  la leur : lichess-bot (AGPL v3), installé par le `Dockerfile`, et python-chess (GPL v3), utilisé par `app/` et
  `tools/`. Distribuer un ensemble qui les contient, comme l'image Docker, impose de respecter aussi ces licences.
- Le moteur C++ (`engine/`) n'a aucune dépendance : il n'est pas concerné.

## Conséquences et suite

- On peut changer de licence plus tard, mais les versions publiées sous MIT le restent.
- La licence ne sera visible sur GitHub qu'une fois arrivée dans `main`.

## Liens

- Fichiers : `LICENSE`, `README.md`
