"""The serial connection to the board."""

import asyncio
import fcntl
import logging
import os
import termios
import time
import tty

from .screen import ACK, DARK, INSN, READY, SYNC, Cell, Renderer

log = logging.getLogger(__name__)

ACK_TIMEOUT = 1.0
RETRY = 2.0
REFRESH = 30.0  # repaint everything this often, in case of line noise
KEEPALIVE = 1.0  # the firmware turns the backlight off after 5 s of silence


def open_port(path: str) -> int:
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        fcntl.ioctl(fd, termios.TIOCEXCL)
        tty.setraw(fd)
        attrs = termios.tcgetattr(fd)
        attrs[2] = (attrs[2] | termios.CLOCAL | termios.CREAD) & ~termios.HUPCL
        attrs[4] = attrs[5] = termios.B115200
        termios.tcsetattr(fd, termios.TCSANOW, attrs)
        termios.tcflush(fd, termios.TCIOFLUSH)
    except BaseException:
        os.close(fd)
        raise
    return fd


class Link:
    """Sends frames, and reconnects and repaints whenever that is needed."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.fd: int | None = None
        self.renderer = Renderer()
        self.acked = asyncio.Event()
        self.answering: bool | None = None  # None: not known yet
        self.retry_at = 0.0
        self.last_error = ""
        self.last_send = self.last_full = 0.0

    def _connect(self) -> bool:
        if self.fd is not None:
            return True
        if time.monotonic() < self.retry_at:
            return False
        try:
            self.fd = open_port(self.path)
        except (OSError, termios.error) as e:
            self._disconnect(e)
            return False
        log.info("opened %s", self.path)
        self.last_error = ""
        self.answering = None
        self.renderer.invalidate()
        asyncio.get_running_loop().add_reader(self.fd, self._readable)
        return True

    def _disconnect(self, error: Exception | str) -> None:
        if str(error) != self.last_error:  # not again on every retry
            log.warning("%s: %s; retrying", self.path, error)
            self.last_error = str(error)
        self.close()
        self.retry_at = time.monotonic() + RETRY

    def close(self) -> None:
        if self.fd is not None:
            asyncio.get_running_loop().remove_reader(self.fd)
            try:  # only matters if something else has it open as well
                fcntl.ioctl(self.fd, termios.TIOCNXCL)
            except OSError:
                pass  # unplugged
            os.close(self.fd)
            self.fd = None
        self.answering = None

    def _readable(self) -> None:
        try:
            data = os.read(self.fd, 256)
        except BlockingIOError:
            return
        except OSError as e:
            return self._disconnect(e)
        if not data:
            return self._disconnect("unplugged")
        if READY in data:  # the board restarted
            self.renderer.invalidate()
        if ACK in data:
            self.acked.set()

    async def _send(self, data: bytes) -> bool:
        """Send, then wait until the board has processed it."""
        self.acked.clear()
        self.last_send = time.monotonic()
        try:
            os.write(self.fd, data + bytes([SYNC]))
        except OSError as e:
            self._disconnect(e)
            return False
        try:
            async with asyncio.timeout(ACK_TIMEOUT):
                await self.acked.wait()
        except TimeoutError:
            self.renderer.invalidate()
            if self.answering is not False and self.fd is not None:
                log.warning("no answer from the board; is the new firmware flashed?")
                self.answering = False
            return False
        if not self.answering:
            log.info("board is answering")
            self.answering = True
        return True

    async def show(self, cells: list[Cell]) -> None:
        if not self._connect():
            return
        now = time.monotonic()
        if now - self.last_full > REFRESH:
            self.renderer.invalidate()
            self.last_full = now
        data = self.renderer.render(cells)
        if data or now - self.last_send >= KEEPALIVE:
            await self._send(data)

    async def blank(self) -> None:
        if self.fd is not None:
            await self._send(bytes([INSN, 0x01, DARK]))
        self.close()
