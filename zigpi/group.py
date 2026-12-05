"""A group of bulbs that follows one side of the dimmer."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from typing import Protocol

from .dimmer import Button, State, apply_press

LOG = logging.getLogger(__name__)


class Bulb(Protocol):
    async def read(self) -> State | None:
        """Return the bulb's current state, or None if it cannot be reached."""

    async def show(self, state: State) -> None:
        """Make the bulb show `state`. Failures are logged, not raised; the next call retries."""

    async def close(self) -> None:
        """Release the bulb's connection."""


class Group:
    """Keeps a group's bulbs showing the state its dimmer side has asked for.

    `press` may be called at any time from the event loop. `run` pushes the latest
    state to the bulbs, so presses that arrive while bulbs are still being updated
    are merged rather than queued. When the dimmer has been idle for
    `refresh_interval` seconds, the group re-reads its bulbs, so changes made
    elsewhere (such as in the Tapo app) are not undone by the next press.
    """

    def __init__(
        self,
        name: str,
        bulbs: Sequence[Bulb],
        *,
        default_level: int,
        min_level: int,
        refresh_interval: float,
    ):
        self.name = name
        self.state = State(on=False, level=default_level)
        self._bulbs = bulbs
        self._min_level = min_level
        self._refresh_interval = refresh_interval
        self._pressed = asyncio.Event()

    def press(self, button: Button, step: int) -> None:
        self.state = apply_press(self.state, button, step, self._min_level)
        self._pressed.set()
        LOG.info("%s: %s -> %s", self.name, button.name.lower(), self.state)

    async def run(self) -> None:
        reached = await self.refresh()
        LOG.info("%s: %d/%d bulbs reachable, %s", self.name, reached, len(self._bulbs), self.state)
        while True:
            try:
                await asyncio.wait_for(self._pressed.wait(), self._refresh_interval)
            except TimeoutError:
                await self.refresh()
                continue
            self._pressed.clear()
            await asyncio.gather(*(bulb.show(self.state) for bulb in self._bulbs))

    async def refresh(self) -> int:
        """Adopt the bulbs' actual state, and return how many could be reached.

        If any bulb is on, the group takes that bulb's state. If none are on, the
        group is off and keeps its level for the next time it turns on. A press
        that has not been shown yet wins over what was read.
        """
        readings = await asyncio.gather(*(bulb.read() for bulb in self._bulbs))
        reached = [reading for reading in readings if reading is not None]
        if reached and not self._pressed.is_set():
            lit = next((reading for reading in reached if reading.on), None)
            self.state = lit or State(on=False, level=self.state.level)
        return len(reached)

    async def close(self) -> None:
        """Close every bulb, even if closing some of them fails."""
        await asyncio.gather(*(bulb.close() for bulb in self._bulbs), return_exceptions=True)
