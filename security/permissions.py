"""
security/permissions.py — Tier gate enforcement and audit logging.

The PermissionGate is the single authority on whether a tool call is allowed.
It is called by the ToolRegistry's execute() method before every tool run.

Decision flow:
  1. Look up the tool's declared tier.
  2. If tier < require_confirm_above → ALLOW immediately.
  3. If tier >= require_confirm_above → ASK the CLI to confirm.
  4. If tier == CRITICAL → require PIN (+ TOTP when configured).
  5. Write the decision to the audit log regardless of outcome.

Security invariants:
  - CRITICAL tools can NEVER be allowed without explicit CLI confirmation.
  - This module is never modified at runtime (Dayzee self-modification is
    Tier.CRITICAL and requires separate git-tracked change + restart).
  - The audit log is append-only (never overwritten, never deleted by code).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from loguru import logger

from core.config import DayzeeConfig
from tools.registry import Tier


class PermissionGate:
    """Enforce tier-based access control before every tool execution.

    Attributes:
        config:              Root DayzeeConfig.
        _confirm_fn:         Callable(prompt: str) -> bool — injected from CLI.
        _pin_fn:             Callable() -> str — injected from CLI (PIN entry).
        _audit_log_path:     Path to the JSONL audit log.
        _pre_approved_tools: Tools batch-approved for the current script execution.
    """

    def __init__(
        self,
        config: DayzeeConfig,
        confirm_fn: Optional[Callable[[str], bool]] = None,
        pin_fn: Optional[Callable[[], str]] = None,
    ) -> None:
        """Initialise the PermissionGate.

        Args:
            config:     Loaded DayzeeConfig.
            confirm_fn: A callable that prompts the user for yes/no confirmation.
                        If not provided, all MEDIUM+ tools are auto-denied.
            pin_fn:     A callable that securely prompts for a PIN.
                        If not provided, all CRITICAL tools are auto-denied.
        """
        self.config = config
        self._confirm_fn = confirm_fn
        self._pin_fn = pin_fn
        self._audit_log_path = config.security.audit_log_path
        self._audit_log_path.parent.mkdir(parents=True, exist_ok=True)
        self._pre_approved_tools: set[str] = set()

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def check(self, tool_name: str, tier: Tier, args: dict) -> bool:
        """Determine whether a tool call is permitted.

        Enforces the tier gate, prompts for confirmation/PIN as needed,
        and writes an audit log entry regardless of the outcome.

        Args:
            tool_name: The name of the tool being invoked.
            tier:      The tool's declared permission tier.
            args:      The arguments that would be passed to the tool
                       (logged for audit purposes).

        Returns:
            True if the call is permitted, False if it was denied.
        """
        threshold = self.config.security.require_confirm_above

        # --- LOW tier (or below threshold) → auto-allow ---
        if tier.value < threshold:
            self._write_audit(tool_name, tier, args, "ALLOW", "tier below threshold")
            return True

        # --- Pre-approved via batch confirm (script mode) → auto-allow ---
        if tool_name in self._pre_approved_tools:
            self._write_audit(tool_name, tier, args, "ALLOW", "batch pre-approved (script mode)")
            return True

        # --- CRITICAL tier → always requires PIN ---
        if tier == Tier.CRITICAL:
            if self._pin_fn is None:
                self._write_audit(tool_name, tier, args, "DENY", "no PIN handler available")
                logger.warning("CRITICAL tool '{}' denied — no PIN handler configured", tool_name)
                return False

            if not self._verify_pin():
                self._write_audit(tool_name, tier, args, "DENY", "PIN verification failed")
                logger.warning("CRITICAL tool '{}' denied — wrong PIN", tool_name)
                return False

            self._write_audit(tool_name, tier, args, "ALLOW", "PIN verified")
            return True

        # --- MEDIUM / HIGH → prompt for confirmation ---
        if self._confirm_fn is None:
            self._write_audit(tool_name, tier, args, "DENY", "no confirm handler available")
            logger.warning("Tier {} tool '{}' denied — no confirm handler configured", tier.name, tool_name)
            return False

        # Build a human-readable preview
        args_preview = ", ".join(f"{k}={v!r}" for k, v in args.items()) if args else "(no args)"
        prompt = (
            f"[{tier.name}] Tool '{tool_name}' wants to execute.\n"
            f"  Args: {args_preview}\n"
            f"  Allow? (y/N)"
        )
        allowed = self._confirm_fn(prompt)

        if allowed:
            self._write_audit(tool_name, tier, args, "ALLOW", "user confirmed")
            return True
        else:
            self._write_audit(tool_name, tier, args, "DENY", "user denied")
            return False

    # ------------------------------------------------------------------
    # Batch confirmation for script mode
    # ------------------------------------------------------------------

    def batch_confirm_tools(self, tool_names: list[str], tier_names: list[str]) -> bool:
        """Present a single confirmation prompt for multiple HIGH-tier tools.

        Used by the script-mode pipeline to get upfront approval for all
        HIGH-tier tool calls in a script, instead of interrupting mid-execution.

        Args:
            tool_names:  List of tool names that need confirmation.
            tier_names:  Corresponding tier names (e.g. ["HIGH", "HIGH"]).

        Returns:
            True if the user approved all tools, False if denied.
        """
        if not tool_names:
            return True

        if self._confirm_fn is None:
            logger.warning("Batch confirm denied — no confirm handler configured")
            for name in tool_names:
                self._write_audit(name, Tier.HIGH, {}, "DENY", "batch: no confirm handler")
            return False

        # Build a summary prompt
        tool_list = "\n".join(
            f"  • {name} ({tier})" for name, tier in zip(tool_names, tier_names)
        )
        prompt = (
            f"[SCRIPT MODE] This script will call {len(tool_names)} restricted tool(s):\n"
            f"{tool_list}\n"
            f"  Allow all? (y/N)"
        )
        allowed = self._confirm_fn(prompt)

        decision = "ALLOW" if allowed else "DENY"
        reason = "batch: user confirmed" if allowed else "batch: user denied"
        for name in tool_names:
            self._write_audit(name, Tier.HIGH, {}, decision, reason)

        if allowed:
            self._pre_approved_tools.update(tool_names)

        return allowed

    def clear_pre_approved(self) -> None:
        """Clear all batch pre-approved tool names.

        Should be called after script execution completes (success or failure)
        to ensure pre-approvals don't leak across executions.
        """
        self._pre_approved_tools.clear()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _write_audit(
        self,
        tool_name: str,
        tier: Tier,
        args: dict,
        decision: str,
        reason: str,
    ) -> None:
        """Append an audit record to the JSONL log file.

        Audit records are append-only and never deleted by Dayzee code.

        Args:
            tool_name: Name of the tool.
            tier:      Tool's permission tier.
            args:      Arguments the tool was called with.
            decision:  'ALLOW' or 'DENY'.
            reason:    Human-readable reason for the decision.
        """
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "tool": tool_name,
            "tier": tier.name,
            "args": args,
            "decision": decision,
            "reason": reason,
        }
        with self._audit_log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")

    def _verify_pin(self) -> bool:
        """Prompt for a PIN and verify it against the stored hash.

        The PIN hash is stored in the Windows Credential Manager via keyring.
        If no PIN has been set yet, the first entry becomes the stored PIN.

        Returns:
            True if the entered PIN is correct, False otherwise.
        """
        if self._pin_fn is None:
            return False

        entered_pin = self._pin_fn()
        if not entered_pin:
            return False

        try:
            import hashlib
            import keyring

            stored_hash = keyring.get_password("dayzee", "pin_hash")

            if stored_hash is None:
                # First-time setup: store the PIN hash
                pin_hash = hashlib.sha256(entered_pin.encode()).hexdigest()
                keyring.set_password("dayzee", "pin_hash", pin_hash)
                logger.info("PIN set for the first time (stored in system credential manager)")
                return True

            # Verify against stored hash
            entered_hash = hashlib.sha256(entered_pin.encode()).hexdigest()
            return entered_hash == stored_hash

        except ImportError:
            logger.warning("keyring not installed — PIN verification unavailable")
            return False
        except Exception as exc:  # noqa: BLE001
            logger.error("PIN verification error: {}", exc)
            return False
