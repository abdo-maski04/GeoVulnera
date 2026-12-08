# Rapport de qualité des données météorologiques

**Projet :** TTA Health Access Risk — accès aux soins en région Tanger-Tétouan-Al Hoceima
**Auteur :** membre A · **Date :** 28 novembre 2026 · **Statut :** PROVISIONAL
**Périmètre :** tables `weather.weather_daily` (historique) et `weather.thresholds` (seuils dérivés)
**Objet :** répondre au livrable « rapport de qualité des données météorologiques » (vérification
de la période, de la couverture, des doublons, des valeurs manquantes, des plages, des unités et de la source).

---

## 1. Source et méthode d'acquisition

| Élément | Valeur |
|---|---|
| Fournisseur | Open-Meteo, **Historical Weather API** (`https://archive-api.open-meteo.com/v1/archive`) |
| Données d'origine | réanalyses **ERA5** et **ERA5-Land** (programme Copernicus / ECMWF) |
| Résolution spatiale | maille de **0,25° (~25 km)** pour ERA5, **0,1° (~11 km)** pour ERA5-Land ; modèle `best_match` = mélange des deux |
| Variables demandées | `precipitation_sum` (**mm par jour**) et `temperature_2m_max` (**°C**) |
| Période demandée | `2016-01-01` → `2025-12-31`, soit **3 653 jours** par commune |
| Fuseau horaire | `Africa/Casablanca` |
| Clé API | **aucune** — accès libre et gratuit |
| Localisation interrogée | **Phase 1 (corrigée en code)** : `start_lat`, `start_lon` (point représentatif intérieur, cohérent avec ORS et `D-002`) pour l'historique et les prévisions *(remarque : le chargement initial du 27/11 avait utilisé `centroid_lat`, `centroid_lon`, dont le centroïde de Gueznaia sortait du polygone vers Hjar Ennhal à 5,03 km ; vérification/rechargement en base à effectuer)* |
| Téléchargement initial | le 27 novembre 2026, par le module `src/tta_risk/weather/load_history.py` |
| Prévisions quotidiennes | Open-Meteo Forecast (`https://api.open-meteo.com/v1/forecast`), horizon **3 jours** (`FORECAST_DAYS = 3`, `438` lignes attendues pour `146 × 3`) |
| Volume historique attendu | **146 communes × 3 653 jours = 533 338 lignes** (10 ans dont 3 bissextiles : 2016, 2020, 2024) |
| Stockage | PostgreSQL, conteneur `postgres_tta_risk`, base `tta_risk`, tables `weather.weather_daily`, `weather.thresholds`, `weather.forecast_daily` |

**Reproductibilité.** L'acquisition se rejoue avec une seule commande (environ 2 h, quota Open-Meteo oblige) :

```bat
python -m src.tta_risk.weather.load_history
```

---

## 2. Les sept contrôles effectués

| # | Contrôle | Résultat | Verdict |
|---|---|---|---|
| 1 | Période couverte et volume | 146 communes · 533 338 lignes · du **2016-01-01** au **2025-12-31** | ✅ conforme |
| 2 | Communes incomplètes (moins de 3 653 jours) | **0** | ✅ conforme |
| 3 | Doublons (même commune, même date) | **0** | ✅ conforme |
| 4 | Valeurs manquantes | pluie : **0** · température : **0** | ✅ conforme |
| 5 | Plages physiques | pluie **0 → 139,3 mm/jour** · tmax **−1,0 → 48,9 °C** | ✅ plausible |
| 6 | Seuils non calculables | pluie : **270 mois** · chaleur : **0 mois** | ⚠️ limite à documenter |
| 7 | Répartition des mois sans seuil de pluie | **juin : 5 · juillet : 141 · août : 124** | ⚠️ concentrés en été |

Les requêtes SQL utilisées sont données en annexe (§ 7).

---

## 3. Constats détaillés

### 3.1 Couverture : parfaite
146 × 3 653 = **533 338** lignes attendues, 533 338 obtenues. **Aucune commune ne présente de trou**,
et les bornes de la période sont exactes. Aucun doublon : la clé primaire `(commune_code, date)` joue
son rôle. Ce niveau de complétude est inhabituel et vient du fait que chaque commune a été téléchargée
en un seul appel couvrant les dix ans.

### 3.2 Valeurs manquantes : aucune
Les deux variables sont renseignées sur **100 %** des lignes. C'est le point qui n'était **pas contrôlé
par le pipeline** (voir § 5) : le résultat est bon, mais il aurait pu ne pas l'être sans que personne
ne s'en aperçoive.

### 3.3 Plages physiques : plausibles
- **Pluie** : de 0 à **139,3 mm/jour**. Un cumul journalier de 139 mm correspond à un épisode de pluie
  intense, cohérent avec le climat rifain.
- **Température maximale** : de **−1,0 °C** (nuit d'hiver en montagne, Chefchaouen) à **48,9 °C**
  (vague de chaleur). Ces deux extrêmes sont physiquement admissibles mais méritent d'être nommés :
  une valeur de 48,9 °C est rare sous ce climat et peut provenir de la réanalyse plutôt que d'une
  mesure de station.

### 3.4 Les 270 mois sans seuil de pluie
Le calcul des seuils de pluie n'est fait que sur les **jours pluvieux** (≥ 1 mm) et seulement si le
mois compte **au moins 20 jours de pluie sur dix ans** (garde-fou `MIN_RAIN_DAYS = 20` dans
`src/tta_risk/weather/thresholds.py`). Dans **270 des 1 752 couples commune-mois (15,4 %)**, cette
condition n'est pas remplie :

| Mois | Communes sans seuil de pluie | Part des 146 |
|---|---|---|
| Juin | 5 | 3 % |
| Juillet | **141** | 97 % |
| Août | **124** | 85 % |
| Total | **270** | — |

**Conséquence assumée.** En l'absence de seuil, le niveau de danger pluie est fixé à **0** par
construction. Autrement dit : **en juillet et en août, l'indicateur repose uniquement sur la chaleur**
pour la quasi-totalité des communes. Ce n'est pas une erreur — moins de 20 jours de pluie en dix ans
signifie que la pluie n'a jamais été un facteur de risque mesurable — mais c'est une propriété de
l'indicateur qui doit être écrite noir sur blanc, faute de quoi un lecteur conclura à tort que « la
pluie n'a pas d'effet en été » au lieu de « la pluie n'est pas mesurable en été ».

**Point rassurant** : aucun mois d'automne ou d'hiver n'est concerné. La saison où la pluie compte
vraiment (novembre à mars) dispose de seuils complets pour les 146 communes.

---

## 4. Limites de la source (à écrire dans le rapport final)

| Limite | Effet sur l'indicateur |
|---|---|
| **Réanalyse, pas mesure de station** | la valeur d'une commune est celle de la **maille** qui la contient (11 à 25 km). En montagne (Chefchaouen, Al Hoceima), la pluie réelle d'un village peut différer sensiblement de la valeur utilisée. |
| **Pluie journalière uniquement** | aucune information sur l'intensité horaire, alors que c'est l'intensité qui provoque les crues et coupe les routes. |
| **Chaleur = `tmax` seule** | l'humidité et la température nocturne, déterminantes pour le risque sanitaire, ne sont pas prises en compte : un 38 °C sec et un 38 °C humide sont traités à l'identique. |
| **Pas de pondération par la vulnérabilité** | l'indicateur compte des habitants, pas des personnes fragiles (âge, grossesse, pathologie). |
| **Antériorité du téléchargement** | les données ont été figées le 27/11/2026. Open-Meteo révise ses réanalyses : un nouveau téléchargement peut produire des seuils légèrement différents. |

---

## 5. État des contrôles dans le pipeline (mises à jour Phase 1 et points restants)

Les constats ci-dessous distinguent ce qui a été corrigé dans le code en **Phase 1** et ce qui reste à valider sur PostgreSQL ou par décision scientifique :

| # | Constat | État après Phase 1 | Risque / Suite |
|---|---|---|---|
| 1 | **Coordonnées Open-Meteo (`centroid` vs `start`)** | **Corrigé en code** (`coordinates.py`, `load_history.py`, `forecast_loader.py`) : bascule vers `start_lat`/`start_lon` + `dtype=str` | Auditer/recharger les communes à fort écart (`Gueznaia`, `Lamjaara`, `Bni Gmil`, `Tamorot`) une fois PostgreSQL démarré |
| 2 | **Régression `MIN_RAIN_DAYS = 20` (commit `fe4906a`)** | **Corrigé en code** (`thresholds.py`) : restauration de `MIN_RAIN_DAYS = 20` + ajout de `MIN_HEAT_DAYS = 20` | Exécuter `build_thresholds` et `test_thresholds.py` sur la base PostgreSQL ; soumettre un éventuel repli estival à Hakima |
| 3 | **Contrôle des valeurs `NULL`, NaN et plages physiques** | **Corrigé en code** (`_http.py`, `history_client.py`, `forecast_client.py`, `database.py`, `thresholds.py`) | Conversion `NaN -> None`, rejet API sur séries incomplètes/aberrantes ; aucune imputation silencieuse par 0 |
| 4 | **`already_loaded()` sur le seul `count(*) = 3653`** | **Corrigé en code** (`inspect_history_coverage()` dans `load_history.py`) | Vérifie bornes `2016-01-01..2025-12-31`, `COUNT(DISTINCT date) = 3653`, 0 `NULL`/`NaN` et plages valides (`complete` / `incomplete` / `missing`) |
| 5 | **Gestion HTTP 429/5xx des prévisions** | **Corrigé en code** (`_http.py`, `forecast_client.py`, `forecast_loader.py`) | Distinction `RateLimitError` quota vs pause minute, validation stricte des 3 jours consécutifs |
| 6 | **Limites climatiques & spatiales (littoral, Rif, réanalyse vs NWP)** | **Documenté** (§ 4 et `methodology.md`) | Soumettre à Hakima (Phase 2) : gestion explicite `DATA_UNAVAILABLE` vs `danger = 0` quand un seuil pluie est `NULL` |
| 7 | **Commandes scripts** | Utiliser `python -m scripts.build_thresholds` / `python -m scripts.run_risk_daily` | À harmoniser dans les supports de démo |

---

## 6. Verdict

> **Données conformes, limites documentées.**
>
> Les 533 338 lignes couvrent exactement la période et les 146 communes demandées, sans doublon ni
> valeur manquante, avec des plages physiquement plausibles. Le seul écart au cahier des charges est
> **la non-mesurabilité de la pluie en été** (270 couples commune-mois, 15,4 %), qui découle d'une
> règle explicite et non d'un défaut de données.
>
> En revanche, **le pipeline ne contrôle ni les valeurs nulles, ni les plages, ni les jours manquants
> pour la chaleur** : la qualité constatée aujourd'hui doit donc être vérifiée par des tests
> automatiques, pas supposée. Ces points relèvent du module d'ingestion (propriété B).

**Statut PROVISIONAL.** Ce rapport porte sur la méthode météo telle qu'elle est livrée dans `main`
au 28/11/2026. La méthode étant en cours de révision par le membre B (couverture, valeurs manquantes,
combinaison pluie/chaleur), les constats 1 à 4 du § 5 devront être revérifiés après sa correction.

---

## 7. Annexe — les requêtes de contrôle

```sql
-- 1. Période et volume
SELECT count(DISTINCT commune_code) AS communes, count(*) AS lignes,
       min(date) AS debut, max(date) AS fin
FROM weather.weather_daily;

-- 2. Communes incomplètes (moins de 3653 jours)
SELECT count(*) AS communes_incompletes
FROM (SELECT commune_code FROM weather.weather_daily
      GROUP BY 1 HAVING count(*) <> 3653) t;

-- 3. Doublons
SELECT count(*) AS doublons
FROM (SELECT commune_code, date FROM weather.weather_daily
      GROUP BY 1, 2 HAVING count(*) > 1) t;

-- 4. Valeurs manquantes
SELECT count(*) FILTER (WHERE precipitation_sum IS NULL)  AS pluie_nulle,
       count(*) FILTER (WHERE temperature_2m_max IS NULL) AS tmax_nulle
FROM weather.weather_daily;

-- 5. Plages physiques
SELECT min(precipitation_sum) AS pluie_min, max(precipitation_sum) AS pluie_max,
       min(temperature_2m_max) AS tmax_min, max(temperature_2m_max) AS tmax_max
FROM weather.weather_daily;

-- 6. Seuils non calculables
SELECT count(*) FILTER (WHERE rain_p90 IS NULL) AS mois_sans_seuil_pluie,
       count(*) FILTER (WHERE heat_p90 IS NULL) AS mois_sans_seuil_chaleur
FROM weather.thresholds;

-- 7. Répartition par mois des seuils de pluie manquants
SELECT month, count(*) AS mois_sans_seuil_pluie
FROM weather.thresholds WHERE rain_p90 IS NULL
GROUP BY 1 ORDER BY 1;
```
