# Audit scientifique et technique des indicateurs — GeoVulnera TTA

**Nature du document :** Audit méthodologique strictement en lecture seule (*read-only*)
**Périmètre :** 146 communes de la région Tanger-Tétouan-Al Hoceïma (`commune_code` HCP)
**Objectif :** Documenter précisément comment chaque indicateur destiné au futur score global est réellement calculé dans le dépôt, en séparant explicitement :
- **Faits observés** dans le code source, les fichiers de données et les schémas SQL ;
- **Choix techniques assumés** (paramétrages internes du projet) ;
- **Éléments non vérifiés ou propositions nouvelles** (non implémentés dans le code de production ou dépourvus de justification scientifique externe dans le dépôt).

> [!NOTE]
> Aucun fichier Python, SQL, Airflow, Open-Meteo ou du module d'Hakima, ni aucune base PostgreSQL (`tta_risk` ou `tta_risk_test`) n'ont été modifiés lors de cet audit. Aucune référence bibliographique externe absente du dépôt n'a été ajoutée.

---

## Synthèse rapide de l'audit

| Indicateur / Formule | Implémenté dans le code ? | État de disponibilité sur les 146 communes | Remarque critique |
|---|---|---|---|
| `rain_danger_score` | **Oui** (`danger.py`, `thresholds.py`) | **Validé sur `tta_risk_test`** (`146/146`) ; **absent en prod `tta_risk`** (migration non appliquée) | Pluie 24h manquante en été sur `268/1 752` couples commune-mois ; compensée par le cumul 3j (`146/146` seuils) quand les 3 jours sont présents. |
| `heat_danger_score` | **Oui** (`danger.py`, `thresholds.py`) | **Validé sur `tta_risk_test`** (`146/146`) ; **absent en prod `tta_risk`** (migration non appliquée) | Plancher annuel (`max(mensuel, annuel)`) présent en code et sur `tta_risk_test` ; en prod pré-migration, seul le calcul mensuel historique `heat_level` est persisté. |
| Accessibilité (`temps_min`, ORS v2) | **Oui** (`build_travel_time.py`, `daily.py`, `score.py`) | **146/146 communes** dans les CSV (`0` NULL) | `temps_min ∈ [1.0, 120.2]` min, `ORS_DRIVING_CAR` 146/146. Bornes `15 / 45 min` provisoires (`D-015`), non justifiées cliniquement. |
| Population (`population_2024`) | **Oui** (`build_demographics.py`, `score.py`) | **146/146 communes** dans le CSV (`0` NULL, total `4 030 222`) | Axe d'exposition séparé (`personnes_exposees` si `niveau == "rouge"`), exclu de la formule du score. |
| $R$, $H$, $M_{\text{prob}}$, $A_{\text{lin}}$ | **Non** (0 occurrence en code exécutable) | Propositions documentaires uniquement | Présentes uniquement dans [ETUDE_METHODOLOGIQUE_SCORE_GLOBAL.md](file:///c:/Users/dell/tta-health-access-risk/docs/scoring/ETUDE_METHODOLOGIQUE_SCORE_GLOBAL.md). |

---

## 1. Danger de pluie (`rain_danger_score`)

### 1.1 Source des données
- **Historique climatique (calcul des seuils) :** API **Open-Meteo Historical Weather** ([history_client.py#L23-L25](file:///c:/Users/dell/tta-health-access-risk/src/tta_risk/weather/history_client.py#L23-L25)), URL `https://archive-api.open-meteo.com/v1/archive`, variable `precipitation_sum` (`mm/jour`, fuseau `Africa/Casablanca`), issue des réanalyses **ERA5 / ERA5-Land** (Copernicus / ECMWF, mailles ~25 km et ~11 km, modèle `best_match` — [rapport_qualite_meteo.md#L15-L18](file:///c:/Users/dell/tta-health-access-risk/docs/rapport_qualite_meteo.md#L15-L18)). Période : `2016-01-01` à `2025-12-31` (`3 653` jours × `146` communes = `533 338` lignes dans `weather.weather_daily`).
- **Prévisions quotidiennes :** API **Open-Meteo Forecast** ([forecast_client.py#L23-L26](file:///c:/Users/dell/tta-health-access-risk/src/tta_risk/weather/forecast_client.py#L23-L26)), URL `https://api.open-meteo.com/v1/forecast`, variable `precipitation_sum` (`mm`), `FORECAST_DAYS = 3` (`J`, `J+1`, `J+2`), stockée dans `weather.forecast_daily(commune_code, forecast_issued_on, target_date, precip_mm, tmax_c)`.
- **Localisation d'interrogation :** coordonnées intérieures représentatives `start_lat`, `start_lon` de [communes_TTA_2024.csv](file:///c:/Users/dell/tta-health-access-risk/data/processed/communes_TTA_2024.csv) ([forecast_loader.py#L30-L45](file:///c:/Users/dell/tta-health-access-risk/src/tta_risk/weather/forecast_loader.py#L30-L45)). *(Fait documenté dans [rapport_qualite_meteo.md#L22](file:///c:/Users/dell/tta-health-access-risk/docs/rapport_qualite_meteo.md#L22) : le chargement initial historique du 27/11 avait utilisé `centroid_lat`/`centroid_lon`, créant un décalage de `5,03 km` sur Gueznaia ; le code a été corrigé sur `start_lat`/`start_lon`, mais le rechargement sélectif en base reste à vérifier).*

### 1.2 Fichiers et fonctions exécutés
- **Seuils historiques :** [thresholds.py](file:///c:/Users/dell/tta-health-access-risk/src/tta_risk/weather/thresholds.py) :
  - `_prepare_weather_df()` (L36–55) ;
  - `_compute_rain_3d_thresholds()` (L58–99) ;
  - `compute_thresholds()` (L122–181), appelé par [scripts/build_thresholds.py](file:///c:/Users/dell/tta-health-access-risk/scripts/build_thresholds.py) et persisté via `replace_thresholds()` ([database.py#L139-L161](file:///c:/Users/dell/tta-health-access-risk/src/tta_risk/db/database.py#L139-L161)).
- **Lecture & pipeline quotidien :** [scripts/run_risk_daily.py](file:///c:/Users/dell/tta-health-access-risk/scripts/run_risk_daily.py) :
  - `read_forecast_with_thresholds()` ([database.py#L236-L250](file:///c:/Users/dell/tta-health-access-risk/src/tta_risk/db/database.py#L236-L250)) ;
  - `_complete_commune_date_grid()` ([run_risk_daily.py#L27-L63](file:///c:/Users/dell/tta-health-access-risk/scripts/run_risk_daily.py#L27-L63)) ;
  - `compute_danger()` ([danger.py#L376-L453](file:///c:/Users/dell/tta-health-access-risk/src/tta_risk/scoring/danger.py#L376-L453)), qui délègue entièrement le volet pluie à `compute_rain_danger()` (L247–291), elle-même composée de `compute_rain_24h()` (L91–130) et `compute_forecast_3d_rain()` (L133–244) ;
  - Persistance via `convert_risk_df_to_extended_rows()` et `load_risk_rows()` ([database.py#L352-L398](file:///c:/Users/dell/tta-health-access-risk/src/tta_risk/db/database.py#L352-L398)).

### 1.3 Formules exactes
1. **Fenêtre 24 heures (`precip_24h`, `rain_level_24h`)** — [danger.py#L91-L130](file:///c:/Users/dell/tta-health-access-risk/src/tta_risk/scoring/danger.py#L91-L130) :
   - Validation physique : `precip_mm` doit être non NULL, fini et $\ge 0.0\text{ mm}$ (`MIN_PRECIP_MM = 0.0`).
   - Validation des seuils : `rain_p65`, `rain_p80`, `rain_p90` finis et monotones (`p65 <= p80 <= p90`, `_valid_thresholds()`, L48–59).
   - Classification :
     $$\text{rain\_level\_24h} = \begin{cases} 0 & \text{si } P_J < 1.0\text{ mm (} \texttt{RAIN\_MIN\_MM} \text{) ou } P_J < \text{rain\_p65} \\ 1 & \text{si } \text{rain\_p65} \le P_J < \text{rain\_p80} \\ 2 & \text{si } \text{rain\_p80} \le P_J < \text{rain\_p90} \\ 3 & \text{si } P_J \ge \text{rain\_p90} \end{cases}$$

2. **Fenêtre prévisionnelle 3 jours (`precip_forecast_3d`, `rain_level_forecast_3d`)** — [danger.py#L133-L244](file:///c:/Users/dell/tta-health-access-risk/src/tta_risk/scoring/danger.py#L133-L244) :
   - Groupement par `(commune_code, forecast_issued_on)` (ou `_SINGLE_` en appel autonome sans ces colonnes).
   - Détection stricte des doublons de `target_date` (`dup_mask`, L172) : toute paire `(groupe, date)` dupliquée sur $\{J, J+1, J+2\}$ rend le cumul invalide (`NaN`).
   - Exigence des **trois dates uniques consécutives** $d_0 = J$, $d_1 = J + 1\text{ jour}$, $d_2 = J + 2\text{ jours}$, chacune avec `precip_mm` non NULL, fini et $\ge 0$ :
     $$\text{precip\_forecast\_3d}(J) = \text{round}(P_J + P_{J+1} + P_{J+2},\ 6)$$
   - Classification identique sur `(rain_3d_p65, rain_3d_p80, rain_3d_p90)` avec plancher `precip_forecast_3d < 3.0 mm` (`RAIN_3D_MIN_MM = 3.0`) $\Rightarrow 0$.
   - *Aucune fenêtre de 7 jours n'existe dans le code ni dans les migrations SQL.*

3. **Agrégation du danger pluie (`rain_danger_score`)** — [danger.py#L247-L291](file:///c:/Users/dell/tta-health-access-risk/src/tta_risk/scoring/danger.py#L247-L291) :
   - Soient `ok24 = (rain_status_24h == 'DATA_AVAILABLE')` et `ok3d = (rain_status_forecast_3d == 'DATA_AVAILABLE')`.
   - Si `ok24` et `ok3d` : $\text{rain\_danger\_score} = \max(\text{rain\_level\_24h}, \text{rain\_level\_forecast\_3d})$, `rain_quality = 'COMPLETE'`, `rain_status = 'DATA_AVAILABLE'`.
   - Si une seule fenêtre est disponible (`ok24 ^ ok3d`) : niveau de la fenêtre disponible, `rain_quality = 'PARTIAL'`, `rain_status = 'DATA_AVAILABLE'`.
   - Si aucune fenêtre n'est disponible (`~ok24 & ~ok3d`) : `rain_danger_score = NULL` (`pd.NA`), `rain_quality = 'UNAVAILABLE'`, et `rain_status = 'DATA_INSUFFICIENT'` (si au moins une fenêtre manque de seuils) ou `'DATA_UNAVAILABLE'`.
   - **`rain_pattern`** : `'aucun_danger'` si `rain_danger_score == 0` ; `'accumulation_previsionnelle_3j'` si `rain_danger_score > 0` et la fenêtre 3j réalise strictement le maximum (ou seule 3j disponible) ; `'pic_intense_24h'` sinon quand `rain_danger_score > 0` ; `'donnees_insuffisantes'` si `~any_ok`.
   - **Gestion des NULL, données partielles et doublons :**
     - Aucun jour manquant sur $J+1$ ou $J+2$ n'est remplacé par `0` (`v0 is None or v1 is None or v2 is None` $\Rightarrow$ `NaN`, L206–207) ;
     - Les doublons sur $[J, J+2]$ annulent la fenêtre 3j (`NaN`, L200–202) sans casser `rain_level_24h` si le jour $J$ reste unique en amont ;
     - L'absence totale d'une commune ou d'une date dans `weather.forecast_daily` est matérialisée en `NaN` par `_complete_commune_date_grid()` ([run_risk_daily.py#L27-L63](file:///c:/Users/dell/tta-health-access-risk/scripts/run_risk_daily.py#L27-L63)) ;
     - Lors de l'upsert SQL (`upsert_risk_extended_query`, [database.py#L295-L330](file:///c:/Users/dell/tta-health-access-risk/src/tta_risk/db/database.py#L295-L330)), la clause `WHERE EXCLUDED.data_status = 'DATA_AVAILABLE' OR weather.risk_daily.data_status <> 'DATA_AVAILABLE'` empêche une exécution ultérieure dégradée d'écraser une ligne déjà complète en base.

### 1.4 Seuils et justification
- **Constantes implémentées** ([thresholds.py#L7-L12](file:///c:/Users/dell/tta-health-access-risk/src/tta_risk/weather/thresholds.py#L7-L12), [danger.py#L8-L9](file:///c:/Users/dell/tta-health-access-risk/src/tta_risk/scoring/danger.py#L8-L9)) :
  - `QUANTILES = [0.65, 0.80, 0.90]` pour les seuils mensuels 24h (`rain_p65/80/90`) et communaux 3j (`rain_3d_p65/80/90`) ;
  - `RAIN_MIN_MM = 1.0` mm (filtre le bruit numérique de bruine dans ERA5, jours pluvieux $\ge 1.0\text{ mm}$ uniquement) ;
  - `RAIN_3D_MIN_MM = 3.0` mm (filtre minimal sur les cumuls continus de 3 jours) ;
  - `MIN_RAIN_DAYS = 20` occurrences minimales sur 10 ans (par couple `(commune_code, month)` pour 24h, et par `commune_code` sur l'ensemble des 10 ans pour 3j).
- **Statut de justification :**
  - **Choix techniques documentés en interne :** `D-014` ([decisions.md#L129-L151](file:///c:/Users/dell/tta-health-access-risk/docs/decisions.md#L129-L151)) explique que `p65/p80/p90` a été conservé après implémentation par le membre B pour éviter une réécriture urgente et garder une carte lisible, en notant explicitement que `p90` (~1 épisode sur 10) est plus fréquent que `p99`.
  - **Absence de justification scientifique externe :** aucune référence hydrologique, agrométéorologique ou clinique ne justifie dans le dépôt le choix exact de `P65/P80/P90`, de `MIN_RAIN_DAYS = 20` ni de `RAIN_3D_MIN_MM = 3.0` (choix empiriques internes).

### 1.5 Références scientifiques / institutionnelles disponibles dans le dépôt
- **Présentes :** Copernicus / ECMWF (réanalyses ERA5 et ERA5-Land via Open-Meteo, [rapport_qualite_meteo.md#L16](file:///c:/Users/dell/tta-health-access-risk/docs/rapport_qualite_meteo.md#L16)).
- **Absentes :** aucune mention ni citation de **WMO** (OMM), **ETCCDI**, **OMS/WHO** ou de seuils d'alerte officiels de la DGM (Direction Générale de la Météorologie) n'existe dans le code ou la documentation du dépôt (0 occurrence trouvée).

### 1.6 Limites méthodologiques
1. **Résolution ERA5 (11–25 km) :** lisse les pics convectifs locaux et orographiques dans le Rif (Chefchaouen, Al Hoceïma).
2. **Cumul journalier uniquement :** pas d'intensité horaire (`mm/h`), pourtant déterminante pour les crues éclair et coupures de chaussée ([rapport_qualite_meteo.md#L103](file:///c:/Users/dell/tta-health-access-risk/docs/rapport_qualite_meteo.md#L103)).
3. **Trous estivaux sur les seuils 24h :** sur l'historique 10 ans, `MIN_RAIN_DAYS = 20` laisse environ `268` à `270` couples `(commune, mois)` sans seuil 24h (`NULL`) entre juin, juillet et août (`15,3–15,4 %` des `1 752` lignes — [rapport_qualite_meteo.md#L73-L85](file:///c:/Users/dell/tta-health-access-risk/docs/rapport_qualite_meteo.md#L73-L85)). Le calcul 3j résout cette lacune au niveau `rain_danger_score` (`146/146` seuils 3j non NULL), mais uniquement lorsque `J`, `J+1` et `J+2` sont simultanément disponibles (donc jamais pour le dernier jour de prévision `J+2` d'un lot de 3 jours).
4. **Absence de données sols/hydrologie :** aucune intégration du ruissellement, de l'état de saturation des sols ou des points de coupure routière historiques.

### 1.7 Disponibilité sur les 146 communes
- **Données historiques (`weather.weather_daily`) :** `146/146` communes (`533 338` lignes, `0` NULL, `2016-01-01..2025-12-31`).
- **Base de production (`tta_risk`) :** **non migrée à ce jour**. `weather.thresholds` ne possède que les 9 colonnes historiques (`1 752` lignes ; `rain_3d_p*` absents) et `weather.risk_daily` que les 15 colonnes historiques (`rain_danger_score`, `rain_quality`, `rain_pattern`, `rain_status` absents). `forecast_daily` contient `438` lignes pour `2026-12-03` (`146 × 3`).
- **Base de test isolée (`tta_risk_test`) :** migration [sql/migrate_weather_metrics.sql](file:///c:/Users/dell/tta-health-access-risk/sql/migrate_weather_metrics.sql) appliquée et validée ; `weather.thresholds` y dispose de `146/146` communes couvertes pour `rain_3d_p65/80/90` (`0` NULL) et `weather.risk_daily` persiste `438/438` lignes (`J`: `rain_quality = 'COMPLETE'`, `J+1`/`J+2`: `'PARTIAL'` faute de `J+3`/`J+4` dans un lot de 3 jours).

### 1.8 Éléments confirmés vs non vérifiés
- **Confirmés :** formules exactes dans `thresholds.py` et `danger.py`, conservation stricte de `MIN_RAIN_DAYS = 20`, `RAIN_MIN_MM = 1.0`, `RAIN_3D_MIN_MM = 3.0`, absence de fenêtre 7j, aucune imputation par 0, protection SQL anti-écrasement par exécution dégradée, validité bout-en-bout sur `tta_risk_test`.
- **Non vérifiés / en attente :** mise à jour effective du schéma et recalcul des seuils en **production `tta_risk`** ; vérification/rechargement en base des 4 communes touchées par l'écart `centroid` vs `start` (notamment Gueznaia) lors de l'ingestion historique initiale du 27/11.

---

## 2. Danger de chaleur (`heat_danger_score`)

### 2.1 Source des données
- **Historique climatique :** Open-Meteo Archive (`https://archive-api.open-meteo.com/v1/archive`), variable `temperature_2m_max` (`°C`), réanalyses ERA5/ERA5-Land, `2016-01-01..2025-12-31` (`533 338` lignes, `0` NULL, plage physique observée `−1,0 °C` à `48,9 °C` — [rapport_qualite_meteo.md#L43-L44](file:///c:/Users/dell/tta-health-access-risk/docs/rapport_qualite_meteo.md#L43-L44)).
- **Prévisions quotidiennes :** Open-Meteo Forecast (`https://api.open-meteo.com/v1/forecast`), variable `temperature_2m_max` stockée dans `weather.forecast_daily.tmax_c`.

### 2.2 Fichiers et fonctions exécutés
- **Seuils :** [thresholds.py](file:///c:/Users/dell/tta-health-access-risk/src/tta_risk/weather/thresholds.py) :
  - `compute_thresholds()` (L151–161 : quantiles mensuels `heat_p65`, `heat_p80`, `heat_p90`) ;
  - `_compute_annual_heat_thresholds()` (L102–119 : quantiles annuels `ann_heat_p80`, `ann_heat_p90`, `ann_heat_p95`).
- **Calcul quotidien :** `compute_heat_danger()` ([danger.py#L294-L373](file:///c:/Users/dell/tta-health-access-risk/src/tta_risk/scoring/danger.py#L294-L373)), appelée par `compute_danger()` (L393).

### 2.3 Formules exactes et prévention des faux positifs saisonniers
- **Validation des données :** `tmax_c` valide ssi non NULL, fini et dans $[-50.0,\ 60.0]\text{ °C}$ (`MIN_TEMP_C`, `MAX_TEMP_C`, [danger.py#L11-L12](file:///c:/Users/dell/tta-health-access-risk/src/tta_risk/scoring/danger.py#L11-L12), L327).
- **Seuils effectifs (plancher annuel activé si `ann_heat_p80/90/95` sont présents) :** [danger.py#L333-L358](file:///c:/Users/dell/tta-health-access-risk/src/tta_risk/scoring/danger.py#L333-L358) :
  $$\text{eff\_p65} = \max(\text{heat\_p65},\ \text{ann\_heat\_p80})$$
  $$\text{eff\_p80} = \max(\text{heat\_p80},\ \text{ann\_heat\_p90})$$
  $$\text{eff\_p90} = \max(\text{heat\_p90},\ \text{ann\_heat\_p95})$$
  *(En l'absence des colonnes annuelles en mode pré-migration, `compute_heat_danger()` bascule sur `heat_p65/80/90` seuls — L354–358).*
- **Classification `0..3` :**
  $$\text{heat\_danger\_score} = \begin{cases} 0 & \text{si } T_{\max} < \text{eff\_p65} \\ 1 & \text{si } \text{eff\_p65} \le T_{\max} < \text{eff\_p80} \\ 2 & \text{si } \text{eff\_p80} \le T_{\max} < \text{eff\_p90} \\ 3 & \text{si } T_{\max} \ge \text{eff\_p90} \end{cases}$$
- **Traitement des manquants et indépendance :**
  - Si `tmax_c` est NULL/hors $[-50, 60]$ $\Rightarrow$ `heat_danger_score = NULL`, `heat_status = 'DATA_UNAVAILABLE'`.
  - Si un seuil mensuel ou annuel requis est NULL ou non monotone (`_valid_thresholds()`, L48–59) $\Rightarrow$ `heat_danger_score = NULL`, `heat_status = 'DATA_INSUFFICIENT'`.
  - **Indépendance totale :** `compute_heat_danger()` ne lit ni `precip_mm`, ni `rain_p*`, ni `rain_status`. Une indisponibilité complète de la pluie n'altère ni `heat_danger_score` ni `heat_status`.
- **Comment le système évite les faux positifs saisonniers hivernaux :**
  - Avec les seuls percentiles mensuels sur 10 ans, le `P90` d'un mois d'hiver dans la région TTA se situe autour de `15,3` à `22,1 °C` (ex. une journée douce de décembre à `20,3 °C` déclenchait `heat_level = 3`).
  - L'introduction du plancher annuel `(ann_heat_p80, ann_heat_p90, ann_heat_p95)` — calculé sur les `3 653` jours/commune toutes saisons confondues (médianes régionales `28,30 / 31,20 / 33,24 °C`, [CONTRAT_INDICATEURS_METEO_POUR_SCORE_GLOBAL.md#L51](file:///c:/Users/dell/tta-health-access-risk/docs/meteo/CONTRAT_INDICATEURS_METEO_POUR_SCORE_GLOBAL.md#L51)) — impose qu'un niveau d'alerte chaleur reflète une température réellement chaude à l'échelle annuelle (ramenant les déclenchements `heat_danger_score >= 2` à `< 25 °C` sur 10 ans de `33 635` à `0`).

### 2.4 Seuils et justification
- **Seuils calculés :** `QUANTILES = [0.65, 0.80, 0.90]` par mois et `ANNUAL_HEAT_QUANTILES = [0.80, 0.90, 0.95]` sur la série 10 ans, sous garde-fou `MIN_HEAT_DAYS = 20`.
- **Statut de justification :**
  - **Choix techniques internes :** `p65/80/90` hérité de `D-014` ; le plancher `P80/P90/P95` annuel a été introduit pour corriger l'anomalie statistique des faux positifs d'hiver.
  - **Absence de justification sanitaire externe :** aucun seuil sanitaire absolu (ex. seuils biométéorologiques OMS/DGM ou indice combiné température-humidité) n'est utilisé ni cité dans le dépôt.

### 2.5 Références scientifiques / institutionnelles disponibles dans le dépôt
- **Présentes :** Copernicus / ECMWF (ERA5 / ERA5-Land via Open-Meteo).
- **Absentes :** aucune référence **OMS/WHO**, **WMO** ou étude épidémiologique reliant `tmax_c` aux admissions hospitalières ou à la mortalité thermique.

### 2.6 Limites méthodologiques
1. **Absence d'humidité et de température nocturne (`tmin`) :** `tmax_c` seul traite à l'identique `38 °C` sec et `38 °C` humide ([rapport_qualite_meteo.md#L104](file:///c:/Users/dell/tta-health-access-risk/docs/rapport_qualite_meteo.md#L104)).
2. **Absence de durée de vague de chaleur :** `heat_danger_score` évalue chaque jour $J$ isolément sans cumul sur $N$ jours chauds consécutifs.
3. **Effet de maille ERA5 et période de référence 2016–2025 :** biais potentiel sur des microclimats côtiers ou montagnards et sensibilité à une révision rétroactive d'Open-Meteo ([rapport_qualite_meteo.md#L106](file:///c:/Users/dell/tta-health-access-risk/docs/rapport_qualite_meteo.md#L106)).

### 2.7 Disponibilité sur les 146 communes
- **Historique (`weather.weather_daily`) :** `146/146` communes (`0` NULL, `0` mois insuffisant).
- **Prod (`tta_risk`) :** `weather.thresholds` a `146/146` communes pour `heat_p65/80/90`, mais **pas encore** `ann_heat_p80/90/95` ; `weather.risk_daily` persiste `heat_level` (mensuel pur) mais **pas encore** `heat_danger_score`.
- **Test (`tta_risk_test`) :** `146/146` communes couvertes pour `heat_p*` et `ann_heat_p*` (`0` NULL) ; `heat_danger_score` et `heat_status` persistés sur `438/438` lignes.

### 2.8 Éléments confirmés vs non vérifiés
- **Confirmés :** indépendance complète vis-à-vis de la pluie dans `compute_heat_danger()`, formule `max(mensuel, annuel)`, suppression des faux positifs `< 25 °C` validée par tests unitaires et tests PostgreSQL sur `tta_risk_test`.
- **Non vérifiés / en attente :** migration et recalcul des seuils en **production `tta_risk`** ; pertinence sanitaire locale des quantiles `P80/P90/P95` face à des données hospitalières réelles (absentes du dépôt).

---

## 3. Accessibilité (`data/processed/v2/travel_time_TTA_2024.csv`)

### 3.1 Source des données
- **Fichier audité :** [data/processed/v2/travel_time_TTA_2024.csv](file:///c:/Users/dell/tta-health-access-risk/data/processed/v2/travel_time_TTA_2024.csv) (`146` lignes × `15` colonnes). Comparaison vérifiée : ce fichier est **strictement identique** au fichier canonique lu par le pipeline ([data/processed/travel_time_TTA_2024.csv](file:///c:/Users/dell/tta-health-access-risk/data/processed/travel_time_TTA_2024.csv), `0` écart sur `146` lignes).
- **Moteur de calcul routier :** API **OpenRouteService / HeiGIT v2**, endpoint `https://api.heigit.org/openrouteservice/v2/directions/driving-car/geojson` ([build_travel_time.py#L38](file:///c:/Users/dell/tta-health-access-risk/scripts/build_travel_time.py#L38)), méthode **`ORS_DRIVING_CAR` sur `146/146` communes** (`0` recours au plan B `DETOUR_1.4` à vol d'oiseau).
- **Origine communale :** point intérieur représentatif (`start_lat`, `start_lon`) garantissant l'appartenance au polygone communal (`D-002`).
- **Référentiel des destinations :** [config/hospital_whitelist.json](file:///c:/Users/dell/tta-health-access-risk/config/hospital_whitelist.json) issu du croisement entre OpenStreetMap (Geofabrik Maroc, 12/11/2026) et la liste officielle du **MSPS** (`essp-2025.xlsx`) — [data_dictionary.md#L137-L163](file:///c:/Users/dell/tta-health-access-risk/docs/data_dictionary.md#L137-L163), [decisions.md#L223-L259](file:///c:/Users/dell/tta-health-access-risk/docs/decisions.md#L223-L259).

### 3.2 Fichiers et fonctions exécutés
- **Construction v2 :** [scripts/build_travel_time.py](file:///c:/Users/dell/tta-health-access-risk/scripts/build_travel_time.py) :
  - `load_whitelist()` (L98–104), `get_candidates_for_commune()` (L132–220+), `classe()` (L81–85), `DOC_NORMALIZATION_MAP` (L47–69), stratégie d'upsert préservant `96` communes non recalculées ;
- **Audit v1/v2 :** [scripts/audit_travel_routes_and_times.py](file:///c:/Users/dell/tta-health-access-risk/scripts/audit_travel_routes_and_times.py) (vérification de l'identité bit-à-bit des `96` communes préservées, contrôle de vitesses, longueurs EPSG:26191 et distance d'arrivée $\le 500\text{ m}$).
- **Consommation par le scoring actuel :** `charger_temps()` et `verifier_temps()` dans [daily.py#L64-L104](file:///c:/Users/dell/tta-health-access-risk/src/tta_risk/scoring/daily.py#L64-L104), et `classe_trajet()` dans [score.py#L117-L133](file:///c:/Users/dell/tta-health-access-risk/src/tta_risk/scoring/score.py#L117-L133).

### 3.3 Formules, destinations et statistiques observées
- **Colonne exacte du temps de trajet :** `temps_min` (en minutes décimales).
- **Sélection de la destination hospitalière (`get_candidates_for_commune`, [build_travel_time.py#L132-L220](file:///c:/Users/dell/tta-health-access-risk/scripts/build_travel_time.py#L132-L220)) :**
  - **15 hôpitaux publics officiels MSPS** géolocalisés dans `whitelist["facilities"]` + **1 candidat local opérationnel** non listé officiellement comme hôpital MSPS (`Hôpital Bni Saïd`, `osm_id = 1547030549`, ouvert uniquement aux 9 communes rattachées dans `whitelist["local_operational_candidates"]`) ;
  - **Arbitrages / destinations de remplacement (`PROVISIONAL_FALLBACK`) :**
    - `MA-01-573-0101` (**Fnideq**) et `MA-01-573-0109` (**Belyounech**) $\rightarrow$ **CHP Mohamed 6 (M'Diq)** (`way/293247182`) via N16 ;
    - `MA-01-227-0305` (**Anjra**) $\rightarrow$ **CHR Sania R'mel (Tétouan)** (`way/484204214`, alternatif de comparaison : CHU Tanger `way/871505068`) ;
    - `MA-01-051-0105` (**Imzouren**) $\rightarrow$ normalisation toponymique vers `HPr Imzouren` (`10920276384`) ;
    - **Normalisation documentaire (`DOC_NORMALIZATION_MAP`, L47–69) :** 18 communes rattachées à `CHP Abou Kacem Zahraoui (Ouezzane)` + Imzouren (19 communes au total).
  - **Partition v2 des routes corrigées :** **50 communes recalculées** sur la whitelist qualifiée et **96 communes préservées** à l'identique depuis v1 (`16` noms canoniques d'hôpitaux / `18` `hospital_osm_id` distincts au final dans le CSV v2).
  - Pour chaque commune admissible, sélection parmi les `K = 5` candidats les plus proches à vol d'oiseau (`haversine`) de la route ORS valide (`RAYONS = (None, 5000, 20000)` m) minimisant `temps_min`.
- **Classes de trajet actuelles (`classe_trajet`, [score.py#L117-L133](file:///c:/Users/dell/tta-health-access-risk/src/tta_risk/scoring/score.py#L117-L133)) :**
  $$\text{classe\_trajet} = \begin{cases} 1 & \text{si } \text{temps\_min} < 15.0\text{ min} \\ 2 & \text{si } 15.0 \le \text{temps\_min} \le 45.0\text{ min} \\ 3 & \text{si } \text{temps\_min} > 45.0\text{ min} \end{cases}$$
- **Statistiques observées sur les 146 communes (CSV v2, `0` NULL) :**
  - **Minimum :** **`1.0` min** (`MA-01-151-0101`, **Chefchaouen** $\rightarrow$ `Hopital Mohamed V`, `0.47 km`) ;
  - **Quartiles / moyenne :** `Q25 = 23.95 min`, `médiane = 38.45 min`, `moyenne = 43.52 min`, `Q75 = 61.60 min` ;
  - **Maximum :** **`120.2` min** (`MA-01-151-0323`, **Tamorot** $\rightarrow$ `مستشفى حمان الفطواكي ايت عزة`, `88.23 km`) ;
  - **Répartition par classe :** classe 1 (`< 15 min`) = **`18` communes (`12,3 %`)** ; classe 2 (`15–45 min`) = **`66` communes (`45,2 %`)** ; classe 3 (`> 45 min`) = **`62` communes (`42,5 %`)**.
- **Vérification explicite de la formule $A = (\text{temps\_min} - 1) / (120.2 - 1)$ :**
  - Après recherche exhaustive dans `src/`, `scripts/`, `app/`, `sql/`, `airflow/dags/`, `config/` et `tests/`, **`A = (temps_min - 1)/(120.2 - 1)` n'existe nulle part dans le code**. La valeur `120.2` n'apparaît que comme fixture de test unitaire de Tamorot dans [tests/test_daily_score.py](file:///c:/Users/dell/tta-health-access-risk/tests/test_daily_score.py) et [tests/test_run_risk_daily_unit.py](file:///c:/Users/dell/tta-health-access-risk/tests/test_run_risk_daily_unit.py).
  - Il s'agit donc **confirmément d'une proposition méthodologique nouvelle**, formulée uniquement dans [ETUDE_METHODOLOGIQUE_SCORE_GLOBAL.md#L17-L19](file:///c:/Users/dell/tta-health-access-risk/docs/scoring/ETUDE_METHODOLOGIQUE_SCORE_GLOBAL.md#L17-L19).

### 3.4 Seuils et justification
- **Seuils `15` et `45` minutes :** définis dans [config/scoring_config.yaml](file:///c:/Users/dell/tta-health-access-risk/config/scoring_config.yaml) et `score.py`.
- **Statut de justification :** décision **explicitement provisoire** (`D-015`, [decisions.md#L154-L170](file:///c:/Users/dell/tta-health-access-risk/docs/decisions.md#L154-L170)) : conservés pour scinder la région en trois groupes lisibles, tout en notant qu'aucune norme clinique officielle (urgence obstétricale, AVC, traumatologie) ne les justifie dans le dépôt et que l'analyse de sensibilité ([scripts/sensibilite_bornes.py](file:///c:/Users/dell/tta-health-access-risk/scripts/sensibilite_bornes.py)) montre que **`91` communes sur `146` changent de classe** selon le jeu de bornes retenu (`10/30`, `15/45`, `15/60`, `20/60`, `30/60`, terciles).

### 3.5 Références scientifiques / institutionnelles disponibles dans le dépôt
- **Présentes :** liste officielle MSPS (`essp-2025.xlsx`) pour la qualification de la whitelist hospitalière, et données routières OpenStreetMap / OpenRouteService (HeiGIT).
- **Absentes :** aucune référence **OMS** (ex. seuils de 30 min / 2 h pour les soins obstétricaux d'urgence ou chirurgie) ou norme MSPS de temps d'accès n'est citée dans le dépôt pour justifier `15 / 45 min`.

### 3.6 Limites méthodologiques
1. **Temps routiers « nominaux » sans trafic, météo ni dégradation :** ORS calcule un temps théorique par beau temps, sans congestion urbaine, ni piste inondée ou glissement de terrain ([anomalies_referentiel.md#L43](file:///c:/Users/dell/tta-health-access-risk/docs/anomalies_referentiel.md#L43)).
2. **Couverture hospitalière incomplète :** seuls `16` des `24` hôpitaux MSPS ont été géolocalisés via OSM ; `8` hôpitaux officiels manquent et aucun dispensaire/ESSP rural (`health_post`, 299 établissements MSPS) n'est inclus ([anomalies_referentiel.md#L35-L37](file:///c:/Users/dell/tta-health-access-risk/docs/anomalies_referentiel.md#L35-L37), [methodology.md#L91](file:///c:/Users/dell/tta-health-access-risk/docs/methodology.md#L91)).
3. **Point de départ communal unique (`start_lat/lon`) :** ne reflète pas la dispersion intra-communale des douars en zones montagneuses étendues.
4. **Hétérogénéité de capacité hospitalière ignorée :** tous les hôpitaux retenus (CHU, CHR, CHP, HPr, candidat local) sont traités comme équivalents sans niveau de plateau technique ([anomalies_referentiel.md#L37](file:///c:/Users/dell/tta-health-access-risk/docs/anomalies_referentiel.md#L37)).
5. **Sensibilité de la normalisation continue $A_{\text{lin}}$ proposée :** la borne `120.2 min` dépend du maximum observé sur le réseau ORS v2 ; tout futur recalibrage des destinations hospitalières modifierait $t_{\max}$ si la borne n'est pas figée ou bornée.

### 3.7 Disponibilité sur les 146 communes
- **CSV (`data/processed/v2/travel_time_TTA_2024.csv` et `data/processed/travel_time_TTA_2024.csv`) :** **`146/146`** communes, `0` NULL, `146` `ORS_DRIVING_CAR`.
- **PostgreSQL (`tta_risk` et `tta_risk_test`) :** `classe_trajet` (dérivée de ce CSV dans `run_risk_daily.py`) est renseignée sur les `438` lignes (`146 × 3`) de `weather.risk_daily`. `temps_min` continu n'est pas stocké dans `weather.risk_daily` ; il provient directement du CSV lors du scoring ou du chargement applicatif.

### 3.8 Éléments confirmés vs non vérifiés
- **Confirmés :** identité exacte entre le CSV racine et le CSV `v2`, statistiques (`1.0` à `120.2 min`, `18/66/62` classes), 100 % `ORS_DRIVING_CAR`, arbitrages whitelist documentés, absence totale de `A = (temps_min - 1)/(120.2 - 1)` dans le code.
- **Non vérifiés / en attente :** géocodage des 8 hôpitaux MSPS manquants, statut définitif des 3 fallbacks provisoires (Fnideq, Belyounech, Anjra) et du candidat Bni Saïd, validation clinique de bornes ou de la normalisation continue $A_{\text{lin}}$.

---

## 4. Population (`population_2024`)

### 4.1 Source des données
- **Source officielle :** **Haut-Commissariat au Plan (HCP)** — **Recensement Général de la Population et de l'Habitat (RGPH) 2024**, population légale des collectivités territoriales ([build_demographics.py#L5-L7](file:///c:/Users/dell/tta-health-access-risk/src/tta_risk/reference/build_demographics.py#L5-L7)).
- **Fichier brut :** `data/raw_downloads/population_legale_rgph2024_TTA.csv`.
- **Fichier consolidé consommé :** [data/processed/communes_TTA_2024.csv](file:///c:/Users/dell/tta-health-access-risk/data/processed/communes_TTA_2024.csv) (`146` lignes × `25` colonnes).

### 4.2 Fichiers et fonctions exécutés
- **Construction du référentiel :** [build_demographics.py](file:///c:/Users/dell/tta-health-access-risk/src/tta_risk/reference/build_demographics.py) (et [build_referentiel.py](file:///c:/Users/dell/tta-health-access-risk/src/tta_risk/reference/build_referentiel.py)) :
  - Jointure stricte sur **`commune_code`** (format texte `MA-01-PPP-CCSS`, préservant les zéros initiaux) ;
  - Exclusion de Ceuta (`MA-01-573-0100`, hors périmètre) et **agrégation des 4 arrondissements de Tanger** sous le code communal unique HCP `MA-01-511-0100` (`D-007`) ;
  - Contrôle bloquant d'égalité avec le total officiel régional HCP (`4 030 222` habitants, L16, L32, L153–155).
- **Utilisation dans le scoring :** `personnes_exposees(population, niveau_couleur)` dans [score.py#L173-L177](file:///c:/Users/dell/tta-health-access-risk/src/tta_risk/scoring/score.py#L173-L177) (appelée dans `scorer_commune()` L204 et `scorer_commune_strict()` L267).

### 4.3 Formule exacte et rôle dans le score
- **Couverture observée (`communes_TTA_2024.csv`) :** `146/146` communes, **`0` NULL**, somme = **`4 030 222`** habitants (`min = 2 099`, `max = 1 275 428` pour Tanger, qui pèse `31,65 %` du total régional).
- **Formule dans le code (`score.py#L173-L177`) :**
  $$\text{personnes\_exposees} = \begin{cases} \text{int}(\text{population\_2024}) & \text{si } \text{niveau} == \text{"rouge"} \text{ et } \text{population\_2024} \text{ valide} \\ 0 & \text{sinon} \end{cases}$$
- **Rôle vis-à-vis du score :** `population_2024` **n'entre jamais** dans la formule du score communal (`score = danger * classe_trajet`). Elle constitue un axe séparé d'exposition démographique (comme l'illustre la règle : *« axe séparé, jamais multiplié »*, [score.py#L12](file:///c:/Users/dell/tta-health-access-risk/src/tta_risk/scoring/score.py#L12) et L174).

### 4.4 Seuils et justification
- Aucun seuil démographique n'est appliqué à la population elle-même ; le déclenchement de `personnes_exposees > 0` dépend uniquement du seuil visuel de la couleur `'rouge'` (`score in {6, 9}` dans `DEFAUTS`, [score.py#L29](file:///c:/Users/dell/tta-health-access-risk/src/tta_risk/scoring/score.py#L29)).
- Comme démontré dans [ETUDE_METHODOLOGIQUE_SCORE_GLOBAL.md#L24](file:///c:/Users/dell/tta-health-access-risk/docs/scoring/ETUDE_METHODOLOGIQUE_SCORE_GLOBAL.md#L24), l'intégration directe de `population_2024` dans un score de vulnérabilité communale biaiserait le score vers Tanger (`31,65 %` de la population) au détriment des communes rurales enclavées (corrélation négative $\rho = -0,2524$ entre population et temps de trajet).

### 4.5 Références scientifiques / institutionnelles disponibles dans le dépôt
- **Présentes :** **HCP — RGPH 2024** (population légale officielle, total régional `4 030 222` et `1 048 860` ménages vérifiés dans `build_demographics.py#L32-L33`).
- **Absentes :** aucune donnée de vulnérabilité démographique actualisée 2024 par âge/pathologie (`part_60plus_2014_pct` date du RGPH 2014 ; la structure par âge/grossesse/morbidité 2024 n'est pas disponible dans le référentiel — [anomalies_referentiel.md#L20](file:///c:/Users/dell/tta-health-access-risk/docs/anomalies_referentiel.md#L20), [rapport_qualite_meteo.md#L105](file:///c:/Users/dell/tta-health-access-risk/docs/rapport_qualite_meteo.md#L105)).

### 4.6 Limites méthodologiques
1. **Population légale ≠ population présente :** les variations saisonnières (tourisme estival sur le littoral Tanger-M'Diq-Martil, retours estivaux) ne sont pas modélisées ([anomalies_referentiel.md#L19](file:///c:/Users/dell/tta-health-access-risk/docs/anomalies_referentiel.md#L19)).
2. **Absence de pondération de vulnérabilité sanitaire :** tous les habitants comptent de façon uniforme sans pondération par l'âge, la grossesse ou les pathologies chroniques.
3. **Statut de licence HCP :** réutilisation publique / redistribution à confirmer (`D-010`, [anomalies_referentiel.md#L57](file:///c:/Users/dell/tta-health-access-risk/docs/anomalies_referentiel.md#L57)).

### 4.7 Disponibilité sur les 146 communes
- **CSV (`data/processed/communes_TTA_2024.csv`) :** `146/146` communes (`0` NULL, jointure exacte par `commune_code`).
- **PostgreSQL (`tta_risk` / `tta_risk_test`) :** la table `weather.risk_daily` ne stocke pas `population_2024` ni `personnes_exposees` ; la jointure se fait côté Python/application avec `communes_TTA_2024.csv` via `commune_code`.

### 4.8 Éléments confirmés vs non vérifiés
- **Confirmés :** source officielle RGPH 2024, couverture `146/146` (`0` NULL), somme exacte `4 030 222`, séparation stricte entre score communal et indicateur d'exposition `personnes_exposees`.
- **Non vérifiés / en attente :** intégration éventuelle de `personnes_exposees` avec les futurs seuils de couleur d'un score `0–100` (décision Hakima/équipe) ; clarification de licence HCP pour publication externe.

---

## 5. Préparation du futur score global — Vérification des 4 formules candidates

Une recherche systématique dans tout le code exécutable (`src/`, `scripts/`, `app/`, `sql/`, `airflow/dags/`, `config/`, `tests/`) confirme **formellement** l'état suivant :

| Formule étudiée | Présence dans le code exécutable (`src/`, `scripts/`, `app/`, `sql/`) | Ce que fait réellement le code actuel | Statut |
|---|---|---|---|
| $R = \text{rain\_danger\_score} / 3$ | **0 occurrence** | Utilise les entiers bruts `0..3` (`rain_danger_score` et `rain_level`). | **Proposition nouvelle non implémentée** (issue de [ETUDE_METHODOLOGIQUE_SCORE_GLOBAL.md#L14](file:///c:/Users/dell/tta-health-access-risk/docs/scoring/ETUDE_METHODOLOGIQUE_SCORE_GLOBAL.md#L14)) |
| $H = \text{heat\_danger\_score} / 3$ | **0 occurrence** | Utilise les entiers bruts `0..3` (`heat_danger_score` et `heat_level`). | **Proposition nouvelle non implémentée** (issue de [ETUDE_METHODOLOGIQUE_SCORE_GLOBAL.md#L14](file:///c:/Users/dell/tta-health-access-risk/docs/scoring/ETUDE_METHODOLOGIQUE_SCORE_GLOBAL.md#L14)) |
| $M = 1 - (1 - R)(1 - H)$ | **0 occurrence** | Utilise uniquement le maximum discret `danger = max(rain_level, heat_level)` dans `danger.py` et `score.py`. | **Proposition nouvelle non implémentée** (issue de [ETUDE_METHODOLOGIQUE_SCORE_GLOBAL.md#L15](file:///c:/Users/dell/tta-health-access-risk/docs/scoring/ETUDE_METHODOLOGIQUE_SCORE_GLOBAL.md#L15)) |
| $A = \dfrac{\text{temps\_min} - 1}{120.2 - 1}$ | **0 occurrence** | Utilise la classe discrète `classe_trajet ∈ {1, 2, 3}` (`15 / 45 min`). `120.2` n'apparaît que comme fixture Tamorot dans 2 fichiers de tests unitaires. | **Proposition nouvelle non implémentée** (issue de [ETUDE_METHODOLOGIQUE_SCORE_GLOBAL.md#L18](file:///c:/Users/dell/tta-health-access-risk/docs/scoring/ETUDE_METHODOLOGIQUE_SCORE_GLOBAL.md#L18)) |

> [!IMPORTANT]
> Les fichiers [src/tta_risk/scoring/score.py](file:///c:/Users/dell/tta-health-access-risk/src/tta_risk/scoring/score.py) et [src/tta_risk/scoring/daily.py](file:///c:/Users/dell/tta-health-access-risk/src/tta_risk/scoring/daily.py) exécutent toujours exclusivement l'ancien modèle discret d'Hakima : `score = danger × classe_trajet ∈ {0, 1, 2, 3, 4, 6, 9}`, avec maintien de `data_status != 'DATA_AVAILABLE'` $\Rightarrow$ `score = NULL`.

---

## 6. Conclusion : ce qui est prêt vs ce qui reste à valider

### Ce qui est techniquement prêt et vérifié
1. **Les 4 briques élémentaires sont propres, sans imputation silencieuse par zéro :**
   - `rain_danger_score` et `heat_danger_score` sont indépendants, rigoureux sur les `NULL`, dates manquantes et doublons, et vérifiés par les tests unitaires (`170` tests passés) et les 6 validations PostgreSQL sur la base isolée `tta_risk_test` ;
   - `temps_min` ORS v2 (`[1.0, 120.2]` min) et `population_2024` HCP (`4 030 222` hab.) couvrent `146/146` communes sans aucune valeur manquante dans les CSV de référence.
2. **Le contrat de compatibilité est intact :** tant que le futur score global n'est pas arbitré, aucune colonne ni règle historique d'Hakima n'a été cassée.

### Ce qui reste à valider avant mise en production du futur score global
1. **Déploiement SQL et recalcul sur la base de production (`tta_risk`) — blocage opérationnel actuel :**
   - Appliquer [sql/migrate_weather_metrics.sql](file:///c:/Users/dell/tta-health-access-risk/sql/migrate_weather_metrics.sql) sur `tta_risk` (avec autorisation explicite) ;
   - Réexécuter `scripts/build_thresholds.py` sur `tta_risk` pour peupler `rain_3d_p65/80/90` et `ann_heat_p80/90/95` ;
   - Exécuter le pipeline quotidien (`forecast_loader` + `run_risk_daily.py`) afin que `rain_danger_score` et `heat_danger_score` soient disponibles dans `weather.risk_daily` en production ;
   - Vérifier/recharger éventuellement les données historiques Open-Meteo pour les communes affectées par l'ancien usage de `centroid_lat/lon` (notamment Gueznaia).
2. **Arbitrages méthodologiques et scientifiques (à valider avec Hakima et l'équipe) :**
   - Choisir la formule d'agrégation météo $M$ ($1 - (1-R)(1-H)$ vs $\max(R, H)$) et la règle de gestion lorsque l'un des deux aléas (`rain_status` ou `heat_status`) est indisponible ;
   - Choisir entre accessibilité continue ($A_{\text{lin}}$ avec bornes figées `[1.0, 120.2]`) et classes discrètes (`15/45 min`), ainsi que le modèle global ($S_2(\alpha)$ vs autre) et ses seuils de couleur ;
   - Documenter explicitement dans le rapport final l'absence de seuils cliniques/OMS/WMO externes (seuils statistiques locaux P65/P80/P90 et P80/P90/P95) et les limites connues (maille ERA5, absence de `tmin`/humidité, absence des 8 hôpitaux MSPS non géolocalisés et des dispensaires ruraux).
