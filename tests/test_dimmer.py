import json
import unittest

from zigpi.dimmer import Button, Press, State, apply_press, parse_press


def payload(**event) -> bytes:
    return json.dumps(event).encode()


class ParsePressTests(unittest.TestCase):
    def test_step_size_is_converted_from_zigbee_scale_to_percent(self):
        press = parse_press(payload(action="brightness_step_up_left", action_step_size=51))
        self.assertEqual(press, Press(group="left", button=Button.UP, step=20))

    def test_missing_step_size_falls_back_to_about_ten_percent(self):
        self.assertEqual(parse_press(payload(action="on_left")).step, 10)

    def test_small_steps_round_up_to_one_percent(self):
        self.assertEqual(parse_press(payload(action="brightness_step_down_left", action_step_size=1)).step, 1)

    def test_group_is_everything_after_the_last_underscore(self):
        press = parse_press(payload(action="brightness_step_down_front-room"))
        self.assertEqual((press.group, press.button), ("front-room", Button.DOWN))

    def test_non_press_messages_are_ignored(self):
        cases = {
            "not JSON": b"{",
            "JSON that is not an object": b"[1, 2]",
            "a state update with no action": payload(brightness=120, linkquality=80),
            "an empty action": payload(action=""),
            "a non-string action": payload(action=3),
            "an action with no group": payload(action="on"),
            "an unknown button": payload(action="hold_left"),
            "a non-numeric step": payload(action="brightness_step_up_left", action_step_size="big"),
            "a boolean step": payload(action="brightness_step_up_left", action_step_size=True),
            "a negative step": payload(action="brightness_step_up_left", action_step_size=-5),
        }
        for description, message in cases.items():
            with self.subTest(description):
                self.assertIsNone(parse_press(message))


class ApplyPressTests(unittest.TestCase):
    def test_on_keeps_the_previous_level(self):
        self.assertEqual(apply_press(State(False, 40), Button.ON, 10, min_level=1), State(True, 40))

    def test_off_keeps_the_level_for_next_time(self):
        self.assertEqual(apply_press(State(True, 40), Button.OFF, 10, min_level=1), State(False, 40))

    def test_up_while_off_turns_on_counting_from_zero(self):
        self.assertEqual(apply_press(State(False, 40), Button.UP, 10, min_level=1), State(True, 10))

    def test_up_stops_at_full_brightness(self):
        self.assertEqual(apply_press(State(True, 95), Button.UP, 10, min_level=1), State(True, 100))

    def test_down_stops_at_min_level_instead_of_turning_off(self):
        self.assertEqual(apply_press(State(True, 12), Button.DOWN, 10, min_level=5), State(True, 5))

    def test_down_while_off_changes_nothing(self):
        self.assertEqual(apply_press(State(False, 40), Button.DOWN, 10, min_level=1), State(False, 40))


if __name__ == "__main__":
    unittest.main()
