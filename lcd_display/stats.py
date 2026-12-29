"""CPU and memory use from /proc."""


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
