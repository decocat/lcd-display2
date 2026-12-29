"""Warns when CPU or memory use stays high."""

import asyncio
import time

from .. import stats
from . import Overlay, Show


class Alarm:
    """Fires after `sustain` seconds over the limit, then every `repeat`."""

    def __init__(self, limit: float, sustain: float, repeat: float) -> None:
        self.limit, self.sustain, self.repeat = limit, sustain, repeat
        self.since: float | None = None
        self.next = 0.0

    def feed(self, value: float, now: float) -> bool:
        if value < self.limit:
            self.since = None
            return False
        if self.since is None:
            self.since = now
        if now - self.since < self.sustain or now < self.next:
            return False
        self.next = now + self.repeat
        return True


async def run(config: dict, show: Show) -> None:
    timing = config["sustain"], config["repeat"]
    cpu_alarm = Alarm(config["cpu"], *timing)
    memory_alarm = Alarm(config["memory"], *timing)
    cpu = stats.Cpu()
    while True:
        await asyncio.sleep(2)
        now = time.monotonic()
        percent = cpu.percent()
        used, total = stats.memory()
        for name, alarm, value, detail in (
            ("CPU", cpu_alarm, percent, f"{percent:.0f}% busy"),
            ("Memory", memory_alarm, 100 * used / total, f"{used:.0f}/{total:.0f} GiB"),
        ):
            if alarm.feed(value, now):
                lines = f"{name} high", detail
                show(Overlay(name, "warning", lines, config["seconds"], priority=1))
