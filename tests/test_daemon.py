"""The real daemon and command line against a fake board."""

import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from fake_board import FakeBoard
from lcd_display import segments
from lcd_display.screen import Frame

ROOT = Path(__file__).parent.parent


class DaemonCase(unittest.TestCase):
    greet = "false"

    def setUp(self):
        self.board = FakeBoard()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.env = {**os.environ, "XDG_RUNTIME_DIR": temp.name, "XDG_CONFIG_HOME": temp.name,
                    "XDG_STATE_HOME": temp.name,
                    "PYTHONPATH": str(ROOT)}
        # Stand-ins for logind: a signal is a line written to a pipe.
        self.temp = Path(temp.name)
        os.mkfifo(self.temp / "signal")
        for name, script in (
            ("busctl", 'read line < "$XDG_RUNTIME_DIR/signal"; echo "$line"'),
            ("systemd-inhibit", 'touch "$XDG_RUNTIME_DIR/delay"; cat; rm "$XDG_RUNTIME_DIR/delay"'),
        ):
            tool = self.temp / name
            tool.write_text("#!/bin/sh\n" + script + "\n")
            tool.chmod(0o755)
        self.env["PATH"] = f"{temp.name}:{self.env['PATH']}"
        settings = Path(temp.name, "test.toml")
        settings.write_text(f'app = "system"\ngreet = {self.greet}\n[song]\nenable = false\n[resources]\nenable = false\n[claude]\nenable = false\n[volume]\nenable = false\n[auto]\norder = []\n')
        self.daemon = subprocess.Popen(
            [sys.executable, "-m", "lcd_display", "daemon",
             "--config", settings, "--port", self.board.path],
            env=self.env, stderr=subprocess.PIPE, text=True)
        self.addCleanup(self.daemon.stderr.close)
        self.addCleanup(self.daemon.wait)
        self.addCleanup(self.daemon.kill)
        self.until(lambda: "%" in self.board.text()[0])

    def until(self, condition, timeout=10):
        end = time.monotonic() + timeout
        while not condition():
            if time.monotonic() > end:
                self.fail(f"timed out; LCD shows {self.board.text()}")
            time.sleep(0.02)

    def cli(self, *args, ok=True):
        result = subprocess.run([sys.executable, "-m", "lcd_display", *args],
                                env=self.env, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        return result.stdout + result.stderr


class GreetingTest(DaemonCase):
    greet = "true"

    def shown(self, col, word):
        frame = Frame()
        segments.write(frame, col, word)
        return frame.cells in self.board.history

    def test_hello_and_goodbye(self):
        for length in range(1, 6):
            self.assertTrue(self.shown(0, "HELLO"[:length]))
        self.assertFalse(self.shown(2, "GOOD"))
        self.daemon.send_signal(signal.SIGTERM)
        self.assertEqual(self.daemon.wait(6), 0)
        self.assertTrue(self.shown(2, "GOOD") and self.shown(3, "BYE"))
        self.assertEqual(self.board.text(), (" " * 16, " " * 16))
        self.assertFalse(self.board.light)

    def test_suspend(self):
        delay = self.temp / "delay"
        self.until(delay.exists)
        self.board.history.clear()
        (self.temp / "signal").write_text('{"type":"b","data":[true]}\n')
        self.until(lambda: self.shown(3, "BYE"))
        self.assertTrue(delay.exists())  # suspending has to wait until it is dark
        self.until(lambda: not delay.exists())
        self.assertFalse(self.board.light)
        count = len(self.board.history)
        time.sleep(1.5)
        self.assertEqual(len(self.board.history), count)
        (self.temp / "signal").write_text('{"type":"b","data":[false]}\n')
        self.until(lambda: "%" in self.board.text()[0])
        self.assertTrue(self.shown(0, "HELLO") and self.board.light)
        self.until(delay.exists)  # ready for the next time


class DaemonTest(DaemonCase):
    def test_overlay_covers_app_then_leaves(self):
        self.assertTrue(self.board.light)
        self.cli("notify", "Hello", "world", "--seconds", "1")
        self.until(lambda: self.board.text() == ("□□ Hello        ", "□□ world        "))
        self.until(lambda: "%" in self.board.text()[0], 3)

    def test_switching(self):
        self.assertIn("* system", self.cli("status"))
        self.assertIn("board: connected", self.cli("status"))
        self.assertIn("switching: auto", self.cli("status"))
        self.cli("app", "vu")
        self.until(lambda: "dBFS" in self.board.text()[0])
        self.cli("prev")
        self.assertIn("switching: auto", self.cli("status"))
        self.cli("prev")  # wraps around
        self.assertIn("* clock", self.cli("status"))
        time.sleep(2.5)  # auto-switching must not undo it
        self.assertIn("switching: manual for 10", self.cli("status"))
        self.assertIn("* clock", self.cli("status"))
        self.cli("auto")
        self.until(lambda: "%" in self.board.text()[0])
        self.assertIn("no app named", self.cli("app", "nope", ok=False))
        self.assertIn("no icon named", self.cli("notify", "x", "--icon", "nope", ok=False))

    def test_menu(self):
        def press(*keys):
            for key in keys:
                self.cli("key", key)

        shows = lambda *rows: self.until(lambda: self.board.text() == rows)
        press("ins")
        shows("Menu         1/4", "~Apps          ~")
        press("ins")
        shows("Apps         1/6", "~Automatic     *")
        press("up")
        shows("Apps         6/6", "~Clock          ")
        press("ins")
        self.until(lambda: "/" not in self.board.text()[0])
        self.assertIn("* clock", self.cli("status"))
        press("del")  # back to automatic
        self.assertIn("* system", self.cli("status"))
        shows("\x7f  Automatic   ~", "     System     ")
        press("right")
        shows("\x7f      Vu      ~", " " * 16)
        press("left")
        shows("\x7f  Automatic   ~", "     System     ")
        press("down", "up", "up", "right")
        shows("Overlays     1/4", "~Song        off")
        press("ins")
        shows("Overlays     1/4", "~Song         on")
        saved = Path(self.env["XDG_STATE_HOME"], "lcd-display/state.json").read_text()
        self.assertIn('"song": true', saved)
        press("ins", "del", "down", "ins")
        self.until(lambda: not self.board.light)
        press("ins")  # only turns the light on
        self.until(lambda: self.board.light and "%" in self.board.text()[0])
        self.cli("notify", "Hello", "--seconds", "60")
        self.until(lambda: "Hello" in self.board.text()[0])
        press("del")
        self.until(lambda: "%" in self.board.text()[0])

    def test_repaints_after_reboot_and_silence(self):
        self.board.reboot()
        self.until(lambda: "%" in self.board.text()[0] and self.board.light)
        self.board.mute = True
        time.sleep(1.5)
        self.board.reset()
        self.board.mute = False
        self.until(lambda: "%" in self.board.text()[1] and self.board.light)

    def test_second_daemon_refuses(self):
        self.assertIn("already running", self.cli("daemon", ok=False))

    def test_stops_dark_and_blank(self):
        self.daemon.send_signal(signal.SIGTERM)
        self.assertEqual(self.daemon.wait(5), 0)
        self.assertEqual(self.board.text(), (" " * 16, " " * 16))
        self.assertFalse(self.board.light)
        self.assertLessEqual(self.board.largest, 256)
