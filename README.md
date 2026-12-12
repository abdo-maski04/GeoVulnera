# GeoVulnera

### Anticipating Healthcare Accessibility Risks Through Territorial Intelligence

*From territorial data to actionable insights.*

**DATA-TERRITOIRES 2026 DATATHON**

Faculty of Sciences and Technologies of Tangier  
Abdelmalek Essaâdi University · Morocco

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-336791?style=flat-square&logo=postgresql)](https://www.postgresql.org/)
[![Apache Airflow](https://img.shields.io/badge/Apache_Airflow-017CEE?style=flat-square&logo=apacheairflow)](https://airflow.apache.org/)
[![Docker](https://img.shields.io/badge/Docker-2496ED?style=flat-square&logo=docker)](https://www.docker.com/)
[![Streamlit](https://img.shields.io/badge/Streamlit-FF4B4B?style=flat-square&logo=streamlit)](https://streamlit.io/)
[![Pytest](https://img.shields.io/badge/Pytest-0A9EDC?style=flat-square&logo=pytest)](https://pytest.org/)
[![Ruff](https://img.shields.io/badge/Ruff-Quality-success?style=flat-square)](https://docs.astral.sh/ruff/)
[![License](https://img.shields.io/badge/License-MIT-green?style=flat-square)](LICENSE)

---

| Municipalities | Provinces & Prefectures | Weather History | Forecast Horizon |
|:---:|:---:|:---:|:---:|
| **146** | **8** | **10 years** | **72 hours** |

**[Overview](#overview) · [Problem](#01-the-problem) · [Methodology](#04-methodology-and-risk-assessment) · [Architecture](#05-system-architecture) · [Team](#07-team)**

---

## Contents

| Project & Impact | Science & Engineering |
|---|---|
| [Overview](#overview) | [03. Data Sources and Data Foundation](#03-data-sources-and-data-foundation) |
| [01. The Problem](#01-the-problem) | [04. Methodology and Risk Assessment](#04-methodology-and-risk-assessment) |
| [02. Datathon Context](#02-datathon-context) | [05. System Architecture](#05-system-architecture) |
| [07. Team](#07-team) | [06. Data Engineering and Automation](#06-data-engineering-and-automation) |
| [08. Installation and Execution](#08-installation-and-execution) | |

---

## Overview

> **Where could weather conditions make healthcare less accessible, and which municipalities should receive greater attention?**

GeoVulnera (TTA Health Access Risk) is a geospatial data engineering and territorial decision-support project developed for the **Data-Territoires 2026 Datathon**, organized by Morocco's High Commission for Planning (HCP).

The project focuses on the **Tanger-Tétouan-Al Hoceima (TTA)** region in Northern Morocco.

It combines demographic information, healthcare facility locations, geographical accessibility indicators, historical weather observations and short-term meteorological forecasts to assess potential healthcare accessibility risks.

Rather than relying exclusively on static distance or travel-time indicators, GeoVulnera introduces a dynamic weather dimension into territorial vulnerability analysis.

Its objective is to transform heterogeneous datasets into structured, explainable and regularly updated indicators that can help identify municipalities requiring particular attention.

### Project at a glance

| Indicator | Coverage |
|---|---|
| Administrative municipalities | **146** |
| Provinces and prefectures | **8** |
| Historical weather period | **10 years** |
| Forecast horizon | **3 days** |
| Daily processing | **Scheduled at 06:00** |
| Geographic scope | **Tanger-Tétouan-Al Hoceima** |

> **Project status:** Functional MVP undergoing final end-to-end, data-quality and scientific validation.
>
> The results are experimental decision-support indicators, not official risk alerts.

---

## 01. The Problem

Healthcare accessibility is not determined by geographical distance to a hospital alone.

In rural and mountainous territories, travel conditions can be affected by several interacting factors:

- Distance and normal road travel time to healthcare facilities.
- Geographic isolation and the distribution of healthcare infrastructure.
- Heavy precipitation and potentially adverse weather conditions.
- Exposure of local populations to these combined constraints.

Conventional accessibility indicators often describe relatively stable geographical conditions. However, they do not necessarily reflect the additional difficulties that may arise from changing weather conditions.

### Why this matters

Imagine a municipality where reaching the nearest reference hospital already requires a long journey.

When heavy rainfall or extreme heat is forecast, its existing accessibility constraints become particularly relevant.

How can territorial decision-makers identify these municipalities before the anticipated weather conditions occur?

GeoVulnera brings geographical accessibility and meteorological hazards together to help identify where closer attention may be warranted, without claiming to predict actual road closures or patient outcomes.

### Our research question

> Which municipalities in the TTA region may experience increased healthcare accessibility difficulties over the coming days, and what geographical and meteorological factors contribute to their vulnerability?

### Our approach

```mermaid
flowchart LR
    A["Weather Hazards"] --> D["Territorial Risk Assessment"]
    B["Hospital Accessibility"] --> D
    D --> E["Global Risk Score"]
    C["Population Data"] --> F["Risk-weighted Population"]
    E --> F
    E --> G["Priority Identification"]
    F --> G
    G --> H["Decision Support"]

    classDef input fill:#E8EFF8,stroke:#426B9A,color:#18334D;
    classDef engine fill:#E6F4F1,stroke:#147D75,color:#123B39;
    classDef output fill:#E9F5EB,stroke:#438557,color:#214B30;

    class A,B,C input;
    class D,E,F engine;
    class G,H output;
```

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

### Data-Territoires 2026

*Innovating through data for territorial development.*

GeoVulnera addresses complementary territorial development themes:

| Datathon theme | Project contribution |
|---|---|
| **Access to Healthcare Services** | Analysis of hospital accessibility and travel times |
| **Rural Accessibility and Isolation** | Identification of geographically constrained municipalities |
| **Natural Resources and Climate Risks** | Integration of historical weather data and forecasts |

### Territorial added value

| Conventional approach | GeoVulnera's approach |
|---|---|
| Static accessibility indicators | Dynamic weather-informed assessment |
| Isolated datasets | Integration of demographic, geographical and weather data |
| General territorial observations | Municipality-level risk analysis |
| Manual analysis | Automated daily processing |
| Descriptive indicators | Forward-looking decision support |

### Potential beneficiaries

- Regional and local healthcare authorities.
- Territorial planning institutions.
- Civil protection services.
- Public decision-makers.
- Researchers and geospatial analysts.

The application is designed as a decision-support tool that helps users explore territorial indicators, understand risk contributors and identify priority municipalities.

---

## 03. Data Sources and Data Foundation

GeoVulnera integrates several complementary data sources to establish a consistent territorial foundation and support daily risk assessment.

| Source | Data used | Purpose |
|---|---|---|
| [High Commission for Planning (HCP)](https://www.hcp.ma/) | Population and demographic statistics | Population analysis |
| GeoVulnera | Municipal reference datasets | Territorial identification |
| [OpenStreetMap](https://www.openstreetmap.org/) | Healthcare facilities, roads and geographical information | Geospatial analysis |
| [OpenRouteService](https://openrouteservice.org/) | Travel-time and routing information | Hospital accessibility |
| [Open-Meteo](https://open-meteo.com/) | Historical weather observations and forecasts | Meteorological risk assessment |

### Reference data

The reference data layer provides the geographical and demographic foundation of the application.

- Administrative boundaries and municipality identifiers.
- Municipal demographic information.
- Healthcare facility locations.
- Hospital accessibility and travel-time indicators.
- Historical weather information.
- Locally derived meteorological thresholds.

### Dynamic data

The daily processing layer manages information that changes over time.

- Weather forecast observations.
- Daily precipitation indicators.
- Maximum temperature indicators.
- Rainfall and heat hazard scores.
- Global risk scores.
- Risk-weighted population exposure.

```mermaid
flowchart LR
    A["Reference Data"] --> C["Risk Assessment Engine"]
    B["Dynamic Data"] --> C
    C --> D["Updated Territorial Indicators"]
    D --> E["Streamlit Dashboard"]

    classDef reference fill:#E8EFF8,stroke:#426B9A,color:#18334D;
    classDef dynamic fill:#E6F4F1,stroke:#147D75,color:#123B39;
    classDef output fill:#E9F5EB,stroke:#438557,color:#214B30;

    class A reference;
    class B,C dynamic;
    class D,E output;
```

The separation between reference data and dynamic data helps maintain a stable territorial foundation while allowing new weather information and risk results to be processed regularly.

---

## 04. Methodology and Risk Assessment

The methodology combines two independent weather hazard components with geographical accessibility.

Population is analyzed separately to provide additional context about the potential scale of exposure.

### 4.1 Weather hazard assessment

The system evaluates two meteorological dimensions.

#### Rainfall hazard

The rainfall component considers:

- Recent precipitation.
- Forecast precipitation accumulation over the three-day horizon.
- Local historical thresholds.
- Separate rainfall status and hazard indicators.

#### Heat hazard

The heat component evaluates maximum temperature forecasts against locally derived thresholds.

The thresholds account for geographical and seasonal variation by considering monthly and annual historical reference values.

Both components produce an independent hazard score:

\[
R_s,H_s \in \{0,1,2,3\}
\]

Where:

- \(R_s\): rainfall hazard score.
- \(H_s\): heat hazard score.
- 0: no hazard identified by the available thresholds.
- 1–3: increasing hazard intensity.

The system preserves the two components separately to support interpretation and explainability.

### 4.2 Hospital accessibility

Municipalities are characterized using their normal travel time to a reference hospital.

| Class | Travel time | Interpretation |
|:---:|---|---|
| **1** | Less than 15 minutes | Relatively accessible |
| **2** | 15–45 minutes | Intermediate accessibility |
| **3** | More than 45 minutes | Limited accessibility |

The continuous travel-time indicator is also retained for the global risk calculation.

> These travel times represent normal reference conditions; they do not model real-time road closures or traffic disruptions.

### 4.3 Global Risk Score — V3

The current scoring model combines rainfall, heat and geographical accessibility.

#### Step 1 — Weather hazard normalization

The two weather hazard scores are normalized:

\[
R=\frac{R_s}{3}
\qquad
H=\frac{H_s}{3}
\]

#### Step 2 — Combined meteorological hazard

\[
M=1-(1-R)(1-H)
\]

This combination allows either rainfall or heat to contribute to the overall meteorological hazard while accounting for situations where both occur together.

#### Step 3 — Accessibility normalization

Accessibility is normalized using the observed travel-time reference range:

\[
A=\frac{T-1.0}{119.2}
\]

Where \(T\) is the municipality's reference travel time in minutes.

The normalized value is constrained to the interval \([0,1]\).

#### Step 4 — Final risk score

\[
\boxed{S=100\times M\times(0.60+0.40\times A)}
\]

| Variable | Description |
|:---:|---|
| \(S\) | Global risk score, between 0 and 100 |
| \(M\) | Combined meteorological hazard |
| \(A\) | Normalized hospital accessibility constraint |

The model gives meteorological hazard the primary contribution while allowing geographical accessibility to increase the resulting score.

#### Scoring workflow

```mermaid
flowchart TD
    R["Rainfall Hazard Score"] --> RN["Rainfall Normalization"]
    H["Heat Hazard Score"] --> HN["Heat Normalization"]

    RN --> M["Combined Weather Hazard"]
    HN --> M

    T["Hospital Travel Time"] --> A["Accessibility Normalization"]

    M --> S["Global Risk Score: 0-100"]
    A --> S

    S --> C["Risk Classification"]
    S --> E["Risk-weighted Population"]
    P["Municipality Population"] --> E

    classDef input fill:#E8EFF8,stroke:#426B9A,color:#18334D;
    classDef process fill:#E6F4F1,stroke:#147D75,color:#123B39;
    classDef output fill:#E9F5EB,stroke:#438557,color:#214B30;

    class R,H,T,P input;
    class RN,HN,M,A,S process;
    class C,E output;
```

## Screenshots

### interface 1
![interface1](screenchots/im1.jpeg)

### interface 2
![interface3](screenchots/im2.jpeg)

### inteface 3
![interface2](screenchots/im3.jpeg)

### interface 4
![interface4](screenchots/im4.jpeg)

### interface 5
![interface4](screenchots/im5.jpeg)


#### Important methodological principles

- Rainfall and heat remain independently measurable.
- Accessibility is incorporated as a continuous indicator.
- Population size does not directly increase the global risk score.
- Missing or unavailable inputs are not automatically replaced with zero.
- The 0–100 scale is kept separate from legacy scoring scales.

### 4.4 Risk classification

The global score is translated into four operational visualization categories.

| Risk level | Score | Interpretation |
|---|:---:|---|
| 🟢 **LOW** | \(0 \leq S < 20\) | Low estimated risk |
| 🟡 **MODERATE** | \(20 \leq S < 40\) | Moderate estimated risk |
| 🟠 **HIGH** | \(40 \leq S < 65\) | High estimated risk |
| 🔴 **VERY HIGH** | \(65 \leq S \leq 100\) | Very high estimated risk |

> These categories are operational visualization thresholds for the experimental model. They should not be interpreted as officially calibrated warning levels.

### 4.5 Population exposure

Population is maintained as a complementary indicator rather than being included directly in the risk score.

The application uses a risk-weighted population proxy:

\[
P_{\text{weighted}}=P\times\frac{S}{100}
\]

Where:

| Variable | Description |
|:---:|---|
| \(P\) | Municipality population |
| \(S\) | Global risk score |
| \(P_{\text{weighted}}\) | Risk-weighted population indicator |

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

### Further documentation

| Document | Description |
|---|---|
| [Methodology](docs/methodology.md) | Detailed risk assessment methodology |
| [Technical Decisions](docs/decisions.md) | Technical and methodological decisions |
| [Data Dictionary](docs/data_dictionary.md) | Dataset structure and variable definitions |

---

## 05. System Architecture

GeoVulnera is organized into complementary data processing, storage, orchestration and visualization layers.

The architecture separates the preparation of reference datasets from daily meteorological processing, allowing the system to produce regularly updated territorial indicators.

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
| **Reference data processing** | Prepare territorial, demographic and healthcare datasets |
| **Weather processing** | Collect and prepare historical weather and forecast data |
| **PostgreSQL** | Store structured weather, threshold and risk information |
| **Apache Airflow** | Orchestrate scheduled daily processing |
| **Risk scoring engine** | Calculate rainfall, heat and global risk indicators |
| **Streamlit** | Provide interactive maps and analytical interfaces |
| **Docker Compose** | Support reproducible service deployment |

### Technology stack

| Layer | Technologies |
|---|---|
| Programming | Python |
| Data storage | PostgreSQL |
| Workflow orchestration | Apache Airflow |
| Infrastructure | Docker, Docker Compose |
| Application | Streamlit |
| Geospatial data | OpenStreetMap, OpenRouteService |
| Weather data | Open-Meteo |
| Testing and code quality | Pytest, Ruff |
| Version control | Git, GitHub |

---

## 06. Data Engineering and Automation

The daily data workflow is orchestrated using **Apache Airflow**.

The pipeline integrates forecast ingestion, data quality checks, risk computation and result validation into a scheduled workflow.

### Main DAG

`daily_health_access_risk`

![Schedule](https://img.shields.io/badge/Schedule-Daily_at_06%3A00-017CEE?style=flat-square&logo=apacheairflow)
![Timezone](https://img.shields.io/badge/Timezone-Africa%2FCasablanca-147D75?style=flat-square)

```mermaid
flowchart LR
    A["01. Check Prerequisites"]
    B["02. Load Weather Forecast"]
    C["03. Validate Forecast"]
    D["04. Compute Daily Risk"]
    E["05. Validate Risk Results"]

    A --> B --> C --> D --> E

    classDef check fill:#E6F4F1,stroke:#147D75,color:#123B39;
    classDef compute fill:#E8EFF8,stroke:#426B9A,color:#18334D;

    class A,C,E check;
    class B,D compute;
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
| Scheduled time | **06:00** |
| Time zone | `Africa/Casablanca` |
| Executor | LocalExecutor |
| Retries | 3 for applicable tasks |
| Retry delay | 5 minutes |
| Standard task timeout | 10 minutes |

---

## 07. Team

### Three complementary profiles. One shared vision.

*Combining data engineering, geospatial analysis and application development to address real territorial challenges.*

**Faculty of Sciences and Technologies of Tangier**  
Abdelmalek Essaâdi University

| Hakima Fiach | Abderrahmane Maski | Salma Ait Sioui |
|---|---|---|
| **Data & Geospatial Engineering** | **Data Engineering & Pipeline Orchestration** | **Routing & Application Development** |
| [LinkedIn](https://www.linkedin.com/in/hakima-fiach-a9a033393/) | [LinkedIn](https://www.linkedin.com/in/abderrahmane-maski-4a46262b9/) | [LinkedIn](https://www.linkedin.com/in/salma-ait-sioui-77737233b/) |
| Territorial and demographic data processing | Weather data ingestion and processing | Healthcare facility identification |
| Municipality reference datasets | Historical weather analysis and local thresholds | OpenRouteService integration |
| Geospatial data and administrative boundaries | ETL pipeline development | Hospital accessibility and routing analysis |
| Data quality and validation | Apache Airflow orchestration | Streamlit application development |
| Risk scoring methodology | PostgreSQL database infrastructure | Interactive maps and territorial visualization |
| Scoring tests and sensitivity analysis | Docker and reproducibility | Dashboard design and user experience |
| Dataset and data dictionary documentation | Pipeline reliability and technical documentation | Project demonstration and presentation |


## 08. Installation and Execution

The following instructions describe a local Windows PowerShell setup.

### Prerequisites

- Python 3.11 or later.
- Git.
- Docker Desktop with Docker Compose.
- Access to the project repository.

### 8.1 Clone the repository

```powershell
git clone https://github.com/abdo-maski04/tta-health-access-risk.git
cd tta-health-access-risk
```

If the repository is already cloned, simply navigate to its directory:

```powershell
cd C:\Users\dell\tta-health-access-risk
```

### 8.2 Activate the Python environment

If the virtual environment already exists:

```powershell
.\.venv\Scripts\Activate.ps1
```

If it does not exist:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Install the project dependencies:

```powershell
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 8.3 Start the infrastructure

Start the Docker services:

```powershell
docker compose up -d
```

Check the running containers:

```powershell
docker compose ps
```

Check service logs if necessary:

```powershell
docker compose logs --tail=100
```

### 8.4 Launch the Streamlit application

From the project root, activate the virtual environment and launch the application's Streamlit entry point.

```powershell
python -m streamlit run app/streamlit_app.py
```

Streamlit normally opens the application at:

```text
http://localhost:8501
```

**Important:** `app.py` must be the actual Streamlit entry-point file in the repository root. If the entry point has a different filename or location, replace `app.py` with its actual path.

### 8.5 Access Airflow

If the Airflow webserver is running, open:

```text
http://localhost:8080
```

Locate the DAG:

```text
daily_health_access_risk
```

Check its status and execution history before triggering a run.

### 8.6 Run tests

Run the project test suite:

```powershell
python -m pytest -q
```

Run code-quality checks:

```powershell
ruff check .
```

### 8.7 Stop the Docker services

When finished:

```powershell
docker compose down
```

This stops and removes the containers while retaining named volumes unless they are explicitly removed.

> **Data safety:** Avoid using `docker compose down -v` unless you intentionally want to delete the associated persistent volumes and their stored data.

---

### Collaboration

The project follows a collaborative development approach built around complementary areas of responsibility.

- Shared technical and methodological decisions.
- Cross-review of contributions through pull requests.
- Collaborative documentation and scientific validation.
- Shared understanding of the complete data lifecycle.
- Collective preparation of project deliverables and demonstrations.

Each member contributes to their primary domain while participating in the overall development and evaluation of GeoVulnera.

---

## 08. Installation and Execution

The following instructions describe a local Windows PowerShell setup.

### Prerequisites

- Python 3.11 or later.
- Git.
- Docker Desktop with Docker Compose.
- Access to the project repository.

### 8.1 Clone the repository

```powershell
git clone https://github.com/abdo-maski04/tta-health-access-risk.git
cd tta-health-access-risk
```

If the repository is already cloned, simply navigate to its directory:

```powershell
cd C:\Users\dell\tta-health-access-risk
```

### 8.2 Activate the Python environment

If the virtual environment already exists:

```powershell
.\.venv\Scripts\Activate.ps1
```

If it does not exist:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Install the project dependencies:

```powershell
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 8.3 Start the infrastructure

Start the Docker services:

```powershell
docker compose up -d
```

Check the running containers:

```powershell
docker compose ps
```

Check service logs if necessary:

```powershell
docker compose logs --tail=100
```

### 8.4 Launch the Streamlit application

From the project root, activate the virtual environment and launch the application's Streamlit entry point.

```powershell
python -m streamlit run app.py
```

Streamlit normally opens the application at:

```text
http://localhost:8501
```

**Important:** `app.py` must be the actual Streamlit entry-point file in the repository root. If the entry point has a different filename or location, replace `app.py` with its actual path.

### 8.5 Access Airflow

If the Airflow webserver is running, open:

```text
http://localhost:8080
```

Locate the DAG:

```text
daily_health_access_risk
```

Check its status and execution history before triggering a run.

### 8.6 Run tests

Run the project test suite:

```powershell
python -m pytest -q
```

Run code-quality checks:

```powershell
ruff check .
```

### 8.7 Stop the Docker services

When finished:

```powershell
docker compose down
```

This stops and removes the containers while retaining named volumes unless they are explicitly removed.

> **Data safety:** Avoid using `docker compose down -v` unless you intentionally want to delete the associated persistent volumes and their stored data.

---

<div align="center">

## GeoVulnera

**Understanding territorial vulnerability. Supporting informed decisions.**

Developed for the **Data-Territoires 2026 Datathon**

Faculty of Sciences and Technologies of Tangier  
Abdelmalek Essaâdi University · Morocco

*Data for territories. Technology for people.*

---

[Back to top](#geovulnera)

</div>