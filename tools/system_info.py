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
    raise NotImplementedError
