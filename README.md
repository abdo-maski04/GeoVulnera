# TTA Health Access Risk

### A data-driven approach to understanding and anticipating healthcare accessibility risks

**Data-Territoires 2026 Datathon**  
Faculty of Sciences and Technologies of Tangier  
Abdelmalek Essaâdi University · Morocco

[![Python](https://img.shields.io/badge/Python-3.11%2B-blue)](https://www.python.org/)
[![PostgreSQL](https://img.shields.io/badge/Database-PostgreSQL-336791)](https://www.postgresql.org/)
[![Apache Airflow](https://img.shields.io/badge/Orchestration-Apache%20Airflow-017CEE)](https://airflow.apache.org/)
[![Docker](https://img.shields.io/badge/Infrastructure-Docker-2496ED)](https://www.docker.com/)
[![Streamlit](https://img.shields.io/badge/Application-Streamlit-FF4B4B)](https://streamlit.io/)
[![Tests](https://img.shields.io/badge/Testing-Pytest%20%7C%20Ruff-success)](https://pytest.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

---

## Overview

**Where could weather conditions make healthcare less accessible, and which municipalities should receive greater attention?**

TTA Health Access Risk is a geospatial data engineering and territorial decision-support project developed for the **Data-Territoires 2026 Datathon**, organized by Morocco's High Commission for Planning (HCP).

The project focuses on the **Tanger-Tétouan-Al Hoceima (TTA)** region in Northern Morocco. It combines demographic information, healthcare facility locations, geographical accessibility indicators, historical weather observations and short-term meteorological forecasts to assess potential healthcare accessibility risks.

Rather than relying exclusively on static distance or travel-time indicators, the project introduces a dynamic weather dimension into territorial vulnerability analysis.

Its objective is to transform heterogeneous datasets into structured, explainable and regularly updated indicators that can help identify municipalities requiring particular attention.

### Project at a glance

| Indicator | Coverage |
|---|---:|
| Administrative municipalities | **146** |
| Provinces and prefectures | **8** |
| Historical weather period | **10 years** |
| Forecast horizon | **3 days** |
| Daily processing | **Scheduled at 06:00** |
| Geographic scope | **Tanger-Tétouan-Al Hoceima** |

> **Project status:** Functional MVP undergoing final end-to-end, data-quality and scientific validation. The results are experimental decision-support indicators, not official risk alerts.

---

## 01. The Problem

Healthcare accessibility is not determined by the geographical distance to a hospital alone.

In rural and mountainous territories, travel conditions can be affected by several interacting factors:

- Distance and normal road travel time to healthcare facilities.
- Geographic isolation and the distribution of healthcare infrastructure.
- Heavy precipitation and potentially adverse weather conditions.
- Exposure of local populations to these combined constraints.

Conventional accessibility indicators often describe relatively stable geographical conditions. However, they do not necessarily reflect the additional difficulties that may arise from changing weather conditions.

### Our research question

> Which municipalities in the TTA region may experience increased healthcare accessibility difficulties over the coming days, and what geographical and meteorological factors contribute to their vulnerability?

### Project objectives

1. Build a consistent territorial and demographic reference dataset.
2. Assess hospital accessibility across the 146 municipalities.
3. Analyze historical weather conditions and derive local thresholds.
4. Evaluate rainfall and heat hazards using meteorological forecasts.
5. Combine weather hazards and geographical accessibility into an interpretable risk score.
6. Estimate risk-weighted population exposure as a complementary indicator.
7. Automate daily data ingestion, validation and risk computation.
8. Present the results through interactive maps and territorial analytics.

---

## 02. Datathon Context

**Data-Territoires 2026 — Innovating through data for territorial development**

The project addresses complementary territorial development themes:

| Datathon theme | Project contribution |
|---|---|
| Access to Healthcare Services | Analysis of hospital accessibility and travel times |
| Rural Accessibility and Isolation | Identification of geographically constrained municipalities |
| Natural Resources and Climate Risks | Integration of historical weather data and forecasts |

### Potential beneficiaries

- Regional and local healthcare authorities.
- Territorial planning institutions.
- Civil protection services.
- Public decision-makers.
- Researchers and geospatial analysts.

The application is designed as a decision-support tool that helps users explore territorial indicators, understand risk contributors and identify priority municipalities.

---

## 03. Data Sources and Data Foundation

The project integrates several complementary data sources.

| Source | Data used | Purpose |
|---|---|---|
| [High Commission for Planning (HCP)](https://www.hcp.ma/) | Population and demographic statistics | Population analysis |
| GeoVulnera | Municipal reference datasets | Territorial identification |
| [OpenStreetMap](https://www.openstreetmap.org/) | Healthcare facilities, roads and geographical information | Geospatial analysis |
| [OpenRouteService](https://openrouteservice.org/) | Travel-time and routing information | Hospital accessibility |
| [Open-Meteo](https://open-meteo.com/) | Historical weather observations and forecasts | Meteorological risk assessment |

### Reference data

The reference data layer provides the geographical and demographic foundation of the application:

- Administrative boundaries and municipality identifiers.
- Municipal demographic information.
- Healthcare facility locations.
- Hospital accessibility and travel-time indicators.
- Historical weather information.
- Locally derived meteorological thresholds.

### Dynamic data

The daily processing layer manages information that changes over time:

- Weather forecast observations.
- Daily precipitation indicators.
- Maximum temperature indicators.
- Rainfall and heat hazard scores.
- Global risk scores.
- Risk-weighted population exposure.

The separation between reference data and dynamic data helps maintain a stable territorial foundation while allowing new weather information and risk results to be processed regularly.

---

## 04. Methodology and Risk Assessment

The methodology combines two independent weather hazard components with geographical accessibility.

Population is analyzed separately to provide additional context about the potential scale of exposure.

### 4.1 Weather hazard assessment

The system evaluates two meteorological dimensions:

**Rainfall hazard**

The rainfall component considers:

- Recent precipitation.
- Forecast precipitation accumulation over the three-day horizon.
- Local historical thresholds.
- Separate rainfall status and hazard indicators.

**Heat hazard**

The heat component evaluates maximum temperature forecasts against locally derived thresholds.

The thresholds account for geographical and seasonal variation by considering monthly and annual historical reference values.

Both components produce an independent hazard score:

\[
R_s, H_s \in \{0,1,2,3\}
\]

Where:

- \(R_s\): rainfall hazard score.
- \(H_s\): heat hazard score.
- 0: no hazard identified by the available thresholds.
- 1–3: increasing hazard intensity.

The system preserves the two components separately to support interpretation and explainability.

### 4.2 Hospital accessibility

Municipalities are characterized using their normal travel time to a reference hospital.

The accessibility classification is:

| Class | Travel time | Interpretation |
|---|---|---|
| 1 | Less than 15 minutes | Relatively accessible |
| 2 | 15–45 minutes | Intermediate accessibility |
| 3 | More than 45 minutes | Limited accessibility |

The continuous travel-time indicator is also retained for the global risk calculation.

These travel times represent normal reference conditions; they do not model real-time road closures or traffic disruptions.

### 4.3 Global Risk Score — V3

The current scoring model combines rainfall, heat and geographical accessibility.

First, the two weather hazard scores are normalized:

\[
R = \frac{R_s}{3}
\qquad
H = \frac{H_s}{3}
\]

The combined meteorological hazard is calculated using:

\[
M = 1-(1-R)(1-H)
\]

This combination allows either rainfall or heat to contribute to the overall meteorological hazard while accounting for situations where both occur together.

Accessibility is normalized using the observed travel-time reference range:

\[
A = \frac{T-1.0}{119.2}
\]

Where \(T\) is the municipality's reference travel time in minutes. The normalized value is constrained to the interval \([0,1]\).

The final score is:

\[
\boxed{S = 100 \times M \times (0.60 + 0.40 \times A)}
\]

Where:

- \(S\): global risk score, between 0 and 100.
- \(M\): combined meteorological hazard.
- \(A\): normalized hospital accessibility constraint.

The model gives meteorological hazard the primary contribution while allowing geographical accessibility to increase the resulting score.

**Important methodological principles**

- Rainfall and heat remain independently measurable.
- Accessibility is incorporated as a continuous indicator.
- Population size does not directly increase the global risk score.
- Missing or unavailable inputs are not automatically replaced with zero.
- The new 0–100 scale is kept separate from legacy scoring scales.

### 4.4 Risk classification

The global score is translated into four interpretable categories:

| Risk level | Score | Interpretation |
|---|---:|---|
| 🟢 Green | 0–<25 | Low estimated risk |
| 🟡 Yellow | 25–<50 | Moderate estimated risk |
| 🟠 Orange | 50–<85 | High estimated risk |
| 🔴 Red | 85–100 | Very high estimated risk |

These categories are operational visualization thresholds for the experimental model. They should not be interpreted as officially calibrated warning levels.

### 4.5 Population exposure

Population is maintained as a complementary indicator rather than being included directly in the risk score.

The application uses a risk-weighted population proxy:

\[
P_{\text{weighted}} = P \times \frac{S}{100}
\]

Where:

- \(P\): municipality population.
- \(S\): global risk score.
- \(P_{\text{weighted}}\): risk-weighted population indicator.

This indicator helps contextualize the potential territorial scale of a risk.

It does **not** represent a verified count of people unable to reach healthcare facilities or people actually affected by a disruption.

### 4.6 Risk explainability and priority identification

The system preserves separate rainfall, heat and accessibility indicators so that a municipality's score can be interpreted through its contributing factors.

The dashboard also provides a priority municipality table.

Priority ordering uses:

1. Valid scores from the active scoring scale.
2. Global score in descending order.
3. Population in descending order when scores are equal.
4. Travel time in descending order as an additional tie-breaker.
5. Municipality identification to maintain consistent results.

This provides a transparent way to explore municipalities with higher estimated risk while retaining the information needed to understand why they appear in the priority list.

For further methodological details, see:

- [Methodology](docs/methodology.md)
- [Technical Decisions](docs/decisions.md)
- [Data Dictionary](docs/data_dictionary.md)

---

## 05. System Architecture

The project is organized into complementary data processing, storage, orchestration and visualization layers.

### Architecture overview

```mermaid
flowchart TD
    subgraph SOURCES["01 — DATA SOURCES"]
        HCP["HCP / GeoVulnera"]
        OSM["OpenStreetMap"]
        ORS["OpenRouteService"]
        METEO["Open-Meteo"]
    end

    subgraph REFERENCE["02 — REFERENCE DATA"]
        GEO["Territorial and Demographic Processing"]
        ACCESS["Hospital Accessibility"]
        HISTORY["Historical Weather Analysis"]
    end

    subgraph STORAGE["03 — DATA STORAGE"]
        REFDB[("Reference Datasets")]
        PG[("PostgreSQL")]
    end

    subgraph PIPELINE["04 — DAILY PROCESSING"]
        AIRFLOW["Apache Airflow"]
        INGEST["Forecast Ingestion"]
        QUALITY["Data Quality Validation"]
        SCORE["Risk Scoring Engine"]
        RESULT["Result Validation"]
    end

    subgraph APP["05 — APPLICATION"]
        STREAMLIT["Streamlit Application"]
        MAP["Interactive Geospatial Maps"]
        ANALYTICS["Territorial Analytics"]
        PRIORITY["Priority Municipalities"]
    end

    HCP --> GEO
    OSM --> ACCESS
    ORS --> ACCESS
    METEO --> HISTORY

    GEO --> REFDB
    ACCESS --> REFDB
    HISTORY --> PG

    AIRFLOW --> INGEST
    METEO --> INGEST
    INGEST --> QUALITY
    QUALITY --> SCORE
    SCORE --> RESULT

    REFDB --> SCORE
    PG --> SCORE
    INGEST --> PG
    RESULT --> PG

    PG --> STREAMLIT
    REFDB --> STREAMLIT

    STREAMLIT --> MAP
    STREAMLIT --> ANALYTICS
    MAP --> PRIORITY
    ANALYTICS --> PRIORITY
```

### Main architectural components

| Component | Responsibility |
|---|---|
| Reference data processing | Prepare territorial, demographic and healthcare datasets |
| Weather processing | Collect and prepare historical weather and forecast data |
| PostgreSQL | Store structured weather, threshold and risk information |
| Apache Airflow | Orchestrate scheduled daily processing |
| Risk scoring engine | Calculate rainfall, heat and global risk indicators |
| Streamlit | Provide interactive maps and analytical interfaces |
| Docker Compose | Support reproducible service deployment |

---

## 06. Data Engineering and Automation

The daily data workflow is orchestrated using **Apache Airflow**.

### Main DAG

`daily_health_access_risk`

```mermaid
flowchart LR
    A["Check Prerequisites"]
    B["Load Weather Forecast"]
    C["Validate Forecast"]
    D["Compute Daily Risk"]
    E["Validate Risk Results"]

    A --> B --> C --> D --> E
```

### Pipeline tasks

| Task | Responsibility |
|---|---|
| `check_prerequisites` | Verify required datasets and database availability |
| `load_weather_forecast` | Retrieve and store forecast information |
| `validate_forecast` | Check forecast completeness and data consistency |
| `compute_daily_risk` | Calculate daily meteorological and global risk indicators |
| `validate_risk_results` | Verify the consistency of computed results |

### Scheduling and reliability

| Parameter | Configuration |
|---|---|
| Orchestration | Apache Airflow |
| DAG | `daily_health_access_risk` |
| Frequency | Daily |
| Scheduled time | 06:00 |
| Time zone | `Africa/Casablanca` |
| Executor | LocalExecutor |
| Retries | 3 for applicable tasks |
| Retry delay | 5 minutes |
| Standard task timeout | 10 minutes
