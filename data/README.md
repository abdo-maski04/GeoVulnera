# Politique des donnees

Ce dossier contient la matiere premiere du projet. Il est **partiellement versionne** :
seuls les fichiers necessaires a la demonstration figurent dans le depot public.

## Ce qui est public (versionne)

| Fichier | Contenu | Taille |
| :--- | :--- | :--- |
| `processed/communes_TTA_2024.csv` | 146 communes, population RGPH 2024, milieu | ~230 Ko |
| `processed/health_facilities_TTA.csv` | 892 etablissements de sante (OSM) | ~140 Ko |
| `processed/travel_time_TTA_2024.csv` | 146 temps de trajet reels (ORS v2) | ~20 Ko |
| `processed/risk_demo_2024-03-30.csv` | jeu de demonstration du 30/03/2024 | ~30 Ko |

Ces quatre fichiers suffisent a rejouer la demonstration sans connexion a un service externe.

## Ce qui n'est pas versionne

- `raw_downloads/`, `raw/osm/`, `external/`, `cache/`, `cache_ors/` : telechargements bruts
  et caches, regenerables.
- `processed/terrain/*.tif` : modeles numeriques de terrain et derives (binaires lourds).
- `processed/**/travel_routes_*.geojson` : geometries de trajets, regenerables via ORS.

Ces fichiers **restent sur le poste de travail** ; ils sont seulement exclus du suivi Git
(`git rm --cached`).

## Regles

1. **Aucune donnee personnelle.** Toutes les donnees sont agregees au niveau communal ou
   etablissement : aucun nom de patient, aucune donnee individuelle.
2. **Aucune donnee simulee.** Une valeur absente reste absente et s'affiche "indisponible",
   jamais zero (decision D-018, voir `docs/decisions.md`).
3. **Tracabilite.** Chaque fichier source porte son empreinte SHA-256 et sa date d'extraction
   (`data/metadata/data_inventory_sha256.csv`).
4. **Sources.** Origine, licence et millesime de chaque jeu de donnees : voir `SOURCES.md`.

## Regenerer les donnees

```bash
python scripts/download_data.py      # telechargements bruts
python scripts/build_referentiel.py  # referentiel 146 communes
python scripts/run_risk_daily.py     # recalcul du score du jour
```
