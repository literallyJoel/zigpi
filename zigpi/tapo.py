"""Tapo bulbs, controlled directly over the LAN with python-kasa."""

from __future__ import annotations

import logging
from contextlib import suppress

from kasa import Credentials, Device, DeviceConfig, Discover, KasaException, LightState, Module

from .dimmer import State

LOG = logging.getLogger(__name__)


class TapoBulb:
    """A Tapo bulb at a fixed address. Implements `group.Bulb`.

    The first connection uses discovery to learn which protocol the bulb speaks;
    reconnections reuse that with `Device.connect`, as python-kasa recommends.
    The bulb remembers the state it last read or set, so `show` sends only the
    commands that change something. Any failure drops the connection, and the
    next call reconnects.
    """

    def __init__(self, host: str, credentials: Credentials, *, warm_kelvin: int, timeout: int):
        self.host = host
        self._credentials = credentials
        self._warm_kelvin = warm_kelvin
        self._timeout = timeout
        self._config: DeviceConfig | None = None
        self._device: Device | None = None
        self._known: State | None = None

    async def read(self) -> State | None:
        try:
            if self._device is None:
                device = await self._connect()
            else:
                device = self._device
                await device.update()
        except (KasaException, OSError) as exc:
            await self._drop(exc)
            return None
        self._known = State(on=device.is_on, level=max(1, device.modules[Module.Light].brightness))
        return self._known

    async def show(self, state: State) -> None:
        if self._known is not None and _looks_the_same(self._known, state):
            return
        try:
            device = await self._connect()
            light = device.modules[Module.Light]
            if not state.on:
                await device.turn_off()
            elif self._known is not None and self._known.on:
                await light.set_brightness(state.level)
            else:
                await light.set_state(LightState(light_on=True, brightness=state.level, color_temp=self._warm(device)))
        except (KasaException, OSError) as exc:
            await self._drop(exc)
            return
        self._known = state

    async def close(self) -> None:
        device, self._device = self._device, None
        if device is not None:
            await device.disconnect()

    async def _connect(self) -> Device:
        """Return the connected device, connecting first if needed. A new connection has fresh state."""
        if self._device is None:
            if self._config is None:
                device = await Discover.discover_single(
                    self.host,
                    credentials=self._credentials,
                    discovery_timeout=self._timeout,
                    timeout=self._timeout,
                )
                if device is None:
                    raise KasaException(f"{self.host} is not a supported device")
                self._device = device
                await device.update()
                self._config = device.config
            else:
                self._device = await Device.connect(config=self._config)
        return self._device

    async def _drop(self, exc: Exception) -> None:
        LOG.warning("%s unavailable: %s", self.host, exc)
        self._known = None
        with suppress(KasaException, OSError):
            await self.close()

    def _warm(self, device: Device) -> int | None:
        """warm_kelvin, limited to the bulb's range; None for bulbs without colour temperature."""
        if Module.ColorTemperature not in device.modules:
            return None
        low, high = device.modules[Module.ColorTemperature].valid_temperature_range
        return min(high, max(low, self._warm_kelvin))


def _looks_the_same(a: State, b: State) -> bool:
    """Whether a bulb showing `a` already shows `b`: brightness does not matter while off."""
    return a.on == b.on and (not a.on or a.level == b.level)
