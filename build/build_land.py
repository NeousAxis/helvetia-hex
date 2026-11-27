"""Helvetia Hex: surfaces d'habitat et d'infrastructure par commune, entre les deux derniers relevés
de la statistique de la superficie, rapportées à la population.

Usage: python -I build/build_land.py <arealstatistik-zeitreihe_2056.csv> <dossier_population> <dossier_data> <limites_g1_2026.geojson>
  zeitreihe : statistique de la superficie, série chronologique (OFS, data.geo.admin.ch, ch.bfs.arealstatistik)
  population: fichiers p<année>.csv, effectif au 31 décembre par commune (OFS, px-x-0102020000_201)
  data      : dossier contenant world.json; écrit land.json
Chaque point de la statistique représente un hectare. Catégorie AS_4 = 1 : surfaces d'habitat et d'infrastructure.
"""
import json, os, re, sys
import numpy as np
import pandas as pd

ZR, POP, DATA, G1 = sys.argv[1:5]
import shapely
from shapely.geometry import shape
with open(os.path.join(DATA, "world.json"), encoding="utf-8") as f:
    W = json.load(f)
C = W["communes"]
nr2c = {int(n): i for i, n in enumerate(C["nr"])}
NC = len(C["nr"])

cols = ["E_COORD", "N_COORD", "GMDE_ID", "FJ09", "FJ18", "FJ25", "AS09_4", "AS18_4", "AS25_4"]
d = pd.read_csv(ZR, sep=";", usecols=cols)
d["c"] = d.GMDE_ID.map(lambda n: nr2c.get(int(n), -1))
# anciens numéros (communes fusionnées depuis): rattachement par la position du point dans les limites 2026
with open(G1, encoding="utf-8") as f:
    gm = json.load(f)
feats = [f for f in gm["features"] if f["properties"]["GARTE"] == 11 and f["properties"]["CODE_ISO"] == "CH" and f["properties"]["KTNR"]]
assert [f["properties"]["GDENR"] for f in feats] == C["nr"], "ordre des communes différent de world.json"
tree = shapely.STRtree([shape(f["geometry"]) for f in feats])
old = (d.c < 0) & (d.GMDE_ID < 9000)          # 9000 et plus: lacs, hors communes
if old.any():
    pts = shapely.points(d.loc[old, "E_COORD"].values + 50, d.loc[old, "N_COORD"].values + 50)
    a, b = tree.query(pts, predicate="intersects")
    sub = np.full(old.sum(), -1); sub[a] = b
    d.loc[old, "c"] = sub
lost = d[d.c < 0]
print("points:", len(d), "rattachés par position:", int(old.sum()), "hors communes (lacs):", len(lost), sorted(lost.GMDE_ID.unique().tolist())[:8])
d = d[d.c >= 0]

# population au 31 décembre, par numéro de commune
pop = {}
for fn in os.listdir(POP):
    m = re.fullmatch(r"p(\d{4})\.csv", fn)
    if not m:
        continue
    y = int(m.group(1))
    t = pd.read_csv(os.path.join(POP, fn), encoding="latin-1")
    geo, val = t.columns[1], t.columns[-1]
    for g, v in zip(t[geo], t[val]):
        mm = re.match(r"^\.{6}(\d+) ", str(g))
        if mm and str(v).strip().lstrip("-").isdigit():
            pop[(int(mm.group(1)), y)] = int(v)
years_pop = sorted({y for _, y in pop})
print("population: années", years_pop[0], "à", years_pop[-1])

def per_period(p):
    fj, a = "FJ" + p, "AS" + p + "_4"
    s = d[d[fj].notna() & d[a].notna()]
    g = s.groupby("c")
    return g.size(), g[a].apply(lambda x: int((x == 1).sum())), g[fj].median()

tot = d.groupby("c").size()
P = {p: per_period(p) for p in ("09", "18", "25")}
out = []
n_last25 = 0
for c in range(NC):
    if c not in tot.index:
        out.append(None); continue
    n_all = tot[c]
    cov25 = P["25"][0].get(c, 0) / n_all
    last, prev = ("25", "18") if cov25 >= 0.98 else ("18", "09")
    if last == "25":
        n_last25 += 1
    rec = []
    for p in (prev, last):
        n, built, fy = P[p][0].get(c, 0), P[p][1].get(c, None), P[p][2].get(c, None)
        if not n or n / n_all < 0.98 or built is None:
            rec = None; break
        y = int(round(fy))
        rec += [y, int(built), pop.get((int(C["nr"][c]), y))]
    out.append(rec)
ok = [r for r in out if r]
print("communes avec deux relevés:", len(ok), "dont relevé 2020/25:", n_last25, "sans:", NC - len(ok))
# Suisse: somme des communes, par période (les années de relevé varient selon les régions)
def nat(p):
    built = int(sum(P[p][1].values))
    return built
L = C["n"].index("Lausanne")
print("Lausanne:", out[L])
res = {"src": "OFS, statistique de la superficie (série chronologique) et bilan démographique",
       "fields": ["année du relevé précédent", "ha bâtis", "habitants", "année du dernier relevé", "ha bâtis", "habitants"],
       "com": out}
# moyenne suisse sur les communes complètes: m² par habitant au dernier et à l'avant-dernier relevé
a = np.array([r for r in ok if r[2] and r[5]], dtype=float)
res["nat"] = {"m2_prev": round(float(a[:, 1].sum() * 1e4 / a[:, 2].sum()), 1), "m2_last": round(float(a[:, 4].sum() * 1e4 / a[:, 5].sum()), 1),
              "built_pct": round(float(100 * (a[:, 4].sum() / a[:, 1].sum() - 1)), 1), "pop_pct": round(float(100 * (a[:, 5].sum() / a[:, 2].sum() - 1)), 1), "n": int(len(a))}
print("Suisse (communes complètes):", res["nat"])
with open(os.path.join(DATA, "land.json"), "w", encoding="utf-8") as f:
    json.dump(res, f, ensure_ascii=False, separators=(",", ":"))
print("land.json:", os.path.getsize(os.path.join(DATA, "land.json")) // 1024, "Ko")
