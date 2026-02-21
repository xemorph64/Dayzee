# Session 003: Implementation Planning + Tooling

**Date:** Mid February 2026
**Topic:** Model updates (Qwen3), Copilot strategy, workflow, project structure

---

## What Was Discussed

- Qwen3 model family arrived — reassess model strategy
- `.jarvis/` per-project folder concept (Dayzee maintains context per project it works on)
- How to work effectively with GitHub Copilot as the AI pair-programmer
- Need for a repeatable daily workflow — what to open, what to paste, what prompts to use

## Decisions Made

- `qwen3:8b` as primary candidate (to be verified by benchmark) — ADR-006 updated
- LangGraph deferred to Phase 3; custom Python loop for Phase 1–2 — ADR-008
- `.jarvis/` folder stored per external project (not inside Dayzee's own repo)
- Copilot context strategy: maintain `COPILOT_CONTEXT.md` as a persistent open tab — ADR-009
- Phase 0 added to roadmap: scaffold + benchmark before writing real code

## Artifacts Created

- `docs/brainstorming/session-03.md` — raw log
- `COPILOT_CONTEXT.md` — Copilot context file
- `docs/WORKFLOW.md` — daily workflow + verbatim Copilot prompts
- `docs/DECISIONS.md` — ADR-008, ADR-009 added
- `docs/ARCHITECTURE.md` — `.jarvis/` folder section added
- `docs/research/model-comparison.md` — Qwen3 section added
- `docs/ROADMAP.md` — Phase 0 added
