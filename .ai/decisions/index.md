# Decisions Index

This folder mirrors the ADRs in `docs/DECISIONS.md`.
It exists for quick AI-readable access inside `.ai/`.

**Primary source:** `docs/DECISIONS.md`

---

## Quick Reference

| ADR | Topic | Decision |
|-----|-------|----------|
| 001 | Architecture | Multi-model specialists, not one 70B model |
| 002 | Orchestration | Custom Python Phase 1-2 → LangGraph Phase 3+ |
| 003 | Inference | Ollama local, `localhost:11434` |
| 004 | Security | Tier gates in Python code, NEVER in prompts |
| 005 | Self-modification | Tier CRITICAL + git-versioned only |
| 006 | Primary model | `qwen3:8b` – confirmed 23.4 t/s, reason ✓ |
| 007 | Memory stack | ChromaDB (semantic) + SQLite (episodic), both local |
| 008 | Framework plan | Custom Phase 1-2, LangGraph Phase 3+ |
| 009 | Project context | `.jarvis/` per-project folder (not inside Dayzee repo) |

**Full rationale and context for each:** `docs/DECISIONS.md`
