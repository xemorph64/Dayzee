"""
security — Dayzee's permission and audit layer.

Enforces tool tier gates in Python code, never in prompts. See ADR-004.

Submodules:
    permissions — Tier gate enforcement, confirmation flow, audit logging.

Design principles:
  - Security is enforced in code, not prompts. Prompts lie; code does not.
  - The security module is hardcoded read-only at runtime. Dayzee can
    never modify its own security rules. See ADR-005.
  - Every tool call (allowed or denied) is written to an append-only
    JSONL audit log.
"""
