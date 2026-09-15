import { normalizeConfig } from '../../config/defaults';
import type { CardConfig } from '../../config/types';
import type { Hotspot, SnapshotEvent } from '../../data/types';

export type FireSnapshot = Extract<SnapshotEvent, { kind: 'fire-hotspots' }>;
export type FireConfig = NonNullable<CardConfig['fire']>;
export type FireStatus = Extract<
  SnapshotEvent,
  { kind: 'status' }
>['statuses'][number];
export interface FireFreshness {
  fetchedAt: string | null;
  newestAcquired: string | null;
  count: number;
  total: number;
  truncated: boolean;
  sources: string[];
}
export interface FireView {
  records: Hotspot[];
  freshness: FireFreshness;
  config: FireConfig;
  status: FireStatus | null;
}
export const FIRE_PROVIDER = {
  name: 'NASA FIRMS',
  url: 'https://www.earthdata.nasa.gov/data/tools/firms',
  acknowledgement:
    "We acknowledge the use of data and/or imagery from NASA's Fire Information for Resource Management System (FIRMS)",
} as const;
/** The only user-visible claim about what a detection is. */
export const FIRE_CAVEAT =
  'Center of a 375 m satellite pixel. Heat detection, not necessarily a wildfire.';
export const FIRE_KEY_MESSAGE =
  'Add a NASA FIRMS MAP_KEY in the Aviadilo integration options';
export const SATELLITE_NAMES: Record<Hotspot['satellite'], string> = {
  N20: 'NOAA-20',
  N21: 'NOAA-21',
  N: 'Suomi NPP',
};
export const TIER_NAMES: Record<Hotspot['tier'], string> = {
  urt: 'ultra real-time',
  rt: 'real-time',
  nrt: 'near real-time',
};
const CONFIDENCE_RANK: Record<Hotspot['confidence'], number> = {
  low: 0,
  nominal: 1,
  high: 2,
};
const MIN_CONFIDENCE_RANK: Record<
  NonNullable<FireConfig['min_confidence']>,
  number
> = { any: 0, nominal: 1, high: 2 };

/** Ages come from the backend's fetch time; nothing re-ages locally on a timer
 * because every poll republishes the whole set with fresh `age_s` values. */
export class FireController {
  private config: CardConfig;
  private event: FireSnapshot | null = null;
  private fetched = -Infinity;
  private status: FireStatus | null = null;
  private listeners = new Set<(view: FireView) => void>();
  constructor(config: CardConfig) {
    this.config = normalizeConfig(config);
  }
  configure(config: CardConfig): void {
    this.config = normalizeConfig(config);
    this.emit();
  }
  update(event: FireSnapshot): boolean {
    const fetched = Date.parse(event.fetched_at);
    if (!Number.isFinite(fetched) || fetched < this.fetched) return false;
    this.fetched = fetched;
    this.event = event;
    this.emit();
    return true;
  }
  setStatus(status: FireStatus): void {
    if (status.layer !== 'fire') return;
    this.status = { ...status };
    this.emit();
  }
  /** Layer off, disconnect or an unavailable source must show nothing at all. */
  clear(): void {
    if (!this.event && this.fetched === -Infinity) return;
    this.event = null;
    this.fetched = -Infinity;
    this.emit();
  }
  settings(): FireConfig {
    return this.config.fire!;
  }
  records(): Hotspot[] {
    if (!this.event) return [];
    const config = this.config.fire!;
    const floor = MIN_CONFIDENCE_RANK[config.min_confidence!];
    const maxAge = config.window_h! * 3600;
    return this.event.records.filter(
      (record) =>
        CONFIDENCE_RANK[record.confidence] >= floor && record.age_s <= maxAge,
    );
  }
  freshness(records = this.records()): FireFreshness {
    let newest: string | null = null;
    for (const record of records)
      if (newest === null || record.acquired > newest) newest = record.acquired;
    return {
      fetchedAt: this.event?.fetched_at ?? null,
      newestAcquired: newest,
      count: records.length,
      total: this.event?.records.length ?? 0,
      truncated: this.event?.truncated ?? false,
      sources: [...(this.event?.sources ?? [])],
    };
  }
  view(): FireView {
    const records = this.records();
    return {
      records,
      freshness: this.freshness(records),
      config: this.config.fire!,
      status: this.status,
    };
  }
  subscribe(listener: (view: FireView) => void): () => void {
    this.listeners.add(listener);
    listener(this.view());
    return () => this.listeners.delete(listener);
  }
  private emit(): void {
    const view = this.view();
    for (const listener of this.listeners) listener(view);
  }
  dispose(): void {
    this.listeners.clear();
    this.event = null;
    this.status = null;
    this.fetched = -Infinity;
  }
}

function elapsed(milliseconds: number): string {
  const minutes = Math.max(0, Math.round(milliseconds / 60000));
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return rest ? `${hours} h ${rest} min` : `${hours} h`;
}
/** "3 h 12 min ago" from a record's own age, never from a local clock delta. */
export function ageLabel(ageS: number): string {
  return `${elapsed(Math.max(0, ageS) * 1000)} ago`;
}
/** Exact wording of the fire entry in the map data status popover. */
export function fireStatusLine(
  freshness: FireFreshness,
  now = Date.now(),
): string {
  const parts = ['Fire'];
  const fetched = freshness.fetchedAt ? Date.parse(freshness.fetchedAt) : NaN;
  parts.push(
    Number.isFinite(fetched)
      ? `updated ${elapsed(now - fetched)} ago`
      : 'waiting for data',
  );
  const newest = freshness.newestAcquired
    ? Date.parse(freshness.newestAcquired)
    : NaN;
  if (freshness.count && Number.isFinite(newest))
    parts.push(
      `newest detection ${new Date(newest).toLocaleTimeString(undefined, {
        hour: '2-digit',
        minute: '2-digit',
      })} (${elapsed(now - newest)} ago)`,
    );
  parts.push(`${freshness.count} hotspot${freshness.count === 1 ? '' : 's'}`);
  if (freshness.truncated) parts.push('showing the first 10,000');
  return parts.join(' · ');
}
