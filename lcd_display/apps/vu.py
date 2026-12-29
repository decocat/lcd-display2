"""Input level in dBFS, with a bar."""

import asyncio
import math
import time
from contextlib import aclosing

from .. import icons
from ..audio import record
from . import App

RATE = 48000
SILENCE = -100.0


class Vu(App):
    interval = 0.05
    SMOOTHING = 0.1  # weight of the previous level
    NUMBER_INTERVAL = 0.2  # digits changing at 20 Hz are unreadable

    def __init__(self, config: dict) -> None:
        super().__init__(config)
        self.level = SILENCE
        self.number = self.number_max = SILENCE
        self.number_at = 0.0
        self.muted = False

    def feed(self, samples) -> None:
        if not samples:
            self.level = SILENCE
            return
        peak = max(max(samples), -min(samples))
        db = max(SILENCE, 20 * math.log10(peak)) if peak > 0 else SILENCE
        self.level = self.SMOOTHING * self.level + (1 - self.SMOOTHING) * db
        self.number_max = max(self.number_max, self.level)

    async def _watch_mute(self) -> None:
        while True:
            try:
                process = await asyncio.create_subprocess_exec(
                    "wpctl", "get-volume", "@DEFAULT_SOURCE@",
                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                )
            except FileNotFoundError:
                return
            output, _ = await process.communicate()
            self.muted = b"MUTED" in output
            await asyncio.sleep(0.5)

    async def run(self) -> None:
        async with asyncio.TaskGroup() as group:
            group.create_task(self._listen())
            if not self.config["vu"]["source"]:
                group.create_task(self._watch_mute())

    async def _listen(self) -> None:
        blocks = record(RATE, RATE // 20, target=self.config["vu"]["source"])
        async with aclosing(blocks):
            async for samples in blocks:
                self.feed(samples)

    def draw(self, frame) -> None:
        if self.muted:
            frame.icon(0, 0, icons.load("mic-off"))
            frame.text(0, 2, "MIC MUTED")
            return
        now = time.monotonic()
        if now - self.number_at >= self.NUMBER_INTERVAL:
            self.number, self.number_max = self.number_max, SILENCE
            self.number_at = now
        text = f"{self.number:5.1f}" if self.number > -99 else " -inf"
        frame.icon(0, 0, icons.load("mic"))
        frame.text(0, 2, f"{text} dBFS")
        floor = self.config["vu"]["min_db"]
        frame.bar(1, (self.level - floor) / -floor)
