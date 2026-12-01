"""Tests unitaires du module de scoring (aucune base, aucun reseau)."""

import sys
import types

import pytest

from tta_risk.scoring.danger import DATA_AVAILABLE, DATA_INSUFFICIENT, DATA_UNAVAILABLE
from tta_risk.scoring.score import (
    DEFAUTS,
    charger_config,
    classe_trajet,
    couleur,
    est_manquant,
    niveau,
    personnes_exposees,
    raison,
    score,
    scorer_commune,
    scorer_commune_strict,
    seuils_complets,
)

pytestmark = pytest.mark.unit

SEUILS = (12.0, 20.0, 30.0)          # p65, p80, p90


# --------------------------------------------------------------- etape 1 : danger

def test_sous_le_premier_seuil_donne_zero():
    assert niveau(5.0, SEUILS) == 0


def test_egal_au_premier_seuil_donne_un():
    assert niveau(12.0, SEUILS) == 1


def test_entre_p65_et_p80_donne_un():
    assert niveau(15.0, SEUILS) == 1


def test_egal_au_deuxieme_seuil_donne_deux():
    assert niveau(20.0, SEUILS) == 2


def test_egal_au_troisieme_seuil_donne_trois():
    assert niveau(30.0, SEUILS) == 3


def test_tres_au_dessus_donne_trois():
    assert niveau(80.0, SEUILS) == 3


def test_seuil_absent_donne_zero():
    assert niveau(50.0, (None, None, None)) == 0


def test_valeur_absente_donne_zero():
    assert niveau(None, SEUILS) == 0


# --------------------------------------------------------------- etape 2 : trajet

@pytest.mark.parametrize("temps,classe", [
    (0.5, 1), (10.0, 1), (14.9, 1),
    (15.0, 2), (30.0, 2), (45.0, 2),
    (45.1, 3), (77.7, 3),
])
def test_classes_de_trajet(temps, classe):
    assert classe_trajet(temps) == classe


def test_classe_jamais_nulle_et_erreur_si_inconnu():
    with pytest.raises(ValueError):
        classe_trajet(None)


# --------------------------------------------------------------- etape 3 : score

@pytest.mark.parametrize("danger,classe,attendu", [
    (0, 3, 0), (1, 1, 1), (1, 3, 3), (2, 2, 4), (2, 3, 6), (3, 3, 9),
])
def test_produit_danger_par_classe(danger, classe, attendu):
    assert score(danger, classe) == attendu


def test_les_scores_impossibles_sont_refuses():
    with pytest.raises(ValueError):
        score(4, 1)
    with pytest.raises(ValueError):
        score(1, 0)


# --------------------------------------------------------------- etape 4 : couleur

@pytest.mark.parametrize("valeur,attendu", [
    (0, "vert"), (1, "jaune"), (2, "jaune"), (3, "orange"),
    (4, "orange"), (6, "rouge"), (9, "rouge"),
])
def test_couleurs(valeur, attendu):
    assert couleur(valeur) == attendu


def test_couleur_impossible():
    with pytest.raises(ValueError):
        couleur(5)


# --------------------------------------------------------------- raison et population

def test_raison_pluie_quand_elle_domine():
    assert raison(3, 1, 2) == "pluie"


def test_raison_chaleur_quand_elle_domine():
    assert raison(1, 3, 2) == "chaleur"


def test_raison_eloignement_quand_il_domine():
    assert raison(1, 1, 3) == "eloignement"


def test_egalite_pluie_avant_chaleur():
    assert raison(3, 3, 1) == "pluie"


def test_egalite_pluie_avant_eloignement():
    assert raison(3, 1, 3) == "pluie"


def test_population_seulement_si_rouge():
    assert personnes_exposees(300000, "rouge") == 300000
    assert personnes_exposees(300000, "orange") == 0


# --------------------------------------------------------------- cas complet

def test_commune_pluvieuse_et_isolee_donne_rouge():
    resultat = scorer_commune(
        pluie_mm=45.0, tmax_c=25.0, temps_min=60.0, population=25000,
        seuils_pluie=SEUILS, seuils_chaleur=(30.0, 34.0, 38.0),
    )
    assert resultat["danger_meteo"] == 3
    assert resultat["classe_trajet"] == 3
    assert resultat["score"] == 9
    assert resultat["niveau"] == "rouge"
    assert resultat["raison"] == "pluie"
    assert resultat["personnes_exposees"] == 25000


def test_commune_par_beau_temps_reste_verte_meme_isolee():
    resultat = scorer_commune(
        pluie_mm=1.0, tmax_c=22.0, temps_min=90.0, population=800,
        seuils_pluie=SEUILS, seuils_chaleur=(30.0, 34.0, 38.0),
    )
    assert resultat["danger_meteo"] == 0
    assert resultat["score"] == 0
    assert resultat["niveau"] == "vert"
    assert resultat["raison"] == "eloignement"
    assert resultat["personnes_exposees"] == 0


def test_commune_proche_sous_la_pluie_reste_jaune():
    resultat = scorer_commune(
        pluie_mm=45.0, tmax_c=22.0, temps_min=8.0,
        seuils_pluie=SEUILS, seuils_chaleur=(30.0, 34.0, 38.0),
    )
    assert resultat["danger_meteo"] == 3
    assert resultat["score"] == 3
    assert resultat["niveau"] == "orange"


def test_validation_stricte_entrees_score():
    assert est_manquant(None) is True
    assert est_manquant(float("nan")) is True
    assert est_manquant(float("inf")) is True
    assert seuils_complets(SEUILS) is True
    assert seuils_complets((12.0, None, 30.0)) is False
    assert seuils_complets((20.0, 10.0, 30.0)) is False

    with pytest.raises(ValueError):
        classe_trajet(-1.0)
    with pytest.raises(ValueError):
        score(None, 2)
    with pytest.raises(ValueError):
        couleur(None)
    assert personnes_exposees(10000, None) == 0


def test_scorer_commune_strict_distingue_nul_valide_et_indisponible():
    ok_nul = scorer_commune_strict(
        pluie_mm=0.2,
        tmax_c=20.0,
        temps_min=60.0,
        population=15000,
        seuils_pluie=SEUILS,
        seuils_chaleur=(30.0, 34.0, 38.0),
    )
    assert ok_nul["data_status"] == DATA_AVAILABLE
    assert ok_nul["score"] == 0
    assert ok_nul["niveau"] == "vert"
    assert ok_nul["raison"] == "eloignement"

    manque_seuil = scorer_commune_strict(
        pluie_mm=0.0,
        tmax_c=25.0,
        temps_min=60.0,
        population=15000,
        seuils_pluie=(None, None, None),
        seuils_chaleur=(30.0, 34.0, 38.0),
    )
    assert manque_seuil["data_status"] == DATA_INSUFFICIENT
    assert manque_seuil["score"] is None
    assert manque_seuil["niveau"] is None
    assert manque_seuil["raison"] is None

    manque_meteo = scorer_commune_strict(
        pluie_mm=None,
        tmax_c=25.0,
        temps_min=60.0,
        seuils_pluie=SEUILS,
        seuils_chaleur=(30.0, 34.0, 38.0),
    )
    assert manque_meteo["data_status"] == DATA_UNAVAILABLE
    assert manque_meteo["score"] is None
    assert manque_meteo["niveau"] is None


def test_charger_config_yaml_vide_mal_forme_et_hors_racine(tmp_path, monkeypatch):
    class FakeYAMLError(Exception):
        pass

    def make_fake_yaml(loader):
        return types.SimpleNamespace(YAMLError=FakeYAMLError, safe_load=loader)

    # 1. YAML vide -> safe_load renvoie None -> retourne copie propre de DEFAUTS
    empty_yaml = tmp_path / "empty.yaml"
    empty_yaml.write_text("# commentaires uniquement\n", encoding="utf-8")
    monkeypatch.setitem(sys.modules, "yaml", make_fake_yaml(lambda _f: None))
    cfg_empty = charger_config(str(empty_yaml))
    assert isinstance(cfg_empty, dict)
    assert cfg_empty == DEFAUTS
    assert cfg_empty is not DEFAUTS

    # 2. YAML mal forme -> YAMLError interceptee et convertie en ValueError
    bad_yaml = tmp_path / "bad.yaml"
    bad_yaml.write_text("couleurs:\n  vert: [0\n", encoding="utf-8")

    def raise_yaml_error(_f):
        raise FakeYAMLError("syntax error")

    monkeypatch.setitem(sys.modules, "yaml", make_fake_yaml(raise_yaml_error))
    with pytest.raises(ValueError, match="YAML"):
        charger_config(str(bad_yaml))

    # 3. YAML non-dictionnaire -> ValueError explicite
    list_yaml = tmp_path / "list.yaml"
    list_yaml.write_text("- item1\n- item2\n", encoding="utf-8")
    monkeypatch.setitem(sys.modules, "yaml", make_fake_yaml(lambda _f: ["item1", "item2"]))
    with pytest.raises(ValueError, match="dictionnaire"):
        charger_config(str(list_yaml))

    # 4. Resolution du chemin par defaut et relatif depuis un autre CWD
    monkeypatch.setitem(
        sys.modules,
        "yaml",
        make_fake_yaml(lambda _f: {"bornes_trajet": {"classe_1_max_min": 15, "classe_2_max_min": 45}}),
    )
    monkeypatch.chdir(tmp_path)
    cfg_default = charger_config()
    cfg_rel = charger_config("config/scoring_config.yaml")
    assert cfg_default["couleurs"] == DEFAUTS["couleurs"]
    assert cfg_rel["bornes_trajet"]["classe_1_max_min"] == 15

