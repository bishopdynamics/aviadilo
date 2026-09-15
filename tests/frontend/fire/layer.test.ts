import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type * as L from 'leaflet';
import cases from '../../../contracts/fixtures/cases.json';

const fake = vi.hoisted(() => {
  class Element {
    style: Record<string, string> = {};
    textContent = '';
    href = '';
    title = '';
    target = '';
    rel = '';
    children: Element[] = [];
    append(...items: Element[]) {
      this.children.push(...items);
    }
    get text(): string {
      return [this.textContent, ...this.children.map((c) => c.text)].join('');
    }
    find(predicate: (element: Element) => boolean): Element | null {
      if (predicate(this)) return this;
      for (const child of this.children) {
        const hit = child.find(predicate);
        if (hit) return hit;
      }
      return null;
    }
  }
  class Circle {
    latlng: [number, number];
    style: Record<string, unknown>;
    popup?: Element;
    popupOptions?: Record<string, unknown>;
    open = false;
    removedFromGroup = false;
    off = vi.fn();
    closePopup = vi.fn(() => {
      this.open = false;
      return this;
    });
    popupUpdates = 0;
    constructor(latlng: [number, number], options: Record<string, unknown>) {
      this.latlng = latlng;
      this.style = { ...options };
      circles.push(this);
    }
    addTo(group: { layers: Circle[] }) {
      group.layers.push(this);
      return this;
    }
    setLatLng(next: [number, number]) {
      this.latlng = next;
      return this;
    }
    setStyle(next: Record<string, unknown>) {
      Object.assign(this.style, next);
      return this;
    }
    bindPopup(content: Element, options: Record<string, unknown>) {
      this.popup = content;
      this.popupOptions = options;
      return this;
    }
    isPopupOpen() {
      return this.open;
    }
    getPopup() {
      return {
        update: () => {
          this.popupUpdates++;
        },
      };
    }
  }
  const circles: Circle[] = [];
  const renderers: { options: unknown; removed: boolean }[] = [];
  return { Element, Circle, circles, renderers };
});
type FakeCircle = InstanceType<typeof fake.Circle>;
vi.mock('leaflet', () => ({
  layerGroup: () => ({
    layers: [] as FakeCircle[],
    addTo() {
      return this;
    },
    removeLayer(layer: FakeCircle) {
      layer.removedFromGroup = true;
      this.layers = this.layers.filter((item) => item !== layer);
    },
    clearLayers() {
      this.layers = [];
    },
    remove: vi.fn(),
  }),
  canvas: (options: unknown) => {
    const renderer = {
      options,
      removed: false,
      remove() {
        renderer.removed = true;
      },
    };
    fake.renderers.push(renderer);
    return renderer;
  },
  circleMarker: (latlng: [number, number], options: Record<string, unknown>) =>
    new fake.Circle(latlng, options),
}));
import {
  FireLayer,
  FIRE_STYLE,
  fireColor,
  fireRadius,
  hotspotPopupText,
} from '../../../src/layers/fire/layer';
import {
  FIRE_CAVEAT,
  FireController,
  type FireSnapshot,
} from '../../../src/layers/fire/model';
import type { CardConfig } from '../../../src/config/types';

const full = structuredClone(
  (cases as { name: string; value: unknown }[]).find(
    (item) => item.name === 'fire-hotspots',
  )!.value,
) as FireSnapshot;
function config(fire: CardConfig['fire'] = {}): CardConfig {
  return { schema_version: 2, type: 'custom:aviadilo-map', fire };
}
function setup() {
  const pane = { style: { zIndex: '' } };
  const attribution = {
    addAttribution: vi.fn(),
    removeAttribution: vi.fn(),
  };
  const map = {
    getPane: vi.fn(() => undefined),
    createPane: vi.fn(() => pane),
    attributionControl: attribution,
    fitBounds: vi.fn(),
    setView: vi.fn(),
    flyTo: vi.fn(),
    panTo: vi.fn(),
  };
  return { map: map as unknown as L.Map, raw: map, pane, attribution };
}
beforeEach(() => {
  fake.circles.length = 0;
  fake.renderers.length = 0;
  vi.stubGlobal('document', { createElement: () => new fake.Element() });
});
afterEach(() => vi.unstubAllGlobals());

it('creates one canvas circle per filtered record in the fire pane', () => {
  const { map, raw, pane, attribution } = setup();
  const controller = new FireController(config({ min_confidence: 'any' }));
  const layer = new FireLayer(map, controller);
  expect(raw.createPane).toHaveBeenCalledWith('fire');
  expect(pane.style.zIndex).toBe('400');
  expect(fake.renderers[0].options).toEqual({ pane: 'fire', padding: 0.5 });
  expect(attribution.addAttribution).toHaveBeenCalledTimes(1);
  expect(String(attribution.addAttribution.mock.calls[0][0])).toContain(
    'NASA FIRMS',
  );
  controller.update(full);
  expect(fake.circles).toHaveLength(2);
  expect(fake.circles[0].latlng).toEqual([34.1234, -117.7211]);
  expect(fake.circles[0].style.pane).toBe('fire');
  expect(fake.circles[0].style.renderer).toBe(fake.renderers[0]);
  expect(layer.fitPoints()).toEqual([]);
  expect(raw.fitBounds).not.toHaveBeenCalled();
  expect(raw.setView).not.toHaveBeenCalled();
  expect(raw.flyTo).not.toHaveBeenCalled();
  expect(raw.panTo).not.toHaveBeenCalled();
});

it('colours by age band, strokes high confidence and scales radius by fire power', () => {
  expect(fireColor(0)).toBe(FIRE_STYLE.bands[0].color);
  expect(fireColor(3 * 3600 - 1)).toBe('#ff3b30');
  expect(fireColor(3 * 3600)).toBe('#ff8c1a');
  expect(fireColor(12 * 3600 - 1)).toBe('#ff8c1a');
  expect(fireColor(12 * 3600)).toBe('#e6b800');
  expect(fireColor(24 * 3600 - 1)).toBe('#e6b800');
  expect(fireColor(24 * 3600)).toBe('#8a8a8a');
  const record = full.records[0];
  expect(fireRadius(record, false)).toBe(5);
  expect(fireRadius(record, true)).toBeCloseTo(4 + Math.log1p(12.5), 10);
  expect(fireRadius({ ...record, frp_mw: null }, true)).toBe(4);
  // Huge fires stop growing rather than swallowing the map.
  expect(fireRadius({ ...record, frp_mw: 1e9 }, true)).toBe(9);

  const { map } = setup();
  const controller = new FireController(config({ min_confidence: 'any' }));
  new FireLayer(map, controller);
  controller.update(full);
  const [high, nominal] = fake.circles;
  expect(high.style).toMatchObject({
    fillColor: '#ff3b30',
    fillOpacity: 0.85,
    color: '#ffffff',
    weight: 1.5,
  });
  expect(high.style.radius).toBeCloseTo(4 + Math.log1p(12.5), 10);
  expect(nominal.style).toMatchObject({
    fillColor: '#ff8c1a',
    color: 'rgba(0,0,0,0.6)',
    weight: 1,
    radius: 4,
  });
  controller.configure(config({ min_confidence: 'any', size_by_frp: false }));
  expect(fake.circles[0].style.radius).toBe(5);
});

it('builds a popup with the caveat and the FIRMS acknowledgement link', () => {
  const { map } = setup();
  const controller = new FireController(config({ min_confidence: 'any' }));
  new FireLayer(map, controller);
  controller.update(full);
  const popup = fake.circles[0].popup!;
  expect(fake.circles[0].popupOptions).toEqual({
    autoPan: false,
    closeOnClick: false,
    autoClose: false,
    minWidth: 240,
    maxWidth: 320,
  });
  expect(popup.text).toContain('18 min ago');
  expect(popup.text).toContain('Satellite: NOAA-20');
  expect(popup.text).toContain('Tier: near real-time');
  expect(popup.text).toContain('Confidence: high');
  expect(popup.text).toContain('Fire radiative power: 12.5 MW');
  expect(popup.text).toContain('Brightness: 331.2 K');
  expect(popup.text).toContain('Footprint: 0.39 × 0.36 km');
  expect(popup.text).toContain('Observed: day');
  expect(popup.text).toContain(FIRE_CAVEAT);
  const link = popup.find((element) => !!element.href);
  expect(link?.textContent).toBe('NASA FIRMS');
  expect(link?.href).toBe('https://www.earthdata.nasa.gov/data/tools/firms');
  expect(link?.title).toContain('Fire Information for Resource Management');
  expect(link?.rel).toBe('noopener noreferrer');
  // Missing optional measurements are stated, never invented.
  expect(
    hotspotPopupText({
      ...full.records[0],
      frp_mw: null,
      bright_ti4_k: null,
      scan_km: null,
      track_km: null,
      satellite: 'N',
      tier: 'urt',
      daynight: 'N',
    }),
  ).toContain('Fire radiative power: n/a\nBrightness: n/a\nFootprint: n/a');
  expect(hotspotPopupText({ ...full.records[0], satellite: 'N' })).toContain(
    'Suomi NPP',
  );
  expect(hotspotPopupText({ ...full.records[0], tier: 'rt' })).toContain(
    'Tier: real-time',
  );
});

it('updates markers in place by id and removes only what left the set', () => {
  const { map } = setup();
  const controller = new FireController(config({ min_confidence: 'any' }));
  new FireLayer(map, controller);
  controller.update(full);
  const kept = fake.circles[0];
  kept.open = true;
  controller.update({
    ...full,
    fetched_at: '2026-09-14T18:15:00Z',
    records: [
      { ...full.records[0], latitude: 35, age_s: 20 * 3600 },
      { ...full.records[2], id: 'nasa_firms:new', age_s: 60 },
    ],
  });
  // The surviving detection reuses its marker, so an open popup is not rebuilt.
  expect(fake.circles).toHaveLength(3);
  expect(kept.removedFromGroup).toBe(false);
  expect(kept.latlng).toEqual([35, -117.7211]);
  expect(kept.style.fillColor).toBe('#e6b800');
  expect(kept.popupUpdates).toBe(1);
  expect(fake.circles[1].removedFromGroup).toBe(true);
  expect(fake.circles[1].closePopup).toHaveBeenCalled();
  expect(fake.circles[2].latlng[0]).toBe(33.5);
});

it('releases attribution, markers and the renderer on dispose', () => {
  const { map, attribution } = setup();
  const controller = new FireController(config({ min_confidence: 'any' }));
  const layer = new FireLayer(map, controller);
  controller.update(full);
  layer.dispose();
  expect(attribution.removeAttribution).toHaveBeenCalledWith(
    attribution.addAttribution.mock.calls[0][0],
  );
  for (const circle of fake.circles) {
    expect(circle.closePopup).toHaveBeenCalled();
    expect(circle.off).toHaveBeenCalled();
  }
  expect(fake.renderers[0].removed).toBe(true);
  // A disposed layer no longer follows the controller.
  const before = fake.circles.length;
  controller.update({ ...full, fetched_at: '2026-09-14T19:00:00Z' });
  expect(fake.circles).toHaveLength(before);
});
