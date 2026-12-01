
from src.tta_risk.db.database import get_connection

conn = get_connection()
cur = conn.cursor()

cur.execute("""
    SELECT column_name, data_type
    FROM information_schema.columns
    WHERE table_schema = 'weather'
      AND table_name = 'weather_daily'
    ORDER BY ordinal_position
""")

print("Colonnes de weather.weather_daily :")
for name, data_type in cur.fetchall():
    print(f"- {name} ({data_type})")

cur.close()
conn.close()
