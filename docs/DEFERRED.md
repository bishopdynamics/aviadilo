# Deferred

Agent-maintained. Work deliberately **not** done now, mirrored here from the
`## Deferred / Follow-ups` section of each spec so it is not lost when the spec
is finished and filed away.

The agent appends here. Promotion is the user's call: when the time is right the
user moves an item into `docs/TODO.md` (or it becomes a feature spec of its own),
and the agent then removes it from this list.

One line per item: `- <what> — from docs/spec/<file>.md (YYYY-MM-DD)`

- Multiple independent aircraft collection areas/integration profiles — from docs/spec/ROOT_SPEC.md (2026-09-06; approved).
- Optional submission to the default HACS catalogue; custom-repository HACS installation and updates are required in the initial release — from docs/spec/ROOT_SPEC.md (2026-09-06; HACS-first correction).
- Additional weather providers (NDFD, HRRR, ECCC, IEM, etc.); outside the selected source set — from docs/spec/ROOT_SPEC.md (2026-09-06; user-selected source scope).
- Aircraft route/photo enrichment, watchlists, prediction, notifications, and continuous history — from docs/spec/ROOT_SPEC.md (2026-09-06; approved).
- People history and synchronized cross-layer historical replay — from docs/spec/ROOT_SPEC.md (2026-09-06; approved).
- Alerts, lightning, wildfire, additional geographic layers, and a 3D globe — from docs/spec/ROOT_SPEC.md (2026-09-06; approved).
- Additional browser/older-HA support after dedicated compatibility testing — from docs/spec/ROOT_SPEC.md (2026-09-06; approved).
- Alternative basemap providers, native vector dark styles or self-hosted tiles if styling cached Standard raster tiles proves insufficient — from docs/spec/FEATURE_SPEC_kiosk_refinement.md (2026-09-08; approved).

- General weather-client continuity across HA-forced preview element replacement remains unspecified; the shipped behavior is accepted for 0.2.0. Shared data/assets already survive through the common pipeline. See [kiosk refinement](spec/FEATURE_SPEC_kiosk_refinement.md) and [native lifecycle evidence](research/ha-preview-lifecycle.md).

- Tile-streaming follow-up: persistent browser storage, alternative providers and upstream pacing changes remain outside the approved repair; reconsider after measurements. See [tile-streaming spec](spec/FEATURE_SPEC_tile_streaming.md).

- Wildfire layer (later, per user 2026-09-14): ideation lives outside the repo — Elefant board card #15 `wildfire-map-layer` and wiki `AI/personal/todo/house-wide.md` § "Combined map card". Summary: NASA FIRMS is the realistic source (Watch Duty has no public API and should be complemented, not consumed); evaluate the HACS integration `bangboomben/ha-nasa-firms` as a data backend before writing anything; FIRMS detects heat, not fires, so expect industrial false positives; situational awareness only, never safety-critical. Extends the ROOT_SPEC "alerts, lightning, wildfire" deferral above.
