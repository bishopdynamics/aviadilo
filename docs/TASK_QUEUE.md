# Task Queue

Agent-worked, ordered queue. Processing rules live in `AGENTS.md` and project-specific overrides in `PROJECT.md`.

## Queue

- [in-progress] **Fast map loading** — [spec](spec/FEATURE_SPEC_fast_map_loading.md), requested 2026-12-28. Show saved tiles immediately and download new ones in short parallel bursts. Approved 2026-12-28. Published as [v0.3.1-dev.1](https://github.com/bishopdynamics/aviadilo/releases/tag/v0.3.1-dev.1); user confirmed on 2026-12-28 that it installs and the map loads much faster; **awaiting next-day check of saved tiles and the user's go-ahead**, then promote to 0.3.1 with version changes only.

No other approved implementation tasks remain after the confirmed 0.3.0 release. New editor-size/speed and collapsible-person-row ideas in docs/TODO.md await their own review/spec. The first external user's traffic-layer and saved-driving-time request is in research/discussion: see [initial provider findings and open decisions](research/traffic-and-travel-times.md). No provider or implementation spec has been selected.

## Awaiting incident evidence

- Intermittent Aircraft unavailable warning: icons are user-confirmed working; no household cause was established. The supplied capture showed a healthy adsb.fi state and no active viewers. Revisit if active-warning diagnostics become available; no runtime fix or warning suppression is claimed. See [investigation](research/intermittent-aircraft-status.md). The separate people-location mismatch is fixed and user-confirmed.

## Completed

- 2026-12-28 — Fire hotspots layer and sensors ([spec](spec/FEATURE_SPEC_fire_hotspots.md)) confirmed by the user on the kiosk. Normal [0.3.0](https://github.com/bishopdynamics/aviadilo/releases/tag/v0.3.0) published as Latest/HACS default.

- 2026-09-09 — Normal [0.2.1](https://github.com/bishopdynamics/aviadilo/releases/tag/v0.2.1) published as Latest/HACS default after explicit sign-off. Actual public ZIP, eight default HACS fresh/update cases and native stable package checks passed. The [quick-start guide](quick-start.md) is ready for additional testers.

- 2026-09-09 — User accepted tile streaming, one-hour basemap retention and singleton/connector refinements through dev.3 and authorized normal0.2.1. Earlier delivery history is preserved in [archive37](handoff/archive_37.md).

- 2026-09-09 — User signed off the original [implementation](spec/ROOT_SPEC.md) and all kiosk/layout/permissions/reference/aircraft/person/marker-layout addenda through v0.2.0-dev.7. Both final user TODO items were marked done in the release commit. Normal [v0.2.0](https://github.com/bishopdynamics/aviadilo/releases/tag/v0.2.0) is published as GitHub Latest/HACS default; actual public ZIP and six default HACS install/update cases passed.
- 2026-09-08 — HACS metadata/topics and normal-channel update repair verified and user-confirmed.
- 2026-09-06 — Initial planning completed by approval of ROOT_SPEC.md.

Detailed implementation and verification history is preserved in [handoff archive 33](handoff/archive_33.md) and [development notes](development.md).
