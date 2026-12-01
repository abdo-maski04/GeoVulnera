
from src.tta_risk.db.database import get_connection

conn = get_connection()
cur = conn.cursor()

query = """
SELECT
    COUNT(*) AS total,
    COUNT(*) FILTER (
        WHERE rain_p65 IS NULL OR rain_p65::text = 'NaN'
    ) AS missing_rain_p65,
    COUNT(*) FILTER (
        WHERE rain_p80 IS NULL OR rain_p80::text = 'NaN'
    ) AS missing_rain_p80,
    COUNT(*) FILTER (
        WHERE rain_p90 IS NULL OR rain_p90::text = 'NaN'
    ) AS missing_rain_p90,
    COUNT(*) FILTER (
        WHERE heat_p65 IS NULL OR heat_p65::text = 'NaN'
    ) AS missing_heat_p65,
    COUNT(*) FILTER (
        WHERE heat_p80 IS NULL OR heat_p80::text = 'NaN'
    ) AS missing_heat_p80,
    COUNT(*) FILTER (
        WHERE heat_p90 IS NULL OR heat_p90::text = 'NaN'
    ) AS missing_heat_p90,
    COUNT(*) FILTER (
        WHERE (rain_p65 IS NULL OR rain_p65::text = 'NaN')
          AND (rain_p80 IS NULL OR rain_p80::text = 'NaN')
          AND (rain_p90 IS NULL OR rain_p90::text = 'NaN')
    ) AS no_rain_threshold,
    COUNT(*) FILTER (
        WHERE (heat_p65 IS NULL OR heat_p65::text = 'NaN')
          AND (heat_p80 IS NULL OR heat_p80::text = 'NaN')
          AND (heat_p90 IS NULL OR heat_p90::text = 'NaN')
    ) AS no_heat_threshold
FROM weather.thresholds
"""

cur.execute(query)
row = cur.fetchone()

labels = [
    "Total",
    "Rain P65 absent",
    "Rain P80 absent",
    "Rain P90 absent",
    "Heat P65 absent",
    "Heat P80 absent",
    "Heat P90 absent",
    "Mois sans aucun seuil pluie",
    "Mois sans aucun seuil chaleur",
]

for label, value in zip(labels, row):
    print(f"{label}: {value}")

cur.close()
conn.close()
