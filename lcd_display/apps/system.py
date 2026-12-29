"""CPU and memory use."""

import asyncio

from .. import icons, stats
from . import App


class System(App):
    cpu = 0.0

    async def run(self) -> None:
        cpu = stats.Cpu()
        while True:
            await asyncio.sleep(1)
            self.cpu = cpu.percent()

    def draw(self, frame) -> None:
        used, total = stats.memory()
        frame.icon(0, 0, icons.load("cpu"))
        frame.text(0, 2, f"CPU {self.cpu:3.0f}%")
        frame.icon(1, 0, icons.load("ram"))
        frame.text(1, 2, f"RAM {100 * used / total:3.0f}% {used:.0f}G")
