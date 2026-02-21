# Component: Device Control Stack

> *Layered Windows automation — accessibility API first, pixel automation as last resort.*

---

## Architecture

Dayzee interacts with Windows through four stacked layers, attempted in order from most reliable to least:

```
Layer 1: pywinauto (Windows Accessibility API)
    → Find UI elements by name, role, class — most reliable, fastest
    → Works for: most native Windows apps, file dialogs, system UIs

Layer 2: pywin32 / win32api
    → Direct Windows API — window management, message sending
    → Works for: window focus, minimize/maximize, keyboard shortcuts

Layer 3: PowerShell via subprocess
    → Shell commands — system operations, file management, process control
    → Works for: file ops, process management, registry, network, services
    → Never uses shell=True (injection risk); always explicit arg list

Layer 4: pyautogui
    → Pixel/image-based — click coordinates, keyboard simulation
    → Last resort when no accessibility API exists (games, old software)
    → Fragile — avoids unless necessary

Layer 5: Windows COM (win32com)
    → Office automation — Outlook, Excel, Word
    → More reliable than scraping Office app UIs
```

---

## System Monitoring

Proactive awareness of machine health:

```python
# psutil: CPU, RAM, disk, processes
import psutil
cpu_temp = psutil.sensors_temperatures()  # Win: may need wmi
ram_pct = psutil.virtual_memory().percent
disk_usage = psutil.disk_usage('C:/').percent

# pynvml: GPU-specific monitoring
import pynvml
pynvml.nvmlInit()
handle = pynvml.nvmlDeviceGetHandleByIndex(0)
gpu_temp = pynvml.nvmlDeviceGetTemperature(handle, pynvml.NVML_TEMPERATURE_GPU)
vram_used = pynvml.nvmlDeviceGetMemoryInfo(handle).used
```

Proactive alerts (when Dayzee is always-on):
- CPU > 90% for > 30s → notify
- GPU temp > 85°C → notify
- RAM > 85% → notify
- Disk < 5 GB free → notify

---

## Tool Registry Examples

### Tier 0 (No Auth)
```python
"open_application"     → pywinauto.Application().start(app_name)
"get_system_info"      → psutil + pynvml stats
"list_directory"       → os.listdir() with safe path validation
"search_web"           → DuckDuckGo API or local SearXNG
"play_pause_media"     → win32api media key simulation
"take_screenshot"      → PIL.ImageGrab.grab()
```

### Tier 1 (Logged)
```python
"create_file"          → open(path, 'w') with dir allowlist check
"run_code_sandbox"     → subprocess in isolated temp dir, timeout 30s
"add_calendar_event"   → CalDAV or Google Calendar API
```

### Tier 2 (Confirm)
```python
"delete_file"          → show files first, require explicit confirm
"move_file"            → show source + dest, confirm
"send_email"           → show full draft, confirm
"run_powershell"       → show command, confirm
"install_package"      → show package + source, confirm
```

### Tier 3 (Auth)
```python
"access_credential"    → keyring.get_password(), PIN+TOTP required
"modify_registry"      → show exact key+value, MFA required
"bulk_file_operation"  → show full file list + counts, MFA required
"modify_dayzee_code"   → show diff, MFA required (goes to self-improvement module)
"network_change"       → show current + proposed config, MFA required
```

---

## Protected Paths

Paths Dayzee will never touch without explicit MFA:
```python
PROTECTED_PATHS = [
    "C:/Windows",
    "C:/Program Files",
    os.environ.get("APPDATA"),       # user app data
    os.environ.get("USERPROFILE") + "/.ssh",
    os.environ.get("USERPROFILE") + "/.gnupg",
    # dayzee's own security module:
    PROJECT_ROOT / "security",
]
```

---

## Path Traversal Prevention

All file tool handlers run paths through a sanitization function:

```python
def safe_path(user_provided: str, allowed_roots: list[Path]) -> Path:
    """Resolve and validate path is within an allowed root."""
    resolved = Path(user_provided).resolve()
    if not any(resolved.is_relative_to(root) for root in allowed_roots):
        raise PermissionError(f"Path {resolved} is outside allowed directories")
    return resolved
```

---

*Component status: 🟡 Designed — implementation in Phase 1 (basic tools) + Phase 5 (full suite)*
*Last updated: February 2026*
