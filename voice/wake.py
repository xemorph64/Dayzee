"""
voice/wake.py — Wake-word detection for Dayzee (stub).

Planned: openwakeword integration for "Hey Dayzee" trigger.
Currently a stub — wake-word mode is gated behind use_wake_word=True
in VoicePipeline (default: False).

Usage:
    from voice.wake import WakeWordDetector
    detector = WakeWordDetector(model_name="hey_jarvis", threshold=0.5)
    heard = detector.wait_for_wake_word(timeout_s=10)
"""

from __future__ import annotations

from typing import Optional

from loguru import logger


class WakeWordDetector:
    """Wake-word detector using openwakeword (stub).

    This is a placeholder implementation. When instantiated, it logs a
    warning and ``wait_for_wake_word()`` always returns ``True`` so the
    pipeline can proceed without blocking.

    Attributes:
        model_name: Name of the openwakeword model.
        threshold:  Detection confidence threshold (0.0–1.0).
    """

    def __init__(self, model_name: str = "hey_jarvis", threshold: float = 0.5) -> None:
        self.model_name = model_name
        self.threshold = threshold
        logger.warning(
            "WakeWordDetector is a stub — openwakeword not yet integrated. "
            "Wake-word detection will auto-trigger."
        )

    def wait_for_wake_word(self, timeout_s: Optional[float] = None) -> bool:
        """Block until the wake word is detected (stub: always returns True).

        Args:
            timeout_s: Maximum seconds to wait (None = forever).

        Returns:
            True if wake word detected, False on timeout.
        """
        logger.debug("WakeWordDetector.wait_for_wake_word() — stub, returning True")
        return True
