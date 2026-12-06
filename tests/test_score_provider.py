"""Tests du point d'accès unique au score affiché (D-021)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.score_provider import (
    COULEURS_NIVEAU,
    config_score,
    couleur_affichee,
    libelle_score,
    niveau_affiche,
    score_affiche,
)

LIGNE_GLOBALE = {"score": 6, "niveau": "rouge", "score_global": 87.3, "niveau_global": "rouge"}
LIGNE_HISTORIQUE = {"score": 6, "niveau": "rouge", "score_global": None, "niveau_global": None}
LIGNE_VIDE = {"score": None, "niveau": None, "score_global": None, "niveau_global": None}


def test_config_par_defaut():
    cfg = config_score()
    assert cfg["actif"] is True
    assert cfg["alpha"] == pytest.approx(0.40)
    assert cfg["couleurs"]["rouge"] == 85


def test_score_global_prioritaire():
    assert score_affiche(LIGNE_GLOBALE) == pytest.approx(87.3)
    assert niveau_affiche(LIGNE_GLOBALE) == "rouge"


def test_repli_sur_le_score_historique_si_global_absent():
    assert score_affiche(LIGNE_HISTORIQUE) == 6
    assert niveau_affiche(LIGNE_HISTORIQUE) == "rouge"


def test_desactivation_par_configuration():
    cfg = {**config_score(), "actif": False}
    assert score_affiche(LIGNE_GLOBALE, cfg) == 6


def test_aucun_score_affiche_indisponible():
    assert score_affiche(LIGNE_VIDE) is None
    assert niveau_affiche(LIGNE_VIDE) is None
    assert couleur_affichee(LIGNE_VIDE) == COULEURS_NIVEAU["gris"]
    assert libelle_score(LIGNE_VIDE) == "Indisponible"


def test_libelle_avec_score_global():
    assert libelle_score(LIGNE_GLOBALE) == "87,3/100 (rouge)"


def test_libelle_avec_score_historique():
    assert libelle_score(LIGNE_HISTORIQUE) == "6/9 (rouge)"


def test_couleur_suit_le_niveau():
    assert couleur_affichee(LIGNE_GLOBALE) == COULEURS_NIVEAU["rouge"]
    assert couleur_affichee({"score_global": 10.0}) == COULEURS_NIVEAU["vert"]
    assert couleur_affichee({"score_global": 60.0}) == COULEURS_NIVEAU["orange"]


#: Modules encore branchés sur le score historique. Ils sont migrés un par un
#: dans la tâche 5 (branchement de l'application sur `score_global`).
#: Ce test est un **cliquet** : la liste ne peut que rétrécir.
FICHIERS_RESTANT_A_MIGRER = {
    "app/global_risk_data.py",
    "app/pages/analytics.py",
    "app/pages/risk_map.py",
    "app/pages/weather_map.py",
    "app/weather_analytics.py",
    "app/weather_data_loader.py",
    "app/weather_pdf_report.py",
}


def test_aucune_nouvelle_page_ne_lit_le_score_historique():
    """Verrou D-021 : la migration ne peut pas régresser.

    Un fichier **hors** de `FICHIERS_RESTANT_A_MIGRER` qui lit `score`
    directement fait échouer ce test : tout nouveau code doit passer par
    `app/score_provider.py`.
    """
    interdits = re.compile(r'\[\s*["\']score["\']\s*\]|\.get\(\s*["\']score["\']')
    coupables = set()
    for chemin in sorted(Path("app").rglob("*.py")):
        if chemin.name == "score_provider.py":
            continue
        if interdits.search(chemin.read_text(encoding="utf-8")):
            coupables.add(chemin.as_posix())
    nouveaux = coupables - FICHIERS_RESTANT_A_MIGRER
    assert not nouveaux, f"nouvel accès direct au score historique : {sorted(nouveaux)}"


# ---------------------------------------------------------------------------
# Niveau 1 : calcul a la lecture, sans base ni pipeline (ni Airflow)
# ---------------------------------------------------------------------------

LIGNE_CALCULABLE = {
    "score": 6, "niveau": "rouge",
    "score_global": None, "niveau_global": None,
    "rain_level": 3, "heat_level": 0, "temps_min": 120.2,
    "data_status": "DATA_AVAILABLE",
}


def test_score_calcule_a_la_lecture_si_la_colonne_est_absente():
    from app.score_provider import score_calcule

    score, niveau, detail = score_calcule(LIGNE_CALCULABLE)
    assert score == 100.0
    assert niveau == "rouge"
    assert detail["M"] == 1.0 and detail["A"] == 1.0


def test_score_affiche_utilise_le_calcul_a_la_lecture():
    assert score_affiche(LIGNE_CALCULABLE) == 100.0
    assert niveau_affiche(LIGNE_CALCULABLE) == "rouge"
    assert libelle_score(LIGNE_CALCULABLE) == "100,0/100 (rouge)"


def test_pluie_faible_hopital_proche_reste_vert_meme_sans_colonne():
    ligne = {**LIGNE_CALCULABLE, "rain_level": 1, "temps_min": 10.0}
    assert niveau_affiche(ligne) == "vert"


def test_pas_de_score_invente_si_donnees_indisponibles():
    ligne = {**LIGNE_CALCULABLE, "data_status": "DATA_UNAVAILABLE"}
    from app.score_provider import score_calcule

    assert score_calcule(ligne) == (None, None, {})
    assert niveau_affiche(ligne) == "rouge"      # repli sur le niveau historique
    assert score_affiche(ligne) == 6             # repli sur le score historique


def test_pas_de_score_sans_temps_de_trajet():
    ligne = {**LIGNE_CALCULABLE, "temps_min": None}
    from app.score_provider import score_calcule

    assert score_calcule(ligne)[0] is None
