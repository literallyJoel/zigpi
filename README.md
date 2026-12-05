# zigpi

zigpi lets a Zigbee dimmer switch control groups of Tapo smart bulbs. It runs as a small service next to [zigbee2mqtt](https://www.zigbee2mqtt.io/), and talks to the bulbs directly over your local network. After the bulbs are set up in the Tapo app, nothing goes through the cloud.

Tapo bulbs use Wi-Fi rather than Zigbee, so they can't be paired to a Zigbee dimmer. zigpi connects the two. Each side of a multi-group dimmer controls its own group of bulbs: on, off, and brightness up and down.

## How it works

```
┌────────┐ Zigbee ┌─────────────┐ MQTT ┌─────────────┐ MQTT ┌───────┐  LAN  ┌────────────┐
│ dimmer │───────▶│ zigbee2mqtt │─────▶│ MQTT broker │─────▶│ zigpi │──────▶│ Tapo bulbs │
└────────┘        └─────────────┘      └─────────────┘      └───────┘       └────────────┘
```

1. **The dimmer** sends a Zigbee message to a coordinator (a USB Zigbee adapter) for each button press or turn.
2. **zigbee2mqtt** turns each message into JSON. It publishes the JSON to the MQTT topic `<base_topic>/<dimmer friendly name>`, for example:

   ```json
   {"action": "brightness_step_up_left", "action_step_size": 26}
   ```

3. **The MQTT broker** (for example Mosquitto) passes the message to every subscriber.
4. **zigpi** subscribes to the dimmer's topic. It reads the button (`brightness_step_up`) and the group (`left`) from `action`. Then it works out what the group should show and sends that to every bulb in the group.
5. **The Tapo bulbs** take commands over the local network through [python-kasa](https://github.com/python-kasa/python-kasa), using the Tapo account's credentials.

### Inside zigpi

zigpi is a single asyncio process with two dependencies: python-kasa for the bulbs and paho-mqtt for the broker. It is small enough to run on a Raspberry Pi Zero next to zigbee2mqtt.

- **Each group's state** says what the group's bulbs should show: on or off, and a brightness from 1 to 100%. A button press changes that state immediately. The rules for each press are pure functions in `zigpi/dimmer.py`.
- **One task per group** pushes the state to the group's bulbs, all at once. Presses that arrive while the bulbs are still updating are merged, so the bulbs jump to the latest state and never work through a backlog.
- **When the dimmer is idle** for `refresh_interval` seconds, the group re-reads its bulbs and adopts what they show. Changes made elsewhere, such as in the Tapo app or by voice assistants, become the starting point for the next press instead of being overwritten.
- **Each bulb** keeps one connection open, and only sends commands that change something. The first connection uses discovery to learn which protocol the bulb speaks. Reconnections reuse what discovery found, which makes them much faster. If a bulb can't be reached, zigpi logs a warning and tries again on the next press or re-read. The other bulbs carry on.

## Requirements

- Linux with systemd, for the bundled service files. zigpi itself runs anywhere Python does.
- Python 3.11 or newer.
- An MQTT broker, such as Mosquitto.
- zigbee2mqtt, with a Zigbee coordinator and the dimmer paired to it.
- A dimmer whose actions end in a group name, such as `on_left` or `brightness_step_down_right`. See [Matching dimmer buttons to groups](#matching-dimmer-buttons-to-groups).
- Tapo bulbs on the same network, and the Tapo account they are registered to.

## Install

```sh
git clone <this repository> zigpi
cd zigpi
python3 -m venv ~/.venvs/zigpi
~/.venvs/zigpi/bin/pip install .

# Creates ~/.config/zigpi/config.toml from the example, and installs the systemd units
deploy/install.sh --zigpi ~/.venvs/zigpi/bin/zigpi

$EDITOR ~/.config/zigpi/config.toml       # MQTT, Tapo account and dimmer name
~/.venvs/zigpi/bin/zigpi discover         # finds your bulbs' addresses, for [[groups]]
$EDITOR ~/.config/zigpi/config.toml       # add the groups

sudo systemctl enable --now zigbee2mqtt zigpi-bridge
journalctl -u zigpi-bridge -f             # watch it connect and handle presses
```

`install.sh` fills in the templates in `deploy/` for the current user, and installs two units:

| Unit | Runs |
| --- | --- |
| `zigpi-bridge.service` | `zigpi bridge`. It starts after the broker and zigbee2mqtt, and restarts if it exits. |
| `zigbee2mqtt.service` | zigbee2mqtt under Node. Skip it in the `enable` command if you already run zigbee2mqtt another way. |

Run `deploy/install.sh --help` to see its options. Use them when zigbee2mqtt, Node or the config file are not in the default places. The script never overwrites an existing config. Run it again whenever those paths change.

To set up zigbee2mqtt from scratch, follow [its installation guide](https://www.zigbee2mqtt.io/guide/installation/). Use [`zigbee2mqtt/configuration.example.yaml`](zigbee2mqtt/configuration.example.yaml) as a starting point for its `data/configuration.yaml`.

### Upgrading

```sh
git pull
~/.venvs/zigpi/bin/pip install .
sudo systemctl restart zigpi-bridge
```

## Configuration

zigpi reads one TOML file. It uses `--config` if given, then `$ZIGPI_CONFIG`, then `~/.config/zigpi/config.toml`. [`config.example.toml`](config.example.toml) describes every option:

| Section | Holds |
| --- | --- |
| `[mqtt]` | The broker address and optional login, zigbee2mqtt's `base_topic`, and the dimmer's friendly name. |
| `[tapo]` | The Tapo account, and how long to wait for a bulb to answer. |
| `[lighting]` | The colour temperature for turning on, the default and minimum brightness, and how long the dimmer must be idle before the bulbs are re-read. |
| `[[groups]]` | One entry per side of the dimmer: its name and its bulbs' addresses. |

zigpi checks the whole file at startup. Unknown keys, wrong types and out-of-range values stop it with a message that names the problem, so a typo can't be silently ignored.

The file holds your Tapo password, so keep it `chmod 600`. To keep the credentials out of the file, set `TAPO_USERNAME` and `TAPO_PASSWORD` in the service's environment instead, for example with `systemctl edit zigpi-bridge`. They take precedence over the file.

Give each bulb a fixed address, such as a DHCP reservation in your router, so the addresses in `[[groups]]` stay valid.

### Matching dimmer buttons to groups

zigbee2mqtt names each action after the button and the side of the dimmer, such as `on_left`, `off_left`, `brightness_step_up_left` and `brightness_step_down_left`. The part after the last underscore is the group, so all four of those control the `[[groups]]` entry named `left`. For the same reason, group names can't contain underscores.

To see what your dimmer sends, watch its topic while you press the buttons:

```sh
mosquitto_sub -v -t 'zigbee2mqtt/<dimmer friendly name>'
```

zigpi ignores messages for groups that aren't configured, and actions other than the four above.

## Commands

| Command | Does |
| --- | --- |
| `zigpi bridge` | Runs the bridge until stopped. This is what the service runs. |
| `zigpi discover` | Broadcasts on the local network, and lists each Tapo device's address, name, model and MAC address. |
| `zigpi discover HOST...` | Asks only the given addresses. This also works on networks that block broadcasts. |

To use a config file other than the default, put `--config PATH` before the command, as in `zigpi --config PATH discover`. If the config is invalid, zigpi exits with status 2.

## How it behaves

- **On and off** follow the dimmer's buttons. The dimmer keeps track of whether it is on, and zigbee2mqtt can't change that. So only the dimmer's off button turns the bulbs off. Dimming down stops at `min_brightness`, so the dimmer and the bulbs never disagree.
- **Dimming up from off** turns the bulbs on, starting from zero brightness.
- **Turning on from off** sets the brightness and the `warm_kelvin` colour temperature in one command, so there is no flash of the previous colour. The colour temperature is limited to what each bulb supports. Bulbs without colour temperature just turn on.
- **On startup**, each group adopts what its bulbs are showing. If any bulb in a group is on, the group takes that bulb's state. `default_brightness` applies only until the bulbs have been read.
- **Retained MQTT messages** are ignored, so a stale press is not replayed when zigpi connects.
- **Losing the MQTT connection** is logged, and zigpi reconnects and resubscribes on its own.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Nothing happens when you press the dimmer | Run `mosquitto_sub` (above) to see whether zigbee2mqtt publishes the presses. Check that `base_topic` and `dimmer` in the config match zigbee2mqtt, and that the group names match the end of each action. |
| `<address> unavailable: ...` in the log | Run `zigpi discover <address>`. The bulb may have a new address, or the Tapo credentials may be wrong. |
| `MQTT connection refused` | The broker's username or password in `[mqtt]` is wrong, or missing. |
| The service exits straight away | Run `journalctl -u zigpi-bridge`. Config errors name the problem. |

## Development

```sh
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m unittest discover -s tests
.venv/bin/ruff check . && .venv/bin/ruff format --check .
shellcheck deploy/install.sh
```

The tests use fakes for the bulbs, python-kasa devices and the MQTT client, so they need no hardware or broker. CI runs the same checks on every push and pull request, testing every supported Python version.

Each module has one job, and can be understood and tested on its own:

| Module | Job |
| --- | --- |
| `zigpi/dimmer.py` | Pure rules: parsing zigbee2mqtt events, and how each press changes a group's state. |
| `zigpi/group.py` | Keeping one group's bulbs in step with its state: merging presses and re-reading when idle. Defines the `Bulb` protocol. |
| `zigpi/tapo.py` | The only code that talks to bulbs: a python-kasa adapter that implements `Bulb`. |
| `zigpi/bridge.py` | Wiring: MQTT messages in, groups of Tapo bulbs out. |
| `zigpi/config.py` | Loading and validating the TOML config. |
| `zigpi/discover.py` | `zigpi discover`. |
| `zigpi/__main__.py` | The command line. |

To support another kind of bulb, write a class with the three async methods of `group.Bulb` (`read`, `show` and `close`). Then build groups from it in `bridge.make_groups`. Nothing else needs to change.

## Notes

- zigbee2mqtt is installed separately and is not part of this repository.
- zigbee2mqtt keeps your Zigbee network key in its `configuration.yaml` and coordinator backup. Back those up privately. If the key is lost, every device has to be paired again.

## Licence

[MIT](LICENSE)
