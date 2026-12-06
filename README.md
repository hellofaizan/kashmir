# Kashmir 3D — walkable Srinagar in the browser

A walkable, streamable 3D model of Srinagar built automatically from open data — elevation, OpenStreetMap,
ML building footprints and satellite imagery — plus hand-modelled landmarks. It runs in any modern browser
with [three.js](https://threejs.org); no plugins, no game engine.

<p align="center">
  <img src="docs/media/ghanta-ghar-day-to-night.gif" width="48%" alt="Orbit around the Ghanta Ghar at Lal Chowk as day turns to night">
  <img src="docs/media/hazratbal-flyby.gif" width="48%" alt="Fly-by of Dargah Hazratbal with Dal Lake and the Zabarwan range behind">
</p>

<p align="center"><i>Left: Ghanta Ghar, Lal Chowk — day to night. Right: fly-by of Dargah Hazratbal.</i></p>

---

## What's in it

| | |
|---|---|
| **Area** | 8 × 11.2 km of central Srinagar, centred on the Ghanta Ghar (Lal Chowk clock tower) |
| **Detailed zones** | Lal Chowk + Rajbagh · Hazratbal Dargah · Fore Shore Road (+ Shalimar Ghat Road) · SKUAST-K + Shalimar Bagh — about 12.6 km² |
| **Everywhere else** | Terrain, satellite photo and water (Dal Lake, the Jhelum), with the mountains around the valley on the horizon |
| **Generated city** | ~28,000 buildings with estimated heights, pitched tin roofs and flat roofs, window rhythms, shopfronts, signboards, tin awnings, street lamps, electric poles with wires, zebra crossings, bridges, river bunds, rooftop water tanks |
| **Hand-modelled landmarks** | Ghanta Ghar (from a night photo of the renovated tower), Dargah Hazratbal, and the main gates of Kashmir University, NIT Srinagar and SKUAST-K |
| **Day / night** | Dusk transition, moon and stars, lamp light pools, lit windows and shops, backlit signs, the tower's eave LEDs, floodlit Dargah |
| **Clock** | The Ghanta Ghar's hands show the real time in Srinagar (IST) |

## Screenshots

| | |
|---|---|
| ![Ghanta Ghar by day](docs/media/01-lalchowk-clocktower-day.jpg) | ![Ghanta Ghar at night](docs/media/02-clocktower-night.jpg) |
| **Ghanta Ghar, Lal Chowk** — three brick tiers, arched jali windows, pagoda eaves | **At night** — LED strips under each eave wash the brickwork |
| ![Lal Chowk from the air](docs/media/03-lalchowk-aerial.jpg) | ![Lal Chowk at night](docs/media/09-lalchowk-night-aerial.jpg) |
| **Lal Chowk and the Jhelum** — bridges, bunds, Hari Parbat and the mountains behind | **Lal Chowk at night** — lit windows, shopfronts and street lamps |
| ![Dargah Hazratbal](docs/media/04-hazratbal-dargah.jpg) | ![Dargah Hazratbal at night](docs/media/05-hazratbal-night.jpg) |
| **Dargah Hazratbal** — marble halls on the real footprint, dome, minaret, chhatris | **Hazratbal at night** — floodlit marble |
| ![Kashmir University Sir Syed Gate](docs/media/06-ku-sir-syed-gate.jpg) | ![NIT Srinagar main gate](docs/media/07-nit-srinagar-gate.jpg) |
| **Kashmir University — Sir Syed Gate** | **NIT Srinagar — main gate** |
| ![SKUAST-K main gate](docs/media/08-skuast-gate.jpg) | ![Dal Lake shore at Hazratbal](docs/media/10-dal-lake-shore.jpg) |
| **SKUAST-K Shalimar — main gate** | **Dal Lake shore** |

## Quick start

You need **Node.js 20+**. The 3D data is generated (see [Building the data](#building-the-data)) and is not
checked in — if `web/public/data/srinagar/` is empty, build it first.

```bash
cd web
npm install
npm run dev
```

Open <http://localhost:5173>, click the screen, and walk.

### Controls

| Key | Action |
|---|---|
| `W` `A` `S` `D` / arrows | Walk |
| Mouse | Look around |
| `Shift` | Run (in fly mode: fly faster) |
| `F` | Toggle fly mode (`Space` up, `C` down) |
| `N` | Day / night |
| `T` | Back to the clock tower |
| `1`–`8` | Jump to a landmark (list shown on the start screen) |
| `Esc` | Pause |

Landmark hotkeys: **1** Ghanta Ghar · **2** Rajbagh · **3** Dargah Hazratbal · **4** Kashmir University ·
**5** NIT Srinagar · **6** Fore Shore Road · **7** SKUAST-K · **8** Shalimar Bagh.

URL options: `?night` starts at night · `?area=lalchowk` loads the small 1.6 km test build.

Walking is limited to the detailed zones (you can't walk on Dal Lake or through buildings); fly mode goes anywhere.

## Building the data

The pipeline is Python. It downloads everything once into `data/raw/` (cached) and writes the browser data to
`web/public/data/srinagar/`.

```bash
# one-time setup (Python 3.12+; uv is optional, plain venv + pip works too)
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python -r pipeline/requirements.txt

cd pipeline
../.venv/bin/python fetch_tiles.py   # elevation + satellite tiles      (first run: a few minutes)
../.venv/bin/python fetch_all.py     # OpenStreetMap + Overture buildings (first run: 10–30 min, Overpass is slow)
../.venv/bin/python build.py 3       # build with 3 worker processes      (~90 s once downloads are cached)
```

The dev server picks up rebuilt data without a restart — just reload the page.
`K3D_TEST=1 python build.py` builds a small Lal Chowk test area into `web/public/data/lalchowk/`.

Output: ~160 MB (125 detailed tiles, 208 water tiles, overview images). Both `data/raw/` and
`web/public/data/` are git-ignored.

### Changing the area

Everything is configured in `AREA` in [`pipeline/common.py`](pipeline/common.py):

- `bounds` — the whole area (local metres east/north of the clock tower, multiples of the 400 m tile size)
- `zones` — the detailed areas: rectangles, circles (lon/lat + radius) or corridors along a line
- `landmarks` — teleport points (lon/lat)
- `models` — placements for the hand-built landmark models

## How it works

```
 NASA SRTM ─┐                       ┌─ terrain (2.5 m, smoothed, rivers & lakes carved)
 OSM ───────┤                       ├─ buildings: footprints → split long blocks → estimated heights → roofs
 Overture ──┼─▶ pipeline/build.py ──┼─ streets: lamps, poles, wires, crossings, bridges, bunds
 Esri sat. ─┘    (Python, parallel) ├─ ground photo per tile with painted roads + baked shadows
                                    └─ 400 m tiles:  full.glb + lod.glb + terrain + collision + trees + street
                                                         │
                                         web/ (three.js) ▼
              coarse layer (10 m terrain + overview photo, always) ─ LOD tiles within ~2 km ─ full tiles within ~500 m
```

**Ground.** Elevation comes from NASA SRTM (via the AWS Terrain Tiles mirror). SRTM measures rooftops and trees
and has voids, so the pipeline despikes it, smooths flat city areas hard and hills gently, then carves the
Jhelum ~3 m below its stone bunds and Dal Lake below its shore.

**Buildings.** OpenStreetMap has only a few hundred buildings around Lal Chowk, so footprints are merged from
[Overture Maps](https://overturemaps.org) (Google Open Buildings + Microsoft ML footprints). Long merged blocks
are cut into shop-sized strips. Almost nothing has a height tag, so heights are estimated from building type,
footprint size, distance to main roads and nearby tagged buildings, with a little per-building variation.
Small rectangular buildings get Kashmiri tin roofs in green, red or grey.

**Details.** Shop walls facing a street get 3D signboards (procedural lettering), tin awnings and blade signs.
Main roads get lamps; side streets get electric poles with sagging wires; main-road junctions get zebra crossings.
Facades use one shader with four window styles, shutters and open shops — and lit windows at night.

**Streaming.** The area is cut into 400 m tiles. The browser always shows a coarse 10 m terrain with a 2 m/px
overview photo, loads simplified buildings within ~2 km, and full detail (0.4 m/px ground photo, signs, street
furniture, collision) within ~500 m. Tile edges have skirts so LOD seams never show. The render resolution adapts
to the machine's frame rate.

**Night.** Lamp and shopfront light pools are baked into one city-wide light map at build time, so hundreds of
lights cost the same as one.

**Landmarks.** The Ghanta Ghar, Dargah Hazratbal and the three university gates are modelled in code with
procedural textures ([`clocktower.js`](web/src/clocktower.js), [`models.js`](web/src/models.js)), from reference
photos. Their placement (position, orientation, footprint) comes from OSM and the satellite image.

## Project structure

```
pipeline/            Python data pipeline
  common.py          area config (bounds, zones, landmarks, models), projections, OSM download
  tiles.py           satellite / elevation tile download + resampling
  overture.py        building footprints from Overture Maps (DuckDB)
  osm.py             OSM JSON → shapely geometry
  geom.py            walls, roofs, pitched roofs, colours
  details.py         block splitting, signboards, awnings, lamps, poles, railings, crossings, tanks
  build.py           the tiled build
  fetch_tiles.py / fetch_all.py   downloads
web/                 three.js app (Vite)
  src/main.js        renderer, sky, sun/moon, day/night, game loop, adaptive resolution
  src/world.js       city-wide assets and shared materials
  src/tiles.js       tile streaming + LOD, walk height / collision queries
  src/player.js      first-person walking, fly mode, teleport
  src/materials.js   ground, facade, signboard and water shaders
  src/night.js       night lighting helpers, lamp halos, stars
  src/street.js      lamps, poles, wires, water tanks
  src/trees.js       instanced trees (currently switched off)
  src/clocktower.js  Ghanta Ghar
  src/models.js      Dargah Hazratbal + university gates
docs/media/          screenshots and GIFs for this README
PLAN.md              roadmap and milestones
```

## Known limitations

- Building heights are estimates; only a handful of buildings in the area have real heights in OSM.
- Generic buildings are boxes with procedural facades; only the landmarks are modelled individually.
- Emblems on the university gates are simplified stand-ins, not the real logos.
- Trees are switched off for now (`SHOW_TREES` in [`web/src/tiles.js`](web/src/tiles.js)).
- No mobile / touch controls yet.

See [PLAN.md](PLAN.md) for what's next.

## Data sources and attribution

- **Map data** © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), ODbL
- **Building footprints** — [Overture Maps Foundation](https://overturemaps.org) (Google Open Buildings, Microsoft ML Building Footprints)
- **Elevation** — NASA SRTM via [AWS Terrain Tiles](https://registry.opendata.aws/terrain-tiles/)
- **Satellite imagery** — Esri World Imagery. Used here for development only; check Esri's terms (or switch to another
  imagery provider) before deploying publicly.
- **Landmark references** — public photographs, used as visual reference only; no photos are included in the app.

---

<sub>README screenshots and GIFs were captured from the running app through the dev server's `/__capture` endpoint (`web/vite.config.js`) and assembled with ffmpeg.</sub>
