"""Helvetia Hex V2: séries temporelles de la transition énergétique et de l'air.

Usage: python -I build_series.py <dl> <dl2> <dl3> <dossier_data>
  dl   : données de la V1 (limites G1 2026)
  dl2  : centrales électriques, registre des bâtiments, CO2 des bâtiments, Reporter Énergie, Cités de l'énergie
  dl3  : limites communales G1 2021 à 2025 (pour rattacher les anciens numéros OFS aux communes 2026)
  data : dossier contenant world.json; écrit series.json
"""
import json, math, os, sys
from collections import Counter
import numpy as np
import pandas as pd
import shapely
from shapely.geometry import shape
import rasterio

DL, DL2, DL3, DATA = sys.argv[1:5]
with open(os.path.join(DATA, "world.json"), encoding="utf-8") as f:
    W = json.load(f)
G = W["grid"]
R, E0, N0, COLS, ROWS = G["R"], G["E0"], G["N0"], G["cols"], G["rows"]
NH = COLS * ROWS
ids = np.array(W["hexes"]["id"])
pos = np.full(NH, -1, dtype=np.int64); pos[ids] = np.arange(len(ids))
NHX = len(ids)
C = W["communes"]
NC = len(C["nr"])
cpop = np.array(C["pop"], dtype=float)
hex_cm = np.array(W["hexes"]["cm"])
hex_pop = np.array(W["hexes"]["pop"], dtype=float)


def hex_of(E, N):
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
    rr = np.nan_to_num(rr, nan=-1).astype(np.int64); rq = np.nan_to_num(rq, nan=-1).astype(np.int64)
    col = rq + (rr - (rr & 1)) // 2
    ok = (col >= 0) & (col < COLS) & (rr >= 0) & (rr < ROWS)
    idx = np.where(ok, rr * COLS + col, 0)
    return np.where(ok, pos[idx], -1)


# Communes 2026, dans l'ordre de world.json
with open(os.path.join(DL, "historisierte-administrative_grenzen_g1_2026-01-01_gemeinde_2056.geojson"), encoding="utf-8") as f:
    gm = json.load(f)
feats = [f for f in gm["features"] if f["properties"]["GARTE"] == 11 and f["properties"]["CODE_ISO"] == "CH" and f["properties"]["KTNR"]]
assert [f["properties"]["GDENR"] for f in feats] == C["nr"], "ordre des communes différent de world.json"
geoms = [shape(f["geometry"]) for f in feats]
tree = shapely.STRtree(geoms)
nr2c = {int(n): i for i, n in enumerate(C["nr"])}


def pip(E, N):
    E = np.asarray(E, dtype=float); N = np.asarray(N, dtype=float)
    res = np.full(len(E), -1, dtype=np.int64)
    ok = np.isfinite(E) & np.isfinite(N)
    pts = shapely.points(E[ok], N[ok])
    a, b = tree.query(pts, predicate="intersects")
    sub = np.full(ok.sum(), -1, dtype=np.int64); sub[a] = b
    res[ok] = sub
    return res


# Anciens numéros OFS (2021 à 2025) vers communes 2026
old2c = dict(nr2c)
for y in range(2021, 2026):
    with open(os.path.join(DL3, f"historisierte-administrative_grenzen_g1_{y}-01-01_gemeinde_2056.geojson"), encoding="utf-8") as f:
        g = json.load(f)
    for ft in g["features"]:
        p = ft["properties"]
        n = int(p["GDENR"])
        if n in old2c or p.get("CODE_ISO") != "CH":
            continue
        rp = shape(ft["geometry"]).representative_point()
        j = int(pip([rp.x], [rp.y])[0])
        if j >= 0:
            old2c[n] = j
print("numéros OFS rattachés aux communes 2026:", len(old2c), "dont anciens:", len(old2c) - len(nr2c))

out = {}

# 1. Solaire photovoltaïque: puissance cumulée par année
PVY = list(range(2000, 2026))
pl = pd.read_csv(os.path.join(DL2, "elektrizitaetsproduktionsanlagen_2056.csv/ElectricityProductionPlant.csv"), encoding="utf-8-sig", low_memory=False)
pv = pl[pl.SubCategory == "subcat_2"].copy()
det = pd.read_csv(os.path.join(DL2, "elektrizitaetsproduktionsanlagen_2056.csv/PlantDetail.csv"), encoding="utf-8-sig", low_memory=False)
det = det[det.ElectricityProductionPlantR.isin(pv.xtf_id)]
pv["hex"] = hex_of(pv._x.values, pv._y.values)
pv["com"] = pip(pv._x.values, pv._y.values)
# sans coordonnées: commune par nom exact
name2c = {}
for i, n in enumerate(C["n"]):
    name2c.setdefault(n, i)
nocoord = pv._x.isna()
pv.loc[nocoord, "com"] = pv.loc[nocoord, "Municipality"].map(lambda s: name2c.get(str(s), -1)).astype(int)
lost = pv[pv.com < 0]
print(f"PV: {len(pv)} installations, {pv.TotalPower.sum()/1000:.0f} MW; sans commune: {len(lost)} ({lost.TotalPower.sum()/1000:.1f} MW)")
# étapes de puissance: la puissance initiale à la mise en service, l'extension (puissance totale moins
# initiale) à la date du dernier détail. Les puissances des lignes de détail contiennent des erreurs
# d'unité (325 pour 3,25 kW), on ne garde donc que leurs dates; les totaux restent ceux des installations.
lastd = det.groupby("ElectricityProductionPlantR").Date.max()
p0 = np.minimum(pv.InitialPower.fillna(pv.TotalPower), pv.TotalPower)
ext = (pv.TotalPower - p0).clip(lower=0)
extd = pv.xtf_id.map(lastd).fillna(pv.BeginningOfOperation)
extd = np.where(pd.to_datetime(extd, errors="coerce") > pd.to_datetime(pv.BeginningOfOperation, errors="coerce"), extd, pv.BeginningOfOperation)
steps = pd.concat([
    pd.DataFrame({"xtf_id": pv.xtf_id.values, "Date": pv.BeginningOfOperation.values, "Power": p0.values}),
    pd.DataFrame({"xtf_id": pv.xtf_id.values, "Date": extd, "Power": ext.values}),
])
steps = steps[steps.Power > 0]
print("PV: puissance initiale", round(p0.sum() / 1000), "MW, extensions", round(ext.sum() / 1000), "MW, mises en service après 2025:",
      round(pv[pd.to_datetime(pv.BeginningOfOperation, errors="coerce").dt.year > 2025].TotalPower.sum() / 1000), "MW")
steps["year"] = pd.to_datetime(steps.Date, errors="coerce").dt.year
steps = steps.merge(pv[["xtf_id", "hex", "com"]], on="xtf_id", how="left")
steps = steps[steps.year.notna() & (steps.year <= 2025)]
steps["yi"] = np.clip(steps.year.astype(int) - PVY[0], 0, len(PVY) - 1)
NY = len(PVY)
def cum(idx_col, n):
    s = steps[steps[idx_col] >= 0]
    a = np.zeros((n, NY))
    np.add.at(a, (s[idx_col].astype(int).values, s.yi.values), s.Power.values)
    return np.cumsum(a, axis=1)
pv_hex = cum("hex", NHX); pv_com = cum("com", NC)
nat_pv = np.zeros(NY); np.add.at(nat_pv, steps.yi.values, steps.Power.values); nat_pv = np.cumsum(nat_pv)
print("PV national fin 2025 (MW):", round(nat_pv[-1] / 1000), " communes:", round(pv_com[:, -1].sum() / 1000), " cases:", round(pv_hex[:, -1].sum() / 1000))
out["pv"] = {"years": PVY, "hex": [[int(round(v)) for v in r] for r in pv_hex], "com": [[int(round(v)) for v in r] for r in pv_com],
             "nat": [int(round(v)) for v in nat_pv]}

# 2. Reporter Énergie: chauffage renouvelable et voitures électriques, une valeur par année (dernier mois disponible)
er = pd.read_csv(os.path.join(DL2, "er_hist/energyreporter_municipality_historized.csv"))
er["d"] = pd.to_datetime(er.energyreporter_date)
er["y"] = er.d.dt.year
last = er.groupby("y").d.max()
ERY = sorted(last.index.tolist())
erl = er[er.d.isin(last.values)].copy()
erl["c"] = erl.bfs_nr.map(lambda n: old2c.get(int(n), -1))
print("Reporter Énergie: dates retenues", [str(pd.Timestamp(d).date()) for d in last.values], "lignes non rattachées:", int((erl.c < 0).sum()), sorted(erl[erl.c < 0].bfs_nr.unique().tolist())[:12])
heat = np.full((NC, len(ERY)), np.nan); ecar = np.full((NC, len(ERY)), np.nan)
nat_heat = []; nat_ecar = []
for k, y in enumerate(ERY):
    s = erl[(erl.y == y) & (erl.c >= 0)]
    ren = s.groupby("c").renewable_heating_count.sum(min_count=1)
    non = s.groupby("c").non_renewable_heating_count.sum(min_count=1)
    tot = (ren + non)
    sh = (ren / tot).dropna()
    heat[sh.index.values, k] = 100 * sh.values
    cars_tot = np.where(s.electric_car_share > 0, s.electric_car_count / s.electric_car_share, np.nan)
    s = s.assign(cars_tot=cars_tot)
    ok = s[s.cars_tot.notna()]
    ec = ok.groupby("c").electric_car_count.sum() / ok.groupby("c").cars_tot.sum()
    ecar[ec.index.values, k] = 100 * ec.values
    nat_heat.append(100 * s.renewable_heating_count.sum() / (s.renewable_heating_count.sum() + s.non_renewable_heating_count.sum()))
    nat_ecar.append(100 * ok.electric_car_count.sum() / ok.cars_tot.sum())
nat = pd.read_csv(os.path.join(DL2, "er_hist/energyreporter_national_historized.csv"))
nat["d"] = pd.to_datetime(nat.energyreporter_date)
chk = nat[nat.d.isin(last.values)]
print("contrôle national chauffage renouvelable (agrégé / fichier national):", [round(x, 1) for x in nat_heat], [round(100 * x, 1) for x in chk.renewable_heating_share.tolist()])
print("contrôle national voitures électriques:", [round(x, 2) for x in nat_ecar], [round(100 * x, 2) for x in chk.electric_car_share.tolist()])
print("communes sans série chauffage:", int(np.isnan(heat[:, -1]).sum()), " voitures:", int(np.isnan(ecar[:, -1]).sum()))
def r1(a): return [[None if np.isnan(v) else round(float(v), 1) for v in r] for r in a]
out["heat"] = {"years": ERY, "dates": [str(pd.Timestamp(d).date()) for d in last.values], "com": r1(heat), "nat": [round(x, 1) for x in nat_heat]}
out["ecar"] = {"years": ERY, "dates": [str(pd.Timestamp(d).date()) for d in last.values], "com": r1(ecar), "nat": [round(x, 2) for x in nat_ecar]}

# 2b. Voitures électriques: parc des véhicules routiers par commune de l'OFS (état au 30 septembre), depuis 2010.
# Remplace la série du Reporter Énergie (depuis 2021 seulement) quand le fichier est présent: une seule source officielle.
# Extraction: disseminate.stats.swiss, CH1.MFZ_IVS / DF_MFZ_0_COMMUNE, clé ._T.100.EL+_T.A (voitures de tourisme, électriques et total)
mfz_path = os.path.join(DL2, "mfz_ev.csv")
if os.path.exists(mfz_path):
    m = pd.read_csv(mfz_path, dtype=str)
    m = m[(m.UV_RV_OWNER_TYPE == "_T") & (m.UV_RV_VEHICLE_GROUP_AND_TYPE == "100") & m.UV_RV_FUEL.isin(["EL", "_T"]) & m.UV_KT_BEZ_GDE.str.fullmatch(r"\d+")]
    m = m.assign(y=m.TIME_PERIOD.astype(int), v=pd.to_numeric(m.OBS_VALUE, errors="coerce"))
    mnat = m[m.UV_KT_BEZ_GDE == "8100"].pivot_table(index="y", columns="UV_RV_FUEL", values="v", aggfunc="sum")
    m = m[m.UV_KT_BEZ_GDE != "8100"]
    m = m.assign(c=m.UV_KT_BEZ_GDE.astype(int).map(lambda n: old2c.get(n, -1)))
    miss = m[m.c < 0]
    print("OFS voitures: numéros non rattachés", sorted(miss.UV_KT_BEZ_GDE.unique().tolist())[:12], "voitures concernées:", int(miss[miss.UV_RV_FUEL == "_T"].v.sum()))
    MY = sorted(m.y.unique().tolist())
    pt = m[m.c >= 0].pivot_table(index=["c", "y"], columns="UV_RV_FUEL", values="v", aggfunc="sum")
    ecar2 = np.full((NC, len(MY)), np.nan)
    for (cc_, yy), row in pt.iterrows():
        if row.get("_T", 0) and row["_T"] > 0 and not np.isnan(row.get("EL", np.nan)):
            ecar2[int(cc_), MY.index(int(yy))] = 100 * row["EL"] / row["_T"]
        elif row.get("_T", 0) and row["_T"] > 0:
            ecar2[int(cc_), MY.index(int(yy))] = 0.0          # aucune voiture électrique enregistrée cette année-là
    natm = [round(float(100 * mnat.loc[y, "EL"] / mnat.loc[y, "_T"]), 2) for y in MY]
    print("OFS voitures: années", MY[0], "à", MY[-1], "national", natm[-3:], "communes sans valeur 2025:", int(np.isnan(ecar2[:, -1]).sum()))
    out["ecar"] = {"years": MY, "dates": [f"{y}-09-30" for y in MY], "com": r1(ecar2), "nat": natm, "src": "OFS"}

# 3. NO2: moyenne annuelle modélisée par l'OFEV, 1990 à 2025
NOY = list(range(1990, 2026))
no2_hex = np.full((NHX, len(NOY)), np.nan)
for k, y in enumerate(NOY):
    u = f"/vsicurl/https://data.geo.admin.ch/ch.bafu.luftreinhaltung-stickstoffdioxid/luftreinhaltung-stickstoffdioxid_{y}/luftreinhaltung-stickstoffdioxid_{y}_2056.tif"
    with rasterio.open(u) as r:
        b = r.bounds
        ow, oh = int((b.right - b.left) / 200), int((b.top - b.bottom) / 200)
        a = r.read(1, out_shape=(oh, ow), masked=True).astype("float64").filled(np.nan)
    gx = b.left + (np.arange(ow) + 0.5) * 200; gy = b.top - (np.arange(oh) + 0.5) * 200
    GX, GY = np.meshgrid(gx, gy)
    h = hex_of(GX.ravel(), GY.ravel()); v = a.ravel()
    m = (h >= 0) & np.isfinite(v) & (v > 0)
    cnt = np.bincount(h[m], minlength=NHX); sm = np.bincount(h[m], weights=v[m], minlength=NHX)
    no2_hex[:, k] = np.where(cnt > 0, sm / np.maximum(cnt, 1), np.nan)
print("NO2: cases sans valeur (2025):", int(np.isnan(no2_hex[:, -1]).sum()), " moyenne des cases 1990 / 2025:", round(np.nanmean(no2_hex[:, 0]), 1), round(np.nanmean(no2_hex[:, -1]), 1))
# commune: exposition pondérée par la population des cases (moyenne simple si personne)
ch_ = np.array(C["h"])
no2_com = np.full((NC, len(NOY)), np.nan)
w = hex_pop + 0.01
for i in range(NC):
    hs = np.where(hex_cm == i)[0]
    if len(hs) == 0:
        hs = np.array([ch_[i]])
    vals = no2_hex[hs]; ww = w[hs][:, None] * np.isfinite(vals)
    no2_com[i] = np.where(ww.sum(0) > 0, np.nansum(vals * ww, 0) / np.maximum(ww.sum(0), 1e-9), np.nan)
nat_no2 = [round(float(np.nansum(no2_hex[:, k] * hex_pop) / hex_pop[np.isfinite(no2_hex[:, k])].sum()), 1) for k in range(len(NOY))]
print("NO2 exposition moyenne de la population 1990 / 2010 / 2025:", nat_no2[0], nat_no2[20], nat_no2[-1])
out["no2"] = {"years": NOY, "hex": r1(no2_hex), "com": r1(no2_com), "nat": nat_no2}

# 4. Chauffage des bâtiments (registre fédéral, état au jour de l'export)
gw = pd.read_csv(os.path.join(DL2, "gebaeude_wohnungs_register_waermequelle_heizung_2056.csv/MAPGEO_GEB_H1.txt"), sep="\t",
                 usecols=["GKODE", "GKODN", "GSTAT", "GENH1", "GGDENR", "GEXPDAT"], encoding="utf-8-sig", low_memory=False)
gexp = str(gw.GEXPDAT.iloc[0])
gw = gw[gw.GSTAT == 1004]
cat = np.full(len(gw), 5)
g = gw.GENH1.values
cat[np.isin(g, [7520, 7530])] = 0                       # fossile: gaz, mazout
cat[np.isin(g, [7501, 7510, 7511, 7512, 7513])] = 1     # pompe à chaleur
cat[np.isin(g, [7540, 7541, 7542, 7543])] = 2           # bois
cat[np.isin(g, [7580, 7581, 7582])] = 3                 # chaleur à distance
cat[np.isin(g, [7560])] = 4                             # électricité directe
known = ~np.isin(g, [7500, 7598, 7599]) & ~np.isnan(g.astype(float))
gh = hex_of(gw.GKODE.values, gw.GKODN.values)
gc = gw.GGDENR.map(lambda n: old2c.get(int(n), -1) if not pd.isna(n) else -1).values
def mix(idx, n):
    k = (idx >= 0) & known
    a = np.zeros((n, 6)); np.add.at(a, (idx[k], cat[k]), 1)
    return a
mh, mc = mix(gh, NHX), mix(gc, NC)
def shares(a):
    t = a.sum(1)
    return {"n": [int(x) for x in t], **{k: [int(round(100 * a[i, j] / t[i])) if t[i] else None for i in range(len(t))] for j, k in enumerate(["fos", "hp", "wood", "dh", "el"])}}
nat_mix = mc.sum(0) / mc.sum()
print(f"chauffage ({gexp}): bâtiments existants {len(gw)}, connus {known.sum()}, part fossile nationale {100*nat_mix[0]:.1f} %, PAC {100*nat_mix[1]:.1f} %, sans commune {(gc<0).sum()}")
out["heating"] = {"date": gexp, "hex": shares(mh), "com": shares(mc)}

# 5. CO2 estimé des bâtiments (OFEV, SIA 380/1): part des bâtiments au-dessus de 20 kg CO2/m² par an
co = pd.read_csv(os.path.join(DL2, "klima-co2_ausstoss_gebaeude_2056.csv/MAPGEO_GEB_CO2.txt"), sep="\t",
                 usecols=["GKODE", "GKODN", "CO2_CLASS", "GEXPDAT"], encoding="utf-8-sig", low_memory=False)
cexp = str(co.GEXPDAT.iloc[0])
co = co[co.CO2_CLASS >= 1]
hi = (co.CO2_CLASS >= 6).values.astype(float)
chx = hex_of(co.GKODE.values, co.GKODN.values)
ccm = pip(co.GKODE.values, co.GKODN.values)
def hishare(idx, n):
    k = idx >= 0
    t = np.bincount(idx[k], minlength=n); s = np.bincount(idx[k], weights=hi[k], minlength=n)
    return [int(round(100 * s[i] / t[i])) if t[i] else None for i in range(n)], [int(x) for x in t]
hh, hn = hishare(chx, NHX); cc_, cn = hishare(ccm, NC)
print(f"CO2 bâtiments ({cexp}): bâtiments classés {len(co)}, part > 20 kg/m²·an {100*hi.mean():.1f} %")
out["co2"] = {"date": cexp, "hex": hh, "com": cc_}

# 6. Cités de l'énergie (label SuisseEnergie): actions communales datées
es = pd.read_csv(os.path.join(DL2, "energiestaedte.csv"))
labels = []
miss = []
for _, r in es.iterrows():
    c = old2c.get(int(r.bfsnummer), -1)
    if c < 0:
        miss.append((int(r.bfsnummer), r.aname)); continue
    labels.append({"c": c, "d": str(r.energiestadtseit).replace("/", "-"), "cat": str(r.kategorie_fr).replace("Cité de l'énergie ", ""), "pts": None if pd.isna(r.punktezahl) else int(r.punktezahl)})
print("Cités de l'énergie rattachées:", len(labels), "non rattachées:", miss[:10])
dup = Counter(l["c"] for l in labels)
print("communes avec plusieurs labels (fusions):", [(C["n"][c], n) for c, n in dup.items() if n > 1][:10])
out["labels"] = sorted(labels, key=lambda l: l["d"])

# 7. Communes semblables (structure): 40 plus proches voisines par commune
hex_e = np.array(W["hexes"]["e"], dtype=float)
elev = np.array([hex_e[hex_cm == i].mean() if (hex_cm == i).any() else hex_e[ch_[i]] for i in range(NC)])
area = np.maximum(np.array(C["area"], dtype=float) / 100, 0.1)
job = np.array(C["job"], dtype=float)
X = np.column_stack([np.log10(cpop + 1), np.log10(cpop / area + 1), elev / 1000, np.log10((job + 1) / (cpop + 1))])
Z = (X - X.mean(0)) / X.std(0)
lang = np.array(C["lang"]); urb = np.array(C["urb"])
tw_i, tw_d = [], []
for i in range(NC):
    d = np.sqrt(((Z - Z[i]) ** 2).sum(1)) + 1.0 * (lang != lang[i]) + 0.5 * np.abs(urb - urb[i])
    d[i] = np.inf
    o = np.argsort(d)[:40]
    tw_i.append([int(x) for x in o]); tw_d.append([round(float(x), 2) for x in d[o]])
out["twins"] = {"i": tw_i, "d": tw_d}
print("voisines de Bulle:", [C["n"][j] for j in tw_i[C["n"].index("Bulle")][:8]])

with open(os.path.join(DATA, "series.json"), "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
print("series.json:", os.path.getsize(os.path.join(DATA, "series.json")) // 1024, "Ko")
