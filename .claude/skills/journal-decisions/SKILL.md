---
name: journal-decisions
description: Consigne une décision ou un résultat du projet dans une fiche Markdown sous docs/decisions/ et met à jour l'index. À utiliser DE SA PROPRE INITIATIVE, sans attendre qu'on le demande, dès qu'une décision est prise (choix d'une approche, abandon d'une piste, changement de paramètre, déploiement ou retour arrière) ou qu'un résultat mesurable tombe (match d'arène, gain ou perte d'Elo, SPRT, benchmark de vitesse, entraînement NNUE, datagen terminé, test concluant ou non). Aussi quand l'utilisateur dit « note ça », « garde une trace », « documente la décision », ou tape /journal-decisions.
---

# Journal des décisions et des résultats

Chaque décision ou résultat du projet laisse une fiche courte dans `docs/decisions/`, pour qu'on puisse
retrouver plus tard **ce qu'on a choisi, pourquoi, et sur quels chiffres**.

## Quand écrire une fiche

Écrivez-en une, sans qu'on vous le demande, dès que l'un de ces cas se présente dans la conversation :

- **Décision** : une approche est retenue ou écartée, un paramètre change de valeur (`move_overhead`, marges
  d'élagage, taille du réseau…), une branche est fusionnée ou abandonnée, une version est déployée ou retirée.
- **Résultat** : un match d'arène se termine, une mesure d'Elo, de vitesse (n/s, profondeur) ou de latence est
  relevée, un entraînement ou une génération de données finit, une expérience est concluante **ou non**.
  Les résultats négatifs et non concluants comptent autant que les gains.

Ne faites pas de fiche pour un détail d'implémentation sans conséquence, ni pour un résultat partiel (match
encore en cours) : attendez le chiffre final. Si un même travail produit une décision et son résultat, une
seule fiche suffit.

## Comment faire

1. **Rassemblez les faits** depuis la conversation et le dépôt : branche et commit (`git log -1 --oneline`,
   `git branch --show-current`), commandes lancées, chiffres exacts tels qu'ils sont sortis (pas arrondis de
   mémoire). N'inventez aucun chiffre : s'il en manque un, écrivez « non mesuré ».
2. **Vérifiez qu'une fiche n'existe pas déjà** sur le même sujet (`docs/decisions/README.md`). Si oui,
   complétez-la (section « Suite » datée) au lieu d'en créer une nouvelle ; si la nouvelle décision annule
   l'ancienne, créez une fiche et passez l'ancienne au statut `Remplacée par [...]`.
3. **Créez le fichier** `docs/decisions/AAAA-MM-JJ-sujet-court.md` (date du jour, sujet en minuscules, mots
   séparés par des tirets, sans accents), à partir du modèle ci-dessous.
4. **Ajoutez une ligne en haut du tableau** de `docs/decisions/README.md` (créez le fichier avec l'en-tête
   ci-dessous s'il n'existe pas).
5. **Ne commitez pas** sauf si l'utilisateur le demande ; signalez simplement en une ligne la fiche créée,
   avec son chemin.

Si la décision concerne une version déployée, `VERSIONS.md` reste la référence des déploiements : la fiche
renvoie vers lui plutôt que de recopier son tableau, et `VERSIONS.md` se met à jour comme d'habitude.

## Modèle de fiche

```markdown
# <Titre : la décision ou le résultat en une phrase>

- **Date** : JJ/MM/AAAA (heures en UTC)
- **Type** : Décision | Résultat | Décision + résultat
- **Statut** : Retenue | Écartée | Non concluante | En test | Remplacée par [fiche](AAAA-MM-JJ-xxx.md)
- **Branche / commit** : `branche` @ `abc1234`
- **Version concernée** : `v7-ponder` / image `v20` (ou « aucune »)

## Contexte

Le problème ou la question, en 2 à 5 phrases : d'où on part, pourquoi la question se pose maintenant.

## Options envisagées

- **Option A** : … (avantages, inconvénients)
- **Option B** : …

(Section à supprimer pour un résultat pur.)

## Décision / résultat

Ce qui a été choisi ou mesuré. Pour une mesure, donnez le protocole et les chiffres bruts :

| Match | Cadence | Parties | Score | Elo (± IC 95 %) |
|---|---|---|---|---|
| nouveau vs ancien | 10+0.1 | 400 | 54,0 % (…V / …N / …D) | +28 ± 25 |

## Lecture honnête

Ce que les chiffres permettent de conclure et ce qu'ils ne permettent pas (taille d'échantillon, intervalle
de confiance qui contient 0, conditions différentes de la production, biais connus).

## Conséquences et suite

Ce que ça change (code, déploiement, pistes ouvertes ou fermées) et la prochaine étape éventuelle.

## Liens

- Fichiers : `engine/src/search.cpp`, …
- Commandes : `python tools/arena.py …`
- Fiches liées : [...](...)
```

## En-tête de l'index `docs/decisions/README.md`

```markdown
# Journal des décisions et des résultats

Une fiche par décision ou résultat, la plus récente en haut. Modèle et règles :
`.claude/skills/journal-decisions/SKILL.md`. Les déploiements eux-mêmes sont suivis dans `VERSIONS.md`.

| Date | Fiche | Type | Statut | En une ligne |
|---|---|---|---|---|
```

## Style

- En français, comme le reste de la documentation (`VERSIONS.md`, `docs/`). Dates au format JJ/MM/AAAA,
  heures en UTC, virgule décimale dans le texte (« 54,0 % »).
- Court : une fiche se lit en une minute. Les détails longs (journaux, PGN) restent dans leurs fichiers, la
  fiche y renvoie.
- Factuel : pas de « énorme gain » ; le chiffre et son intervalle suffisent.
