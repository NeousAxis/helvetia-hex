# Helvetia Hex

Mesurer l'impact réel des actions écologiques menées sur le territoire par les administrations publiques. Communes, cantons et associations y déclarent leurs actions, et la carte suit leur effet année après année sur des indicateurs publics : solaire installé, chauffage renouvelable, voitures électriques, qualité de l'air. Chaque commune est comparée à des communes semblables qui n'ont pas agi, pour distinguer l'effet de l'action de la tendance générale.

La carte couvre toute la Suisse en 7 060 cases hexagonales, construites à partir des données ouvertes fédérales.

Carte en ligne : https://regenereplus.ch/carte/ (un outil de [Régénère Plus](https://regenereplus.ch)).

*English: measure the real impact of ecological actions carried out by Swiss public administrations, by comparing each municipality with similar ones that did not act, from federal open data. Licence AGPL-3.0.*

## Ce que fait la carte

- **Lentilles** : terrain, cantons, altitude, densité, population étrangère, 65 ans et plus, formation tertiaire, langues, degré d'urbanisation, emplois, secteur dominant, forêt, agriculture, surfaces bâties, votations fédérales.
- **Transition** : solaire installé par habitant depuis 2000, chauffage renouvelable et voitures électriques depuis 2021, dioxyde d'azote depuis 1990, chauffage fossile et CO₂ des bâtiments. Un curseur rejoue chaque année et affiche la variation depuis une année de départ.
- **Registre des actions** : les 465 Cités de l'énergie et leur date de label, plus les actions déclarées par les communes, administrations et associations (formulaire public, confirmation par e-mail, retrait par le déclarant).
- **Mesure avant / après** : pour une action, la variation de la commune est comparée à celle de dix communes semblables qui n'ont pas mené ce type d'action, choisies selon la taille, la densité, l'altitude, les emplois, la langue, le degré d'urbanisation, puis le niveau et la tendance avant l'action. Un test placebo refait le calcul sur des communes sans action à des dates tirées au sort. Le résultat est un écart avec des communes semblables, pas une preuve de causalité.

## Organisation du dépôt

| Chemin | Rôle |
|---|---|
| `index.html` | La page (canvas 2D, sans bibliothèque). Avec `<meta name="hh-api">`, elle utilise l'API publique ; sinon le registre d'un Artifact claude.ai. |
| `data/` | Données générées : `world.json` (cases, communes, cantons), `features.json` (villes, ressources, merveilles, rail), `series.json` (séries temporelles, communes semblables, labels). |
| `api/` | API PHP du registre : liste publique, déclaration, confirmation, retrait, modération. Stockage dans un fichier JSON verrouillé, sans base de données. |
| `build/build.py` | Grille hexagonale et données de la carte. |
| `build/build_series.py` | Séries de la transition énergétique et de l'air, communes semblables. |
| `build/build_site.py` | Assemble le dossier à téléverser (`site/carte/`) et la configuration secrète (jamais versionnée). |
| `build/test_impact.mjs` | Teste la méthode de mesure de la page sur les données réelles (`node build/test_impact.mjs .`). |

## Reconstruire les données

Les scripts lisent les fichiers bruts téléchargés depuis la STAC API de [data.geo.admin.ch](https://data.geo.admin.ch) et les portails cités plus bas, puis écrivent dans `data/`. Python 3.12 avec `numpy`, `pandas`, `shapely`, `pyproj`, `rasterio`, `scipy`, `openpyxl`.

```bash
python -I build/build.py <bruts_v1> <conversions> data
python -I build/build_series.py <bruts_v1> <bruts_energie> <limites_2021_2025> data
python3 build/build_site.py prod
```

## Sources et licences des données

Données ouvertes de la Confédération (utilisation libre, source à citer) :

- OFS : statistique de la superficie (NOAS04), STATPOP 2025, STATENT 2024, limites administratives G1, niveaux géographiques des communes, niveau de formation 2023, registre fédéral des bâtiments (source de chaleur).
- swisstopo : swissALTIRegio.
- OFEN : centrales hydroélectriques, centrales nucléaires, éoliennes, grandes installations solaires, barrages, installations de production d'électricité, Cités de l'énergie.
- OFEV : dioxyde d'azote (moyennes annuelles 1990 à 2025), émissions directes de CO₂ des bâtiments.
- OFT : réseau ferroviaire. OFAC : aérodromes.
- Chancellerie fédérale et OFS : résultats des votations (voteinfo).

[Reporter Énergie](https://www.reporterenergie.ch) : licence CC BY 4.0, source « Reporter Énergie », contributeurs geoimpact et SuisseEnergie.

Idée et grammaire visuelle inspirées de [usaciv](https://karpathy.ai/usaciv/) d'Andrej Karpathy. Aucun code, style ni icône n'en est repris.

## Licence

Code sous licence [GNU AGPL v3](LICENSE). Toute version modifiée mise à disposition en ligne doit publier son code source.
