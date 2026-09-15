# NASA FIRMS wildfire layer — research and proposed approach

Research pass, 2026-09-14. This is a proposal for discussion, not an approved spec. Origin: Elefant board card #15 `wildfire-map-layer` and the "Combined map card" section of the house-wide to-do wiki page. The user's constraint: **all fire-data fetching goes through the shared Aviadilo integration so data is downloaded once and served to every kiosk**, the same way aircraft, radar and wind already work.

## 1. Summary and recommendation

- **Source: NASA FIRMS VIIRS active-fire detections** (Suomi NPP, NOAA-20, NOAA-21). Free, public-domain, attribution requested, no redistribution or caching restriction found. Watch Duty has no public API and should be complemented, not consumed.
- **Access path: the FIRMS Area API (CSV, bounding box) with a free MAP_KEY**, polled by a new integration provider every 15 minutes. Our budget use is under 1 % of the documented allowance. A keyless hourly fallback exists (regional CONUS CSV files) and is discussed as an option.
- **Build it as a native Aviadilo provider**, following the aircraft collector template, rather than depending on the existing HACS integration `bangboomben/ha-nasa-firms`. That project is worth borrowing ideas from (confidence/FRP filters, 1 km clustering, ignore zones) but is seven weeks old, exposes only cluster centroids as HA entities, and would add a second install/configuration step for every household.
- **Render detections as canvas circle markers** colored by age, with a per-detection popup, a minimum-confidence filter, and a "hours to show" window. No viewport influence, per the shared-map rule.
- **This is situational awareness, not evacuation guidance.** FIRMS detects heat, not wildfires; NASA's own disclaimer advises against tactical or local-scale decisions. The card must say so.

## 2. NASA FIRMS findings

> **Update 2026-09-14 (user-spotted):** NASA and NOAA end delivery of all Suomi NPP products at 13:00 UTC on 2026-11-01 ([NASA notice](https://www.earthdata.nasa.gov/data/alerts-outages/suomi-npp-data-product-delivery-cease-november-1-2026), [NESDIS notice](https://www.nesdis.noaa.gov/news/cessation-of-suomi-national-polar-orbiting-partnership-s-npp-data-users-onafter-november-01-2026)). The spec therefore requests only NOAA-20 and NOAA-21; references to three VIIRS sources below predate that decision.

### 2.1 Access paths

| Path | Key | Area | Freshness | Notes |
| --- | --- | --- | --- | --- |
| Area API `https://firms.modaps.eosdis.nasa.gov/api/area/csv/{MAP_KEY}/{SOURCE}/{W},{S},{E},{N}/{DAY_RANGE}[/{DATE}]` | Free MAP_KEY | Any bbox | NRT within 3 h of overpass; RT/URT rows (US/Canada) within minutes, included in the `*_NRT` sources and tagged in `version` | `DAY_RANGE` 1–5 days, counted from today UTC. [Area API](https://firms.modaps.eosdis.nasa.gov/api/area/) |
| Regional CSV `https://firms.modaps.eosdis.nasa.gov/data/active_fire/{sensor}/csv/{FILE}_USA_contiguous_and_Hawaii_24h.csv` | None | Fixed regions (CONUS + Hawaii) | Files rewritten every 60 min; **NRT rows only** (probe 2026-09-14: 1,960 rows, all `2.0NRT`, newest acquisition 3 h 15 min before the file's `last-modified`) | 160–215 KB per VIIRS satellite, 19 KB MODIS. `ETag`/`Last-Modified` present but **neither `If-None-Match` nor `If-Modified-Since` returned 304** in the probe. |
| WFS GeoJSON `/mapserver/wfs/{REGION}/{MAP_KEY}/` | MAP_KEY | Region + bbox | Updated every 15 min | 1,000 features per request; what ha-nasa-firms uses. [WFS](https://firms.modaps.eosdis.nasa.gov/mapserver/wfs-info/) |
| WMS `/mapserver/wms/fires/{MAP_KEY}/` | MAP_KEY | GetMap bbox | Updated every 15 min | Raster only; no per-detection data, cannot filter by confidence. [WMS](https://firms.modaps.eosdis.nasa.gov/mapserver/wms-info/) |

The keyed status endpoint `https://firms.modaps.eosdis.nasa.gov/mapserver/mapkey_status/?MAP_KEY=…` returns `transaction_limit`, `current_transactions`, `transaction_interval` for a valid key; with an invalid key it returns a plain-text error that does not distinguish a bad key from an exhausted limit. [FIRMS API use](https://firms.modaps.eosdis.nasa.gov/content/academy/data_api/firms_api_use.html)

**Host quirk reported by the ha-nasa-firms author:** FIRMS answers on `firms.modaps.eosdis.nasa.gov` and `firms2.modaps.eosdis.nasa.gov`, and a MAP_KEY may work on only one of them (their issue #2, confirmed with two keys on 2026-08-14). The global Area API documentation uses the first host; the US/Canada `/usfs/api/` variant lives on the second. Treat the host as part of the spike.

### 2.2 Allowance and transaction cost

- "MAP_KEY limit is 5000 transactions / 10-minute interval." Signing up is free by email. [MAP_KEY](https://firms.modaps.eosdis.nasa.gov/api/map_key/)
- The Area API page's own estimator weights a request as `ceil(ceil(Δlon/60) × ceil(Δlat/60) × (VIIRS ? 2 : 0.5) × DAY_RANGE)`. For any bbox under 60° × 60° that is **2 transactions per VIIRS source per day requested**. This is the page's display estimate, not a documented contract; verify with the status endpoint during the spike.
- HTTP 403 is returned for both an invalid key and an exhausted allowance (ha-nasa-firms `api.py`). Our scheduler currently treats non-429 4xx as a configuration error that blocks the lane until reload; the adapter must classify FIRMS 403 more carefully (section 6.2).

### 2.3 Data semantics

VIIRS CSV columns (Area API and regional files): `latitude, longitude, bright_ti4, scan, track, acq_date, acq_time, satellite, [instrument], confidence, version, bright_ti5, frp, daynight`. The regional files spell confidence as `low/nominal/high`; the attribute table documents `l/n/h`. Normalize both. [VIIRS attributes](https://firms.modaps.eosdis.nasa.gov/content/descriptions/FIRMS_VIIRS_Firehotspots.html)

- Position is the **center of a nominal 375 m pixel**, not the fire; `scan`/`track` give the actual footprint in km.
- `confidence`: low = sun glint or weak anomaly (< 15 K); nominal = strong anomaly, no glint; high = saturated pixel.
- `frp`: fire radiative power in MW, integrated over the pixel; saturates for large intense fires, so it ranks small fires better than big ones.
- `version`: collection plus processing suffix (`2.0NRT`, `2.0RT`, `2.0URT`). URT rows are replaced by NRT rows 1–3 h later; RT/URT older than 6 h are removed.
- `acq_date`/`acq_time` are UTC; combine them for age.
- `satellite`: `N` Suomi NPP, `N20` NOAA-20, `N21` NOAA-21.
- Each satellite passes roughly twice a day; three satellites give several looks per day, but **a new ignition can be invisible for hours** between overpasses.
- Not all detections are wildfires: gas flares, industrial rooftops, volcanoes. "In most cases hotspots/fires are vegetation fires, but sometimes a hotspot/fire is a volcanic eruption or the flare from a gas well." [FIRMS FAQ](https://www.earthdata.nasa.gov/data/tools/firms/faq)

### 2.4 Terms and attribution

- Requested acknowledgement: "We acknowledge the use of data and/or imagery from NASA's Fire Information for Resource Management System (FIRMS)…"; short form "NASA FIRMS". [FIRMS](https://www.earthdata.nasa.gov/data/tools/firms)
- "NASA promotes full and open sharing of data." No caching or redistribution restriction was found on any FIRMS page.
- Disclaimer: data provided "as is"; "their use for tactical decision-making or informing about conditions at a local scale are not advised." [LANCE disclaimer](https://www.earthdata.nasa.gov/data/projects/lance/disclaimer)

### 2.5 Volume

Probe on a quiet day (2026-09-14): 27 Suomi NPP detections in a Southern California box (−121…−114, 32.5…36) out of 1,960 for CONUS. During a major fire outbreak a single day can produce thousands of detections in that box. The aircraft provider's existing caps (4 MiB body, 10,000 records) are adequate: 10,000 CSV rows are about 1 MB.

## 3. Existing HACS integration: `bangboomben/ha-nasa-firms`

[Repository](https://github.com/bangboomben/ha-nasa-firms). MIT, created 2026-07-27, last push 2026-08-29 (v0.9.1), 5 stars, 0 open issues, requires HA ≥ 2025.6.

- Fetches FIRMS **WFS GeoJSON** per satellite (SNPP, NOAA-20, NOAA-21, optional MODIS), fixed 15-minute poll, radius 100 km default / 500 km max around one point, 1,000-feature cap with a `truncated` flag and a Repairs notice.
- Filters: minimum confidence, minimum FRP, manual ignore zones (1–20 km), auto-learned persistent heat sources after 60 days.
- Greedy 1 km clustering, strongest FRP as representative, stable cluster ids.
- Exposes sensors (`hotspot_count`, `nearest_distance`, `max_frp`, satellite pass prediction) and one `geo_location` entity per **cluster**, with FRP/confidence/satellites attributes and an SVG marker. No entity carries raw detections. Also pulls MET Norway wind, GeoNames places and CelesTrak TLEs.
- Author's caveats match ours: thermal anomalies not wildfires; hours of blindness between overpasses; a few hundred meters positional tolerance; FIRMS 403 is ambiguous.

**Verdict:** a good reference implementation, not a backend for Aviadilo.

| | Native provider (recommended) | Consume ha-nasa-firms entities |
| --- | --- | --- |
| Setup | Enter a MAP_KEY in Aviadilo options | Install and configure a second HACS integration |
| Data on the map | Every detection, with footprint, age, satellite, confidence, FRP | Cluster centroids only |
| Fetch policy | Our scheduler, cache, half-allowance floors, diagnostics | Theirs (fixed 15 min, WFS, 1,000 cap, host fallback) |
| Kiosk sharing | Already solved by the service/lease model | Solved by HA state, but rendering reads `hass.states` like the people layer |
| Risk | New provider and the first secret field in Aviadilo | Dependency on a seven-week-old single-author project |

Both satisfy "download once, serve many kiosks" technically. The native route keeps the layer inside the existing real-data pipeline and needs no extra install, which matters for the external users.

## 4. Complementary public sources (later)

- **NIFC WFIGS** current perimeters and incident points: public ArcGIS FeatureServer, no key, `?f=json` works. The natural "phase 2" layer: named incidents, acres, containment, polygons.
- **CAL FIRE incidents** JSON/GeoJSON at `incidents.fire.ca.gov` returned data keylessly; the `www.fire.ca.gov` host blocked scripted access. State-responsibility fires only.
- **NWS red flag warnings** via `api.weather.gov/alerts/active?area=CA&event=Red Flag Warning`, no key, User-Agent required.
- **InciWeb** RSS/KML only. **Watch Duty** has no public API; its API appears only as a paid add-on.
- Home Assistant core has no fire-detection integration; `geo_location` platform precedents are `usgs_earthquakes_feed`, `nsw_rural_fire_service_feed`, `geo_json_events`.

## 5. Fit with the existing architecture

The aircraft feed is the template for a polled point feed. Everything below refers to current code.

- **Provider:** `RadiusProvider` in `custom_components/aviadilo/providers/base.py` already does bbox-from-anchor, cached GET with validators, `ProviderError` with Retry-After, body/record caps, `within_area()` clipping and `cache.put()`. A `nasa_firms` provider subclasses the same shape with its own `address()`, `normalize()` (CSV, not JSON) and record type.
- **Scheduler:** one serial lane per provider (`scheduler.py`), interval or per-minute buckets, exponential backoff capped at 900 s, Retry-After honored, coalescing on `(provider, key)`. A new `nasa_firms` interval lane with a hard floor is the enforcement point of the half-allowance policy.
- **Service:** `Producer(provider, key, interval, fetch, consume)` registered in `service.py`; `_collect()` runs only while a viewer's lease demands the product and cancels when the last viewer leaves. Snapshot replay to late joiners, status broadcast and `configuration_required`/`unavailable` states come for free.
- **Transport:** `aviadilo/subscribe` selection `layers` object and the `EVENTS` union in `websocket.py`, mirrored in `contracts/command.schema.json`, `contracts/event.schema.json`, `contracts/fixtures/cases.json`, generated `src/data/types.ts` and `src/config/validators.js`. Both ends of this protocol belong to one worker.
- **Cache:** opaque keys, per-provider retention in `cache.py`. The FIRMS key must not appear in the cache key or any log line; the scheduler already formats only the status code.
- **Config:** `config_flow.py` steps `basic/anchor/advanced`; `validate_settings` enforces "options can only be more conservative than defaults" for `provider_pacing` keys by name suffix. There is **no secret field anywhere yet**; diagnostics use an allowlist and never dump entry data, so a MAP_KEY stays out automatically.
- **Card:** controller + Leaflet layer pairs (`src/layers/aircraft/`), hard-coded layer lists in `src/layers/types.ts`, `src/aviadilo-map.ts` (compose, flags, receive, toolbar, health), `src/map/status.ts`, `src/config/defaults.ts`, `src/editor/editor.ts`. Attribution is a hard-coded credits bar. The editor renders scalar fields from the JSON schema automatically.
- **Packaging:** `scripts/check_release.py` enumerates required runtime modules; a new provider file must be added there.

Closed enumerations that a fourth layer must widen: `LAYERS`/`PROVIDERS`/`layer` enums in `websocket.py`; `maxItems: 3` on the status array in the event schema; `Demand` and `publish()` kind map in `service.py`; `info()` capabilities; `LayerName`, `LAYER_PANES`, `DataLayer` and the panel arrays on the card side. None is hard; they are just many.

## 6. Proposed design (phase 1)

### 6.1 Product shape

- New optional layer **Fire** (label "Fire hotspots (NASA FIRMS)"), off by default in the saved card until the user turns it on, with a toolbar button like the other layers.
- Markers: one circle marker per detection on a canvas renderer (thousands of points must stay cheap), pane between wind and aircraft. Color by age (bright for < 6 h, fading through 24 h), radius modulated lightly by FRP. Optional footprint rectangle from `scan`/`track` at high zoom is a follow-up.
- Popup per detection: age and UTC time, satellite, confidence, FRP, brightness, processing tier (URT/RT/NRT), and a one-line caveat "center of a 375 m satellite pixel; heat source, not necessarily a wildfire".
- Card settings: minimum confidence (any/nominal/high, default nominal), hours to show (6–72, default 24), marker style (age/FRP), show low-confidence toggle. All in the visual editor via the schema.
- Status/health: the existing per-layer status shows "Fire data updated N min ago, newest detection HH:MM UTC" and the `configuration_required` state when no valid key is set, with the message pointing at integration options.
- Attribution: "NASA FIRMS" credit with the acknowledgement text as the link title.
- No viewport influence; `fitPoints()` returns nothing for this layer (fires must never drag the map).

### 6.2 Collection policy

- Provider `nasa_firms`, sources `VIIRS_SNPP_NRT`, `VIIRS_NOAA20_NRT`, `VIIRS_NOAA21_NRT` (MODIS optional, off by default: 1 km pixels add little in Southern California).
- Area: the shared anchor with its own **fire radius** (default 250 km, max 500 km) converted to a bbox. Separate from the aircraft radius because the useful ranges differ.
- Cadence: default 15 min, hard floor 5 min (FIRMS map updates every 5 min; RT/URT arrive within minutes). Demand-driven like radar: collect only while a viewer shows the layer. No background collection in phase 1.
- Request: `DAY_RANGE=2` always. `DAY_RANGE=1` means "today UTC" and returns almost nothing right after 17:00 Pacific. Filter to the card's window client-side.
- Budget: 3 sources × 2 days × 2 = **12 transactions per poll**. At 15 min that is at most 12 per 10-minute window, 0.24 % of 5,000; at the 5-minute floor 24, 0.5 %. The half-allowance policy (2,500 per window) is not remotely approached even with retries, and the status endpoint can confirm the actual weight during the spike.
- Cache: one entry per source, key `nasa_firms:{source}:{bbox}:{day_range}` (never the MAP_KEY), retention 24 h, provider expiry honored. Multi-satellite rows are kept separate; dedupe is a rendering concern.
- Errors: 429 and 5xx follow the existing backoff. **403** is ambiguous, so the adapter asks the status endpoint once: if `current_transactions ≥ transaction_limit`, treat as 429 with a 10-minute Retry-After; otherwise raise the configuration error so the lane blocks and the card shows "check your MAP_KEY". Never log the URL.
- MAP_KEY lives in the config entry (options flow, password selector), is never sent to the browser, never appears in diagnostics, cache keys, snapshot payloads or error messages, and is validated during the options step with one cheap status call.
- Per-record normalization: parse CSV with the stdlib module off the event loop, reject malformed rows, cap at 10,000 records, compute `age_s` from `acq_date`+`acq_time`, map confidence words and letters to one enum, keep `version` tier, `frp`, `bright_ti4`, `scan`, `track`, `daynight`, `satellite`.

### 6.3 Wire contract

New selection flag `layers.fire`, new event kind `fire-hotspots` with `provider`, `fetched_at`, `sources`, `records[]`, `truncated`, plus the layer in the status array (raise `maxItems` to 4) and in `info()` capabilities. Contract fixtures gain valid and invalid cases. The frontend validator gets the geometry checks the other kinds have.

### 6.4 Implementation shape (for the eventual spec)

1. `[serial]` Contracts: schemas, fixtures, generated types, `Demand`/`LayerName` widening, status `maxItems`, packaging allowlist. One worker.
2. `[serial]` Integration: provider, scheduler lane, cache retention, service producer, options flow with the secret field and validation, tests modeled on `tests/backend/providers/test_aircraft.py`.
3. `[serial]` Card: controller + layer, editor panel, status/health, attribution, fixtures in `dev/fixtures.ts`, vitest and Playwright coverage.
4. Orchestrator: native HA check with the three account roles, real MAP_KEY smoke against the live API once, prerelease for hands-on testing, then normal release.

Serial is deliberate: the protocol has two ends and the card work depends on the real event shape. Worktree cost for this toolchain outweighs the parallelism.

## 7. Open decisions for the user

1. **Key model.** (a) Require a free FIRMS MAP_KEY: 15-minute cadence, RT/URT rows within minutes, bbox-scoped requests. (b) Keyless only: hourly CONUS files, NRT only, roughly 3 h behind, larger downloads. (c) Both, keyless as the zero-setup default and a key unlocking the fast path. Recommendation: **(a)** for phase 1; (c) adds a second fetch path and test matrix for a slower product, and the key is a one-time free email signup that also gives the external users their own quota.
2. **Layer only, or HA entities too?** A `hotspot_count` sensor and `nearest_distance` sensor would let HA automations replace Watch Duty's proximity alerts. Aviadilo currently has no entities at all, and sensors need collection to run without a viewer (background collection). Recommendation: **layer only in phase 1**; record entities and background collection as the phase 2 candidate together with perimeters.
3. **Default fire radius** (proposed 250 km) and **default window** (proposed 24 h).
4. **Whether to include MODIS** as an optional source. Recommendation: no.
5. **Whether phase 2 (NIFC perimeters and incident names) should be specified now** as an addendum or wait for phase 1 feedback. Recommendation: wait.

## 8. Follow-up candidates (to mirror into DEFERRED once a spec exists)

- NIFC WFIGS perimeters and incident points as a second fire layer; CAL FIRE incidents; NWS red flag warnings.
- HA `geo_location`/sensor entities and background collection for proximity automations.
- Footprint rectangles from `scan`/`track`; ignore zones or learned persistent heat sources for industrial false positives; 1 km clustering as a display option.
- FIRMS US/Canada `/usfs/` API on the second host if URT latency proves materially better than the global sources.

## 9. What was and was not verified

- Verified by direct request (2026-09-14): keyless regional CSV files for SNPP, NOAA-20, NOAA-21 and MODIS exist and return data; the SNPP file held only NRT rows with a 3 h lag; `ETag` and `Last-Modified` are present but conditional requests returned 200; the status endpoint returns a text error for an invalid key.
- Verified from documentation: Area API templates, sources, `DAY_RANGE` 1–5, the 5,000-per-10-minute limit, the estimator's weighting, column meanings, latency tiers, attribution text and disclaimer.
- **Verified with the user's MAP_KEY (2026-09-14, one NOAA-20 request, generic Southern California box, `DAY_RANGE=2`):**
  - Header: `latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,instrument,confidence,version,bright_ti5,frp,daynight`. The keyed API includes `instrument` and spells confidence as letters (`l/n/h`); the keyless files omit `instrument` and use words. Parse by header name and accept both spellings.
  - `acq_time` is **not zero-padded** (`943` for 09:43 UTC). Parse as an integer, then split hours and minutes.
  - Response `content-type` is `text/plain;charset=UTF-8`, not `text/csv`; `cache-control: no-cache`; no `ETag` or `Last-Modified`, so there is nothing to revalidate against.
  - Transaction weight: the status counter went from 0 to 4 after one `DAY_RANGE=2` VIIRS request, confirming 2 per source per day. Two sources per poll cost 8.
  - The host quirk was not exercised; the key worked on `firms.modaps.eosdis.nasa.gov`, which is the only host the spec uses.
- The key itself is stored only in the ignored root `tmp/` directory for acceptance testing and must never be committed, logged, or written into docs or memories.
