# Walkable 3D Kashmir — Plan

Goal: a walkable, browser-based 3D Srinagar built automatically from open data,
starting at **Lal Chowk**, growing outward later by changing coordinates.

- **Origin (0,0,0):** Ghanta Ghar clock tower, OSM way `671970123`
  — `34.0712724 N, 74.8106107 E`
- **Coordinates:** local metres. three.js `x = east`, `y = up`, `z = south` (−z is north).
- **Phase 1 area:** 1.6 km × 1.6 km square centred on the clock tower
  (includes the Jhelum from Amira Kadal to Zero Bridge side, Residency Road,
  Polo View, Maisuma, Hari Singh High Street).

## Data sources

| What | Source | Notes |
|---|---|---|
| Elevation | NASA SRTM (30 m) via AWS Terrain Tiles (`terrarium` PNG, z15) | No account needed. SRTM is a surface model (includes roofs/trees) so it is smoothed, then the river is carved. |
| Streets, water, parks, trees, tagged buildings | OpenStreetMap via Overpass API | Cached in `data/raw/`. OSM has only ~300 buildings around Lal Chowk. |
| Missing building footprints | Overture Maps (Google Open Buildings + Microsoft ML footprints) via DuckDB | Adds ~4,900 buildings that don't overlap OSM ones. |
| Ground photo | Esri World Imagery tiles, z18 (~0.5 m/px here) | Dev/prototype use. Check licence before a public deploy (alternatives: Mapbox, Bing, Sentinel-2). |

## Pipeline (Python, `pipeline/`)

All steps cache their downloads, so re-running is fast. `python pipeline/build.py` writes everything to `web/public/data/<area>/`.

1. **Ground** — DEM → smoothed heightmap (2.5 m grid). River polygons carved
   ~4 m below the bunds (the Jhelum has stone embankments). Output: `terrain.bin` + `meta.json`.
2. **Ground texture** — satellite resampled onto the local metre grid, then roads painted
   (asphalt), water painted, baked ambient occlusion around building footprints. Output: `ground.jpg`.
3. **Buildings** — OSM footprints, extruded, split into 200 m tiles for culling. Output: `buildings.glb`.
4. **Building heights** — use `height` / `building:levels` when tagged; otherwise estimate from
   building type, footprint size, distance to main roads, and the median of tagged neighbours,
   plus deterministic per-building jitter so the skyline isn't uniform.
   Small rectangular buildings get pitched tin roofs (green/red/grey CGI, very Kashmiri); others get flat roofs with parapets.
   Roof tops are textured with the satellite photo.
5. **River & bridges** — water surface mesh at a set level, bridge decks for highways tagged `bridge=yes`.
6. **Trees** — OSM `natural=tree` plus vegetation detected in the satellite photo (green index),
   outside buildings/roads/water. Low-poly instanced chinar/poplar shapes.
7. **Landmarks (high detail)** — hand-built procedural models: Ghanta Ghar first
   (brick shaft, clock faces at 19 m, green pyramid roof). Later: Jamia Masjid, Khanqah, Shankaracharya, Hari Parbat.
   Blender is used here for anything too fiddly to generate in code.
8. **Small details** — shop signboards/banners on ground floors facing busy streets, street lights,
   electric poles & wires, kiosks, railings along the bund.
9. **Walk data** — collision mask (buildings + water blocked, bridges open) at 0.5 m, and a walk-height grid (terrain + bridge decks).

## Browser app (three.js + Vite, `web/`)

- First-person walking: pointer lock, WASD/arrow keys, Shift to run, ground following, building collision.
- Fly mode (`F`) to look around from above.
- Sky, sun, fog, shadows, slowly moving water.
- Later: tiled streaming with LOD (simple geometry far away), adjustable resolution for slow machines, mobile touch controls.

## Milestones

- [x] **M1 — Walkable Lal Chowk:** ground + satellite + buildings + estimated heights + river + bridges + clock tower + trees + walking + mountain backdrop.
- [x] **M2 — Detail:** long ML blocks split into shop-sized buildings, 3D signboards + blade signs + tin awnings, 4 window styles (incl. arched), street lamps, electric poles with wires, bund parapet, rooftop water tanks, road centre lines.
- [x] **M2.5a — Crossings & night:** 166 zebra crossings back from main-road junctions; `N` toggles day/night (dusk transition, moon, stars, lamp light pools on ground + facades, lamp halos, lit windows, open shops and backlit signs, floodlit clock tower). `?night` in the URL starts at night.
- [ ] **M2.5b — Life:** parked cars / autos / Tata Sumos, hand carts, kiosks at the chowk.
- [x] **M3 — Scale (zones):** tiled streaming with three detail levels (coarse 10 m terrain + overview photo everywhere,
  simplified buildings within ~2 km, full detail within ~500 m), adaptive render scale, landmark hotkeys.
  Detailed zones: **Lal Chowk + Rajbagh, Hazratbal Dargah, Fore Shore Road (+ Shalimar Ghat Road), SKUAST-K + Shalimar Bagh**;
  everything between them (Dal Lake) gets terrain, satellite photo and water only. Zones are configured in `pipeline/common.py`.
- [x] **Ghanta Ghar, exact:** three brick tiers with arched jali windows, carved corner strips, pagoda eaves with scalloped
  valances, gilded clock stage with four dials showing real IST, flared roof, spire; night LED wash like the real tower.
- [x] **M3.5 — Landmarks (from reference photos, `web/src/models.js`):** Dargah Hazratbal (halls on the real footprint,
  domed block, drum, dome with crescent finial, minaret, chhatris, night floodlighting); main gates of Kashmir University
  (Sir Syed Gate), NIT Srinagar and SKUAST-K Shalimar. Trees switched off for now (`SHOW_TREES` in `web/src/tiles.js`).
- [ ] **Next landmarks:** Shalimar Bagh terraces/fountains, Lal Chowk market facades around the tower.
- [ ] **M4 — Kashmir:** generic pipeline that builds any lat/lon (Pahalgam, Gulmarg, Sonamarg) — mountains need coarser terrain LOD.
