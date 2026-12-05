# Contrat des indicateurs météorologiques pour le futur score global (GeoVulnera TTA)

**Destinataire :** Hakima & équipe scoring global
**Source de vérité implémentée :** [src/tta_risk/scoring/danger.py](../../src/tta_risk/scoring/danger.py), [src/tta_risk/weather/thresholds.py](../../src/tta_risk/weather/thresholds.py), [src/tta_risk/db/database.py](../../src/tta_risk/db/database.py), [sql/migrate_weather_metrics.sql](../../sql/migrate_weather_metrics.sql)

> [!IMPORTANT]
> Ce document décrit uniquement **ce que le module météorologique calcule et expose**. Le choix de la formule combinant pluie et chaleur dans le futur facteur météorologique $M$ et dans le score global reste entièrement à la discrétion d'Hakima et de l'équipe.
> Tant qu'Hakima n'a pas fait évoluer `score.py` et `daily.py`, l'ancien contrat (`rain_level`, `heat_level`, `danger`, `dominant`, `weather_status`, `score = danger * classe_trajet`, `data_status`) est **strictement préservé sans modification**.

---

## 1. Colonnes disponibles (contrat de sortie)

### 1.1 Nouveaux indicateurs indépendants exposés

| Colonne | Type Python / SQL | Plage / Valeurs possibles | Signification |
|---|---|---|---|
| `rain_danger_score` | `Int64` / `SMALLINT` | `0, 1, 2, 3` ou `NULL` | Danger pluviométrique synthétique (`max` des fenêtres valides 24h et prévisionnelle 3j). |
| `rain_status` | `str` / `TEXT` | `DATA_AVAILABLE`, `DATA_INSUFFICIENT`, `DATA_UNAVAILABLE` | Disponibilité propre du calcul pluie (totalement indépendante de la chaleur). |
| `rain_quality` | `str` / `TEXT` | `COMPLETE`, `PARTIAL`, `UNAVAILABLE` | Couverture des fenêtres pluie : `COMPLETE` (24h + 3j valides), `PARTIAL` (1 seule des 2 fenêtres valide), `UNAVAILABLE` (0 fenêtre valide). |
| `heat_danger_score` | `Int64` / `SMALLINT` | `0, 1, 2, 3` ou `NULL` | Danger thermique indépendant (seuils mensuels + plancher annuel anti-faux positifs hivernaux). |
| `heat_status` | `str` / `TEXT` | `DATA_AVAILABLE`, `DATA_INSUFFICIENT`, `DATA_UNAVAILABLE` | Disponibilité propre du calcul chaleur (totalement indépendante de la pluie). |

### 1.2 Colonnes détaillées complémentaires (fenêtres pluie)

| Colonne | Type Python / SQL | Signification |
|---|---|---|
| `precip_24h` | `float` / `REAL` | Précipitation prévue/observée sur le jour $J$ (`mm`, $\ge 0$). |
| `rain_level_24h` | `Int64` / `SMALLINT` | Niveau pluie 24h (`0..3` ou `NULL`). |
| `precip_forecast_3d` | `float` / `REAL` | Cumul prévisionnel sur 3 jours continus $J + (J+1) + (J+2)$ (`mm`). |
| `rain_level_forecast_3d` | `Int64` / `SMALLINT` | Niveau pluie prévisionnelle 3 jours (`0..3` ou `NULL`). |
| `rain_pattern` | `str` / `TEXT` | Phénomène dominant : `pic_intense_24h`, `accumulation_previsionnelle_3j`, `aucun_danger`, `donnees_insuffisantes`. |

### 1.3 Colonnes historiques conservées intactes (compatibilité actuelle)
`rain_level`, `heat_level`, `danger`, `dominant`, `weather_status`, `classe_trajet`, `score`, `niveau`, `raison`, `data_status`.

---

## 2. Unités, seuils climatiques et constantes physiques

| Paramètre | Valeur / Unité | Rôle |
|---|---|---|
| Unité précipitations | `mm` (millimètres) | Domaine physique valide : $[0.0,\ +\infty)$ fini. |
| Unité température maximale | `°C` (degrés Celsius) | Domaine physique valide : $[-50.0,\ 60.0]$. |
| `RAIN_MIN_MM` | `1.0 mm` | Sous `1.0 mm`, une journée n'est pas considérée comme pluvieuse (`rain_level_24h = 0`). |
| `RAIN_3D_MIN_MM` | `3.0 mm` | Sous `3.0 mm` cumulés sur 3 jours, le niveau 3 jours vaut `0`. |
| `MIN_RAIN_DAYS` | `20` jours | Effectif minimal de jours $\ge 1.0\text{ mm}$ (ou fenêtres 3j $\ge 3.0\text{ mm}$) sur l'historique 10 ans pour publier des seuils. |
| Seuils pluie 24h (`weather.thresholds`) | `rain_p65`, `rain_p80`, `rain_p90` (`mm`) | Quantiles mensuels par commune des jours pluvieux ($\ge 1.0\text{ mm}$) sur 2016–2025 (`NULL` si `< 20` jours, principalement en été). |
| Seuils pluie 3j (`weather.thresholds` étendu) | `rain_3d_p65`, `rain_3d_p80`, `rain_3d_p90` (`mm`) | Quantiles par commune des cumuls continus de 3 jours ($\ge 3.0\text{ mm}$) sur 2016–2025 (`146/146` communes couvertes). |
| Seuils chaleur mensuels (`weather.thresholds`) | `heat_p65`, `heat_p80`, `heat_p90` (`°C`) | Quantiles mensuels par commune de `temperature_2m_max` (`146/146` communes). |
| Seuils chaleur annuels (`weather.thresholds` étendu) | `ann_heat_p80`, `ann_heat_p90`, `ann_heat_p95` (`°C`) | Quantiles annuels 10 ans par commune (médianes régionales : `28.30 / 31.20 / 33.24 °C`, `146/146` communes). |

*(Aucune fenêtre de 7 jours n'existe dans le module).*

---

## 3. Formules réelles implémentées

### 3.1 Danger lié aux précipitations (`rain_danger_score`)

1. **Fenêtre 24 heures (`rain_level_24h`)** pour le jour cible $J$ :
   - Si `precip_mm` est manquant/invalide $\Rightarrow$ `DATA_UNAVAILABLE` (`NULL`).
   - Si `rain_p65/80/90` manquent ou sont non monotones $\Rightarrow$ `DATA_INSUFFICIENT` (`NULL`).
   - Sinon :
     $$\text{rain\_level\_24h} = \begin{cases} 0 & \text{si } P_J < 1.0\text{ mm ou } P_J < \text{rain\_p65} \\ 1 & \text{si } \text{rain\_p65} \le P_J < \text{rain\_p80} \\ 2 & \text{si } \text{rain\_p80} \le P_J < \text{rain\_p90} \\ 3 & \text{si } P_J \ge \text{rain\_p90} \end{cases}$$

2. **Fenêtre prévisionnelle sur 3 jours (`precip_forecast_3d`, `rain_level_forecast_3d`)** pour une même commune (et un même `forecast_issued_on`) au jour $J$ :
   - Exige **exactement les 3 dates uniques consécutives** $J$, $J+1$, $J+2$, sans doublon de date et avec 3 valeurs finies $\ge 0$ :
     $$\text{precip\_forecast\_3d}(J) = P_J + P_{J+1} + P_{J+2}$$
   - Si une date manque, si une date est dupliquée sur $[J, J+2]$, ou si l'une des 3 valeurs est `NULL`/invalide $\Rightarrow$ `precip_forecast_3d = NULL`, `rain_level_forecast_3d = NULL`, statut `DATA_UNAVAILABLE`.
   - Si `rain_3d_p65/80/90` manquent $\Rightarrow$ `rain_level_forecast_3d = NULL`, statut `DATA_INSUFFICIENT`.
   - Sinon classification identique sur `(rain_3d_p65, rain_3d_p80, rain_3d_p90)` avec plancher `precip_forecast_3d < 3.0 mm -> 0`.

3. **Agrégation finale pluie (`rain_danger_score`)** — sans additionner les fenêtres :
   - Si les deux fenêtres sont `DATA_AVAILABLE` $\Rightarrow$ $\max(\text{rain\_level\_24h},\ \text{rain\_level\_forecast\_3d})$, `rain_quality = 'COMPLETE'`, `rain_status = 'DATA_AVAILABLE'`.
   - Si **une seule** fenêtre est `DATA_AVAILABLE` $\Rightarrow$ niveau de cette fenêtre, `rain_quality = 'PARTIAL'`, `rain_status = 'DATA_AVAILABLE'`.
   - Si **aucune** des deux n'est disponible $\Rightarrow$ `rain_danger_score = NULL`, `rain_quality = 'UNAVAILABLE'`, `rain_status = 'DATA_INSUFFICIENT'` (si au moins une fenêtre a des pluies valides mais sans seuils) ou `'DATA_UNAVAILABLE'`.

### 3.2 Danger thermique indépendant (`heat_danger_score`)

- Calculé à partir de `tmax_c` **indépendamment de la pluie**.
- Lorsque les seuils annuels (`ann_heat_p80`, `ann_heat_p90`, `ann_heat_p95`) sont présents (cas nominal après migration et recalcul des seuils) :
  $$\text{eff\_p65} = \max(\text{heat\_p65},\ \text{ann\_heat\_p80})$$
  $$\text{eff\_p80} = \max(\text{heat\_p80},\ \text{ann\_heat\_p90})$$
  $$\text{eff\_p90} = \max(\text{heat\_p90},\ \text{ann\_heat\_p95})$$
- Classification `0..3` de `tmax_c` contre `(eff_p65, eff_p80, eff_p90)` (`DATA_UNAVAILABLE` si `tmax_c` manquant/aberrant ; `DATA_INSUFFICIENT` si un seuil requis manque ou est non monotone).
- *(Compatibilité transitoire : si les colonnes `ann_heat_*` ne sont pas encore dans le DataFrame / la base pré-migration, `compute_heat_danger()` utilise les seuils mensuels `heat_p65/80/90`).*

---

## 4. Gestion stricte des valeurs manquantes et indépendance

1. **Aucune imputation par zéro :** une précipitation `NULL`, une date manquante sur $J+1$ ou $J+2$, une date dupliquée ou un seuil `NULL` ne produisent jamais `0` mais `NULL` (`pd.NA` / `None`).
2. **Indépendance pluie $\leftrightarrow$ chaleur :**
   - `precip_mm = NULL` ou `rain_p65..90 = NULL` $\Rightarrow$ `rain_danger_score` affecté uniquement ; `heat_danger_score` reste calculé normalement (`heat_status = 'DATA_AVAILABLE'`).
   - `tmax_c = NULL` ou `heat_p65..90 = NULL` $\Rightarrow$ `heat_danger_score` affecté uniquement ; `rain_danger_score` reste calculé normalement (`rain_status = 'DATA_AVAILABLE'`).
3. **Protection contre l'écrasement en base :** lors d'un upsert dans `weather.risk_daily`, une exécution ultérieure dégradée (`data_status <> 'DATA_AVAILABLE'`) n'écrase jamais une ligne précédente déjà complète (`data_status = 'DATA_AVAILABLE'`).

---

## 5. Exemples numériques simples

Supposons une commune ayant :
- Seuils pluie 24h : `(8.0, 12.0, 20.0)` mm ; seuils pluie 3j : `(15.0, 25.0, 35.0)` mm.
- Seuils chaleur décembre : `(17.0, 18.5, 19.8)` °C ; seuils chaleur juillet : `(31.0, 33.0, 34.5)` °C.
- Seuils chaleur annuels : `(28.0, 30.5, 32.5)` °C.

| Cas | Entrées | Détails intermédiaires | Sorties météo |
|---|---|---|---|
| **1. Pic 24h intense** | $P_J=24\text{ mm}$, $P_{J+1}=0$, $P_{J+2}=0$, $T_{\max}=16\text{ °C}$ (déc.) | `rain_level_24h = 3`, `precip_forecast_3d = 24.0` $\rightarrow$ `rain_level_forecast_3d = 1` | `rain_danger_score = 3` (`COMPLETE`, `pic_intense_24h`), `heat_danger_score = 0` (`DATA_AVAILABLE`) |
| **2. Pluies modérées répétées sur 3j** | $P_J=9\text{ mm}$, $P_{J+1}=13\text{ mm}$, $P_{J+2}=15\text{ mm}$, $T_{\max}=15\text{ °C}$ (déc.) | `rain_level_24h = 1`, `precip_forecast_3d = 37.0` $\rightarrow$ `rain_level_forecast_3d = 3` | `rain_danger_score = 3` (`COMPLETE`, `accumulation_previsionnelle_3j`), `heat_danger_score = 0` |
| **3. Hiver doux sans pluie** | $P_J=0$, $P_{J+1}=0$, $P_{J+2}=0$, $T_{\max}=20.3\text{ °C}$ (déc.) | `eff_p65 = max(17.0, 28.0) = 28.0 °C` | `rain_danger_score = 0` (`COMPLETE`), **`heat_danger_score = 0`** *(pas de fausse alerte hivernale)* |
| **4. Canicule sans seuils pluie 24h** | $P_J=0$, `rain_p65..90 = NULL`, $P_{J+1}, P_{J+2}$ absents, $T_{\max}=38.0\text{ °C}$ (juil.) | `eff_p90 = max(34.5, 32.5) = 34.5 °C` | `rain_danger_score = NULL` (`DATA_INSUFFICIENT`, `UNAVAILABLE`), **`heat_danger_score = 3` (`DATA_AVAILABLE`)** |
| **5. Jour $J+1$ du lot avec pluie manquante sur $J+2$** | $P_{J+1}=14\text{ mm}$, $P_{J+2}=\text{NULL}$, $T_{\max}=18\text{ °C}$ | `rain_level_24h = 2`, `precip_forecast_3d = NULL` | `rain_danger_score = 2` (`PARTIAL`, `DATA_AVAILABLE`), `heat_danger_score = 0` |

---

## 6. Comment récupérer ces indicateurs pour le futur score global

### 6.1 Depuis PostgreSQL (`weather.risk_daily`) — une fois la migration appliquée
Utiliser `read_risk_daily(issued_on)` depuis [src/tta_risk/db/database.py](../../src/tta_risk/db/database.py) :
- La fonction détecte automatiquement la présence des colonnes étendues en base et retourne un `DataFrame` contenant notamment :
  `commune_code`, `forecast_issued_on`, `target_date`, `rain_danger_score`, `rain_status`, `rain_quality`, `rain_pattern`, `precip_24h`, `rain_level_24h`, `precip_forecast_3d`, `rain_level_forecast_3d`, `heat_danger_score`, `heat_status`.
- Requête SQL directe équivalente sur `weather.risk_daily` :
  ```sql
  SELECT commune_code, forecast_issued_on, target_date,
         rain_danger_score, rain_status, rain_quality, rain_pattern,
         precip_24h, rain_level_24h, precip_forecast_3d, rain_level_forecast_3d,
         heat_danger_score, heat_status
  FROM weather.risk_daily
  WHERE forecast_issued_on = :issued_on;
  ```

### 6.2 Depuis les DataFrames Python (en tests ou avant persistance)
Appeler `compute_danger(df)` (ou directement `compute_rain_danger(df)` et `compute_heat_danger(df)`) dans [src/tta_risk/scoring/danger.py](../../src/tta_risk/scoring/danger.py).

### 6.3 Point d'attention pour l'intégration future par Hakima
- La contrainte SQL historique `risk_daily_status_consistency` (dans [sql/init.sql](../../sql/init.sql)) ainsi que `valider_resultats_risque()` (dans [src/tta_risk/scoring/daily.py](../../src/tta_risk/scoring/daily.py)) imposent actuellement le contrat couplé `data_status` / `danger = max(rain_level, heat_level)`.
- Lorsque Hakima fera évoluer le score global pour consommer `rain_danger_score` / `heat_danger_score` et leur statut propre (`rain_status`, `heat_status`), il faudra coordonner la mise à jour de `score.py`, `daily.py` et de la contrainte `risk_daily_status_consistency`.
