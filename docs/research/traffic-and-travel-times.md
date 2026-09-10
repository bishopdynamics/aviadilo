# Traffic and saved driving times

Initial research, 2026-09-10. This is a proposal for discussion, not an approved implementation spec or a selected provider.

The first external user reported successful installation using the README and now runs Aviadilo on multiple kiosks. Their feature request in `docs/TODO.md` combines a traffic overlay with saved destinations showing current driving times, motivated by regular trips between two offices. Explore free non-Google APIs first; Google is acceptable if it proves necessary.

## Initial shortlist

| Option | Findings | Fit for Aviadilo |
| --- | --- | --- |
| TomTom | Transparent traffic tiles and traffic-aware routing; published free allowances. | Leading candidate for both requested outputs. Confirm account terms, attribution, caching and display over our existing basemap before selecting it. |
| Existing HA Waze Travel Time integration | Provides travel-time sensors with flexible origins and destinations. | An alternative for the driving-time portion. Its separate embedded map does not establish an overlay API for our map. |
| HERE | Traffic-aware routing and a limited free plan. | Keep as an alternative; its broad excluded asset-management use cases need clarification for an application that also displays people. |
| Google Routes | Routing is available, with specific display and caching policies. | A fallback requiring additional design work around the current non-Google map. |

### TomTom

The current pricing page lists **20,000 Routing API requests/month** and **200,000 Traffic Flow & Incidents raster tile requests/month** free, with no upfront credit card. These are monthly allowances; do not substitute older daily-quota figures. The free plan's duration and the account-level scope of quotas still need confirmation. [Pricing](https://docs.tomtom.com/pricing).

The platform FAQ says exceeding free limits or exhausting prepaid credit returns HTTP 429, and distinguishes tile requests from other endpoints. That supports graceful quota handling, but does not replace checking the actual account plan before setup. [Platform FAQ](https://docs.tomtom.com/platform/documentation/status-and-support/faqs).

Orbis v2 serves transparent PNG traffic tiles in 256/512-pixel sizes, with light/dark styles and a standard zoom/x/y grid. This is technically compatible with a raster overlay in our Leaflet renderer; it is not evidence by itself of permission to combine providers. Adjacent tiles can show different traffic snapshots. [Raster Flow Tiles](https://docs.tomtom.com/traffic-api/documentation/tomtom-orbis-maps/v2/traffic-flow/raster-flow-tiles).

The established routing API exposes travel duration and traffic delay. The Orbis routing page examined still carried a public-preview label, so choose the supported API generation deliberately during a feasibility spike. [Calculate Route](https://docs.tomtom.com/routing-api/documentation/tomtom-maps/v1/calculate-route), [Orbis Calculate Route](https://docs.tomtom.com/routing-api/documentation/tomtom-orbis-maps/v2/calculate-route).

The linked developer terms page returned navigation without the substantive agreement in this research pass. Mixed-map display, required attribution and permitted response retention remain unresolved; do not infer permission from missing text. [Developer terms](https://docs.tomtom.com/legal/terms-and-conditions).

### Other options

HA's Waze integration accepts addresses, coordinates, zones and location entities including `person`; its default polling interval is five minutes. Consuming an existing sensor could avoid another route collector, but would require separate integration setup. [HA Waze Travel Time](https://www.home-assistant.io/integrations/waze_travel_time/).

HERE lists a 1,000-request daily limit without payment details and excludes broadly defined asset-management use cases from its Limited/Base plans, including locating people or vehicles. Applicability to this combined household dashboard needs confirmation. [HERE limits and excluded use cases](https://www.here.com/get-started/pricing/rps-limits-excluded-use-cases).

Google's Routes policy states that results displayed on a map must use a Google map. It also specifies attribution and caching restrictions. It is therefore not an interchangeable route overlay for our existing map; standalone results require a separate policy review. [Routes policies](https://developers.google.com/maps/documentation/routes/policies).

## Proposed product shape

- Optional traffic layer, with saved driving-time entries independently useful when the layer is hidden.
- Named routes, a visible origin and destination, current duration, traffic delay where available, and clear freshness/unavailable state.
- Graphical configuration throughout. Prefer a selectable origin per route: a fixed place/HA zone or a person's current location. This remains a proposal; the origin question is pending with the user.
- Start with “how long if I leave now.” A desired arrival time, predicted departure time, schedules and notifications are separate scope decisions, not implied commitments.
- Shared backend collection and bounded caching across kiosks. A provider key, if needed, belongs in integration settings and must be excluded from diagnostics and distributed assets.

## Quota and freshness implications

Apply PROJECT.md's half-allowance policy across the installation, including retries and distinct viewports. Illustrative arithmetic, assuming one billed routing request per route refresh and a 30-day month:

- Two routes refreshed every 10 minutes continuously: `2 × 6 × 24 × 30 = 8,640` requests/month.
- The same routes every five minutes: `17,280`, exceeding half of the published 20,000 allowance.
- A 12-tile traffic view every 10 minutes continuously: `12 × 6 × 24 × 30 = 51,840` tile requests/month, before pans, other zooms and distinct views.

These are estimates, not selected defaults. Commute windows and shared identical requests could improve freshness within budget. Validate billing units, 31-day months and account sharing before setting limits. Live traffic must have its own freshness policy; the one-hour idle **basemap** retention is not a traffic refresh interval.

Next decisions: route-origin model, current-duration versus arrival-deadline scope, and whether a free provider account/API key is an acceptable setup step. Then resolve TomTom's outstanding terms and quota details and draft a feature spec. No account was created, no key requested, and no live route/household coordinates were sent to a provider during this research.
