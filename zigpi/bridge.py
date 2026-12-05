"""The bridge: dimmer presses arrive from zigbee2mqtt over MQTT and drive each group's bulbs."""

from __future__ import annotations

import asyncio
import logging

import paho.mqtt.client as mqtt
from kasa import Credentials

from .config import Config
from .dimmer import parse_press
from .group import Group
from .tapo import TapoBulb

LOG = logging.getLogger(__name__)


def make_groups(config: Config) -> dict[str, Group]:
    credentials = Credentials(config.tapo.username, config.tapo.password)
    lighting = config.lighting
    return {
        group.name: Group(
            group.name,
            [
                TapoBulb(host, credentials, warm_kelvin=lighting.warm_kelvin, timeout=config.tapo.timeout)
                for host in group.bulbs
            ],
            default_level=lighting.default_brightness,
            min_level=lighting.min_brightness,
            refresh_interval=lighting.refresh_interval,
        )
        for group in config.groups
    }


async def run(config: Config) -> None:
    """Run until cancelled. If a group fails, this raises, so the service manager can restart it."""
    groups = make_groups(config)
    loop = asyncio.get_running_loop()

    # paho calls these from its network thread, so they hand work to the event loop.
    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            LOG.error("MQTT connection refused: %s", reason_code)
            return
        # Subscribing on every connect restores the subscription after paho reconnects.
        client.subscribe(config.mqtt.topic)
        LOG.info("Listening on %s", config.mqtt.topic)

    def on_disconnect(client, userdata, flags, reason_code, properties):
        LOG.warning("MQTT disconnected (%s); reconnecting", reason_code)

    def on_message(client, userdata, message):
        if message.retain:
            return  # an old press replayed by the broker on subscribe
        press = parse_press(message.payload)
        group = groups.get(press.group) if press else None
        if group:
            loop.call_soon_threadsafe(group.press, press.button, press.step)

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message
    if config.mqtt.username:
        client.username_pw_set(config.mqtt.username, config.mqtt.password)
    client.connect_async(config.mqtt.host, config.mqtt.port)
    client.loop_start()
    try:
        async with asyncio.TaskGroup() as tasks:
            for group in groups.values():
                tasks.create_task(group.run())
    finally:
        client.on_disconnect = None  # shutting down is not worth a warning
        client.disconnect()
        client.loop_stop()
        await asyncio.gather(*(group.close() for group in groups.values()))
