"""
core/self_model.py — Dayzee's living self-model document.

Maintains a structured markdown file (``data/self_model.md``) that describes
Dayzee's current capabilities, known weaknesses, user preferences, and
improvement history.  The reflection cycle reads and updates this file.

The self-model is:
  - Machine-readable (structured markdown with YAML frontmatter)
  - Injected into the system prompt when Dayzee is reasoning about itself
  - Updated by the reflection cycle with human approval
  - Version-controlled via git

Usage:
    from core.self_model import SelfModel

    model = SelfModel(cfg)
    print(model.summary())                # one-paragraph summary
    model.add_strength("Good at Python code generation")
    model.add_weakness("Too verbose on simple questions")
    model.log_improvement("Reduced chat temperature from 0.7 to 0.5")
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Optional

from loguru import logger

from core.config import DayzeeConfig


# Default self-model template
_DEFAULT_TEMPLATE = """# Dayzee — Self Model
> A living document describing Dayzee's current capabilities, weaknesses,
> and user preferences. Updated by the reflection cycle.
> **Last updated:** {date}

---

## Strengths
- Fast Python code generation using qwen2.5-coder:7b
- Reliable tool-call JSON formatting with qwen3:8b
- Local-first — all inference runs on local hardware

## Weaknesses
- Can be verbose on simple questions (thinking mode overhead)
- Limited to 6GB VRAM — cannot run models larger than ~14B efficiently
- No wake word detection yet (stub only)

## User Preferences
> Auto-populated from observed patterns and explicit feedback.
- (No preferences recorded yet)

## Response Style
- Default: concise and direct
- Code: include comments and type hints
- Explanations: use examples when possible

## Improvement History
> Chronological log of self-modifications and tuning changes.
| Date | Change | Outcome |
|------|--------|---------|
| {date} | Initial self-model created | Baseline established |

## Performance Notes
- qwen3:8b: 23.4 t/s (High Performance power plan required)
- qwen3:14b: 4.9/7.6 t/s (hybrid GPU+CPU offload)
- qwen2.5-coder:7b: 26.1 t/s
- Feedback ratio: (no data yet)
"""


class SelfModel:
    """Manages Dayzee's living self-model document.

    The self-model is a markdown file stored at ``data/self_model.md``.
    It is structured with headings for strengths, weaknesses, preferences,
    and improvement history.

    Attributes:
        config:    Root DayzeeConfig.
        file_path: Path to the self-model markdown file.
    """

    def __init__(self, config: DayzeeConfig) -> None:
        """Load or create the self-model document.

        Args:
            config: Loaded DayzeeConfig.
        """
        self.config = config
        self.file_path: Path = config.paths.data_dir / "self_model.md"
        self._ensure_exists()
        logger.debug("SelfModel ready | path={}", self.file_path)

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def read(self) -> str:
        """Read the full self-model document.

        Returns:
            The complete markdown text of the self-model.
        """
        return self.file_path.read_text(encoding="utf-8")

    def summary(self) -> str:
        """Return a compact summary for injection into the system prompt.

        Extracts strengths, weaknesses, and response style sections,
        trimmed to fit within ~500 tokens.

        Returns:
            A condensed multi-line summary string.
        """
        content = self.read()
        sections: list[str] = []

        for heading in ("Strengths", "Weaknesses", "User Preferences", "Response Style"):
            section = self._extract_section(content, heading)
            if section:
                sections.append(f"**{heading}:**\n{section}")

        return "\n\n".join(sections) if sections else "(self-model empty)"

    def add_strength(self, text: str) -> None:
        """Append a new strength entry.

        Args:
            text: The strength description to add.
        """
        self._append_to_section("Strengths", f"- {text}")
        logger.info("Self-model: added strength — {}", text[:60])

    def add_weakness(self, text: str) -> None:
        """Append a new weakness entry.

        Args:
            text: The weakness description to add.
        """
        self._append_to_section("Weaknesses", f"- {text}")
        logger.info("Self-model: added weakness — {}", text[:60])

    def add_preference(self, text: str) -> None:
        """Append a new user preference entry.

        Args:
            text: The preference description to add.
        """
        self._append_to_section("User Preferences", f"- {text}")
        logger.info("Self-model: added preference — {}", text[:60])

    def log_improvement(self, change: str, outcome: str = "pending") -> None:
        """Add an entry to the improvement history table.

        Args:
            change:  Description of what was changed.
            outcome: Result of the change (default: 'pending').
        """
        date = datetime.now().strftime("%Y-%m-%d")
        row = f"| {date} | {change} | {outcome} |"
        self._append_to_section("Improvement History", row)
        self._update_timestamp()
        logger.info("Self-model: logged improvement — {}", change[:60])

    def update_feedback_stats(self, stats: dict[str, int]) -> None:
        """Update the performance notes with current feedback statistics.

        Args:
            stats: Dict with keys 'up', 'down', 'edit', 'total'.
        """
        content = self.read()
        total = stats.get("total", 0)
        if total == 0:
            ratio_str = "(no data yet)"
        else:
            up = stats.get("up", 0)
            ratio_str = f"{up}/{total} positive ({up / total * 100:.0f}%)"

        # Replace the feedback ratio line
        new_content = re.sub(
            r"- Feedback ratio:.*",
            f"- Feedback ratio: {ratio_str}",
            content,
        )
        self.file_path.write_text(new_content, encoding="utf-8")

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _ensure_exists(self) -> None:
        """Create the self-model file from template if it doesn't exist."""
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.file_path.exists():
            date = datetime.now().strftime("%Y-%m-%d")
            content = _DEFAULT_TEMPLATE.format(date=date)
            self.file_path.write_text(content, encoding="utf-8")
            logger.info("Created initial self-model at {}", self.file_path)

    def _extract_section(self, content: str, heading: str) -> str:
        """Extract the content under a ## heading, up to the next heading.

        Args:
            content: Full markdown text.
            heading: The heading name to extract (without ##).

        Returns:
            The section body text, or empty string if not found.
        """
        pattern = rf"^## {re.escape(heading)}\s*\n(.*?)(?=^## |\Z)"
        match = re.search(pattern, content, re.MULTILINE | re.DOTALL)
        if not match:
            return ""
        body = match.group(1).strip()
        # Remove blockquote lines (they're just comments)
        lines = [ln for ln in body.splitlines() if not ln.startswith(">")]
        return "\n".join(lines).strip()

    def _append_to_section(self, heading: str, line: str) -> None:
        """Append a line to the end of a section.

        Args:
            heading: The section heading (without ##).
            line:    The text line to append.
        """
        content = self.read()
        pattern = rf"(^## {re.escape(heading)}\s*\n(?:.*?))((?=^## )|\Z)"
        match = re.search(pattern, content, re.MULTILINE | re.DOTALL)
        if match:
            section_end = match.end(1)
            # Remove placeholder lines like "- (No preferences recorded yet)"
            section_text = match.group(1)
            section_text = re.sub(r"- \(No .+?\)\n?", "", section_text)
            new_content = content[:match.start(1)] + section_text.rstrip() + "\n" + line + "\n" + content[section_end:]
            self.file_path.write_text(new_content, encoding="utf-8")
        else:
            # Section not found — append at end
            content += f"\n## {heading}\n{line}\n"
            self.file_path.write_text(content, encoding="utf-8")

    def _update_timestamp(self) -> None:
        """Update the 'Last updated' date in the header."""
        content = self.read()
        date = datetime.now().strftime("%Y-%m-%d")
        new_content = re.sub(
            r"\*\*Last updated:\*\* .+",
            f"**Last updated:** {date}",
            content,
        )
        self.file_path.write_text(new_content, encoding="utf-8")
