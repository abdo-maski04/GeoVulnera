"""Tests unitaires du calcul du score quotidien (D-018).

Aucune base, aucun reseau : on construit de petits DataFrames a la main.
"""

import pandas as pd
import pytest

from tta_risk.scoring.daily import ajouter_score, charger_temps, verifier_temps
from tta_risk.scoring.danger import (
    DATA_AVAILABLE,
    DATA_INSUFFICIENT,
    DATA_UNAVAILABLE,
    compute_danger,
)

pytestmark = pytest.mark.unit


def ligne(commune="MA-01-511-0100", rain=0, heat=0, temps=10.0):
    return {
        "commune_code": commune,
        "rain_level": rain,
        "heat_level": heat,
        "danger": max(rain, heat),
        "temps_min": temps,
    }


def scorer(**kwargs):
    return ajouter_score(pd.DataFrame([ligne(**kwargs)])).iloc[0]


def test_pluie_forte_et_commune_isolee_donnent_9_rouge():
    resultat = scorer(rain=3, temps=120.0)
    assert resultat["classe_trajet"] == 3
    assert resultat["score"] == 9
    assert resultat["niveau"] == "rouge"
    assert resultat["raison"] == "pluie"


def test_chaleur_moderee_et_trajet_moyen():
    resultat = scorer(heat=2, temps=20.0)
    assert resultat["classe_trajet"] == 2
    assert resultat["score"] == 4
    assert resultat["niveau"] == "orange"
    assert resultat["raison"] == "chaleur"


def test_sans_danger_la_raison_est_l_eloignement():
    resultat = scorer(temps=10.0)
    assert resultat["classe_trajet"] == 1
    assert resultat["score"] == 0
    assert resultat["niveau"] == "vert"
    assert resultat["raison"] == "eloignement"


def test_egalite_pluie_chaleur_l_ordre_departage_choisit_pluie():
    resultat = scorer(rain=2, heat=2, temps=10.0)
    assert resultat["danger"] == 2
    assert resultat["raison"] == "pluie"


@pytest.mark.parametrize(
    "temps,classe",
    [(0.1, 1), (14.9, 1), (15.0, 2), (45.0, 2), (45.1, 3), (120.2, 3)],
)
def test_bornes_15_45(temps, classe):
    assert scorer(temps=temps)["classe_trajet"] == classe


def test_temps_manquant_leve_une_erreur():
    with pytest.raises(ValueError):
        ajouter_score(pd.DataFrame([ligne(temps=float("nan"))]))


def test_verifier_temps_nomme_les_communes_sans_temps():
    df = pd.DataFrame([ligne(commune="A", temps=float("nan")), ligne(commune="B")])
    with pytest.raises(ValueError, match="A"):
        verifier_temps(df)


def test_verifier_temps_signale_une_colonne_manquante():
    with pytest.raises(ValueError, match="colonne manquante"):
        verifier_temps(pd.DataFrame([{"commune_code": "A"}]))


def test_personne_exposee_n_entre_pas_dans_le_score():
    # Deux communes de meme danger et meme temps : score identique, quelle que
    # soit leur population. La population est un axe separe (methodologie §4).
    deux = pd.DataFrame([ligne(commune="A", rain=2, temps=20.0),
                         ligne(commune="B", rain=2, temps=20.0)])
    resultat = ajouter_score(deux)
    assert resultat["score"].tolist() == [4, 4]


@pytest.mark.parametrize(
    "danger,temps,attendu_score,attendu_niveau",
    [
        (0, 5.0, 0, "vert"),
        (1, 5.0, 1, "jaune"),
        (1, 20.0, 2, "jaune"),
        (3, 5.0, 3, "orange"),
        (2, 20.0, 4, "orange"),
        (2, 60.0, 6, "rouge"),
        (3, 60.0, 9, "rouge"),
    ],
)
def test_coherence_sept_scores_et_niveaux(danger, temps, attendu_score, attendu_niveau):
    r = scorer(rain=danger, temps=temps)
    assert r["data_status"] == DATA_AVAILABLE
    assert r["score"] == attendu_score
    assert r["niveau"] == attendu_niveau


def test_egalite_pluie_chaleur_eloignement_respecte_d018():
    # Egalite 2/2/2 -> pluie ; egalite chaleur/eloignement 2/2 (pluie 0) -> chaleur
    r1 = scorer(rain=2, heat=2, temps=30.0)
    assert r1["raison"] == "pluie"
    r2 = scorer(rain=0, heat=2, temps=30.0)
    assert r2["raison"] == "chaleur"
    r3 = scorer(rain=0, heat=1, temps=60.0)
    assert r3["raison"] == "eloignement"


def test_propagation_danger_indisponible_et_insuffisant_au_score():
    entree = pd.DataFrame(
        [
            {
                "commune_code": "MA-01-511-0100",
                "precip_mm": 0.2,
                "tmax_c": 22.0,
                "rain_p65": 5.0,
                "rain_p80": 10.0,
                "rain_p90": 20.0,
                "heat_p65": 28.0,
                "heat_p80": 32.0,
                "heat_p90": 36.0,
                "temps_min": 5.8,
            },
            {
                "commune_code": "MA-01-051-0101",
                "precip_mm": 0.0,
                "tmax_c": 25.0,
                "rain_p65": None,
                "rain_p80": None,
                "rain_p90": None,
                "heat_p65": 28.0,
                "heat_p80": 32.0,
                "heat_p90": 36.0,
                "temps_min": 3.1,
            },
            {
                "commune_code": "MA-01-151-0323",
                "precip_mm": None,
                "tmax_c": 10.0,
                "rain_p65": 5.0,
                "rain_p80": 10.0,
                "rain_p90": 20.0,
                "heat_p65": 28.0,
                "heat_p80": 32.0,
                "heat_p90": 36.0,
                "temps_min": 120.2,
            },
        ]
    )

    dangers = compute_danger(entree)
    scored = ajouter_score(dangers)

    # Ligne 0 : donnees valides et danger nul -> score 0 vert
    assert scored.loc[0, "data_status"] == DATA_AVAILABLE
    assert scored.loc[0, "score"] == 0
    assert scored.loc[0, "niveau"] == "vert"
    assert scored.loc[0, "raison"] == "eloignement"

    # Ligne 1 : seuil pluie absent -> DATA_INSUFFICIENT, score NULL, jamais vert
    assert scored.loc[1, "data_status"] == DATA_INSUFFICIENT
    assert scored.loc[1, "classe_trajet"] == 1
    assert pd.isna(scored.loc[1, "score"])
    assert scored.loc[1, "niveau"] is None
    assert scored.loc[1, "raison"] is None

    # Ligne 2 : prevision pluie manquante -> DATA_UNAVAILABLE, score NULL, jamais vert
    assert scored.loc[2, "data_status"] == DATA_UNAVAILABLE
    assert scored.loc[2, "classe_trajet"] == 3
    assert pd.isna(scored.loc[2, "score"])
    assert scored.loc[2, "niveau"] is None
    assert scored.loc[2, "raison"] is None


def test_ajouter_score_strict_temps_false_propage_indisponibilite():
    df = pd.DataFrame([ligne(commune="A", rain=2, temps=float("nan"))])
    resultat = ajouter_score(df, strict_temps=False).iloc[0]
    assert resultat["data_status"] == DATA_UNAVAILABLE
    assert pd.isna(resultat["classe_trajet"])
    assert pd.isna(resultat["score"])
    assert resultat["niveau"] is None
    assert resultat["raison"] is None


@pytest.mark.parametrize("bad_status", ["UNKNOWN", "PARTIAL", "", None, float("nan"), pd.NA])
def test_weather_status_inconnu_ou_null_est_rejete_explicitement(bad_status):
    df = pd.DataFrame([{**ligne(commune="MA-01-511-0100", rain=0, heat=0, temps=10.0), "weather_status": bad_status}])
    with pytest.raises(ValueError, match="weather_status"):
        ajouter_score(df)


@pytest.mark.parametrize("bad_temps", [600.1, 750.0, float("inf"), float("-inf"), -1.0])
def test_verifier_temps_rejette_infini_et_sup_600(bad_temps):
    df = pd.DataFrame([ligne(commune="A", temps=bad_temps)])
    with pytest.raises(ValueError, match="temps de trajet"):
        verifier_temps(df)


def test_verifier_temps_et_charger_temps_rejettent_doublons_contradictoires(tmp_path, monkeypatch):
    # Doublons contradictoires dans verifier_temps
    df_contrad = pd.DataFrame([
        ligne(commune="MA-01-511-0100", temps=10.0),
        ligne(commune="MA-01-511-0100", temps=25.0),
    ])
    with pytest.raises(ValueError, match="Doublon"):
        verifier_temps(df_contrad)

    # Doublons identiques multi-jours acceptes (ex. J, J+1)
    df_multi = pd.DataFrame([
        ligne(commune="MA-01-511-0100", temps=10.0),
        ligne(commune="MA-01-511-0100", temps=10.0),
    ])
    verifier_temps(df_multi)

    # CSV avec doublon contradictoire rejete par charger_temps
    bad_csv = tmp_path / "bad_travel.csv"
    bad_csv.write_text(
        "commune_code,temps_min\nMA-01-511-0100,10.0\nMA-01-511-0100,45.0\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Doublon"):
        charger_temps(str(bad_csv))

    # Chemin relatif par defaut resolu meme hors racine du depot
    monkeypatch.chdir(tmp_path)
    loaded = charger_temps()
    assert len(loaded) == 146
