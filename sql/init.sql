create schema if not exists weather;

-- Historique météo brut (téléchargé une seule fois)
CREATE TABLE IF NOT EXISTS weather.weather_daily (
    commune_code        TEXT             NOT NULL,
    date                DATE             NOT NULL,
    precipitation_sum   DOUBLE PRECISION,
    temperature_2m_max  DOUBLE PRECISION,
    ingested_at         TIMESTAMPTZ      NOT NULL DEFAULT now(),
    PRIMARY KEY (commune_code, date)
);

CREATE TABLE IF NOT EXISTS weather.thresholds (
    commune_code TEXT     NOT NULL,
    month        SMALLINT NOT NULL CHECK (month BETWEEN 1 AND 12),
    rain_p65     DOUBLE PRECISION, rain_p80     DOUBLE PRECISION, rain_p90     DOUBLE PRECISION,
    heat_p65     DOUBLE PRECISION, heat_p80     DOUBLE PRECISION, heat_p90     DOUBLE PRECISION,
    rain_3d_p65  DOUBLE PRECISION, rain_3d_p80  DOUBLE PRECISION, rain_3d_p90  DOUBLE PRECISION,
    ann_heat_p80 DOUBLE PRECISION, ann_heat_p90 DOUBLE PRECISION, ann_heat_p95 DOUBLE PRECISION,
    computed_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (commune_code, month)
);

CREATE TABLE IF NOT EXISTS weather.forecast_daily (
    commune_code        TEXT NOT NULL,
    forecast_issued_on  DATE NOT NULL,
    target_date         DATE NOT NULL,
    precip_mm           REAL,
    tmax_c              REAL,
    ingested_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (commune_code, forecast_issued_on, target_date)
);

-- Danger météo et score quotidien par commune (avec statut explicite de disponibilité)
CREATE TABLE IF NOT EXISTS weather.risk_daily (
    commune_code        TEXT     NOT NULL,
    forecast_issued_on  DATE     NOT NULL,
    target_date         DATE     NOT NULL,
    precip_mm           REAL,
    tmax_c              REAL,
    rain_level          SMALLINT          CHECK (rain_level BETWEEN 0 AND 3),
    heat_level          SMALLINT          CHECK (heat_level BETWEEN 0 AND 3),
    danger              SMALLINT          CHECK (danger BETWEEN 0 AND 3),
    dominant            TEXT              CHECK (dominant IN ('rain', 'heat', 'both', 'none')),
    classe_trajet       SMALLINT          CHECK (classe_trajet BETWEEN 1 AND 3),
    score               SMALLINT          CHECK (score IN (0, 1, 2, 3, 4, 6, 9)),
    niveau              TEXT              CHECK (niveau IN ('vert', 'jaune', 'orange', 'rouge')),
    raison              TEXT              CHECK (raison IN ('pluie', 'chaleur', 'eloignement')),
    -- Score global 0-100 (D-021 / D-022). Vit a cote de `score`, qui reste
    -- la reference historique `danger * classe_trajet`. Voir sql/migrate_score_global.sql.
    score_global        NUMERIC(5,2)      CHECK (score_global IS NULL OR (score_global >= 0 AND score_global <= 100)),
    niveau_global       TEXT              CHECK (niveau_global IS NULL OR niveau_global IN ('vert', 'jaune', 'orange', 'rouge')),
    data_status            TEXT     NOT NULL DEFAULT 'DATA_AVAILABLE'
                                              CHECK (data_status IN ('DATA_AVAILABLE', 'DATA_INSUFFICIENT', 'DATA_UNAVAILABLE')),
    precip_24h             REAL,
    rain_level_24h         SMALLINT          CHECK (rain_level_24h BETWEEN 0 AND 3),
    precip_forecast_3d     REAL,
    rain_level_forecast_3d SMALLINT          CHECK (rain_level_forecast_3d BETWEEN 0 AND 3),
    rain_danger_score      SMALLINT          CHECK (rain_danger_score BETWEEN 0 AND 3),
    rain_status            TEXT              CHECK (rain_status IN ('DATA_AVAILABLE', 'DATA_INSUFFICIENT', 'DATA_UNAVAILABLE')),
    rain_quality           TEXT              CHECK (rain_quality IN ('COMPLETE', 'PARTIAL', 'UNAVAILABLE')),
    rain_pattern           TEXT              CHECK (rain_pattern IN ('pic_intense_24h', 'accumulation_previsionnelle_3j', 'aucun_danger', 'donnees_insuffisantes')),
    heat_danger_score      SMALLINT          CHECK (heat_danger_score BETWEEN 0 AND 3),
    heat_status            TEXT              CHECK (heat_status IN ('DATA_AVAILABLE', 'DATA_INSUFFICIENT', 'DATA_UNAVAILABLE')),
    computed_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (commune_code, forecast_issued_on, target_date),
    CONSTRAINT risk_daily_status_consistency CHECK (
        (
            data_status = 'DATA_AVAILABLE'
            AND rain_level IS NOT NULL
            AND heat_level IS NOT NULL
            AND danger IS NOT NULL
            AND dominant IS NOT NULL
            AND (score IS NULL OR (classe_trajet IS NOT NULL AND score = danger * classe_trajet AND niveau IS NOT NULL AND raison IS NOT NULL))
        )
        OR (
            data_status IN ('DATA_INSUFFICIENT', 'DATA_UNAVAILABLE')
            AND danger IS NULL
            AND dominant IS NULL
            AND score IS NULL
            AND niveau IS NULL
            AND raison IS NULL
        )
    )
);

CREATE INDEX IF NOT EXISTS idx_risk_daily_issued_status
    ON weather.risk_daily (forecast_issued_on, target_date, data_status);