# decisions.md — Journal des décisions méthodologiques

> Une décision non écrite n'existe pas. Chaque entrée : date, décideur, décision, alternatives écartées, raison, conséquence.
> Le dossier de conception exige que la proposition initiale reste la référence **tant qu'une décision écrite ne la remplace pas**.

---

## D-001 — Périmètre communal : 146 communes (niveau officiel HCP)
**Date :** 2026-11-11 · **Décideur :** Membre A · **Statut :** ✅ adoptée

**Contexte.** Le fichier de géométries RGPH 2024 contient 150 entités dans la région MA-01, alors que le découpage administratif officiel (décret du 20 février 2015) dénombre **146 communes** (17 urbaines, 129 rurales) réparties en 2 préfectures et 6 provinces.

**Décision.** Le dénominateur officiel du projet est **146 communes**.
- Les géométries sont conservées au niveau fin (149 après exclusion de Ceuta) pour l'affichage cartographique.
- Tous les **comptages, scores et agrégats** utilisent la colonne `commune_code_hcp` (146 valeurs).
- Les 4 arrondissements de Tanger (Bni Makada, Mghogha, Souani, Médina) sont agrégés sous la clé `MA-01-511-0103`.

**Exclusion.** `MA-01-573-0100` (« Sebta » / Ceuta) est exclu : territoire hors souveraineté marocaine.

**Vérification.** Aucun écart par province après traitement (36/28/7/19/17/12/22/5 = 146).

**Alternative écartée.** Travailler sur 150 entités : aurait produit des doubles comptages pour Tanger et un chiffre non défendable devant le jury.

---

## D-002 — Point de départ du trajet : point représentatif intérieur
**Date :** 2026-11-11 · **Décideur :** Membre A (à valider par B et C) · **Statut :** 🟡 provisoire

**Contexte.** Il faut un point d'origine par commune pour calculer le temps de trajet vers l'établissement de santé. Trois options : centroïde géométrique, centre habité / chef-lieu, ou point représentatif intérieur.

**Décision provisoire.** Utiliser le **point représentatif intérieur** au polygone (`start_point_lon/lat`), déjà calculé dans le référentiel.

**Raisons.**
1. **Garanti dans le territoire** : un centroïde peut tomber en mer (communes côtières) ou dans une zone inhabitée.
2. **Reproductible** : calculé par script, pas de choix manuel commune par commune.
3. **Disponible immédiatement** : ne dépend d'aucune source supplémentaire.
4. **Cohérent** avec le principe du dossier : « une chaîne fiable et démontrable vaut mieux qu'un grand nombre de fonctions fragiles ».

**Limite assumée.** Le point représentatif n'est pas nécessairement le chef-lieu ni le centre de population réelle. Conséquence : le temps de trajet est une **approximation systématique**, pas une mesure exacte.

**Suite.** Analyse de sensibilité en semaine 3 (tâche A-17) : comparer les temps obtenus avec le point représentatif vs le chef-lieu sur un échantillon de 10 communes. Si l'écart est important, le documenter sans changer la méthode principale.

**Alternative écartée (pour l'instant).** Centre habité extrait d'OSM : plus réaliste, mais ajoute une dépendance, un délai et un risque de communes sans centre identifié.

---

## D-003 — Clé de jointure unique : `commune_code`
**Date :** 2026-11-11 · **Décideur :** Membre A · **Statut :** ✅ adoptée

**Décision.** `commune_code` est **la seule clé de jointure autorisée** dans tout le projet (pipeline, base, app, tests). Toujours manipulée comme **texte**.

**Règles associées.**
- Interdiction de joindre sur `name_fr` ou `name_norm`.
- Interdiction de convertir en entier (perte des zéros initiaux : `051` → `51`).
- Les fichiers exposés à Excel doivent être livrés en CSV avec la colonne forcée en texte.

**Conséquence pour l'équipe.** C est responsable du respect de cette règle côté base et pipeline ; B côté application.

---

## D-004 — Statut des données manquantes
**Date :** 2026-11-11 · **Décideur :** Membre A · **Statut :** ✅ adoptée

**Décision.** Aucune donnée manquante n'est inventée, imputée en silence, ni remplacée par une moyenne.
- La cellule reste **vide**.
- `statut_valeur` = `A_REMPLIR`.
- La commune est signalée comme **non couverte** dans le rapport qualité et, à terme, dans le panneau « État des données » de l'app.

**Raison.** Le dossier de conception l'exige explicitement et le jury valorise l'honnêteté sur la complétude. Un jeu incomplet **signalé** est défendable ; un jeu complet **faux** ne l'est pas.

---

## D-005 — Statut de la surface communale
**Date :** 2026-11-11 · **Décideur :** Membre A · **Statut :** ✅ adoptée

**Décision.** `area_km2` est un **calcul sur géométries simplifiées**, marqué `ESTIME`. La surface totale obtenue (16 644 km²) ne concorde pas avec les ≈ 15 000–16 000 km² des monographies HCP.

**Conséquence.** La surface et la densité peuvent être utilisées en interne et pour la comparaison relative entre communes, mais **ne doivent jamais être présentées comme des chiffres officiels** dans le rapport ou le pitch.

---

## D-006 — Détermination du milieu de résidence : méthode par les douars
**Date :** 2026-11-11 · **Décideur :** Membre A · **Statut :** ✅ adoptée

**Décision.** Le milieu (`Urbain` / `Rural` / `Mixte`) est **calculé à partir des données officielles du HCP**, jamais deviné :
- on somme la population des **douars** (qui ne couvrent que le milieu rural) pour chaque commune ;
- on compare à la population légale totale de la commune :
  - rural = 0 → **Urbain**
  - rural = total → **Rural**
  - entre les deux → **Mixte**

**Résultat.** 17 communes urbaines, 69 rurales, 60 mixtes (cf. `qc_milieu.json`).

**Contrôle.** La somme des populations rurales (1 382 463) et des ménages ruraux (320 093) correspond **exactement** aux totaux régionaux officiels du HCP.

**Alternatives écartées.**
- Reprendre une liste « urbain/rural » de mémoire : aucune source, non défendable.
- Déduire le milieu du nombre d'habitants : faux (une commune de 30 000 hab. peut être rurale).
- Utiliser le code série du code géographique : non fiable — la série 01 n'est pas systématiquement urbaine.

**Conséquence.** Une commune « Mixte » abrite à la fois une population urbaine et une population rurale. Pour le cas d'étude « commune rurale de montagne », utiliser `population_rurale_2024`, **pas** la population totale.

---

## D-007 — Tanger : code officiel `MA-01-511-0100`
**Date :** 2026-11-11 · **Décideur :** Membre A · **Statut :** ✅ adoptée

**Contexte.** Le code géographique officiel de la commune de Tanger est `01.511.01.0` (dernier segment à un seul chiffre). Dans le fichier de géométries, le code `MA-01-511-0103` désigne en réalité l'**arrondissement de Bni Makada**, et non la commune de Tanger.

**Décision.** La commune agrégée de Tanger porte le code **`MA-01-511-0100`**. Les quatre arrondissements (`0103` Bni Makada, `0105` Mghogha, `0106` Souani, `0107` Médina) pointent vers ce code via `commune_code_hcp`.

**Vérification.** 567 465 + 252 656 + 111 772 + 343 535 = **1 275 428** = population officielle de la commune de Tanger. ✅

**Pourquoi c'est important.** Sans cette décision, la population de Tanger aurait été remplacée par celle de Bni Makada : **707 963 habitants perdus** et un total régional faux. C'est exactement le type d'erreur silencieuse que le projet doit rendre impossible.

---

## Décisions encore à prendre (responsabilité du Membre A ou co-décision)

| # | Question | Échéance | Impact | Recommandation provisoire |
|---|---|---|---|---|
| D-008 | Seuils de trajet : garder 15/45 min ou ajuster ? | **Tranchée** | Classes du score | Voir **D-015** : bornes 15/45 conservées après analyse de sensibilité |
| D-009 | Épisodes météo du cas d'étude : lesquels ? | Semaine 3 (avec C) | Rapport | Choisir un épisode **documenté** (presse, bulletins) et vérifiable |
| D-010 | Licence HCP : usage et redistribution autorisés ? | Cette semaine (encadrant) | Publication du dataset | Traiter comme bloquant |
| D-011 | Tanger : score unique ou 4 scores d'arrondissement ? | Semaine 2 (avec B et C) | Carte et classement | **Score unique** au niveau 146 ; les 4 polygones n'affectent que l'affichage |

---

## D-014 — Seuils météo : p65 / p80 / p90 (écart assumé)
**Date :** 2026-11-22 · **Décideur :** Membre A · **Statut :** ✅ adoptée

**Contexte.** Le Membre B a calculé et chargé en base les seuils `rain_p65/p80/p90` et `heat_p65/p80/p90` (1 752 lignes, 146 communes × 12 mois). Le guide (p.8) définit les trois niveaux de danger sur p90/p95/p99.

**Décision.** Les trois niveaux de danger du scoring utilisent **les seuils déjà en base** :

| Niveau | Pluie | Chaleur |
|---|---|---|
| 1 | `rain_p65` | `heat_p65` |
| 2 | `rain_p80` | `heat_p80` |
| 3 | `rain_p90` | `heat_p90` |

**Motif.** Ces seuils sont calculés, testés, chargés et documentés. Les adopter rend le scoring disponible immédiatement et évite une reprise du pipeline de B.

**Conséquence assumée et chiffrée.** Le niveau 3 se déclenche sur **10 % des jours** (35 % / 20 % / 10 % pour les niveaux 1 / 2 / 3). Une commune éloignée (classe 3) sera donc en rouge **environ 20 jours sur 100 jours de pluie**, contre 5 avec des seuils d'exception. La carte est plus souvent colorée ; le rouge ne signifie plus « exceptionnel » mais « nettement au-dessus de la normale pour cette commune ».

**Alternatives écartées.**
- Demander p90/p95/p99 (conforme au guide) : reprise du code de B (5 fichiers, 16 lignes) et reconstruction de la table des seuils → écarté pour la semaine 2.
- Utiliser p65/p90/p99 : rouge rare, mais carte colorée un jour sur trois (chaleur permanente en été).

**Mitigation.** (1) La raison principale et les personnes exposées restent affichées pour hiérarchiser. (2) Le rouge peut être resserré à `score = 9` dans `config/scoring_config.yaml` (une ligne), ce qui divise par deux le nombre de communes rouges. (3) Le cas d'étude de la semaine 3 utilisera un **seuil absolu de pluie (mm/24 h)** et non le niveau de danger, pour rester indépendant du choix des percentiles.

---

## D-015 — Bornes de trajet : 15 / 45 min conservées (provisoire)
**Date :** 2026-11-22 · **Décideur :** Membre A · **Statut :** 🟡 provisoire

**Contexte.** La table `travel_time` (146 communes, temps routiers réels, méthode `ORS_DRIVING_CAR`) donne : médiane **36,7 min**, minimum 1,0 min, maximum 120,2 min (Tamorot).

**Répartition observée :**

| Classe | Nombre de communes | Part |
|---|---|---|
| 1 — moins de 15 min | **22** | 15 % |
| 2 — 15 à 45 min | **66** | 45 % |
| 3 — plus de 45 min | **58** | 40 % |

**Décision.** Les bornes **15 et 45 minutes sont conservées** : elles séparent les 146 communes en trois groupes non vides. Avec les temps réels, la classe 3 atteint **40 %** des communes (contre 21 % avec l'estimation) : c'est un **résultat**, pas un défaut — l'enclavement de la région est réellement plus fort que ne le laisse croire le vol d'oiseau. Les bornes restent provisoires jusqu'à l'analyse de sensibilité (semaine 3), qui testera des variantes (terciles, 20/60).

**Suite.** Fait le 2026-11-22 : temps estimés remplacés par les temps routiers réels (ORS, 146/146 communes, 0 échec). Réexamen des bornes reporté à l'analyse de sensibilité de la semaine 3.

---

## D-016 — Établissements retenus : hôpitaux seuls, livrés par A
**Date :** 2026-11-22 · **Décideur :** Membre A · **Statut :** ✅ adoptée

**Décision.** Le calcul du temps de trajet utilise uniquement les établissements de `facility_type = hospital` (**66 points** dans `health_facilities_TTA.csv`, 892 lignes au total). Les cliniques (22), pharmacies (776), cabinets (20), laboratoires (4) sont exclus.

**Vérification.** Le calcul a été refait avec `hospital + clinic` (88 points) : **écart médian 0,0 min**, écart maximal 0,0 min, **une seule commune** change de classe. Le choix n'a donc aucun effet mesurable sur le score.

**Décision associée.** La couche des établissements de santé est **livrée par le Membre A**. Le croisement avec la liste officielle du ministère (24 hôpitaux, 16 retrouvés par le nom) reste à compléter et sera consigné séparément.

**Alternative écartée.** Attendre une définition « officielle » de l'hôpital : aucune liste officielle géolocalisée n'est disponible, et le choix n'a pas d'impact chiffré.

---

## D-017 — Les routes (OpenRouteService, `travel_time`) passent de C à A
**Date :** 2026-11-22 · **Décideur :** Membre A · **Statut :** ✅ adoptée

**Contexte.** Le guide attribue à C la clé OpenRouteService et le calcul `commune → hôpital`. Cette tâche est le chemin critique du projet : sans `travel_time`, ni le score d'éloignement, ni la carte, ni les tests ne peuvent exister.

**Décision.** Le Membre A prend en charge la clé ORS, le script `build_travel_time.py`, la table `travel_time` et les tracés. Le Membre C conserve l'application Streamlit et le pitch.

**Conséquence.** Les fichiers utilisés sont : `data/processed/communes_TTA_2024.csv` (`start_lat`, `start_lon`) et `data/processed/health_facilities_TTA.csv` (`osm_type`, `osm_id`, `facility_type`, `lat`, `lon`). Aucun fichier parallèle ne doit circuler.

**Plan B documenté.** En cas d'indisponibilité de la clé : `temps = distance × 1,4 ÷ 50 km/h`, colonne `methode = DETOUR_1.4`, déjà produit pour les 146 communes.

---

## D-018 — Deux champs, deux rôles : `dominant` (météo) et `raison` (facteur affiché)
**Date :** 2026-11-25 · **Décideur :** Membre A (validée avec B) · **Statut :** ✅ adoptée

**Contexte.** Deux vocabulaires coexistent et ne décrivent pas la même chose :
`score.py` renvoie une `raison` en français (`pluie`, `chaleur`, `eloignement`), alors que la table
`weather.risk_daily` stocke `dominant` en anglais (`rain`, `heat`, `both`, `none`) avec une contrainte
`CHECK`. Écrire `eloignement` dans `dominant` fait **rejeter la ligne par PostgreSQL**.

**Décision.** On garde les deux colonnes, chacune avec son rôle :

| Champ | Où | Valeurs | Ce qu'il dit |
|---|---|---|---|
| `dominant` | `weather.risk_daily` (B) | `rain` / `heat` / `both` / `none` | Quelle **météo** domine, et rien d'autre |
| `raison` | `weather.risk_daily` (A) | `pluie` / `chaleur` / `eloignement` | Quel **facteur est affiché** à l'utilisateur |

**Règle de départage de `raison`.** On compare les trois composantes (`rain_level`, `heat_level`,
`classe_trajet`) et on garde la plus grande ; en cas d'égalité, l'ordre est **pluie**, puis **chaleur**,
puis **éloignement**. Une commune sans danger météo (`dominant = none`) a donc toujours
`raison = eloignement` : le seul facteur qui reste est la distance.

**Conséquence.** Aucun renommage, aucune donnée existante ne bouge, aucune contrainte SQL ne casse.
Le dictionnaire des variables (§6) documente la différence.

**Alternative écartée.** Renommer `dominant` en `raison` et y mettre les valeurs françaises : cela casse
la contrainte `CHECK` existante et impose une migration des lignes déjà écrites par B, pour un gain nul.

## D-019 — Le choix de l'hôpital de destination suit la liste officielle (v2)
**Date :** 2026-11-27 · **Décideur :** Membre A · **Statut :** ✅ adoptée

**Contexte.** Deux versions des temps de trajet coexistent. La v1
(`travel_time_TTA_2024.csv`, D-015) retenait l'établissement OSM le plus proche
parmi les 892 établissements du référentiel : un dispensaire ou un centre de
santé pouvait donc devenir la « destination hospitalière » d'une commune, avec
un temps de trajet très court. La v2 (`data/processed/v2/travel_time_TTA_2024.csv`,
PR #20) restreint la destination aux **hôpitaux officiels** listés dans
`config/hospital_whitelist.json`, complétés de candidats locaux. Contrôle
effectué : pour Bni Bouayach, la v2 retient le *Centre Hospitalier Provincial
Mohammed VI* à 14,3 km / 20,3 min (méthode `ORS_DRIVING_CAR`), là où la v1
retenait un établissement à 3,0 min.

**Décision.** La **v2 fait foi**. Le fichier canonique
`data/processed/travel_time_TTA_2024.csv` prend le contenu de la v2 ; la v2
reste archivée dans `data/processed/v2/`. Les bornes de classe ne changent pas :
1 = moins de 15 min, 2 = de 15 à 45 min, 3 = plus de 45 min (D-015).

**Effet mesuré.** 50 des 146 communes changent d'hôpital de destination, donc de
temps de trajet (+5,5 min en moyenne), et **8 communes changent de classe** :

| Commune | v1 (min) | v2 (min) | Classe |
|---|---|---|---|
| MA-01-571-0317 Saddina | 7,5 | 28,6 | 1 → 2 |
| MA-01-051-0103 Bni Bouayach | 3,0 | 20,3 | 1 → 2 |
| MA-01-573-0103 Martil | 5,0 | 17,0 | 1 → 2 |
| MA-01-051-1317 Louta | 12,8 | 19,2 | 1 → 2 |
| MA-01-051-1305 Arbaa Taourirt | 44,6 | 62,8 | 2 → 3 |
| MA-01-051-1319 Nekkour | 37,6 | 55,8 | 2 → 3 |
| MA-01-051-1323 Tifarouine | 35,7 | 45,5 | 2 → 3 |
| MA-01-571-0513 Bni Leit | 43,8 | 45,2 | 2 → 3 |

Répartition des classes : 22 / 66 / 58 (v1) → **18 / 66 / 62** (v2).

**Conséquence.** La sensibilité des bornes et le score quotidien sont recalculés
sur la v2. Deux runs ne sont comparables que si le même fichier de temps de
trajet a servi.

**Limite assumée.** La v2 augmente mécaniquement le nombre de communes
« éloignées » : c'est le prix d'une définition plus stricte de la destination
(aller à l'hôpital, pas au poste de santé le plus proche). Un temps plus long
mais plus juste est préférable pour un indicateur d'accès aux soins.

---

## D-020 — Score global 0–100 : ajouté à côté du score historique (jamais à la place)

**Contexte.** Le score `danger × classe_trajet ∈ {0,1,2,3,4,6,9}` ne prend que 7
valeurs, produit de nombreuses égalités (39 lignes sur une journée partagent la
valeur 6 : `danger 2 × classe 3` et `danger 3 × classe 2`) et ne distingue pas
45 min de 120 min de trajet.

**Décision.** Un score continu est calculé **en plus** :

```
R = rain_danger_score/3        H = heat_danger_score/3
M = 1 − (1−R)(1−H)             danger météo, 0 → 1
A = (temps_min − 1,0)/119,2    accessibilité, 0 → 1
S = 100 × M × (0,60 + 0,40 × A)   score global, 0 → 100
```

`M` combine les deux aléas par union probabiliste (recommandation de
`docs/scoring/ETUDE_METHODOLOGIQUE_SCORE_GLOBAL.md`), `A` est linéaire sur
l'étendue réelle ORS v2 `[1,0 ; 120,2] min`.

**Modalités d'application.**
- Le score historique **n'est pas modifié** : `weather.risk_daily.score`,
  `niveau`, la contrainte `CHECK (score IN (0,1,2,3,4,6,9))` et la contrainte de
  cohérence `score = danger × classe_trajet` restent en place.
- Le nouveau score vit dans `score_global NUMERIC(5,2)` et `niveau_global TEXT`
  (`sql/migrate_score_global.sql`), donc **aucune ligne existante n'est écrasée**.
- **Un seul score est affiché** : `app/score_provider.py` est le point d'accès
  unique. Repli automatique sur le score historique si `score_global` est `NULL`.
- Une donnée manquante ne vaut **jamais** 0 : `score_global` reste `NULL` (gris).

**Justification du plancher 0,60.** Sous aléa maximal, le score ne descend pas
sous 60 : une ville avec un hôpital à 3 minutes reste en vigilance plutôt qu'à 0,
car l'aléa météorologique est réel. La variante `S = 100 × M × A` (sans plancher)
a été écartée : elle écrase les villes à 0 pendant une tempête.

## D-021 — Barème de couleurs du score global

| Couleur | Règle | Équivalent métier |
|---|---|---|
| vert | `S < 25` | aucun aléa, ou pluie faible et trajet < 45 min |
| jaune | `25 ≤ S < 50` | pluie faible mais commune déjà isolée |
| orange | `50 ≤ S < 85` | aléa fort et > 45 min, ou aléa maximal jusqu'à 75 min |
| **rouge** | **`S ≥ 85`** | **danger maximal ET plus de 75 min de trajet** |
| gris | `NULL` | données manquantes |

**Pourquoi 85 et non 65.** Un seuil à 65 (rupture de Fisher-Jenks) classe
**128 communes sur 146 (87,7 %)** en rouge lors de la tempête du 30 mars 2024 :
la carte redevient illisible. À 85, il reste **18 communes** (12,3 %), qui sont
exactement celles situées à plus de 75 minutes d'un hôpital (Tamorot, Iounane,
Bni Selmane, Bni Ahmed Gharbia, Bni Mansour, Bni Smih…).

**Propriété structurelle à assumer.** Sous aléa maximal (`M = 1`), `S ∈ [60 ; 100]` :
**aucune commune ne peut être verte ni jaune**. C'est la conséquence du plancher
et cela se défend : pendant une tempête régionale, il n'existe pas de commune « à
faible risque ». En temps ordinaire, le vert et le jaune dominent.

**Homogénéité des bornes.** À `M = 1/3`, `S = 20` pour la commune la plus proche ;
`S < 25` correspond à `temps_min < 45,7 min`, et `S = 50` (à `M = 2/3`) à
`temps_min ≈ 45,7 min` : le barème retrouve la borne historique des 45 minutes
de D-015.

**Arrondi obligatoire.** `100 × (1/3) × 0,60 = 19.999999999999996` en flottant :
le score est arrondi à 2 décimales **avant** toute comparaison, sinon une commune
peut changer de couleur pour un artefact de représentation.
