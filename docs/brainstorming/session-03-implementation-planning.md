# Session 03: Implementation Planning + The Meta-Strategy

**Date:** February 21, 2026
**Topic:** Are we ready to build? What does the day-by-day plan look like? How do we use AI to build an AI?
**Status:** 🟢 Decided — start building

---

## Context

With the architecture solid and the docs organized, this session asked the blunt question: *are we ready to start writing code, or is there still design work to do?* Verdict: yes, start building. The remaining unknowns are better answered by building than by brainstorming.

The session also introduced the **meta-strategy** — using Claude/Copilot to build Dayzee v0.1, then using Dayzee itself to improve Dayzee. A recursive loop that compounds over time.

---

## Key Ideas Explored

### The Use Case Made Concrete

"Dev assistant for complex projects" was unpacked into six concrete capability categories:

| Category | Examples |
|----------|---------|
| **Thinking & Planning** | Architecture help, task breakdown, design review, concept explanation |
| **Coding** | Write/debug/refactor code, explain code, write tests |
| **Project Management** | Status queries, "what should I work on next?", scaffolding |
| **Dev Environment** | Run tests, start server, check ports, install deps, show logs |
| **Learning & Research** | Explain errors, summarize docs, compare approaches |
| **Codebase Understanding** | "Map this codebase", "find where X is implemented", impact analysis |

The common thread: **all of these require Dayzee to actually read the files and execute real actions** — not just answer in a chat window. That's the gap between Dayzee and Claude/ChatGPT.

### Why Build This When Cloud AI Exists?

| Cloud AI | Dayzee |
|----------|--------|
| Genius stranger | Your apprentice who grows into your partner |
| No file access | Reads your actual codebase |
| Can suggest, can't act | Executes actions on your behalf |
| Resets every conversation | Persistent memory and context |
| Trained on everyone | Fine-tuned on you over time |
| Your data leaves your machine | 100% local |
| Same capability day 1 and day 1000 | Self-improving |

### The Recursive Meta-Strategy

```
Stage 1: You + Cloud AI → Write Dayzee v0.1
Stage 2: You + Cloud AI + Dayzee v0.1 → Write Dayzee v0.5
         (Dayzee can now read its own code and run its own tests)
Stage 3: You + Dayzee v0.5 → Write Dayzee v1.0
         (Cloud AI only for really hard problems)
Stage 4: You + Dayzee v1.0 → Your primary tool for all projects
         (The Tony Stark moment)
```

The key insight: get to a usable state as fast as possible, then iterate with Dayzee's own help. Phase 3 (real dev assistant capabilities) is the inflection point — after that, Dayzee participates in its own development.

### Developer Workflow Integration

Two modes identified:

**Terminal-Native (build first):** Dayzee lives in a terminal pane alongside the editor. Simple, no UI complexity, natural for a developer.

**Project-Aware Mode (the differentiator):** Dayzee detects which project directory you're in and automatically loads project context:

```
> cd ~/projects/my-web-app
> jarvis
🤖 Detected project: my-web-app
   Stack: React + FastAPI + PostgreSQL
   Last session: 2 days ago
   You were working on: user authentication
   Tests: 47 passing, 2 failing
   What would you like to work on?
```

This is not possible with any cloud AI. The automatic context load is the key value prop for the project-aware mode.

### The `.jarvis/` Project Context Folder

A hidden folder in each project directory, version-controllable (or gitignored):

```
.jarvis/
├── project_profile.json    ← Auto-detected: stack, structure, dependencies
├── session_history.json    ← Past Dayzee conversations about this project
├── decisions.md            ← Architecture decisions made during sessions
├── known_issues.md         ← Bugs/problems Dayzee has been told about
├── codebase_map.json       ← Auto-generated structure/dependency map
└── todo.md                 ← What needs doing (Dayzee can update this)
```

This makes Dayzee's memory **portable and project-specific**. Each project gets its own memory context, and you can commit it alongside the code. This is a significant design idea that wasn't in the original architecture doc.

### Updated Phase 0 (Days 1–3)

A pre-coding phase was added to the roadmap that wasn't there before:

- Day 1: Documentation + install Ollama + benchmark models
- Day 2: Python project skeleton + basic LLM interface
- Day 3: First tool (file reading) + CLI loop → **First heartbeat test**

Target: by Day 3 evening, type `jarvis "read this file and explain it"` and get a real response. Everything after that is iteration.

### Simplified Phase 1 Architecture

The initial code structure deliberately avoids introducing LangGraph until the basics work:

```
jarvis/
├── main.py              ← Simple agent loop
├── core/
│   ├── brain.py         ← Ollama wrapper
│   ├── orchestrator.py  ← Simple router (replaces LangGraph initially)
│   └── config.py        ← Settings
├── tools/
│   ├── registry.py      ← @tool decorator + execution
│   ├── file_tools.py
│   └── shell_tools.py
├── memory/
│   ├── vector_store.py
│   └── conversation.py
├── security/
└── interfaces/
    └── cli.py
```

LangGraph gets introduced in Phase 3 when multi-step planning and ReAct loops are needed. Starting with custom Python keeps Phase 1 simple and learnable. *(See ADR-008.)*

### Building With Copilot Effectively

Key techniques:
- Keep `COPILOT_CONTEXT.md` open in a tab at all times — Copilot reads open files
- Use `@filename` in Copilot Chat to reference specific files
- Write docstrings **before** asking Copilot to write the function body
- Ask Copilot to **explain** before writing — confirm the approach matches the architecture
- Save AI coding session conversations in `docs/brainstorming/` — they become training data and design history

---

## Decisions Made This Session

| Decision | Choice | Reasoning |
|----------|--------|-----------|
| Start building now | Yes | Design is solid enough; unknowns are better answered by building |
| Phase 1 approach | Custom Python (no LangGraph yet) | Simpler to learn and debug; LangGraph added in Phase 3 |
| Phase 0 addition | Days 1–3 setup + benchmarking | Don't start coding before knowing which model to use |
| Project context | `.jarvis/` folder per project | Portable, version-controllable, project-specific memory |
| Copilot strategy | `COPILOT_CONTEXT.md` + open files + `@file` refs | Give context through files, not long prompts |
| First deliverable | "First heartbeat" by Day 3 | Concrete milestone, prevents over-engineering |

See new ADRs: ADR-008, ADR-009.

---

## Open Questions from This Session

- [ ] What specific projects will Dayzee be used on first? (Determines `.jarvis/` auto-detection priority)
- [ ] Should `.jarvis/` be gitignored by default or committed? (Privacy vs portability tradeoff)
- [ ] When exactly does the LangGraph migration happen — before or after project-awareness? (Phase 2 vs Phase 3)
- [ ] What's the precise test for "first heartbeat is working" → see Day 3 target

---

## Ideas Added to Parking Lot

- Proactive pattern recognition from this session → already in parking lot
- Lessons-learned doc per coding sprint → worth adding as a habit
- Save AI coding session conversations as training data → in parking lot

---

## Links

- See [WORKFLOW.md](../WORKFLOW.md) — daily battle plan and Copilot strategy extracted from this session
- See [COPILOT_CONTEXT.md](../../COPILOT_CONTEXT.md) — the context file created from this session
- Decisions logged in [DECISIONS.md](../DECISIONS.md): ADR-008, ADR-009
