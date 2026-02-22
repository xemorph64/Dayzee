"""
tools/system_info.py — Query system hardware and resource usage.

Tools provided:
    get_system_info (Tier.LOW) — Snapshot of CPU, RAM, disk, and GPU usage.

Dependencies:
    psutil      (pip install psutil)
    pynvml      (pip install pynvml)   — optional, GPU metrics only
"""

from __future__ import annotations

from tools.registry import Tier, tool


@tool(
    description=(
        "Return a snapshot of current system resource usage: "
        "CPU usage (%), RAM usage (total/used/free), disk usage for C:, "
        "and GPU VRAM usage if an NVIDIA GPU is available."
    ),
    tier=Tier.LOW,
)
def get_system_info() -> str:
    """Collect and return current CPU, RAM, disk, and GPU metrics.

    Uses psutil for CPU/RAM/disk and pynvml for NVIDIA GPU stats.
    If pynvml is not installed or no NVIDIA GPU is present, the GPU
    section is omitted gracefully.

    Returns:
        A formatted multi-line string with all available metrics,
        or an error string if psutil is not installed.
    """
    try:
        import psutil
    except ImportError:
        return "Error: psutil is not installed. Run: pip install psutil"

    lines: list[str] = []

    # CPU
    cpu_pct = psutil.cpu_percent(interval=0.2)
    cpu_count = psutil.cpu_count(logical=True)
    lines.append(f"CPU:  {cpu_pct:.1f}% used  ({cpu_count} logical cores)")

    # RAM
    vm = psutil.virtual_memory()
    lines.append(
        f"RAM:  {_fmt(vm.used)} / {_fmt(vm.total)} used  "
        f"({100 - vm.percent:.1f}% free)"
    )

    # Disk — C:\ on Windows, / on Linux
    import platform
    disk_root = "C:\\" if platform.system() == "Windows" else "/"
    try:
        disk = psutil.disk_usage(disk_root)
        lines.append(
            f"Disk: {_fmt(disk.used)} / {_fmt(disk.total)} used  "
            f"({disk.free / disk.total * 100:.1f}% free)  [{disk_root}]"
        )
    except (PermissionError, FileNotFoundError):
        lines.append("Disk: unavailable")

    # GPU — NVIDIA only via pynvml
    try:
        import pynvml
        pynvml.nvmlInit()
        count = pynvml.nvmlDeviceGetCount()
        for i in range(count):
            handle = pynvml.nvmlDeviceGetHandleByIndex(i)
            name_bytes = pynvml.nvmlDeviceGetName(handle)
            gpu_name = name_bytes.decode() if isinstance(name_bytes, bytes) else name_bytes
            mem = pynvml.nvmlDeviceGetMemoryInfo(handle)
            util = pynvml.nvmlDeviceGetUtilizationRates(handle)
            lines.append(
                f"GPU{i}: {gpu_name}  "
                f"VRAM {_fmt(mem.used)} / {_fmt(mem.total)}  "
                f"util {util.gpu}%"
            )
        pynvml.nvmlShutdown()
    except Exception:  # noqa: BLE001  # pynvml missing, no GPU, or driver error
        lines.append("GPU:  unavailable (pynvml not installed or no NVIDIA GPU)")

    return "\n".join(lines)


def _fmt(bytes_: int) -> str:
    """Format a byte count as a human-readable string (GB or MB)."""
    gb = bytes_ / (1024 ** 3)
    if gb >= 1:
        return f"{gb:.2f} GB"
    mb = bytes_ / (1024 ** 2)
    return f"{mb:.1f} MB"
