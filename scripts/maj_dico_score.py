"""Complete la section 6 du dictionnaire des variables : les 4 colonnes du score.

A utiliser APRES avoir fusionne `main` dans la branche du score, parce que la
section 6 a change entre-temps (PR #18) et le texte d'origine ne correspond
plus. Ce script travaille donc sur le texte ACTUEL du fichier.

    python scripts\\maj_dico_score.py

Ce qu'il fait, et rien d'autre :
  1. remplace la phrase "le score ne l'est pas encore" par l'etat reel ;
  2. insere les 4 lignes (classe_trajet, score, niveau, raison) avant computed_at ;
  3. supprime l'encadre "Les quatre colonnes suivantes seront ajoutees...".

Securite : si un repere est absent, ou si les 4 lignes existent deja, il
s'arrete sans rien ecrire. Aucune dependance, aucun appel reseau.
"""

from __future__ import annotations

import sys
from pathlib import Path

RACINE = Path.cwd()
DICO = RACINE / "docs" / "data_dictionary.md"

PHRASE_AVANT = (
    "**État actuel : le danger météo est écrit, le score ne l'est pas\n"
    "encore** — les quatre colonnes du score sont ajoutées à l'étape suivante "
    "(dernière ligne de ce tableau)."
)
PHRASE_APRES = (
    "Le danger météo et le score sont écrits par le même script. "
    "Les quatre colonnes du score sont décrites ci-dessous (D-018)."
)

NOUVELLES_LIGNES = (
    "| `classe_trajet` | petit entier | 1-3 | `CALCULE` | 1 = moins de 15 min, "
    "2 = de 15 à 45 min, 3 = plus de 45 min (D-015). Vient de `travel_time_TTA_2024.csv`. |\n"
    "| `score` | petit entier | 0-9 | `CALCULE` | `danger × classe_trajet` → 0, 1, 2, 3, 4, 6, 9. "
    "**Score ordinal, pas une probabilité.** |\n"
    "| `niveau` | texte | — | `CALCULE` | `vert` (0) / `jaune` (1-2) / `orange` (3-4) / `rouge` (6-9). |\n"
    "| `raison` | texte | — | `CALCULE` | Facteur **affiché** : `pluie` / `chaleur` / `eloignement`. "
    "Départage : pluie, puis chaleur, puis éloignement. Voir D-018. |\n"
)

ANCRE_LIGNES = "| `computed_at` | horodatage | — | — | Date d'écriture, automatique. |"
TITRE_SECTION_6 = "## 6. `weather.risk_daily`"
DEBUT_ENCADRE = "> Les quatre colonnes suivantes seront ajoutées par le module de scoring"


def main() -> None:
    if not DICO.is_file():
        sys.exit(
            "ERREUR : docs/data_dictionary.md introuvable. Lance ce script depuis la racine du depot."
        )

    texte = DICO.read_text(encoding="utf-8")

    if "| `score` |" in texte:
        print("Rien a faire : les 4 colonnes du score sont deja documentees.")
        return

    manquants = [
        nom
        for nom, repere in (
            ("phrase d'etat actuel", PHRASE_AVANT),
            ("ligne computed_at", ANCRE_LIGNES),
            ("encadre des 4 colonnes", DEBUT_ENCADRE),
        )
        if repere not in texte
    ]
    if manquants:
        print("ERREUR : repere(s) introuvable(s) dans docs/data_dictionary.md :")
        for nom in manquants:
            print(f"  - {nom}")
        print("Le fichier n'a PAS ete modifie.")
        sys.exit(1)

    # 1. la phrase d'etat
    texte = texte.replace(PHRASE_AVANT, PHRASE_APRES)

    # 2. les 4 lignes, juste avant computed_at
    index = texte.index(ANCRE_LIGNES)
    if index < texte.index(TITRE_SECTION_6):
        sys.exit("ERREUR : computed_at trouve hors de la section 6. Fichier non modifie.")
    texte = texte[:index] + NOUVELLES_LIGNES + texte[index:]

    # 3. l'encadre devenu faux (il court jusqu'a la ligne vide qui le suit)
    debut = texte.index(DEBUT_ENCADRE)
    fin = texte.index("\n\n", debut) + 1
    texte = texte[:debut] + texte[fin:]

    # 4. une seule ligne vide entre le tableau et le paragraphe suivant
    while "\n\n\n" in texte:
        texte = texte.replace("\n\n\n", "\n\n")

    DICO.write_text(texte, encoding="utf-8")
    print("OK   docs/data_dictionary.md : section 6 completee (4 colonnes).")


if __name__ == "__main__":
    main()
