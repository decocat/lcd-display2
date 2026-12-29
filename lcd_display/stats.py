"""CPU and memory use, and the CPU temperature."""

from pathlib import Path


class Cpu:
    """Percent busy since the previous call."""

    def __init__(self) -> None:
        self.last = self._read()

    @staticmethod
    def _read() -> tuple[int, int]:
        with open("/proc/stat") as f:
            times = [int(x) for x in f.readline().split()[1:9]]
        return sum(times), times[3] + times[4]  # idle + iowait

    def percent(self) -> float:
        total, idle = self._read()
        dt, di = total - self.last[0], idle - self.last[1]
        self.last = total, idle
        return max(0.0, 100 * (dt - di) / dt) if dt else 0.0


def memory() -> tuple[float, float]:
    """GiB used and total."""
    with open("/proc/meminfo") as f:
        info = {k: int(v.split()[0]) for k, v in (line.split(":") for line in f)}
    total = info["MemTotal"]
    return (total - info["MemAvailable"]) / 2**20, total / 2**20


def cpu_sensor(root: Path = Path("/sys/class/hwmon")) -> Path | None:
    """The file with the CPU's temperature."""
    for hwmon in sorted(root.glob("hwmon*")):
        try:
            name = (hwmon / "name").read_text().strip()
        except OSError:
            continue
        # The first one is the whole CPU on all of these.
        if name in ("zenpower", "k10temp", "coretemp") and (hwmon / "temp1_input").exists():
            return hwmon / "temp1_input"
    return None


def temperature(sensor: Path | None) -> float | None:
    """Degrees Celsius."""
    try:
        return int(sensor.read_text()) / 1000 if sensor else None
    except (OSError, ValueError):
        return None
