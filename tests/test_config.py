import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from zigpi.config import ConfigError, load

EXAMPLE = Path(__file__).resolve().parents[1] / "config.example.toml"

MQTT = '[mqtt]\ndimmer = "hall"\n'
TAPO = '[tapo]\nusername = "user@example.com"\npassword = "secret"\n'
GROUP = '[[groups]]\nname = "left"\nbulbs = ["10.0.0.1"]\n'
MINIMAL = MQTT + TAPO + GROUP


class LoadTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "config.toml"
        environment = mock.patch.dict(os.environ, clear=True)
        environment.start()
        self.addCleanup(environment.stop)

    def load(self, text: str):
        self.path.write_text(text)
        return load(self.path)

    def test_minimal_config_gets_defaults(self):
        config = self.load(MINIMAL)
        self.assertEqual(
            (config.mqtt.host, config.mqtt.port, config.mqtt.username, config.mqtt.topic),
            ("127.0.0.1", 1883, None, "zigbee2mqtt/hall"),
        )
        self.assertEqual(config.tapo.timeout, 8)
        self.assertEqual(
            (config.lighting.warm_kelvin, config.lighting.default_brightness, config.lighting.min_brightness),
            (2700, 10, 1),
        )
        self.assertEqual([(group.name, group.bulbs) for group in config.groups], [("left", ("10.0.0.1",))])

    def test_topic_joins_base_topic_and_dimmer_without_doubled_slashes(self):
        config = self.load(MQTT + 'base_topic = "home/z2m/"\n' + TAPO + GROUP)
        self.assertEqual(config.mqtt.topic, "home/z2m/hall")

    def test_integer_is_accepted_where_a_number_is_expected(self):
        config = self.load(MINIMAL + "[lighting]\nrefresh_interval = 15\n")
        self.assertEqual(config.lighting.refresh_interval, 15.0)

    def test_tapo_credentials_from_the_environment_take_precedence(self):
        os.environ.update(TAPO_USERNAME="env@example.com", TAPO_PASSWORD="from-env")
        config = self.load(MINIMAL)
        self.assertEqual((config.tapo.username, config.tapo.password), ("env@example.com", "from-env"))

    def test_tapo_section_is_optional_when_the_environment_has_credentials(self):
        os.environ.update(TAPO_USERNAME="env@example.com", TAPO_PASSWORD="from-env")
        self.assertEqual(self.load(MQTT + GROUP).tapo.username, "env@example.com")

    def test_zigpi_config_selects_the_file_when_no_path_is_given(self):
        self.path.write_text(MINIMAL)
        os.environ["ZIGPI_CONFIG"] = str(self.path)
        self.assertEqual(load().mqtt.topic, "zigbee2mqtt/hall")

    def test_missing_file_says_how_to_create_one(self):
        with self.assertRaisesRegex(ConfigError, "not found: copy config.example.toml"):
            load(self.path)

    def test_invalid_values_are_rejected_with_a_useful_message(self):
        cases = {
            "invalid TOML": ("[mqtt", "not valid TOML"),
            "unknown section": (MINIMAL + "[mqqt]\nhost = 'x'\n", "unknown keys: mqqt"),
            "unknown [mqtt] key": (
                MQTT + "server = 'mqtt://x'\n" + TAPO + GROUP,
                r"\[mqtt\] has unknown keys: server",
            ),
            "unknown [tapo] key": (
                MQTT + TAPO + "discovery_timeout = 8\n" + GROUP,
                r"\[tapo\] has unknown keys: discovery_timeout",
            ),
            "unknown [lighting] key": (
                MINIMAL + "[lighting]\nquiet_before_refresh = 5\n",
                r"\[lighting\] has unknown keys: quiet_before_refresh",
            ),
            "unknown [[groups]] key": (
                MINIMAL.replace('name = "left"', 'name = "left"\nlights = []'),
                r"#1 has unknown keys: lights",
            ),
            "wrong type": (MQTT + "port = '1883'\n" + TAPO + GROUP, "'port' must be an integer"),
            "boolean for a number": (MQTT + "port = true\n" + TAPO + GROUP, "'port' must be an integer"),
            "port out of range": (MQTT + "port = 70000\n" + TAPO + GROUP, "between 1 and 65535"),
            "no dimmer": (TAPO + GROUP, r"\[mqtt\] is missing 'dimmer'"),
            "empty dimmer": ('[mqtt]\ndimmer = ""\n' + TAPO + GROUP, "friendly name"),
            "no credentials": (MQTT + GROUP, "Tapo username and password are required"),
            "zero timeout": (MQTT + TAPO + "timeout = 0\n" + GROUP, "'timeout' must be positive"),
            "colour temperature out of range": (MINIMAL + "[lighting]\nwarm_kelvin = 27\n", "warm_kelvin"),
            "default below min": (
                MINIMAL + "[lighting]\nmin_brightness = 20\ndefault_brightness = 10\n",
                "min_brightness <= default_brightness",
            ),
            "no groups": (MQTT + TAPO, r"at least one \[\[groups\]\]"),
            "underscore in group name": (MQTT + TAPO + GROUP.replace("left", "front_left"), "no underscores"),
            "duplicate group": (MINIMAL + GROUP, "duplicate name 'left'"),
            "group with no bulbs": (MQTT + TAPO + '[[groups]]\nname = "left"\nbulbs = []\n', "non-empty list"),
            "non-string bulb": (MQTT + TAPO + '[[groups]]\nname = "left"\nbulbs = [1]\n', "non-empty list"),
        }
        for description, (text, message) in cases.items():
            with self.subTest(description), self.assertRaisesRegex(ConfigError, message):
                self.load(text)

    def test_example_config_is_valid(self):
        os.environ.update(TAPO_USERNAME="user@example.com", TAPO_PASSWORD="secret")
        self.assertEqual([group.name for group in load(EXAMPLE).groups], ["left", "right"])


if __name__ == "__main__":
    unittest.main()
