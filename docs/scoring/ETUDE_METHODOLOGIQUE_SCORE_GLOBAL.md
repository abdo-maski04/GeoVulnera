# Étude méthodologique et scientifique du score global — GeoVulnera TTA

**Périmètre :** 146 communes de la région Tanger-Tétouan-Al Hoceïma (`commune_code` HCP)
**Nature du document :** Audit scientifique, modélisation mathématique, simulations empiriques et recommandations (sans modification du code de production, de la base de données ni de l'interface).

---

## Résumé exécutif et recommandation

L'objectif métier de GeoVulnera TTA n'est pas de cartographier l'éloignement structurel habituel aux hôpitaux par beau temps, mais de **mesurer la vulnérabilité d'accès aux soins induite par un aléa météorologique et amplifiée par l'éloignement**.

Sur la base des données réelles des **146 communes**, des simulations historiques sur `533 338` observations (2016–2025) et des prévisions actives (`2026-12-03`), nous recommandons :

1. **Facteur météorologique $M \in [0, 1]$ :** normalisation linéaire $R = \text{rain\_danger\_score}/3$ et $H = \text{heat\_danger\_score}/3$, puis agrégation probabiliste (OU indépendant) :
   $$M = 1 - (1 - R)(1 - H) = R + H - R \cdot H$$
   *(ou en variante simplifiée mono-aléa $M = \max(R, H)$, identique dès qu'un seul aléa est actif).* La moyenne pondérée est **rejetée** pour biais de dilution sur les événements extrêmes mono-aléa.
2. **Facteur d'accessibilité $A \in [0, 1]$ :** normalisation continue linéaire sur les temps routiers OpenRouteService v2 observés (`[1.0, 120.2]` min) :
   $$A(t) = \frac{t - t_{\min}}{t_{\max} - t_{\min}} = \frac{\text{temps\_min} - 1.0}{119.2}$$
   *(supérieure aux 3 classes discrètes `15/45 min` qui masquent la dispersion interne et ont déjà montré une sensibilité de 91/146 communes au changement de bornes).*
3. **Modèle de score global $S \in [0, 100]$ :** le modèle multiplicatif à plancher minimal **$S_2$ avec $\alpha = 0.40$** :
   $$S_2 = 100 \times M \times (0.60 + 0.40 \cdot A)$$
   - Si $M = 0$ (temps calme), $S_2 = \mathbf{0}$ pour toutes les communes (**rejet de $S_1$**, qui produit jusqu'à `30.0/100` par temps calme).
   - En crise urbaine ($M = 1, A \approx 0$), la ville conserve un niveau de vigilance réel (`60/100`), tout en étant amplifiée jusqu'à `100/100` (`×1.67`) pour les communes isolées (**rejet de $S_3$**, qui écrase Tanger à `4.0/100` en crue extrême).
4. **Rôle de `population_2024` :** **indicateur d'exposition séparé** (`personnes exposées`, priorité d'intervention), jamais intégré dans le score communal (corrélation négative $\rho = -0.2524$ avec le temps de trajet ; Tanger représente à elle seule `31.65 %` de la population régionale).
5. **Classification visuelle (`0–100` + `Gris`) :** étalonnée sur la structure algébrique de $S_2$ ($\alpha=0.40$) et confirmée par ruptures naturelles de **Fisher-Jenks** (`[0.0, 10.0, 36.1, 61.9, 100.0]`) : **Vert `[0, 20)`**, **Jaune `[20, 40)`**, **Orange `[40, 65)`**, **Rouge `[65, 100]`**, **Gris (`NULL` / incomplet)**.

---

## 1. Audit des données réellement disponibles (146 communes)

### 1.1 État de disponibilité réelle en base vs calcul en mémoire

> [!IMPORTANT]
> **Transparence sur les données manquantes en base :** à ce jour, la migration SQL [sql/migrate_weather_metrics.sql](../../sql/migrate_weather_metrics.sql) n'a pas été exécutée sur PostgreSQL (`tta_risk`). La table `weather.risk_daily` en base ne contient donc pas encore les colonnes `rain_danger_score` et `heat_danger_score` (seules les colonnes historiques couplées y figurent).
> Pour cette étude scientifique, les indicateurs `rain_danger_score` et `heat_danger_score` ont été recalculés **en mémoire sans modifier la base**, exactement selon les fonctions validées `thresholds.compute_thresholds()` et `danger.compute_danger()`, à partir des données réelles de `weather.weather_daily` (2016–2025) et `weather.forecast_daily` (`2026-12-03`).

### 1.2 Audit quantitatif des variables disponibles

| Variable | Source vérifiée | Unité / Échelle | NULL / Manquants | Min | Q25 | Médiane | Moyenne | Q75 | Max |
|---|---|---|---|---:|---:|---:|---:|---:|---:|
| `temps_min` (ORS v2) | [travel_time_TTA_2024.csv](../../data/processed/v2/travel_time_TTA_2024.csv) *(identique au fichier racine, 0 écart)* | Minutes (`min`) | `0 / 146` | `1.00` | `23.95` | `38.45` | `43.52` | `61.60` | `120.20` |
| `distance_km` (ORS v2) | Idem (`methode = ORS_DRIVING_CAR`) | Kilomètres (`km`) | `0 / 146` | `0.47` | `16.00` | `28.37` | `32.26` | `45.68` | `101.94` |
| `classe_trajet` (seuils `15/45`) | Idem (`D-015`) | Ordinale `{1, 2, 3}` | `0 / 146` | `1` (`18`) | — | `2` (`66`) | `2.30` | — | `3` (`62`) |
| `population_2024` | [communes_TTA_2024.csv](../../data/processed/communes_TTA_2024.csv) | Habitants | `0 / 146` | `2 099` | `7 283` | `10 711.5` | `27 604.3` | `16 629.8` | `1 275 428` |
| `rain_danger_score` | Calculé sur `forecast_daily` (`2026-12-03`) & `weather_daily` | Ordinale `{0, 1, 2, 3}` ou `NULL` | `0` en hiver ; `143/146` en 24h seule juillet | `0` | — | — | — | — | `3` |
| `heat_danger_score` | Idem | Ordinale `{0, 1, 2, 3}` ou `NULL` | `0` sur les `146` communes | `0` | — | — | — | — | `3` |

- **Remarque critique sur `travel_time_TTA_2024.csv` :** `data/processed/travel_time_TTA_2024.csv` et `data/processed/v2/travel_time_TTA_2024.csv` sont strictement identiques (`0` ligne différente sur `146`). La répartition des classes actuelles est déséquilibrée vers les classes élevées : `12.3 %` en classe 1 (`18` communes), `45.2 %` en classe 2 (`66`) et `42.5 %` en classe 3 (`62`).

---

## 2. Normalisation météo et comparaison des combinaisons pour $M \in [0, 1]$

Les scores entiers ordinaux $\in \{0, 1, 2, 3\}$ sont normalisés linéairement vers $[0, 1]$ :
$$R = \frac{\text{rain\_danger\_score}}{3} \in \left\{0,\ \frac{1}{3},\ \frac{2}{3},\ 1\right\}, \qquad H = \frac{\text{heat\_danger\_score}}{3} \in \left\{0,\ \frac{1}{3},\ \frac{2}{3},\ 1\right\}$$
Toute valeur `NULL` conserve `NULL` (jamais remplacée par `0`).

### 2.1 Comparaison théorique et empirique sur épisodes réels (146 communes)

| Méthode | Formule | `2021-12-22` *(pluie contrastée, $H=0$)* Méd. / Moy. / Max | `2023-10-17` *(72 communes pluie+chaleur)* Méd. / Moy. / Max | `2024-03-30` *(tempête $R=1, H=0$)* Min / Moy. / Max | Hypothèses & Limites |
|---|---|---|---|---|---|
| **Maximum** | $M_{\max} = \max(R, H)$ | `0.667 / 0.527 / 1.000` (`40` $\ge 0.9$) | `0.667 / 0.610 / 1.000` (`29` $\ge 0.9$) | `1.000 / 1.000 / 1.000` | Simple, aucune dilution d'un aléa extrême seul. **Limite :** un cumul simultané `pluie=2 + chaleur=2` score exactement comme `pluie=2 + chaleur=0` (`0.667`). |
| **Moyenne pondérée (50/50)** | $0.5 R + 0.5 H$ | `0.333 / 0.264 / 0.500` (**`0` $\ge 0.9$**) | `0.333 / 0.413 / 1.000` (`3` $\ge 0.9$) | `0.500 / 0.500 / 0.500` | **Échec majeur (biais de dilution) :** lors d'une tempête historique à `R = 1` sans canicule ($H=0$), le score météo plafonne à `0.50` (ou `0.60` avec `60/40`), divisant par deux les alertes inondation ou canicule pures. |
| **Moyenne pondérée (60/40)** | $0.6 R + 0.4 H$ | `0.400 / 0.316 / 0.600` (`0` $\ge 0.9$) | `0.400 / 0.440 / 1.000` (`3` $\ge 0.9$) | `0.600 / 0.600 / 0.600` | Même défaut structurel que la moyenne 50/50 : plafonne à `0.60` en tempête pure et à `0.40` en canicule pure. |
| **Combinaison probabiliste** | $1 - (1 - R)(1 - H)$ | `0.667 / 0.527 / 1.000` (`40` $\ge 0.9$) | `0.667 / 0.654 / 1.000` (`29` $\ge 0.9$) | `1.000 / 1.000 / 1.000` | **Optimale :** égale à $R$ quand $H=0$, égale à $H$ quand $R=0$, bornée à `1.0` dès qu'un aléa atteint `3`, et valorise l'effet cumulatif des aléas composés (ex. sur `2023-10-17`, Tanger `R=2/3, H=2/3` passe de `0.667` à `0.889`). **Limite :** plus abstraite que $\max$ pour un décideur non mathématicien et place `1/3 + 1/3` à `0.556`. |

### 2.2 Gestion des valeurs manquantes dans $M$
- **Mode strict (`both_ok`) :** si `rain_status != DATA_AVAILABLE` ou `heat_status != DATA_AVAILABLE`, $M = \text{NULL}$ (`score = NULL`, couleur **Gris**). Sur la canicule du `2022-07-25` en mode `24h` seul (sans fenêtre `3j`), `143/146` communes n'ont pas de seuil pluie mensuel (`rain_level_24h = NULL`). Un mode strict effacerait la canicule ; la fenêtre prévisionnelle `3j` (couverte pour `146/146` communes) résout en pratique ce cas lorsque les 3 jours sont disponibles (`rain_danger_score = 0`, `M = H`), mais en cas d'absence réelle de `rain_danger_score` **ou** `heat_danger_score`, une règle explicite doit trancher entre `M = NULL` (rigueur stricte) et calcul partiel tracé (`M = composante disponible`, statut `PARTIAL`). Nous recommandons de **ne jamais masquer une indisponibilité comme un 0** : soit `M = NULL` (Gris avec infobulle de l'aléa disponible), soit mode dégradé explicitement étiqueté `PARTIAL_WEATHER`.

---

## 3. Construction et justification du facteur d'accessibilité $A \in [0, 1]$

Nous avons comparé 5 normalisations sur les 146 temps routiers réels (`temps_min` $\in [1.0,\ 120.2]\text{ min}$, $P_{90} = 79.05\text{ min}$) :

| Formulation de $A \in [0, 1]$ | Formule | Min | Médiane | Moyenne | Valeurs distinctes | $\rho_{\text{Spearman}}(t)$ | Limites observées |
|---|---|---:|---:|---:|---:|---:|---|
| $A_{\text{cls0}}$ (classes `D-015` centrées) | $(\text{classe\_trajet} - 1) / 2$ | `0.000` | `0.500` | `0.651` | **`3`** | `0.9106` | Effet de falaise à `15.0` et `45.0 min` ; `45.2 min` et `120.2 min` ont la même valeur `1.0`. D'après [sensibilite_bornes.csv](../../data/processed/sensibilite_bornes.csv), **`91/146` communes** changent de classe selon les bornes choisies. |
| $A_{\text{cls1}}$ (classes `/3`) | $\text{classe\_trajet} / 3$ | `0.333` | `0.667` | `0.767` | **`3`** | `0.9106` | Même perte d'information continue et jamais nulle (réduit la dynamique d'amplification). |
| **$A_{\text{lin}}$ (continue min-max)** | $\frac{t - 1.0}{120.2 - 1.0}$ | `0.000` | `0.314` | `0.357` | **`137`** | **`1.0000`** | **Aucune borne arbitraire** (strictement calée sur les bornes réelles ORS v2 de la région), préserve exactement le rang ($\rho = 1.000$) et supprime tout effet de seuil artificiel. |
| $A_{\text{cap90}}$ (plafonnée au $P_{90}$) | $\min\left(1, \frac{t - 1.0}{79.05 - 1.0}\right)$ | `0.000` | `0.480` | `0.523` | `123` | `0.9995` | Réduit l'influence de la queue `[80..120 min]`, mais sature `15` communes extrêmes du Rif à `1.0` ; corrélation de rang avec $A_{\text{lin}}$ quasi identique ($\rho = 0.999$ sur le score $S_2$). |
| $A_{\text{log}}$ (logarithmique) | $\frac{\ln(1+t)-\ln(2)}{\ln(121.2)-\ln(2)}$ | `0.000` | `0.727` | `0.696` | `137` | `1.0000` | Compresse excessivement les écarts au-dessus de `30 min` (`45 min` $\approx 0.77$ contre `120 min` $= 1.00$) et reste moins transparente pour des décideurs non techniques. |

**Conclusion sur $A$ :** retenir **$A_{\text{lin}} = \frac{\text{temps\_min} - t_{\min}}{t_{\max} - t_{\min}}$** sur l'étendue réelle observée (`1.0` à `120.2` min), avec un écart de classement quasi nul face à $A_{\text{cap90}}$ (`Spearman = 0.999` sur `2021-12-22` et `2023-10-17`) mais sans saturer les communes les plus isolées. *(Note : en cas de recalibrage futur d'ORS v2 modifiant `t_max`, borner `clip(0, 1)` sur les bornes de référence figées `[1.0, 120.2]` ou recalculer sur la série complète).*

---

## 4. Comparaison des modèles $S_1$, $S_2(\alpha)$ et $S_3$ sur les 146 communes

Les simulations ci-dessous utilisent les données réelles des `146` communes (`temps_min` ORS v2, $A = A_{\text{lin}}$ et $M = \max(R, H)$ pour isoler l'architecture du score ; voir aussi la colonne $S_{2,\text{prob}}$ pour l'effet de $M_{\text{prob}}$).

### 4.1 Distributions statistiques par scénario réel (`0..100`)

| Scénario réel (146 communes) | Modèle | Min | P25 | Médiane | Moyenne | P75 | P90 | Max | Nb `= 0` |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **2026-12-03** *(Calme hivernal, $M=0$ partout)* | **$S_1$** (`0.70M + 0.30A`) | `0.0` | `5.8` | `9.4` | `10.7` | `15.2` | `19.6` | **`30.0`** | `1` *(145 > 0)* |
| | **$S_2$** ($\alpha = 0.20..0.50$) | `0.0` | `0.0` | `0.0` | `0.0` | `0.0` | `0.0` | `0.0` | **`146`** |
| | **$S_3$** (`100 × M × A`) | `0.0` | `0.0` | `0.0` | `0.0` | `0.0` | `0.0` | `0.0` | **`146`** |
| **2021-12-22** *(Pluie contrastée : `0/1/2/3`)* | **$S_1$** | `0.1` | `28.1` | `51.0` | `47.6` | `72.0` | `78.5` | `96.5` | **`0`** *(même si M=0!)* |
| | **$S_2$** ($\alpha=0.20$) | `0.0` | `26.9` | `55.3` | `45.6` | `81.3` | `85.7` | `97.7` | `35` |
| | **$S_2$** ($\alpha=0.30$) | `0.0` | `23.6` | `49.5` | `42.0` | `72.0` | `78.5` | `96.5` | `35` |
| | **$S_2$** ($\alpha=0.40$) | `0.0` | `20.4` | `43.9` | `38.5` | `62.6` | `71.3` | `95.4` | `35` |
| | **$S_2$** ($\alpha=0.50$) | `0.0` | `17.1` | `38.1` | `34.9` | `55.7` | `64.1` | `94.2` | `35` |
| | **$S_3$** | `0.0` | `0.3` | `15.0` | `17.0` | `27.5` | `37.8` | `88.5` | `36` |
| **2023-10-17** *(Composé pluie+chaleur, 72 mixtes)* | **$S_1$** | `14.4` | `39.6` | `53.8` | `53.4` | `66.1` | `77.0` | `87.1` | `0` |
| | **$S_2$** ($\alpha=0.30$) | `0.0` | `28.8` | `51.4` | `48.7` | `59.6` | `77.0` | `87.1` | `4` |
| | **$S_2$** ($\alpha=0.40$) | `0.0` | `27.2` | `46.3` | `44.6` | `57.3` | `69.3` | `82.8` | `4` |
| | **$S_2$** ($\alpha=0.50$) | `0.0` | `25.7` | `41.2` | `40.5` | `52.8` | `63.0` | `78.5` | `4` |
| | **$S_3$** | `0.0` | `10.0` | `18.0` | `20.1` | `28.1` | `37.5` | `66.7` | `5` |
| **2024-03-30** *(Tempête généralisée, $M=1$)* | **$S_1$** | `70.0` | `75.8` | `79.4` | `80.7` | `85.2` | `89.6` | `100.0` | `0` |
| | **$S_2$** ($\alpha=0.30$) | `70.0` | `75.8` | `79.4` | `80.7` | `85.2` | `89.6` | `100.0` | `0` |
| | **$S_2$** ($\alpha=0.40$) | `60.0` | `67.7` | `72.6` | `74.3` | `80.3` | `86.2` | `100.0` | `0` |
| | **$S_2$** ($\alpha=0.50$) | `50.0` | `59.6` | `65.7` | `67.8` | `75.4` | `82.7` | `100.0` | `0` |
| | **$S_3$** | `0.0` | `19.2` | `31.4` | `35.7` | `50.8` | `65.5` | `100.0` | `1` |

### 4.2 Sensibilité aux pondérations et stabilité des rangs
- **Entre $\alpha = 0.20, 0.30, 0.40, 0.50$ sur $S_2$ :** la corrélation de rang de Spearman atteint **`0.999` à `1.000`** sur `2021-12-22` et **`0.995` à `1.000`** sur `2023-10-17`. Le classement relatif des communes est donc extrêmement robuste au choix de $\alpha$.
- **À l'inverse, $S_3$ décroche fortement :** $\rho_{\text{Spearman}}(S_2, S_3) = 0.843$ sur `2021-12-22` et seulement **`0.696–0.734`** sur `2023-10-17`, car $S_3$ rétrograde massivement les grandes villes exposées à de forts aléas météorologiques.

### 4.3 Exemples de communes représentatives et cas extrêmes

| Commune (`code`) | `temps_min` | Pop. 2024 | Scénario `2021-12-22` ($R, H$) | $S_1$ | $S_2(\alpha=0.2)$ | $S_2(\alpha=0.4)$ | $S_2(\alpha=0.5)$ | $S_3$ |
|---|---:|---:|---|---:|---:|---:|---:|---:|
| **Chefchaouen** (`MA-01-151-0101`) | `1.0 min` | `46 168` | $R=1, H=0$ | `23.3` | `26.7` | `20.0` | `16.7` | **`0.0`** |
| **Tanger** (`MA-01-511-0100`) | `5.8 min` | `1 275 428` | **$R=3, H=0$** | `71.2` | `80.8` | **`61.6`** | `52.0` | **`4.0`** |
| **Martil** (`MA-01-573-0103`) | `17.0 min` | `95 896` | $R=2, H=0$ | `50.7` | `55.1` | `43.6` | `37.8` | `8.9` |
| **Anjra** (`MA-01-227-0305`) | `38.7 min` | `17 251` | $R=3, H=0$ | `79.5` | `86.3` | `72.7` | `65.8` | `31.6` |
| **Jbel Lahbib** (`MA-01-571-0309`) | `69.0 min` | `4 126` | $R=2, H=0$ | `63.8` | `60.9` | `55.2` | `52.3` | `38.0` |
| **Tamorot** (`MA-01-151-0323`) | `120.2 min` | `24 258` | **$R=0, H=0$** | **`30.0`** | `0.0` | **`0.0`** | `0.0` | `0.0` |

- **Lecture directe des anomalies résolues par $S_2(\alpha=0.40)$ :**
  1. Par temps sec à **Tamorot** (`R=0, H=0`), $S_1 = 30.0$ surclasse **Chefchaouen** sous pluie modérée ($R=1$, $S_1 = 23.3$), alors que $S_2$ donne correctement `0.0` vs `20.0`.
  2. Sous pluie extrême à **Tanger** (`R=3`, 1,28 M hab.), $S_3$ donne `4.0/100` (et `0.0` à Chefchaouen !), contre `61.6/100` avec $S_2(\alpha=0.40)$ — tout en laissant **Anjra** (`72.7`) et **Tamorot** (`100` si $R=3$) nettement au-dessus.
  3. Sur **`2023-10-17` (composé pluie+chaleur)**, à **Tanger** (`R=2, H=2`), $S_2(\alpha=0.40)$ vaut `41.1` avec $M_{\max}$ et **`54.8`** avec $M_{\text{prob}}$.

### 4.4 Synthèse comparative et choix recommandé de $\alpha$
- **$S_1$ rejeté :** viole le principe métier fondamental ($M=0 \implies S \neq 0$) ; transforme l'isolement permanent en fausse alerte météo.
- **$S_3$ rejeté :** annule le risque urbain (`Tanger = 4.0`, `Chefchaouen = 0.0` en pluie niveau 3) et compresse la médiane de la tempête du `2024-03-30` à `31.4/100`.
- **$S_2$ avec $\alpha = 0.40$ retenu :** offre le meilleur équilibre entre sensibilité à l'aléa urbain (`[20, 40, 60]` pour niveaux `1, 2, 3`) et amplification par l'isolement rural (`factor 0.60 -> 1.00`, soit un multiplicateur maximal de **`×1.67`** entre `1.0 min` et `120.2 min`, contre `×1.25` trop plat à $\alpha=0.20$, `×1.43` à $\alpha=0.30$ et `×2.00` abaissant Tanger niveau 2 à `34.7` à $\alpha=0.50$).

---

## 5. Rôle de `population_2024` : indicateur d'exposition séparé

L'audit statistique démontre que `population_2024` **ne doit pas entrer dans le calcul du score communal** :
- **Concentration urbaine extrême :** sur **`4 030 222`** habitants régionaux, **Tanger** (`1 275 428` hab.) pèse **`31.65 %`** du total et les 5 premières communes urbaines concentrent **`50.93 %`** (`2 052 513` hab.), alors que la médiane communale n'est que de `10 711.5` hab. (`min = 2 099` à Al Kharroub).
- **Anticorrélation avec l'enclavement :** `corr_pearson(pop, temps_min) = -0.2027` et `corr_spearman = -0.2524` (les grandes villes abritent les hôpitaux ; les communes rurales isolées ont des populations plus faibles).
- **Conséquence :** pondérer le score communal par la population écraserait systématiquement les `62` communes rurales de classe 3 (ex. `Jbel Lahbib` `4 126` hab., `Tamorot` `24 258` hab.) derrière les métropoles. `population_2024` doit rester un **indicateur d'exposition complémentaire** (`personnes_exposées` par classe de couleur, et critère de priorisation à niveau de risque égal, conformément à `D-018`).

---

## 6. Étude de la classification par couleurs (`0–100` + `Gris`)

### 6.1 Ruptures naturelles observées (Fisher-Jenks et quantiles)

Sur l'échantillon réel combinant les 4 régimes climatiques (`2026-12-03`, `2021-12-22`, `2023-10-17`, `2024-03-30` ; `4 × 146 = 584` observations) :

| Modèle | Fisher-Jenks 4 classes (`[min, b1, b2, b3, max]`) | Fisher-Jenks 3 classes sur `> 0` (`[min>0, b2, b3, max]`) | Quantiles `Q25 / Q50 / Q75 / Q90` |
|---|---|---|---|
| **$S_1$** (`70/30`) | `[0.0, 21.32, 44.65, 68.24, 100.0]` | `[0.10, 31.09, 64.17, 100.0]` | `16.48 / 52.96 / 76.07 / 83.09` |
| **$S_2$ ($\alpha=0.30$)** | `[0.0, 11.67, 39.54, 68.33, 100.0]` | `[23.33, 39.54, 68.33, 100.0]` | `0.00 / 50.86 / 76.02 / 83.09` |
| **$S_2$ ($\alpha=0.40$)** | **`[0.0, 10.00, 36.06, 61.90, 100.0]`** | **`[20.00, 36.06, 61.90, 100.0]`** | `0.00 / 45.59 / 68.02 / 77.46` |
| **$S_2$ ($\alpha=0.50$)** | `[0.0, 8.33, 43.60, 67.41, 100.0]` | `[16.67, 43.60, 67.41, 100.0]` | `0.00 / 40.32 / 60.71 / 71.82` |
| **$S_3$** (`M × A`) | `[0.0, 10.67, 29.71, 53.31, 100.0]` | `[0.11, 22.30, 47.06, 100.0]` | `0.00 / 14.26 / 28.86 / 45.95` |

On observe une convergence structurelle remarquable sur les modèles $S_1$ et $S_2(\alpha \in [0.30, 0.50])$ :
1. Sur $S_2(\alpha=0.40)$, un score non nul commence à `20.0` (`M=1/3`, `A=0`), d'où la première cassure naturelle de Fisher-Jenks à `10.0` (qui isole exactement le régime `0` de l'intervalle `[20.0, 33.3]`).
2. La deuxième cassure (`36.06` pour $\alpha=0.40$, `39.54` pour $\alpha=0.30$, `44.65` pour $S_1$) sépare l'aléa modéré niveau 1 (`[20.0, 33.3]`) de l'aléa élevé niveau 2 (`[40.0, 66.7]`) ; la borne **`40.0`** correspond exactement à ce saut algébrique.
3. La troisième cassure (`61.90` pour $\alpha=0.40$, `68.33` pour $\alpha=0.30$, `68.24` pour $S_1$) se situe autour de **`65`** (entre `61.9` et `68.3`), séparant les situations élevées (`M=2/3` jusqu'à `~112 min`) des crises critiques (`M=1` avec temps de trajet $\ge 16\text{ min}$ ou `M=2/3` sur les communes les plus enclavées $> 112\text{ min}$).

### 6.2 Grille de couleurs recommandée et stabilité inter-modèles

| Couleur | Intervalle (`score ∈ [0, 100]`) | Niveau de risque | Justification empirique & interprétation métier |
|---|---|---|---|
| **Vert** | `[0, 20)` *(après arrondi à 2 décimales ; sous $S_2(\alpha=0.40)$, seul $S = 0$ y tombe)* | **Risque faible** | Correspond à l'absence de danger météo ($M=0$) sous $S_2$, et filtre le bruit résiduel d'éloignement faible sous $S_1$. |
| **Jaune** | `[20, 40)` | **Risque modéré** | Encadre exactement l'aléa météo niveau 1 (`M=1/3` : `[20.0, 33.3]` sous $S_2(\alpha=0.40)$), encadré par la cassure Jenks à `36.1`. |
| **Orange** | `[40, 65)` | **Risque élevé** | Encadre l'aléa niveau 2 (`M=2/3` jusqu'à `112 min`) ainsi que les communes urbaines très proches des hôpitaux (`< 16 min`) en aléa niveau 3 (`[60.0, 64.9]`). |
| **Rouge** | `[65, 100]` | **Risque très élevé** | Aligne avec la cassure Jenks haute (`61.9–68.3`) : cible les communes en aléa extrême (`M=1`) hors proximité immédiate (`>= 16 min`, soit `128/146` en tempête `2024-03-30`) et les communes ultra-enclavées en aléa niveau 2. |
| **Gris** | `score IS NULL` | **Données insuffisantes / Score non calculable** | Attribué dès qu'une composante requise manque (`DATA_UNAVAILABLE` ou `DATA_INSUFFICIENT`). **Jamais converti en `0` ni affiché en Vert.** |

**Stabilité comparée sur `2021-12-22` (pluie contrastée) et `2023-10-17` (composé) avec la grille `[0, 20) / [20, 40) / [40, 65) / [65, 100]` :**

| Scénario | Modèle | Vert | Jaune | Orange | Rouge |
|---|---|---:|---:|---:|---:|
| `2026-12-03` *(Calme)* | **$S_2$ ($\alpha=0.30/0.40/0.50$)** | **`146`** | `0` | `0` | `0` |
| `2026-12-03` *(Calme)* | $S_1$ (`70/30`) | `133` | `13` | `0` | `0` |
| `2021-12-22` *(Contrasté)* | **$S_2$ ($\alpha=0.40$)** / $S_2$ ($\alpha=0.30$) / $S_1$ | `36` / `35` / `30` | `30` / `31` / `31` | `46` / `40` / `39` | `34` / `40` / `46` |
| `2023-10-17` *(Composé)* | **$S_2$ ($\alpha=0.40$)** / $S_2$ ($\alpha=0.30$) / $S_1$ | `4` / `4` / `2` | `47` / `46` / `37` | `69` / `65` / `69` | `26` / `31` / `38` |
| `2024-03-30` *(Tempête)* | **$S_2$ ($\alpha=0.40$)** | `0` | `0` | `18` | `128` |
| `2024-03-30` *(Tempête)* | $S_3$ (`M × A`) | `41` | `48` | `41` | `16` |

*(Remarque sur le cas limite flottant : avec `S2_a040` et `M = 1/3, A = 0`, le produit flottant `100 * (1/3) * 0.60` peut valoir `19.999999999999996` ; l'implémentation devra donc arrondir le score — ex. `round(S, 2)` — ou borner Vert à `score < 19.9` / `score == 0` afin que Chefchaouen `1.0 min` sous `rain=1` soit bien classée en **Jaune** `20.0`).*

### 6.3 Traitement des communes à score incomplet ou indisponible
- Si l'un des indicateurs requis (`rain_danger_score`, `heat_danger_score` en mode strict, ou `temps_min`) est `NULL` (`DATA_UNAVAILABLE` ou `DATA_INSUFFICIENT`) :
  - `score = NULL` (jamais `0`), couleur = **Gris**, comptée à part dans les KPI d'exhaustivité (`complétude = nb_calculables / 146`).
  - L'affichage (infobulle/tableau) doit explicitement indiquer si l'indisponibilité vient des seuils pluie (ex. juillet en mode 24h), des prévisions manquantes ou d'un trajet manquant, tout en présentant la valeur brute de la composante disponible (ex. `heat_danger_score = 3`) sans la dissimuler.
  - Une règle de repli partiel tracée (`M = H` avec badge `PARTIAL` lorsque seul `rain_status = DATA_INSUFFICIENT` en canicule estivale) peut être envisagée en option métier par Hakima, à condition de ne jamais afficher la commune comme complète.

---

## 7. Recommandation finale et prochaines étapes (hors exécution)

1. **Formule cible recommandée pour l'intégration future avec Hakima :**
   $$R = \frac{\text{rain\_danger\_score}}{3},\quad H = \frac{\text{heat\_danger\_score}}{3},\quad M = 1 - (1 - R)(1 - H),\quad A = \frac{\text{temps\_min} - 1.0}{119.2}$$
   $$S = \text{round}\big(100 \times M \times (0.60 + 0.40 \cdot A),\ 2\big) \in [0,\ 100]$$
   avec `population_2024` conservée comme axe d'exposition séparé, et grille de couleurs **`Vert [0, 20)` / `Jaune [20, 40)` / `Orange [40, 65)` / `Rouge [65, 100]` / `Gris (NULL)`**.
2. **Conditions préalables avant toute implémentation de ce score dans `score.py` / `daily.py` :**
   - Validation PostgreSQL sur une base de test isolée de [sql/migrate_weather_metrics.sql](../../sql/migrate_weather_metrics.sql) + `build_thresholds.py` + `run_risk_daily.py`.
   - Validation métier par Hakima et l'équipe de la combinaison retenue pour $M$ ($1-(1-R)(1-H)$ vs $\max(R,H)$), du choix de $\alpha = 0.40$ et de la politique de repli partiel en été (`M = H` tracé vs `Gris`).
