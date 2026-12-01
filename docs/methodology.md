# Méthodologie — calcul du risque d'accès aux soins

> Une page. Chaque membre de l'équipe doit pouvoir l'expliquer sans notes.
> Décisions associées : `docs/decisions.md` (D-008, D-014, D-015, D-016).

## 1. Objet

Pour chaque **commune** (146, identifiées par `commune_code` en texte) et chaque **jour** prévu (**J à J+2**, horizon 3 jours), produire un **score de 0 à 9**
qui mesure la difficulté d'accès aux soins, puis une **couleur** et une **raison**.

Le score combine deux choses : **le danger météo du jour** et **l'éloignement de l'hôpital le plus proche**.
Il ne s'agit **pas d'une probabilité** ni d'une alerte officielle : c'est un indicateur d'aide à la décision.

## 2. Les quatre étapes

### Étape 1 — Danger pluie et danger chaleur (0 à 3)

On compare la prévision (Open-Meteo Forecast, horizon **3 jours**) aux seuils calculés sur **10 ans** d'historique Open-Meteo Archive (2016-01-01 à 2025-12-31, 3 653 jours dont 3 années bissextiles, table `weather.thresholds`, une ligne par commune et par mois). Historique et prévisions interrogent tous deux le **point représentatif intérieur** (`start_lat`, `start_lon`), cohérent avec OpenRouteService (`D-002`).

| Niveau | Condition (pluie **ou** chaleur) |
|---|---|
| 0 | valeur **< p65** |
| 1 | valeur **≥ p65** |
| 2 | valeur **≥ p80** |
| 3 | valeur **≥ p90** |

- **Pluie** : quantiles (`0.65`, `0.80`, `0.90`, interpolation linéaire `pandas`) calculés uniquement sur les **jours pluvieux** (`precipitation_sum ≥ 1,0 mm`), avec un minimum de **`MIN_RAIN_DAYS = 20` jours pluvieux** sur les 10 ans du mois considéré.
- **Chaleur** : quantiles (`0.65`, `0.80`, `0.90`) de la **température maximale** (`temperature_2m_max`), par mois, avec un garde-fou minimal **`MIN_HEAT_DAYS = 20`** jours valides.
- **Échantillon insuffisant / donnée manquante (`NULL`)** : lorsque le mois compte moins de 20 jours pluvieux sur 10 ans (cas fréquent en été sec : juin à août), aucun percentile artificiel n'est calculé (`rain_p65/80/90 = NULL`). Depuis les Phases 2 & 3, une donnée météo manquante ou un seuil absent ne produit **jamais** `danger = 0` ni `score = 0` (`vert`) : `danger`, `dominant`, `score`, `niveau` et `raison` restent `NULL` et la ligne reçoit explicitement `data_status = DATA_INSUFFICIENT` (seuils absents/incomplets) ou `DATA_UNAVAILABLE` (prévision ou trajet manquant). Un éventuel mode estival chaleur-seule reste soumis à validation scientifique (Hakima).

**Danger météo = le maximum des deux composantes** (uniquement lorsque les deux composantes sont valides ; statut `DATA_AVAILABLE`), en conservant laquelle domine.

### Étape 2 — Classe de trajet (1 à 3)

Temps vers **l'hôpital le plus proche** :

| Classe | Temps |
|---|---|
| 1 | moins de 15 min |
| 2 | de 15 à 45 min |
| 3 | plus de 45 min |

**Jamais 0** : même avec un hôpital sur place, il faut du temps pour y arriver.
Les bornes 15 / 45 sont **retenues** (D-015). L'analyse de sensibilité a été faite sur six
variantes de bornes : 91 communes changent de classe, mais le **classement des communes par
temps de trajet ne change jamais**. Les temps utilisés sont les temps routiers réels
OpenRouteService, disponibles pour les **146 communes**.

### Étape 3 — Score

```
score = danger météo × classe de trajet
```

Valeurs possibles : **0, 1, 2, 3, 4, 6, 9** (5, 7 et 8 sont mathématiquement impossibles).

C'est une **multiplication** et non une addition : le risque naît de la rencontre des deux facteurs.
Si le danger météo vaut 0, le score vaut 0 — **une commune très isolée par beau temps reste verte**.

### Étape 4 — Couleur

| Score | Couleur |
|---|---|
| 0 | 🟢 vert |
| 1 à 2 | 🟡 jaune |
| 3 à 4 | 🟠 orange |
| 6 à 9 | 🔴 rouge |

## 3. Raison principale

On affiche la **composante la plus élevée** entre pluie (0-3), chaleur (0-3) et éloignement (classe 1-3).
En cas d'égalité, l'ordre de priorité est : **pluie**, puis **chaleur**, puis **éloignement**.

Pourquoi cet ordre : la pluie est la cause principale de **coupure d'accès** ; la chaleur est une
**pression sur le système de santé** ; l'éloignement est une condition **structurelle**, pas un événement.

## 4. Population : un axe séparé

La population **ne multiplie pas** le score. Elle sert uniquement à **ordonner les communes rouges** :
on affiche les **« personnes exposées »** = population des communes classées rouges ce jour-là.

Sans cette séparation, les grandes villes seraient rouges tous les jours et la carte ne servirait plus à rien.

## 5. Limites assumées

| Limite | Conséquence |
|---|---|
| Niveau 3 = **p90** (1 jour sur 10) et non p99 | le rouge est **fréquent** (~36 jours/an). Écart assumé et chiffré en D-014 ; atténué en affichant la raison et les personnes exposées |
| Bornes 15 / 45 min **retenues** (D-015) | classe de trajet sensible au choix de bornes ; sensibilité calculée sur 6 variantes : 91 communes changent de classe, le classement non |
| Temps de trajet **réels** OpenRouteService (146/146) | le plan B (vol d'oiseau × 1,4 ÷ 50 km/h) n'a pas été utilisé ; limite restante : pas de trafic réel, pas de route coupée |
| Hôpitaux issus d'**OpenStreetMap** | source non officielle ; 16 des 24 hôpitaux de la liste MSPS retrouvés par le nom |
| Données météo Open-Meteo (maille 11–25 km, point `start_lat/lon`) | un seul point intérieur par commune ne capte pas tous les microclimats (littoral méditerranéen vs atlantique, versants du Rif, vallées intérieures), et l'archive (réanalyse ERA5/ERA5-Land) diffère du modèle de prévision |
| Population **légale 2014/2024** (HCP) | population présente ≠ population légale (saisonnalité non couverte) |

## 6. Pourquoi le score n'est pas une probabilité

Le score est un **produit de deux échelles ordinales**. Il ordonne des situations, il ne prédit pas
une fréquence. Deux communes de score 9 ne sont pas « deux fois plus à risque » qu'une commune de 4,5 :
elles cumulent simplement le maximum sur les deux axes.
