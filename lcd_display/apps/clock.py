"""The time in digits two rows high, with the date next to it."""

import time

from . import App


def _glyph(*rows: str) -> bytes:
    return bytes(int(row.replace(".", "0").replace("#", "1"), 2) for row in rows)


# All digits are built from these 8, as the LCD cannot hold more. The right
# hand pieces leave a gap to the next digit.
_BAR, _GAP, _LEFT, _RIGHT = "#####", ".....", "#####", "####."
PIECES = {
    "[": _glyph("..###", ".####", *[_LEFT] * 6),  # top left
    "]": _glyph("##...", "###..", *[_RIGHT] * 6),  # top right
    "(": _glyph(*[_LEFT] * 6, ".####", "..###"),  # bottom left
    ")": _glyph(*[_RIGHT] * 6, "###..", "##..."),  # bottom right
    "-": _glyph(_BAR, _BAR, *[_GAP] * 6),
    "_": _glyph(*[_GAP] * 6, _BAR, _BAR),
    "=": _glyph(_BAR, _BAR, *[_GAP] * 4, _BAR, _BAR),
    "~": _glyph(_BAR, *[_GAP] * 5, _BAR, _BAR),
    " ": 0x20,
}
DIGITS = {
    "0": ("[-]", "(_)"), "1": ("-] ", "_)_"), "2": ("==]", "(~~"), "3": ("==]", "~~)"),
    "4": ("(_]", "  )"), "5": ("[==", "~~)"), "6": ("[==", "(~)"), "7": ("--]", "  )"),
    "8": ("[=]", "(~)"), "9": ("[=]", "~~)"),
}


class Clock(App):
    interval = 0.5

    def draw(self, frame) -> None:
        now = time.localtime()
        hours, minutes = time.strftime("%H", now), time.strftime("%M", now)
        for col, digit in zip((0, 3, 7, 10), hours + minutes):
            for row, pieces in enumerate(DIGITS[digit]):
                frame.put(row, col, [PIECES[p] for p in pieces])
        dot = "・" if frame.katakana else "."  # in ROM, so it needs no glyph
        for row in (0, 1):
            frame.text(row, 6, dot)
        frame.text(0, 13, time.strftime("%a", now))
        frame.text(1, 13, f"{now.tm_mday:3}")
