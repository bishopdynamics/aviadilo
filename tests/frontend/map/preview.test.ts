import { expect, it } from 'vitest';
import { previewEvents, previewHass } from '../../../dev/fixtures';
import { parseEvent } from '../../../src/data/client';
it('offline harness weather/aircraft are valid synthetic current snapshots for every radar source', () => {
  for (const provider of ['rainviewer', 'noaa_mrms', 'noaa_ksox'] as const) {
    const events = previewEvents(provider, Date.parse('2026-09-07T12:00:00Z'));
    expect(events.map((event) => parseEvent(event).kind)).toEqual([
      'aircraft',
      'radar-manifest',
      'wind-grid',
      'fire-hotspots',
      'status',
    ]);
    const aircraft = events[0];
    if (aircraft.kind !== 'aircraft')
      throw new Error('Aircraft fixture missing');
    expect(aircraft.aircraft[0].altitude_m).toBe(0);
    expect(aircraft.aircraft[2].course_deg).toBeNull();
  }
  const fire = previewEvents(
    'rainviewer',
    Date.parse('2026-09-07T12:00:00Z'),
    true,
  )[3];
  if (fire.kind !== 'fire-hotspots') throw new Error('Fire fixture missing');
  expect(fire.truncated).toBe(true);
  expect(fire.records).toHaveLength(5);
  expect(new Set(fire.records.map((record) => record.confidence))).toEqual(
    new Set(['low', 'nominal', 'high']),
  );
  expect(new Set(fire.records.map((record) => record.tier))).toEqual(
    new Set(['nrt', 'rt', 'urt']),
  );
  expect(new Set(fire.records.map((record) => record.satellite))).toEqual(
    new Set(['N20', 'N21']),
  );
  expect(fire.records.some((record) => record.frp_mw === null)).toBe(true);
  expect(
    previewHass(true).states['device_tracker.traveller'].attributes.longitude,
  ).toBe(139.76);
});
