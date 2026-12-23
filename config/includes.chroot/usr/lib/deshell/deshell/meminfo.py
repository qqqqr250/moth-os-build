"""Memory, swap, zram and per-process RSS readers for the panel indicator.

Pure standard-library code (no GTK) so parsing, pressure thresholds and text
formatting are easy to test with fixtures.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

MEMINFO_PATH = "/proc/meminfo"
PROC_PATH = "/proc"
SYS_BLOCK_PATH = "/sys/block"
DEFAULT_EARLYOOM = "/etc/default/earlyoom"

# Pressure thresholds as percent of RAM still available. Below these the panel
# indicator changes colour: amber when memory runs low, red when it is nearly
# exhausted (earlyoom is configured to kill at 5% free and 5% swap).
AVAILABLE_WARN = 20
AVAILABLE_HOT = 10

PRESSURE_OK = "ok"
PRESSURE_WARN = "warn"
PRESSURE_HOT = "hot"

_KIB = 1024
_MIB = 1024 * _KIB
_GIB = 1024 * _MIB


def human_bytes(value: float) -> str:
    value = max(0.0, float(value))
    if value >= 100 * _GIB:
        return f"{value / _GIB:.0f} GB"
    if value >= _GIB:
        return f"{value / _GIB:.1f} GB"
    if value >= _MIB:
        return f"{value / _MIB:.0f} MB"
    if value >= _KIB:
        return f"{value / _KIB:.0f} KB"
    return f"{int(value)} B"


def human_kb(kb: int) -> str:
    return human_bytes(max(0, int(kb)) * 1024)


@dataclass(frozen=True)
class MemoryState:
    total_kb: int
    available_kb: int
    free_kb: int
    swap_total_kb: int = 0
    swap_free_kb: int = 0
    zram_name: str = ""
    zram_orig_bytes: int = 0
    zram_compr_bytes: int = 0
    zram_mem_bytes: int = 0

    @property
    def used_kb(self) -> int:
        return max(0, self.total_kb - self.available_kb)

    @property
    def used_percent(self) -> int:
        if self.total_kb <= 0:
            return 0
        return min(100, int((self.used_kb * 100 + self.total_kb // 2) // self.total_kb))

    @property
    def available_percent(self) -> int:
        if self.total_kb <= 0:
            return 0
        return min(100, int(self.available_kb * 100 // self.total_kb))

    @property
    def swap_used_kb(self) -> int:
        return max(0, self.swap_total_kb - self.swap_free_kb)

    @property
    def zram_ratio(self) -> float | None:
        if not self.zram_name or self.zram_compr_bytes <= 0:
            return None
        return self.zram_orig_bytes / self.zram_compr_bytes

    @property
    def zram_saved_bytes(self) -> int:
        return max(0, self.zram_orig_bytes - self.zram_compr_bytes)


@dataclass(frozen=True)
class ProcMem:
    pid: int
    rss_kb: int
    name: str


def parse_meminfo(text: str) -> MemoryState | None:
    values: dict[str, int] = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, rest = line.split(":", 1)
        parts = rest.split()
        if not parts:
            continue
        try:
            values[key.strip()] = int(parts[0])
        except ValueError:
            continue
    total = values.get("MemTotal")
    if total is None:
        return None
    free = values.get("MemFree", 0)
    available = values.get("MemAvailable")
    if available is None:
        available = free + values.get("Buffers", 0) + values.get("Cached", 0)
    return MemoryState(
        total_kb=total,
        available_kb=max(0, min(total, available)),
        free_kb=free,
        swap_total_kb=values.get("SwapTotal", 0),
        swap_free_kb=values.get("SwapFree", 0),
    )


def parse_mm_stat(text: str) -> tuple[int, int, int] | None:
    """Parse zram mm_stat: returns (orig_bytes, compr_bytes, mem_used_bytes)."""
    try:
        nums = [int(part) for part in text.split()[:3]]
    except ValueError:
        return None
    if len(nums) < 2:
        return None
    if len(nums) == 2:
        nums.append(0)
    return nums[0], nums[1], nums[2]


def read_zram(sys_block: str | Path = SYS_BLOCK_PATH) -> tuple[str, int, int, int] | None:
    root = Path(sys_block)
    try:
        names = sorted(
            entry.name for entry in root.iterdir() if entry.name.startswith("zram")
        )
    except OSError:
        return None
    for name in names:
        try:
            text = (root / name / "mm_stat").read_text(encoding="utf-8")
        except OSError:
            continue
        parsed = parse_mm_stat(text)
        if parsed is not None:
            return name, parsed[0], parsed[1], parsed[2]
    return None


def read_memory(
    meminfo_path: str | Path = MEMINFO_PATH, sys_block: str | Path = SYS_BLOCK_PATH
) -> MemoryState | None:
    try:
        text = Path(meminfo_path).read_text(encoding="utf-8")
    except OSError:
        return None
    state = parse_meminfo(text)
    if state is None:
        return None
    zram = read_zram(sys_block)
    if zram is None:
        return state
    return MemoryState(
        total_kb=state.total_kb,
        available_kb=state.available_kb,
        free_kb=state.free_kb,
        swap_total_kb=state.swap_total_kb,
        swap_free_kb=state.swap_free_kb,
        zram_name=zram[0],
        zram_orig_bytes=zram[1],
        zram_compr_bytes=zram[2],
        zram_mem_bytes=zram[3],
    )


def pressure(state: MemoryState) -> str:
    if state.total_kb <= 0:
        return PRESSURE_OK
    free_pct = state.available_percent
    if free_pct < AVAILABLE_HOT:
        return PRESSURE_HOT
    if free_pct < AVAILABLE_WARN:
        return PRESSURE_WARN
    return PRESSURE_OK


def indicator_text(state: MemoryState) -> str:
    ratio = state.zram_ratio
    zram = f"{ratio:.1f}x" if ratio is not None else "-"
    return f"mem {state.used_percent}% z{zram}"


def zram_line(state: MemoryState) -> str:
    if not state.zram_name:
        return "zram: not active"
    ratio = state.zram_ratio
    ratio_text = f"{ratio:.1f}x" if ratio is not None else "empty"
    return (
        f"{state.zram_name}: {ratio_text} compression, "
        f"{human_bytes(state.zram_orig_bytes)} -> {human_bytes(state.zram_compr_bytes)} "
        f"(saved {human_bytes(state.zram_saved_bytes)})"
    )


def earlyoom_line(running: bool | None, args: str = "") -> str:
    if running is None:
        return ""
    shown = args.strip() if args.strip() else "defaults"
    return f"earlyoom: {'running' if running else 'not running'} ({shown})"


def summary_line(state: MemoryState) -> str:
    return (
        f"{human_kb(state.used_kb)} used of {human_kb(state.total_kb)} "
        f"- {human_kb(state.available_kb)} available ({state.available_percent}%)"
    )


def bar_text(state: MemoryState, cells: int = 24) -> str:
    filled = min(cells, max(0, (state.used_percent * cells + 50) // 100))
    return f"[{'#' * filled}{'-' * (cells - filled)}] {state.used_percent}%"


def detail_lines(
    state: MemoryState, earlyoom_running: bool | None = None, earlyoom_args: str = ""
) -> list[str]:
    lines = [zram_line(state)]
    eo = earlyoom_line(earlyoom_running, earlyoom_args)
    if eo:
        lines.append(eo)
    if state.swap_total_kb > 0:
        lines.append(
            f"swap: {human_kb(state.swap_used_kb)} used of {human_kb(state.swap_total_kb)}"
        )
    return lines


def tooltip(
    state: MemoryState, earlyoom_running: bool | None = None, earlyoom_args: str = ""
) -> str:
    level = pressure(state)
    level_text = {
        PRESSURE_OK: "ok",
        PRESSURE_WARN: "low - close something or free page cache",
        PRESSURE_HOT: "critical - earlyoom may kill a process",
    }[level]
    lines = [
        f"Memory {state.used_percent}% used, {state.available_percent}% available ({level_text})",
        f"Safe threshold: amber below {AVAILABLE_WARN}% available, red below {AVAILABLE_HOT}%",
    ]
    lines.extend(detail_lines(state, earlyoom_running, earlyoom_args))
    lines.append("Click: top memory processes and Free Page Cache")
    return "\n".join(lines)


def read_earlyoom_args(path: str | Path = DEFAULT_EARLYOOM) -> str:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return ""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("EARLYOOM_ARGS="):
            value = line.split("=", 1)[1].strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            return value.strip()
    return ""


def _proc_name(entry: Path) -> str:
    try:
        raw = (entry / "cmdline").read_bytes()
    except OSError:
        raw = b""
    parts = [part.decode("utf-8", "replace") for part in raw.split(b"\0") if part]
    if parts:
        return " ".join(parts).strip()
    try:
        return (entry / "comm").read_text(encoding="utf-8").strip() or "?"
    except OSError:
        return "?"


def top_processes(proc_root: str | Path = PROC_PATH, limit: int = 5) -> list[ProcMem]:
    root = Path(proc_root)
    found: list[ProcMem] = []
    try:
        entries = list(root.iterdir())
    except OSError:
        return found
    for entry in entries:
        if not entry.name.isdigit():
            continue
        try:
            status = (entry / "status").read_text(encoding="utf-8")
        except OSError:
            continue
        rss_kb: int | None = None
        for line in status.splitlines():
            if line.startswith("VmRSS:"):
                parts = line.split(":", 1)[1].split()
                if parts:
                    try:
                        rss_kb = int(parts[0])
                    except ValueError:
                        rss_kb = None
                break
        if not rss_kb:
            continue
        found.append(ProcMem(pid=int(entry.name), rss_kb=rss_kb, name=_proc_name(entry)))
    found.sort(key=lambda p: (-p.rss_kb, p.pid))
    return found[: max(0, limit)]


def format_processes(processes: list[ProcMem], max_name: int = 40) -> str:
    if not processes:
        return "(no processes visible)"
    lines = [f"{'PID':>7}  {'RSS':>9}  COMMAND"]
    for proc in processes:
        name = proc.name if len(proc.name) <= max_name else proc.name[: max_name - 3] + "..."
        lines.append(f"{proc.pid:>7}  {human_kb(proc.rss_kb):>9}  {name}")
    return "\n".join(lines)
