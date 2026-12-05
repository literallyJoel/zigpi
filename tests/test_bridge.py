import asyncio
import json
import unittest
from unittest import mock

from fakes import FakeBulb, until
from zigpi.bridge import run
from zigpi.config import Config, GroupConfig, LightingConfig, MqttConfig, TapoConfig
from zigpi.dimmer import State

CONFIG = Config(
    mqtt=MqttConfig(host="broker", port=1884, username="zigpi", password="pw", topic="zigbee2mqtt/hall"),
    tapo=TapoConfig(username="user@example.com", password="secret", timeout=8),
    lighting=LightingConfig(warm_kelvin=2700, default_brightness=10, min_brightness=1, refresh_interval=60),
    groups=(GroupConfig("left", ("10.0.0.1",)), GroupConfig("right", ("10.0.0.2",))),
)


class BridgeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.bulbs: dict[str, FakeBulb] = {}

        def make_bulb(host, credentials, **kwargs):
            self.bulbs[host] = FakeBulb(State(False, 10))
            return self.bulbs[host]

        self.client = mock.Mock()
        client_class = mock.patch("zigpi.bridge.mqtt.Client", return_value=self.client)
        bulb_class = mock.patch("zigpi.bridge.TapoBulb", side_effect=make_bulb)
        client_class.start()
        bulb_class.start()
        self.addCleanup(mock.patch.stopall)

        self.task = asyncio.create_task(run(CONFIG))
        await until(lambda: self.client.loop_start.called and len(self.bulbs) == 2)
        await until(lambda: all(bulb.busy.is_set() for bulb in self.bulbs.values()))

    async def asyncTearDown(self):
        self.task.cancel()
        await asyncio.gather(self.task, return_exceptions=True)

    def send(self, retain: bool = False, **event) -> None:
        message = mock.Mock(payload=json.dumps(event).encode(), retain=retain)
        self.client.on_message(self.client, None, message)

    async def test_connects_to_the_configured_broker(self):
        self.client.username_pw_set.assert_called_once_with("zigpi", "pw")
        self.client.connect_async.assert_called_once_with("broker", 1884)

    async def test_subscribes_to_the_dimmer_on_every_successful_connect(self):
        for _ in range(2):
            self.client.on_connect(self.client, None, None, mock.Mock(is_failure=False), None)
        self.assertEqual(self.client.subscribe.call_args_list, [mock.call("zigbee2mqtt/hall")] * 2)

    async def test_does_not_subscribe_when_the_broker_refuses_the_connection(self):
        with self.assertLogs("zigpi.bridge", "ERROR"):
            self.client.on_connect(self.client, None, None, mock.Mock(is_failure=True), None)
        self.client.subscribe.assert_not_called()

    async def test_a_press_reaches_only_its_own_group(self):
        self.send(action="brightness_step_up_right", action_step_size=51)
        await until(lambda: self.bulbs["10.0.0.2"].shown)
        self.assertEqual(self.bulbs["10.0.0.2"].shown, [State(True, 20)])
        self.assertEqual(self.bulbs["10.0.0.1"].shown, [])

    async def test_retained_and_unrelated_messages_are_ignored(self):
        self.send(retain=True, action="on_left")
        self.send(action="on_kitchen")
        self.send(linkquality=90)
        self.send(action="off_right")
        await until(lambda: self.bulbs["10.0.0.2"].shown)
        self.assertEqual(self.bulbs["10.0.0.1"].shown, [])

    async def test_stopping_disconnects_mqtt_and_closes_bulbs(self):
        self.task.cancel()
        await asyncio.gather(self.task, return_exceptions=True)
        self.client.disconnect.assert_called_once()
        self.client.loop_stop.assert_called_once()
        self.assertTrue(all(bulb.closed for bulb in self.bulbs.values()))


if __name__ == "__main__":
    unittest.main()
