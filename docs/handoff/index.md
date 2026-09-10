# Handoff Main Index

## Current

- **2026-09-10 — First external user is installed and using multiple kiosks.** User reports the README worked perfectly on the first attempt. New TODO requests a traffic layer and saved destination driving times, preferring free non-Google APIs. [Initial research](../research/traffic-and-travel-times.md) identifies TomTom as a candidate, with account/display/cache terms still to resolve; records Waze/HERE/Google alternatives and shared quota arithmetic. Asked whether origins should be configurable per route or follow a person/Home; no answer yet. No approved traffic spec, provider selection or runtime changes. User TODO edits remain untouched and unstaged.

- **2026-09-09 — README rewritten for first-time users:** complete HACS → integration wizard → editable dashboard → first card setup, useful defaults/options, updates and troubleshooting on the GitHub landing page. Developer commands/design/release details moved to a current docs/development.md; dated evidence preserved verbatim in docs/development-history.md. Quick-start/user-guide setup links now point to README. Verified official HACS/HA instructions, in-repo labels/defaults, local Markdown links/anchors and history retention; no application/version changes or runtime test rerun needed. User editor TODOs remain untouched.

- **Reusable wiki guide created:** `AI/runbooks/home-assistant-hacs-development-and-releases.md` in Elefant. Full content saved/read-back verified; use it for future HA integration/card/HACS projects. Product code and release remain unchanged.

- **2026-09-09 — Released normal [v0.2.1](https://github.com/bishopdynamics/aviadilo/releases/tag/v0.2.1) after user confirmation of dev.3**, tagged commit **a8ab75eadef65f0c1e12e4a33d67b18de4a8ebcd**. Non-prerelease, GitHub Latest and default HACS release. All tile-streaming, one-hour-retention and singleton/connector refinements are accepted. Runtime is byte-identical to confirmed dev.3 after substituting version labels; no functional changes.
- Public ZIP **29 files, 1,258,308 bytes**, SHA256 **d5f73f846c9c232612be1ded79af8cbcfa3192b3ae181dd44945a1b51aca94aa**, published `2026-09-10T05:17:24Z`. Exact candidate/GitHub digest match. Remote Native **34439857900**, HA/HACS **34439857936**, Publication **34440216982** all passed. Actual HACS2.0.5 default Download/Update with published metadata/bytes passed **eight cases**: fresh,0.1.0,0.2.0,dev.3 × beta off/on; settings/cache/dashboard retained.
- Parent **431 frontend /576 backend /41 Chromium** and native stable HA **2026.9.1 /Chromium153.0.8010.12** admin/regular/read-only smoke passed. Stable module, aircraft, person coordinate/zone fallback, photos and people-fit checked; no JS/Aviadilo-command/external-browser errors. Native replacement retained38 external files unchanged. Prior full streaming/marker acceptance applies through exact runtime equivalence. Evidence `/tmp/aviadilo-release-021`.
- The first additional product tester has now installed successfully; continue sharing the [GitHub README setup instructions](../../README.md#set-up-aviadilo). No direct message/invitation or household account creation was performed by the agent.
- User added new TODO ideas during release: large/slow card editor and collapsible person entries. These **dirty docs/TODO.md edits are preserved unmodified and unstaged** for the next review. Release implementation queue is complete; intermittent aircraft-warning investigation still awaits incident evidence. Existing weather-client remount limitation remains documented.
- No workers needed for metadata/docs promotion. Only main worktree; all owned HA/browser/test processes stopped. No .bishop changes observed; private root tmp/ stays ignored and unpublished. Final continuity-only commit follows the immutable release tag.

## Archives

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
