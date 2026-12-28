# Handoff Main Index

## Current

- **2026-12-28 — Normal [v0.3.0](https://github.com/bishopdynamics/aviadilo/releases/tag/v0.3.0) published as Latest after the user confirmed dev.2 on the kiosk.** Release commit `d251200`; all 31 packaged files match dev.2 after version substitution. Public ZIP 1,367,581 bytes, SHA256 `7f2658bed06ecbd7bb61bddaf49050144b64f40bdaffa48b8a0c5dc37bee627a`, identical to the tested candidate. Local gates: 481 frontend, 699 backend, 46 Chromium, lint and types. Publication run 52402486226 and HA/HACS validation 52402482769 passed. **Not rerun:** the native HA smoke test and the HACS install/upgrade cases; their `/tmp` harness no longer exists.
- Three fire tests had failed because their fixture dates aged past the real clock. Fixed in the test file only; the shipped code was unaffected.
- **Normal [v0.3.1](https://github.com/bishopdynamics/aviadilo/releases/tag/v0.3.1) published as Latest from `60659ff` (2026-12-28).** User confirmed 0.3.1-dev.1 on the kiosk ("map loads much faster") and authorized promotion. All 31 files match dev.1 after version substitution. Public ZIP 1,376,499 bytes, SHA256 `4a858e9458bb6c63d84ac7ac207fd5a0a7675ce997a0a0ea2b2bded9dfa00a00`, identical to the tested candidate. Runs 52408586596, 52408582496 and 52408582483 passed. Still unobserved on the real kiosk: expired saved tiles appearing instantly the next day (passed in isolated HA). Policy and measurements: [FEATURE_SPEC_fast_map_loading.md](../spec/FEATURE_SPEC_fast_map_loading.md). Next work comes from the user's TODO ideas; none has a spec.
- The acceptance script is in ignored `tmp/fast-map-accept.mjs`. It onboards an isolated HA, adds the integration and times map tiles in Chromium.
- Browser tests run safely with `npx playwright test --fully-parallel --workers=3` (about 1 minute instead of 2.6).
- Toolchain now lives outside `/tmp`: Node at `~/.local/share/node-v24.20.0-linux-x64/bin`, Python 3.14.2 in uv's default directory. Chromium for Playwright is installed.
- Elefant was connected but returned nothing for Aviadilo searches, so this session's notes are only in the repository.
- User edits in docs/TODO.md remain unstaged and untouched. Only the main worktree exists.

## Archives
- `archive_39.md` — fire hotspots prereleases before confirmation and normal 0.3.0.
- `archive_38.md` — README/traffic-research state before the fire hotspots prerelease.


- `archive_37.md` — confirmed dev.3 behavior and prior queue before normal0.2.1 release.

- `archive_36.md` — one-hour cache delivery before marker-priority refinement.

- `archive_35.md` — tile-streaming dev.1 delivery before confirmation and one-hour refinement.

- `archive_34.md` — verified normal0.2.0 release before tile-streaming implementation.

- `archive_33.md` — final prerelease and task history before explicit sign-off and normal 0.2.0 release.

- `archive_32.md` — person support delivery before confirmation and final marker-layout refinement.

- `archive_31.md` — intermittent-warning investigation before supplied diagnostics and person support.

- `archive_30.md` — aircraft-kind release before the intermittent-warning investigation.

- `archive_29.md` — reference-marker delivery before user confirmation and aircraft-kind refinement.

- `archive_28.md` — kiosk permission release before user confirmation and reference-marker follow-up.

- `archive_27.md` — layout follow-up before the kiosk-user permission report.

- `archive_26.md` — prior kiosk release delivery before user-approved layout follow-up.

- `archive_25.md` — candidate checkpoint and acceptance before public-download verification.

- `archive_24.md` — slice-5 verification before packaged upgrade.

- `archive_23.md` — slice-4 checkpoint before quiet presentation.

- `archive_22.md` — prior v0.1.0 user-confirmed wrap and remaining kiosk plan.

- `archive_21.md` — v0.1.0 release/update verification before user confirmation.

- `archive_20.md` — kiosk slice 3 implementation, native acceptance and pending preview-remount decision.

- `archive_19.md` — kiosk slice 2 shared backend assets, independent verification and handoff.

- `archive_18.md` — kiosk slice 1 asset contracts, independent verification and handoff.
- `archive_17.md` — kiosk spec drafting, approved product direction and verified CI metadata fix.
- `archive_16.md` — first public HACS release, explicit prerelease selection and user-confirmed installation/card preview behavior.
- `archive_15.md` — slice 8 implementation, native HA/soak acceptance and pre-publication handoff.
- `archive_14.md` — slice 7 wind implementation, verification and handoff.
- `archive_13.md` — slice 6 radar implementation, independent verification and handoff.
- `archive_12.md` — slice 5 aircraft implementation, independent verification and handoff.
- `archive_11.md` — slice 4 map/editor/people implementation and standalone/HA verification.
- `archive_10.md` — previous session wrap after slices1–3 and authorization to resume slice 4.
- `archive_9.md` — slice 3 implementation, transport APIs and live protocol verification.
- `archive_8.md` — slice 2 implementation, registry startup fix and real HA verification.
- `archive_7.md` — slice 1 implementation and verification.
- `archive_6.md` — full spec approval and implementation kickoff instructions.
- `archive_5.md` — spec drafting and HACS/GitHub correction before approval.
- `archive_4.md` — expanded scope research, source comparisons, and static Claremont spike.
- `archive_3.md` — initial Aviadilo first-run research.
- `archive_2.md` — inherited template session history.
- `archive_1.md` — earlier inherited template history.
