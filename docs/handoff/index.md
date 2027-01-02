# Handoff Main Index

## Current

- **2027-01-01 — Normal [v0.3.2](https://github.com/bishopdynamics/aviadilo/releases/tag/v0.3.2) published as Latest from `e746850`** after the user confirmed 0.3.2-dev.1 and said to promote it. All 31 files match dev.1 after version substitution. Public ZIP 1,382,600 bytes, SHA256 `ff206981b7c2f5c570f6d852b9c5d0b520431982779c3b6e668854403a543eb6`, identical to the tested candidate. Gates: 502 frontend, 759 backend, 47 Chromium, lint, types; runs 53235027464, 53235023844 and 53235024001 passed. Next work comes from the user's TODO ideas; none has a spec.
- **2027-01-01 — Fast radar prerelease [v0.3.2-dev.1](https://github.com/bishopdynamics/aviadilo/releases/tag/v0.3.2-dev.1) from `cd86929`; since confirmed by the user.** Spec, measurements and decisions: [FEATURE_SPEC_fast_radar.md](../spec/FEATURE_SPEC_fast_radar.md).
- Local gates on the released tree: 502 frontend, 759 backend, 47 Chromium, lint, types and package validation. CI runs 53230854973, 53230852658 and 53230852565 passed. Public ZIP 1,382,624 bytes, SHA256 `31a97bffcecabcb0cc33bb747e6789b77c77b9bfb4da779e3697a3bf12b6fc43`, identical to the tested candidate; 0.3.1 remains Latest.
- **Not run:** HACS install/upgrade cases, the non-admin role check and a live-provider check of this build.
- Known limit: rapid zooming out across new wide views can use up the 50-per-minute RainViewer cap; the outermost tiles then wait up to a minute. Radar stays visible. Mitigation is in `docs/DEFERRED.md`.
- Radar timing script: ignored `tmp/fast-radar-accept.mjs <port> <state.json> [screenshot]` (`RACE=1`, `PAUSE=ms`). It needs an isolated HA with fixtures and a 620 ms delay added to the fixture's RainViewer tiles.
- User edits in `docs/TODO.md` remain unstaged and untouched. Only the main worktree exists.

## Archives
- `archive_40.md` — normal 0.3.0 and 0.3.1 releases before fast radar.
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
