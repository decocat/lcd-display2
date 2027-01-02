import array
import json
import math
import os
import random
import tempfile
import time
import unittest
from unittest import mock
from pathlib import Path

from fake_board import FakeLcd
from lcd_display import auto, config, icons, stats
from lcd_display.apps import claude, clock, music, system
from lcd_display.gpu import Usage
from lcd_display.apps.vu import Vu
from lcd_display.overlays import Overlay
from lcd_display.overlays.claude import Tracker as ClaudeTracker
from lcd_display.overlays.resources import Alarm
from lcd_display.audio import Volume
from lcd_display.overlays.volume import VolumeOverlay
from lcd_display.overlays.song import SEPARATOR, Tracker
from lcd_display.screen import MARQUEE_SPEED, Frame, Renderer, scrolled, encode, marquee_time


class Encode(unittest.TestCase):
    def test_text(self):
        self.assertEqual(encode("Café “x” – a~b\\"), b'Cafe "x" - a-b/')
        self.assertEqual(encode("ガぎ"), b"\xb6\xde\xb7\xde")
        self.assertEqual(encode("ガ漢", katakana=False), b"??")

    def test_never_emits_commands(self):
        everything = "".join(map(chr, [*range(0xD800), *range(0xE000, 0x20000)]))
        self.assertGreaterEqual(min(encode(everything)), 0x20)


class Rendering(unittest.TestCase):
    def test_random_frames_arrive_intact(self):
        rng = random.Random(1)
        glyphs = [bytes(rng.randrange(32) for _ in range(8)) for _ in range(20)]
        lcd, renderer, largest = FakeLcd(), Renderer(), 0
        for step in range(3000):
            pool = rng.sample(glyphs, 8) + list(range(0x20, 0x30))
            cells = [rng.choice(pool) for _ in range(32)]
            if step % 50 == 0:
                renderer.invalidate()
            data = renderer.render(cells)
            largest = max(largest, len(data) + 1)
            lcd.feed(data)
            self.assertEqual(lcd.cells(), cells)
            self.assertEqual(renderer.render(cells), b"")
        self.assertLessEqual(largest, 128)  # the ESP buffers 256

    def test_too_many_glyphs(self):
        cells = [bytes([i] * 8) for i in range(1, 10)] + [0x20] * 23
        lcd = FakeLcd()
        lcd.feed(Renderer().render(cells))
        self.assertEqual(lcd.cells(), [*cells[:8], ord("?"), *cells[9:]])

    def test_bar(self):
        for fraction, pixels in ((-1, 0), (0, 0), (0.5, 40), (0.52, 42), (2, 80)):
            frame = Frame()
            frame.bar(1, fraction)
            top = [c[0] if isinstance(c, bytes) else 0 for c in frame.cells[16:]]
            self.assertEqual("".join(f"{r:05b}" for r in top), "1" * pixels + "0" * (80 - pixels))

    def test_bar_peak(self):
        for peak, line in ((0, None), (0.5, 39), (0.75, 59), (1, 79), (2, 79)):
            frame = Frame()
            frame.bar(1, 0.5, peak)
            row = "".join(f"{c[0] if isinstance(c, bytes) else 0:05b}" for c in frame.cells[16:])
            expected = ["1"] * 40 + ["0"] * 40
            if line:
                expected[line] = "1"
            self.assertEqual(row, "".join(expected))

    def test_bar_hot(self):
        frame = Frame()
        frame.bar(1, 1, 0, 0.8)  # 64 pixels are solid
        rows = ["".join(f"{glyph[y]:05b}" for glyph in frame.cells[16:]) for y in (0, 1)]
        self.assertEqual(rows, ["1" * 64 + "1" + "10101" * 3, "1" * 64 + "0" + "01010" * 3])

    def test_vu_fits_the_glyph_memory(self):
        vu = Vu(config.DEFAULTS)
        most = 0
        for level in range(-61, 1):
            for peak in range(level, 1):
                vu.level, vu.peak = level, peak
                frame = Frame()
                vu.draw(frame)
                most = max(most, len({c for c in frame.cells if isinstance(c, bytes)}))
        self.assertLessEqual(most, 8)

    def test_scroll_steps_are_even(self):
        rng = random.Random(1)
        for speed in (6, 8, 10):
            interval = 1 / speed / 2
            for phase in (0, 0.25, 0.49, 0.5, 0.51, 0.9):
                started = (1000 + phase) * interval
                steps = [scrolled(started, (1000 + i + rng.uniform(0, 0.3)) * interval, speed)
                         for i in range(100)]
                runs = [steps.count(n) for n in range(1, steps[-1])]
                self.assertEqual(set(runs), {2}, (speed, phase))

    def test_marquee_shows_both_ends(self):
        text = "a title that is much too long"
        frame = Frame()
        frame.marquee(0, 3, text, 0, 0)
        self.assertEqual(bytes(frame.cells[3:16]), encode(text)[:13])
        frame.marquee(0, 3, text, 0, marquee_time(text, 3) - 1)
        self.assertEqual(bytes(frame.cells[3:16]), encode(text)[-13:])


class Music(unittest.TestCase):
    def line(self, *fields):
        return music.SEPARATOR.join(fields) + "\n"

    def test_prefers_what_is_playing(self):
        output = (self.line("firefox", "Paused", "", "5000000", "video", "")
                  + self.line("Feishin", "Playing", "3.0", "61000000", "song", "band")
                  + self.line("mpv", "Stopped", "", "", "", ""))
        tracks = music.parse(output, [])
        self.assertEqual(len(tracks), 2)
        best = music.choose(tracks, tracks[0])
        self.assertEqual((best.player, best.number, best.position), ("Feishin", 3, 61))
        self.assertEqual(music.parse(output, ["Firefox"]), [best])
        self.assertIsNone(music.choose([], best))

    def test_screens(self):
        app = music.Music(config.DEFAULTS)
        lcd, renderer = FakeLcd(), Renderer()

        def shown():
            frame = Frame()
            app.draw(frame)
            lcd.feed(renderer.render(frame.cells))
            return lcd.text()

        self.assertIn("NO DISC", shown()[0])
        app.update([music.Track("x", "Playing", 3, 161, "song", "band")])
        self.assertEqual(shown(), ("□ TR03  2:41 □□□", "song - band     "))
        app.update([music.Track("x", "Playing", 0, 3723, "song", "")])
        self.assertEqual(shown(), ("□    1:02:03 □□□", "song            "))
        # The time and the track number do not overlap.
        for number, position, expected in (
            (32, 754, "□ TR32 12:34 □□□"), (32, 5245, "□ 32 1:27:25 □□□"),
            (100, 754, "□ 100  12:34 □□□"), (100, 5245, "□    1:27:25 □□□"),
            (32, 36000, "□   10:00:00 □□□"),
        ):
            app.update([music.Track("x", "Playing", number, position, "song", "")])
            self.assertEqual(shown()[0], expected)

    def test_loop_wraps(self):
        frame = Frame()
        text = "0123456789abcdefghij"
        frame.loop(0, text, 0, 0, 6)
        self.assertEqual(bytes(frame.cells[:16]), b"0123456789abcdef")
        frame.loop(0, text, 0, 1.5 + 18.5 / 6, 6)
        self.assertEqual(bytes(frame.cells[:16]), b"ij    0123456789")

    def test_loop_rests_at_both_ends(self):
        text = "0123456789abcdefghij"  # 4 characters too long
        shown = []
        for step in range(100):
            frame = Frame()
            frame.loop(0, text, 0, 1.5 + (step + 0.5) / 6, 6, rest=1.5)
            shown.append(bytes(frame.cells[:16]))
        start, end = text[:16].encode(), text[-16:].encode()
        self.assertEqual(shown[4:14], [end] * 10)  # 1.5 s longer than one step
        self.assertEqual(shown[14], b"56789abcdefghij ")
        self.assertEqual(shown[33:43], [start] * 10)
        self.assertEqual(shown[42:84], shown[:42])  # the next round is the same

    def test_spectrum(self):
        for band, frequency in enumerate(music.Spectrum.BANDS):
            spectrum = music.Spectrum()
            step = 2 * math.pi * frequency / spectrum.RATE
            for start in range(0, 8000, 800):
                spectrum.feed([0.02 * math.sin(step * i) for i in range(start, start + 800)])
            self.assertEqual(spectrum.heights.index(max(spectrum.heights)), band)
            for _ in range(10):
                spectrum.feed([0.0] * 800)
            self.assertEqual(spectrum.heights, [1.0] * 9)

    def test_spectrum_cells(self):
        spectrum = music.Spectrum()
        spectrum.heights = [8.0, 1.0, 4.0] + [1.0] * 6
        first, *rest = spectrum.cells()
        self.assertEqual(first, bytes([0b10000] * 4 + [0b10001] * 3 + [0b10101]))
        self.assertEqual(rest, [bytes([0] * 7 + [0b10101])] * 2)


class Claude(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        (self.home / "sessions").mkdir()
        (self.home / "projects/x").mkdir(parents=True)
        self.log = self.home / "projects/x/abc.jsonl"
        self.start = Path("/proc/self/stat").read_text().rpartition(")")[2].split()[19]

    def session(self, **changes):
        now = time.time() * 1000
        d = {"pid": os.getpid(), "procStart": self.start, "sessionId": "abc", "cwd": "/a/proj",
             "status": "busy", "startedAt": now - 65000, "statusUpdatedAt": now, **changes}
        (self.home / "sessions/1.json").write_text(json.dumps(d))

    def add(self, kind, end="\n", **message):
        with self.log.open("a") as f:
            f.write(json.dumps({"type": kind, "message": message}) + end)

    def test_follows_transcript(self):
        self.session()
        usage = {"input_tokens": 2, "cache_read_input_tokens": 1000, "output_tokens": 50}
        call = {"type": "tool_use", "id": "t1", "name": "Bash",
                "input": {"description": "Run the tests"}}
        self.add("assistant", id="m1", usage=usage, content=[{"type": "text"}])
        self.add("assistant", id="m1", usage=usage, content=[call])
        watcher = claude.Watcher(self.home)
        [s] = watcher.scan()
        self.assertEqual(s.message(time.time()), "Run the tests")
        self.assertEqual(s.pages(), [["proj"], [
            claude.symbol("context"), "1.0k ", claude.symbol("tokens"), "50"]])
        result = {"type": "tool_result", "tool_use_id": "t1"}
        self.add("user", end="", content=[result])  # half-written line
        self.assertTrue(watcher.scan()[0].transcript.calls)
        with self.log.open("a") as f:
            f.write("\n")
        [s] = watcher.scan()
        self.assertTrue(s.message(time.time()).endswith("..."))
        self.assertEqual(s.transcript.output, 50)

    def test_background_shell_is_idle(self):
        self.session(status="shell")
        self.assertEqual(claude.Watcher(self.home).scan()[0].status, "idle")

    def test_ignores_dead_and_broken(self):
        self.session(procStart="1")
        self.assertEqual(claude.Watcher(self.home).scan(), [])
        (self.home / "sessions/1.json").write_text("{")
        self.assertEqual(claude.Watcher(self.home).scan(), [])

    def test_screen(self):
        app = claude.Claude(config.DEFAULTS)
        lcd, renderer = FakeLcd(), Renderer()

        def shown():
            frame = Frame()
            app.draw(frame)
            lcd.feed(renderer.render(frame.cells))
            return lcd.text()

        clock = mock.patch("time.monotonic", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.now = 1500.0
        self.assertEqual(shown(), ("□□□Claude       ", "□□ not running  "))
        self.now = 1501.2  # the z's blink
        self.assertEqual(shown(), ("   Claude       ", "□□ not running  "))
        self.assertLessEqual(sum(slot is not None for slot in renderer.slots), 8)
        now = time.time()
        app.sessions = [claude.Session("a", "one", "idle", now),
                        claude.Session("b", "two", "busy", now)]
        self.assertEqual(shown()[0], " □□two          ")
        app.sessions.append(claude.Session("c", "three", "waiting", now))
        self.assertEqual(shown()[0], " ? three        ")
        self.assertEqual(app.sessions[2].message(now), "Needs you!")
        app.sessions[2].status = "paused"
        self.assertEqual(app.sessions[2].message(now), "Paused")
        del app.sessions[1:]
        self.assertEqual(shown(), (" □ one          ", "□□ Idle 0m00s   "))  # happy
        app.sessions[0].since -= claude.HAPPY
        self.assertEqual(shown(), ("   one          ", "□□ Idle 0m10s   "))

    def test_limits(self):
        window = lambda percent, resets: {"utilization": percent, "resets_at": resets}
        cached = {"fetchedAtMs": 0, "utilization": {
            "five_hour": window(100, "1970-01-01T03:12:00+00:00"),
            "seven_day": window(42, "1970-01-07T10:00:00+00:00"), "other": None}}
        five, seven = claude.parse_limits({"cachedUsageUtilization": cached})
        hours, days = claude.symbol("5h"), claude.symbol("7d")
        pages = lambda now: claude.limit_pages([five, seven], now)
        self.assertEqual(pages(0), [[hours, "100% 3h12m"], [days, "42% 6d10h"]])
        self.assertEqual(pages(4000), [])  # stale
        five.fetched = 11000
        self.assertEqual(pages(11000), [[hours, "100% 8m"]])
        self.assertEqual(pages(11520), [])  # already reset
        self.assertEqual(claude.parse_limits({}), [])
        state = self.home / "state.json"
        watcher = claude.Watcher(self.home, state)
        self.assertEqual(watcher.limits(), [])
        state.write_text(json.dumps({"cachedUsageUtilization": cached}))
        self.assertEqual(len(watcher.limits()), 2)

    def test_pages_fit(self):
        log = claude.Transcript(Path(), context=99_900, outputs={"m": 99_900})
        limits = [claude.Limit(name, 79, 1e10, 1e10 - 1) for name in ("5h", "7d")]
        high = [claude.Limit(name, 100, 1e10, 1e10 - 86399) for name in ("5h", "7d")]
        app = claude.Claude(config.DEFAULTS)
        lcd, renderer = FakeLcd(), Renderer()
        moods = [(status, failures, calls) for status in ("busy", "waiting", "idle")
                 for failures in range(3) for calls in ({}, {"t": "Read"})]
        for status, log.failures, log.calls in moods:
            for app.limits, wall in ((limits, 1e10 - 1), (high, 1e10 - 86399)):
                for since in (wall, 0):  # just now, and long ago
                    session = claude.Session("a", "proj", status, since, log)
                    app.sessions = [session]
                    pages = app.pages(session, wall)
                    self.assertEqual(len(pages), 4)
                    for page in pages:
                        width = sum(len(p) if isinstance(p, str) else 1 for p in page)
                        self.assertLessEqual(width, 13)
                    # All frames of the icons, on every page.
                    for step in range(6 * len(pages)):
                        app.page, now = step // 6, 1000 + step * 0.5
                        app.page_at = now
                        frame = Frame()
                        with (mock.patch("time.monotonic", return_value=now),
                              mock.patch("time.time", return_value=wall)):
                            app.draw(frame)
                        lcd.feed(renderer.render(frame.cells))
                        self.assertEqual(lcd.cells(), frame.cells)  # no '?' for a glyph
                        marked = frame.cells[0] == claude.symbol("high")
                        self.assertEqual(marked, app.limits is high)

    def test_moods(self):
        log = claude.Transcript(Path())
        result = lambda failed: log.feed({"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "t", "is_error": failed}]}})
        session = claude.Session("a", "proj", "busy", 0, log)
        mood = lambda now=0: (session.sweating(now, 1000), session.grumpy(now))
        self.assertEqual(mood(), (False, False))
        result(True)
        self.assertEqual(mood(), (True, False))
        result(True)
        self.assertEqual(mood(), (True, True))
        result(False)
        self.assertEqual(mood(), (False, False))
        result(True)
        log.feed({"type": "user", "message": {"content": "try again"}})
        self.assertEqual(mood(), (False, False))
        self.assertEqual(mood(claude.TIRING), (True, False))
        log.context = 800
        self.assertEqual(mood(), (True, False))
        session.status = "waiting"
        self.assertEqual(mood(claude.IMPATIENT - 1), (False, False))
        self.assertEqual(mood(claude.IMPATIENT), (False, True))

    def test_overlay(self):
        tracker = ClaudeTracker(30)
        feed = lambda status, since: tracker.feed(
            [claude.Session("a", "proj", status, since)])
        self.assertEqual(feed("idle", 0), [])
        self.assertEqual(feed("busy", 100), [])
        self.assertEqual(feed("idle", 110), [])  # too short
        self.assertEqual(feed("busy", 200), [])
        self.assertEqual(feed("waiting", 220), [("proj", "Needs you!")])
        self.assertEqual(feed("waiting", 220), [])
        self.assertEqual(feed("busy", 230), [])
        self.assertEqual(feed("idle", 265), [("proj", "Done 1m05s")])
        self.assertEqual(feed("idle", 265), [])

    def test_formats(self):
        self.assertEqual([claude.tokens(n) for n in (999, 12345, 156_500, 999_990)],
                         ["999", "12.3k", "156k", "1.0M"])
        self.assertEqual(claude.duration(3725), "1h02m")
        self.assertEqual(claude.describe("Read", {"file_path": "/a/b.py"}), "Read b.py")
        self.assertEqual(claude.describe("mcp__x__look_up", {}), "look_up")
        for verb in claude.VERBS:
            self.assertLessEqual(len(verb + "..."), 13)
        busy = claude.Session("a", "proj", "busy", 0)
        shown = {busy.message(i * claude.VERB) for i in range(len(claude.VERBS))}
        self.assertEqual(len(shown), len(claude.VERBS))  # gets to all of them


class Automatic(unittest.TestCase):
    def test_chooser(self):
        chooser = auto.Chooser(["vu", "music"], "clock", 10)
        self.assertEqual(chooser.choose(set(), 0), "clock")
        self.assertEqual(chooser.choose({"music"}, 5), "music")
        self.assertEqual(chooser.choose({"music", "vu"}, 6), "vu")
        self.assertEqual(chooser.choose({"music"}, 15), "vu")  # lingers
        self.assertEqual(chooser.choose({"music"}, 17), "music")
        self.assertEqual(chooser.choose(set(), 28), "clock")

    def test_mic(self):
        node = lambda i, name, kind: {"id": i, "type": "PipeWire:Interface:Node", "info": {
            "props": {"node.name": name, "media.class": kind}}}
        link = lambda a, b: {"id": 99, "type": "PipeWire:Interface:Link", "info": {
            "output-node-id": a, "input-node-id": b}}
        nodes = [node(1, "mic", "Audio/Source"), node(2, "ee", None),
                 node(3, "call", "Stream/Input/Audio"), node(4, "lcd-display", "Stream/Input/Audio"),
                 node(5, "speakers", "Audio/Sink"), node(6, "ee", "Audio/Source/Virtual")]
        for a, b, used in ((1, 2, False), (1, 3, True), (1, 4, False), (5, 3, False), (6, 3, True)):
            self.assertEqual(auto.records_mic([*nodes, link(a, b)]), used, (a, b))

    def test_settings(self):
        auto.check(config.DEFAULTS)
        for bad in ({"auto": {"order": ["x"]}}, {"app": "x"}):
            self.assertRaises(ValueError, auto.check, config._merge(config.DEFAULTS, bad))


class Clock(unittest.TestCase):
    def test_every_minute_fits_the_glyph_memory(self):
        app = clock.Clock(config.DEFAULTS)
        shapes = set()
        for minute in range(24 * 60):
            now = time.struct_time((2026, 1, 2, minute // 60, minute % 60, 0, 4, 2, 0))
            frame = Frame()
            with mock.patch("time.localtime", return_value=now):
                app.draw(frame)
            self.assertLessEqual(len({c for c in frame.cells if isinstance(c, bytes)}), 8)
            shapes.add(tuple(map(str, frame.cells)))
        self.assertEqual(len(shapes), 24 * 60)


class System(unittest.TestCase):
    def test_screen(self):
        app = system.System(config.DEFAULTS)
        app.cpu, app.gpu = 100, Usage(7, 49, 26)

        def shown():
            lcd, frame = FakeLcd(), Frame()
            with (mock.patch("lcd_display.stats.memory", return_value=(8, 32)),
                  mock.patch("lcd_display.stats.temperature", return_value=43.75)):
                app.draw(frame)
            lcd.feed(Renderer().render(frame.cells))
            return lcd.text()

        self.assertEqual(shown(), ("□100% 44\xdf □ 25% ", "□  7% 49\xdf v 26% "))
        app.gpu = None
        self.assertEqual(shown()[1], "□ --% --\xdf v --% ")

    def test_sensor(self):
        with tempfile.TemporaryDirectory() as temp:
            self.assertIsNone(stats.cpu_sensor(Path(temp)))
            for i, name in enumerate(("nvme", "zenpower")):
                hwmon = Path(temp, f"hwmon{i}")
                hwmon.mkdir()
                (hwmon / "name").write_text(name + "\n")
                (hwmon / "temp1_input").write_text("43750\n")
            sensor = stats.cpu_sensor(Path(temp))
            self.assertEqual(sensor.parent.name, "hwmon1")
            self.assertEqual(stats.temperature(sensor), 43.75)
        self.assertIsNone(stats.temperature(sensor))


class Icons(unittest.TestCase):
    def test_builtin(self):
        for path in icons.BUILTIN.glob("*.txt"):
            self.assertTrue(icons.load(path.stem))

    def test_bad(self):
        for art in ("", "####\n" * 8, "#####\n" * 7):
            self.assertRaises(ValueError, icons.parse, art)
        self.assertRaises(ValueError, icons.load, "../icons/mic")
        self.assertRaises(ValueError, icons.load, "missing")


class Logic(unittest.TestCase):
    def test_vu_level(self):
        vu = Vu(config.DEFAULTS)
        for _ in range(5):
            vu.feed(array.array("f", [0.1, -0.5] * 1200))
        self.assertAlmostEqual(vu.level, -6.02, places=1)
        frame = Frame()
        vu.draw(frame)
        self.assertEqual(bytes(frame.cells[2:12]), b" -6.0 dBFS")
        vu.muted = True
        frame = Frame()
        vu.draw(frame)
        self.assertEqual(bytes(frame.cells[2:11]), b"MIC MUTED")

    def test_vu_peak_holds_then_falls(self):
        vu = Vu(config.DEFAULTS)
        for _ in range(5):
            vu.feed(array.array("f", [0.5] * 2400))
        quiet = array.array("f", [0.01] * 2400)
        for _ in range(vu.PEAK_HOLD):
            vu.feed(quiet)
        self.assertAlmostEqual(vu.peak, -6.02, places=1)
        self.assertAlmostEqual(vu.level, -40, places=1)
        for _ in range(10):
            vu.feed(quiet)
        self.assertAlmostEqual(vu.peak, -16.02, places=1)
        for _ in range(50):
            vu.feed(quiet)
        self.assertLess(vu.peak - vu.level, 1.1)

    def test_volume_overlay(self):
        def shown(volume):
            lcd, frame = FakeLcd(), Frame()
            VolumeOverlay("volume", "speaker", ("", ""), volume=volume).draw(frame, 0)
            lcd.feed(Renderer().render(frame.cells))
            return lcd.text()

        self.assertEqual(shown(Volume(0.5, False)), ("□ VOLUME     50%", "□" * 8 + " " * 8))
        self.assertEqual(shown(Volume(1.2, False)), ("□ VOLUME    120%", "□" * 16))
        self.assertEqual(shown(Volume(0.5, True)), ("□ VOLUME    MUTE", " " * 16))

    def test_song_tracker(self):
        tracker = Tracker(["Firefox"])
        feed = lambda *fields: tracker.feed(SEPARATOR.join(fields) + "\n")
        self.assertEqual(feed("mpv", "Playing", "A", "B"), ("A", "B"))
        self.assertIsNone(feed("mpv", "Paused", "A", "B"))
        self.assertIsNone(feed("mpv", "Playing", "A", "B"))
        self.assertEqual(feed("mpv", "Playing", "C", ""), ("C", ""))
        self.assertIsNone(feed("firefox", "Playing", "D", "E"))
        self.assertIsNone(tracker.feed("\n"))

    def test_alarm(self):
        alarm = Alarm(90, sustain=10, repeat=60)
        fired = [t for t in range(0, 100, 2) if alarm.feed(95, 1000 + t)]
        self.assertEqual(fired, [10, 70])
        self.assertFalse(alarm.feed(50, 1200))
        self.assertFalse(alarm.feed(95, 1202))

    def test_config(self):
        merged = config._merge(config.DEFAULTS, {"vu": {"min_db": -50.5}})
        self.assertEqual(merged["vu"], {"source": "", "min_db": -50.5})
        for bad in ({"x": 1}, {"vu": {"x": 1}}, {"app": 1}, {"vu": 1}, {"katakana": 1}):
            self.assertRaises(ValueError, config._merge, config.DEFAULTS, bad)

    def test_long_overlay_lasts_longer(self):
        self.assertEqual(Overlay("a", "song", ("x", "y")).duration, 5)
        hidden = 60 - 13  # characters
        self.assertAlmostEqual(Overlay("a", "song", ("x" * 60, "y")).duration,
                               3 + hidden / MARQUEE_SPEED)
