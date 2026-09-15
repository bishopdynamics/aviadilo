import { describe, expect, it } from 'vitest';
import cases from '../../../contracts/fixtures/cases.json';
import {
  ageLabel,
  fireStatusLine,
  FireController,
  type FireSnapshot,
} from '../../../src/layers/fire/model';
import type { CardConfig } from '../../../src/config/types';

function corpus(name: string): FireSnapshot {
  const entry = (cases as { name: string; value: unknown }[]).find(
    (item) => item.name === name,
  );
  if (!entry) throw new Error(`Missing corpus case ${name}`);
  return structuredClone(entry.value) as FireSnapshot;
}
const full = corpus('fire-hotspots');
const empty = corpus('fire-hotspots-empty');
const truncated = corpus('fire-hotspots-truncated');
function config(fire: CardConfig['fire'] = {}): CardConfig {
  return { schema_version: 2, type: 'custom:aviadilo-map', fire };
}
const ids = (controller: FireController) =>
  controller.records().map((record) => record.id);

describe('fire controller', () => {
  it('applies the default nominal confidence and 24 h window from card defaults', () => {
    const controller = new FireController(config());
    expect(controller.settings()).toEqual({
      min_confidence: 'nominal',
      window_h: 24,
      size_by_frp: true,
    });
    expect(controller.update(full)).toBe(true);
    // The low-confidence record is dropped and the 39 h record is outside 24 h.
    expect(ids(controller)).toEqual([
      'nasa_firms:0123456789abcdef0123',
      'nasa_firms:fedcba9876543210fedc',
    ]);
  });
  it('keeps every confidence when the filter is any and every age inside the window', () => {
    const controller = new FireController(
      config({ min_confidence: 'any', window_h: 48 }),
    );
    controller.update(full);
    expect(ids(controller)).toEqual(full.records.map((record) => record.id));
    controller.configure(config({ min_confidence: 'high', window_h: 48 }));
    expect(ids(controller)).toEqual(['nasa_firms:0123456789abcdef0123']);
    controller.configure(config({ min_confidence: 'any', window_h: 6 }));
    expect(ids(controller)).toEqual(['nasa_firms:0123456789abcdef0123']);
  });
  it('treats the window as an inclusive bound on the published age', () => {
    const controller = new FireController(
      config({ min_confidence: 'any', window_h: 9 }),
    );
    controller.update({
      ...full,
      records: [
        { ...full.records[0], id: 'nasa_firms:exact', age_s: 9 * 3600 },
        { ...full.records[0], id: 'nasa_firms:over', age_s: 9 * 3600 + 1 },
      ],
    });
    expect(ids(controller)).toEqual(['nasa_firms:exact']);
  });
  it('reports freshness from the event, not from a local clock', () => {
    const controller = new FireController(config({ min_confidence: 'any' }));
    controller.update(full);
    expect(controller.freshness()).toEqual({
      fetchedAt: '2026-09-14T18:00:00Z',
      newestAcquired: '2026-09-14T17:42:00Z',
      count: 2,
      total: 3,
      truncated: false,
      sources: ['VIIRS_NOAA20_NRT', 'VIIRS_NOAA21_NRT'],
    });
    controller.update({ ...truncated, fetched_at: '2026-09-14T18:15:00Z' });
    expect(controller.freshness().truncated).toBe(true);
  });
  it('reports an empty but present snapshot without a newest detection', () => {
    const controller = new FireController(config());
    controller.update(empty);
    expect(controller.freshness()).toMatchObject({
      fetchedAt: empty.fetched_at,
      newestAcquired: null,
      count: 0,
      total: 0,
    });
  });
  it('ignores an older fetch and empties completely when cleared', () => {
    const controller = new FireController(config({ min_confidence: 'any' }));
    controller.update(full);
    expect(
      controller.update({ ...full, fetched_at: '2026-09-14T17:00:00Z' }),
    ).toBe(false);
    expect(controller.freshness().fetchedAt).toBe('2026-09-14T18:00:00Z');
    controller.clear();
    expect(controller.records()).toEqual([]);
    expect(controller.freshness()).toMatchObject({
      fetchedAt: null,
      count: 0,
      total: 0,
      truncated: false,
      sources: [],
    });
    // A later poll after a clear is accepted again.
    expect(controller.update(full)).toBe(true);
  });
  it('notifies subscribers immediately and on every change until they leave', () => {
    const controller = new FireController(config());
    const seen: number[] = [];
    const stop = controller.subscribe((view) => seen.push(view.records.length));
    expect(seen).toEqual([0]);
    controller.update(full);
    controller.setStatus({
      layer: 'fire',
      state: 'stale',
      provider: 'nasa_firms',
      last_success: '2026-09-14T18:00:00Z',
      effective_interval_s: 900,
      message: 'Only some FIRMS satellites answered the last poll',
    });
    expect(controller.view().status?.state).toBe('stale');
    controller.configure(config({ min_confidence: 'any', window_h: 48 }));
    expect(seen).toEqual([0, 2, 2, 3]);
    stop();
    controller.update({ ...full, fetched_at: '2026-09-14T19:00:00Z' });
    expect(seen).toHaveLength(4);
  });
  it('ignores a status entry belonging to another layer', () => {
    const controller = new FireController(config());
    controller.setStatus({
      layer: 'wind',
      state: 'unavailable',
      provider: 'dwd_icon_global',
      last_success: null,
      effective_interval_s: null,
      message: 'nope',
    });
    expect(controller.view().status).toBeNull();
  });
});

describe('fire status wording', () => {
  const now = Date.parse('2026-09-14T18:05:00Z');
  it('states the fetch age, the newest detection and the count', () => {
    const controller = new FireController(config({ min_confidence: 'any' }));
    controller.update(full);
    expect(fireStatusLine(controller.freshness(), now)).toMatch(
      /^Fire · updated 5 min ago · newest detection \d{1,2}:\d{2}(\s?[APap]\.?[Mm]\.?)? \(23 min ago\) · 2 hotspots$/,
    );
  });
  it('omits the newest detection when nothing is shown and notes truncation', () => {
    const controller = new FireController(config());
    controller.update(empty);
    expect(fireStatusLine(controller.freshness(), now)).toBe(
      'Fire · updated 5 min ago · 0 hotspots',
    );
    controller.update({
      ...truncated,
      fetched_at: '2026-09-14T18:00:00Z',
      records: [],
    });
    expect(fireStatusLine(controller.freshness(), now)).toBe(
      'Fire · updated 5 min ago · 0 hotspots · showing the first 10,000',
    );
  });
  it('says it is waiting before any snapshot has arrived', () => {
    expect(fireStatusLine(new FireController(config()).freshness(), now)).toBe(
      'Fire · waiting for data · 0 hotspots',
    );
  });
  it('spells ages in hours and minutes from the published age', () => {
    expect(ageLabel(0)).toBe('0 min ago');
    expect(ageLabel(1080)).toBe('18 min ago');
    expect(ageLabel(3600)).toBe('1 h ago');
    expect(ageLabel(32100)).toBe('8 h 55 min ago');
  });
});
