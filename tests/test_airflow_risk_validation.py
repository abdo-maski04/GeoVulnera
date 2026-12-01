"""Tests ciblés de compatibilité Airflow / scoring (`validate_risk_results`, Phase 5)."""

from __future__ import annotations

import ast
from datetime import date, timedelta
from pathlib import Path

import pytest

from tta_risk.scoring.daily import est_ligne_risque_valide, valider_resultats_risque
from tta_risk.scoring.danger import DATA_AVAILABLE, DATA_INSUFFICIENT, DATA_UNAVAILABLE
from tta_risk.scoring.score import charger_config

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
DAG_FILE = ROOT / "airflow" / "dags" / "daily_risk_dag.py"
COULEURS = charger_config()["couleurs"]


def test_valider_resultats_accepte_438_lignes_sur_3_jours_avec_statuts_mixtes():
    issued = date(2026, 11, 30)
    dates = [issued + timedelta(days=i) for i in range(3)]
    communes = [f"MA-01-000-{i:04d}" for i in range(146)]

    rows = []
    pairs = set()
    for idx, code in enumerate(communes):
        for d in dates:
            pairs.add((code, d))
            if idx % 3 == 0:
                rows.append((code, d, 0, 0, 0, "none", 1, 0, "vert", "eloignement", DATA_AVAILABLE))
            elif idx % 3 == 1:
                rows.append((code, d, None, 1, None, None, 2, None, None, None, DATA_INSUFFICIENT))
            else:
                rows.append((code, d, None, None, None, None, 3, None, None, None, DATA_UNAVAILABLE))

    report = valider_resultats_risque(rows, pairs, expected_rows=438, couleurs=COULEURS)
    assert report["valid"] is True
    assert report["stored_rows"] == 438
    assert report["invalid_rows"] == []
    assert report["missing_pairs"] == set()
    assert report["unexpected_pairs"] == set()
    assert sum(report["counts"].values()) == 438


@pytest.mark.parametrize(
    "valid_row",
    [
        ("MA-01-511-0100", date(2026, 12, 1), 0, 0, 0, "none", 1, 0, "vert", "eloignement", DATA_AVAILABLE),
        ("MA-01-051-0103", date(2026, 12, 1), 3, 1, 3, "rain", 2, 6, "rouge", "pluie", DATA_AVAILABLE),
        ("MA-01-151-0323", date(2026, 12, 1), 2, 2, 2, "both", 3, 6, "rouge", "pluie", DATA_AVAILABLE),
        ("MA-01-051-0101", date(2026, 12, 1), None, 2, None, None, 1, None, None, None, DATA_INSUFFICIENT),
        ("MA-01-051-0105", date(2026, 12, 1), None, None, None, None, 2, None, None, None, DATA_UNAVAILABLE),
        ("MA-01-051-0107", date(2026, 12, 1), None, None, None, None, None, None, None, None, DATA_UNAVAILABLE),
    ],
)
def test_est_ligne_risque_valide_cas_conformes(valid_row):
    assert est_ligne_risque_valide(valid_row, COULEURS) is True


@pytest.mark.parametrize(
    "invalid_row",
    [
        # Faux score nul sur DATA_UNAVAILABLE / DATA_INSUFFICIENT
        ("MA-01-051-0101", date(2026, 12, 1), None, None, 0, "none", 1, 0, "vert", "eloignement", DATA_UNAVAILABLE),
        ("MA-01-051-0101", date(2026, 12, 1), None, 0, None, None, 1, 0, "vert", "eloignement", DATA_INSUFFICIENT),
        ("MA-01-051-0101", date(2026, 12, 1), None, 0, 0, "none", 1, None, None, None, DATA_INSUFFICIENT),
        # DATA_AVAILABLE incomplet ou arithmetiquement faux
        ("MA-01-051-0101", date(2026, 12, 1), 0, 0, None, "none", 1, None, None, None, DATA_AVAILABLE),
        ("MA-01-051-0101", date(2026, 12, 1), 2, 0, 2, "rain", 3, 5, "rouge", "pluie", DATA_AVAILABLE),
        ("MA-01-051-0101", date(2026, 12, 1), 2, 0, 2, "rain", 3, 6, "vert", "pluie", DATA_AVAILABLE),
        ("MA-01-051-0101", date(2026, 12, 1), 2, 0, 1, "rain", 3, 3, "orange", "pluie", DATA_AVAILABLE),
        ("MA-01-051-0101", date(2026, 12, 1), 2, 0, 2, "rain", 3, 6, "rouge", "inconnu", DATA_AVAILABLE),
        # Statut inconnu ou tuple tronque
        ("MA-01-051-0101", date(2026, 12, 1), 0, 0, 0, "none", 1, 0, "vert", "eloignement", "UNKNOWN"),
        ("MA-01-051-0101", date(2026, 12, 1), 0, 0, 0, "none", 1),
    ],
)
def test_est_ligne_risque_valide_rejette_lignes_invalides(invalid_row):
    assert est_ligne_risque_valide(invalid_row, COULEURS) is False


def test_valider_resultats_detecte_lignes_manquantes_ou_inattendues():
    d = date(2026, 12, 1)
    pairs = {("MA-01-051-0101", d), ("MA-01-051-0103", d)}
    only_one = [("MA-01-051-0101", d, 0, 0, 0, "none", 1, 0, "vert", "eloignement", DATA_AVAILABLE)]

    report = valider_resultats_risque(only_one, pairs, expected_rows=2, couleurs=COULEURS)
    assert report["valid"] is False
    assert report["missing_pairs"] == {("MA-01-051-0103", d)}


def test_dag_airflow_preserve_orchestration_et_requete_data_status():
    source = DAG_FILE.read_text(encoding="utf-8")
    tree = ast.parse(source)
    assert tree is not None

    # Verification stricte que la structure, le schedule et les 5 taches sont conserves
    assert 'dag_id="daily_health_access_risk"' in source
    assert 'schedule="0 6 * * *"' in source
    for task_name in (
        "def check_prerequisites(",
        "def load_weather_forecast(",
        "def validate_forecast(",
        "def compute_daily_risk(",
        "def validate_risk_results(",
    ):
        assert task_name in source
    assert "data_status" in source
    assert "valider_resultats_risque" in source
