"""The time in digits two rows high, with the date next to it."""

import time

from . import App


def _bars(*lit: int) -> bytes:
    return bytes(0x1F if row in lit else 0 for row in range(8))


# Separate segments, as on a digital watch. The LCD holds 8 custom characters,
# so there cannot be more pieces than that.
PIECES = {
    "[": bytes([0, *[0b00011] * 6, 0]),
    "]": bytes([0, *[0b11000] * 6, 0]),
    "-": _bars(0, 1),
    "=": _bars(0, 1, 7),
    "~": _bars(7),
    "_": _bars(6, 7),
    " ": 0x20,
}
DIGITS = {
    "0": ("[-]", "[_]"), "1": ("  ]", "  ]"), "2": (" =]", "[_ "), "3": (" =]", " _]"),
    "4": ("[~]", "  ]"), "5": ("[= ", " _]"), "6": ("[= ", "[_]"), "7": (" -]", "  ]"),
    "8": ("[=]", "[_]"), "9": ("[=]", " _]"),
}


class Clock(App):
    interval = 0.5

    def draw(self, frame) -> None:
        now = time.localtime()
        for col, digit in zip((0, 3, 7, 10), time.strftime("%H%M", now)):
            for row, pieces in enumerate(DIGITS[digit]):
                frame.put(row, col, [PIECES[p] for p in pieces])
        dot = "・" if frame.katakana else "."  # in ROM, so it needs no glyph
        for row in (0, 1):
            frame.text(row, 6, dot)
        frame.text(0, 13, time.strftime("%a", now))
        frame.text(1, 13, f"{now.tm_mday:3}")
