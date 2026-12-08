
from src.tta_risk.db.database import get_connection

conn = get_connection()
cur = conn.cursor()

query = """
SELECT
    commune_code,
    COUNT(*) AS n,
    COUNT(DISTINCT date) AS nd,
    MIN(date),
    MAX(date),
    COUNT(*) FILTER (
        WHERE precipitation_sum IS NULL
           OR temperature_2m_max IS NULL
           OR precipitation_sum::text = 'NaN'
           OR temperature_2m_max::text = 'NaN'
    ) AS invalid
FROM weather.weather_daily
GROUP BY commune_code
HAVING COUNT(*) <> 3653
    OR COUNT(DISTINCT date) <> 3653
    OR MIN(date) <> DATE '2016-01-01'
    OR MAX(date) <> DATE '2025-12-31'
    OR COUNT(*) FILTER (
        WHERE precipitation_sum IS NULL
           OR temperature_2m_max IS NULL
           OR precipitation_sum::text = 'NaN'
           OR temperature_2m_max::text = 'NaN'
    ) > 0
"""

cur.execute(query)
rows = cur.fetchall()

print("Communes invalides :", len(rows))

for row in rows:
    print(row)

cur.close()
conn.close()
