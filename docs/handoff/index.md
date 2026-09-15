# Handoff Main Index

## Current

- **2026-09-14 — v0.3.0-dev.2 published after the first tester finding.** The user installed dev.1 on a real kiosk, saw hotspot data, and reported the layer buttons becoming invisible "like map tiles loaded over it". Root cause (latent since the first release, exposed by the fire canvas): the card's Lit height binding rewrites the `.map` element's `style` attribute each render, dropping Leaflet's inline `position: relative`; with the container static, `overflow: hidden` could not clip the absolutely positioned panes, and the fire renderer's oversized canvas painted over the toolbar and aircraft list. Fix `97921d1`: `.map { position: relative; overflow: hidden }` in the card stylesheet, fire canvas padding 0.1, plus a Playwright hit-test case (46 browser cases). Reproduced and verified in the offline harness. Published [v0.3.0-dev.2](https://github.com/bishopdynamics/aviadilo/releases/tag/v0.3.0-dev.2) from `97921d1`: workflows 34923768670 / 34923766852 / 34923766793 passed; public ZIP **31 files, 1,367,605 bytes, SHA256 `1724536e4a73b1aed6bb5815bac834867dc1bbace250d33363a245f889592df7`** byte-identical to the candidate; `releases/latest` remains v0.2.1; HACS 2.0.5 installer check with published metadata/bytes passed (`hacs-published-dev2.log`). **Awaiting the user's confirmation on dev.2.**

- **2026-09-14 — Fire hotspots delivered as prerelease [v0.3.0-dev.1](https://github.com/bishopdynamics/aviadilo/releases/tag/v0.3.0-dev.1) from `303fe8f`, awaiting the user's hands-on feedback.** Spec: [FEATURE_SPEC_fire_hotspots.md](../spec/FEATURE_SPEC_fire_hotspots.md) (approved; Suomi NPP dropped after NASA's 2026-11-01 retirement notice). Research: [nasa-firms-wildfire-layer.md](../research/nasa-firms-wildfire-layer.md). New `nasa_firms` provider (FIRMS Area API, NOAA-20 + NOAA-21, `DAY_RANGE=2`, 8 transactions per poll), `fire-hotspots` wire kind, background collection whenever a MAP_KEY is saved, options step "Fire hotspots (NASA FIRMS)" (key optional at setup), three sensors on one Aviadilo device, card layer "Fire" with canvas circle markers, popup, editor panel, credits and README section.
- Delivery: two Claude Opus workers via the Agent tool in worktrees (hanuman out of quota; recorded fallback), merged as `e291966` and `abb7051`; orchestrator fix `303fe8f` (popup `minWidth` 240 after native acceptance showed 70 px wrapping). `make check` green: 481 frontend, 699 backend, 45 Chromium, lint/types/mypy, deterministic build.
- Native acceptance (HA 2026.9.1, isolated `/tmp/aviadilo-ha-dev`, owner + regular + read-only users): fixture mode covered config flow, device/sensors, background collection without a card, key absent from diagnostics/log, Fire layer/popup/credits/editor for all three roles, three viewers sharing one poll, dark scheme. Non-fixture mode with the user's real MAP_KEY: invalid synthetic key → `configuration_required` and unavailable sensors with no leak; real key accepted by the live status check; first poll cost exactly 8 transactions and returned 34 detections; card drew 33 markers. Evidence `/tmp/aviadilo-fire-acceptance`.
- Publication: workflows native 34918958314, HA/HACS validation 34918958312, publish 34918959376 passed. Public ZIP **31 files, 1,367,201 bytes, SHA256 `e13b0598e6c4edb5a9e3d3c1602889cfee252e82a859a69757794071c661381c`**, byte-identical to the tested candidate; `releases/latest` remains v0.2.1. Real HACS 2.0.5 installer with published metadata/bytes: normal channel stays v0.2.1, beta selection offers and installs v0.3.0-dev.1, settings/cache/dashboard retained (`hacs-published.log`).
- **The user's FIRMS MAP_KEY is stored only in the ignored root `tmp/firms_map_key`** (mode 600). Never copy it into docs, memories, briefs, logs or commits. The isolated HA config at `/tmp/aviadilo-ha-dev` now holds that key in its config entry; treat that directory as private.
- Next: user tests v0.3.0-dev.1 on a real kiosk (HACS → Need a different version → v0.3.0-dev.1; restart; get a key at https://firms.modaps.eosdis.nasa.gov/api/map_key/; options → Fire hotspots). On sign-off, promote to normal 0.3.0 with version substitution only. Open follow-ups are mirrored in [DEFERRED.md](../DEFERRED.md) (perimeters, geo_location entities, clustering, keyless mode).
- Gotchas learned: `src/config/validators.js` is gitignored and must be regenerated after merging schema changes or vitest fails on stale validators; system Node is 22, use `/tmp/node-v24.20.0-linux-x64/bin`; the card bundle URL is version-keyed, so a rebuilt same-version bundle needs a cache-bypassing reload in the browser; the Agent tool's worktrees live under `.claude/worktrees/` (now ignored) and the HA HTTP-settings confirmation dialog must be confirmed within seconds of first login.
- User TODO edits in docs/TODO.md remain unstaged and untouched (editor size/speed, collapsible person rows, traffic layer, simpler map). Only the main worktree remains; all HA/browser processes stopped.

## Archives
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
