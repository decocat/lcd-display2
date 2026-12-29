"""Runs the active app, puts overlays on top, and takes commands."""

import asyncio
import json
import logging
import os
import signal
import time
from functools import partial
from pathlib import Path

from . import auto, icons, segments, sleep, state
from .apps import APPS, App, music
from .link import Link
from .menu import KEYS, Item, Menu
from .overlays import SOURCES, Overlay
from .screen import COLS, MARQUEE_SPEED, Frame, redraw_interval

log = logging.getLogger(__name__)

TITLE = 0.5  # seconds the name of the app shows after switching by hand


def socket_path() -> Path:
    return Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / "lcd-display.sock"


async def _guard(name: str, coroutine) -> None:
    """One broken app or overlay must not take down the rest."""
    try:
        await coroutine
    except Exception:
        log.exception("%s failed", name)


class Daemon:
    def __init__(self, config: dict) -> None:
        self.config = config
        self.link = Link(config["port"])
        self.overlays: dict[str, Overlay] = {}
        self.wake = asyncio.Event()
        self.screen = asyncio.Lock()  # held by what is drawing
        self.task: asyncio.Task | None = None
        self.app: App
        self.name = ""
        self.enabled = {name: config[name]["enable"] for name in SOURCES}
        saved = state.load().get("overlays", {})
        self.enabled.update({k: v for k, v in saved.items() if k in SOURCES})
        self.jobs: set[asyncio.Task] = set()
        self.menu = self._menu()
        auto.check(config)
        self.wanted = config["app"]  # what auto-switching would show
        self.manual_until = 0.0
        self.title_until = 0.0
        self.switch(self.wanted)

    def switch(self, name: str) -> None:
        if name not in APPS:
            raise ValueError(f"no app named {name!r}, there is: {', '.join(APPS)}")
        if name == self.name:
            return
        if self.task:
            self.task.cancel()
        self.name, self.app = name, APPS[name](self.config)
        self.task = asyncio.create_task(_guard(name, self.app.run()))
        self.wake.set()

    def switch_manually(self, name: str) -> None:
        self.switch(name)
        now = time.monotonic()
        self.manual_until = now + self.config["auto"]["override"]
        self.title_until = now + TITLE
        self.wake.set()

    @property
    def is_auto(self) -> bool:
        return self.config["auto"]["enable"] and time.monotonic() >= self.manual_until

    def cycle(self, step: int) -> None:
        """Move through the apps, with automatic as one more stop."""
        stops = [None, *APPS] if self.config["auto"]["enable"] else list(APPS)
        stop = stops[(stops.index(None if self.is_auto else self.name) + step) % len(stops)]
        if stop:
            self.switch_manually(stop)
        else:
            self.resume_auto()

    def follow(self) -> None:
        """Show what auto-switching wants, unless a manual switch still holds."""
        if self.is_auto:
            self.switch(self.wanted)

    async def _auto(self) -> None:
        settings = self.config["auto"]
        detector = auto.Detector(self.config)
        chooser = auto.Chooser(settings["order"], self.config["app"], settings["linger"])
        while True:
            active = await detector.active(settings["order"])
            self.wanted = chooser.choose(active, time.monotonic())
            self.follow()
            await asyncio.sleep(2)

    def resume_auto(self) -> None:
        self.manual_until = 0.0
        self.follow()
        self.title_until = time.monotonic() + TITLE
        self.wake.set()

    def _draw_title(self, frame: Frame) -> None:
        rows = [self.name.capitalize()]
        if self.is_auto:
            rows.insert(0, "Automatic")
        for row, text in enumerate(rows):
            frame.text(row, (COLS - len(text)) // 2, text)
        frame.put(0, 0, [0x7F])  # arrows in the LCD's ROM
        frame.put(0, COLS - 1, [0x7E])

    def _menu(self) -> Menu:
        def current(name: str) -> str:
            return "*" if self.name == name else ""

        def automatic() -> str:
            return "*" if self.is_auto else ""

        def player(action: str) -> None:
            job = asyncio.create_task(
                _guard("playerctl", music.control(action, self.config["song"]["ignore"]))
            )
            self.jobs.add(job)
            job.add_done_callback(self.jobs.discard)

        apps = [
            Item(name.capitalize(), partial(self.switch_manually, name),
                 value=partial(current, name), closes=True)
            for name in APPS
        ]
        if self.config["auto"]["enable"]:
            apps.insert(0, Item("Automatic", self.resume_auto, value=automatic, closes=True))
        return Menu("Menu", [
            Item("Apps", children=apps),
            Item("Music", children=[
                Item("Play/pause", partial(player, "play-pause")),
                Item("Next", partial(player, "next")),
                Item("Previous", partial(player, "previous")),
            ]),
            Item("Overlays", children=[
                Item(name.capitalize(), partial(self.toggle, name),
                     value=lambda name=name: "on" if self.enabled[name] else "off")
                for name in SOURCES
            ]),
            Item("Light off", partial(self.light, False), closes=True),
        ])

    def light(self, on: bool) -> None:
        self.link.renderer.light = on

    def toggle(self, name: str) -> None:
        self.enabled[name] = not self.enabled[name]
        state.update("overlays", self.enabled)

    def key(self, key: str) -> None:
        if key not in KEYS:
            raise ValueError(f"no key {key!r}, there is: {', '.join(KEYS)}")
        now = time.monotonic()
        if not self.link.renderer.light:
            self.light(True)  # and nothing else, as the menu could not be seen
        elif self.menu.is_open:
            self.menu.key(key)
        elif key in ("left", "right"):
            self.cycle(-1 if key == "left" else 1)
        elif key != "del":
            self.menu.open()
        elif overlay := self.current_overlay(now):
            del self.overlays[overlay.key]
        else:
            self.resume_auto()
        self.wake.set()

    def _show_from(self, source: str, overlay: Overlay) -> None:
        if self.enabled[source]:
            self.show(overlay)

    def show(self, overlay: Overlay) -> None:
        icons.load(overlay.icon)  # fail here rather than while drawing
        if overlay.key in self.app.covers:
            return
        self.overlays[overlay.key] = overlay
        self.wake.set()

    def current_overlay(self, now: float) -> Overlay | None:
        for key, o in list(self.overlays.items()):
            if o.started is not None and now - o.started >= o.duration:
                del self.overlays[key]
        if not self.overlays:
            return None
        top = max(self.overlays.values(), key=lambda o: o.priority)
        if top.started is None:
            top.started = now
        return top

    def draw(self) -> tuple[Frame, float]:
        frame = Frame(self.config["katakana"])
        now = time.monotonic()
        if self.menu.is_open:
            self.menu.draw(frame)
            return frame, 0.5
        if now < self.title_until:
            self._draw_title(frame)
            return frame, 0.1
        if overlay := self.current_overlay(now):
            overlay.draw(frame, now)
            return frame, redraw_interval(MARQUEE_SPEED)
        try:
            self.app.draw(frame)
        except Exception:
            log.exception("drawing %s failed", self.name)
            frame = Frame()
            frame.text(0, 0, f"{self.name}: error")
            return frame, 1.0
        return frame, self.app.interval

    def command(self, request: dict) -> dict:
        names = list(APPS)
        match request.get("command"):
            case "next":
                self.cycle(1)
            case "prev":
                self.cycle(-1)
            case "app":
                self.switch_manually(request["name"])
            case "auto":
                if not self.config["auto"]["enable"]:
                    raise ValueError("auto-switching is disabled in the settings")
                self.resume_auto()
            case "key":
                self.key(request["key"])
            case "notify":
                self.show(Overlay(
                    "notify", request["icon"], (request["line1"], request["line2"]),
                    request["seconds"], priority=2,
                ))
            case "status":
                pass
            case other:
                raise ValueError(f"unknown command {other!r}")
        return {
            "app": self.name,
            "apps": names,
            "connected": bool(self.link.fd is not None and self.link.answering),
            "auto": self.config["auto"]["enable"],
            "manual_for": max(0.0, self.manual_until - time.monotonic()),
        }

    async def _client(self, reader, writer) -> None:
        try:
            async with asyncio.timeout(2):
                line = await reader.readline()
            try:
                reply = self.command(json.loads(line))
            except (ValueError, KeyError, TypeError) as e:
                reply = {"error": str(e)}
            writer.write(json.dumps(reply).encode() + b"\n")
            await writer.drain()
        except (OSError, TimeoutError):
            pass
        finally:
            writer.close()

    async def _play(self, *words: list[tuple[Frame, float]]) -> None:
        for frame, seconds in [part for word in words for part in word]:
            await self.link.show(frame.cells)
            await asyncio.sleep(seconds)

    async def _greet(self) -> None:
        while not self.link.answering:  # the board may still be starting
            await self.link.show(Frame().cells)
            await asyncio.sleep(0.1)
        await self._play(segments.animation("HELLO", 0.15, 1.0))

    async def _part(self) -> None:
        if self.config["greet"] and self.link.answering:
            await self._play(
                segments.animation("GOOD", 0.1, 0.5), segments.animation("BYE", 0.1, 0.8)
            )
        await self.link.blank()

    async def _before_sleep(self) -> None:
        await self.screen.acquire()  # until waking up
        await self._part()

    async def _after_sleep(self) -> None:
        try:
            if self.config["greet"]:
                await self._greet()
        finally:
            self.screen.release()

    async def _loop(self) -> None:
        if self.config["greet"]:
            async with self.screen:
                await self._greet()
        while True:
            self.wake.clear()
            async with self.screen:
                frame, interval = self.draw()
                await self.link.show(frame.cells)
            # On a fixed grid, so that the time spent drawing does not add up.
            delay = interval - time.monotonic() % interval
            try:
                async with asyncio.timeout(delay):
                    await self.wake.wait()
            except TimeoutError:
                pass

    async def run(self) -> None:
        path = socket_path()
        try:
            await asyncio.open_unix_connection(path)
        except OSError:
            path.unlink(missing_ok=True)
        else:
            raise SystemExit("lcd-display is already running")
        server = await asyncio.start_unix_server(self._client, path)

        main = asyncio.create_task(self._loop())
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, main.cancel)
        sources = [
            asyncio.create_task(_guard(name, run(self.config[name], partial(self._show_from, name))))
            for name, run in SOURCES.items()
        ]
        sources.append(asyncio.create_task(
            _guard("sleep", sleep.watch(self._before_sleep, self._after_sleep))
        ))
        if self.config["auto"]["enable"]:
            sources.append(asyncio.create_task(_guard("auto", self._auto())))
        try:
            await main
        except asyncio.CancelledError:
            pass
        finally:
            server.close()
            path.unlink(missing_ok=True)
            tasks = [*sources, self.task]
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await self._part()


async def serve(config: dict) -> None:
    await Daemon(config).run()
