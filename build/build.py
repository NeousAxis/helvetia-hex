"""Helvetia Hex: construit la grille hexagonale de la Suisse a partir des donnees ouvertes.

Usage: python -I build.py <dossier_donnees_brutes> <dossier_conversions> <dossier_sortie>
Toutes les coordonnees sont en LV95 (EPSG:2056), en metres, sans reprojection.
"""
import json, math, sys, os
from collections import Counter, defaultdict
import numpy as np
import pandas as pd
import shapely
from shapely.geometry import shape
import rasterio
from rasterio.windows import from_bounds

RAW, CONV, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(OUT, exist_ok=True)

# Grille hexagonale "pointe en haut", decalage odd-r. Espace ecran: X = E - E0, Y = N0 - N.
R = 1500.0
W = math.sqrt(3) * R
H = 1.5 * R
E0, N0 = 2476000.0, 1302000.0
E1, N1 = 2838000.0, 1070000.0
COLS = int(math.ceil((E1 - E0) / W)) + 2
ROWS = int(math.ceil((N0 - N1) / H)) + 2
NH = COLS * ROWS


def hex_of(E, N):
    """Indices de case (row*COLS+col) pour des tableaux de coordonnees LV95."""
    x = np.asarray(E, dtype=np.float64) - E0
    y = N0 - np.asarray(N, dtype=np.float64)
    q = (math.sqrt(3) / 3 * x - y / 3) / R
    r = (2 / 3 * y) / R
    s = -q - r
    rq, rr, rs = np.round(q), np.round(r), np.round(s)
    dq, dr, ds = np.abs(rq - q), np.abs(rr - r), np.abs(rs - s)
    m1 = (dq > dr) & (dq > ds)
    m2 = (~m1) & (dr > ds)
    rq = np.where(m1, -rr - rs, rq)
    rr = np.where(m2, -rq - rs, rr)
    rr = rr.astype(np.int64)
    rq = rq.astype(np.int64)
    col = rq + (rr - (rr & 1)) // 2
    ok = (col >= 0) & (col < COLS) & (rr >= 0) & (rr < ROWS)
    idx = np.where(ok, rr * COLS + col, -1)
    return idx


def hex_center(idx):
    idx = np.asarray(idx)
    r = idx // COLS
    c = idx % COLS
    x = W * (c + 0.5 * (r & 1))
    y = H * r
    return x + E0, N0 - y


def P(name):
    return os.path.join(RAW, name)


def gj(name):
    with open(P(name), encoding="utf-8") as f:
        return json.load(f)


G1 = "historisierte-administrative_grenzen_g1_2026-01-01_{}_2056.geojson"

# 1. Frontiere nationale, cantons, communes
land = gj(G1.format("land"))
ch = [shape(f["geometry"]) for f in land["features"] if f["properties"]["CODE_ISO"] == "CH"][0]
allidx = np.arange(NH)
cE, cN = hex_center(allidx)
inch = shapely.contains_xy(ch, cE, cN)
print(f"grille {COLS}x{ROWS}, cases en Suisse: {inch.sum()}")

KT_FR = ["Zurich", "Berne", "Lucerne", "Uri", "Schwytz", "Obwald", "Nidwald", "Glaris", "Zoug", "Fribourg",
         "Soleure", "Bâle-Ville", "Bâle-Campagne", "Schaffhouse", "Appenzell Rhodes-Extérieures",
         "Appenzell Rhodes-Intérieures", "Saint-Gall", "Grisons", "Argovie", "Thurgovie", "Tessin", "Vaud",
         "Valais", "Neuchâtel", "Genève", "Jura"]
CAPITALS = ["Zürich", "Bern", "Luzern", "Altdorf (UR)", "Schwyz", "Sarnen", "Stans", "Glarus", "Zug", "Fribourg",
            "Solothurn", "Basel", "Liestal", "Schaffhausen", "Herisau", "Appenzell", "St. Gallen", "Chur",
            "Aarau", "Frauenfeld", "Bellinzona", "Lausanne", "Sion", "Neuchâtel", "Genève", "Delémont"]

kt = gj(G1.format("kanton"))
kt_feats = sorted(kt["features"], key=lambda f: f["properties"]["KTNR"])
kt_geoms = [shape(f["geometry"]) for f in kt_feats]
kt_abbr = [f["properties"]["KTKZ"] for f in kt_feats]
assert [f["properties"]["KTNR"] for f in kt_feats] == list(range(1, 27))

gm = gj(G1.format("gemeinde"))
gm_feats = [f for f in gm["features"] if f["properties"]["GARTE"] == 11 and f["properties"]["CODE_ISO"] == "CH" and f["properties"]["KTNR"]]
gm_geoms = [shape(f["geometry"]) for f in gm_feats]
gm_nr = np.array([f["properties"]["GDENR"] for f in gm_feats])
gm_name = [f["properties"]["GDENAME"] for f in gm_feats]
gm_kt = np.array([f["properties"]["KTNR"] - 1 for f in gm_feats])
gm_area = np.array([f["properties"]["AREA_HA"] for f in gm_feats])
NC = len(gm_feats)
nr2c = {int(n): i for i, n in enumerate(gm_nr)}
print("communes 2026:", NC)

kt_tree = shapely.STRtree(kt_geoms)
gm_tree = shapely.STRtree(gm_geoms)


def pip(tree, E, N):
    pts = shapely.points(np.asarray(E, dtype=float), np.asarray(N, dtype=float))
    res = np.full(len(pts), -1, dtype=np.int64)
    a, b = tree.query(pts, predicate="intersects")
    res[a] = b
    return res


hex_kt = pip(kt_tree, cE, cN)
hex_gm = pip(gm_tree, cE, cN)
# Cases suisses sans canton (rares, bord des lacs): canton le plus proche
miss = np.where(inch & (hex_kt < 0))[0]
if len(miss):
    pts = shapely.points(cE[miss], cN[miss])
    hex_kt[miss] = kt_tree.query_nearest(pts, return_distance=False)[1]
print("cases suisses sans canton apres correction:", int((inch & (hex_kt < 0)).sum()))

# 2. Statistique de la superficie (points 100 m, nomenclature 72 classes)
cls_names = ["bati", "transport", "infra", "loisirs", "vergers", "vignes", "champs", "prairies", "alpages",
             "foret", "bosquets", "lac", "riviere", "improductif", "rocher", "glacier"]
as72 = np.zeros(73, dtype=np.int64)
for c in range(1, 73):
    if c <= 14: k = 0
    elif c <= 23: k = 1
    elif c <= 30: k = 2
    elif c <= 36: k = 3
    elif c in (37, 38, 40): k = 4
    elif c == 39: k = 5
    elif c == 41: k = 6
    elif c <= 44: k = 7
    elif c <= 49: k = 8
    elif c <= 57: k = 9
    elif c <= 60: k = 10
    elif c == 61: k = 11
    elif c <= 63: k = 12
    elif c <= 67: k = 13
    elif c == 68: k = 2
    elif c <= 71: k = 14
    else: k = 15
    as72[c] = k
NK = len(cls_names)
ar = pd.read_csv(P("arealstatistik_2056.csv/arealstatistik_2056.csv"), sep=";",
                 usecols=["E_COORD", "N_COORD", "AS_72", "FJ"])
print("points superficie:", len(ar), "annees:", ar.FJ.min(), "a", ar.FJ.max())
ah = hex_of(ar.E_COORD.values + 50, ar.N_COORD.values + 50)
ok = ah >= 0
lu = np.bincount(ah[ok] * NK + as72[ar.AS_72.values[ok]], minlength=NH * NK).reshape(NH, NK).astype(float)
lu_n = lu.sum(1)
frac = lu / np.maximum(lu_n, 1)[:, None]
del ar

# 3. Altitude (swissALTIRegio, lu a 200 m via les apercus du COG)
DEM = "/vsicurl/https://data.geo.admin.ch/ch.swisstopo.swissaltiregio/swissaltiregio/swissaltiregio_2056_5728.tif"
with rasterio.open(DEM) as src:
    b = src.bounds
    out_w, out_h = int((b.right - b.left) / 200), int((b.top - b.bottom) / 200)
    z = src.read(1, out_shape=(out_h, out_w), masked=True).astype("float64")
    zz = z.filled(np.nan)
    gx = b.left + (np.arange(out_w) + 0.5) * (b.right - b.left) / out_w
    gy = b.top - (np.arange(out_h) + 0.5) * (b.top - b.bottom) / out_h
GX, GY = np.meshgrid(gx, gy)
zh = hex_of(GX.ravel(), GY.ravel())
zv = zz.ravel()
m = (zh >= 0) & np.isfinite(zv) & (zv > -100) & (zv < 5000)
zh, zv = zh[m], zv[m]
zc = np.bincount(zh, minlength=NH)
zs = np.bincount(zh, weights=zv, minlength=NH)
zs2 = np.bincount(zh, weights=zv * zv, minlength=NH)
emean = zs / np.maximum(zc, 1)
estd = np.sqrt(np.maximum(zs2 / np.maximum(zc, 1) - emean ** 2, 0))
emax = np.full(NH, -1e9); np.maximum.at(emax, zh, zv)
emin = np.full(NH, 1e9); np.minimum.at(emin, zh, zv)
del GX, GY, zz

# 4. Population (STATPOP 2025, hectares)
pop = pd.read_csv(P("statistik-bevoelkerung_haushalte_2025_ha_2056.csv"), sep=";")
old = [f"BBM{i:02d}" for i in range(14, 20)] + [f"BBW{i:02d}" for i in range(14, 20)]
pop["A65"] = pop[old].sum(1)
pE, pN = pop.E_KOORD.values + 50, pop.N_KOORD.values + 50
ph = hex_of(pE, pN)
pc = pip(gm_tree, pE, pN)
print("population hectares:", int(pop.BBTOT.sum()), "hors grille:", int(pop.BBTOT[ph < 0].sum()),
      "hors communes 2026:", int(pop.BBTOT[pc < 0].sum()))
def hsum(idx, w):
    k = idx >= 0
    return np.bincount(idx[k], weights=np.asarray(w, dtype=float)[k], minlength=NH)
def csum(idx, w):
    k = idx >= 0
    return np.bincount(idx[k], weights=np.asarray(w, dtype=float)[k], minlength=NC)
h_pop, h_fr, h_65 = hsum(ph, pop.BBTOT), hsum(ph, pop.BB12), hsum(ph, pop.A65)
c_pop, c_fr, c_65 = csum(pc, pop.BBTOT), csum(pc, pop.BB12), csum(pc, pop.A65)
# centre de gravite de la population par commune (pour placer les villes)
c_pE = csum(pc, pop.BBTOT * pE) / np.maximum(c_pop, 1)
c_pN = csum(pc, pop.BBTOT * pN) / np.maximum(c_pop, 1)
del pop

# 5. Emplois (STATENT 2024, hectares)
cols = ["E_KOORD", "N_KOORD", "B08T", "B08EMPT", "B08EMPTS1", "B08EMPTS2", "B08EMPTS3"]
st = pd.read_csv(P("betriebszaehlungen_2024_ha_2056.csv"), sep=";", usecols=cols)
st = st.fillna(0)
sE, sN = st.E_KOORD.values + 50, st.N_KOORD.values + 50
sh = hex_of(sE, sN)
sc = pip(gm_tree, sE, sN)
print("emplois hectares:", int(st.B08EMPT.sum()), "etablissements:", int(st.B08T.sum()))
h_job, h_j1, h_j2, h_j3, h_est = (hsum(sh, st[c]) for c in ["B08EMPT", "B08EMPTS1", "B08EMPTS2", "B08EMPTS3", "B08T"])
c_job, c_j1, c_j2, c_j3 = (csum(sc, st[c]) for c in ["B08EMPT", "B08EMPTS1", "B08EMPTS2", "B08EMPTS3"])
del st

# Les hectares sont arrondis (secret statistique). Pour les totaux communaux, on prend les fichiers
# communaux officiels quand le numero 2026 existe, et la somme des hectares sinon (communes fusionnees).
pg = pd.read_csv(P("statistik-bevoelkerung_haushalte_2025_gmde_2056.csv"), sep=";").set_index("GDENR")
sg = pd.read_csv(P("betriebszaehlungen_2024_gmde_2056.csv"), sep=";").set_index("GDENR")
npg = nsg = 0
for i, nr in enumerate(gm_nr):
    if nr in pg.index:
        r = pg.loc[nr]
        c_pop[i] = r.BBTOT; c_fr[i] = r.BB12
        c_65[i] = sum(r[f"BBM{k:02d}"] + r[f"BBW{k:02d}"] for k in range(14, 20))
        npg += 1
    if nr in sg.index:
        r = sg.loc[nr]
        c_job[i], c_j1[i], c_j2[i], c_j3[i] = (float(r[c]) if not pd.isna(r[c]) else 0.0 for c in ["B08EMPT", "B08EMPTS1", "B08EMPTS2", "B08EMPTS3"])
        nsg += 1
print(f"communes avec chiffres officiels: population {npg}/{NC}, emplois {nsg}/{NC}")

# 6. Niveaux geographiques, formation, votations (par commune)
lev = pd.read_csv(P("../levels.csv"))
lev = lev.set_index("BfsCode")
c_lang = np.zeros(NC, dtype=int); c_urb = np.zeros(NC, dtype=int); c_city = np.zeros(NC, dtype=int)
miss_lev = []
for i, nr in enumerate(gm_nr):
    if nr in lev.index:
        r = lev.loc[nr]
        c_lang[i], c_urb[i], c_city[i] = int(r.SPRGEB2020), int(r.DEGURB2021), int(r.STADTE2020)
    else:
        miss_lev.append(gm_name[i])
print("communes sans niveaux geographiques:", len(miss_lev), miss_lev[:10])

edu = pd.read_csv(P("bildungsstand_2023_gmde_2056.csv"), sep=";").set_index("GDENR")
c_edu = np.full(NC, -1, dtype=int)
for i, nr in enumerate(gm_nr):
    if nr in edu.index and not pd.isna(edu.loc[nr].TERTIARY):
        c_edu[i] = int(round(float(edu.loc[nr].TERTIARY)))
print("communes sans formation:", int((c_edu < 0).sum()))

with open(P("vote_20260927.json"), encoding="utf-8") as f:
    vote = json.load(f)
VOTES = []
c_vote = []
kt_vote = []
for vo in vote["schweiz"]["vorlagen"]:
    vid = vo["vorlagenId"]
    yes = np.full(NC, -1.0); turn = np.full(NC, -1.0)
    ky = [None] * 26
    unmatched = 0
    for k in vo["kantone"]:
        ki = int(k["geoLevelnummer"]) - 1
        if 0 <= ki < 26 and k["resultat"].get("jaStimmenInProzent") is not None:
            ky[ki] = round(float(k["resultat"]["jaStimmenInProzent"]), 1)
        for g in k["gemeinden"]:
            n = int(g["geoLevelnummer"])
            if n in nr2c and g["resultat"].get("jaStimmenInProzent") is not None:
                yes[nr2c[n]] = g["resultat"]["jaStimmenInProzent"]
                turn[nr2c[n]] = g["resultat"]["stimmbeteiligungInProzent"]
            else:
                unmatched += 1
    print(f"votation {vid}: communes sans resultat {int((yes < 0).sum())}, resultats non apparies {unmatched}")
    res = vo["resultat"]
    VOTES.append({"id": vid, "yes": round(res["jaStimmenInProzent"], 1),
                  "turnout": round(res["stimmbeteiligungInProzent"], 1),
                  "accepted": bool(vo["vorlageAngenommen"]),
                  "cantonsYes": sum(1 for x in ky if x is not None and x > 50)})
    c_vote.append((yes, turn)); kt_vote.append(ky)
VOTES[0]["label"] = "Initiative sur la neutralité"
VOTES[1]["label"] = "Initiative sur l'alimentation"

# 7. Selection des cases et terrain
use = inch & (lu_n > 50)
ids = np.where(use)[0]
print("cases retenues:", len(ids))
F = frac[ids]
fi = {n: i for i, n in enumerate(cls_names)}
f_built = F[:, fi["bati"]] + F[:, fi["transport"]] + F[:, fi["infra"]] + F[:, fi["loisirs"]]
f_forest = F[:, fi["foret"]] + F[:, fi["bosquets"]]
f_agri = F[:, fi["vergers"]] + F[:, fi["vignes"]] + F[:, fi["champs"]] + F[:, fi["prairies"]]
f_alp = F[:, fi["alpages"]]
f_water = F[:, fi["lac"]] + F[:, fi["riviere"]]
f_lake = F[:, fi["lac"]]
f_gla = F[:, fi["glacier"]]
f_rock = F[:, fi["rocher"]] + F[:, fi["improductif"]]
f_vine = F[:, fi["vignes"]]
f_field = F[:, fi["champs"]]
em, ex, es = emean[ids], emax[ids], estd[ids]

TERR = ["Lac", "Glacier", "Haute montagne", "Alpage", "Forêt", "Vignoble", "Ville", "Cultures", "Prairie"]
t = np.full(len(ids), 8)
t[f_field >= 0.30] = 7
t[f_built >= 0.40] = 6
t[f_vine >= 0.22] = 5
t[f_forest >= 0.50] = 4
t[(f_alp >= 0.35) & (em >= 1100)] = 3
t[(f_rock + f_gla >= 0.50) | (em >= 2700)] = 2
t[f_gla >= 0.40] = 1
t[f_lake >= 0.50] = 0
# relief: 0 plat, 1 collines, 2 montagnes
relief = np.zeros(len(ids), dtype=int)
relief[(es >= 70) | ((ex - em) >= 220)] = 1
relief[(es >= 170) | (ex >= 2300)] = 2
relief[t == 0] = 0
print("terrains:", {TERR[k]: int(v) for k, v in sorted(Counter(t.tolist()).items())})
print("relief:", Counter(relief.tolist()))

hpop = h_pop[ids]; hjob = h_job[ids]
# rendements facon 4X
food = np.clip(np.round(4.5 * (f_field + 0.8 * F[:, fi["prairies"]] + 0.4 * f_alp + F[:, fi["vergers"]] + f_vine)), 0, 5)
food[t == 0] = 2
prod = np.clip(np.round(2.2 * f_forest + 0.9 * (relief >= 1) + np.log10(1 + h_j2[ids]) * 0.9), 0, 6)
gold = np.clip(np.round(np.log10(1 + h_j3[ids]) * 1.3), 0, 7)

# 8. Communes et cantons
c_hex = hex_of(np.where(c_pop > 0, c_pE, [g.centroid.x for g in gm_geoms]),
               np.where(c_pop > 0, c_pN, [g.centroid.y for g in gm_geoms]))
pos = {int(h): i for i, h in enumerate(ids)}
c_hexi = np.array([pos.get(int(h), -1) for h in c_hex])
# commune sans case (tres petite ou case lacustre): case retenue la plus proche
for i in np.where(c_hexi < 0)[0]:
    g = gm_geoms[i].centroid
    d = (cE[ids] - c_pE[i] if c_pop[i] > 0 else cE[ids] - g.x) ** 2 + (cN[ids] - (c_pN[i] if c_pop[i] > 0 else g.y)) ** 2
    c_hexi[i] = int(np.argmin(d))

kt_pop = np.bincount(gm_kt, weights=c_pop, minlength=26)
kt_job = np.bincount(gm_kt, weights=c_job, minlength=26)
kt_fr = np.bincount(gm_kt, weights=c_fr, minlength=26)
kt_65 = np.bincount(gm_kt, weights=c_65, minlength=26)
kt_j = [np.bincount(gm_kt, weights=w, minlength=26) for w in (c_j1, c_j2, c_j3)]
kt_area = [round(f["properties"]["AREA_HA"] / 100) for f in kt_feats]
kt_ncom = np.bincount(gm_kt, minlength=26)
kt_lang = []
for k in range(26):
    cnt = Counter()
    for i in np.where(gm_kt == k)[0]:
        cnt[int(c_lang[i])] += c_pop[i]
    kt_lang.append([l for l, _ in cnt.most_common() if _ > 0.05 * kt_pop[k]])
kt_cap = []
for k in range(26):
    cand = [i for i in np.where(gm_kt == k)[0] if gm_name[i] == CAPITALS[k]]
    assert len(cand) == 1, (k, CAPITALS[k], cand)
    kt_cap.append(int(cand[0]))
kt_hexes = [ids[hex_kt[ids] == k] for k in range(26)]
kt_emax = []
for k in range(26):
    kt_emax.append(int(max(kt_feats[k]["properties"]["Z_MAX"], 0)))

is_city = (c_city == 1)
for i in kt_cap:
    is_city[i] = True
cities = []
for i in np.where(is_city)[0]:
    cities.append({"c": int(i), "h": int(c_hexi[i]), "cap": int(i) in kt_cap})
cities.sort(key=lambda x: -c_pop[x["c"]])
dup = Counter(c["h"] for c in cities)
print("villes:", len(cities), "cases partagees:", [h for h, n in dup.items() if n > 1][:5])

# 9. Ressources
res = []
hp = pd.read_csv(P("statistik-wasserkraftanlagen_2056.csv/HydropowerPlant.csv"), encoding="utf-8-sig")
ts = pd.read_csv(P("statistik-wasserkraftanlagen_2056.csv/TechnicalSpecification.csv"), encoding="utf-8-sig")
ts = ts.sort_values("Year").groupby("hydropowerPlantR").tail(1).set_index("hydropowerPlantR")
for _, r in hp.iterrows():
    if r.WASTANumber not in ts.index: continue
    s = ts.loc[r.WASTANumber]
    mw = float(s.PerformanceGeneratorMaximum or 0)
    if s.OperationalStatusCode != "os1" or mw < 10: continue
    res.append({"k": "hydro", "n": str(r.Name), "E": float(r._x), "N": float(r._y), "mw": round(mw),
                "gwh": round(float(s.ProductionExpected or 0)), "y": int(r.BeginningOfOperation) if not pd.isna(r.BeginningOfOperation) else None,
                "kt": str(r.Canton)})
print("centrales hydro >= 10 MW en service:", sum(1 for x in res if x["k"] == "hydro"),
      "production attendue totale GWh:", sum(x["gwh"] for x in res if x["k"] == "hydro"))
nk = pd.read_csv(P("kernkraftwerke_2056.csv/NuclearPowerPlant.csv"), encoding="utf-8-sig")
for _, r in nk.iterrows():
    res.append({"k": "nuc", "n": str(r.Name), "E": float(r._x), "N": float(r._y), "ab": str(r.Abbreviation),
                "op": str(r.Operator), "kt": str(r.Canton), "stop": str(r.Abbreviation) == "KKM"})
wd = pd.read_csv(P("windenergieanlagen_2056.csv/Windenergyplants_V1.Plant.Facility.csv"), encoding="utf-8-sig")
for _, r in wd.iterrows():
    res.append({"k": "wind", "n": str(r["name"]), "E": float(r.x), "N": float(r.y),
                "mw": round(float(r.ratedPower or 0) / 1000, 1), "st": str(r.operationalStatus).replace("operationalStatus_", "")})
pv = pd.read_csv(P("photovoltaik-grossanlagen_2056.csv/Project.csv"), encoding="utf-8-sig")
for _, r in pv.iterrows():
    if pd.isna(r._x): continue
    res.append({"k": "pv", "n": str(r.ProjectName), "E": float(r._x), "N": float(r._y),
                "alt": None if pd.isna(r.Elevation) else int(r.Elevation), "kt": str(r.Cantons)})
dm = pd.read_csv(P("stauanlagen-bundesaufsicht_2056.csv/Dam.csv"), encoding="cp1252")
for _, r in dm.iterrows():
    if float(r.DamHeight or 0) >= 100:
        res.append({"k": "dam", "n": str(r.DamName), "E": float(r.x), "N": float(r.y), "hm": round(float(r.DamHeight)),
                    "yr": None if pd.isna(r.ConstructionYear) else int(r.ConstructionYear)})
with open(os.path.join(CONV, "airports.geojson"), encoding="utf-8") as f:
    ap = json.load(f)
for f_ in ap["features"]:
    p = f_["properties"]
    if "public" in (p["TYPE_F"] or ""):
        res.append({"k": "air", "n": str(p["NAME"]), "E": float(p["ARP_EAST"]), "N": float(p["ARP_NORTH"]),
                    "icao": str(p["ICAO"]), "big": p["ICAO"] in ("LSZH", "LSGG")})
# vignes: ressource "de luxe" sur les cases les plus viticoles
for j in np.where(f_vine >= 0.22)[0]:
    e_, n_ = hex_center(ids[j])
    res.append({"k": "vine", "n": "Vignoble", "E": float(e_), "N": float(n_), "pct": int(round(100 * f_vine[j]))})
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "wonders.json"), encoding="utf-8") as f:
    for w in json.load(f):
        res.append({"k": "wonder", "n": w["n"], "E": float(w["E"]), "N": float(w["N"]), "d": w["d"]})
rE = np.array([x["E"] for x in res]); rN = np.array([x["N"] for x in res])
rh = hex_of(rE, rN)
kept = []
for x, h in zip(res, rh):
    j = pos.get(int(h), -1)
    if j < 0: continue
    x["h"] = j
    del x["E"], x["N"]
    kept.append(x)
print("ressources:", Counter(x["k"] for x in kept), "hors carte:", len(res) - len(kept))

# 10. Rail (BAV), sans les trams urbains
TRAM = {"VBZ", "BVB", "TPG", "BERNMOBIL", "VBG", "TN", "tl", "TL", "SVB", "VBL"}
with open(os.path.join(CONV, "rail.geojson"), encoding="utf-8") as f:
    rl = json.load(f)
lines = []
nrm = 0
for f_ in rl["features"]:
    p = f_["properties"]
    if p.get("AbreviationET") in TRAM:
        nrm += 1
        continue
    g = f_["geometry"]
    parts = g["coordinates"] if g["type"] == "MultiLineString" else [g["coordinates"]]
    std = 1 if (p.get("Ecartement") or "").startswith("mm1435") else 0
    for part in parts:
        flat = []
        for e_, n_ in part:
            flat += [int(round((e_ - E0) / 10)), int(round((N0 - n_) / 10))]
        if len(flat) >= 4:
            lines.append([std] + flat)
print("rail: troncons", len(lines), "trams exclus", nrm, Counter(f_["properties"]["AbreviationET"] for f_ in rl["features"]).most_common(30))

# 11. Ecriture
def i8(a): return [int(v) for v in np.round(a)]
hexes = {
    "id": [int(v) for v in ids],
    "t": [int(v) for v in t],
    "rel": [int(v) for v in relief],
    "e": i8(em), "ex": i8(ex),
    "pop": i8(hpop), "fr": i8(h_fr[ids]), "a65": i8(h_65[ids]),
    "job": i8(hjob), "j1": i8(h_j1[ids]), "j2": i8(h_j2[ids]), "j3": i8(h_j3[ids]),
    "fo": i8(100 * f_forest), "ag": i8(100 * f_agri), "bu": i8(100 * f_built), "wa": i8(100 * f_water),
    "gl": i8(100 * f_gla), "vi": i8(100 * f_vine), "ro": i8(100 * f_rock), "al": i8(100 * f_alp),
    "cm": [int(v) for v in hex_gm[ids]], "kt": [int(v) for v in hex_kt[ids]],
    "yf": i8(food), "yp": i8(prod), "yg": i8(gold),
}
communes = {
    "nr": [int(v) for v in gm_nr], "n": gm_name, "kt": [int(v) for v in gm_kt],
    "pop": i8(c_pop), "fr": i8(c_fr), "a65": i8(c_65), "job": i8(c_job),
    "j1": i8(c_j1), "j2": i8(c_j2), "j3": i8(c_j3),
    "lang": [int(v) for v in c_lang], "urb": [int(v) for v in c_urb], "city": [int(v) for v in is_city],
    "edu": [int(v) for v in c_edu], "area": [int(v) for v in gm_area],
    "v": [[round(float(y), 1) for y in yes] for yes, _ in c_vote],
    "vt": [[round(float(tt), 1) for tt in turn] for _, turn in c_vote],
    "h": [int(v) for v in c_hexi],
}
cantons = [{"nr": k + 1, "ab": kt_abbr[k], "n": KT_FR[k], "cap": kt_cap[k], "pop": int(kt_pop[k]),
            "job": int(kt_job[k]), "fr": int(kt_fr[k]), "a65": int(kt_65[k]),
            "j": [int(x[k]) for x in kt_j], "area": int(kt_area[k]), "ncom": int(kt_ncom[k]),
            "lang": kt_lang[k], "zmax": kt_emax[k], "v": [kv[k] for kv in kt_vote]} for k in range(26)]
world = {
    "grid": {"R": R, "E0": E0, "N0": N0, "cols": COLS, "rows": ROWS},
    "terrains": TERR, "hexes": hexes, "communes": communes, "cantons": cantons, "votes": VOTES,
    "national": {"pop": int(c_pop.sum()), "job": int(c_job.sum()), "communes": NC},
}
with open(os.path.join(OUT, "world.json"), "w", encoding="utf-8") as f:
    json.dump(world, f, ensure_ascii=False, separators=(",", ":"))
with open(os.path.join(OUT, "features.json"), "w", encoding="utf-8") as f:
    json.dump({"cities": cities, "resources": kept, "rail": lines}, f, ensure_ascii=False, separators=(",", ":"))

# 12. Controles
print("--- controles ---")
print("population nationale (communes):", int(c_pop.sum()), " cases:", int(hpop.sum()))
print("emplois:", int(c_job.sum()))
for nm in ("Zürich", "Genève", "Basel", "Lausanne", "Bern", "Winterthur", "Luzern", "St. Gallen", "Lugano", "Biel/Bienne"):
    i = gm_name.index(nm)
    print(f"  {nm}: pop {int(c_pop[i])}, etrangers {100*c_fr[i]/max(c_pop[i],1):.1f}%, 65+ {100*c_65[i]/max(c_pop[i],1):.1f}%, emplois {int(c_job[i])}, langue {c_lang[i]}, case {c_hexi[i]}")
area_w = lu_n[ids]
print("part foret (ponderee):", round(float((f_forest * area_w).sum() / area_w.sum()), 3),
      "agri:", round(float((f_agri * area_w).sum() / area_w.sum()), 3),
      "bati:", round(float((f_built * area_w).sum() / area_w.sum()), 3),
      "glacier:", round(float((f_gla * area_w).sum() / area_w.sum()), 3))
print("altitude moyenne des cases min/max:", int(em.min()), int(em.max()), " max absolu:", int(ex.max()))
print("taille world.json:", os.path.getsize(os.path.join(OUT, "world.json")) // 1024, "Ko",
      " features.json:", os.path.getsize(os.path.join(OUT, "features.json")) // 1024, "Ko")
