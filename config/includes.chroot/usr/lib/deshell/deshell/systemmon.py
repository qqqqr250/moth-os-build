"""System monitor probes for the panel ``system`` module (no GTK imports).

Reads CPU usage from ``/proc/stat``, network byte counters from
``/proc/net/dev``, load average from ``/proc/loadavg`` and temperatures from
``/sys/class/thermal`` / ``/sys/class/hwmon``. Every reader takes an optional
root path so the parsers can be unit-tested with fixtures.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)

PROC = "/proc"
SYS = "/sys"


# -- CPU -------------------------------------------------------------------

def read_cpu_times(proc: str | os.PathLike = PROC) -> tuple[int, int] | None:
    """Return ``(busy, total)`` jiffies from the first ``cpu`` line."""
    try:
        with open(Path(proc) / "stat", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if line.startswith("cpu "):
                    parts = [int(value) for value in line.split()[1:]]
                    if len(parts) < 4:
                        return None
                    idle = parts[3] + (parts[4] if len(parts) > 4 else 0)
                    total = sum(parts)
                    return total - idle, total
    except (OSError, ValueError):
        return None
    return None


def cpu_percent(prev: tuple[int, int] | None, cur: tuple[int, int] | None) -> int | None:
    if prev is None or cur is None:
        return None
    busy = cur[0] - prev[0]
    total = cur[1] - prev[1]
    if total <= 0:
        return 0
    return max(0, min(100, round(100.0 * busy / total)))


def read_loadavg(proc: str | os.PathLike = PROC) -> tuple[float, float, float] | None:
    try:
        text = (Path(proc) / "loadavg").read_text(encoding="utf-8")
        parts = text.split()
        return float(parts[0]), float(parts[1]), float(parts[2])
    except (OSError, ValueError, IndexError):
        return None


# -- network ---------------------------------------------------------------

def read_net_bytes(proc: str | os.PathLike = PROC) -> tuple[int, int] | None:
    """Return ``(rx_bytes, tx_bytes)`` summed over all non-loopback interfaces."""
    try:
        lines = (Path(proc) / "net" / "dev").read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    rx_total = 0
    tx_total = 0
    for line in lines[2:]:
        if ":" not in line:
            continue
        name, _, rest = line.partition(":")
        if name.strip() == "lo":
            continue
        fields = rest.split()
        if len(fields) < 9:
            continue
        try:
            rx_total += int(fields[0])
            tx_total += int(fields[8])
        except ValueError:
            continue
    return rx_total, tx_total


def net_rate(
    prev: tuple[int, int] | None,
    cur: tuple[int, int] | None,
    elapsed: float,
) -> tuple[float, float] | None:
    """Return ``(rx_bytes_per_s, tx_bytes_per_s)`` between two samples."""
    if prev is None or cur is None or elapsed <= 0:
        return None
    rx = max(0, cur[0] - prev[0]) / elapsed
    tx = max(0, cur[1] - prev[1]) / elapsed
    return rx, tx


def human_rate(bytes_per_s: float) -> str:
    value = float(max(0.0, bytes_per_s))
    for unit in ("B/s", "KiB/s", "MiB/s", "GiB/s"):
        if value < 1024 or unit == "GiB/s":
            if unit == "B/s":
                return f"{value:.0f} {unit}"
            return f"{value:.1f} {unit}"
        value /= 1024.0
    return f"{bytes_per_s:.0f} B/s"


# -- temperature -----------------------------------------------------------

def _read_millidegree(path: Path) -> float | None:
    try:
        raw = path.read_text(encoding="utf-8").strip()
        value = float(raw)
    except (OSError, ValueError):
        return None
    if abs(value) > 1000:  # millidegrees
        value /= 1000.0
    if value < -50 or value > 200:
        return None
    return value


def read_temperature(sys_root: str | os.PathLike = SYS) -> float | None:
    """Return the highest readable temperature in degrees Celsius, or None."""
    root = Path(sys_root)
    readings: list[float] = []
    thermal = root / "class" / "thermal"
    try:
        for zone in sorted(thermal.glob("thermal_zone*")):
            value = _read_millidegree(zone / "temp")
            if value is not None:
                readings.append(value)
    except OSError:
        pass
    hwmon = root / "class" / "hwmon"
    try:
        for sensor in sorted(hwmon.glob("hwmon*")):
            for temp in sorted(sensor.glob("temp*_input")):
                value = _read_millidegree(temp)
                if value is not None:
                    readings.append(value)
    except OSError:
        pass
    return max(readings) if readings else None


def read_uptime(proc: str | os.PathLike = PROC) -> int | None:
    try:
        return int(float((Path(proc) / "uptime").read_text(encoding="utf-8").split()[0]))
    except (OSError, ValueError, IndexError):
        return None


def format_uptime(seconds: int) -> str:
    days, rest = divmod(max(0, int(seconds)), 86400)
    hours, rest = divmod(rest, 3600)
    minutes = rest // 60
    if days:
        return f"{days}d {hours}h {minutes}m"
    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


def format_temp(value: float | None) -> str:
    if value is None:
        return "--"
    return f"{value:.0f}\u00b0C"
