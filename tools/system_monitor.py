"""
tools/system_monitor.py -- Proactive system monitoring and alerts.

Tools provided:
    monitor_system  (Tier.LOW)  -- Detailed system health snapshot with alerts.
    list_processes  (Tier.LOW)  -- List top processes by CPU or memory usage.
    get_battery     (Tier.LOW)  -- Battery status (if laptop).
    get_network     (Tier.LOW)  -- Network interface and traffic stats.

Dependencies:
    psutil  (pip install psutil)
"""

from __future__ import annotations

from typing import Optional

from tools.registry import Tier, tool


# ---------------------------------------------------------------------------
# Thresholds for health alerts
# ---------------------------------------------------------------------------

_THRESHOLDS = {
    "cpu_warn": 80.0,       # % CPU usage
    "cpu_crit": 95.0,
    "ram_warn": 85.0,       # % RAM usage
    "ram_crit": 95.0,
    "disk_warn": 85.0,      # % disk usage
    "disk_crit": 95.0,
    "gpu_vram_warn": 85.0,  # % VRAM usage
    "temp_warn": 80,        # degrees C
    "temp_crit": 95,
}


def _alert_level(value: float, warn: float, crit: float) -> str:
    """Return an alert icon based on value vs thresholds.

    Args:
        value: Current value.
        warn:  Warning threshold.
        crit:  Critical threshold.

    Returns:
        CRITICAL, WARNING, or OK string.
    """
    if value >= crit:
        return "[CRITICAL]"
    elif value >= warn:
        return "[WARNING]"
    return "[OK]"


def _fmt_bytes(b: int) -> str:
    """Format bytes as human-readable GB/MB string."""
    gb = b / (1024 ** 3)
    if gb >= 1:
        return f"{gb:.2f} GB"
    return f"{b / (1024 ** 2):.1f} MB"


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------

@tool(
    description=(
        "Comprehensive system health check with alerts. "
        "Shows CPU, RAM, disk, GPU, temperatures, and flags any metrics above warning thresholds. "
        "More detailed than get_system_info -- use this for monitoring and diagnostics."
    ),
    tier=Tier.LOW,
)
def monitor_system() -> str:
    """Detailed system health snapshot with threshold-based alerts.

    Checks CPU, RAM, disk, GPU VRAM, and temperatures against warning/critical
    thresholds and flags any issues.

    Returns:
        Multi-line formatted string with metrics and alert levels.
    """
    try:
        import psutil
    except ImportError:
        return "Error: psutil is not installed. Run: pip install psutil"

    lines: list[str] = ["=== System Health Monitor ===\n"]
    alerts: list[str] = []

    # CPU
    cpu_pct = psutil.cpu_percent(interval=0.5)
    cpu_count = psutil.cpu_count(logical=True)
    cpu_freq = psutil.cpu_freq()
    level = _alert_level(cpu_pct, _THRESHOLDS["cpu_warn"], _THRESHOLDS["cpu_crit"])
    lines.append(f"CPU:  {cpu_pct:.1f}%  ({cpu_count} cores")
    if cpu_freq:
        lines[-1] += f", {cpu_freq.current:.0f} MHz"
    lines[-1] += f")  {level}"
    if level != "[OK]":
        alerts.append(f"CPU at {cpu_pct:.1f}%")

    # Per-core CPU
    per_cpu = psutil.cpu_percent(interval=0, percpu=True)
    if per_cpu:
        hot_cores = [(i, pct) for i, pct in enumerate(per_cpu) if pct > _THRESHOLDS["cpu_warn"]]
        if hot_cores:
            cores_str = ", ".join(f"core{i}={pct:.0f}%" for i, pct in hot_cores)
            lines.append(f"      Hot cores: {cores_str}")

    # RAM
    vm = psutil.virtual_memory()
    ram_level = _alert_level(vm.percent, _THRESHOLDS["ram_warn"], _THRESHOLDS["ram_crit"])
    lines.append(
        f"RAM:  {_fmt_bytes(vm.used)} / {_fmt_bytes(vm.total)}  "
        f"({vm.percent:.1f}%)  {ram_level}"
    )
    if ram_level != "[OK]":
        alerts.append(f"RAM at {vm.percent:.1f}%")

    # Swap
    swap = psutil.swap_memory()
    if swap.total > 0:
        lines.append(f"Swap: {_fmt_bytes(swap.used)} / {_fmt_bytes(swap.total)}  ({swap.percent:.1f}%)")

    # Disk
    import platform
    disk_root = "C:\\" if platform.system() == "Windows" else "/"
    try:
        disk = psutil.disk_usage(disk_root)
        disk_level = _alert_level(disk.percent, _THRESHOLDS["disk_warn"], _THRESHOLDS["disk_crit"])
        lines.append(
            f"Disk: {_fmt_bytes(disk.used)} / {_fmt_bytes(disk.total)}  "
            f"({disk.percent:.1f}%)  {disk_level}  [{disk_root}]"
        )
        if disk_level != "[OK]":
            alerts.append(f"Disk at {disk.percent:.1f}%")
    except Exception:
        lines.append("Disk: unavailable")

    # Temperatures
    try:
        temps = psutil.sensors_temperatures()
        if temps:
            for chip, entries in temps.items():
                for entry in entries:
                    if entry.current and entry.current > 0:
                        t_level = _alert_level(entry.current, _THRESHOLDS["temp_warn"], _THRESHOLDS["temp_crit"])
                        label = entry.label or chip
                        lines.append(f"Temp: {label} = {entry.current:.0f}C  {t_level}")
                        if t_level != "[OK]":
                            alerts.append(f"{label} at {entry.current:.0f}C")
    except AttributeError:
        pass  # sensors_temperatures() not available on all platforms

    # GPU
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
            vram_pct = mem.used / mem.total * 100 if mem.total > 0 else 0
            vram_level = _alert_level(vram_pct, _THRESHOLDS["gpu_vram_warn"], 95)
            lines.append(
                f"GPU{i}: {gpu_name}  "
                f"VRAM {_fmt_bytes(mem.used)} / {_fmt_bytes(mem.total)} ({vram_pct:.0f}%)  "
                f"util {util.gpu}%  {vram_level}"
            )
            # GPU temp
            try:
                gpu_temp = pynvml.nvmlDeviceGetTemperature(handle, pynvml.NVML_TEMPERATURE_GPU)
                t_level = _alert_level(gpu_temp, _THRESHOLDS["temp_warn"], _THRESHOLDS["temp_crit"])
                lines.append(f"       GPU temp: {gpu_temp}C  {t_level}")
                if t_level != "[OK]":
                    alerts.append(f"GPU temp at {gpu_temp}C")
            except Exception:
                pass
            if vram_level != "[OK]":
                alerts.append(f"GPU VRAM at {vram_pct:.0f}%")
        pynvml.nvmlShutdown()
    except Exception:
        lines.append("GPU:  unavailable (pynvml not installed or no NVIDIA GPU)")

    # Uptime
    import time
    boot_time = psutil.boot_time()
    uptime_secs = time.time() - boot_time
    hours = int(uptime_secs // 3600)
    mins = int((uptime_secs % 3600) // 60)
    lines.append(f"\nUptime: {hours}h {mins}m")

    # Summary
    if alerts:
        lines.append(f"\n!! ALERTS: {', '.join(alerts)}")
    else:
        lines.append("\nAll systems nominal.")

    return "\n".join(lines)


@tool(
    description=(
        "List the top processes sorted by CPU or memory usage. "
        "Useful for finding what's consuming resources. "
        "Default: top 10 by memory."
    ),
    tier=Tier.LOW,
    parameters={
        "type": "object",
        "properties": {
            "sort_by": {
                "type": "string",
                "description": "Sort by 'cpu' or 'memory' (default: 'memory').",
            },
            "count": {
                "type": "integer",
                "description": "Number of processes to show (default: 10).",
            },
        },
        "required": [],
    },
)
def list_processes(sort_by: str = "memory", count: int = 10) -> str:
    """List top processes by resource usage.

    Args:
        sort_by: 'cpu' or 'memory'. Default 'memory'.
        count:   Number of processes to return. Default 10.

    Returns:
        Formatted table of top processes.
    """
    try:
        import psutil
    except ImportError:
        return "Error: psutil is not installed. Run: pip install psutil"

    try:
        procs = []
        for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_info"]):
            try:
                info = p.info
                mem_mb = info["memory_info"].rss / (1024 ** 2) if info["memory_info"] else 0
                procs.append({
                    "pid": info["pid"],
                    "name": info["name"] or "?",
                    "cpu": info["cpu_percent"] or 0,
                    "mem_mb": mem_mb,
                })
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        key = "mem_mb" if sort_by.lower() == "memory" else "cpu"
        procs.sort(key=lambda p: p[key], reverse=True)

        lines = [f"Top {min(count, len(procs))} processes by {sort_by}:\n"]
        lines.append(f"  {'PID':>7}  {'CPU%':>6}  {'MEM (MB)':>10}  Name")
        lines.append(f"  {'---':>7}  {'---':>6}  {'---':>10}  ---")
        for p in procs[:count]:
            lines.append(f"  {p['pid']:>7}  {p['cpu']:>5.1f}%  {p['mem_mb']:>9.1f}  {p['name']}")

        return "\n".join(lines)
    except Exception as exc:
        return f"Error listing processes: {exc}"


@tool(
    description=(
        "Get battery status including charge level, power source, and estimated time remaining. "
        "Returns 'no battery' on desktop PCs."
    ),
    tier=Tier.LOW,
)
def get_battery() -> str:
    """Return battery status information.

    Returns:
        Battery charge, plugged status, and estimated time remaining.
    """
    try:
        import psutil
    except ImportError:
        return "Error: psutil is not installed. Run: pip install psutil"

    try:
        battery = psutil.sensors_battery()
        if battery is None:
            return "No battery detected (desktop PC or unsupported platform)."

        plugged = "plugged in" if battery.power_plugged else "on battery"
        time_left = ""
        if battery.secsleft > 0 and not battery.power_plugged:
            hours = battery.secsleft // 3600
            mins = (battery.secsleft % 3600) // 60
            time_left = f", ~{hours}h {mins}m remaining"

        return f"Battery: {battery.percent:.0f}% ({plugged}{time_left})"
    except Exception as exc:
        return f"Error getting battery info: {exc}"


@tool(
    description=(
        "Get network interface information and traffic statistics. "
        "Shows active network adapters, IP addresses, and bytes sent/received."
    ),
    tier=Tier.LOW,
)
def get_network() -> str:
    """Return network interface info and traffic stats.

    Returns:
        Formatted string with network adapter details and I/O counters.
    """
    try:
        import psutil
    except ImportError:
        return "Error: psutil is not installed. Run: pip install psutil"

    try:
        lines: list[str] = ["Network Interfaces:\n"]

        # Interface addresses
        addrs = psutil.net_if_addrs()
        stats = psutil.net_if_stats()

        for iface, addr_list in addrs.items():
            iface_stats = stats.get(iface)
            if iface_stats and not iface_stats.isup:
                continue  # Skip down interfaces

            ipv4 = next((a.address for a in addr_list if a.family.name == "AF_INET"), None)
            if ipv4:
                speed = f"{iface_stats.speed} Mbps" if iface_stats and iface_stats.speed > 0 else ""
                lines.append(f"  {iface}: {ipv4}  {speed}".rstrip())

        # Traffic counters
        io = psutil.net_io_counters()
        lines.append(f"\nTraffic (session):")
        lines.append(f"  Sent:     {_fmt_bytes(io.bytes_sent)}")
        lines.append(f"  Received: {_fmt_bytes(io.bytes_recv)}")
        lines.append(f"  Packets:  {io.packets_sent} sent, {io.packets_recv} recv")

        if io.errin + io.errout > 0:
            lines.append(f"  Errors:   {io.errin} in, {io.errout} out")

        return "\n".join(lines)
    except Exception as exc:
        return f"Error getting network info: {exc}"
