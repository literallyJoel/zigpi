import asyncio
import unittest

from fakes import FakeBulb, until
from zigpi.dimmer import Button, State
from zigpi.group import Group


def make_group(*bulbs: FakeBulb, refresh_interval: float = 60) -> Group:
    return Group("left", bulbs, default_level=10, min_level=1, refresh_interval=refresh_interval)


class RefreshTests(unittest.IsolatedAsyncioTestCase):
    async def test_adopts_the_state_of_a_lit_bulb(self):
        group = make_group(FakeBulb(State(False, 80)), FakeBulb(State(True, 40)))
        self.assertEqual(await group.refresh(), 2)
        self.assertEqual(group.state, State(True, 40))

    async def test_all_bulbs_off_turns_the_group_off_but_keeps_its_level(self):
        group = make_group(FakeBulb(State(False, 80)))
        group.state = State(True, 60)
        await group.refresh()
        self.assertEqual(group.state, State(False, 60))

    async def test_unreachable_bulbs_leave_the_state_alone(self):
        group = make_group(FakeBulb(None), FakeBulb(None))
        group.state = State(True, 60)
        self.assertEqual(await group.refresh(), 0)
        self.assertEqual(group.state, State(True, 60))

    async def test_a_press_while_reading_wins_over_the_reading(self):
        bulb = FakeBulb(State(False, 80))
        bulb.gate = asyncio.Event()
        group = make_group(bulb)
        refresh = asyncio.create_task(group.refresh())
        await bulb.busy.wait()
        group.press(Button.ON, 10)
        bulb.gate.set()
        await refresh
        self.assertEqual(group.state, State(True, 10))


class RunTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tasks: list[asyncio.Task] = []

    async def asyncTearDown(self):
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)

    def start(self, group: Group) -> None:
        self.tasks.append(asyncio.create_task(group.run()))

    async def test_a_press_is_shown_on_every_bulb(self):
        bulbs = FakeBulb(State(False, 10)), FakeBulb(State(False, 10))
        group = make_group(*bulbs)
        self.start(group)
        await until(lambda: all(bulb.busy.is_set() for bulb in bulbs))
        group.press(Button.UP, 30)
        await until(lambda: all(bulb.shown for bulb in bulbs))
        self.assertEqual([bulb.shown for bulb in bulbs], [[State(True, 30)], [State(True, 30)]])

    async def test_presses_made_while_bulbs_are_busy_are_merged(self):
        bulb = FakeBulb(State(False, 10))
        group = make_group(bulb)
        self.start(group)
        await until(bulb.busy.is_set)
        bulb.gate = asyncio.Event()
        bulb.busy.clear()
        group.press(Button.UP, 10)
        await bulb.busy.wait()
        group.press(Button.UP, 10)
        group.press(Button.UP, 10)
        bulb.gate.set()
        await until(lambda: len(bulb.shown) == 2)
        self.assertEqual(bulb.shown, [State(True, 10), State(True, 30)])

    async def test_a_press_before_the_first_read_is_not_lost(self):
        bulb = FakeBulb(State(False, 10))
        group = make_group(bulb)
        group.press(Button.ON, 10)
        self.start(group)
        await until(lambda: bulb.shown)
        self.assertEqual(bulb.shown, [State(True, 10)])

    async def test_an_idle_group_picks_up_changes_made_elsewhere(self):
        bulb = FakeBulb(State(False, 10))
        group = make_group(bulb, refresh_interval=0.01)
        self.start(group)
        bulb.reading = State(True, 70)
        await until(lambda: group.state == State(True, 70))
        self.assertEqual(bulb.shown, [])

    async def test_close_closes_every_bulb_even_if_one_fails(self):
        failing, healthy = FakeBulb(), FakeBulb()

        async def fail():
            raise OSError("gone")

        failing.close = fail
        await make_group(failing, healthy).close()
        self.assertTrue(healthy.closed)


if __name__ == "__main__":
    unittest.main()
