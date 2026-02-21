# Session 001: Initial Architecture Brainstorm

**Date:** Early February 2026
**Topic:** First JARVIS-style AI assistant design session

---

## What Was Discussed

- Core vision: JARVIS-like assistant, runs locally, learns over time, can eventually self-modify
- Sketched major subsystems: orchestrator, tool layer, security, memory, self-improvement loop
- Explored model strategy: one large model vs specialist models
- Hardware constraints: RTX 4050 6GB VRAM limits concurrent model loading
- Decided on multi-phase roadmap rather than trying to build everything at once

## Decisions Made

- Local-first architecture (privacy, offline capability)
- Tiered security model (LOW→CRITICAL) enforced in Python, never prompts
- Multi-model specialists preferred over one 70B model (ADR-001)
- Phase 1: get a working agent loop before adding sophistication

## Artifacts Created

- `IDEATION.md` — original brainstorm preserved
- `README.md` — project identity
- `docs/VISION.md` — long-form vision
- `docs/ARCHITECTURE.md` — detailed architecture
- `docs/ROADMAP.md` — 5-phase plan
- `docs/DECISIONS.md` — ADR-001 through ADR-007
- `docs/components/*.md` — 7 component deep-dive docs
- `docs/research/hardware-constraints.md`, `model-comparison.md`
- `docs/brainstorming/session-01.md` — raw brainstorm log
