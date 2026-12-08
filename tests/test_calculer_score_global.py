"""Tests du script autonome de calcul du score global (D-020).

Aucun acces base : on teste `construire()` sur des DataFrames.
"""

from __future__ import annotations

import pandas as pd

from scripts.calculer_score_global import construire


def _df():
    return pd.DataFrame(
        {
            "commune_code": ["A", "B", "C", "D"],
            "forecast_issued_on": ["2026-12-03"] * 4,
            "target_date": ["2026-12-03"] * 4,
            "data_status": ["DATA_AVAILABLE"] * 4,
            "rain_level": [0, 1, 3, 2],
            "heat_level": [0, 0, 0, 0],
            "danger": [0, 1, 3, 2],
            "rain_danger_score": [0, 1, 3, 2],
            "heat_danger_score": [0, 0, 0, 0],
            "score": [0, 1, 9, 6],
            "niveau": ["vert", "jaune", "rouge", "rouge"],
            "temps_min": [3.1, 10.0, 120.2, 45.0],
            "population_2024": [50_000, 8_000, 12_856, 20_000],
        }
    )


def test_construire_ajoute_les_colonnes_attendues():
    out = construire(_df(), config={})
    for colonne in ("score_global", "niveau_global", "M", "A", "population_exposee"):
        assert colonne in out.columns


def test_cas_extremes():
    out = construire(_df(), config={})
    assert out.loc[0, "score_global"] == 0.0          # temps calme
    assert out.loc[1, "score_global"] < 25.0          # pluie faible, proche -> vert
    assert out.loc[1, "niveau_global"] == "vert"
    assert out.loc[2, "score_global"] == 100.0        # Tamorot
    assert out.loc[2, "niveau_global"] == "rouge"


def test_colonnes_historiques_intactes():
    out = construire(_df(), config={})
    assert out["score"].tolist() == [0, 1, 9, 6]
    assert out["niveau"].tolist() == ["vert", "jaune", "rouge", "rouge"]


def test_population_exposee_est_une_propriete_ajoutee():
    out = construire(_df(), config={})
    # Tamorot : 12 856 hab. x 100 / 100
    assert out.loc[2, "population_exposee"] == 12_856
    # score nul -> 0 personne exposee
    assert out.loc[0, "population_exposee"] == 0
    # le score ne depend pas de la population
    assert out.loc[2, "score_global"] == 100.0


def test_lignes_indisponibles_recoivent_na():
    df = _df()
    df.loc[2, "data_status"] = "DATA_UNAVAILABLE"
    out = construire(df, config={})
    assert pd.isna(out.loc[2, "score_global"])
    assert out.loc[2, "niveau_global"] is None or pd.isna(out.loc[2, "niveau_global"])


def test_dataframe_vide_est_renvoye_tel_quel():
    df = _df().iloc[0:0]
    assert construire(df, config={}).empty


def test_ecrire_n_est_appele_qu_avec_ecrire():
    """Le script est en simulation par defaut : main() sans --ecrire n'ecrit rien."""
    import inspect

    from scripts import calculer_score_global as module

    source = inspect.getsource(module.ecrire)
    assert "UPDATE weather.risk_daily" in source
    assert "score_global = %s" in source
    # aucune autre colonne du score historique n'est mise a jour
    assert "niveau = %s" not in source


def test_fusionner_references_ne_duplique_jamais_temps_min():
    """Un CSV deja enrichi (temps_min + population) ne doit pas produire _x / _y."""
    from scripts.calculer_score_global import fusionner_references

    brut = pd.DataFrame(
        {"commune_code": ["A", "B"], "temps_min": [10.0, 90.0], "population_2024": [1000, 2000]}
    )
    references = pd.DataFrame(
        {"commune_code": ["A", "B"], "temps_min": [999.0, 999.0], "population_2024": [1, 1]}
    )
    out = fusionner_references(brut, references)
    assert list(out.columns) == ["commune_code", "temps_min", "population_2024"]
    assert out["temps_min"].tolist() == [10.0, 90.0]


def test_fusionner_references_complete_les_colonnes_absentes():
    from scripts.calculer_score_global import fusionner_references

    brut = pd.DataFrame({"commune_code": ["A", "B"], "rain_level": [3, 0]})
    references = pd.DataFrame(
        {"commune_code": ["A", "B"], "temps_min": [10.0, 90.0], "population_2024": [1000, 2000]}
    )
    out = fusionner_references(brut, references)
    assert "temps_min" in out.columns and "population_2024" in out.columns
    assert out["rain_level"].tolist() == [3, 0]


def test_calculer_score_global_requete_s_adapte_au_schema_sans_perdre_meteo_separee():
    from scripts.calculer_score_global import construire_requete_lecture

    sql_legacy = construire_requete_lecture({"score", "niveau"})
    assert "NULL::SMALLINT AS rain_danger_score" in sql_legacy
    assert "NULL::SMALLINT AS heat_danger_score" in sql_legacy

    sql_migrated = construire_requete_lecture(
        {"score", "niveau", "rain_danger_score", "heat_danger_score", "rain_status", "heat_status"}
    )
    assert "r.rain_danger_score" in sql_migrated
    assert "r.heat_danger_score" in sql_migrated

    # Vérifie que construire() n'écrase pas rain_danger_score par rain_level quand rain_status existe
    df = pd.DataFrame(
        {
            "commune_code": ["A", "B"],
            "data_status": ["DATA_AVAILABLE", "DATA_INSUFFICIENT"],
            "rain_level": [0, 3],
            "heat_level": [3, 0],
            "rain_danger_score": [3, None],
            "heat_danger_score": [0, 2],
            "rain_status": ["DATA_AVAILABLE", "DATA_UNAVAILABLE"],
            "heat_status": ["DATA_AVAILABLE", "DATA_AVAILABLE"],
            "temps_min": [120.2, 120.2],
            "population_2024": [10_000, 10_000],
        }
    )
    out = construire(df, config={})
    assert out.loc[0, "score_global"] == 100.0
    assert pd.isna(out.loc[1, "score_global"])  # rain_status=DATA_UNAVAILABLE ne doit pas retomber sur rain_level=3
