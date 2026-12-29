"""The time in digits two rows high, with the date next to it."""

import time

from .. import segments
from . import App


class Clock(App):
    interval = 0.5

    def draw(self, frame) -> None:
        now = time.localtime()
        segments.write(frame, 0, time.strftime("%H", now))
        segments.write(frame, 7, time.strftime("%M", now))
        dot = "・" if frame.katakana else "."  # in ROM, so it needs no glyph
        for row in (0, 1):
            frame.text(row, 6, dot)
        frame.text(0, 13, time.strftime("%a", now))
        frame.text(1, 13, f"{now.tm_mday:3}")
