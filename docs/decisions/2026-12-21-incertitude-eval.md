# Dispersion de l'éval : elle prédit les coupures fausses de la reverse futility, sans gain en match (−8 Elo, arrêté)

- **Date** : 21/12/2026 (heures en UTC)
- **Type** : Résultat
- **Statut** : Non concluante (diagnostic concluant, match arrêté avant verdict)
- **Branche / commit** : `incertitude`, modifications non commitées sur `9d7dbfb`
- **Version concernée** : référence = image `v35` ; rien de déployé

## Contexte

L'historique de correction apprend l'erreur moyenne de l'éval statique, pas sa dispersion. Idée : garder aussi, aux
mêmes cases (pions, pièces blanches, pièces noires), la moyenne glissante σ de |score de recherche − éval corrigée|, et
multiplier la marge de la reverse futility par σ / 47, entre 0,6 et 1,6. Diagnostic d'abord, pour ne pas payer un SPRT
inutile.

## Résultat

37 parties du moteur contre lui-même (100 000 nœuds par coup, `net23-512-s8`), 330 181 nœuds échantillonnés dont
272 644 coupés par la règle actuelle. Chacun est cherché quand même, à la profondeur prévue (d) et à d+2. Intervalles à
95 % par rééchantillonnage des parties. Critère fixé avant les données : rapport haut/bas ≥ 1,5 et ≥ 10 % de coupures
fausses en moins à nombre de coupures égal.

| Mesure | Jugée à d | Jugée à d+2 |
|---|---|---|
| Coupures fausses, règle actuelle | 0,11 % | 0,25 % |
| Tiers bas / moyen / haut de σ (à profondeur et avance égales) | 0,02 / 0,06 / 0,24 % | 0,07 / 0,17 / 0,52 % |
| Rapport haut / bas | 12,2 [7,3 ; 22,6] | 7,3 [5,2 ; 10,4] |
| Coupures fausses, marge × σ contre marge fixe, à coupures égales | ×0,755 [0,679 ; 0,861] | ×0,856 [0,759 ; 0,960] |

Autres signaux essayés : la dispersion prises comprises ne prédit rien (rapport 0,99) ; |correction| prédit moins bien
(2,5) et n'améliore pas la règle (×1,03).

Option `RFP_SIGMA_REF` : à 0, recherche identique à la v35 (37 positions, profondeur 11) ; à 47, 14 % de nœuds en moins
à profondeur 11 et environ 4 % de n/s en moins (portable, une seule mesure).

## Lecture honnête

- Le signal est net, mais les coupures fausses sont déjà rares : le gain en Elo peut être petit ou nul.
- Le « vrai » score vient du même moteur, à faible profondeur : une erreur partagée par les deux n'est pas vue.
- La règle a été évaluée sur les parties qui ont servi à fixer l'échelle de σ (un seul réglage, la médiane).

## Conséquences et suite

SPRT [0 ; 10] contre `9d7dbfb`, lancé le 21/12 sur GCP, arrêté à la demande de l'utilisateur avant verdict :

| Match | Cadence | Parties | Score | Elo [IC 95 %] | SPRT |
|---|---|---|---|---|---|
| `RFP_SIGMA_REF=47` contre v35 | 10+0.1 | 471 | 48,8 % (81 V / 298 N / 92 D) | −8 [−25 ; +9] | LLR −2,00 à 225 paires (rejet à −2,94) |

L'intervalle contient 0 : la perte n'est pas prouvée, mais un gain de plus de 10 Elo est peu probable. Option laissée à
0, rien de déployé. Un meilleur taux de coupures fausses ne suffit donc pas à prédire un gain en match.

## Liens

- Fichiers : `engine/src/search.cpp` (`RFP_SIGMA_REF`, `diag_sample`), `engine/src/tool_main.cpp` (`rfp-diag`, compilé
  avec `-DSEARCH_DIAG`), worktree `chessbot-incertitude`
- Journaux du match : `gs://taudambot-chess-nnue/incertitude/`
- Fiches liées : [Correction et singulières](2026-12-14-correction-continuation-singulieres.md)
