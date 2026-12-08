-- Migration : ajoute le score global 0–100 (D-021 / D-022).
--
-- A lancer UNE SEULE FOIS sur une base existante, depuis la racine du depot :
--   docker exec -i postgres_tta_risk psql -U user -d tta_risk < sql/migrate_score_global.sql
--
-- IMPORTANT — cette migration est STRICTEMENT ADDITIVE :
--   * la colonne `score` (0,1,2,3,4,6,9) n'est pas touchee ;
--   * la contrainte risk_daily_score_check n'est PAS supprimee ;
--   * la contrainte de coherence score = danger * classe_trajet reste valide ;
--   * aucune ligne existante n'est ecrasee.
-- Le nouveau score vit dans ses propres colonnes et peut etre recalcule
-- plusieurs fois sans risque.

ALTER TABLE weather.risk_daily
    ADD COLUMN IF NOT EXISTS score_global  NUMERIC(5,2),
    ADD COLUMN IF NOT EXISTS niveau_global TEXT;

ALTER TABLE weather.risk_daily
    DROP CONSTRAINT IF EXISTS risk_daily_score_global_check,
    ADD  CONSTRAINT risk_daily_score_global_check
         CHECK (score_global IS NULL OR (score_global >= 0 AND score_global <= 100)),
    DROP CONSTRAINT IF EXISTS risk_daily_niveau_global_check,
    ADD  CONSTRAINT risk_daily_niveau_global_check
         CHECK (niveau_global IS NULL OR niveau_global IN ('vert', 'jaune', 'orange', 'rouge'));

-- Coherence : pas de couleur sans score, pas de score sans couleur.
ALTER TABLE weather.risk_daily
    DROP CONSTRAINT IF EXISTS risk_daily_score_global_coherence,
    ADD  CONSTRAINT risk_daily_score_global_coherence
         CHECK ((score_global IS NULL) = (niveau_global IS NULL));

COMMENT ON COLUMN weather.risk_daily.score_global IS
    'Score global de vulnerabilite 0-100 = 100 * M * (0.60 + 0.40 * A) (D-021).';
COMMENT ON COLUMN weather.risk_daily.niveau_global IS
    'Couleur du score global : vert (<25), jaune (25-50), orange (50-85), rouge (>=85) (D-022).';

\echo Migration terminee. Verifie avec : \d weather.risk_daily
