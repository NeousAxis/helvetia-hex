// Teste la méthode de mesure de la page (bloc IMPACT de index.html) sur les données réelles.
// Usage: node build/test_impact.mjs <dossier helvetia>
import fs from "node:fs";
import path from "node:path";

const dir = process.argv[2];
const html = fs.readFileSync(path.join(dir, "index.html"), "utf8");
const block = html.slice(html.indexOf("/* IMPACT-BEGIN */"), html.indexOf("/* IMPACT-END */"));
const Impact = new Function(block + "\nreturn Impact;")();
const W = JSON.parse(fs.readFileSync(path.join(dir, "data/world.json"), "utf8"));
const SR = JSON.parse(fs.readFileSync(path.join(dir, "data/series.json"), "utf8"));
const C = W.communes, N = C.n.length;
const val = (ind) => (c, k) => {
  if (ind === "pv") return C.pop[c] > 0 ? (SR.pv.com[c][k] * 1000) / C.pop[c] : null;
  const v = SR[ind].com[c][k];
  return v === null || v === undefined ? null : v;
};
const labelYear = new Map();
for (const l of SR.labels) { const y = +l.d.slice(0, 4); if (!labelYear.has(l.c) || y < labelYear.get(l.c)) labelYear.set(l.c, y); }
const FLOOR = { pv: 5, heat: 1, ecar: 0.2, no2: 0.5 };
const ctx = (ind) => ({ years: SR[ind].years, val: val(ind), twins: SR.twins, treatedYear: (c) => (labelYear.has(c) ? labelYear.get(c) : null), nCom: N, cache: {}, floor: FLOOR[ind] });
const f = (x) => (x === null || x === undefined ? "n. d." : Math.round(x * 10) / 10);

const bulle = C.n.indexOf("Bulle");
const rb = Impact.estimate(ctx("pv"), bulle, labelYear.get(bulle), 5);
console.log("Bulle, label", labelYear.get(bulle), "solaire 5 ans:", rb.status, "écart", f(rb.gap), "commune", f(rb.dc), "jumelles", f(rb.mean), "fit", f(rb.fit), "jumelles:", (rb.twins || []).map((j) => C.n[j]).join(", "));
console.log("Bulle chauffage:", Impact.estimate(ctx("heat"), bulle, labelYear.get(bulle), 3).status);
console.log("Bulle NO2 5 ans:", (({ status, gap, dc, mean }) => ({ status, gap: f(gap), dc: f(dc), mean: f(mean) }))(Impact.estimate(ctx("no2"), bulle, labelYear.get(bulle), 5)));

const acts = [...labelYear].map(([c, year]) => ({ c, year }));
const H = { pv: 5, heat: 3, ecar: 3, no2: 5 };
for (const ind of ["pv", "no2", "heat", "ecar"]) {
  const cx = ctx(ind);
  const pool = []; for (let j = 0; j < N; j++) if (!labelYear.has(j) && C.pop[j] > 0) pool.push(j);
  const t0 = Date.now();
  const r = Impact.program(cx, acts, H[ind], pool);
  // placebo pur: toutes les communes sans label, dates tirées dans la distribution des labels
  const r2 = Impact.program(cx, pool.slice(0, 400).map((c, i) => ({ c, year: acts[i % acts.length].year })), H[ind], []);
  console.log(`${ind}: mesurées ${r.n}/${r.total}, écart moyen ${f(r.mean)} ± ${f(2 * (r.se || 0))}, positifs ${r.pos}; placebo ${f(r.placebo)} ± ${f(2 * (r.placeboSe || 0))} (n ${r.nPlacebo}); placebo large ${f(r2.mean)} ± ${f(2 * (r2.se || 0))} (n ${r2.n}); ${Date.now() - t0} ms`);
}
const pv25 = SR.pv.nat[SR.pv.nat.length - 1];
console.log("solaire national fin 2025:", Math.round(pv25 / 1000), "MW;", Math.round((pv25 * 1000) / W.national.pop), "W/hab");

// échelle d'appariement (écart interquartile) par année pour le solaire
const q = (a, p) => { const s = a.slice().sort((x, y) => x - y); const i = (s.length - 1) * p, k = Math.floor(i); return s[k] + (s[Math.min(k + 1, s.length - 1)] - s[k]) * (i - k); };
const iqr = SR.pv.years.map((y, k) => { const a = []; for (let c = 0; c < N; c++) { const v = val("pv")(c, k); if (v !== null) a.push(v); } return [y, Math.round((q(a, 0.75) - q(a, 0.25)) * 10) / 10]; });
console.log("IQR solaire par année:", iqr.filter(([y]) => y <= 2012).map(([y, v]) => `${y}:${v}`).join(" "));
