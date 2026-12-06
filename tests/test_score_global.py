"""Tests unitaires du score global 0–100 (D-021 / D-022).

Aucun accès base, aucun réseau : uniquement des fonctions pures.
"""

from __future__ import annotations

import math

import pytest

from src.tta_risk.scoring.score_global import (
    BORNES_DEFAUT,
    ajouter_colonnes,
    compute_score_global,
    est_manquant,
    niveau_global,
    normaliser_accessibilite,
    normaliser_danger,
    score_global,
)

# ---------------------------------------------------------------------------
# Danger météo : M = 1 - (1 - R)(1 - H)
# ---------------------------------------------------------------------------


def test_danger_nul_quand_aucun_alea():
    assert normaliser_danger(0, 0) == 0.0


def test_danger_pluie_seule_egale_r():
    assert normaliser_danger(2, 0) == pytest.approx(2 / 3)
    assert normaliser_danger(3, 0) == pytest.approx(1.0)


def test_danger_chaleur_seule_egale_h():
    assert normaliser_danger(0, 3) == pytest.approx(1.0)


def test_danger_compose_vaut_mieux_que_le_maximum():
    """Pluie 2 + chaleur 2 : la combinaison probabiliste vaut 8/9, pas 2/3."""
    assert normaliser_danger(2, 2) == pytest.approx(8 / 9)
    assert normaliser_danger(1, 1) == pytest.approx(5 / 9)


def test_danger_borne_a_un_des_qu_un_alea_est_maximal():
    assert normaliser_danger(3, 1) == pytest.approx(1.0)


def test_danger_manquant_reste_manquant_en_mode_strict():
    assert normaliser_danger(None, 2) is None
    assert normaliser_danger(2, None) is None
    assert normaliser_danger(None, None) is None


def test_danger_manquant_mode_partiel_utilise_le_disponible():
    assert normaliser_danger(None, 3, mode="partiel") == pytest.approx(1.0)
    assert normaliser_danger(3, None, mode="partiel") == pytest.approx(1.0)


def test_mode_inconnu_rejete():
    with pytest.raises(ValueError):
        normaliser_danger(None, None, mode="fantaisie")


# ---------------------------------------------------------------------------
# Accessibilité : A = (t - 1,0) / 119,2
# ---------------------------------------------------------------------------


def test_accessibilite_aux_bornes():
    assert normaliser_accessibilite(1.0) == 0.0
    assert normaliser_accessibilite(120.2) == pytest.approx(1.0)


def test_accessibilite_bornee_hors_reference():
    """Un temps hors bornes ne fait pas sortir A de [0, 1]."""
    assert normaliser_accessibilite(0.5) == 0.0
    assert normaliser_accessibilite(300.0) == 1.0


def test_accessibilite_valeur_mediane_connue():
    assert normaliser_accessibilite(60.6) == pytest.approx(0.5, abs=1e-3)


def test_accessibilite_manquante():
    assert normaliser_accessibilite(None) is None
    assert normaliser_accessibilite(float("nan")) is None


def test_bornes_incoherentes_rejetees():
    with pytest.raises(ValueError):
        normaliser_accessibilite(10, temps_min_reference=100, temps_max_reference=100)


# ---------------------------------------------------------------------------
# Score global : S = 100 * M * (0,60 + 0,40 A)
# ---------------------------------------------------------------------------


def test_score_nul_si_pas_de_danger():
    """M = 0 => S = 0, quelle que soit l'accessibilité."""
    for temps in (1.0, 45.0, 120.2):
        a = normaliser_accessibilite(temps)
        assert score_global(0.0, a) == 0.0


def test_plancher_sous_alea_maximal():
    """M = 1 et A = 0 => 60 : une ville n'est jamais à 0 pendant une tempête."""
    assert score_global(1.0, 0.0) == 60.0


def test_score_maximal_a_tamorot():
    assert score_global(1.0, 1.0) == 100.0


def test_score_borne_a_100():
    assert score_global(1.0, 1.0) == 100.0
    assert score_global(1.0, 2.0) == 100.0


def test_arrondi_evite_l_artefact_flottant():
    """100 * (1/3) * 0,60 vaut 19.999999999999996 : l'arrondi doit donner 20.0."""
    brut = 100 * (1 / 3) * 0.60
    assert brut < 20.0
    assert score_global(1 / 3, 0.0) == 20.0


def test_score_manquant_si_composante_manquante():
    assert score_global(None, 0.5) is None
    assert score_global(0.5, None) is None


def test_alpha_et_plancher_doivent_sommer_a_un():
    with pytest.raises(ValueError):
        score_global(1.0, 1.0, alpha=0.40, plancher=0.40)


def test_alpha_hors_bornes_rejete():
    with pytest.raises(ValueError):
        score_global(1.0, 1.0, alpha=1.5, plancher=-0.5)


# ---------------------------------------------------------------------------
# Couleurs (D-022)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "valeur,attendu",
    [
        (0.0, "vert"),
        (24.99, "vert"),
        (25.0, "jaune"),
        (49.99, "jaune"),
        (50.0, "orange"),
        (84.99, "orange"),
        (85.0, "rouge"),
        (100.0, "rouge"),
    ],
)
def test_bornes_de_couleur(valeur, attendu):
    assert niveau_global(valeur) == attendu


def test_plus_petite_valeur_non_nulle_reste_verte():
    """M=1/3 + trajet immédiat => 20 => vert (D-022 : vert si S < 25).

    C'est la traduction de la règle métier « pluie faible + hôpital à côté
    = pas de risque », sans effet de falaise entre 20,0 et 20,5.
    """
    assert score_global(1 / 3, 0.0) == 20.0
    assert niveau_global(20.0) == "vert"
    assert niveau_global(20.5) == "vert"
    assert niveau_global(24.99) == "vert"
    assert niveau_global(25.0) == "jaune"


def test_couleur_manquante_donne_gris():
    assert niveau_global(None) is None


def test_bornes_personnalisees():
    assert niveau_global(70.0, bornes={"rouge": 70}) == "rouge"


# ---------------------------------------------------------------------------
# Cas d'usage bout en bout
# ---------------------------------------------------------------------------


def test_pluie_faible_et_hopital_proche_reste_vert():
    """M = 1/3 et 10 min de trajet => S < 25 => vert (D-022)."""
    s, niveau, detail = compute_score_global(1, 0, 10.0)
    assert s is not None and s < 25
    assert niveau == "vert"


def test_pluie_faible_et_commune_isolee_devient_jaune():
    s, niveau, _ = compute_score_global(1, 0, 120.2)
    assert s == pytest.approx(33.33, abs=0.01)
    assert niveau == "jaune"


def test_danger_maximal_et_commune_isolee_est_rouge():
    s, niveau, _ = compute_score_global(3, 0, 120.2)
    assert s == 100.0
    assert niveau == "rouge"


def test_danger_maximal_et_ville_proche_n_est_jamais_vert():
    """M = 1 => S >= 60 : impossible d'être vert ou jaune sous aléa maximal."""
    s, niveau, _ = compute_score_global(3, 0, 1.0)
    assert s == 60.0
    assert niveau == "orange"


def test_detail_expose_les_composantes_pour_l_audit():
    _, _, detail = compute_score_global(2, 1, 45.0)
    assert set(detail) == {"R", "H", "M", "A"}
    assert detail["R"] == pytest.approx(2 / 3)
    assert detail["H"] == pytest.approx(1 / 3)


def test_temperature_seule_ne_met_pas_la_carte_en_rouge_sans_trajet_long():
    """Chaleur max + hôpital à 3 min => orange (60), pas rouge."""
    s, niveau, _ = compute_score_global(0, 3, 3.1)
    assert s is not None and 60 <= s < 85
    assert niveau == "orange"


# ---------------------------------------------------------------------------
# Intégration DataFrame
# ---------------------------------------------------------------------------


pd = pytest.importorskip("pandas")


def _df():
    return pd.DataFrame(
        {
            "commune_code": ["A", "B", "C", "D"],
            "rain_danger_score": [0, 1, 3, 2],
            "heat_danger_score": [0, 0, 0, 1],
            "temps_min": [3.1, 10.0, 120.2, 45.0],
        }
    )


def test_ajouter_colonnes_cree_les_quatre_colonnes():
    out = ajouter_colonnes(_df())
    for col in ("score_global", "niveau_global", "M", "A"):
        assert col in out.columns
    assert out["score_global"].tolist()[0] == 0.0
    assert out["niveau_global"].tolist()[2] == "rouge"


def test_ajouter_colonnes_ne_modifie_pas_l_entree():
    df = _df()
    avant = df.copy()
    ajouter_colonnes(df)
    pd.testing.assert_frame_equal(df, avant)


def test_ajouter_colonnes_refuse_les_colonnes_absentes():
    df = _df().drop(columns=["rain_danger_score"])
    with pytest.raises(ValueError):
        ajouter_colonnes(df)
    df2 = _df().drop(columns=["temps_min"])
    with pytest.raises(ValueError):
        ajouter_colonnes(df2)


def test_manquant_donne_null_jamais_zero():
    df = _df()
    df.loc[0, "heat_danger_score"] = None
    out = ajouter_colonnes(df)
    assert pd.isna(out.loc[0, "score_global"])
    assert out.loc[0, "niveau_global"] is None


def test_est_manquant_reconnait_les_cas_limites():
    assert est_manquant(None)
    assert est_manquant(float("nan"))
    assert est_manquant(float("inf"))
    assert not est_manquant(0)
    assert not est_manquant(3)
