import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from zigpi.__main__ import main


class CliTests(unittest.TestCase):
    def test_a_bad_config_exits_with_status_2_and_explains_why(self):
        stderr = io.StringIO()
        with tempfile.TemporaryDirectory() as directory, contextlib.redirect_stderr(stderr):
            status = main(["--config", str(Path(directory) / "missing.toml"), "bridge"])
        self.assertEqual(status, 2)
        self.assertIn("missing.toml not found", stderr.getvalue())

    def test_discover_prints_a_header_and_one_row_per_device(self):
        example = Path(__file__).resolve().parents[1] / "config.example.toml"
        stdout = io.StringIO()
        rows = mock.AsyncMock(return_value=["10.0.0.5\tDesk lamp\tL530\tAA:BB:CC:DD:EE:FF"])
        with (
            mock.patch.dict(os.environ, {"TAPO_USERNAME": "u", "TAPO_PASSWORD": "p"}),
            mock.patch("zigpi.__main__.discover", new=rows),
            contextlib.redirect_stdout(stdout),
        ):
            status = main(["--config", str(example), "discover", "10.0.0.5"])
        self.assertEqual(status, 0)
        self.assertEqual(
            stdout.getvalue(), "ADDRESS\tALIAS\tMODEL\tMAC\n10.0.0.5\tDesk lamp\tL530\tAA:BB:CC:DD:EE:FF\n"
        )
        self.assertEqual(rows.await_args.args[1], ["10.0.0.5"])


if __name__ == "__main__":
    unittest.main()
