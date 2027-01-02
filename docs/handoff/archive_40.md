# Handoff archive 40

Normal 0.3.0 and 0.3.1 releases, before fast radar loading.

- **2026-12-28 — Normal [v0.3.0](https://github.com/bishopdynamics/aviadilo/releases/tag/v0.3.0) published as Latest after the user confirmed dev.2 on the kiosk.** Release commit `d251200`; all 31 packaged files match dev.2 after version substitution. Public ZIP 1,367,581 bytes, SHA256 `7f2658bed06ecbd7bb61bddaf49050144b64f40bdaffa48b8a0c5dc37bee627a`, identical to the tested candidate. Local gates: 481 frontend, 699 backend, 46 Chromium, lint and types. Publication run 52402486226 and HA/HACS validation 52402482769 passed. **Not rerun:** the native HA smoke test and the HACS install/upgrade cases; their `/tmp` harness no longer exists.
- Three fire tests had failed because their fixture dates aged past the real clock. Fixed in the test file only; the shipped code was unaffected.
- **Normal [v0.3.1](https://github.com/bishopdynamics/aviadilo/releases/tag/v0.3.1) published as Latest from `60659ff` (2026-12-28).** User confirmed 0.3.1-dev.1 on the kiosk ("map loads much faster") and authorized promotion. All 31 files match dev.1 after version substitution. Public ZIP 1,376,499 bytes, SHA256 `4a858e9458bb6c63d84ac7ac207fd5a0a7675ce997a0a0ea2b2bded9dfa00a00`, identical to the tested candidate. Runs 52408586596, 52408582496 and 52408582483 passed. Still unobserved on the real kiosk: expired saved tiles appearing instantly the next day (passed in isolated HA). Policy and measurements: [FEATURE_SPEC_fast_map_loading.md](../spec/FEATURE_SPEC_fast_map_loading.md). Next work comes from the user's TODO ideas; none has a spec.
- The acceptance script is in ignored `tmp/fast-map-accept.mjs`. It onboards an isolated HA, adds the integration and times map tiles in Chromium.
- Browser tests run safely with `npx playwright test --fully-parallel --workers=3` (about 1 minute instead of 2.6).
- Toolchain now lives outside `/tmp`: Node at `~/.local/share/node-v24.20.0-linux-x64/bin`, Python 3.14.2 in uv's default directory. Chromium for Playwright is installed.
- Elefant was connected but returned nothing for Aviadilo searches, so this session's notes are only in the repository.
- User edits in docs/TODO.md remain unstaged and untouched. Only the main worktree exists.
