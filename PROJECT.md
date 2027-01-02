# Project: Aviadilo

A Lovelace map card and companion Home Assistant integration combining aircraft, weather radar, wind, and household locations on one kiosk-friendly map.

This file is **project-owned**: template migrations never touch it. It holds everything about *this* project that agents must know beyond the shared rules in `AGENTS.md`. Where the two conflict, this file wins.

## Project-specific rules

- Release acceptance (2027-01-01): the user confirmed 0.3.2-dev.1 and authorized normal 0.3.2, accepting fast radar loading.

- Radar loading (2027-01-01): the user approved parallel radar downloads with bursts of 40 (RainViewer) and 30 (NOAA). Rolling caps of 50 and 30 starts per minute still apply. See docs/spec/FEATURE_SPEC_fast_radar.md.

- Release acceptance (2026-12-28): the user confirmed 0.3.1-dev.1 on the kiosk and authorized normal 0.3.1, accepting fast map loading.

- Map loading (2026-12-28): the user approved up to 6 parallel OSM tile downloads with a 200-tile burst allowance refilling at 1 per second, and showing expired saved tiles while they refresh. This replaces the earlier serial one-per-second OSM lane. See docs/spec/FEATURE_SPEC_fast_map_loading.md.

- Release acceptance (2026-12-28): the user confirmed 0.3.0-dev.2 on the kiosk and authorized normal 0.3.0, accepting the fire hotspots layer and sensors.

- Fire hotspots (2026-09-14): the user requires a free NASA FIRMS MAP_KEY (no keyless mode), HA sensor entities in v1, NOAA-20/NOAA-21 sources only, 250 km / 24 h defaults, no MODIS; fire perimeters are undecided and deferred. The user's MAP_KEY is stored only in the ignored root `tmp/`; never write it into docs, memories, briefs, logs or commits, and keep FIRMS 403 handling distinguishing quota from a bad key. See docs/spec/FEATURE_SPEC_fire_hotspots.md.

- README audience (2026-09-09): the GitHub project page must let a new end-user complete HACS installation, HA integration setup and their first card directly from the README. Keep developer/toolchain/release-engineering details in linked developer docs; README is the canonical setup path.

- Release acceptance (2026-09-09): the user confirmed the combined0.2.1-dev.3 build and authorized normal0.2.1, accepting tile recovery, one-hour retention and singleton/connector refinements. Broader tester feedback follows this release; keep first-install instructions clear and preserve the prerelease feedback workflow for future changes.

- Marker refinement (2026-09-09): prioritize originally isolated household icons at their true positions; relocated group members use remaining space. Make connectors thicker with strong light/dark contrast. See docs/spec/FEATURE_SPEC_marker_anchor_priority.md.

- Release acceptance (2026-09-09): the user signed off v0.2.0-dev.7 and authorized normal v0.2.0. The original implementation and all feature addenda through marker layout are accepted. Promote the tested behavior without functional changes; future work follows the established prerelease feedback process.

- Household marker preference (2026-09-09): spread overlapping person/device/You are here icons individually by default, with an optional grouping checkbox. Display offsets must retain true-coordinate connectors and must not affect radius or auto-fit. People-only auto-fit uses filtered people/device positions. See docs/spec/FEATURE_SPEC_marker_layout.md.

- People follow-up 2026-09-09: prefer Home Assistant `person` entities for household members, while retaining direct `device_tracker` support and existing selections. Match the stock map's person coordinates/active-zone fallback without reimplementing tracker priority or changing household links. See docs/spec/FEATURE_SPEC_person_locations.md. User diagnostic downloads belong in ignored root `tmp/`; never publish their contents.

- Kiosk permission regression (2026-09-08): asset acceptance must include explicit non-owner regular and read-only HA users. HA automatically makes the first test user an owner; owner-only success is insufficient. Use Aviadilo's authenticated metadata subscription, without changing HA's global event allowlist or granting kiosk administrator access.

- Release workflow preference explicitly endorsed by the user on 2026-09-08: verify changes, publish a prerelease for their hands-on testing, incorporate feedback, then deliver a normal release. Use this as the established Aviadilo workflow; the user considers the prerelease testing pattern the right approach.

- User follow-up 2026-09-08: current kiosk release works very well. Graphical options for hiding layer buttons (fixed saved layers) and auto-sizing height to the page are delivered in v0.2.0-dev.2. See docs/spec/FEATURE_SPEC_map_layout.md; default controls/fixed sizing remain compatible.

- Follow-up direction approved 2026-09-08: production card viewing, dashboard editing, card editing and picker previews must use the same real-data clients, integration cache, upstream fetching and refresh rules. A preview flag must not select synthetic data or a cache-only path. Discuss any technical reason for an exception with the user before implementing it. Synthetic feeds remain confined to development/test harnesses.
- Kiosk refinement retains layer buttons, Recenter, the optional aircraft list and selection popups while removing routine status/weather settings panels. Shared basemap caching, map themes and mutually exclusive wind display modes/color are covered by `docs/spec/FEATURE_SPEC_kiosk_refinement.md` (approved on 2026-09-08; final behavior signed off on 2026-09-09).
- License: MIT, explicitly selected by the user on 2026-09-08. Keep the license notice in the repository and distributed release ZIP.
- Commit the `.bishop/` folder with the project, including app-generated updates. The user explicitly requires it to remain version-controlled (2026-09-07); do not leave those changes out of project commits merely because the app generated them.
- Approved stack (2026-09-06): TypeScript + Lit + Vite + Leaflet, with a companion Python Home Assistant integration for shared data collection and caching.
- Release delivery: normal SemVer tags publish non-prerelease GitHub releases with the compiled aviadilo.zip and become the HACS default; development/RC tags remain prereleases and do not displace Latest. Main commits are not downloadable releases. Upload the ZIP to a draft before publishing, and never replace a published tag/release. The user prioritized repairing standard HACS updates on 2026-09-08.
- HACS installation and updates are required from the first release. Public repository: `https://github.com/bishopdynamics/aviadilo`; use the existing `github` remote and `github/main` upstream. This replaces the template's GitLab/`origin` first-run assumption. CI/release workflows belong in GitHub Actions.
- Compatibility target: the user runs latest Home Assistant and a tablet PC showing the HA dashboard in Chromium. Use HA 2026.9.1 as the current verified stable test baseline (2026-09-06); record the tested Chromium build during acceptance. Support touch and responsive resizing.
- A visual configuration editor is mandatory and must cover all supported settings, including advanced settings. Shared integration options also need graphical configuration.
- Keep public data sources free for the intended household use. Keep provider adapters replaceable and record access/attribution requirements.
- Be conservative with provider APIs: stay at or below half documented request allowances, including aggregate tile downloads, retries, manual refreshes, and multiple clients. A dynamic or unknown limit requires a conservative provider policy.
- Cache and reuse frames/data aggressively across clients and replay, with bounded storage and provider cache rules. The user explicitly reinforced avoiding repeated source requests (2026-09-06). The Claremont spike is intentionally frozen and makes no provider requests when viewed.
- Design around independent aircraft, radar, wind, and household-location layers on one map. The shared map controls the viewport; individual layers must not recenter it independently.
- The user currently uses HACS `weather-radar-card` and values its wind markers/animations. Include optional static and animated wind display in the revised design.
- Target geography is California, North America. Weather source selection approved after the Claremont spike (2026-09-06): radar supports RainViewer (default), NOAA MRMS, and NOAA KSOX; wind uses DWD ICON global only. Other researched weather sources are outside the selected implementation scope.
- Direct `device_tracker` support remains required for existing configurations. The later person-entity follow-up above extends the original tracker-only selection.
- A configurable people-radius filter is mandatory. Apply it before rendering and automatic fitting so distant travellers cannot force the map to zoom out.
- The user approved `docs/spec/ROOT_SPEC.md` in full on 2026-09-06, including aircraft providers/defaults, one shared integration area, cache budgets, transport, HACS packaging, display defaults, and deferrals.
- Implementation began 2026-09-06 with approved slice 1 bootstrap work; do not reopen accepted decisions. First-run setup is complete. Follow the serial slice handoff cadence and use `docs/development.md` for toolchains and verification.
