"""Frames, text encoding, and turning frames into serial bytes."""

import unicodedata

from .icons import Glyph, Icon

COLS, ROWS = 16, 2
BLANK = 0x20

INSN, DARK, LIGHT, INIT, SYNC = 0x10, 0x11, 0x12, 0x13, 0x14
ACK, READY = 0x06, ord("R")

# A cell is a character code of the LCD's ROM, or a glyph to upload.
Cell = int | Glyph

_PUNCTUATION = str.maketrans("‘’‚“”„‐‑‒–—―~\\", "''," + '"""' + "-------/")
# The A00 ROM has half-width katakana at 0xA1-0xDF, in Unicode order.
_KATAKANA = {
    unicodedata.normalize("NFKD", chr(0xFF61 + i)): 0xA1 + i for i in range(63)
}


def encode(text: str, katakana: bool = True) -> bytes:
    """Text to LCD character codes; hiragana is shown as katakana."""
    out = bytearray()
    for ch in unicodedata.normalize("NFKD", text.translate(_PUNCTUATION)):
        if "ぁ" <= ch <= "ゖ":
            ch = chr(ord(ch) + 0x60)
        if " " <= ch <= "}":
            out.append(ord(ch))
        elif katakana and ch in _KATAKANA:
            out.append(_KATAKANA[ch])
        elif not unicodedata.combining(ch):
            out.append(BLANK if ch.isspace() else ord("?"))
    return bytes(out)


class Frame:
    """What an app or overlay draws on."""

    def __init__(self, katakana: bool = True) -> None:
        self.cells: list[Cell] = [BLANK] * (COLS * ROWS)
        self.katakana = katakana

    def put(self, row: int, col: int, cells) -> None:
        for i, cell in enumerate(cells, col):
            if 0 <= i < COLS:
                self.cells[row * COLS + i] = cell

    def text(self, row: int, col: int, text: str) -> None:
        self.put(row, col, encode(text, self.katakana))

    def icon(self, row: int, col: int, icon: Icon) -> None:
        for r, glyphs in enumerate(icon[: ROWS - row]):
            self.put(row + r, col, glyphs)

    def bar(self, row: int, fraction: float) -> None:
        """A bar across the whole row, one pixel column at a time."""
        filled = round(max(0.0, min(1.0, fraction)) * COLS * 5)
        for col in range(COLS):
            n = min(5, max(0, filled - col * 5))
            if n:
                self.put(row, col, [bytes([0x1F & (0x1F << (5 - n))] * 8)])

    def marquee(self, row: int, col: int, text: str, started: float, now: float) -> None:
        """Text that scrolls if it does not fit to the right of `col`."""
        data = encode(text, self.katakana)
        width = COLS - col
        start = 0
        if len(data) > width:
            start = min(len(data) - width, scrolled(started, now, MARQUEE_SPEED))
        self.put(row, col, data[start : start + width])

    def loop(self, row: int, text: str, started: float, now: float, col: int = 0) -> None:
        """Text from `col` onwards that goes round and round if it does not fit."""
        data = encode(text, self.katakana)
        width = COLS - col
        if len(data) > width:
            data += b" " * 4
            start = scrolled(started, now, LOOP_SPEED) % len(data)
            data = (data[start:] + data)[:width]
        self.put(row, col, data)


HOLD = 1.5  # seconds a marquee rests at either end
LOOP_SPEED = 6.0  # characters per second, in apps
MARQUEE_SPEED = 8.0  # and in overlays, which are only up for a moment
# Redraw interval for anything that scrolls. A step has to be a whole number of
# redraws, or the scrolling stutters.
LOOP_INTERVAL = 1 / LOOP_SPEED / 2
MARQUEE_INTERVAL = 1 / MARQUEE_SPEED / 2


def scrolled(started: float, now: float, speed: float) -> int:
    """How many characters a text has moved.

    Counts whole redraws. With plain seconds, a step can fall right on a redraw,
    and then comes one too early or too late at random.
    """
    interval = 1 / speed / 2
    redraws = round(now / interval) - round(started / interval)
    return max(0, redraws - round(HOLD / interval)) // 2


def marquee_time(text: str, col: int) -> float:
    """How long a marquee needs to show all of its text."""
    extra = len(encode(text)) - (COLS - col)
    return 2 * HOLD + extra / MARQUEE_SPEED if extra > 0 else 0.0


class Renderer:
    """Mirrors the LCD's memory and emits only what has to change.

    The LCD holds 8 custom glyphs. They are assigned to slots on demand, so
    apps can use any icons as long as one frame has at most 8 different ones.
    """

    def __init__(self) -> None:
        self.slots: list[Glyph | None] = [None] * 8
        self.used = [0] * 8  # when each slot was last on screen
        self.clock = 0
        self.shown: list[int | None] = [None] * (COLS * ROWS)
        self.light = True  # what the backlight should be
        self.lit: bool | None = None

    def invalidate(self) -> None:
        """Forget what the LCD shows; the next frame repaints everything."""
        self.slots = [None] * 8
        self.shown = [None] * (COLS * ROWS)
        self.lit = None

    def _assign(self, cells: list[Cell]) -> tuple[list[int], bytearray]:
        out = bytearray()
        self.clock += 1
        needed = list(dict.fromkeys(c for c in cells if isinstance(c, bytes)))
        for glyph in needed:
            if glyph in self.slots:
                self.used[self.slots.index(glyph)] = self.clock
        for glyph in needed:
            if glyph in self.slots:
                continue
            slot = min(range(8), key=lambda s: (self.slots[s] is not None, self.used[s]))
            if self.slots[slot] is not None and self.used[slot] == self.clock:
                break  # more than 8 glyphs: the rest show as '?'
            self.slots[slot], self.used[slot] = glyph, self.clock
            # The top 3 bits are ignored; setting one keeps rows from looking
            # like commands.
            out += bytes([INSN, 0x40 | slot << 3]) + bytes(row | 0x20 for row in glyph)
        codes = [
            c if isinstance(c, int) else self.slots.index(c) if c in self.slots else 0x3F
            for c in cells
        ]
        return codes, out

    def render(self, cells: list[Cell]) -> bytes:
        full = self.shown[0] is None
        codes, out = self._assign(cells)
        if full:
            out = bytearray([INIT]) + out
        if self.lit != self.light:
            out.append(LIGHT if self.light else DARK)
            self.lit = self.light
        for row in range(ROWS):
            line = range(row * COLS, (row + 1) * COLS)
            changed = [i for i in line if codes[i] != self.shown[i]]
            if changed:
                # One run per row: moving the cursor costs as much as 2 cells.
                first, last = changed[0], changed[-1]
                out += bytes([INSN, 0x80 | row * 0x40 | first % COLS])
                out += bytes(codes[first : last + 1])
        self.shown = list(codes)
        return bytes(out)
