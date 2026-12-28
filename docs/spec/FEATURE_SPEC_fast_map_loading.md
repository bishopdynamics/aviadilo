# SPEC: Fast map loading

- **Status:** complete — user confirmed 0.3.1-dev.1 on the kiosk and authorized normal [0.3.1](https://github.com/bishopdynamics/aviadilo/releases/tag/v0.3.1) on 2026-12-28.
- **Parent:** [ROOT_SPEC.md](ROOT_SPEC.md). Supersedes the "at least 1 second between upstream starts, one in flight" decision in [FEATURE_SPEC_kiosk_refinement.md](FEATURE_SPEC_kiosk_refinement.md) and the unchanged-pacing decision in [FEATURE_SPEC_tile_streaming.md](FEATURE_SPEC_tile_streaming.md).
- **Baseline:** normal 0.3.0.

## Summary

The user reports basemap tiles arriving at about one per second. That is exactly what the integration does: OpenStreetMap (OSM) downloads run one at a time, at least one second apart, for the whole installation. Tiles already saved on disk go through the same lane again whenever they expire, which happens about daily. This spec shows saved tiles immediately and downloads new ones in short parallel bursts, without raising the long-run request ceiling.

## Evidence (2026-12-28)

- Real `OsmProvider`/`Scheduler`/`Cache` with a fake upstream: 16 new tiles took 15.2 s (150 ms upstream latency) and 15.2 s (100 ms). Fresh cached tiles took about 0.01 s in total.
- The same 16 tiles requested 11 hours later, all on disk, took 16.0 s: expired tiles wait for a refresh before they are shown.
- Four single OSM requests: 0.05–0.11 s each. Headers were `max-age` 88,190–95,775 s with `Age` 44,841–50,901 s, so roughly 10–14 hours of freshness remained, plus `stale-while-revalidate=604800`. `asset_http.directives` drops that last directive.
- Worst-alignment tile counts at whole zoom levels: 1024×600 is 20 tiles, 1280×800 is 30, 1920×1080 is 54. At one per second those are the cold load times in seconds.
- Any single timeout or 5xx response pauses the whole tile lane for at least 30 seconds.
- The [OSM tile policy](https://operations.osmfoundation.org/policies/tiles/) (read 2026-12-28) publishes no request rate or connection limit. It requires honouring cache headers, identification and fetching only what is being viewed, and it reserves the right to block heavy use.

## Goals

- A view whose tiles are on disk appears without waiting for OSM, for up to 7 days after those tiles expire.
- A new 30-tile view finishes in about 2 seconds with 100 ms upstream latency, instead of about 30.
- One failed tile does not stall the others.
- The long-run OSM request ceiling stays at one per second for the installation.

## Non-Goals

- Prefetching, offline maps or seeding; OSM prohibits these.
- A different or simpler map style, or another tile provider. That is the separate "simpler map" TODO.
- Changes to aircraft, weather, fire or photo request pacing.

## Key Decisions

| Decision | Choice | Rationale / alternatives considered |
| --- | --- | --- |
| Expired saved tiles | Honour `stale-while-revalidate`: return the saved tile at once and refresh it in the background | OSM's own headers allow it. Adds no requests. Never applies with `no-cache`, `no-store`, `must-revalidate` or `proxy-revalidate`. |
| New tile downloads | Up to 6 in parallel, drawing on an allowance of 200 requests that refills at 1 per second | 200 covers about six full 1280×800 views back to back. The refill equals today's ceiling, so sustained use is no heavier. Alternatives: only lowering the interval (still serial), or unlimited parallelism (risks a block). |
| Background refresh | One at a time, at most 1 per second, only when no viewer is waiting for a tile; draws on the same allowance | Visible tiles always come first. |
| Failures | A single timeout or 5xx retries only that tile. Pause the lane on 429, honouring `Retry-After`, or after 3 consecutive failures | Keeps protection against a real outage without a 30-second stall for one bad request. |
| Existing setting | Keep **OpenStreetMap minimum interval**; it becomes the refill interval, and the burst is 200 divided by it | Saved configurations hold an explicit 1, so they get the new behavior with no migration. Anyone who chose a slower value stays slower. |
| Delivery | Prerelease 0.3.1-dev.1, then 0.3.1 after kiosk confirmation | Established workflow. |

## Design

- `providers/asset_http.py`: retain `stale-while-revalidate` (same bounds as `stale-if-error`) and add a helper that decides whether an expired entry may be shown while refreshing. Tiles saved by 0.3.0 lack the directive, so each waits for one last refresh after upgrading.
- `providers/osm.py`: `lookup` returns an allowed expired entry marked `stale` and requests a coalesced background refresh. Refresh tasks are owned and bounded, stop on close, reload and cache clear, and never publish into a newer cache generation.
- `scheduler.py`: give a bucket optional concurrency, burst allowance and failure tolerance. Defaults reproduce today's serial behavior exactly, so every other provider is unchanged. The consumed allowance and cooldowns survive an integration reload.
- `Cache` writes are serialized and synced to disk. Verify that parallel downloads are not held back by this; if they are, return the tile before its write completes.
- The card needs no protocol change: it already accepts `X-Aviadilo-Cache: stale` and requests up to 8 tiles at once. A displayed stale tile is replaced the next time that view loads.
- User guide: update the pacing paragraph and the setting's description.

## Implementation Plan

1. **(M) [serial] Backend loading policy and tests.** One worker, because the scheduler and provider changes depend on each other.
   - Owned files: `custom_components/aviadilo/{scheduler,service}.py`, `custom_components/aviadilo/providers/{osm,asset_http}.py`, `custom_components/aviadilo/strings.json`, `custom_components/aviadilo/translations/en.json`, `tests/backend/test_scheduler.py`, `tests/backend/test_service.py`, `tests/backend/test_assets.py`, `tests/backend/providers/test_osm.py`, `docs/user-guide.md`.
   - Verify: parallel limit, allowance use and refill, stale tile shown before its refresh, viewer priority over refresh, single failure isolation, 429 pause, reload retention, cache clear during refresh, and unchanged behavior for other providers. Full `make check`.
2. **(M) [serial] Acceptance and prerelease.** Orchestrator: isolated Home Assistant with a synthetic tile source; measure new, saved and expired views against the goals; package, publish and verify 0.3.1-dev.1.

## Open Questions

None. The user approved the request policy on 2026-12-28.

## Deferred / Follow-ups

- Blurred lower-zoom tiles as placeholders while new tiles load; reconsider after measuring this change.

## Change Log

- 2026-12-28 — created from the user's report, measurements and a fresh read of the OSM tile policy.
- 2026-12-28 — approved by the user, explicitly including 6 parallel downloads and the 200-tile burst cap.
- 2026-12-28 — implemented and accepted locally. Isolated HA, 40-tile 1920×1080 view, 100 ms fake latency: new view 38.7 s → 0.82 s; expired saved view 0.056 s (0.3.0 took 7.7 s for 9 tiles). `assets.py` and its tests were added to the slice so background refreshes keep the dashboard Referer. The refresh queue holds 64 tiles.
- 2026-12-28 — user confirmed much faster loading and authorized promotion before the next-day check of expired saved tiles. Normal 0.3.1 changes version metadata only.
