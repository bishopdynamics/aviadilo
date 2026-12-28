"""One shared integration runtime and bounded viewer-demand foundation."""

import asyncio
import json
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any

from aiohttp import ClientSession
from homeassistant.auth.models import User
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from yarl import URL

from .assets import AssetFailure, AssetGeneration, AssetPayload, AssetRequest, authorize_photo
from .cache import Cache
from .config_flow import resolve_anchor, settings
from .const import FIRE_KEY_MESSAGE, FIRE_SIGNAL, FIRE_SOURCES, HEARTBEAT_SECONDS, LEASE_SECONDS
from .models import AircraftResult, FireResult, Viewport
from .providers.asset_http import InvalidAsset
from .providers.dwd_icon import DwdIconProvider, Region, region_for
from .providers.nasa_firms import NasaFirmsProvider
from .providers.osm import OsmProvider
from .providers.photos import PhotoProvider
from .scheduler import ProviderBlocked, ProviderError, QueueFull, Scheduler

# The 20 replay slots also hold aircraft, fire and all three radar manifests.
MAX_WIND_REGIONS = 12
MAX_SNAPSHOTS = 20
ASSET_TIMEOUT_SECONDS = 110


@dataclass(frozen=True)
class Demand:
    """Transport-independent selection; socket ownership is enforced in slice 3."""

    aircraft: bool = False
    radar: str | None = None
    wind: bool = False
    fire: bool = False

    def products(self) -> set[str]:
        products = set()
        if self.aircraft:
            products.add("aircraft")
        if self.radar:
            if self.radar not in ("rainviewer", "noaa_mrms", "noaa_ksox"):
                raise ValueError("Invalid radar source")
            products.add(self.radar)
        if self.wind:
            products.add("wind")
        if self.fire:
            products.add("fire")
        return products


@dataclass
class Lease:
    demand: Demand
    expires: float


@dataclass(frozen=True)
class Producer:
    """Future adapters supply a fetch and consumer; every fetch uses the queue."""

    provider: str
    key: str
    interval: float
    fetch: Callable[[], Awaitable[Any]]
    consume: Callable[[Any], None]
    # False when the adapter itself enters the provider lane, once per upstream
    # request, because one poll fans out to several bounded requests.
    paced: bool = True


@dataclass(frozen=True)
class Viewer:
    subscription_id: int
    revision: int
    user_id: str
    demand: Demand
    viewport: Viewport
    send: Callable[[dict[str, Any]], None]
    end: Callable[[str], None]


@dataclass(frozen=True)
class Publication:
    """Capture before async work; wind is scoped to its captured viewport."""

    product: str
    audiences: tuple[tuple[str, Viewer], ...]
    viewport: Viewport | None
    area: tuple[float, float] | None = None


class AviadiloService:
    def __init__(
        self,
        hass: HomeAssistant,
        config: dict[str, Any],
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        config = settings(config, {})
        self.hass, self.config, self.clock, self.sleep = hass, config, clock, sleep
        self.session: ClientSession = async_get_clientsession(hass)
        self.scheduler = Scheduler(
            config["provider_pacing"],
            clock=clock,
            sleep=sleep,
            history=hass.data.get("aviadilo_provider_history"),
        )
        hass.data["aviadilo_provider_history"] = self.scheduler.buckets
        self.cache = Cache(
            Path(hass.config.config_dir) / "aviadilo_cache",
            disk_bytes=config["disk_cache_mib"] * 1024 * 1024,
            retained_memory_bytes=24 * 1024 * 1024,
        )
        self.generation: AssetGeneration = hass.data.setdefault(
            "aviadilo_asset_generation", AssetGeneration()
        )
        self.osm = OsmProvider(self.session, self.cache, self.scheduler)
        self.photos = PhotoProvider(self.scheduler)
        self.asset_tasks: set[asyncio.Task[Any]] = set()
        self.asset_epoch = 0
        self.clearing = False
        self.lifecycle_lock = asyncio.Lock()
        self.leases: dict[str, Lease] = {}
        self.producers: dict[str, Producer] = {}
        self.tasks: dict[str, asyncio.Task[None]] = {}
        self.monitor: asyncio.Task[None] | None = None
        self.expiry_timer: asyncio.TimerHandle | None = None
        self.closed = False
        self.anchor_state = "current"
        self.product_states: dict[str, str] = {}
        self.radar_due: dict[str, float] = {}
        self.wind_adapter: DwdIconProvider | None = None
        self.fire_adapter: NasaFirmsProvider | None = None
        self.fire_snapshot: dict[str, Any] | None = None
        self.wind_tasks: dict[str, asyncio.Task[None]] = {}
        self.wind_states: dict[str, tuple[str, float | None]] = {}
        self.entry_id: str | None = None
        self.status_signatures: dict[str, str] = {}
        self.viewers: dict[str, Viewer] = {}
        self.snapshots: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self.snapshot_areas: dict[str, tuple[float, float] | None] = {}
        from .http import TileGateway

        self.tiles = TileGateway(self)

    def watch(self, lease_id: str, viewer: Viewer) -> None:
        self.viewers[lease_id] = viewer
        try:
            self.subscribe(lease_id, viewer.demand)
        except Exception:
            self.viewers.pop(lease_id, None)
            raise
        self.tiles.reconcile()

    def capture(self, product: str, viewport: Viewport | None = None) -> Publication:
        self.reconcile()
        return Publication(
            product,
            tuple(
                (key, viewer)
                for key, viewer in self.viewers.items()
                if product in viewer.demand.products()
                and (
                    product != "wind"
                    or self._snapshot_key(product, viewer.viewport)
                    == self._snapshot_key(product, viewport)
                )
            ),
            deepcopy(viewport),
            resolve_anchor(self.hass, self.config["anchor"]),
        )

    @staticmethod
    def _snapshot_key(product: str, viewport: Viewport | None) -> str:
        region = region_for(viewport) if product == "wind" and viewport else None
        return json.dumps([product, region.key if region else None], sort_keys=True)

    def publish(self, context: Publication, payload: dict[str, Any]) -> bool:
        """Publish normalized data to still-current captured audiences.

        Adapters capture before awaiting, then supply kind/provider/data without
        an envelope. Snapshot replay is bounded to 8 MiB and 20 viewport keys.
        """
        from .websocket import validate_event

        if any(key in payload for key in ("schema_version", "subscription_id", "revision")):
            raise ValueError("Publication payload must not contain a viewer envelope")
        sample = validate_event(
            {**payload, "schema_version": 1, "subscription_id": 1, "revision": 0}
        )
        expected = {
            "aircraft": ("aircraft", self.config["aircraft_provider"]),
            "wind": ("wind-grid", "dwd_icon_global"),
            "fire": ("fire-hotspots", "nasa_firms"),
        }.get(context.product, ("radar-manifest", context.product))
        if (sample["kind"], sample.get("provider")) != expected:
            raise ValueError("Publication source/product mismatch")
        self.reconcile()
        audience = [
            (key, viewer)
            for key, viewer in context.audiences
            if self.viewers.get(key) is viewer and key in self.leases
        ]
        background = (self.config["background_collection"] and context.product == "aircraft") or (
            # Sensors keep the fire product collected whenever a key is saved.
            context.product == "fire" and bool(self.config["firms_map_key"])
        )
        try:
            same_area = context.area == resolve_anchor(self.hass, self.config["anchor"])
        except ValueError:
            same_area = False
        demanded = context.product == "aircraft" and any(
            v.demand.aircraft for v in self.viewers.values()
        )
        if self.closed or not same_area or not (audience or background or demanded):
            return False
        stored = deepcopy(payload)
        key = self._snapshot_key(context.product, context.viewport)
        if len(json.dumps(stored).encode()) > 8 * 1024 * 1024:
            raise ValueError("Snapshot exceeds memory bound")
        self.snapshots[key] = stored
        self.snapshot_areas[key] = context.area
        self.snapshots.move_to_end(key)
        while (
            len(self.snapshots) > MAX_SNAPSHOTS
            or sum(len(json.dumps(v).encode()) for v in self.snapshots.values()) > 8 * 1024 * 1024
        ):
            expired_key, _ = self.snapshots.popitem(last=False)
            self.snapshot_areas.pop(expired_key, None)
        for _, viewer in audience:
            viewer.send(self.envelope(viewer, stored))
        self.tiles.reconcile()
        return True

    @staticmethod
    def envelope(viewer: Viewer, payload: dict[str, Any]) -> dict[str, Any]:
        return {
            **deepcopy(payload),
            "schema_version": 1,
            "subscription_id": viewer.subscription_id,
            "revision": viewer.revision,
        }

    def status_event(self, viewer: Viewer, reason: str | None = None) -> dict[str, Any]:
        statuses = []
        for layer, product, provider in (
            ("aircraft", "aircraft", self.config["aircraft_provider"]),
            ("radar", viewer.demand.radar, viewer.demand.radar),
            ("wind", "wind", "dwd_icon_global"),
            ("fire", "fire", "nasa_firms"),
        ):
            if product not in viewer.demand.products():
                continue
            available = product in self.producers
            interval = None
            if available:
                producer = self.producers[product]
                bucket = self.scheduler.buckets[self.scheduler.bucket_name(producer.provider)]
                interval = max(producer.interval, bucket.interval)
            payload = self.snapshots.get(self._snapshot_key(product or "", viewer.viewport))
            try:
                current_area = resolve_anchor(self.hass, self.config["anchor"])
            except ValueError:
                current_area = None
            if (
                self.snapshot_areas.get(self._snapshot_key(product or "", viewer.viewport))
                != current_area
            ):
                payload = None
            last_success = (
                payload.get("fetched_at" if product in ("aircraft", "fire") else "generated_at")
                if payload
                else None
            )
            state = "loading" if available else "unavailable"
            message = None if available else "Source adapter is not installed"
            if layer == "fire" and not self.config["firms_map_key"]:
                message = FIRE_KEY_MESSAGE
            if available and (product == "aircraft" or layer == "radar"):
                failure = bucket.state in ("cooldown", "configuration_required")
                failure = failure or self.product_states.get(product) in (
                    "unavailable",
                    "configuration_required",
                )
                if last_success:
                    age = max(0, time.time() - datetime.fromisoformat(last_success).timestamp())
                    state = (
                        "stale"
                        if failure
                        or age > max(60 if product == "aircraft" else 900, (interval or 0) * 2)
                        else "current"
                    )
                elif failure:
                    state = "unavailable"
                if layer == "radar" and payload:
                    frames = payload["frames"]
                    if not frames:
                        state, message = "unavailable", "No advertised radar frames"
                    elif (
                        time.time()
                        - max(datetime.fromisoformat(frame["time"]).timestamp() for frame in frames)
                        > 900
                    ):
                        state = "stale"
                        message = "Latest advertised radar frame is older than 15 minutes"
                if failure:
                    message = (
                        "Correct provider configuration and reload"
                        if bucket.blocked
                        else "Source unavailable; shared collection will retry"
                    )
                interval = min(86400, max(interval or 0, bucket.cooldown - self.clock()))
                if current_area is None:
                    state, message = "unavailable", "Collection anchor is unavailable"
            if available and layer == "wind" and self.wind_adapter:
                region = region_for(viewer.viewport)
                record = self.wind_states.get(region.key) if region else None
                last_success = (
                    datetime.fromtimestamp(record[1], UTC).isoformat().replace("+00:00", "Z")
                    if record and record[1] is not None
                    else None
                )
                failure = bucket.state in ("cooldown", "configuration_required") or bool(
                    record and record[0] != "current"
                )
                state = "current" if payload else "loading"
                if payload and (failure or not record or time.time() - (record[1] or 0) >= 3600):
                    state = "stale"
                elif failure:
                    state = "unavailable"
                if region and region.key not in self._wind_regions():
                    state, message = (
                        "unavailable",
                        "Wind active-region limit reached (12); close an unused map",
                    )
                elif failure:
                    message = (
                        "Wind source unavailable; retaining the last model-valid field"
                        if payload
                        else "Wind source unavailable; shared collection will retry"
                    )
                if current_area is None:
                    state, message = "unavailable", "Collection anchor is unavailable"
                if (
                    payload
                    and abs(datetime.fromisoformat(payload["valid_time"]).timestamp() - time.time())
                    > 10800
                ):
                    state = "stale"
                    message = "Advertised model-valid time is more than three hours from now"
                if payload and not any(value is not None for value in payload["u_mps"]):
                    state = "unavailable"
                    message = "No wind data is available for this model-valid field."
                interval = min(86400, max(interval or 0, bucket.cooldown - self.clock()))
            if available and layer == "fire":
                blocked = (
                    bucket.blocked or self.product_states.get("fire") == "configuration_required"
                )
                partial_sources = payload is not None and set(payload["sources"]) != set(
                    FIRE_SOURCES
                )
                failure = (
                    blocked
                    or bucket.state == "cooldown"
                    or self.product_states.get("fire") == "unavailable"
                )
                if last_success:
                    age = max(0, time.time() - datetime.fromisoformat(last_success).timestamp())
                    state = (
                        "stale"
                        if failure or partial_sources or age > max(1800, (interval or 0) * 2)
                        else "current"
                    )
                elif failure:
                    state = "unavailable"
                if blocked:
                    message = FIRE_KEY_MESSAGE
                elif failure:
                    message = "Fire source unavailable; shared collection will retry"
                elif partial_sources:
                    message = "Only some FIRMS satellites answered the last poll"
                interval = min(86400, max(interval or 0, bucket.cooldown - self.clock()))
                if current_area is None:
                    state, message = "unavailable", "Collection anchor is unavailable"
            statuses.append(
                {
                    "layer": layer,
                    "provider": provider,
                    "state": "unavailable" if reason else state,
                    "last_success": last_success,
                    "effective_interval_s": interval,
                    "message": reason or message,
                }
            )
        if reason and not statuses:
            statuses.append(
                {
                    "layer": "aircraft",
                    "provider": self.config["aircraft_provider"],
                    "state": "unavailable",
                    "last_success": None,
                    "effective_interval_s": None,
                    "message": reason,
                }
            )
        return self.envelope(viewer, {"kind": "status", "statuses": statuses})

    def initial(self, lease_id: str) -> None:
        viewer = self.viewers[lease_id]
        status = self.status_event(viewer)
        self.status_signatures[lease_id] = json.dumps(status, sort_keys=True)
        viewer.send(status)
        for product in viewer.demand.products():
            key = self._snapshot_key(product, viewer.viewport)
            payload = self.snapshots.get(key)
            try:
                current_area = resolve_anchor(self.hass, self.config["anchor"])
            except ValueError:
                continue
            if payload and self.snapshot_areas.get(key) == current_area:
                viewer.send(self.envelope(viewer, payload))

    def info(self) -> dict[str, Any]:
        try:
            latitude, longitude = resolve_anchor(self.hass, self.config["anchor"])
            area = {
                "latitude": latitude,
                "longitude": longitude,
                "radius_m": self.config["aircraft_radius_m"],
            }
        except ValueError:
            area = None
        viewer = Viewer(
            1,
            0,
            "",
            Demand(True, "rainviewer", True, True),
            {"south": -90, "north": 90, "west": -180, "east": 180, "zoom": 0},
            lambda event: None,
            lambda reason: None,
        )
        return {
            "schema_version": 1,
            "entry_id": self.entry_id,
            "area": area,
            "capabilities": {
                "aircraft": [self.config["aircraft_provider"]]
                if "aircraft" in self.producers
                else [],
                "radar": [
                    p
                    for p in ("rainviewer", "noaa_mrms", "noaa_ksox")
                    if p in self.producers and p in self.tiles.sources
                ],
                "wind": ["dwd_icon_global"] if "wind" in self.producers else [],
                "fire": ["nasa_firms"] if self.config["firms_map_key"] else [],
            },
            "policies": {
                key: self.config["provider_pacing"][key]
                for key in (
                    "adsb_fi_min_interval_s",
                    "adsb_lol_min_interval_s",
                    "rainviewer_requests_per_minute",
                    "noaa_requests_per_minute",
                    "dwd_requests_per_minute",
                )
            },
            "statuses": self.status_event(viewer)["statuses"],
            "heartbeat_s": 20,
            "lease_s": 60,
            "backend_memory_mib": 64,
        }

    async def start(self) -> None:
        resolve_anchor(self.hass, self.config["anchor"])
        parent = await self.hass.async_add_executor_job(Path(self.hass.config.config_dir).resolve)
        self.cache.directory = parent / "aviadilo_cache"
        await self.cache.start()
        if "aircraft" not in self.producers:
            self._register_aircraft()
        self._register_radar()
        self._register_wind()
        self._register_fire()
        self.monitor = asyncio.create_task(self._monitor())

    def fire_changed(self) -> None:
        """Wake the sensor entities after every fire publication or state change."""
        async_dispatcher_send(self.hass, FIRE_SIGNAL)

    def _register_aircraft(self) -> None:
        from .providers.adsb_fi import AdsbFiProvider
        from .providers.adsb_lol import AdsbLolProvider

        adapter = (
            AdsbFiProvider if self.config["aircraft_provider"] == "adsb_fi" else AdsbLolProvider
        )(self.session, self.cache)

        async def fetch() -> tuple[Publication, AircraftResult]:
            context = self.capture("aircraft")
            if context.area is None:
                raise ValueError("Missing collection anchor")
            result = await adapter.fetch(
                {
                    "latitude": context.area[0],
                    "longitude": context.area[1],
                    "radius_m": self.config["aircraft_radius_m"],
                }
            )
            return context, result

        def consume(value: tuple[Publication, AircraftResult]) -> None:
            context, result = value
            if self.publish(context, {"kind": "aircraft", **result}):
                captured = {id(viewer) for _, viewer in context.audiences}
                # Viewers joining/changing revision during the request receive
                # the shared latest replay under their current envelope only.
                for key, viewer in list(self.viewers.items()):
                    if id(viewer) not in captured and viewer.demand.aircraft:
                        self.initial(key)

        self.register_producer(
            "aircraft",
            Producer(
                adapter.provider, "shared-area", self.config["aircraft_interval_s"], fetch, consume
            ),
        )

    def _register_fire(self) -> None:
        """An empty MAP_KEY means the feature is off: no adapter and no producer."""
        if "fire" in self.producers or not self.config["firms_map_key"]:
            return
        adapter = NasaFirmsProvider(
            self.session, self.cache, self.scheduler, self.config["firms_map_key"]
        )
        self.fire_adapter = adapter

        async def fetch() -> tuple[Publication, FireResult]:
            context = self.capture("fire")
            if context.area is None:
                raise ValueError("Missing collection anchor")
            result = await adapter.fetch(
                {
                    "latitude": context.area[0],
                    "longitude": context.area[1],
                    "radius_m": self.config["fire_radius_m"],
                }
            )
            return context, result

        def consume(value: tuple[Publication, FireResult]) -> None:
            context, result = value
            if self.publish(context, {"kind": "fire-hotspots", **result}):
                self.fire_snapshot = self.snapshots.get(self._snapshot_key("fire", None))
                captured = {id(viewer) for _, viewer in context.audiences}
                for key, viewer in list(self.viewers.items()):
                    if id(viewer) not in captured and viewer.demand.fire:
                        self.initial(key)
            self.fire_changed()

        self.register_producer(
            "fire",
            Producer(
                adapter.provider,
                "shared-fire-area",
                self.config["fire_interval_s"],
                fetch,
                consume,
                paced=False,
            ),
        )

    def _register_radar(self) -> None:
        from .providers.noaa_ksox import NoaaKsoxProvider
        from .providers.noaa_mrms import NoaaMrmsProvider
        from .providers.rainviewer import RainViewerProvider

        for adapter_type in (RainViewerProvider, NoaaMrmsProvider, NoaaKsoxProvider):
            if adapter_type.provider not in self.producers:
                self._install_radar(adapter_type(self.session, self.cache))

    def _install_radar(self, adapter: Any) -> None:
        async def fetch() -> tuple[Publication, dict[str, Any]]:
            context = self.capture(adapter.provider)
            result = await adapter.fetch()
            return context, result

        def consume(value: tuple[Publication, dict[str, Any]]) -> None:
            context, result = value
            # Metadata is source-wide, independent of viewport. Re-capture the
            # current audience explicitly for replay, retaining the original
            # area guard. publish() itself still rejects stale viewer objects.
            current = self.capture(adapter.provider)
            self.publish(replace(context, audiences=current.audiences), result)

        self.tiles.register(adapter.provider, adapter.tile_source())
        self.register_producer(
            adapter.provider,
            Producer(adapter.provider, "radar-metadata-v1", adapter.interval, fetch, consume),
        )

    def _register_wind(self) -> None:
        if "wind" in self.producers:
            return
        self.wind_adapter = DwdIconProvider(self.session, self.cache)

        async def unused() -> None:
            raise RuntimeError("Wind uses per-region paced orchestration")

        self.register_producer(
            "wind", Producer("dwd_icon_global", "wind", 3600, unused, lambda result: None)
        )

    def _wind_regions(self) -> dict[str, Region]:
        regions: dict[str, Region] = {}
        for key, viewer in self.viewers.items():
            if (
                key in self.leases
                and viewer.demand.wind
                and (region := region_for(viewer.viewport))
            ):
                if len(regions) < MAX_WIND_REGIONS or region.key in regions:
                    regions[region.key] = region
        return regions

    def _reconcile_wind(self, enabled: bool) -> None:
        regions = self._wind_regions() if enabled else {}
        for key, task in list(self.wind_tasks.items()):
            if key not in regions:
                task.cancel()
        for key in self.wind_states.keys() - regions.keys():
            del self.wind_states[key]
        allowed = {json.dumps(["wind", region.key], sort_keys=True) for region in regions.values()}
        for key in list(self.snapshots):
            if json.loads(key)[0] == "wind" and key not in allowed:
                self.snapshots.pop(key, None)
                self.snapshot_areas.pop(key, None)
        for key, region in regions.items():
            if key not in self.wind_tasks:
                task = asyncio.create_task(self._collect_wind(region))
                self.wind_tasks[key] = task
                task.add_done_callback(partial(self._wind_collected, key))

    def _wind_collected(self, key: str, task: asyncio.Task[None]) -> None:
        if self.wind_tasks.get(key) is task:
            del self.wind_tasks[key]
        if not task.cancelled():
            task.exception()
        if task.cancelled() and not self.closed:
            self.reconcile()

    def _wind_demanded(self) -> bool:
        self.reconcile()
        return not self.closed and self.anchor_state == "current" and bool(self._wind_regions())

    async def _collect_wind(self, region: Region) -> None:
        adapter = self.wind_adapter
        assert adapter is not None

        def demanded() -> bool:
            self.reconcile()
            return (
                not self.closed
                and self.anchor_state == "current"
                and region.key in self._wind_regions()
            )

        try:
            while demanded():
                viewport = next(
                    viewer.viewport
                    for viewer in self.viewers.values()
                    if viewer.demand.wind and region_for(viewer.viewport) == region
                )
                context = self.capture("wind", viewport)
                metadata = await adapter.describe(self.scheduler, self._wind_demanded)
                if not demanded():
                    return
                result = await adapter.grid(self.scheduler, metadata, region, demanded)
                # Explicit current-region replay handles a viewer joining or a
                # revision changing in flight, while preserving original area.
                current = self.capture("wind", context.viewport)
                if self.publish(replace(context, audiences=current.audiences), result):
                    self.wind_states[region.key] = ("current", time.time())
                self._broadcast_status()
                await self.sleep(adapter.interval)
        except ProviderBlocked:
            previous = self.wind_states.get(region.key, ("loading", None))[1]
            self.wind_states[region.key] = ("configuration_required", previous)
        except Exception:
            previous = self.wind_states.get(region.key, ("loading", None))[1]
            self.wind_states[region.key] = ("unavailable", previous)
        finally:
            if not self.closed:
                self._broadcast_status()

    def _broadcast_status(self) -> None:
        for key, viewer in list(self.viewers.items()):
            event = self.status_event(viewer)
            signature = json.dumps(event, sort_keys=True)
            if self.status_signatures.get(key) != signature:
                self.status_signatures[key] = signature
                viewer.send(event)
        for key in self.status_signatures.keys() - self.viewers.keys():
            del self.status_signatures[key]

    def register_producer(self, product: str, producer: Producer) -> None:
        """Install one adapter before collection."""
        if self.closed or product in self.producers:
            raise ValueError("Service closed or producer already registered")
        if producer.interval <= 0:
            raise ValueError("Producer interval must be positive")
        self.producers[product] = producer
        self.reconcile()

    def subscribe(self, lease_id: str, demand: Demand) -> None:
        if self.closed:
            raise RuntimeError("Service is closed")
        demand.products()
        if lease_id not in self.leases and len(self.leases) >= 128:
            raise ValueError("Viewer lease limit reached")
        self.leases[lease_id] = Lease(demand, self.clock() + LEASE_SECONDS)
        self.reconcile()

    def heartbeat(self, lease_id: str) -> bool:
        self.reconcile()
        lease = self.leases.get(lease_id)
        if lease is None:
            return False
        lease.expires = self.clock() + LEASE_SECONDS
        self.reconcile()
        return True

    def unsubscribe(self, lease_id: str) -> None:
        self.viewers.pop(lease_id, None)
        self.status_signatures.pop(lease_id, None)
        self.leases.pop(lease_id, None)
        self.reconcile()

    def reconcile(self) -> None:
        now = self.clock()
        for key, lease in list(self.leases.items()):
            if lease.expires <= now:
                if viewer := self.viewers.get(key):
                    viewer.end("aviadilo:lease_expired")
                self.viewers.pop(key, None)
                self.status_signatures.pop(key, None)
                self.leases.pop(key, None)
        self.tiles.reconcile()
        desired: set[str] = set()
        for lease in self.leases.values():
            desired.update(lease.demand.products())
        if self.config["background_collection"]:
            # Only aircraft has a saved shared provider/area. Weather remains
            # viewer-selected until there is a saved background-weather policy.
            desired.add("aircraft")
        if self.config["firms_map_key"]:
            # Fire sensors must stay current with no kiosk open; the whole poll
            # costs well under one per cent of the FIRMS allowance.
            desired.add("fire")
        try:
            resolve_anchor(self.hass, self.config["anchor"])
            self.anchor_state = "current"
        except ValueError:
            self.anchor_state = "invalid_anchor"
            desired.clear()
        if self.closed:
            desired.clear()
        if self.expiry_timer:
            self.expiry_timer.cancel()
            self.expiry_timer = None
        if self.leases and not self.closed:
            delay = min(lease.expires for lease in self.leases.values()) - now
            self.expiry_timer = self.hass.loop.call_later(delay, self.reconcile)
        for product in ("aircraft", "fire"):
            if product not in desired:
                key = self._snapshot_key(product, None)
                self.snapshots.pop(key, None)
                self.snapshot_areas.pop(key, None)
        if "fire" not in desired and self.fire_snapshot is not None:
            self.fire_snapshot = None
            self.fire_changed()
        if self.wind_adapter is not None:
            self._reconcile_wind("wind" in desired)
            desired.discard("wind")
        for product, task in list(self.tasks.items()):
            if product not in desired:
                task.cancel()
        for product in desired & self.producers.keys():
            if product not in self.tasks:
                task = asyncio.create_task(self._collect(product, self.producers[product]))
                self.tasks[product] = task
                task.add_done_callback(partial(self._collected, product))

    def _collected(self, product: str, task: asyncio.Task[None]) -> None:
        if self.tasks.get(product) is task:
            del self.tasks[product]
        if not task.cancelled():
            task.exception()
        # A demand may have resumed while cancellation was being awaited.
        if task.cancelled() and not self.closed:
            self.reconcile()

    def _note_state(self, product: str, state: str) -> None:
        changed = self.product_states.get(product) != state
        self.product_states[product] = state
        if product == "fire" and changed:
            self.fire_changed()

    async def _collect(self, product: str, producer: Producer) -> None:
        async def demanded_fetch() -> Any:
            self.reconcile()
            active = any(product in lease.demand.products() for lease in self.leases.values())
            background = (self.config["background_collection"] and product == "aircraft") or (
                product == "fire" and bool(self.config["firms_map_key"])
            )
            if self.closed or self.anchor_state != "current" or not (active or background):
                raise asyncio.CancelledError
            return await producer.fetch()

        try:
            while not self.closed:
                # Hiding the last card cancels its collector, not the metadata
                # cadence. A rapid reopen replays the snapshot and waits for the
                # next normal poll, even when upstream says no-cache.
                if product in self.radar_due and self.radar_due[product] > self.clock():
                    await self.sleep(self.radar_due[product] - self.clock())
                result = (
                    await self.scheduler.request(producer.provider, producer.key, demanded_fetch)
                    if producer.paced
                    else await demanded_fetch()
                )
                producer.consume(result)
                if product in ("rainviewer", "noaa_mrms", "noaa_ksox"):
                    self.radar_due[product] = self.clock() + producer.interval
                self._note_state(product, "current")
                self._broadcast_status()
                await self.sleep(producer.interval)
        except ProviderBlocked:
            self._note_state(product, "configuration_required")
        except Exception:
            # No exception details: adapter errors can include private URLs/data.
            self._note_state(product, "unavailable")
        finally:
            if not self.closed:
                self._broadcast_status()

    async def _monitor(self) -> None:
        while not self.closed:
            await self.sleep(HEARTBEAT_SECONDS)
            self.reconcile()
            self._broadcast_status()

    async def lookup(
        self, request: AssetRequest, referer: str | None = None
    ) -> AssetPayload | None:
        if request.kind != "basemap":
            return None
        if self.closed or self.clearing:
            raise AssetFailure("unavailable")
        if request.generation != self.generation.value:
            raise AssetFailure("stale_generation", self.generation.value)
        epoch = self.asset_epoch
        result = await self.osm.lookup(request, referer)
        if self.closed or self.clearing or epoch != self.asset_epoch:
            raise AssetFailure("unavailable")
        return result

    async def fetch(self, request: AssetRequest, user: User, referer: str | None) -> AssetPayload:
        if self.closed or self.clearing:
            raise AssetFailure("unavailable")
        if request.generation != self.generation.value:
            raise AssetFailure("stale_generation", self.generation.value)
        epoch = self.asset_epoch
        task = asyncio.current_task()
        assert task is not None
        self.asset_tasks.add(task)
        try:
            async with asyncio.timeout(ASSET_TIMEOUT_SECONDS):
                if request.kind == "basemap":
                    result = await self.osm.fetch(request, referer)
                else:
                    authorize_photo(self.hass, user, request)
                    assert request.entity_id is not None and request.picture_key is not None
                    state = self.hass.states.get(request.entity_id)
                    assert state is not None
                    picture = state.attributes["entity_picture"]
                    origins = set()
                    for value in (
                        self.hass.config.internal_url,
                        self.hass.config.external_url,
                        referer,
                    ):
                        if value:
                            origins.add(str(URL(value).origin()))
                    result = await self.photos.fetch(
                        user.id,
                        request.entity_id,
                        request.picture_key,
                        picture,
                        origins,
                        lambda: authorize_photo(self.hass, user, request),
                    )
                if self.closed or self.clearing or epoch != self.asset_epoch:
                    raise AssetFailure("unavailable")
                authorize_photo(self.hass, user, request)
                return result
        except QueueFull:
            raise AssetFailure("busy") from None
        except (InvalidAsset, ProviderError, ProviderBlocked, TimeoutError, OSError):
            raise AssetFailure("upstream_error") from None
        finally:
            self.asset_tasks.discard(task)

    async def _stop_assets(self) -> None:
        self.asset_epoch += 1
        await self.osm.clear()
        tasks = list(self.asset_tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def clear_cache(self) -> None:
        async with self.lifecycle_lock:
            if self.closed or (self.hass.data.get("aviadilo") not in (None, self)):
                raise RuntimeError("Service is no longer current")
            self.clearing = True
            try:
                await self._stop_assets()
                await self.photos.clear()
                await self.cache.clear()
                if self.entry_id is not None:
                    self.generation.advance(self.hass, self.entry_id)
                else:
                    # Directly constructed test/services have no published entry.
                    self.generation.rotate()
            finally:
                self.clearing = False

    async def close(self) -> None:
        async with self.lifecycle_lock:
            await self._close()

    async def _close(self) -> None:
        if self.closed:
            return
        self.closed = True
        await self._stop_assets()
        await self.osm.close()
        await self.photos.close()
        for viewer in list(self.viewers.values()):
            viewer.end("aviadilo:closed")
        self.viewers.clear()
        self.status_signatures.clear()
        await self.tiles.close()
        self.snapshots.clear()
        self.snapshot_areas.clear()
        self.fire_snapshot = None
        if self.expiry_timer:
            self.expiry_timer.cancel()
            self.expiry_timer = None
        self.leases.clear()
        tasks = [*self.tasks.values(), *self.wind_tasks.values()]
        if self.monitor:
            tasks.append(self.monitor)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await self.scheduler.close()
        await self.cache.close()
        self.tasks.clear()
        self.wind_tasks.clear()
        self.wind_states.clear()
        # session is HA-owned and must remain open.

    def _fire_diagnostics(self) -> dict[str, Any]:
        """Counts and ages only: never coordinates, source names or the MAP_KEY."""
        adapter = self.fire_adapter
        counters = adapter.counters if adapter else {}
        fetched = adapter.fetched_at if adapter else None
        return {
            "records": len(self.fire_snapshot["records"]) if self.fire_snapshot else 0,
            "dropped_rows": counters.get("dropped_rows", 0),
            "sources_ok": counters.get("sources_ok", 0),
            "sources_failed": counters.get("sources_failed", 0),
            "last_fetch_age_s": max(0.0, time.time() - fetched) if fetched else None,
        }

    def diagnostics(self) -> dict[str, Any]:
        return {
            "viewers": len(self.leases),
            "active_products": len(self.tasks) + bool(self.wind_tasks),
            "anchor_state": self.anchor_state,
            "scheduler": self.scheduler.diagnostics(),
            "cache": self.cache.diagnostics(),
            "fire": self._fire_diagnostics(),
            "assets": {
                "generation": self.generation.value,
                "active": len(self.asset_tasks),
                "basemap": dict(self.osm.counters),
                "photos": self.photos.diagnostics(),
            },
        }
