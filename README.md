
<div align="center">

# TTA Health Access Risk

### Data-driven insights for better healthcare accessibility

**Datathon Data-Territoires 2026**

Faculty of Sciences and Technologies of Tangier  
Abdelmalek Essaâdi University — Morocco

---

`Data Engineering` · `Geospatial Analytics` · `Healthcare Accessibility`  
`Climate Risk` · `Territorial Intelligence`

---

[Overview](#overview) •
[Methodology](#methodology) •
[Architecture](#system-architecture) •
[Getting Started](#getting-started) •
[Team](#meet-the-team)

</div>

---

## Overview

**What if data could help us anticipate where access to healthcare may become more difficult in the coming days?**

TTA Health Access Risk is a data-driven territorial decision-support project developed for the **Data-Territoires 2026 Datathon**, organized by the High Commission for Planning (HCP).

The project aims to assess and anticipate healthcare accessibility risks across the **Tanger-Tétouan-Al Hoceima (TTA)** region in Northern Morocco.

By combining official demographic data, geospatial information, road accessibility indicators and weather forecasts, we aim to provide a dynamic and interpretable assessment of territorial vulnerability.

<div align="center">

| Territorial Coverage | Weather History | Forecast Horizon | Update Frequency |
| :---: | :---: | :---: | :---: |
| **146** | **10 years** | **3 days** | **Daily** |
| Municipalities | Historical data | Current MVP | 06:00 AM |

</div>

> **Project Status — MVP under validation**
>
> This repository represents an ongoing datathon project. Its methodology, documentation and application will continue to evolve before the final submission.

---

## 01 — The Challenge

Access to healthcare remains a significant challenge in rural and mountainous areas, particularly in regions where geographical isolation and road accessibility create additional constraints.

In Northern Morocco, adverse weather conditions may increase the difficulties experienced by communities when accessing healthcare facilities.

Traditional accessibility indicators generally rely on static information, such as distance or average travel time.

Our approach introduces a **dynamic and forward-looking dimension** by integrating weather forecasts into territorial accessibility analysis.

### Our Research Question

> Which municipalities may face increased healthcare accessibility difficulties in the coming days, and which factors contribute to their vulnerability?

### Our Objectives

- Identify potentially vulnerable municipalities.
- Anticipate weather-related accessibility difficulties.
- Assess geographical and hospital accessibility constraints.
- Estimate potentially exposed populations.
- Provide regularly updated territorial indicators.
- Support informed regional planning and decision-making.

---

## 02 — Datathon Context

<div align="center">

### Data-Territoires 2026

*Innovating through data for territorial development.*

</div>

Our project aligns with three complementary themes of the datathon:

| Theme | Project Contribution |
|---|---|
| **06 — Access to Healthcare Services** | Assessment of hospital accessibility |
| **09 — Rural Accessibility and Isolation** | Dynamic territorial vulnerability analysis |
| **03 — Natural Resources and Climate Risks** | Integration of weather-related risks |

The project combines official HCP statistics with unconventional data sources, including collaborative geospatial data and meteorological information.

### Potential Beneficiaries

- Regional healthcare authorities
- Territorial and local authorities
- Civil protection services
- Public planning institutions
- Researchers and territorial analysts

---

## 03 — Data Sources

Our solution relies on multiple complementary data sources.

| Source | Data | Purpose |
|---|---|---|
| [HCP](https://www.hcp.ma/) | Population, households and municipal statistics | Demographic analysis |
| GeoVulnera | Municipal reference data | Territorial identification |
| [OpenStreetMap](https://www.openstreetmap.org/) | Hospitals, roads and boundaries | Geospatial analysis |
| [OpenRouteService](https://openrouteservice.org/) | Travel times, distances and routes | Hospital accessibility |
| [Open-Meteo](https://open-meteo.com/) | Historical weather and forecasts | Weather hazard assessment |

### Reference Data

Reference datasets provide the relatively stable foundation of the system:

- Municipalities and administrative boundaries
- Demographic information
- Healthcare facilities
- Hospital travel times
- Historical weather thresholds

### Dynamic Data

Dynamic datasets are regularly updated:

- Daily precipitation forecasts
- Maximum temperature forecasts
- Weather hazard levels
- Healthcare accessibility risk scores
- Potential population exposure

---

## Methodology

The methodology combines weather hazards and hospital accessibility while considering population exposure as a complementary indicator.

### Step 01 — Weather Hazard Assessment

Daily weather forecasts are compared with local thresholds derived from historical meteorological data.

Two main components are considered:

- Precipitation hazard
- Temperature hazard

Each component receives a hazard level ranging from 0 to 3.

```text
Weather Hazard = max(Rainfall Hazard, Temperature Hazard)
```

Local thresholds allow the model to account for geographical and seasonal differences.

### Step 02 — Hospital Accessibility

Municipalities are classified according to their usual travel time to a reference hospital.

| Accessibility Class | Travel Time |
| :---: | --- |
| **1** | Less than 15 minutes |
| **2** | Between 15 and 45 minutes |
| **3** | More than 45 minutes |

### Step 03 — Risk Scoring

The current scoring model combines the weather hazard level with the hospital accessibility class.

```text
Risk Score = Weather Hazard × Accessibility Class
```

The resulting score is translated into four interpretable risk categories.

| Level | Score | Interpretation |
|---|:---:|---|
| GREEN | 0 | No weather hazard identified by the available thresholds |
| YELLOW | 1 – 2 | Low risk |
| ORANGE | 3 – 4 | High risk |
| RED | 6 or 9 | Very high risk |

### Step 04 — Population Exposure

Population is considered separately from the risk score.

This approach prevents highly populated municipalities from automatically receiving higher risk levels solely because of their population size.

Population exposure provides additional context for identifying potentially affected communities.

### Step 05 — Risk Explainability

Each municipality is associated with a main contributing factor:

- Rainfall
- Heat
- Geographical remoteness

This approach supports transparent and interpretable territorial analysis.

For further details, see the [Methodology](docs/methodology.md) and [Technical Decisions](docs/decisions.md).

---

## System Architecture

The system is organized around two complementary processing layers:

- **Reference Data Pipeline** — preparation of territorial, demographic, hospital and historical weather datasets.
- **Daily Data Pipeline** — automated collection, validation, scoring and storage of updated risk indicators.

```mermaid
flowchart TD

    subgraph A["01 — DATA SOURCES"]
        HCP["HCP / GeoVulnera"]
        OSM["OpenStreetMap"]
        ORS["OpenRouteService"]
        METEO["Open-Meteo"]
    end

    subgraph B["02 — REFERENCE DATA PROCESSING"]
        GEO["Territorial & Demographic Data"]
        ROUTES["Hospital Accessibility"]
        HISTORY["Historical Weather Thresholds"]
    end

    HCP --> GEO
    OSM --> ROUTES
    ORS --> ROUTES
    METEO --> HISTORY

    GEO --> STORAGE[("Reference Data")]
    ROUTES --> STORAGE
    HISTORY --> DB[("PostgreSQL")]

    subgraph C["03 — DAILY PIPELINE"]
        AIRFLOW["Apache Airflow"]
        INGEST["Weather Forecast Ingestion"]
        QUALITY["Data Quality Validation"]
        SCORE["Risk Scoring Engine"]
        VALIDATE["Result Validation"]

        AIRFLOW --> INGEST
        INGEST --> QUALITY
        QUALITY --> SCORE
        SCORE --> VALIDATE
    end

    METEO --> INGEST
    STORAGE --> SCORE
    DB --> SCORE
    INGEST --> DB
    VALIDATE --> DB

    subgraph D["04 — DATA VISUALIZATION"]
        APP["Streamlit Application"]
        MAP["Interactive Risk Maps"]
        ANALYTICS["Territorial Analytics"]

        APP --> MAP
        APP --> ANALYTICS
    end

    DB --> APP
    STORAGE --> APP

    MAP --> DECISION["Territorial Decision Support"]
    ANALYTICS --> DECISION
```

---

## 04 — Data Engineering Pipeline

The daily processing workflow is orchestrated using **Apache Airflow**.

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

### Pipeline Responsibilities

| Task | Description |
|---|---|
| `check_prerequisites` | Verify required datasets and database availability |
| `load_weather_forecast` | Collect and store weather forecasts |
| `validate_forecast` | Perform forecast data quality checks |
| `compute_daily_risk` | Calculate and store daily risk scores |
| `validate_risk_results` | Validate the consistency of final results |

### Orchestration Configuration

| Parameter | Configuration |
|---|---|
| Scheduler | Apache Airflow |
| Execution frequency | Daily at 06:00 AM |
| Time zone | Africa/Casablanca |
| Executor | LocalExecutor |
| Retries | 3 for applicable tasks |
| Retry delay | 5 minutes |
| Standard execution timeout | 10 minutes |
| Forecast ingestion timeout | 30 minutes |
| Maximum concurrent DAG runs | 1 |
| Catchup | Disabled |

### Reliability and Data Quality

The pipeline incorporates essential reliability mechanisms:

- Automated task retries
- Execution timeouts
- Data completeness checks
- Invalid value detection
- Dependency-based failure handling
- Idempotent database writes
- Structured execution logs
- Automated DAG configuration tests

Full documentation: [Airflow Technical Guide](docs/airflow.md).

---

## 05 — Data Visualization

The Streamlit application is designed to transform processed data into accessible and actionable territorial insights.

### Dashboard Features

| Feature | Description |
|---|---|
| Interactive Map | Geographical visualization of municipality risk levels |
| Risk Classification | Four interpretable risk categories |
| Forecast Selection | Exploration of upcoming forecast dates |
| Territorial Filters | Filtering by geographical and administrative criteria |
| Municipality Details | Weather, population and accessibility indicators |
| Hospital Accessibility | Travel time and route information |
| Population Exposure | Estimated potentially exposed populations |
| Territorial Analytics | Identification of vulnerable municipalities |

The application is currently undergoing final integration and validation.

---

## 06 — Technology Stack

| Layer | Technologies |
|---|---|
| Programming | Python 3.11+ |
| Data Engineering | Pandas, NumPy |
| Data Collection | REST APIs, Requests |
| Geospatial Processing | GeoJSON, OpenStreetMap |
| Routing | OpenRouteService |
| Database | PostgreSQL |
| Database Connectivity | Psycopg |
| Workflow Orchestration | Apache Airflow |
| Infrastructure | Docker, Docker Compose |
| Visualization | Streamlit |
| Testing | Pytest, unittest |
| Code Quality | Ruff |
| Continuous Integration | GitHub Actions |
| Version Control | Git, GitHub |

---

## 07 — Repository Structure

```text
tta-health-access-risk/
│
├── airflow/
│   ├── dags/                   # Workflow orchestration
│   ├── tests/                  # Automated DAG tests
│   ├── Dockerfile              # Custom Airflow image
│   └── requirements.txt
│
├── app/                        # Streamlit application
│
├── config/                     # Project configuration
│
├── data/
│   ├── raw/                    # Original datasets
│   ├── interim/                # Intermediate datasets
│   └── processed/              # Processed reference data
│
├── docs/                       # Technical documentation
│   ├── methodology.md
│   ├── data_dictionary.md
│   ├── decisions.md
│   ├── airflow.md
│   └── report/
│
├── requirements/               # Python dependencies
│
├── scripts/                    # Data processing entry points
│
├── sql/                        # Database schema and migrations
│
├── src/
│   └── tta_risk/
│       ├── reference/          # Reference data processing
│       ├── weather/            # Weather data processing
│       ├── scoring/            # Risk scoring engine
│       ├── routing/            # Routing components
│       ├── ingest/             # Data ingestion
│       └── db/                 # Database access
│
├── tests/                      # Business logic tests
│
├── .github/                    # CI and collaboration workflows
│
├── docker-compose.yml
├── docker-compose.airflow.yml
├── pyproject.toml
├── .env.example
├── LICENSE
└── README.md
```

---

## Getting Started

### Prerequisites

Before running the project, ensure that the following tools are installed:

- Git
- Python 3.11 or later
- Docker
- Docker Compose

Internet access is required when collecting external data.

### 1. Clone the Repository

```bash
git clone https://github.com/abdo-maski04/tta-health-access-risk.git

cd tta-health-access-risk
```

### 2. Create a Virtual Environment

```bash
python -m venv .venv
```

**Windows — PowerShell**

```powershell
.\.venv\Scripts\Activate.ps1
```

**Linux / macOS**

```bash
source .venv/bin/activate
```

### 3. Install Dependencies

```bash
python -m pip install --upgrade pip

pip install -r requirements/dev.txt
```

### 4. Configure Environment Variables

**Windows — PowerShell**

```powershell
Copy-Item .env.example .env
```

**Linux / macOS**

```bash
cp .env.example .env
```

Configure the required database credentials, Airflow secrets and external API keys in the `.env` file.

> Never commit credentials, passwords or API keys to the repository.

### 5. Start PostgreSQL

```bash
docker compose up -d postgres
```

The business database is exposed locally through port `5433`.

### 6. Start Apache Airflow

Follow the dedicated [Airflow Technical Guide](docs/airflow.md) for:

- Building the Airflow Docker image
- Initializing the metadata database
- Starting Airflow services
- Configuring the daily workflow
- Triggering manual executions
- Running automated tests

Airflow interface:

```text
http://localhost:8080
```

Reference datasets and historical weather thresholds must be available before running the daily pipeline.

### 7. Launch the Streamlit Application

```bash
pip install -r requirements/app.txt

streamlit run app/streamlit_app.py
```

Application interface:

```text
http://localhost:8501
```

Complete installation reproducibility on a fresh environment remains part of the final project validation.

---

## 08 — Testing and Validation

The project follows a structured testing approach covering data processing, scoring, database operations and workflow orchestration.

### Business Logic Tests

```bash
python -m pytest -m "not integration"
```

### Code Quality

```bash
ruff check .
```

### Airflow Tests

The DAG test suite verifies:

- DAG loading
- Task definitions
- Task dependencies
- Scheduling configuration
- Time zone configuration
- Retry policies
- Execution timeouts
- Trigger rules

<div align="center">

### Current Technical Results

| Indicator | Observed Result |
| :--- | :---: |
| Municipalities processed | **146** |
| Forecast days per municipality | **3** |
| Forecast records per issuance date | **438** |
| Risk records per issuance date | **438** |
| Automated Airflow tests | **12 / 12 passed** |
| Duplicate records during tested reruns | **0** |

</div>

These results demonstrate the technical functionality of the tested pipeline. They do not constitute a complete scientific validation of the risk assessment model.

---

## 09 — Project Roadmap

### Phase I — Data Foundation

- [x] Territorial reference datasets
- [x] Demographic data integration
- [x] Healthcare facility data
- [x] Hospital travel time calculations
- [x] Historical weather data ingestion

### Phase II — Risk Assessment

- [x] Historical weather thresholds
- [x] Weather hazard assessment
- [x] Hospital accessibility classification
- [x] Risk scoring engine
- [x] Population exposure approach

### Phase III — Data Engineering and Automation

- [x] PostgreSQL infrastructure
- [x] Docker-based environment
- [x] Automated weather ingestion
- [x] Apache Airflow orchestration
- [x] Daily scheduling
- [x] Data quality controls
- [x] Retry and timeout configuration
- [x] Automated DAG tests
- [x] Technical documentation

### Phase IV — Application and Validation

- [x] Streamlit application components
- [x] Territorial visualization components
- [ ] Final end-to-end integration validation
- [ ] Consolidation of weather threshold quality
- [ ] Final scientific validation
- [ ] Fresh environment installation test

### Phase V — Final Delivery

- [ ] Final dataset and documentation
- [ ] Scientific and technical report
- [ ] Presentation and demonstration
- [ ] Final project release

---

## Meet the Team

<div align="center">

### Three students. Complementary expertise. One shared vision.

Faculty of Sciences and Technologies of Tangier

**Data-Territoires 2026**

</div>

| Team Member | Primary Role |
| :--- | :--- |
| **Hakima Fiach** | Data & Geospatial Engineering |
| **Abderrahmane Maski** | Data Engineering & Pipeline Orchestration |
| **Salma Ait Sioui** | Routing & Application Development |

---

### Hakima Fiach

**Data & Geospatial Engineering — Member A**

Responsible for the territorial data foundation, geospatial processing and risk assessment methodology.

**Core Responsibilities**

- Territorial reference data processing
- Demographic data integration
- Geospatial data preparation
- Municipal boundary processing
- Risk scoring development
- Data quality assessment
- Scientific validation and sensitivity analysis
- Dataset and methodology documentation

---

### Abderrahmane Maski

**Data Engineering & Pipeline Orchestration — Member B**

Responsible for the automated data infrastructure, weather data processing and daily workflow orchestration.

GitHub: [@abdo-maski04](https://github.com/abdo-maski04)

**Core Responsibilities**

- Historical weather data ingestion
- Open-Meteo API integration
- Weather forecast processing
- Historical threshold computation
- PostgreSQL data storage
- Docker infrastructure
- Apache Airflow orchestration
- Daily pipeline automation
- Error handling and reliability mechanisms
- Data quality controls
- Automated pipeline configuration tests
- Technical documentation and reproducibility

---

### Salma Ait Sioui

**Routing & Application Development — Member C**

Responsible for hospital accessibility analysis, routing and the territorial visualization application.

**Core Responsibilities**

- Healthcare facility data collection
- OpenRouteService integration
- Hospital travel time calculations
- Route and distance analysis
- Streamlit application development
- Interactive geospatial visualization
- Territorial analytics and indicators
- User experience improvements
- Demonstration and presentation preparation

---

### Our Collaboration Approach

While each team member has a primary area of responsibility, the project is built collectively.

All members contribute to:

- Technical design and architecture
- Code reviews
- Cross-functional validation
- Methodological decisions
- Documentation
- Final deliverables and presentation

Our objective is to ensure that every team member understands the complete system, from data collection to territorial decision support.

---

## 10 — Documentation

| Document | Description |
|---|---|
| [Methodology](docs/methodology.md) | Risk assessment methodology |
| [Data Dictionary](docs/data_dictionary.md) | Dataset and variable descriptions |
| [Technical Decisions](docs/decisions.md) | Technical and methodological decisions |
| [Airflow Guide](docs/airflow.md) | Pipeline installation, execution and maintenance |
| [Weather Data Quality](docs/rapport_qualite_meteo.md) | Weather data quality assessment |
| [Project Report](docs/report/) | Scientific and technical documentation |

---

## 11 — Limitations

The proposed model is a territorial decision-support indicator and has several limitations:

- OpenStreetMap data may be incomplete in some rural areas.
- Travel times represent normal road conditions.
- Real-time traffic and road closures are not included.
- Weather forecasts have limited spatial resolution.
- Municipal reference points do not represent every individual location.
- Historical weather threshold completeness requires further validation.
- The risk score is not yet calibrated against observed healthcare access disruptions.

> **Disclaimer**
>
> This project is an experimental territorial decision-support tool. It is not an official warning system, a medical device or a guarantee of actual road accessibility.

---

## 12 — Future Perspectives

Potential extensions beyond the current MVP include:

- Extended weather forecast horizons
- Improved scientific validation
- Weather assessment along hospital routes
- Alternative route analysis
- Advanced pipeline monitoring
- Automated failure notifications
- Additional demographic vulnerability indicators
- Extension to other Moroccan regions

Our current priority remains the delivery of a reliable, interpretable and reproducible MVP.

---

## 13 — Contribution Guidelines

This project follows a collaborative development workflow based on:

- Dedicated feature branches
- Pull requests and code reviews
- Automated testing
- Conventional commit messages
- Technical documentation
- Secure environment configuration

### Commit Convention

```text
feat: introduce a new feature
fix: resolve an issue
data: update datasets
test: add or update tests
docs: update documentation
refactor: improve code structure
chore: maintain project configuration
```

Changes are reviewed before being integrated into the main branch.

---

## License

The source code is distributed under the [MIT License](LICENSE).

External datasets remain subject to the licenses and usage conditions of their respective providers.

**Data Attribution**

- High Commission for Planning — HCP
- GeoVulnera
- Open-Meteo
- OpenRouteService
- © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)

---

## Acknowledgments

We would like to acknowledge the High Commission for Planning, the Regional Directorate of Tanger-Tétouan-Al Hoceima, the Faculty of Sciences and Technologies of Tangier, and the organizers and partners of the Data-Territoires 2026 Datathon.

This project reflects our shared commitment to using data, technology and territorial intelligence to address real-world challenges.

---

<div align="center">

## Data for Better Territorial Decisions

*Transforming data into insights. Turning insights into impact.*

---

**TTA Health Access Risk**

**Hakima Fiach · Abderrahmane Maski · Salma Ait Sioui**

Faculty of Sciences and Technologies of Tangier  
Abdelmalek Essaâdi University  
Morocco

**Datathon Data-Territoires 2026**

---

*Built with purpose. Driven by data.*

</div>
