#!/usr/bin/env node
// Velorona Map side of the sampling parity check. Unlike parity/runner_map.js (Map repo), the fixture gives NO sample points: the Map's own
// terrestrialAnalyze() (web/context.js) chooses how many points to ask for, and the synthetic ground answers each one.
//   node parity/sampling/run_map.js <MAP_REPO> <fixture.json> [...]
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm");
const [mapRepo, ...files] = process.argv.slice(2);
const ctx = vm.createContext({ console });
for (const f of ["net.js", "elevation.js", "linkmath.js", "explain.js", "evidence.js", "mwexposure.js", "context.js"]) {
  vm.runInContext(fs.readFileSync(path.join(mapRepo, "web", f), "utf8"), ctx, { filename: f });
}
ctx.__ground = (fx, points) => {
  const km = (p) => vm.runInContext("haversineDistanceKm", ctx)(fx.link.site_a[0], fx.link.site_a[1], p[0], p[1]);
  const g = fx.ground_km_m;
  return points.map((p) => {
    const d = km(p);
    for (let i = 1; i < g.length; i++) if (d <= g[i][0]) return g[i - 1][1] + ((d - g[i - 1][0]) / (g[i][0] - g[i - 1][0])) * (g[i][1] - g[i - 1][1]);
    return g[g.length - 1][1];
  });
};
(async () => {
  const out = [];
  for (const file of files) {
    ctx.__fx = JSON.parse(fs.readFileSync(file, "utf8"));
    out.push(await vm.runInContext(`(async () => {
      const fx = __fx, L = fx.link;
      const site = (p, name) => ({ name, latitude: p[0], longitude: p[1], source: "FCC ULS record" });
      const data = { source: "FCC ULS public access database: Microwave (l_micro)", frequencies_mhz: L.frequencies_mhz.join(", "), site_a: site(L.site_a, "Site A"),
        site_b: site(L.site_b, "Site B"), site_a_height_m: L.site_a_height_m, site_b_height_m: L.site_b_height_m, height_source: "FCC ULS AN 'Height to Center RAAT'" };
      const heights = fx.typed_heights_m ? { a: fx.typed_heights_m[0], b: fx.typed_heights_m[1] } : undefined;
      const { result: r } = await terrestrialAnalyze([{ kind: "link", data }], async (pts) => __ground(fx, pts), { heights });
      const status = terrainStatus(r);
      const outcome = terrainOutcomeText(status, { nearThreshold: r.nearThreshold, nearSite: !!r.nearSite, heightsByUser: !!r.heightsByUser });
      return { id: fx.id, status, note: outcome.slice(status.length).trim(), samples: r.profile.length, clearance_m: r.terrainClearanceM,
        obstruction_km: r.obstructionDistanceKm };
    })()`, ctx));
  }
  process.stdout.write(JSON.stringify(out));
})();
