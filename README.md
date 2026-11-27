# Helvetia Hex

L'objectif de cette carte de la Suisse réelle en 7 060 cases hexagonales, construite à partir des données ouvertes fédérales, est de montrer l'impact des actions durables sur l'ensemble du territoire. Vous y trouverez : terrain, population, emplois, solaire, chauffage, voitures électriques, qualité de l'air, usage du sol. Chaque commune, chaque canton et la Suisse y sont mesurés face aux engagements climatiques inscrits dans la loi (Accord de Paris, loi sur le climat, loi sur l'énergie) : engagement actuel comparé aux engagements nécessaires. Communes, administrations et associations y déclarent leurs actions et leurs données, et la carte montre le progrès de chaque commune avant et depuis ses actions.

Carte en ligne : https://regenereplus.ch/carte/ (un outil de [Régénère Plus](https://regenereplus.ch)).

*English: every Swiss municipality, every canton and Switzerland measured against the climate commitments written into law (current commitment compared with the commitments required), with the actions and data declared by public administrations, from federal open data. Licence AGPL-3.0.*

## Ce que fait la carte

- **Lentilles** : terrain, cantons, altitude, densité, population étrangère, 65 ans et plus, formation tertiaire, langues, degré d'urbanisation, emplois, secteur dominant, forêt, agriculture, surfaces bâties, votations fédérales.
- **Transition** : solaire installé par habitant depuis 2000, chauffage renouvelable depuis 2021, voitures électriques depuis 2010, dioxyde d'azote depuis 1990, chauffage fossile et CO₂ des bâtiments. Un curseur rejoue chaque année et affiche la variation depuis une année de départ.
- **Registre des actions** : les 465 Cités de l'énergie et leur date de label, plus les actions déclarées par les communes, administrations et associations (formulaire public, confirmation par e-mail, retrait par le déclarant).
- **Niveau d'engagements durable** : pour chaque commune, chaque canton et la Suisse, le rythme actuel de chaque critère (solaire, sortie du gaz et du mazout, voitures électriques, dioxyde d'azote) divisé par le rythme nécessaire pour atteindre l'objectif à la date fixée par la loi, et l'année d'atteinte si ce rythme se maintient. Mêmes critères pour l'Europe et le monde quand les données existent, avec les 9 limites planétaires et les ODD.
- **Actions et progression** : pour une commune qui a mené une action, le rythme de l'indicateur pendant les cinq années avant l'action, puis depuis l'action, rapporté au rythme nécessaire, avec la Suisse entière sur les mêmes années. Ces chiffres décrivent une évolution ; ils ne disent pas, à eux seuls, quelle part vient de l'action.
- **Usage du sol** : surfaces bâties par habitant entre les deux derniers relevés de la statistique de la superficie, en constat séparé.
- **Données déclarées** : les administrations publient leurs propres chiffres (chauffage, voitures électriques, solaire), affichés à côté des données fédérales, avec vérification des adresses e-mail et contrôle de plausibilité.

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
