import { expect, it, vi } from 'vitest';
import type { Map } from 'leaflet';
import { RadarLayer } from '../../../src/layers/radar/layer';
import type {
  RadarController,
  RadarView,
} from '../../../src/layers/radar/controller';
const mocks = vi.hoisted(() => {
  const context = { clearRect: vi.fn(), drawImage: vi.fn() };
  return {
    context,
    canvas: {
      style: {},
      width: 0,
      height: 0,
      getContext: () => context,
      remove: vi.fn(),
    },
    position: vi.fn(),
  };
});
vi.mock('leaflet', () => ({
  DomUtil: { create: () => mocks.canvas, setPosition: mocks.position },
}));
it('clears rounded rectangles before every draw and keeps drawing during pinch zoom', () => {
  const events = new globalThis.Map<string, () => void>();
  const images = [
    { tile: { z: 0, x: 0, y: 0 }, image: 'placeholder' },
    { tile: { z: 1, x: 0, y: 0 }, image: 'exact' },
  ];
  const view = {
    visible: true,
    config: { provider: 'rainviewer', opacity: 0.5 },
    images,
  } as unknown as RadarView;
  const controller = {
    subscribe: (fn: (v: RadarView) => void) => {
      fn(view);
      return () => {};
    },
    setVisible: vi.fn(),
    setViewport: vi.fn(),
    view: () => view,
  } as unknown as RadarController;
  const bounds = {
    getWest: () => -170,
    getEast: () => 170,
    getSouth: () => -80,
    getNorth: () => 80,
  };
  const map = {
    getPane: () => ({ style: {} }),
    on: (name: string, fn: () => void) => events.set(name, fn),
    off: vi.fn(),
    getBounds: () => bounds,
    getZoom: () => 1,
    getSize: () => ({ x: 500, y: 500 }),
    containerPointToLayerPoint: () => ({ x: 0, y: 0 }),
    latLngToContainerPoint: ([lat, lon]: number[]) => ({
      x: lon + 180.3,
      y: 90.3 - lat,
    }),
  } as unknown as Map;
  const layer = new RadarLayer(controller);
  layer.attach(map);
  mocks.context.clearRect.mockClear();
  mocks.context.drawImage.mockClear();
  events.get('zoom')!();
  expect(events.has('zoomstart')).toBe(false);
  expect(mocks.canvas.style).toHaveProperty('visibility', '');
  const draw = mocks.context.drawImage;
  expect(draw.mock.calls.map((c) => c[0])).toEqual(['placeholder', 'exact']);
  for (let i = 0; i < 2; i++) {
    expect(mocks.context.clearRect.mock.invocationCallOrder[i]).toBeLessThan(
      draw.mock.invocationCallOrder[i],
    );
    expect(mocks.context.clearRect.mock.calls[i]).toEqual(
      draw.mock.calls[i].slice(1),
    );
    expect(draw.mock.calls[i].slice(1).every(Number.isInteger)).toBe(true);
  }
  expect(mocks.canvas.width * mocks.canvas.height * 4).toBeLessThanOrEqual(
    8 * 1024 * 1024,
  );
  layer.dispose();
});
