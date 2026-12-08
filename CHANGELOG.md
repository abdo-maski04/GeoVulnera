# Changelog

Toutes les versions notables de GeoVulnera TTA.
Format inspire de Keep a Changelog.

## [1.0.0] - 2026-12-07

Premiere version livree au jury du Datathon Data-Territoires 2026.

### Ajoute
- Score de risque global **0-100** par commune et par jour : `S = 100 x M x (0,60 + 0,40 x A)`.
- Quatre niveaux de lecture : vert `S < 25`, jaune `[25, 50)`, orange `[50, 85)`, rouge `S >= 85`.
- Indicateur derive de population exposee : `population x S / 100`.
- Sept tableaux de bord Streamlit : carte, classement, alertes, fiche communale, series,
  supervision des sources, parametrage des seuils.
- Pipeline quotidien Apache Airflow, schema PostgreSQL `weather`, migration additive.
- 21 decisions de conception numerotees D-001 a D-021 (`docs/decisions.md`).
- Documentation : dictionnaire de donnees, methodologie, rapport qualite meteo,
  cas d'etude du 30 mars 2024.

### Modifie
- Remplacement du score historique (0-150 puis note sur 9, 3 valeurs distinctes,
  146 communes ex aequo) par le score borne 0-100 : 137 valeurs distinctes, aucun ex aequo,
  correlation de rang 0,995 avec le classement precedent.
- Nettoyage de l'interface : suppression des blocs vides et du bandeau "not available".

### Corrige
- Integration continue : `ValueError` sur `if not row:` lorsque la valeur est une `Series`.
- Compatibilite NumPy / Python 3.13.

### Notes
- Serie historique validee : **3 dates** (1er, 2 et 3 decembre 2026). Aucune courbe de
  tendance n'est affichee en dessous de ce seuil (decision D-018).

[1.0.0]: https://github.com/abdo-maski04/tta-health-access-risk/releases/tag/v1.0
