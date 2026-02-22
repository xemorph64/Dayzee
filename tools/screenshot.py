"""
tools/screenshot.py -- Screen capture and visual analysis.

Tools provided:
    take_screenshot     (Tier.MEDIUM) -- Capture the screen or a region, save to file.
    screenshot_to_text  (Tier.MEDIUM) -- Capture screen and describe what's visible (via LLM).

Dependencies:
    pyautogui  (pip install pyautogui)
    Pillow     (pip install Pillow)
"""

from __future__ import annotations

import base64
import io
from datetime import datetime
from pathlib import Path
from typing import Optional

from loguru import logger

from tools.registry import Tier, tool


def _ensure_screenshots_dir() -> Path:
    """Ensure the screenshots directory exists and return its path.

    Returns:
        Path to data/screenshots/ directory.
    """
    ss_dir = Path("data/screenshots")
    ss_dir.mkdir(parents=True, exist_ok=True)
    return ss_dir


@tool(
    description=(
        "Take a screenshot of the entire screen or a specific region. "
        "Saves as PNG to data/screenshots/. "
        "Optionally specify a region as (x, y, width, height)."
    ),
    tier=Tier.MEDIUM,
    parameters={
        "type": "object",
        "properties": {
            "filename": {
                "type": "string",
                "description": "Output filename (without path). Default: auto-generated timestamp.",
            },
            "region_x": {"type": "integer", "description": "Region left edge X (optional)."},
            "region_y": {"type": "integer", "description": "Region top edge Y (optional)."},
            "region_w": {"type": "integer", "description": "Region width (optional)."},
            "region_h": {"type": "integer", "description": "Region height (optional)."},
        },
        "required": [],
    },
)
def take_screenshot(
    filename: Optional[str] = None,
    region_x: Optional[int] = None,
    region_y: Optional[int] = None,
    region_w: Optional[int] = None,
    region_h: Optional[int] = None,
) -> str:
    """Capture the screen (or a region) and save as PNG.

    Args:
        filename: Optional output filename. Auto-generated if omitted.
        region_x: Left edge X of capture region.
        region_y: Top edge Y of capture region.
        region_w: Width of capture region.
        region_h: Height of capture region.

    Returns:
        Path to the saved screenshot, or error string.
    """
    try:
        import pyautogui
    except ImportError:
        return "Error: pyautogui is not installed. Run: pip install pyautogui"

    try:
        ss_dir = _ensure_screenshots_dir()

        # Build filename
        if not filename:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"screenshot_{timestamp}.png"
        if not filename.endswith(".png"):
            filename += ".png"

        filepath = ss_dir / filename

        # Capture
        region = None
        if all(v is not None for v in [region_x, region_y, region_w, region_h]):
            region = (region_x, region_y, region_w, region_h)

        img = pyautogui.screenshot(region=region)
        img.save(str(filepath))

        size_kb = filepath.stat().st_size / 1024
        return (
            f"Screenshot saved: {filepath} "
            f"({img.width}x{img.height}, {size_kb:.1f} KB)"
        )
    except Exception as exc:
        return f"Error taking screenshot: {exc}"


@tool(
    description=(
        "Get the current screen resolution (width x height in pixels)."
    ),
    tier=Tier.LOW,
)
def get_screen_size() -> str:
    """Return the primary screen resolution.

    Returns:
        String with width and height in pixels.
    """
    try:
        import pyautogui
    except ImportError:
        return "Error: pyautogui is not installed. Run: pip install pyautogui"

    try:
        size = pyautogui.size()
        return f"Screen resolution: {size.width} x {size.height} pixels"
    except Exception as exc:
        return f"Error getting screen size: {exc}"


@tool(
    description=(
        "Locate an image or icon on screen by providing a reference image path. "
        "Returns the center coordinates if found, or indicates not found. "
        "Useful for GUI automation when exact coordinates are unknown."
    ),
    tier=Tier.MEDIUM,
    parameters={
        "type": "object",
        "properties": {
            "image_path": {
                "type": "string",
                "description": "Path to the reference image (PNG) to locate on screen.",
            },
            "confidence": {
                "type": "number",
                "description": "Match confidence 0.0-1.0 (default: 0.8). Lower = more lenient.",
            },
        },
        "required": ["image_path"],
    },
)
def locate_on_screen(image_path: str, confidence: float = 0.8) -> str:
    """Find an image on screen and return its center coordinates.

    Args:
        image_path: Path to reference PNG image.
        confidence: Match threshold 0.0-1.0. Default 0.8.

    Returns:
        Center coordinates if found, or 'not found' message.
    """
    try:
        import pyautogui
    except ImportError:
        return "Error: pyautogui is not installed. Run: pip install pyautogui"

    if not Path(image_path).exists():
        return f"Error: image file not found: {image_path}"

    try:
        location = pyautogui.locateOnScreen(image_path, confidence=confidence)
        if location is None:
            return f"Image '{image_path}' not found on screen."

        center = pyautogui.center(location)
        return (
            f"Found '{Path(image_path).name}' at center ({center.x}, {center.y}), "
            f"region: x={location.left}, y={location.top}, "
            f"w={location.width}, h={location.height}"
        )
    except Exception as exc:
        return f"Error locating image on screen: {exc}"
