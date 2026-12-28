# SPEC: Fire hotspots layer and sensors (NASA FIRMS)

- **Status:** complete — user confirmed 0.3.0-dev.2 on the kiosk on 2026-12-28 and authorized normal 0.3.0.
- **Inputs:** [research](../research/nasa-firms-wildfire-layer.md), Elefant board card #15 `wildfire-map-layer`, user decisions of 2026-09-14 (require a MAP_KEY; HA sensor entities in v1; 250 km / 24 h defaults; no MODIS; perimeters undecided, treated as deferred).
- **Supersedes:** the ROOT_SPEC non-goal "wildfire overlays" for this addendum only.

## Summary

Add an always-on fire-awareness layer to Aviadilo so Southern California fire season lives in Home Assistant year-round instead of installing and uninstalling Watch Duty each season. A new `nasa_firms` provider in the shared integration polls NASA FIRMS VIIRS active-fire detections for one box around the household anchor, caches them once, and serves them to every kiosk through the existing lease and snapshot machinery. The card renders each detection with its age, satellite, confidence and fire radiative power, and the integration exposes three sensors so HA automations can raise proximity alerts. FIRMS detects heat, not wildfires, and the layer says so; it is situational awareness, never evacuation guidance.

## Goals

- One toolbar layer "Fire" showing every FIRMS VIIRS detection inside the fire radius for a configurable trailing window, colored by age, with a per-detection popup.
- Collection through the shared integration only: one poll per interval regardless of how many kiosks or cards are open, and the poll continues without viewers so sensors stay current.
- A free NASA FIRMS MAP_KEY entered once in the integration options; it never reaches a browser, a log line, a cache key, a snapshot or a diagnostics download.
- Three HA sensors: hotspot count, nearest hotspot distance, newest detection time, each with enough attributes for a "fire within N km" automation.
- Graphical configuration of every setting on both sides, following the existing options flow and schema-driven editor.
- Honest freshness: the status line shows when data was fetched and when the newest detection was acquired, and the popup states that a point is the center of a 375 m satellite pixel.
- Existing layers, viewport rules, pacing policy, packaging and the prerelease → feedback → normal-release workflow are unchanged.

## Non-Goals

- Fire perimeters, incident names, evacuation zones, cameras, red flag warnings or any second fire source (phase 2 candidates, see Deferred).
- Suomi NPP, MODIS or Landsat sources, the FIRMS US/Canada host, WFS or WMS access paths.
- A keyless mode using the hourly regional CSV files.
- `geo_location` entities per detection or per cluster, notifications, or any alerting logic beyond exposing sensors.
- Clustering, ignore zones, learned persistent heat sources, or footprint polygons (follow-ups).
- Any claim that the layer is suitable for tactical or safety-critical decisions.

## Key Decisions

| Decision | Choice | Rationale / alternatives considered |
| --- | --- | --- |
| Source and access path | FIRMS Area API, CSV, sources `VIIRS_NOAA20_NRT` and `VIIRS_NOAA21_NRT`, one request per source, bbox derived from the anchor and fire radius | Keyed path gives 15-minute freshness and US real-time rows within minutes; regional files are hourly, NRT-only and whole-CONUS; WFS caps at 1,000 features; WMS is raster only. User chose to require the key. **Suomi NPP is excluded:** NASA and NOAA end Suomi NPP product delivery at 13:00 UTC on 2026-11-01 ([notice](https://www.earthdata.nasa.gov/data/alerts-outages/suomi-npp-data-product-delivery-cease-november-1-2026)); shipping a source that dies weeks after release is not worth an option. |
| Per-source isolation | Each source is its own scheduler request and cache entry; a failing source leaves the others published, `sources` lists what succeeded, and the layer state is `stale` rather than `unavailable` while at least one source is current | A retired, empty or erroring source must not blank the layer. Sources are a constant list in `const.py`, so adding or removing one later is a one-line change. |
| Key requirement | MAP_KEY is required. Empty key = feature off: no producer, no sensors, card layer reports `configuration_required` with a message naming the options page | Keeps one fetch path and one test matrix. The key is a free one-time email signup. |
| Background collection | When a key is configured, the `fire` product is always desired in `reconcile()`, independent of viewers | Sensors must be current without a kiosk open. Budget is under 1 % of the allowance so there is no reason to gate it. No separate toggle. |
| Day range | Always request `DAY_RANGE=2` (today and yesterday UTC), then filter to the window client-side and sensor-side | `DAY_RANGE=1` means "today UTC" and is nearly empty every evening Pacific time. Two days covers any trailing 48 h window at 2 transactions per source per day. |
| Cadence and floors | Producer interval `fire_interval_s` default 900 s, minimum 300 s; lane spacing `nasa_firms_min_interval_s` default 10 s between the two source requests | 8 transactions per poll against 5,000 per 10 minutes; the 300 s floor keeps even a misconfigured installation under 0.4 %. Follows the aircraft pattern: lane spacing plus producer interval. |
| Radius | Own setting `fire_radius` with the existing radius/unit selector pattern, default 250 km, maximum 500 km; bbox from the anchor | Useful fire range differs from the aircraft radius. Any box under 60° costs the same. |
| Window | Card `fire.window_h` 6–48, default 24; sensor window `fire_sensor_window_h` 1–48, default 24 | Bounded by the two-day request. Card and sensors are independent consumers with their own filters. |
| Confidence | Card `fire.min_confidence` any/nominal/high, default nominal; sensor `fire_sensor_min_confidence`, default nominal | Low confidence is sun glint or weak anomalies; nominal removes most industrial false positives without hiding real fires. |
| Multi-satellite rows | Kept as separate detections; no dedupe or clustering in v1 | Each row is an independent observation with its own time; clustering is a display concern deferred with the ha-nasa-firms 1 km approach as the reference. |
| 403 handling | On 403 the adapter calls the MAP_KEY status endpoint once: if `current_transactions ≥ transaction_limit` raise `ProviderError(429, retry_after=600)`; otherwise raise `ProviderError(403)` so the lane blocks as `configuration_required` | FIRMS returns 403 for both a bad key and an exhausted allowance; the scheduler would otherwise block the lane until reload for a transient quota condition. |
| Host | `firms.modaps.eosdis.nasa.gov` only | The MAP_KEY signup page lives on this host and keys are reported to be host-specific. The `firms2` US/Canada API is deferred. |
| Secret handling | Key stored in the config entry options via a password selector; validated on save with one status call; excluded from cache keys (`nasa_firms:{source}:{bbox}:{day_range}`), snapshots, `info()`, diagnostics and every error string; the adapter never lets an aiohttp exception string reach state or logs | First secret in Aviadilo. Diagnostics already use an allowlist; the rest is discipline enforced by tests. |
| Options validation on network failure | An unreachable status endpoint does not block saving; an explicit invalid-key response does | Cannot verify offline; the runtime surfaces `configuration_required` if the key turns out wrong. |
| Sensors | Three `sensor` entities on one Aviadilo device: hotspot count, nearest hotspot distance (km, device class distance), newest detection (device class timestamp). Distances are measured from the shared anchor | Enough for proximity automations. `geo_location` entities would churn the registry with thousands of entities during a large fire; deferred. Max-FRP sensor deferred. |
| Rendering | Canvas renderer, `L.circleMarker` per detection in a new `fire` pane between wind and aircraft, color by age band, radius lightly scaled by FRP, click/tap popup built with DOM APIs | Thousands of DOM markers are too heavy for a kiosk. Keyboard focus per hotspot is not provided in v1 (deferred). |
| Viewport | `fitPoints()` returns nothing; the layer never pans, fits or recenters | Shared-map rule from ROOT_SPEC. Fires must never drag the map. |
| Snapshot slots | Raise the replay slot cap from 16 to 20; keep the 8 MiB bound | Wind (12) + aircraft (1) + radar (3) already fill 16; `fire` needs one area-keyed slot. |
| Wire contract | New selection flag `layers.fire`, product `fire`, provider `nasa_firms`, event kind `fire-hotspots`, status layer `fire`, capability `fire`; status array `maxItems` 4 | Same shape as aircraft. Both ends in one worker. |
| Attribution | Credits bar gains "NASA FIRMS" linking to earthdata.nasa.gov/firms with the acknowledgement sentence as the link title | FIRMS requests acknowledgement; no other terms apply. |
| Version | Prerelease `0.3.0-dev.1` (Python `0.3.0.dev1`); normal `0.3.0` after feedback | New layer and first entities are a minor version. Established workflow. |

## Design

### Integration

**Provider `custom_components/aviadilo/providers/nasa_firms.py`.** A `RadiusProvider`-shaped adapter with three differences: the URL carries the key while the cache key does not, the body is CSV, and one `fetch()` performs one request per configured source through the scheduler lane and merges whatever succeeded, recording failed sources without aborting the poll. Parse with the stdlib `csv` module in the executor. Accept both confidence spellings (`l/n/h`, `low/nominal/high`). Reject rows with missing or out-of-range coordinates, unparsable `acq_date`/`acq_time`, or unknown satellite codes. Cap at 10,000 records and 4 MiB per response, setting `truncated`. Clip to the fire radius with `within_area()`. Derive `tier` from the `version` suffix (`URT`, `RT`, else `NRT`). Compute `age_s` from `acq_date`+`acq_time` (UTC) at fetch time. Cache each source response under `nasa_firms:{source}:{west},{south},{east},{north}:{day_range}` with 24 h retention.

Record shape (Python `Hotspot` TypedDict, JSON schema `Hotspot`):

| Field | Type | Notes |
| --- | --- | --- |
| `id` | string `^nasa_firms:[A-Za-z0-9_-]{1,64}$` | Stable hash of satellite, acquisition time and rounded coordinates |
| `latitude`, `longitude` | number | Pixel center |
| `acquired` | UTC ISO string | From `acq_date`+`acq_time` |
| `age_s` | number 0–172800 | At fetch time |
| `satellite` | `N20` \| `N21` \| `N` | `N` (Suomi NPP) is accepted by the parser for completeness but not requested |
| `confidence` | `low` \| `nominal` \| `high` | |
| `tier` | `nrt` \| `rt` \| `urt` | |
| `frp_mw` | number ≥ 0 or null | |
| `bright_ti4_k`, `bright_ti5_k` | number or null | |
| `scan_km`, `track_km` | number > 0 or null | Footprint |
| `daynight` | `D` \| `N` | |

Event `fire-hotspots`: envelope fields plus `provider: "nasa_firms"`, `fetched_at`, `sources: string[]`, `window_start`, `records: Hotspot[]` (max 10,000), `truncated: boolean`, `schema_version: 1`.

**Scheduler.** New interval lane `nasa_firms` with floor `max(10, pacing["nasa_firms_min_interval_s"])`, added to `bucket_name()` and the interval-bucket dict. Backoff, Retry-After, coalescing and diagnostics apply unchanged.

**Service.** `Demand.fire: bool`; `products()` adds `fire`. `_register_fire()` mirrors `_register_aircraft()`: capture context, fetch, `publish(context, {"kind": "fire-hotspots", ...})`, late-joiner replay for viewers with `demand.fire`. `reconcile()` adds `fire` to `desired` whenever `config["firms_map_key"]` is non-empty. `publish()`'s expected-kind map gains `("fire-hotspots", "nasa_firms")`. `info()["capabilities"]["fire"]` is `["nasa_firms"]` when a key is configured, else `[]`. Status entries for layer `fire` use the existing states; `configuration_required` carries the message "Add a NASA FIRMS MAP_KEY in the Aviadilo integration options". The latest fire snapshot is retained on the service for sensors, and a dispatcher signal `aviadilo_fire_updated` fires after each publish and on state changes.

**Options flow.** New step `fire` reachable from the menu and the `basic` step chain: `firms_map_key` (password selector, optional), `fire_radius` + unit, `fire_interval_s`, `fire_sensor_window_h`, `fire_sensor_min_confidence`. Validation: radius ≤ 500 km, interval 300–86400, window 1–48. On save with a non-empty key, call the status endpoint; an "invalid" response aborts with `invalid_map_key`; a network failure logs at debug and proceeds. `advanced` step gains `nasa_firms_min_interval_s`. Labels in both `strings.json` blocks and `translations/en.json`. `settings()` defaults come from `DEFAULTS` in `const.py`.

**Sensors `custom_components/aviadilo/sensor.py`.** Platform forwarded from `async_setup_entry` via `async_forward_entry_setups([Platform.SENSOR])` and unloaded symmetrically. Entities are created only when a key is configured (an options change reloads the entry, so this stays consistent). All three share one device (`identifiers={(DOMAIN, entry_id)}`, name "Aviadilo"), `has_entity_name`, unique ids `{entry_id}_fire_{name}`, and subscribe to the dispatcher signal. Filtering uses the sensor window and minimum confidence from options and the fire radius from the anchor. `available` is false while the product state is `unavailable` or `configuration_required`.

| Entity | State | Attributes |
| --- | --- | --- |
| `sensor.aviadilo_fire_hotspots` | count (int) | `newest_acquired`, `oldest_acquired`, `window_h`, `min_confidence`, `sources`, `truncated`, `raw_detections`, `fetched_at` |
| `sensor.aviadilo_nearest_fire_hotspot` | km to nearest filtered detection, 1 decimal; `unknown` when none | `latitude`, `longitude`, `bearing_deg`, `acquired`, `age_s`, `confidence`, `frp_mw`, `satellite`, `tier` |
| `sensor.aviadilo_newest_fire_detection` | timestamp of newest filtered detection; `unknown` when none | `latitude`, `longitude`, `distance_km`, `confidence`, `frp_mw`, `satellite`, `tier` |

**Diagnostics.** `service.diagnostics()` adds fire counts and lane state only. A test asserts the key string appears nowhere in the diagnostics payload, the cache directory listing, the `info()` response or any captured log record.

**Packaging.** `scripts/check_release.py` `REQUIRED` gains `providers/nasa_firms.py` and `sensor.py`. `manifest.json` stays `integration_type: service`; no new Python requirements.

### Contracts

`contracts/command.schema.json` (`layers.fire`), `contracts/event.schema.json` (`Hotspot`, `fire-hotspots`, status `layer` enum, `maxItems` 4, provider enum), `contracts/info.schema.json` (`capabilities.fire`), `contracts/fixtures/cases.json` (valid full event, empty event, truncated event, invalid confidence, out-of-range coordinate, invalid id, oversize records). Regenerate `src/data/types.ts` and `src/config/validators.js`; `src/config/validate.ts` gains geometry checks for the new kind. The card-config schema and defaults are widened in the card slice.

### Card

- `LayerName` gains `fire`; `LAYER_PANES.fire = 400`. Toolbar button, session toggle, `flags()`, `syncDemand()` (area-keyed like aircraft: no viewport re-fetch), `receive()` branch, `health()` entry, `DataLayer` union and status line.
- `src/layers/fire/model.ts` `FireController`: holds the latest event, applies `min_confidence` and `window_h`, exposes filtered records and freshness (`fetched_at`, newest `acquired`, count, truncated). Pure and unit-tested.
- `src/layers/fire/layer.ts` `FireLayer`: one `L.canvas({ pane: 'fire' })`, `L.circleMarker` per filtered record keyed by `id`, incremental diff like aircraft. Style: age bands < 3 h, 3–12 h, 12–24 h, > 24 h with a fixed palette that reads on both themes and on the dark basemap; radius 4–9 px scaled by `log(1 + frp_mw)`; stroke for `high` confidence. Popup (DOM APIs): local time and "N h ago", satellite name, tier, confidence, FRP, brightness, footprint, and the fixed caveat "Center of a 375 m satellite pixel. Heat detection, not necessarily a wildfire." Attribution added on attach, removed on dispose. `fitPoints()` returns `[]`.
- Card config panel `fire`: `min_confidence` (enum), `window_h` (number 6–48), `size_by_frp` (boolean, default true). `layers.fire` default false. Editor renders the panel from the schema; labels in `src/localize/en.ts`. Migration: v1 configs are untouched; v2 gains optional fields with defaults.
- Status/health: "Fire · updated 4 min ago · newest detection 19:00 (3 h ago) · 27 hotspots"; `configuration_required` shows the options message; `truncated` adds "showing the first 10,000".
- Credits bar: "NASA FIRMS".
- `dev/fixtures.ts` gains a synthetic `fire-hotspots` event with mixed ages, confidences and one truncated variant for the offline harness and Playwright.

### Documentation

README gains a "Fire hotspots" section under setup: get a free MAP_KEY from the FIRMS site, paste it into the integration options, turn the layer on, and the caveat paragraph. Quick-start mentions the layer in one line. `docs/development.md` records the new provider and sensors.

## Implementation Plan

1. **Contracts, provider, service, options and sensors (M), `[serial]`.** One worker owns both protocol ends and regenerates the TypeScript types.
   - Owned: `custom_components/aviadilo/providers/nasa_firms.py` (new), `custom_components/aviadilo/sensor.py` (new), `custom_components/aviadilo/{__init__,const,config_flow,models,service,scheduler,cache,websocket,diagnostics}.py`, `custom_components/aviadilo/{strings.json,translations/en.json,manifest.json}`; `contracts/{command,event,info}.schema.json`, `contracts/fixtures/cases.json`; generated `src/data/types.ts`, `src/config/validators.js`, plus `src/config/validate.ts`; `scripts/check_release.py`; `tests/backend/providers/test_fire.py` (new), `tests/backend/{test_service,test_websocket,test_config_flow,test_contracts,test_diagnostics,test_scheduler,test_cache,conftest}.py`, `tests/backend/test_sensor.py` (new); `dev/ha/custom_components/aviadilo_fixture/__init__.py`; `package.json`, `package-lock.json`, `pyproject.toml`, `uv.lock` for the version bump.
   - Worker verification: `make lint`, `uv run pytest`, `npm test` (contracts corpus), `npm run typecheck`; tests must cover CSV parsing and both confidence spellings, day-range choice, radius clipping, record cap and truncation, 403 classification through a fake status endpoint, Retry-After, key absence from cache keys/diagnostics/logs/info, background collection without viewers, lease-driven replay, sensor states and availability, options validation.
2. **Card layer, editor, status, fixtures and docs (M), `[serial]`.**
   - Owned: `contracts/card-config.schema.json`, `contracts/card-defaults.json`, `contracts/fixtures/cases.json` (card-config cases only); `src/layers/fire/{model,layer}.ts` (new), `src/layers/types.ts`, `src/aviadilo-map.ts`, `src/map/status.ts`, `src/data/{client,status}.ts`, `src/config/{types,defaults,migrate}.ts`, `src/config/validators.js` (regenerated), `src/editor/editor.ts`, `src/localize/en.ts`, `src/styles/**` if present; `dev/fixtures.ts`; `tests/frontend/fire/**` (new), `tests/frontend/{map,config,editor,data}/**`, `tests/e2e/card.spec.ts`; `README.md`, `docs/quick-start.md`, `docs/development.md`.
   - Worker verification: `make check` minus the native HA run; e2e cases for toggling the layer, shared feed across two viewers, hidden card dropping demand, `configuration_required` presentation, truncated notice, popup content and no viewport change.
3. **Orchestrator acceptance and prerelease.** Native HA 2026.9.1 with the user's MAP_KEY: options save and invalid-key path, sensors on the device page, layer on all three account roles and both themes, status endpoint transaction count before and after a poll to confirm the weight, kiosk sharing with two browsers, no key in diagnostics download or `home-assistant.log`, public ZIP and HACS prerelease install/update. Publish `0.3.0-dev.1`, gather feedback, then normal `0.3.0`.

## Open Questions

None. The user confirmed the three-sensor set and is obtaining a MAP_KEY for slice 3; slices 1–2 use fakes.

## Deferred / Follow-ups

- Phase 2 fire sources: NIFC WFIGS perimeters and incident points, CAL FIRE incidents, NWS red flag warnings (user undecided 2026-09-14).
- `geo_location` entities per cluster, max-FRP sensor, notifications.
- 1 km clustering, ignore zones, learned persistent heat sources, footprint rectangles, keyboard focus for hotspots.
- Keyless hourly regional CSV mode; FIRMS US/Canada `/usfs/` API on the `firms2` host; MODIS; Suomi NPP for the weeks before its 2026-11-01 retirement.
- Conditional-request support if the Area API turns out to send validators.

## Change Log

- 2026-09-14 — created from the research document and the user's decisions.
- 2026-09-14 — approved. Suomi NPP dropped from the source list after the user spotted NASA's retirement notice; per-source failure isolation and a constant source list added. Budget note updated to 8 transactions per poll.
- 2026-12-28 — User confirmed dev.2 works on the kiosk and requested promotion. Normal 0.3.0 changes version metadata only.
