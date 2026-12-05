import unittest
from unittest import mock

from kasa import ColorTempRange, Credentials, KasaException, LightState, Module

from zigpi.dimmer import State
from zigpi.tapo import TapoBulb

CREDENTIALS = Credentials("user@example.com", "secret")


def fake_device(*, on: bool = False, brightness: int = 50, temperature_range: tuple[int, int] | None = (2500, 6500)):
    light = mock.Mock(brightness=brightness, set_state=mock.AsyncMock(), set_brightness=mock.AsyncMock())
    modules = {Module.Light: light}
    if temperature_range:
        modules[Module.ColorTemperature] = mock.Mock(valid_temperature_range=ColorTempRange(*temperature_range))
    return mock.Mock(
        host="10.0.0.1",
        is_on=on,
        modules=modules,
        config=mock.sentinel.discovered_config,
        update=mock.AsyncMock(),
        turn_off=mock.AsyncMock(),
        disconnect=mock.AsyncMock(),
    )


class TapoBulbTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.device = fake_device()
        discover = mock.patch("zigpi.tapo.Discover.discover_single", new=mock.AsyncMock(return_value=self.device))
        connect = mock.patch("zigpi.tapo.Device.connect", new=mock.AsyncMock())
        self.discover_single = discover.start()
        self.connect = connect.start()
        self.addCleanup(mock.patch.stopall)
        self.bulb = TapoBulb("10.0.0.1", CREDENTIALS, warm_kelvin=2700, timeout=8)

    @property
    def light(self):
        return self.device.modules[Module.Light]

    async def test_first_connection_discovers_the_bulb_with_credentials(self):
        await self.bulb.read()
        self.discover_single.assert_awaited_once_with(
            "10.0.0.1", credentials=CREDENTIALS, discovery_timeout=8, timeout=8
        )

    async def test_read_reports_power_and_brightness(self):
        self.device.is_on = True
        self.light.brightness = 35
        self.assertEqual(await self.bulb.read(), State(True, 35))

    async def test_read_reports_zero_brightness_as_one_percent(self):
        self.light.brightness = 0
        self.assertEqual((await self.bulb.read()).level, 1)

    async def test_read_refreshes_an_open_connection(self):
        await self.bulb.read()
        await self.bulb.read()
        self.assertEqual(self.device.update.await_count, 2)
        self.discover_single.assert_awaited_once()

    async def test_unsupported_device_reads_as_unreachable(self):
        self.discover_single.return_value = None
        with self.assertLogs("zigpi.tapo", "WARNING") as logs:
            self.assertIsNone(await self.bulb.read())
        self.assertIn("not a supported device", logs.output[0])

    async def test_failure_drops_the_connection_and_reconnects_with_the_discovered_config(self):
        await self.bulb.read()
        self.device.update.side_effect = KasaException("timed out")
        with self.assertLogs("zigpi.tapo", "WARNING"):
            self.assertIsNone(await self.bulb.read())
        self.device.disconnect.assert_awaited_once()

        self.connect.return_value = fake_device(on=True, brightness=60)
        self.assertEqual(await self.bulb.read(), State(True, 60))
        self.connect.assert_awaited_once_with(config=mock.sentinel.discovered_config)
        self.discover_single.assert_awaited_once()

    async def test_turning_on_sets_brightness_and_warm_white_together(self):
        await self.bulb.show(State(True, 40))
        self.light.set_state.assert_awaited_once_with(LightState(light_on=True, brightness=40, color_temp=2700))

    async def test_warm_white_is_limited_to_what_the_bulb_supports(self):
        self.device = fake_device(temperature_range=(3000, 6500))
        self.discover_single.return_value = self.device
        await self.bulb.show(State(True, 40))
        self.light.set_state.assert_awaited_once_with(LightState(light_on=True, brightness=40, color_temp=3000))

    async def test_bulbs_without_colour_temperature_only_get_brightness(self):
        self.device = fake_device(temperature_range=None)
        self.discover_single.return_value = self.device
        await self.bulb.show(State(True, 40))
        self.light.set_state.assert_awaited_once_with(LightState(light_on=True, brightness=40, color_temp=None))

    async def test_changing_level_while_on_only_sets_brightness(self):
        await self.bulb.show(State(True, 40))
        await self.bulb.show(State(True, 60))
        self.light.set_brightness.assert_awaited_once_with(60)
        self.light.set_state.assert_awaited_once()

    async def test_nothing_is_sent_when_the_bulb_already_shows_the_state(self):
        self.device.is_on = True
        self.light.brightness = 40
        await self.bulb.read()
        await self.bulb.show(State(True, 40))
        self.light.set_state.assert_not_awaited()
        self.light.set_brightness.assert_not_awaited()

    async def test_level_does_not_matter_while_off(self):
        await self.bulb.show(State(False, 40))
        await self.bulb.show(State(False, 60))
        self.device.turn_off.assert_awaited_once()

    async def test_after_a_failed_command_the_next_one_sends_the_full_state(self):
        await self.bulb.show(State(True, 40))
        self.light.set_brightness.side_effect = OSError("network unreachable")
        with self.assertLogs("zigpi.tapo", "WARNING"):
            await self.bulb.show(State(True, 60))
        self.connect.return_value = self.device
        await self.bulb.show(State(True, 60))
        self.light.set_state.assert_awaited_with(LightState(light_on=True, brightness=60, color_temp=2700))

    async def test_close_disconnects(self):
        await self.bulb.read()
        await self.bulb.close()
        self.device.disconnect.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
