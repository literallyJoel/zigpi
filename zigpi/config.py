"""Load and validate zigpi's TOML configuration (see config.example.toml)."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

DEFAULT_PATH = Path.home() / ".config" / "zigpi" / "config.toml"

_REQUIRED = object()
_TYPE_NAMES = {str: "a string", int: "an integer", float: "a number", list: "a list", dict: "a table"}


class ConfigError(ValueError):
    """The configuration file is missing, unreadable, or has an invalid value."""


@dataclass(frozen=True)
class MqttConfig:
    host: str
    port: int
    username: str | None
    password: str | None
    topic: str


@dataclass(frozen=True)
class TapoConfig:
    username: str
    password: str
    timeout: int


@dataclass(frozen=True)
class LightingConfig:
    warm_kelvin: int
    default_brightness: int
    min_brightness: int
    refresh_interval: float


@dataclass(frozen=True)
class GroupConfig:
    name: str
    bulbs: tuple[str, ...]


@dataclass(frozen=True)
class Config:
    mqtt: MqttConfig
    tapo: TapoConfig
    lighting: LightingConfig
    groups: tuple[GroupConfig, ...]


class _Table:
    """A TOML table read key by key with type checks. `finish` rejects keys that were never read."""

    def __init__(self, data: object, where: str):
        if not isinstance(data, dict):
            raise ConfigError(f"{where} must be a table")
        self._data = data
        self._where = where
        self._read: set[str] = set()

    def get(self, key: str, kind: type, default: object = _REQUIRED):
        self._read.add(key)
        if key not in self._data:
            if default is _REQUIRED:
                raise ConfigError(f"{self._where} is missing '{key}'")
            return default
        value = self._data[key]
        if kind is float and isinstance(value, int) and not isinstance(value, bool):
            value = float(value)
        if not isinstance(value, kind) or isinstance(value, bool):
            raise ConfigError(f"{self._where} '{key}' must be {_TYPE_NAMES[kind]}, got {value!r}")
        return value

    def table(self, key: str) -> _Table:
        return _Table(self.get(key, dict, {}), f"[{key}]")

    def finish(self) -> None:
        unknown = sorted(set(self._data) - self._read)
        if unknown:
            raise ConfigError(f"{self._where} has unknown keys: {', '.join(unknown)}")


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise ConfigError(message)


def load(path: str | Path | None = None) -> Config:
    """Load the config from `path`, else $ZIGPI_CONFIG, else ~/.config/zigpi/config.toml.

    TAPO_USERNAME and TAPO_PASSWORD in the environment take precedence over [tapo].
    """
    path = Path(path or os.environ.get("ZIGPI_CONFIG") or DEFAULT_PATH).expanduser()
    try:
        with path.open("rb") as handle:
            root = _Table(tomllib.load(handle), str(path))
    except FileNotFoundError:
        raise ConfigError(f"{path} not found: copy config.example.toml there, or set ZIGPI_CONFIG") from None
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path} is not valid TOML: {exc}") from None

    config = Config(
        mqtt=_mqtt(root.table("mqtt")),
        tapo=_tapo(root.table("tapo")),
        lighting=_lighting(root.table("lighting")),
        groups=_groups(root.get("groups", list, [])),
    )
    root.finish()
    return config


def _mqtt(table: _Table) -> MqttConfig:
    base_topic = table.get("base_topic", str, "zigbee2mqtt").strip("/")
    dimmer = table.get("dimmer", str)
    _require(bool(dimmer), "[mqtt] 'dimmer' must be the dimmer's zigbee2mqtt friendly name or IEEE address")
    port = table.get("port", int, 1883)
    _require(0 < port < 65536, f"[mqtt] 'port' must be between 1 and 65535, got {port}")
    mqtt = MqttConfig(
        host=table.get("host", str, "127.0.0.1"),
        port=port,
        username=table.get("username", str, "") or None,
        password=table.get("password", str, "") or None,
        topic=f"{base_topic}/{dimmer}",
    )
    table.finish()
    return mqtt


def _tapo(table: _Table) -> TapoConfig:
    username = table.get("username", str, "")
    password = table.get("password", str, "")
    tapo = TapoConfig(
        username=os.environ.get("TAPO_USERNAME") or username,
        password=os.environ.get("TAPO_PASSWORD") or password,
        timeout=table.get("timeout", int, 8),
    )
    table.finish()
    _require(
        bool(tapo.username and tapo.password),
        "Tapo username and password are required: set them in [tapo] or in TAPO_USERNAME and TAPO_PASSWORD",
    )
    _require(tapo.timeout > 0, f"[tapo] 'timeout' must be positive, got {tapo.timeout}")
    return tapo


def _lighting(table: _Table) -> LightingConfig:
    lighting = LightingConfig(
        warm_kelvin=table.get("warm_kelvin", int, 2700),
        default_brightness=table.get("default_brightness", int, 10),
        min_brightness=table.get("min_brightness", int, 1),
        refresh_interval=table.get("refresh_interval", float, 30.0),
    )
    table.finish()
    _require(1000 <= lighting.warm_kelvin <= 10000, "[lighting] 'warm_kelvin' must be between 1000 and 10000")
    _require(
        1 <= lighting.min_brightness <= lighting.default_brightness <= 100,
        "[lighting] brightness must satisfy 1 <= min_brightness <= default_brightness <= 100",
    )
    _require(lighting.refresh_interval > 0, "[lighting] 'refresh_interval' must be positive")
    return lighting


def _groups(entries: list) -> tuple[GroupConfig, ...]:
    _require(bool(entries), "define at least one [[groups]] entry")
    groups: list[GroupConfig] = []
    for number, entry in enumerate(entries, start=1):
        table = _Table(entry, f"[[groups]] #{number}")
        name = table.get("name", str)
        bulbs = table.get("bulbs", list)
        table.finish()
        # Group names end each dimmer action ("on_left"), and are split off at the last underscore.
        _require(bool(name) and "_" not in name, f"[[groups]] #{number}: 'name' must be non-empty with no underscores")
        _require(all(group.name != name for group in groups), f"[[groups]] #{number}: duplicate name {name!r}")
        _require(
            bool(bulbs) and all(isinstance(host, str) and host for host in bulbs),
            f"[[groups]] #{number}: 'bulbs' must be a non-empty list of addresses",
        )
        groups.append(GroupConfig(name=name, bulbs=tuple(bulbs)))
    return tuple(groups)
