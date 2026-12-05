"""Dimmer logic: turning zigbee2mqtt button events into the state a group of bulbs should show.

Pure functions with no I/O, so the rules can be read and tested in one place.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from enum import Enum

MAX_LEVEL = 100
# zigbee2mqtt reports brightness steps on Zigbee's 0-254 scale.
ZIGBEE_MAX_LEVEL = 254
# Step used when an event leaves out action_step_size: about 10%.
FALLBACK_STEP_SIZE = 26


class Button(Enum):
    """A dimmer button action, as named in zigbee2mqtt's `action` field before the group suffix."""

    ON = "on"
    OFF = "off"
    UP = "brightness_step_up"
    DOWN = "brightness_step_down"


@dataclass(frozen=True)
class State:
    """On/off and brightness (1-100%) of a bulb, or of what a group's bulbs should show."""

    on: bool
    level: int


@dataclass(frozen=True)
class Press:
    group: str
    button: Button
    step: int  # brightness change in percent, for UP and DOWN


def parse_press(payload: bytes) -> Press | None:
    """Parse a zigbee2mqtt dimmer message, or return None if it is not a button press.

    A press looks like {"action": "brightness_step_up_left", "action_step_size": 26}:
    the button, then an underscore and the group name.
    """
    try:
        event = json.loads(payload)
    except ValueError:
        return None
    if not isinstance(event, dict) or not isinstance(action := event.get("action"), str):
        return None
    name, _, group = action.rpartition("_")
    try:
        button = Button(name)
    except ValueError:
        return None
    size = event.get("action_step_size", FALLBACK_STEP_SIZE)
    if not isinstance(size, int) or isinstance(size, bool) or size < 0:
        return None
    step = max(1, round(size * MAX_LEVEL / ZIGBEE_MAX_LEVEL))
    return Press(group=group, button=button, step=step)


def apply_press(state: State, button: Button, step: int, min_level: int) -> State:
    """Return the state a group should show after one button press.

    The dimmer tracks its own on/off state and cannot be switched remotely, so only
    its off button turns the bulbs off. Dimming down stops at `min_level` rather
    than reaching off, which would leave the dimmer thinking the bulbs were still on.
    """
    match button:
        case Button.ON:
            return replace(state, on=True)
        case Button.OFF:
            return replace(state, on=False)
        case Button.UP:
            start = state.level if state.on else 0
            return State(on=True, level=min(MAX_LEVEL, start + step))
        case Button.DOWN:
            if not state.on:
                return state
            return replace(state, level=max(min_level, state.level - step))
