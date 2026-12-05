-- Migration SQL additive et idempotente : séparation des indicateurs météorologiques
-- (pluie 24h + prévisionnel 3j, chaleur mensuelle + annuelle).
--
-- IMPORTANT :
--   - Aucune colonne existante n'est supprimée ni renommée.
--   - Le score global d'Hakima (score, niveau, raison, danger, data_status) reste inchangé.
--   - Aucune fenêtre 7 jours n'est ajoutée (supprimée du périmètre).
--   - Ne pas exécuter en production sans autorisation explicite.
--
-- Exemple d'exécution après validation :
--   Get-Content sql/migrate_weather_metrics.sql -Raw | docker compose exec -T postgres psql -U user -d tta_risk -v ON_ERROR_STOP=1 --single-transaction -f -

ALTER TABLE weather.thresholds
    ADD COLUMN IF NOT EXISTS rain_3d_p65  DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS rain_3d_p80  DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS rain_3d_p90  DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS ann_heat_p80 DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS ann_heat_p90 DOUBLE PRECISION,
    ADD COLUMN IF NOT EXISTS ann_heat_p95 DOUBLE PRECISION;

ALTER TABLE weather.risk_daily
    ADD COLUMN IF NOT EXISTS precip_24h              REAL,
    ADD COLUMN IF NOT EXISTS rain_level_24h          SMALLINT,
    ADD COLUMN IF NOT EXISTS precip_forecast_3d      REAL,
    ADD COLUMN IF NOT EXISTS rain_level_forecast_3d  SMALLINT,
    ADD COLUMN IF NOT EXISTS rain_danger_score       SMALLINT,
    ADD COLUMN IF NOT EXISTS rain_status             TEXT,
    ADD COLUMN IF NOT EXISTS rain_quality            TEXT,
    ADD COLUMN IF NOT EXISTS rain_pattern            TEXT,
    ADD COLUMN IF NOT EXISTS heat_danger_score       SMALLINT,
    ADD COLUMN IF NOT EXISTS heat_status             TEXT;

ALTER TABLE weather.risk_daily
    DROP CONSTRAINT IF EXISTS risk_daily_rain_level_24h_check,
    ADD CONSTRAINT risk_daily_rain_level_24h_check
        CHECK (rain_level_24h IS NULL OR rain_level_24h BETWEEN 0 AND 3),
    DROP CONSTRAINT IF EXISTS risk_daily_rain_level_forecast_3d_check,
    ADD CONSTRAINT risk_daily_rain_level_forecast_3d_check
        CHECK (rain_level_forecast_3d IS NULL OR rain_level_forecast_3d BETWEEN 0 AND 3),
    DROP CONSTRAINT IF EXISTS risk_daily_rain_danger_score_check,
    ADD CONSTRAINT risk_daily_rain_danger_score_check
        CHECK (rain_danger_score IS NULL OR rain_danger_score BETWEEN 0 AND 3),
    DROP CONSTRAINT IF EXISTS risk_daily_rain_status_check,
    ADD CONSTRAINT risk_daily_rain_status_check
        CHECK (rain_status IS NULL OR rain_status IN ('DATA_AVAILABLE', 'DATA_INSUFFICIENT', 'DATA_UNAVAILABLE')),
    DROP CONSTRAINT IF EXISTS risk_daily_rain_quality_check,
    ADD CONSTRAINT risk_daily_rain_quality_check
        CHECK (rain_quality IS NULL OR rain_quality IN ('COMPLETE', 'PARTIAL', 'UNAVAILABLE')),
    DROP CONSTRAINT IF EXISTS risk_daily_rain_pattern_check,
    ADD CONSTRAINT risk_daily_rain_pattern_check
        CHECK (rain_pattern IS NULL OR rain_pattern IN ('pic_intense_24h', 'accumulation_previsionnelle_3j', 'aucun_danger', 'donnees_insuffisantes')),
    DROP CONSTRAINT IF EXISTS risk_daily_heat_danger_score_check,
    ADD CONSTRAINT risk_daily_heat_danger_score_check
        CHECK (heat_danger_score IS NULL OR heat_danger_score BETWEEN 0 AND 3),
    DROP CONSTRAINT IF EXISTS risk_daily_heat_status_check,
    ADD CONSTRAINT risk_daily_heat_status_check
        CHECK (heat_status IS NULL OR heat_status IN ('DATA_AVAILABLE', 'DATA_INSUFFICIENT', 'DATA_UNAVAILABLE'));

\echo Migration weather.thresholds et weather.risk_daily terminee.
