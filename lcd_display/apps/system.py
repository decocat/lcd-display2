"""Use, temperature and memory: the CPU in one row, the GPU in the other."""

import asyncio
import logging

from .. import icons, stats
from ..gpu import Gpu, Usage
from . import App

log = logging.getLogger(__name__)


class System(App):
    def __init__(self, config: dict) -> None:
        super().__init__(config)
        self.cpu = 0.0
        self.sensor = stats.cpu_sensor()
        self.gpu: Usage | None = None

    async def run(self) -> None:
        cpu = stats.Cpu()
        try:
            gpu = await asyncio.to_thread(Gpu)
        except (OSError, AttributeError) as e:
            log.info("not showing a GPU: %s", e)
            gpu = None
        while True:
            if gpu:
                try:
                    self.gpu = await asyncio.to_thread(gpu.read)
                except (OSError, AttributeError) as e:
                    log.warning("reading the GPU failed: %s", e)
                    self.gpu = gpu = None
            await asyncio.sleep(1)
            self.cpu = cpu.percent()

    @staticmethod
    def _row(frame, row: int, icon: str, use, temperature, memory) -> None:
        def number(value, width: int) -> str:
            return "--".rjust(width) if value is None else f"{value:{width}.0f}"

        frame.icon(row, 0, icons.load(icon))
        frame.text(row, 1, number(use, 3) + "%")
        frame.text(row, 5, number(temperature, 3))
        # The ROM has no degree sign, but a katakana mark that looks like one.
        frame.put(row, 8, [0xDF if frame.katakana else ord("C")])
        if row == 0:
            frame.icon(row, 10, icons.load("ram"))
        else:
            frame.text(row, 10, "V")  # VRAM
        frame.text(row, 11, number(memory, 3) + "%")

    def draw(self, frame) -> None:
        used, total = stats.memory()
        temperature = stats.temperature(self.sensor)
        self._row(frame, 0, "cpu", self.cpu, temperature, 100 * used / total)
        if gpu := self.gpu:
            self._row(frame, 1, "gpu", gpu.percent, gpu.temperature, gpu.memory)
        else:
            self._row(frame, 1, "gpu", None, None, None)
