# SPEC: Fast radar loading

- **Status:** complete — user confirmed 0.3.2-dev.1 and authorized normal [0.3.2](https://github.com/bishopdynamics/aviadilo/releases/tag/v0.3.2) on 2027-01-01. Originally approved: the user approved all three parts and the burst limits on 2027-01-01.
- **Parent:** [ROOT_SPEC.md](ROOT_SPEC.md). Supersedes its serial, evenly spaced radar tile requests. Follows the approach of [FEATURE_SPEC_fast_map_loading.md](FEATURE_SPEC_fast_map_loading.md).
- **Baseline:** normal 0.3.1.

## Summary

Radar disappears and reloads on every zoom or pan, taking 1–3 seconds and sometimes far longer. The card discards every radar tile whenever the view changes, even when the new view uses the same tiles, and new tiles are downloaded one at a time with a forced gap. This spec keeps and reuses tiles, leaves existing radar on screen while new tiles arrive, and downloads in bounded parallel bursts.

## Evidence (2027-01-01)

- RainViewer and MRMS have no detail past zoom 7, KSOX none past 9. At 1280×800 around Claremont, zooms 7 → 12 need 24, 8, 4, 4, 4 and 1 tiles, and after zoom 7 every one is already held. All are discarded and requested again.
- `RadarController.setViewport` releases everything; `AviadiloClient.setSelection` revokes everything; `RadarLayer` hides its canvas on `zoomstart`; the card hides radar until a new manifest arrives after a 300 ms debounce and a round trip.
- Tiles are requested sequentially and drawn only when the last one arrives.
- Real `Scheduler`, fake upstream at measured latency: 4 RainViewer tiles 4.2 s, 4 NOAA tiles 6.3 s. 24 tiles calculate to about 28 s and 46 s.
- Live requests: three RainViewer tiles took 0.62 s each (`max-age=172800`); one NOAA tile took 0.31 s (`max-age=9000`). RainViewer headers advertised 500 requests/60 s and a burst limit of 300; its transition notice documents 100/minute, which remains the planning limit.

## Goals

- Zooming or panning to a view whose tiles are held makes no tile requests and never blanks the radar.
- Otherwise existing radar for the same frame stays visible, correctly positioned, until each new tile replaces its part.
- A cold 24-tile view finishes in about 4 seconds at measured latency, and shows its first tile in under 1 second after the view is acknowledged.
- At most 50 RainViewer and 30 NOAA requests start in any rolling 60 seconds.

## Non-Goals

- Prefetching neighbouring areas or zooms, new settings, other radar sources, wind changes, browser-persistent storage.

## Key Decisions

| Decision | Choice | Rationale / alternatives considered |
| --- | --- | --- |
| Tile retention | The controller holds up to 96 decoded tiles (24 MiB, the existing memory ceiling) across views and frames; the three-frame cap goes | At close zooms a whole loop fits, so replay stops refetching. |
| Placeholders | Only tiles of the *same frame* stand in for missing ones | Mixing times would misrepresent the weather. |
| Frame changes | A new frame replaces the old one only when complete for the view | Keeps loops coherent, as today. |
| Parallelism | RainViewer 6, NOAA 4 per installation; each card requests at most 4 at once | Browsers allow about 6 HTTP/1.1 connections per host; the basemap needs some while radar waits. |
| Burst | RainViewer 40, NOAA 30, refilling at the configured per-minute rate, **and** never more than the configured number in a rolling minute | The user approved up to 90 RainViewer requests in a minute. The rolling cap is stricter and keeps the project's half-of-documented-limit rule (50 of 100). |
| Failures | One timeout or 5xx affects one tile; 429 or 3 consecutive failures pause the lane | Same as the basemap. |
| Delivery | Prerelease 0.3.2-dev.1, then 0.3.2 after kiosk confirmation | Established workflow. |

## Design

- **Scheduler:** `rainviewer` and `noaa` lanes use the existing burst path, which also honours `limit`/`starts`. DWD and aircraft lanes are unchanged. Consumption survives an integration reload.
- **Tile gateway:** raise per-user and total admission so several cards of one login, each with 4 requests, queue instead of receiving 429.
- **Client:** identify retained images by tile identity, not subscription revision. A viewport-only change aborts pending requests but keeps images. A change of entry, source or radar visibility, a disconnect, hide or disposal still clears everything.
- **Controller:** a tile store separate from frames; view changes recompute what is needed and keep the rest. Loading is paused while a new view awaits acknowledgement, and held imagery stays visible.
- **Layer:** stays visible through zoom; draws same-frame placeholders first, then clears and draws each exact tile so transparent colours never blend twice.

## Implementation Plan

1. **(M) [parallel-1] Backend pacing and admission.** Owned: `custom_components/aviadilo/{scheduler,http}.py`, `custom_components/aviadilo/strings.json`, `custom_components/aviadilo/translations/en.json`, `tests/backend/{test_scheduler,test_http,test_service}.py`, `tests/backend/providers/test_radar.py`, `docs/user-guide.md`.
2. **(L) [parallel-1] Card retention and progressive drawing.** Owned: `src/layers/radar/{controller,layer}.ts`, `src/layers/radar/README.md`, `src/data/client.ts`, `src/aviadilo-map.ts`, `dev/runtime.ts`, `tests/frontend/radar/*`, `tests/frontend/data/client.test.ts`, `tests/e2e/card.spec.ts`.
3. **(M) [serial] Acceptance and prerelease.** Orchestrator: full gates, measurement against the goals, package and publish 0.3.2-dev.1.

## Open Questions

None.

## Deferred / Follow-ups

- Prefetching loop frames beyond the next one.
- Downloads already started when the view changes are cancelled and still count against the minute limit. Letting them finish into the cache would stretch the allowance during rapid zooming.

## Change Log

- 2027-01-01 — created from the user's report and measurements; approved by the user.
- 2027-01-01 — implemented. Isolated HA, 1280×900 window, RainViewer fixture with 620 ms latency, same script for both versions:
  - Cold 20-tile view: 25.2 s → 4.1 s, first radar at about 1.4 s including page load.
  - Zooming 5 steps in and 4 out from the native level: 0.3.1 blanked about 0.3 s and made 1–6 requests per step with everything saved; the new build made none and never blanked.
  - Eight rapid zooms mid-load: never blank, complete 7.5 s after the first click with allowance available. After a cold load had used most of the minute's 50 requests, the last edge tiles took 58 s.
- 2027-01-01 — review found a permanent stall: in Chromium `image.decode()` never settles if `src` is cleared right after the call. Decoding and loading now settle on abort regardless, with tests; the affected browser test passed 30 of 30 repeats (previously 25 of 30).
- 2027-01-01 — user confirmed the prerelease and authorized promotion. Normal 0.3.2 changes version metadata only.
