import unittest
from unittest import mock

from kasa import KasaException

from zigpi.config import TapoConfig
from zigpi.discover import discover

TAPO = TapoConfig(username="user@example.com", password="secret", timeout=8)


def fake_device(host: str, *, update_error: Exception | None = None):
    return mock.Mock(
        host=host,
        alias="Desk lamp",
        model="L530",
        mac="AA:BB:CC:DD:EE:FF",
        update=mock.AsyncMock(side_effect=update_error),
        disconnect=mock.AsyncMock(),
    )


class DiscoverTests(unittest.IsolatedAsyncioTestCase):
    async def test_broadcast_lists_every_device_found_and_disconnects_them(self):
        device = fake_device("10.0.0.5")
        with mock.patch("zigpi.discover.Discover.discover", new=mock.AsyncMock(return_value={"10.0.0.5": device})):
            rows = await discover(TAPO)
        self.assertEqual(rows, ["10.0.0.5\tDesk lamp\tL530\tAA:BB:CC:DD:EE:FF"])
        device.disconnect.assert_awaited_once()

    async def test_given_hosts_are_asked_directly_and_failures_are_reported_per_host(self):
        devices = {
            "10.0.0.5": fake_device("10.0.0.5"),
            "10.0.0.7": fake_device("10.0.0.7", update_error=KasaException("bad login")),
        }

        async def discover_single(host, **kwargs):
            if host == "10.0.0.6":
                raise OSError("no route to host")
            if host == "10.0.0.8":
                return None
            return devices[host]

        with mock.patch("zigpi.discover.Discover.discover_single", new=discover_single):
            rows = await discover(TAPO, ["10.0.0.5", "10.0.0.6", "10.0.0.7", "10.0.0.8"])
        self.assertEqual(
            rows,
            [
                "10.0.0.5\tDesk lamp\tL530\tAA:BB:CC:DD:EE:FF",
                "10.0.0.6\tunreachable: no route to host",
                "10.0.0.7\tunreachable: bad login",
                "10.0.0.8\tnot a supported device",
            ],
        )
        devices["10.0.0.7"].disconnect.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
