"""Tests de l'exposition demographique (axe separe, D-020)."""

from __future__ import annotations

import pandas as pd
import pytest

from src.tta_risk.scoring.exposition import (
    ajouter_exposition,
    population_exposee,
    total_expose,
)


def test_population_exposee_proportionnelle_au_score():
    assert population_exposee(10_000, 100.0) == 10_000
    assert population_exposee(10_000, 50.0) == 5_000
    assert population_exposee(10_000, 25.0) == 2_500


def test_score_nul_donne_zero_personne_exposee():
    assert population_exposee(50_000, 0.0) == 0


def test_score_manquant_ne_donne_jamais_zero_mais_none():
    assert population_exposee(50_000, None) is None
    assert population_exposee(50_000, float("nan")) is None


def test_population_manquante_donne_none():
    assert population_exposee(None, 87.0) is None
    assert population_exposee(0, 87.0) is None


def test_arrondi_a_l_entier():
    assert population_exposee(3_333, 33.33) == 1_111


def test_la_population_n_entre_pas_dans_le_score():
    """Verrou D-020 : le score ne doit pas dependre de la population."""
    from src.tta_risk.scoring.score_global import compute_score_global

    petit = compute_score_global(3, 0, 120.2)
    # meme danger, meme temps => meme score, quelle que soit la population
    assert petit[0] == 100.0
    assert population_exposee(2_099, petit[0]) == 2_099
    assert population_exposee(1_275_428, petit[0]) == 1_275_428


def test_ajouter_exposition_cree_la_colonne():
    df = pd.DataFrame(
        {
            "commune_code": ["A", "B"],
            "population_2024": [10_000, 2_000],
            "score_global": [87.5, 0.0],
        }
    )
    out = ajouter_exposition(df)
    assert out["population_exposee"].tolist() == [8_750, 0]
    assert "score_global" in out.columns
    assert out["score_global"].tolist() == [87.5, 0.0]


def test_ajouter_exposition_ne_modifie_pas_l_entree():
    df = pd.DataFrame({"population_2024": [1_000], "score_global": [50.0]})
    avant = df.copy()
    ajouter_exposition(df)
    pd.testing.assert_frame_equal(df, avant)


def test_ajouter_exposition_rejette_les_colonnes_absentes():
    with pytest.raises(ValueError):
        ajouter_exposition(pd.DataFrame({"score_global": [10.0]}))
    with pytest.raises(ValueError):
        ajouter_exposition(pd.DataFrame({"population_2024": [1_000]}))


def test_total_expose():
    df = pd.DataFrame({"population_exposee": [8_750, 0, 1_250]})
    assert total_expose(df) == 10_000
    assert total_expose(pd.DataFrame({"x": [1]})) == 0
