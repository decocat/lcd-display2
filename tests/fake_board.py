"""firmware/src/main.cpp and an HD44780, on a pseudo-terminal."""

import os
import pty
import threading
import tty


class FakeLcd:
    def __init__(self):
        self.history = []  # what was visible after each frame
        self.reset()

    def reset(self):
        self.ddram = [0x20] * 128
        self.cgram = [0] * 64
        self.address, self.in_cgram = 0, False
        self.light = self.want_light = self.argument = False

    def feed(self, data):
        """Process bytes from the PC and return the answer."""
        answer = b""
        for c in data:
            if self.argument:
                self.argument = False
                self.instruction(c)
            elif c == 0x10:
                self.argument = True
            elif c in (0x11, 0x12):
                self.want_light = c == 0x12
            elif c == 0x13:
                pass
            elif c == 0x14:
                self.light = self.want_light
                self.history.append(self.cells())
                answer += b"\x06"
            elif self.in_cgram:
                self.cgram[self.address % 64] = c & 0x1F
                self.address += 1
            else:
                self.ddram[self.address % 128] = c
                self.address += 1
        return answer

    def instruction(self, n):
        if n & 0x80:
            self.address, self.in_cgram = n & 0x7F, False
        elif n & 0x40:
            self.address, self.in_cgram = n & 0x3F, True
        elif n == 1:
            self.ddram = [0x20] * 128
            self.address, self.in_cgram = 0, False

    def cells(self):
        """What is visible: character codes, or the pixels of a glyph."""
        codes = self.ddram[:16] + self.ddram[64:80]
        return [bytes(self.cgram[(c & 7) * 8 :][:8]) if c < 16 else c for c in codes]

    def text(self):
        chars = "".join(chr(c) if isinstance(c, int) else "\u25a1" for c in self.cells())
        return chars[:16], chars[16:]


class FakeBoard(FakeLcd):
    def __init__(self):
        super().__init__()
        self.master, self.slave = pty.openpty()
        tty.setraw(self.slave)
        self.path = os.ttyname(self.slave)
        self.largest = 0
        self.mute = False
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                data = os.read(self.master, 4096)
            except OSError:
                return
            self.largest = max(self.largest, len(data))
            if not self.mute and (answer := self.feed(data)):
                os.write(self.master, answer)

    def reboot(self):
        self.reset()
        os.write(self.master, b"R")
