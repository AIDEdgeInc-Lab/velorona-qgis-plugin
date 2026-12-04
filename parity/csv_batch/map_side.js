// Velorona Map side of the link_template.csv batch parity (adapted from the Map's own parity/csv_crosscheck/map_side.js, Map release/v2.0.0).
// Runs the Map's SHIPPED CSV parser (web/app.js parseLinksCsv) and SHIPPED batch analyzer (web/automation_core.js makeTerrestrialAnalyzer, default
// workflow params k = 4/3, 50 samples) with a deterministic terrain function of (lat, lon) instead of the elevation service. Read-only on the Map.
// Usage: node map_side.js <Map web dir> <csv file>...   -> JSON {file: {errors, results: [{link_id, row, result | error}]}}
const fs = require("fs"), path = require("path"), vm = require("vm");
const WEB = process.argv[2];
const terrain = (lat, lon) => 120 + 60 * Math.sin(lat * 7.3) + 45 * Math.cos(lon * 5.1) + 25 * Math.sin((lat + lon) * 17.0);   // same as csv_batch_parity.py
const app = fs.readFileSync(path.join(WEB, "app.js"), "utf8");
const pctx = vm.createContext({});
vm.runInContext(fs.readFileSync(path.join(WEB, "evidence.js"), "utf8"), pctx);
vm.runInContext(app.slice(app.indexOf("const REQUIRED_COLUMNS"), app.indexOf("async function analyzeOneLink")) + "\nthis.__parse = parseLinksCsv;", pctx);
const ctx = vm.createContext({ console, Date, Math, JSON, Promise, Number, String, Object, Array, Map, Set, Error, RegExp, Infinity, NaN, isNaN, parseFloat,
  Uint8Array, TextEncoder, TextDecoder, URL, URLSearchParams, AbortController, setTimeout, clearTimeout, crypto: globalThis.crypto, fetch: async () => { throw new Error("no network"); } });
for (const f of ["net.js", "linkmath.js", "elevation.js", "explain.js", "evidence.js", "automation_core.js"]) vm.runInContext(fs.readFileSync(path.join(WEB, f), "utf8"), ctx, { filename: f });
const A = vm.runInContext("Automation", ctx);
(async () => {
  const out = {};
  for (const file of process.argv.slice(3)) {
    const text = fs.readFileSync(file, "utf8");
    const v = A.validateLinks(text, { parseLinksCsv: pctx.__parse, validateTerrestrialInputs: vm.runInContext("typeof validateTerrestrialInputs !== 'undefined' ? validateTerrestrialInputs : null", ctx) });
    const params = { k_factor: 4 / 3, n_samples: 50 };
    const analyzer = A.makeTerrestrialAnalyzer({ getElevations: async (pts) => pts.map((p) => terrain(Array.isArray(p) ? p[0] : (p.lat ?? p.latitude), Array.isArray(p) ? p[1] : (p.lon ?? p.lng ?? p.longitude))) });
    const results = [];
    for (const row of v.accepted) {
      try { const r = await analyzer(row, params); delete r.profile; results.push({ link_id: row.link_id, source_row: row.source_row, row, result: r }); }
      catch (e) { results.push({ link_id: row.link_id, source_row: row.source_row, error: String(e.message || e) }); }
    }
    out[path.basename(file)] = { rejected: v.rejected, results };
  }
  console.log(JSON.stringify(out, null, 1));
})();
