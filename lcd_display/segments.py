"""Characters two rows high and three columns wide, as on a digital watch."""

from .screen import COLS, Frame


def _bars(*lit: int) -> bytes:
    return bytes(0x1F if row in lit else 0 for row in range(8))


# The LCD holds 8 custom characters, so there cannot be more pieces than that.
_PIECES = {
    "[": bytes([0, *[0b00011] * 6, 0]),
    "]": bytes([0, *[0b11000] * 6, 0]),
    "-": _bars(0, 1),
    "=": _bars(0, 1, 7),
    "~": _bars(7),
    "_": _bars(6, 7),
    " ": 0x20,
}
_SHAPES = {
    "0": ("[-]", "[_]"), "1": ("  ]", "  ]"), "2": (" =]", "[_ "), "3": (" =]", " _]"),
    "4": ("[~]", "  ]"), "5": ("[= ", " _]"), "6": ("[= ", "[_]"), "7": (" -]", "  ]"),
    "8": ("[=]", "[_]"), "9": ("[=]", " _]"),
    "B": ("[~ ", "[_]"), "D": (" ~]", "[_]"), "E": ("[= ", "[_ "), "G": ("[- ", "[_]"),
    "H": ("[~]", "[ ]"), "L": ("[  ", "[_ "), "O": ("[-]", "[_]"), "Y": ("[~]", " _]"),
}


def write(frame: Frame, col: int, text: str) -> None:
    for i, char in enumerate(text):
        for row, pieces in enumerate(_SHAPES[char]):
            frame.put(row, col + 3 * i, [_PIECES[p] for p in pieces])


def animation(word: str, step: float, hold: float) -> list[tuple[Frame, float]]:
    """A word that appears letter by letter: frames, and how long each stays."""
    frames = []
    for length in range(1, len(word) + 1):
        frame = Frame()
        write(frame, (COLS - 3 * len(word)) // 2, word[:length])
        frames.append((frame, hold if length == len(word) else step))
    return frames
