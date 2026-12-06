"""T2 — branche le score sur weather.risk_daily (erreurs 1 et 2 du volet A).

Ce script ecrit 7 fichiers, et rien d'autre :

  1. sql/init.sql                     : les 4 colonnes du score dans la table
  2. sql/migrate_score.sql            : NOUVEAU — migration pour la base deja creee
  3. src/tta_risk/scoring/daily.py    : NOUVEAU — ajoute le score aux lignes
  4. src/tta_risk/db/database.py      : INSERT et conversion sur 13 colonnes
  5. scripts/run_risk_daily.py        : joint les temps de trajet et calcule le score
  6. tests/test_daily_score.py        : NOUVEAU — 7 tests unitaires
  7. docs/data_dictionary.md          : §6, les 4 colonnes passent de "a venir" a "livrees"

Prerequis : etre sur la branche qui contient le dictionnaire v1.1 (fix/A-docs-alignement).
Le script refuse de s'executer sinon.

Utilisation, depuis la racine du depot :

    python scripts/t2_score_en_base.py

Ensuite, dans l'ordre : la migration SQL, les tests, puis le run.
Le script ne touche a aucune base : c'est toi qui lances la migration.
"""

from __future__ import annotations

import sys
from pathlib import Path

RACINE = Path.cwd()

# ---------------------------------------------------------------------------
# 1. sql/init.sql : les 4 colonnes (installation neuve)
# ---------------------------------------------------------------------------

AVANT_INIT = "    dominant            TEXT     NOT NULL CHECK (dominant IN ('rain', 'heat', 'both', 'none')),\n"
APRES_INIT = AVANT_INIT + (
    "    classe_trajet       SMALLINT          CHECK (classe_trajet BETWEEN 1 AND 3),\n"
    "    score               SMALLINT          CHECK (score IN (0, 1, 2, 3, 4, 6, 9)),\n"
    "    niveau              TEXT              CHECK (niveau IN ('vert', 'jaune', 'orange', 'rouge')),\n"
    "    raison              TEXT              CHECK (raison IN ('pluie', 'chaleur', 'eloignement')),\n"
)

# ---------------------------------------------------------------------------
# 2. sql/migrate_score.sql : la meme chose, pour la base deja existante
# ---------------------------------------------------------------------------

MIGRATION = """-- Migration : ajoute les 4 colonnes du score a weather.risk_daily (D-018).
--
-- A lancer UNE SEULE FOIS sur une base existante, depuis la racine du depot :
--   docker exec -i postgres_tta_risk psql -U user -d tta_risk < sql\\migrate_score.sql
--
-- Une installation neuve n'en a pas besoin : sql/init.sql contient deja les colonnes.

ALTER TABLE weather.risk_daily
    ADD COLUMN IF NOT EXISTS classe_trajet SMALLINT,
    ADD COLUMN IF NOT EXISTS score         SMALLINT,
    ADD COLUMN IF NOT EXISTS niveau        TEXT,
    ADD COLUMN IF NOT EXISTS raison        TEXT;

ALTER TABLE weather.risk_daily
    DROP CONSTRAINT IF EXISTS risk_daily_classe_trajet_check,
    ADD  CONSTRAINT risk_daily_classe_trajet_check CHECK (classe_trajet BETWEEN 1 AND 3),
    DROP CONSTRAINT IF EXISTS risk_daily_score_check,
    ADD  CONSTRAINT risk_daily_score_check CHECK (score IN (0, 1, 2, 3, 4, 6, 9)),
    DROP CONSTRAINT IF EXISTS risk_daily_niveau_check,
    ADD  CONSTRAINT risk_daily_niveau_check CHECK (niveau IN ('vert', 'jaune', 'orange', 'rouge')),
    DROP CONSTRAINT IF EXISTS risk_daily_raison_check,
    ADD  CONSTRAINT risk_daily_raison_check CHECK (raison IN ('pluie', 'chaleur', 'eloignement'));

\\echo Migration terminee. Verifie avec : \\d weather.risk_daily
"""

# ---------------------------------------------------------------------------
# 3. src/tta_risk/scoring/daily.py : le coeur du calcul
# ---------------------------------------------------------------------------

DAILY = '''"""Ajoute le score aux lignes de danger quotidien (module A, decision D-018).

Entree : un DataFrame contenant, pour chaque commune et chaque jour vise,
`rain_level`, `heat_level` et `danger` (produits par `danger.py`), plus le temps
de trajet `temps_min`.

Sortie : le meme DataFrame avec quatre colonnes de plus :

    classe_trajet   1 (moins de 15 min) / 2 (15 a 45 min) / 3 (plus de 45 min)
    score           danger x classe_trajet -> 0, 1, 2, 3, 4, 6, 9
    niveau          vert / jaune / orange / rouge
    raison          pluie / chaleur / eloignement  (facteur affiche, D-018)

Aucune base de donnees, aucun appel reseau : ce module est testable en unitaire.
"""

from __future__ import annotations

import pandas as pd

from .score import DEFAUTS, charger_config, classe_trajet, couleur, raison, score

CHEMIN_TRAJET = "data/processed/travel_time_TTA_2024.csv"
COLONNES_REQUISES = ("commune_code", "rain_level", "heat_level", "danger", "temps_min")


def charger_temps(chemin: str = CHEMIN_TRAJET) -> pd.DataFrame:
    """Deux colonnes : `commune_code` (texte) et `temps_min` (minutes)."""
    temps = pd.read_csv(
        chemin,
        usecols=["commune_code", "temps_min"],
        dtype={"commune_code": str},
    )
    return temps.drop_duplicates(subset="commune_code")


def verifier_temps(df: pd.DataFrame) -> None:
    """Leve ValueError si une commune n'a pas de temps de trajet.

    On ne fabrique pas une classe de trajet : une commune sans temps est une
    erreur de donnees, pas un cas normal.
    """
    for colonne in COLONNES_REQUISES:
        if colonne not in df.columns:
            raise ValueError(f"colonne manquante : {colonne}")
    manquantes = sorted(set(df.loc[df["temps_min"].isna(), "commune_code"]))
    if manquantes:
        raise ValueError(
            f"{len(manquantes)} commune(s) sans temps de trajet : " + ", ".join(manquantes)
        )


def ajouter_score(df: pd.DataFrame, config: dict | None = None) -> pd.DataFrame:
    """Ajoute `classe_trajet`, `score`, `niveau` et `raison` au DataFrame."""
    if config is None:
        config = charger_config()
    bornes = config.get("bornes_trajet", DEFAUTS["bornes_trajet"])
    couleurs = config.get("couleurs", DEFAUTS["couleurs"])

    resultat = df.copy()
    classes: list[int] = []
    valeurs: list[int] = []
    niveaux: list[str] = []
    raisons: list[str] = []

    for ligne in resultat.itertuples(index=False):
        classe = classe_trajet(ligne.temps_min, bornes)
        valeur = score(int(ligne.danger), classe)
        classes.append(classe)
        valeurs.append(valeur)
        niveaux.append(couleur(valeur, couleurs))
        raisons.append(raison(int(ligne.rain_level), int(ligne.heat_level), classe))

    resultat["classe_trajet"] = classes
    resultat["score"] = valeurs
    resultat["niveau"] = niveaux
    resultat["raison"] = raisons
    return resultat
'''

# ---------------------------------------------------------------------------
# 4. database.py : INSERT et conversion sur 13 colonnes
# ---------------------------------------------------------------------------

AVANT_QUERY = '''upsert_risk_query = """
INSERT INTO weather.risk_daily
    (commune_code, forecast_issued_on, target_date, precip_mm, tmax_c,
     rain_level, heat_level, danger, dominant)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (commune_code, forecast_issued_on, target_date) DO UPDATE
SET precip_mm   = EXCLUDED.precip_mm,
    tmax_c      = EXCLUDED.tmax_c,
    rain_level  = EXCLUDED.rain_level,
    heat_level  = EXCLUDED.heat_level,
    danger      = EXCLUDED.danger,
    dominant    = EXCLUDED.dominant,
    computed_at = now();
"""
'''

APRES_QUERY = '''COLONNES_RISK = (
    "commune_code", "forecast_issued_on", "target_date", "precip_mm", "tmax_c",
    "rain_level", "heat_level", "danger", "dominant",
    "classe_trajet", "score", "niveau", "raison",
)

upsert_risk_query = """
INSERT INTO weather.risk_daily
    (commune_code, forecast_issued_on, target_date, precip_mm, tmax_c,
     rain_level, heat_level, danger, dominant,
     classe_trajet, score, niveau, raison)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (commune_code, forecast_issued_on, target_date) DO UPDATE
SET precip_mm     = EXCLUDED.precip_mm,
    tmax_c        = EXCLUDED.tmax_c,
    rain_level    = EXCLUDED.rain_level,
    heat_level    = EXCLUDED.heat_level,
    danger        = EXCLUDED.danger,
    dominant      = EXCLUDED.dominant,
    classe_trajet = EXCLUDED.classe_trajet,
    score         = EXCLUDED.score,
    niveau        = EXCLUDED.niveau,
    raison        = EXCLUDED.raison,
    computed_at   = now();
"""
'''

AVANT_CONVERT = """def convert_risk_df_to_rows(df):
    # NaN pandas -> None, et types numpy -> types Python (psycopg)
    clean = df.astype(object).where(df.notna(), None)
    return list(
        clean[["commune_code", "forecast_issued_on", "target_date",
               "precip_mm", "tmax_c",
               "rain_level", "heat_level", "danger", "dominant"]]
        .itertuples(index=False, name=None)
    )
"""

APRES_CONVERT = """def convert_risk_df_to_rows(df):
    # NaN pandas -> None, et types numpy -> types Python (psycopg)
    # Les colonnes absentes du DataFrame (anciens tests) sont remplies a None :
    # le nombre de valeurs reste 13, donc l'ordre de l'INSERT est respecte.
    complet = df.copy()
    for colonne in COLONNES_RISK:
        if colonne not in complet.columns:
            complet[colonne] = None
    clean = complet.astype(object).where(complet.notna(), None)
    return list(clean[list(COLONNES_RISK)].itertuples(index=False, name=None))
"""

# ---------------------------------------------------------------------------
# 5. run_risk_daily.py : joindre les temps et calculer le score
# ---------------------------------------------------------------------------

AVANT_IMPORT = "from src.tta_risk.scoring.danger import compute_danger\n"
APRES_IMPORT = (
    "from src.tta_risk.scoring.daily import ajouter_score, charger_temps, verifier_temps\n"
    "from src.tta_risk.scoring.danger import compute_danger\n"
)

AVANT_RUN = """    result = compute_danger(df)
    n = load_risk_rows(convert_risk_df_to_rows(result))

    print(f"{n} lignes écrites dans weather.risk_daily (prévisions du {issued_on})")
    print(result["danger"].value_counts().sort_index().to_string())
    return n
"""

APRES_RUN = """    result = compute_danger(df)

    # Le score a besoin du temps de trajet de chaque commune (D-015 : 15 / 45 min).
    result = result.merge(
        charger_temps(), on="commune_code", how="left", validate="many_to_one"
    )
    verifier_temps(result)
    result = ajouter_score(result)

    n = load_risk_rows(convert_risk_df_to_rows(result))

    print(f"{n} lignes écrites dans weather.risk_daily (prévisions du {issued_on})")
    print("danger (0-3) :")
    print(result["danger"].value_counts().sort_index().to_string())
    print("score (0,1,2,3,4,6,9) :")
    print(result["score"].value_counts().sort_index().to_string())
    print("niveau :")
    print(result["niveau"].value_counts().to_string())
    print("raison :")
    print(result["raison"].value_counts().to_string())
    return n
"""

# ---------------------------------------------------------------------------
# 6. tests/test_daily_score.py
# ---------------------------------------------------------------------------

TESTS = '''"""Tests unitaires du calcul du score quotidien (D-018).

Aucune base, aucun reseau : on construit de petits DataFrames a la main.
"""

import pandas as pd
import pytest

from tta_risk.scoring.daily import ajouter_score, verifier_temps

pytestmark = pytest.mark.unit


def ligne(commune="MA-01-511-0103", rain=0, heat=0, temps=10.0):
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
'''

# ---------------------------------------------------------------------------
# 7. Dictionnaire §6 : les 4 colonnes deviennent reelles
# ---------------------------------------------------------------------------

AVANT_DICO_NOTE = """> Les quatre colonnes suivantes seront ajoutées par le module de scoring (décision D-018) :
> `classe_trajet` (1-3), `score` (0, 1, 2, 3, 4, 6, 9), `niveau` (`vert` / `jaune` / `orange` / `rouge`)
> et `raison` (`pluie` / `chaleur` / `eloignement`).
> **`raison` est le facteur affiché ; `dominant` ne parle que de météo.** Les deux colonnes coexistent,
> aucune ne remplace l'autre.
"""

AVANT_DICO_LIGNE = (
    "| `dominant` | texte | — | `CALCULE` | Météo dominante **uniquement** : `rain` / `heat` / "
    "`both` / `none`. Ne vaut jamais `eloignement` (D-018). |\n"
)

APRES_DICO_LIGNE = AVANT_DICO_LIGNE + (
    "| `classe_trajet` | petit entier | 1-3 | `CALCULE` | 1 = moins de 15 min, 2 = de 15 à 45 min, "
    "3 = plus de 45 min (D-015). Vient de `travel_time_TTA_2024.csv`. |\n"
    "| `score` | petit entier | 0-9 | `CALCULE` | `danger × classe_trajet` → 0, 1, 2, 3, 4, 6, 9. "
    "**Score ordinal, pas une probabilité.** |\n"
    "| `niveau` | texte | — | `CALCULE` | `vert` (0) / `jaune` (1-2) / `orange` (3-4) / "
    "`rouge` (6-9). |\n"
    "| `raison` | texte | — | `CALCULE` | Facteur **affiché** : `pluie` / `chaleur` / "
    "`eloignement`. Départage : pluie, puis chaleur, puis éloignement. Voir D-018. |\n"
)

# ---------------------------------------------------------------------------
# Outils
# ---------------------------------------------------------------------------


def lire(chemin: str) -> str:
    fichier = RACINE / chemin
    if not fichier.is_file():
        sys.exit(
            f"ERREUR : {chemin} introuvable.\n"
            "Lance ce script depuis la racine du depot (le dossier qui contient README.md)."
        )
    return fichier.read_text(encoding="utf-8")


def remplacer(texte: str, avant: str, apres: str, etiquette: str) -> str:
    if avant not in texte:
        sys.exit(
            f"ERREUR : repere introuvable -> {etiquette}.\n"
            "Rien n'a ete ecrit. Verifie que tu es bien sur la branche fix/A-docs-alignement."
        )
    return texte.replace(avant, apres, 1)


def main() -> None:
    print("t2_score_en_base v1")

    ecritures: list[tuple[str, str]] = []

    # Garde-fou : le dictionnaire doit etre la version 1.1
    dico = lire("docs/data_dictionary.md")
    if "Version 1.1" not in dico:
        sys.exit(
            "ERREUR : le dictionnaire n'est pas en version 1.1.\n"
            "Ce script suppose la branche fix/A-docs-alignement.\n"
            "  git checkout fix/A-docs-alignement\n"
            "  git pull\n"
            "  git checkout -b feat/A-score-risk-daily\n"
            "Rien n'a ete ecrit."
        )

    # --- 1. init.sql ------------------------------------------------------
    init_sql = lire("sql/init.sql")
    if "classe_trajet" in init_sql:
        print("Info : sql/init.sql contient deja les colonnes du score.")
    else:
        init_sql = remplacer(init_sql, AVANT_INIT, APRES_INIT, "sql/init.sql : table risk_daily")
        ecritures.append(("sql/init.sql", init_sql))

    # --- 2. migration SQL --------------------------------------------------
    if (RACINE / "sql/migrate_score.sql").is_file():
        print("Info : sql/migrate_score.sql existe deja.")
    else:
        ecritures.append(("sql/migrate_score.sql", MIGRATION))

    # --- 3. module daily.py ------------------------------------------------
    if (RACINE / "src/tta_risk/scoring/daily.py").is_file():
        print("Info : src/tta_risk/scoring/daily.py existe deja.")
    else:
        ecritures.append(("src/tta_risk/scoring/daily.py", DAILY))

    # --- 4. database.py ----------------------------------------------------
    base = lire("src/tta_risk/db/database.py")
    if "COLONNES_RISK" in base:
        print("Info : database.py gere deja les 13 colonnes.")
    else:
        base = remplacer(base, AVANT_QUERY, APRES_QUERY, "database.py : requete upsert")
        base = remplacer(base, AVANT_CONVERT, APRES_CONVERT, "database.py : conversion")
        ecritures.append(("src/tta_risk/db/database.py", base))

    # --- 5. run_risk_daily.py ----------------------------------------------
    run_py = lire("scripts/run_risk_daily.py")
    if "ajouter_score" in run_py:
        print("Info : run_risk_daily.py calcule deja le score.")
    else:
        run_py = remplacer(run_py, AVANT_IMPORT, APRES_IMPORT, "run_risk_daily.py : import")
        run_py = remplacer(run_py, AVANT_RUN, APRES_RUN, "run_risk_daily.py : etapes du run")
        ecritures.append(("scripts/run_risk_daily.py", run_py))

    # --- 6. tests ----------------------------------------------------------
    if (RACINE / "tests/test_daily_score.py").is_file():
        print("Info : tests/test_daily_score.py existe deja.")
    else:
        ecritures.append(("tests/test_daily_score.py", TESTS))

    # --- 7. dictionnaire ---------------------------------------------------
    if "| `raison` | texte | — | `CALCULE` | Facteur" in dico:
        print("Info : le dictionnaire documente deja les 4 colonnes.")
    else:
        dico = remplacer(dico, AVANT_DICO_LIGNE, APRES_DICO_LIGNE, "dico : lignes du score")
        dico = remplacer(dico, AVANT_DICO_NOTE, "", "dico : note 'a ajouter'")
        ecritures.append(("docs/data_dictionary.md", dico))

    # --- Ecriture ----------------------------------------------------------
    if not ecritures:
        print("Rien a faire : tout est deja en place.")
        return

    for chemin, contenu in ecritures:
        (RACINE / chemin).write_text(contenu, encoding="utf-8")
        print(f"OK   {chemin}")

    print()
    print(f"{len(ecritures)} fichier(s) ecrit(s).")
    print()
    print("Etapes suivantes, dans cet ordre :")
    print("  1. python -m pytest -q tests/test_daily_score.py")
    print("  2. docker exec -i postgres_tta_risk psql -U user -d tta_risk < sql/migrate_score.sql")
    print("  3. python scripts/run_risk_daily.py")


if __name__ == "__main__":
    main()
