from src.tta_risk.db.database import read_weather_daily, replace_thresholds
from src.tta_risk.weather.thresholds import (
    MIN_HEAT_DAYS,
    MIN_RAIN_DAYS,
    compute_thresholds,
    summarize_thresholds_quality,
)


def main():
    weather = read_weather_daily()
    print(f"{weather['commune_code'].nunique()} communes, {len(weather)} lignes lues")

    quality = summarize_thresholds_quality(weather)
    thresholds = compute_thresholds(weather)
    print(f"{len(thresholds)} lignes de seuils calculées (attendu : 146 x 12 = 1752)")
    print(
        f"Mois sans seuil de pluie fiable (< {MIN_RAIN_DAYS} jours pluvieux) : "
        f"{thresholds['rain_p90'].isna().sum()} / {len(quality)}"
    )
    print(
        f"Mois sans seuil de chaleur fiable (< {MIN_HEAT_DAYS} jours valides) : "
        f"{thresholds['heat_p90'].isna().sum()} / {len(quality)}"
    )
    print(
        f"Lignes sans seuil pluie 3j : {thresholds['rain_3d_p90'].isna().sum()} / {len(thresholds)}"
    )
    print(
        f"Lignes sans seuil chaleur annuel : {thresholds['ann_heat_p90'].isna().sum()} / {len(thresholds)}"
    )

    n = replace_thresholds(thresholds)
    print(f"{n} lignes écrites dans weather.thresholds.")


if __name__ == "__main__":
    main()
