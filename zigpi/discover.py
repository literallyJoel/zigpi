"""`zigpi discover`: list Tapo devices, to find the addresses to put in [[groups]]."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence

from kasa import Credentials, Device, Discover, KasaException

from .config import TapoConfig

BROADCAST_SECONDS = 10


async def discover(tapo: TapoConfig, hosts: Sequence[str] = ()) -> list[str]:
    """Describe Tapo devices as tab-separated "address, alias, model, MAC" rows.

    With no `hosts`, broadcasts to find every device on the local network;
    otherwise asks only those addresses, which also works where broadcasts are blocked.
    """
    credentials = Credentials(tapo.username, tapo.password)
    if hosts:
        rows = (_describe_host(host, credentials, tapo) for host in hosts)
    else:
        found = await Discover.discover(credentials=credentials, discovery_timeout=BROADCAST_SECONDS)
        rows = (_describe(device) for device in found.values())
    return list(await asyncio.gather(*rows))


async def _describe_host(host: str, credentials: Credentials, tapo: TapoConfig) -> str:
    try:
        device = await Discover.discover_single(
            host, credentials=credentials, discovery_timeout=tapo.timeout, timeout=tapo.timeout
        )
    except (KasaException, OSError) as exc:
        return f"{host}\tunreachable: {exc}"
    if device is None:
        return f"{host}\tnot a supported device"
    return await _describe(device)


async def _describe(device: Device) -> str:
    try:
        await device.update()
        return f"{device.host}\t{device.alias}\t{device.model}\t{device.mac}"
    except (KasaException, OSError) as exc:
        return f"{device.host}\tunreachable: {exc}"
    finally:
        await device.disconnect()
