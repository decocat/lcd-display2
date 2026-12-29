"""Apps: full-screen views, one of which is active at a time.

To add one, subclass App and list it in APPS.
"""

from ..screen import Frame


class App:
    interval = 0.5  # seconds between draws
    covers: set[str] = set()  # keys of overlays that would only repeat this app

    def __init__(self, config: dict) -> None:
        self.config = config

    async def run(self) -> None:
        """Collect data in the background; cancelled when switching away."""

    def draw(self, frame: Frame) -> None:
        raise NotImplementedError


from .claude import Claude  # noqa: E402
from .clock import Clock  # noqa: E402
from .music import Music  # noqa: E402
from .system import System  # noqa: E402
from .vu import Vu  # noqa: E402

APPS: dict[str, type[App]] = {
    "vu": Vu,
    "music": Music,
    "claude": Claude,
    "system": System,
    "clock": Clock,
}
