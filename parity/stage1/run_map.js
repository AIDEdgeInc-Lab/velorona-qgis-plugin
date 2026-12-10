#!/usr/bin/env node
// Velorona Map side of the Stage 1 check: the Map's own endpointReading(), calculateExposure() notes and explainResult(), run on the cases
// that parity/stage1/run.py sends on stdin.   node parity/stage1/run_map.js <MAP_REPO> < cases.json
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm");
const ctx = vm.createContext({ console });
for (const f of ["net.js", "elevation.js", "linkmath.js", "explain.js", "evidence.js", "mwexposure.js", "context.js"]) {
  vm.runInContext(fs.readFileSync(path.join(process.argv[2], "web", f), "utf8"), ctx, { filename: f });
}
ctx.__cases = JSON.parse(fs.readFileSync(0, "utf8"));
process.stdout.write(vm.runInContext(`JSON.stringify({
  freshness: __cases.freshness.map((c) => {
    const r = endpointReading(c.readings.map(([t, offset]) => ({ timestampUtc: t === null || offset === null ? null : new Date(Date.parse(t + "Z") - offset * 1000).toISOString() })), Date.parse(c.now));
    return [r.readingUtc, r.withheld];
  }),
  notes: __cases.notes.map((c) => {
    const site = (id) => ({ id, name: id, latitude: 49.0, longitude: -123.0 });
    const link = { id: "L", siteA: site("A"), siteB: site("B"), frequencyGhz: c.ghz, polarization: "V", fadeMarginDb: c.margin, lengthKm: c.km };
    const w = (rate) => ({ rainRateMmH: rate });
    const e = calculateExposure(link, { A: w(c.rain), B: w(c.rain) });
    return [e.severity, e.operationalNote];
  }),
  terrain: __cases.terrain.map((c) => explainResult({ nearThreshold: false, losStatus: c.los_status, clearanceRatio: c.clearance_ratio,
    obstructionDistanceKm: c.obstruction_distance_km, terrainClearanceM: c.terrain_clearance_m })),
})`, ctx));
