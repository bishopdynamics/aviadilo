import * as L from 'leaflet';
import type { Point } from '../../map/geo';
import type { Hotspot } from '../../data/types';
import { LAYER_PANES, type MapLayer } from '../types';
import {
  ageLabel,
  FIRE_CAVEAT,
  FIRE_PROVIDER,
  SATELLITE_NAMES,
  TIER_NAMES,
  type FireController,
  type FireView,
} from './model';

const FIRE_ATTRIBUTION = `<a href="${FIRE_PROVIDER.url}" target="_blank" rel="noopener noreferrer" title="${FIRE_PROVIDER.acknowledgement}">${FIRE_PROVIDER.name}</a>`;

/** One place for every colour, width and radius rule so the card, the docs and
 * the tests cannot drift apart. Bands are upper bounds on a detection's age. */
export const FIRE_STYLE = {
  bands: [
    { maxAgeS: 3 * 3600, color: '#ff3b30' },
    { maxAgeS: 12 * 3600, color: '#ff8c1a' },
    { maxAgeS: 24 * 3600, color: '#e6b800' },
  ],
  olderColor: '#8a8a8a',
  fillOpacity: 0.85,
  highConfidence: { color: '#ffffff', weight: 1.5 },
  otherConfidence: { color: 'rgba(0,0,0,0.6)', weight: 1 },
  fixedRadius: 5,
  baseRadius: 4,
  maxFrpBoost: 5,
} as const;
export function fireColor(ageS: number): string {
  for (const band of FIRE_STYLE.bands)
    if (ageS < band.maxAgeS) return band.color;
  return FIRE_STYLE.olderColor;
}
export function fireRadius(record: Hotspot, sizeByFrp: boolean): number {
  return sizeByFrp
    ? FIRE_STYLE.baseRadius +
        Math.min(FIRE_STYLE.maxFrpBoost, Math.log1p(record.frp_mw ?? 0))
    : FIRE_STYLE.fixedRadius;
}
export function fireStyle(
  record: Hotspot,
  sizeByFrp: boolean,
): L.CircleMarkerOptions {
  const stroke =
    record.confidence === 'high'
      ? FIRE_STYLE.highConfidence
      : FIRE_STYLE.otherConfidence;
  return {
    radius: fireRadius(record, sizeByFrp),
    fillColor: fireColor(record.age_s),
    fillOpacity: FIRE_STYLE.fillOpacity,
    color: stroke.color,
    weight: stroke.weight,
    opacity: 1,
  };
}
function number(value: number | null, unit: string, digits = 1): string {
  return value === null
    ? 'n/a'
    : `${value.toLocaleString(undefined, { maximumFractionDigits: digits })} ${unit}`;
}
/** Plain text so both the popup and its tests read the same detection. */
export function hotspotPopupText(record: Hotspot): string {
  const acquired = Date.parse(record.acquired);
  return [
    `${Number.isFinite(acquired) ? new Date(acquired).toLocaleString() : record.acquired} · ${ageLabel(record.age_s)}`,
    `Satellite: ${SATELLITE_NAMES[record.satellite]}`,
    `Tier: ${TIER_NAMES[record.tier]}`,
    `Confidence: ${record.confidence}`,
    `Fire radiative power: ${number(record.frp_mw, 'MW')}`,
    `Brightness: ${number(record.bright_ti4_k, 'K')}`,
    `Footprint: ${record.scan_km === null || record.track_km === null ? 'n/a' : `${record.scan_km} × ${record.track_km} km`}`,
    `Observed: ${record.daynight === 'D' ? 'day' : 'night'}`,
    FIRE_CAVEAT,
  ].join('\n');
}
interface MarkerState {
  marker: L.CircleMarker;
  popup: HTMLElement;
  details: HTMLElement;
}

/** Canvas circles keyed by detection id. Incremental so an open popup survives
 * the next poll. The layer never fits, pans or recenters the shared map. */
export class FireLayer implements MapLayer<FireView> {
  private map?: L.Map;
  private renderer?: L.Canvas;
  private group = L.layerGroup();
  private markers = new Map<string, MarkerState>();
  private attributionAdded = false;
  private unsubscribe?: () => void;
  constructor(map: L.Map, controller?: FireController) {
    this.attach(map);
    if (controller)
      this.unsubscribe = controller.subscribe((view) => this.update(view));
  }
  attach(map: L.Map): void {
    this.map = map;
    const pane = map.getPane('fire') ?? map.createPane('fire');
    pane.style.zIndex = String(LAYER_PANES.fire);
    // Leaflet's default padding: the canvas stays close to the map size, which
    // keeps kiosk memory low, and the positioned .map container clips it.
    this.renderer = L.canvas({ pane: 'fire', padding: 0.1 });
    this.group.addTo(map);
    if (!this.attributionAdded) {
      map.attributionControl?.addAttribution(FIRE_ATTRIBUTION);
      this.attributionAdded = true;
    }
  }
  update(view: FireView): void {
    const sizeByFrp = view.config.size_by_frp !== false;
    const current = new Set(view.records.map((record) => record.id));
    for (const [id, state] of this.markers) {
      if (current.has(id)) continue;
      state.marker.closePopup();
      this.group.removeLayer(state.marker);
      state.marker.off();
      this.markers.delete(id);
    }
    for (const record of view.records) {
      let state = this.markers.get(record.id);
      if (!state) {
        const popup = document.createElement('div');
        const details = document.createElement('div');
        details.style.whiteSpace = 'pre-line';
        popup.append(details);
        const link = document.createElement('a');
        link.textContent = FIRE_PROVIDER.name;
        link.href = FIRE_PROVIDER.url;
        link.title = FIRE_PROVIDER.acknowledgement;
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
        popup.append(link);
        const marker = L.circleMarker(
          [record.latitude, record.longitude],
          // Canvas circles carry no DOM node, so identity travels in options.
          {
            ...fireStyle(record, sizeByFrp),
            pane: 'fire',
            renderer: this.renderer,
          },
        ).addTo(this.group);
        // Leaflet measures the pre-line block too narrow inside the card's
        // shadow root; a floor keeps the detection lines from wrapping per word.
        marker.bindPopup(popup, {
          autoPan: false,
          closeOnClick: false,
          autoClose: false,
          minWidth: 240,
          maxWidth: 320,
        });
        state = { marker, popup, details };
        this.markers.set(record.id, state);
      }
      state.marker.setLatLng([record.latitude, record.longitude]);
      state.marker.setStyle(fireStyle(record, sizeByFrp));
      const text = hotspotPopupText(record);
      if (state.details.textContent !== text) {
        state.details.textContent = text;
        if (state.marker.isPopupOpen()) state.marker.getPopup()?.update();
      }
    }
  }
  /** Fires never drag the shared map: no candidate ever reaches the viewport. */
  fitPoints(): Point[] {
    return [];
  }
  dispose(): void {
    if (this.attributionAdded)
      this.map?.attributionControl?.removeAttribution(FIRE_ATTRIBUTION);
    this.attributionAdded = false;
    this.unsubscribe?.();
    this.unsubscribe = undefined;
    for (const state of this.markers.values()) {
      state.marker.closePopup();
      state.marker.off();
    }
    this.markers.clear();
    this.group.clearLayers();
    this.group.remove();
    this.renderer?.remove();
    this.renderer = undefined;
    this.map = undefined;
  }
}
