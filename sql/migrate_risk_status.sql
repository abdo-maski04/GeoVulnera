-- Migration minimale non destructive : statut explicite de disponibilite dans weather.risk_daily.
--
-- Prezerve toutes les lignes existantes sans suppression ni reinitialisation.
-- A lancer sur une base existante :
--   Get-Content sql/migrate_risk_status.sql -Raw | docker compose exec -T postgres psql -U user -d tta_risk -v ON_ERROR_STOP=1 --single-transaction -f -

ALTER TABLE weather.risk_daily
    ALTER COLUMN rain_level DROP NOT NULL,
    ALTER COLUMN heat_level DROP NOT NULL,
    ALTER COLUMN danger DROP NOT NULL,
    ALTER COLUMN dominant DROP NOT NULL;

ALTER TABLE weather.risk_daily
    ADD COLUMN IF NOT EXISTS data_status TEXT;

UPDATE weather.risk_daily
SET data_status = CASE
    WHEN danger IS NOT NULL AND rain_level IS NOT NULL AND heat_level IS NOT NULL AND dominant IS NOT NULL
        THEN 'DATA_AVAILABLE'
    ELSE 'DATA_UNAVAILABLE'
END
WHERE data_status IS NULL;

ALTER TABLE weather.risk_daily
    ALTER COLUMN data_status SET DEFAULT 'DATA_AVAILABLE',
    ALTER COLUMN data_status SET NOT NULL;

ALTER TABLE weather.risk_daily
    DROP CONSTRAINT IF EXISTS risk_daily_data_status_check,
    ADD CONSTRAINT risk_daily_data_status_check
        CHECK (data_status IN ('DATA_AVAILABLE', 'DATA_INSUFFICIENT', 'DATA_UNAVAILABLE')),
    DROP CONSTRAINT IF EXISTS risk_daily_status_consistency,
    ADD CONSTRAINT risk_daily_status_consistency CHECK (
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
    );

CREATE INDEX IF NOT EXISTS idx_risk_daily_issued_status
    ON weather.risk_daily (forecast_issued_on, target_date, data_status);

\echo Migration statut de disponibilite terminee. Verifie avec : \d weather.risk_daily
