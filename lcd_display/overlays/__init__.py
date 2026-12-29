"""Overlays: messages shown on top of the app for a few seconds.

A source is a coroutine function `(config, show)` that runs in the background
and calls `show(Overlay(...))`. To add one, list it in SOURCES under the name
of its config section.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from .. import icons
from ..screen import COLS, Frame, marquee_time


@dataclass
class Overlay:
    key: str  # a new overlay replaces a waiting or visible one with this key
    icon: str
    lines: tuple[str, str]
    seconds: float = 5.0
    priority: int = 0  # higher ones are shown first
    started: float | None = None  # set once it becomes visible

    @property
    def column(self) -> int:
        """Where the text starts."""
        return min(COLS - 1, len(icons.load(self.icon)[0]) + 1)

    @property
    def duration(self) -> float:
        """Long lines get enough time to scroll through."""
        return max(self.seconds, *(marquee_time(line, self.column) for line in self.lines))

    def draw(self, frame: Frame, now: float) -> None:
        frame.icon(0, 0, icons.load(self.icon))
        for row, line in enumerate(self.lines):
            frame.marquee(row, self.column, line, self.started, now)


Show = Callable[[Overlay], None]

from . import claude, resources, song, volume  # noqa: E402

SOURCES: dict[str, Callable[[dict, Show], Awaitable[None]]] = {
    "song": song.run,
    "resources": resources.run,
    "claude": claude.run,
    "volume": volume.run,
}
