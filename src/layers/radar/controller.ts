import defaults from '../../../contracts/card-defaults.json';
import type { CardConfig } from '../../config/types';
import type { RadarTile } from '../../data/client';
import type { SnapshotEvent, Viewport } from '../../data/types';

export type RadarConfig = NonNullable<CardConfig['radar']>;
export type RadarManifest = Extract<SnapshotEvent, { kind: 'radar-manifest' }>;
export type RadarStatus = Extract<
  SnapshotEvent,
  { kind: 'status' }
>['statuses'][number];
export interface TileClient {
  loadTile(tile: RadarTile, signal?: AbortSignal): Promise<string>;
  releaseTile(url: string): void;
}
export interface RadarImage {
  tile: RadarTile;
  url: string;
  image: CanvasImageSource;
}
export interface RadarView {
  config: RadarConfig;
  manifest: RadarManifest | null;
  frames: RadarManifest['frames'];
  index: number;
  playing: boolean;
  visible: boolean;
  images: readonly RadarImage[];
  displayedTime: string | null;
  status: RadarStatus | null;
  state: 'loading' | 'current' | 'stale' | 'unavailable' | 'outside-coverage';
  message: string | null;
  bufferedFrames: number;
  decodedBytes: number;
}
interface BufferFrame {
  id: string;
  time: string;
}
const MAX_TILES = 32; // Per view; the shared store holds 96 tiles including reservations.
const tileKey = (t: RadarTile) => JSON.stringify(t);
const clamp = (value: number, low: number, high: number) =>
  Math.max(low, Math.min(high, value));
export const longitude = (x: number, z: number) => (x / 2 ** z) * 360 - 180;
export const latitude = (y: number, z: number) =>
  (Math.atan(Math.sinh(Math.PI * (1 - (2 * y) / 2 ** z))) * 180) / Math.PI;
function tileY(lat: number, z: number): number {
  const radians = (clamp(lat, -85.05112878, 85.05112878) * Math.PI) / 180;
  return clamp(
    Math.floor(((1 - Math.asinh(Math.tan(radians)) / Math.PI) / 2) * 2 ** z),
    0,
    2 ** z - 1,
  );
}
export function intersects(a: Viewport, b: Viewport): boolean {
  const ranges = (v: Viewport) =>
    v.west <= v.east
      ? [[v.west, v.east]]
      : [
          [v.west, 180],
          [-180, v.east],
        ];
  return (
    a.north > b.south &&
    a.south < b.north &&
    ranges(a).some(([w, e]) => ranges(b).some(([bw, be]) => e > bw && w < be))
  );
}
/** Visible tiles only. Coarsen exceptionally large viewports to a bounded grid. */
export function viewportTiles(
  viewport: Viewport,
  manifest: RadarManifest,
): RadarTile[] {
  for (
    let z = Math.min(
      manifest.native_max_zoom,
      Math.max(0, Math.floor(viewport.zoom)),
    );
    z >= 0;
    z--
  ) {
    const count = 2 ** z;
    const x = (lon: number) =>
      clamp(Math.floor(((lon + 180) / 360) * count), 0, count - 1);
    const ranges =
      viewport.west <= viewport.east
        ? [[x(viewport.west), x(viewport.east)]]
        : [
            [x(viewport.west), count - 1],
            [0, x(viewport.east)],
          ];
    const tiles: RadarTile[] = [];
    const seen = new Set<string>();
    outer: for (const [west, east] of ranges)
      for (let tx = west; tx <= east; tx++)
        for (
          let y = tileY(viewport.north, z);
          y <= tileY(viewport.south, z);
          y++
        ) {
          const bounds = {
            west: longitude(tx, z),
            east: longitude(tx + 1, z),
            north: latitude(y, z),
            south: latitude(y + 1, z),
            zoom: z,
          };
          const key = `${tx}/${y}`;
          if (
            seen.has(key) ||
            !intersects(viewport, bounds) ||
            (manifest.coverage && !intersects(bounds, manifest.coverage.bounds))
          )
            continue;
          seen.add(key);
          tiles.push({
            product: manifest.product,
            frame: '',
            z,
            x: tx,
            y,
            size: 256,
            style: 'default',
          });
          if (tiles.length > MAX_TILES) break outer;
        }
    if (tiles.length <= MAX_TILES) return tiles;
  }
  return [];
}
const canceled = () => new DOMException('Canceled', 'AbortError');
/** Observe both outcomes even after abort; an uncooperative dependency must not
 * hold a controller slot forever. Late resources still need explicit disposal. */
function abortable<T>(
  promise: Promise<T>,
  signal: AbortSignal,
  discard?: (value: T) => void,
): Promise<T> {
  return new Promise((resolve, reject) => {
    let aborted = false;
    const cancel = () => {
      aborted = true;
      signal.removeEventListener('abort', cancel);
      reject(canceled());
    };
    signal.addEventListener('abort', cancel, { once: true });
    promise.then(
      (value) => {
        signal.removeEventListener('abort', cancel);
        if (aborted) discard?.(value);
        else resolve(value);
      },
      (error) => {
        signal.removeEventListener('abort', cancel);
        reject(error);
      },
    );
    if (signal.aborted) cancel();
  });
}
export async function decode(
  url: string,
  signal: AbortSignal,
): Promise<CanvasImageSource> {
  if (signal.aborted) throw canceled();
  const image = new Image();
  image.src = url;
  try {
    await abortable(image.decode(), signal);
    if (signal.aborted) throw canceled();
    if (image.naturalWidth !== 256 || image.naturalHeight !== 256)
      throw new Error('Invalid radar dimensions');
    return image;
  } finally {
    // Chromium may leave decode() pending forever after clearing src. Abort the
    // wrapper first; clearing the image is cleanup, not our cancellation signal.
    if (signal.aborted) image.src = '';
  }
}
interface TileLease {
  url: string;
  release(): void;
}
interface TileOwnership {
  pending: number;
  urls: Map<string, { owners: number; released: boolean }>;
}
/** Source selection/HA demand stays with the card; this controller owns rendering work. */
export class RadarController {
  private config: RadarConfig = { ...defaults.radar } as RadarConfig;
  private manifest: RadarManifest | null = null;
  private status: RadarStatus | null = null;
  private viewport?: Viewport;
  private frames: RadarManifest['frames'] = [];
  private index = -1;
  private visible = true;
  private playing = false;
  private followLatest = true;
  private disposed = false;
  private buffer = new Map<string, RadarImage & TileLease>();
  private ownership = new Map<string, TileOwnership>();
  private ready = true;
  private inFlight = 0;
  private slots = new Set<() => void>();
  private displayed: BufferFrame | null = null;
  private work = new AbortController();
  private timer?: ReturnType<typeof setTimeout>;
  private listeners = new Set<(view: RadarView) => void>();
  private state: RadarView['state'] = 'loading';
  private message: string | null = null;
  private loading = false;
  constructor(
    private client: TileClient,
    private options: { decode?: typeof decode } = {},
  ) {}
  subscribe(listener: (view: RadarView) => void): () => void {
    this.listeners.add(listener);
    listener(this.view());
    return () => this.listeners.delete(listener);
  }
  configure(config: RadarConfig): void {
    if (this.disposed) return;
    const previous = this.config;
    this.config = { ...defaults.radar, ...config } as RadarConfig;
    if (previous.provider !== this.config.provider) {
      this.reset();
      this.manifest = null;
      this.status = null;
      this.frames = [];
      this.index = -1;
      this.state = 'loading';
      this.message = null;
      this.followLatest = true;
    }
    if (previous.history_minutes !== this.config.history_minutes) {
      this.cancelWork();
      this.selectFrames();
      this.prune();
      void this.show();
    }
    if (previous.mode !== this.config.mode) {
      this.playing = this.config.mode === 'loop';
      this.followLatest = !this.playing;
      if (!this.playing) this.index = this.frames.length - 1;
      void this.show();
    }
    this.schedule();
    this.emit();
  }
  receive(event: SnapshotEvent): void {
    if (this.disposed) return;
    if (event.kind === 'status') {
      this.status =
        event.statuses.find(
          (s) => s.layer === 'radar' && s.provider === this.config.provider,
        ) ?? this.status;
      this.emit();
      return;
    }
    if (
      event.kind !== 'radar-manifest' ||
      event.provider !== this.config.provider
    )
      return;
    const previous = this.manifest;
    const changedIdentity =
      previous &&
      (previous.subscription_id !== event.subscription_id ||
        previous.product !== event.product ||
        previous.native_max_zoom !== event.native_max_zoom);
    if (changedIdentity) this.reset();
    else if (
      previous &&
      JSON.stringify(previous.frames) !== JSON.stringify(event.frames)
    )
      this.cancelWork();
    if (
      previous &&
      JSON.stringify(previous.coverage) !== JSON.stringify(event.coverage)
    )
      this.reset();
    this.manifest = event;
    this.selectFrames();
    this.prune();
    if ((this.followLatest && !this.playing) || !previous)
      this.index = this.frames.length - 1;
    void this.show();
  }
  setViewport(viewport: Viewport): void {
    if (
      this.disposed ||
      JSON.stringify(viewport) === JSON.stringify(this.viewport)
    )
      return;
    if (this.displayed && !this.complete(this.displayed.id)) {
      const index = this.frames.findIndex((f) => f.id === this.displayed!.id);
      if (index >= 0) this.index = index;
    }
    this.viewport = { ...viewport };
    this.cancelWork();
    void this.show();
  }
  setReady(ready: boolean): void {
    if (this.ready === ready) return;
    this.ready = ready;
    if (!ready) this.cancelWork();
    void this.show();
  }
  setVisible(visible: boolean): void {
    if (this.disposed || this.visible === visible) return;
    this.visible = visible;
    if (!visible) this.reset();
    else void this.show();
    this.emit();
  }
  latest(): void {
    this.playing = false;
    this.seek(this.frames.length - 1);
    this.followLatest = true;
  }
  play(value = true): void {
    this.playing = value;
    if (value) this.followLatest = false;
    this.schedule();
    this.emit();
  }
  seek(index: number): void {
    if (this.disposed) return;
    this.followLatest = false;
    this.index = clamp(
      Math.round(index),
      0,
      Math.max(0, this.frames.length - 1),
    );
    this.cancelWork();
    void this.show();
  }
  private selectFrames(): void {
    const current = this.frames[this.index]?.id;
    const frames = [...(this.manifest?.frames ?? [])].sort(
      (a, b) => Date.parse(a.time) - Date.parse(b.time),
    );
    const cutoff =
      Date.parse(frames.at(-1)?.time ?? '') -
      this.config.history_minutes! * 60000;
    this.frames = frames.filter((f) => Date.parse(f.time) >= cutoff);
    const kept = this.frames.findIndex((f) => f.id === current);
    this.index = kept >= 0 ? kept : this.frames.length - 1;
  }
  private prune(): void {
    const allowed = new Set(this.frames.map((f) => f.id));
    for (const [key, image] of this.buffer)
      if (!allowed.has(image.tile.frame)) this.release(key);
    if (this.displayed && !allowed.has(this.displayed.id))
      this.displayed = null;
  }
  private cancelWork(): void {
    this.work.abort();
    this.work = new AbortController();
    this.loading = false;
    clearTimeout(this.timer);
    this.timer = undefined;
  }
  private reset(): void {
    this.cancelWork();
    for (const key of [...this.buffer.keys()]) this.release(key);
    this.displayed = null;
  }
  private release(key: string): void {
    const image = this.buffer.get(key);
    if (!image) return;
    this.buffer.delete(key);
    image.release();
  }
  private async acquire(
    tile: RadarTile,
    signal: AbortSignal,
  ): Promise<TileLease> {
    const key = tileKey(tile);
    let record = this.ownership.get(key);
    if (!record) {
      record = { pending: 0, urls: new Map() };
      this.ownership.set(key, record);
    }
    const ownership = record;
    const cleanup = () => {
      if (
        !ownership.pending &&
        [...ownership.urls.values()].every((u) => !u.owners)
      )
        this.ownership.delete(key);
    };
    ownership.pending++;
    try {
      const url = await this.client.loadTile(tile, signal);
      let resource = ownership.urls.get(url);
      if (!resource) {
        resource = { owners: 0, released: false };
        ownership.urls.set(url, resource);
      }
      const owned = resource;
      owned.owners++;
      let released = false;
      return {
        url,
        release: () => {
          if (released) return;
          released = true;
          owned.owners--;
          if (!owned.owners && !owned.released) {
            owned.released = true;
            this.client.releaseTile(url);
          }
          cleanup();
        },
      };
    } finally {
      ownership.pending--;
      cleanup();
    }
  }
  private needed(frame: string): RadarTile[] {
    if (!this.viewport || !this.manifest) return [];
    return viewportTiles(this.viewport, this.manifest).map((t) => ({
      ...t,
      frame,
    }));
  }
  private complete(frame: string): boolean {
    return this.needed(frame).every((t) => this.buffer.has(tileKey(t)));
  }
  private images(): RadarImage[] {
    if (!this.displayed || !this.viewport) return [];
    const needed = new Set(this.needed(this.displayed.id).map(tileKey));
    const complete = this.complete(this.displayed.id);
    const exact: RadarImage[] = [],
      placeholders: RadarImage[] = [];
    for (const [key, image] of this.buffer) {
      if (image.tile.frame !== this.displayed.id) continue;
      if (needed.has(key)) exact.push(image);
      else if (!complete) {
        const t = image.tile;
        if (
          intersects(this.viewport, {
            west: longitude(t.x, t.z),
            east: longitude(t.x + 1, t.z),
            north: latitude(t.y, t.z),
            south: latitude(t.y + 1, t.z),
            zoom: t.z,
          })
        )
          placeholders.push(image);
      }
    }
    // Bound placeholder protection too: 32 placeholders + 32 exact displayed
    // tiles leave room for a complete 32-tile candidate in the 96-tile store.
    return [
      ...placeholders.sort((a, b) => a.tile.z - b.tile.z).slice(0, MAX_TILES),
      ...exact,
    ];
  }
  private reserve(frame: string): boolean {
    const protectedKeys = new Set([
      ...this.images().map((i) => tileKey(i.tile)),
      ...this.needed(frame).map(tileKey),
      ...this.needed(this.frames[this.index]?.id ?? '').map(tileKey),
    ]);
    while (this.buffer.size + this.inFlight >= 96) {
      const victim = [...this.buffer.keys()].find((k) => !protectedKeys.has(k));
      if (!victim) return false;
      this.release(victim);
    }
    return true;
  }
  private async load(index: number, signal: AbortSignal): Promise<BufferFrame> {
    // Drain abort-aware wrappers so known URLs are released before reuse.
    // Underlying dependencies that ignore abort do not hold these slots.
    while (this.inFlight > 0 && !signal.aborted)
      await new Promise<void>((resolve) => this.slots.add(resolve));
    if (signal.aborted) throw new Error('Canceled');
    const frame = this.frames[index];
    const missing = this.needed(frame.id).filter(
      (t) => !this.buffer.has(tileKey(t)),
    );
    const v = this.viewport!;
    const center = (v.west + (v.east < v.west ? v.east + 360 : v.east)) / 2;
    const distance = (t: RadarTile) => {
      const dx = Math.abs(longitude(t.x + 0.5, t.z) - center) % 360;
      return (
        Math.min(dx, 360 - dx) ** 2 +
        (latitude(t.y + 0.5, t.z) - (v.north + v.south) / 2) ** 2
      );
    };
    missing.sort((a, b) => distance(a) - distance(b));
    let failed = false;
    const run = async () => {
      while (missing.length && !signal.aborted) {
        // Canceled wrappers release reservations promptly.
        while (this.inFlight >= 4 && !signal.aborted)
          await new Promise<void>((resolve) => this.slots.add(resolve));
        if (signal.aborted || !missing.length) return;
        if (!this.reserve(frame.id)) {
          failed = true;
          return;
        }
        const tile = missing.shift()!;
        this.inFlight++;
        let lease: TileLease | undefined;
        try {
          lease = await abortable(this.acquire(tile, signal), signal, (late) =>
            late.release(),
          );
          if (signal.aborted) throw canceled();
          const image = await abortable(
            (this.options.decode ?? decode)(lease.url, signal),
            signal,
          );
          if (signal.aborted) throw canceled();
          this.buffer.set(tileKey(tile), { tile, ...lease, image });
          lease = undefined;
          if (!this.displayed) this.displayed = frame;
          this.emit();
        } catch {
          lease?.release();
          failed = true;
        } finally {
          this.inFlight--;
          for (const wake of this.slots) wake();
          this.slots.clear();
        }
      }
    };
    await Promise.all(Array.from({ length: Math.min(4, missing.length) }, run));
    if (signal.aborted) throw new Error('Canceled');
    if (failed || !this.complete(frame.id))
      throw new Error('Radar image unavailable');
    return frame;
  }
  private async show(): Promise<void> {
    if (
      this.loading ||
      this.disposed ||
      !this.visible ||
      !this.viewport ||
      !this.manifest
    ) {
      this.emit();
      return;
    }
    if (!this.frames.length) {
      this.state = 'unavailable';
      this.message = 'No advertised radar frames';
      this.emit();
      return;
    }
    if (
      this.manifest.coverage &&
      !intersects(this.viewport, this.manifest.coverage.bounds)
    ) {
      this.state = 'outside-coverage';
      this.message = this.manifest.coverage.description;
      this.emit();
      return;
    }
    const wanted = this.frames[this.index];
    if (this.complete(wanted.id)) {
      this.displayed = wanted;
      this.state = 'current';
      this.message = null;
      this.emit();
      if (!this.ready || !this.playing) {
        this.schedule();
        return;
      }
    }
    if (!this.ready) {
      this.state = 'loading';
      this.message = 'Loading radar frame';
      this.emit();
      return;
    }
    this.loading = true;
    if (!this.complete(wanted.id)) {
      this.state = 'loading';
      this.message = 'Loading radar frame';
    }
    this.emit();
    const signal = this.work.signal;
    try {
      const frame = await this.load(this.index, signal);
      if (signal.aborted) return;
      this.displayed = frame;
      this.state = 'current';
      this.message = null;
      this.emit();
      // Only one adjacent frame, after the displayed frame is complete. Static
      // latest mode performs no historical requests.
      if (this.playing && this.frames.length > 1) {
        const next = (this.index + 1) % this.frames.length;
        await this.load(next, signal);
        if (!signal.aborted) this.emit();
      }
      if (!signal.aborted) {
        this.loading = false;
        this.schedule();
      }
    } catch {
      if (signal.aborted) return;
      this.state = this.displayed ? 'stale' : 'unavailable';
      this.message =
        this.displayed && this.displayed.id !== wanted.id
          ? 'Radar image unavailable. Showing the previous frame.'
          : 'Radar image unavailable.';
      this.playing = false;
      this.loading = false;
      clearTimeout(this.timer);
      this.emit();
    }
  }
  private schedule(): void {
    clearTimeout(this.timer);
    this.timer = undefined;
    if (
      this.disposed ||
      !this.visible ||
      !this.ready ||
      !this.playing ||
      this.loading ||
      this.frames.length < 2
    )
      return;
    this.timer = setTimeout(
      () => this.seek((this.index + 1) % this.frames.length),
      this.config.frame_duration_ms!,
    );
  }
  view(): RadarView {
    const failed =
      this.status && ['stale', 'unavailable'].includes(this.status.state);
    return {
      config: this.config,
      manifest: this.manifest,
      frames: this.frames,
      index: this.index,
      playing: this.playing,
      visible: this.visible,
      images: this.images(),
      displayedTime: this.displayed?.time ?? null,
      status: this.status,
      state: failed && this.state === 'current' ? 'stale' : this.state,
      message: this.message ?? this.status?.message ?? null,
      bufferedFrames: new Set(
        [...this.buffer.values()].map((i) => i.tile.frame),
      ).size,
      decodedBytes: this.buffer.size * 256 * 256 * 4,
    };
  }
  private emit(): void {
    const view = this.view();
    for (const listener of this.listeners) listener(view);
  }
  dispose(): void {
    this.disposed = true;
    this.reset();
    this.listeners.clear();
    this.manifest = null;
    this.frames = [];
  }
}
