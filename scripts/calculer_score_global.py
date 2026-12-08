"""Remplit `weather.risk_daily.score_global` et `niveau_global` — D-020.

Script **AUTONOME** : il n'est appelé ni par Airflow, ni par `run_risk_daily.py`.
Le pipeline quotidien n'est donc pas modifié ; on ajoute seulement une étape
que l'on peut lancer quand on veut (ou brancher plus tard sur un DAG séparé).

Usage (depuis la racine du depot) :

    python scripts\\calculer_score_global.py                    # simulation, n'ecrit rien
    python scripts\\calculer_score_global.py --ecrire           # ecrit en base
    python scripts\\calculer_score_global.py --date 2026-12-03 --ecrire
    python scripts\\calculer_score_global.py --ecrire --csv data/processed/risk_global.csv

Ce que le script fait :
    1. lit les lignes de `weather.risk_daily` (aucune ecriture a ce stade) ;
    2. joint `temps_min` (CSV travel_time v2) et `population_2024` (CSV communes)
       par `commune_code` — jamais par `name_fr` ;
    3. calcule M, A, S et le niveau (formules pures de
       `src/tta_risk/scoring/score_global.py`) ;
    4. ajoute `population_exposee = population x S/100` (axe separe, D-020) ;
    5. si `--ecrire`, met a jour UNIQUEMENT `score_global` et `niveau_global`.

Ce que le script ne touche JAMAIS : `score`, `niveau`, `classe_trajet`, `raison`,
`data_status`, ni aucune autre table.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

RACINE = Path(__file__).resolve().parents[1]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

from src.tta_risk.scoring.exposition import ajouter_exposition  # noqa: E402
from src.tta_risk.scoring.score import charger_config  # noqa: E402
from src.tta_risk.scoring.score_global import (  # noqa: E402
    ajouter_colonnes as ajouter_colonnes_score_global,
)

CHEMIN_TEMPS = RACINE / "data" / "processed" / "travel_time_TTA_2024.csv"
CHEMIN_COMMUNES = RACINE / "data" / "processed" / "communes_TTA_2024.csv"

REQUETE_LECTURE_COLONNES_BASE = [
    "r.commune_code",
    "r.forecast_issued_on",
    "r.target_date",
    "r.data_status",
    "r.rain_level",
    "r.heat_level",
    "r.danger",
    "r.score",
    "r.niveau",
]

REQUETE_LECTURE_COLONNES_METEO = (
    ("rain_danger_score", "SMALLINT"),
    ("heat_danger_score", "SMALLINT"),
    ("rain_status", "TEXT"),
    ("heat_status", "TEXT"),
)


def construire_requete_lecture(risk_cols: set[str], where: str = "") -> str:
    """Construit le SELECT sur `weather.risk_daily` en lisant les colonnes météo si migrées."""
    select_cols = list(REQUETE_LECTURE_COLONNES_BASE)
    for col, sql_type in REQUETE_LECTURE_COLONNES_METEO:
        if col in risk_cols:
            select_cols.append(f"r.{col}")
        else:
            select_cols.append(f"NULL::{sql_type} AS {col}")
    return (
        "SELECT "
        + ",\n       ".join(select_cols)
        + "\nFROM weather.risk_daily r\n"
        + f"{where}\nORDER BY r.target_date, r.commune_code\n"
    )


REQUETE_LECTURE = construire_requete_lecture(set(), "{where}")


def charger_references(
    chemin_temps: Path = CHEMIN_TEMPS,
    chemin_communes: Path = CHEMIN_COMMUNES,
) -> pd.DataFrame:
    """Table de reference `commune_code / temps_min / population_2024`."""
    temps = pd.read_csv(chemin_temps, dtype={"commune_code": str})[["commune_code", "temps_min"]]
    communes = pd.read_csv(chemin_communes, dtype={"commune_code": str})[["commune_code", "population_2024"]]
    return temps.merge(communes, on="commune_code", how="outer")


def fusionner_references(brut: pd.DataFrame, references: pd.DataFrame) -> pd.DataFrame:
    """Ajoute `temps_min` / `population_2024` SEULEMENT s'ils manquent.

    Un CSV deja enrichi (ex. `data/processed/risk_demo_2024-03-30.csv`) contient
    deja ces colonnes : on evite ainsi les suffixes `_x` / `_y` qui casseraient
    le calcul.
    """
    if brut is None or brut.empty:
        return brut
    manquantes = [c for c in references.columns if c not in brut.columns]
    if not manquantes:
        return brut.copy()
    return brut.merge(references[["commune_code", *manquantes]], on="commune_code", how="left")


def construire(df: pd.DataFrame, config: dict | None = None) -> pd.DataFrame:
    """Ajoute `score_global`, `niveau_global`, `M`, `A` et `population_exposee`.

    Ne modifie aucune colonne existante ; les lignes dont `data_status`
    n'est pas `DATA_AVAILABLE` recoivent `NA` (jamais 0).
    """
    if df is None or df.empty:
        return df
    config = config or charger_config()
    bloc = (config or {}).get("score_global", {}) or {}
    bornes_temps = bloc.get("bornes_accessibilite", {}) or {}

    travail = df.copy()
    has_rain_status = "rain_status" in travail.columns and travail["rain_status"].notna().any()
    has_heat_status = "heat_status" in travail.columns and travail["heat_status"].notna().any()

    if "rain_danger_score" not in travail.columns:
        travail["rain_danger_score"] = travail.get("rain_level")
    elif not has_rain_status and travail["rain_danger_score"].isna().all():
        travail["rain_danger_score"] = travail.get("rain_level")

    if "heat_danger_score" not in travail.columns:
        travail["heat_danger_score"] = travail.get("heat_level")
    elif not has_heat_status and travail["heat_danger_score"].isna().all():
        travail["heat_danger_score"] = travail.get("heat_level")

    calcule = ajouter_colonnes_score_global(
        travail,
        {
            "mode_danger": bloc.get("mode_danger", "strict"),
            "alpha": bloc.get("alpha", 0.40),
            "plancher": bloc.get("plancher", 0.60),
            "arrondi": bloc.get("arrondi", 2),
            "bornes": bloc.get("couleurs"),
            "temps_min_reference": bornes_temps.get("temps_min_reference", 1.0),
            "temps_max_reference": bornes_temps.get("temps_max_reference", 120.2),
        },
    )

    resultat = df.copy()
    statut = resultat.get("data_status")
    sep_ok = (
        (travail["rain_status"] == "DATA_AVAILABLE") & (travail["heat_status"] == "DATA_AVAILABLE")
        if has_rain_status and has_heat_status
        else pd.Series(False, index=resultat.index)
    )
    indisponible = (
        (statut.isna() | (statut != "DATA_AVAILABLE")) & ~sep_ok
        if statut is not None
        else pd.Series(False, index=resultat.index)
    )
    for colonne in ("score_global", "niveau_global", "M", "A"):
        valeurs = calcule[colonne].astype(object)
        resultat[colonne] = valeurs.where(~indisponible, pd.NA)

    if "population_2024" in resultat.columns:
        resultat = ajouter_exposition(resultat, colonne_score="score_global")
    return resultat


def ecrire(conn, df: pd.DataFrame) -> int:
    """Met a jour `score_global` et `niveau_global` uniquement."""
    if df is None or df.empty:
        return 0
    lignes = [
        (
            None if pd.isna(score) else float(score),
            None if (niveau is None or pd.isna(niveau)) else str(niveau),
            str(commune),
            str(issue),
            str(cible),
        )
        for commune, issue, cible, score, niveau in zip(
            df["commune_code"],
            df["forecast_issued_on"],
            df["target_date"],
            df["score_global"],
            df["niveau_global"],
        )
    ]
    with conn.cursor() as cur:
        cur.executemany(
            """
            UPDATE weather.risk_daily
               SET score_global = %s, niveau_global = %s
             WHERE commune_code = %s
               AND forecast_issued_on = %s
               AND target_date = %s
            """,
            lignes,
        )
    conn.commit()
    return len(lignes)


def main(argv: list[str] | None = None) -> int:
    parseur = argparse.ArgumentParser(description="Calcule le score global 0-100 (D-020).")
    parseur.add_argument("--date", help="date cible AAAA-MM-JJ (defaut : toutes)")
    parseur.add_argument("--ecrire", action="store_true", help="ecrit en base (sinon simulation)")
    parseur.add_argument("--csv", help="ecrit le resultat dans un CSV")
    parseur.add_argument(
        "--fichier",
        help=(
            "lit un CSV au lieu de la base (ex. data/processed/risk_demo_2024-03-30.csv). "
            "Utile quand Docker / PostgreSQL n'est pas demarre."
        ),
    )
    args = parseur.parse_args(argv)

    references = charger_references()
    where = "WHERE r.target_date = %(date)s" if args.date else ""

    if args.ecrire:
        from src.tta_risk.db.database import get_connection

        try:
            _test = get_connection()
            _test.close()
        except Exception as exc:
            print("ECRITURE IMPOSSIBLE : PostgreSQL n'est pas joignable.")
            print(f"  cause : {type(exc).__name__}: {exc}")
            print("  -> demarre Docker Desktop ('Engine running'), puis :")
            print("     docker compose up -d")
            print("  -> en attendant, la simulation fonctionne sans base :")
            print("     python scripts\\calculer_score_global.py --fichier data\\processed\\risk_demo_2024-03-30.csv")
            return 2

        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT column_name
                    FROM information_schema.columns
                    WHERE table_schema = 'weather' AND table_name = 'risk_daily'
                    """
                )
                risk_cols = {str(r[0]) for r in cur.fetchall()}
                requete = construire_requete_lecture(risk_cols, where=where)
                cur.execute(requete, {"date": args.date} if args.date else None)
                colonnes = [c.name for c in cur.description]
                brut = pd.DataFrame(cur.fetchall(), columns=colonnes)
            if brut.empty:
                print("Aucune ligne a traiter.")
                return 0
            fusion = fusionner_references(brut, references)
            resultat = construire(fusion)
            nb = ecrire(conn, resultat)
        print(f"{nb} ligne(s) mises a jour (score_global, niveau_global).")
    else:
        # Simulation : on lit un CSV (aucune connexion, aucune ecriture).
        candidats = [
            Path(args.fichier) if args.fichier else None,
            RACINE / "data" / "processed" / "risk_daily_export.csv",
            RACINE / "data" / "processed" / "risk_demo_2024-03-30.csv",
        ]
        chemins = [c for c in candidats if c is not None]
        chemin = next((c for c in chemins if c.exists()), None)
        if chemin is None:
            print("Simulation impossible : aucun CSV trouve. Fichiers essayes :")
            for c in chemins:
                print(f"  - {c}")
            print("Indique un fichier : python scripts\\calculer_score_global.py --fichier <chemin.csv>")
            return 1
        brut = pd.read_csv(chemin, dtype={"commune_code": str})
        fusion = fusionner_references(brut, references)
        resultat = construire(fusion)
        print(f"Simulation depuis {chemin.name} (aucune ecriture).")
        print(f"{len(resultat)} communes traitees. Repartition :")
        print(resultat["niveau_global"].value_counts(dropna=False).to_string())
        exposes = resultat["population_exposee"].dropna().sum() if "population_exposee" in resultat.columns else None
        if exposes is not None:
            print(f"Population exposee (population x S/100) : {int(exposes):,}".replace(",", " "))

    if args.csv:
        destination = Path(args.csv)
        destination.parent.mkdir(parents=True, exist_ok=True)
        colonnes = [
            c
            for c in (
                "commune_code", "target_date", "rain_level", "heat_level",
                "temps_min", "population_2024", "M", "A",
                "score_global", "niveau_global", "score", "niveau",
                "population_exposee",
            )
            if c in resultat.columns
        ]
        resultat[colonnes].to_csv(destination, index=False)
        print(f"CSV ecrit : {destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
