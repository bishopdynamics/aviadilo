# Task Queue

Agent-worked, ordered queue. Processing rules live in `AGENTS.md` and project-specific overrides in `PROJECT.md`.

## Queue

- [in-progress] **Wildfire layer — research and approach (NASA FIRMS).** User promoted the Elefant board card #15 `wildfire-map-layer` on 2026-09-14 and asked for research plus a proposed approach before any spec. Constraint restated by the user: FIRMS fetching must go through the shared integration so data is downloaded once and served to every kiosk. Research delivered in [nasa-firms-wildfire-layer.md](research/nasa-firms-wildfire-layer.md) (Area API + free MAP_KEY, native provider modeled on aircraft, layer-only phase 1). User decided 2026-09-14: MAP_KEY required, sensors in v1, 250 km / 24 h, no MODIS, perimeters deferred. Spec drafted: [FEATURE_SPEC_fire_hotspots.md](spec/FEATURE_SPEC_fire_hotspots.md); two serial implementation slices plus orchestrator acceptance and a 0.3.0-dev.1 prerelease. Spec approved 2026-09-14 (Suomi NPP dropped after NASA's 2026-11-01 retirement notice). Slice 1 (contracts, provider, service, options, sensors) merged to main as e291966 after orchestrator verification and review (691 backend / 450 frontend tests). Slice 2 (card layer, editor, status, fixtures, docs) merged as abb7051 after verification (481 frontend / 699 backend / 45 e2e). Version bumped to 0.3.0-dev.1 with release notes; `make check` passes on main. Next: orchestrator acceptance in isolated HA (fixture mode for card/editor/sensors/roles, then a non-fixture run with the user's MAP_KEY, stored only in ignored root `tmp/`), then tag and publish the 0.3.0-dev.1 prerelease for hands-on testing.

No other approved implementation tasks remain after the confirmed 0.2.1 release. New editor-size/speed and collapsible-person-row ideas in docs/TODO.md await their own review/spec. The first external user's traffic-layer and saved-driving-time request is in research/discussion: see [initial provider findings and open decisions](research/traffic-and-travel-times.md). No provider or implementation spec has been selected.

## Awaiting incident evidence

- Intermittent Aircraft unavailable warning: icons are user-confirmed working; no household cause was established. The supplied capture showed a healthy adsb.fi state and no active viewers. Revisit if active-warning diagnostics become available; no runtime fix or warning suppression is claimed. See [investigation](research/intermittent-aircraft-status.md). The separate people-location mismatch is fixed and user-confirmed.

## Completed

- 2026-09-09 — Normal [0.2.1](https://github.com/bishopdynamics/aviadilo/releases/tag/v0.2.1) published as Latest/HACS default after explicit sign-off. Actual public ZIP, eight default HACS fresh/update cases and native stable package checks passed. The [quick-start guide](quick-start.md) is ready for additional testers.

- 2026-09-09 — User accepted tile streaming, one-hour basemap retention and singleton/connector refinements through dev.3 and authorized normal0.2.1. Earlier delivery history is preserved in [archive37](handoff/archive_37.md).

- 2026-09-09 — User signed off the original [implementation](spec/ROOT_SPEC.md) and all kiosk/layout/permissions/reference/aircraft/person/marker-layout addenda through v0.2.0-dev.7. Both final user TODO items were marked done in the release commit. Normal [v0.2.0](https://github.com/bishopdynamics/aviadilo/releases/tag/v0.2.0) is published as GitHub Latest/HACS default; actual public ZIP and six default HACS install/update cases passed.
- 2026-09-08 — HACS metadata/topics and normal-channel update repair verified and user-confirmed.
- 2026-09-06 — Initial planning completed by approval of ROOT_SPEC.md.

Detailed implementation and verification history is preserved in [handoff archive 33](handoff/archive_33.md) and [development notes](development.md).
