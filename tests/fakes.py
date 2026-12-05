"""Test doubles shared by the test modules."""

import asyncio

from zigpi.dimmer import State


class FakeBulb:
    """A `group.Bulb` that records what it was asked to show.

    Set `gate` to an unset asyncio.Event to hold `read` and `show` until it is set.
    """

    def __init__(self, reading: State | None = None):
        self.reading = reading
        self.shown: list[State] = []
        self.closed = False
        self.gate: asyncio.Event | None = None
        self.busy = asyncio.Event()

    async def read(self) -> State | None:
        await self._wait()
        return self.reading

    async def show(self, state: State) -> None:
        await self._wait()
        self.shown.append(state)

    async def close(self) -> None:
        self.closed = True

    async def _wait(self) -> None:
        self.busy.set()
        if self.gate is not None:
            await self.gate.wait()


async def until(condition) -> None:
    """Wait for `condition()` to become true, failing the test if it takes over a second."""
    async with asyncio.timeout(1):
        while not condition():
            await asyncio.sleep(0.001)
