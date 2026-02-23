# Architecture — How Dayzee Works

> *A multi-model specialist system, coordinated by a custom Python orchestrator (LangGraph planned), running entirely locally.*

---

## System Overview

Dayzee's core insight: **you don't need one big brain — you need a team of specialists and a smart coordinator.**

Instead of loading a single 70B model (which would be ~1 token/second on this hardware), Dayzee runs a team of purpose-fit models. Only the model needed for the current task is loaded at any time, keeping VRAM under 9 GB and most responses at 20+ tokens/second.

```
┌─────────────────────────────────────────────────────────────┐
│                    DAYZEE ARCHITECTURE                       │
│                                                              │
│  ┌─────────────┐    Not one genius.                         │
│  │     YOU     │    A team of specialists coordinated       │
│  │   (Human)   │    by a smart manager.                     │
│  └──────┬──────┘                                            │
│         │  voice / text                                     │
│         ▼                                                    │
│  ┌──────────────────────────────────────────┐               │
│  │         ORCHESTRATOR / ROUTER            │               │
│  │    (Qwen 2.5 1.5B — always resident)     │               │
│  │                                          │               │
│  │  Classifies intent → picks specialist    │               │
│  │  Plans multi-step tasks → coordinates    │               │
│  └──┬───────┬───────┬───────┬──────┬───────┘               │
│     │       │       │       │      │                        │
│     ▼       ▼       ▼       ▼      ▼                        │
│  ┌──────┐┌──────┐┌──────┐┌──────┐┌───────┐                │
│  │REASON││ CODE ││CHAT/ ││DEVICE││VISION │                 │
│  │  er  ││Writer││Casual││Ctrl  ││Module │                 │
│  │14B   ││Coder ││  7B  ││Rule  ││  7B   │                 │
│  │Q4_K_M││  7B  ││ Q4   ││based ││LLaVA  │                │
│  └──────┘└──────┘└──────┘└──────┘└───────┘                │
│     │       │       │       │      │                        │
│     └───────┴───────┴───┬───┴──────┘                       │
│                          ▼                                   │
│              ┌─────────────────────┐                        │
│              │   MEMORY SYSTEM     │                        │
│              │  ChromaDB + SQLite  │                        │
│              └─────────────────────┘                        │
│                          │                                   │
│              ┌─────────────────────┐                        │
│              │   SECURITY LAYER    │                        │
│              │  Tier gates (code,  │                        │
│              │  not prompts)       │                        │
│              └─────────────────────┘                        │
│                          │                                   │
│              ┌─────────────────────┐                        │
│              │   DEVICE / OS APIs  │                        │
│              │  pywinauto, win32,  │                        │
│              │  subprocess, COM    │                        │
│              └─────────────────────┘                        │
└─────────────────────────────────────────────────────────────┘
```

---

## The Specialist Team

| Specialist | Model | VRAM | Speed | Handles |
|---|---|---|---|---|
| **Orchestrator** | Qwen 2.5 1.5B | ~2 GB | ~60–80 t/s | Intent classification, routing, multi-step planning. Always resident. |
| **Reasoner** | Qwen 2.5 14B Q4_K_M | ~8–9 GB hybrid | ~10–15 t/s | Deep thinking, brainstorming, complex problems. Loaded on demand. |
| **Code Writer** | Qwen 2.5-Coder 7B Q8 | ~8 GB | ~20–30 t/s | Code generation, debugging, refactoring. |
| **Chat / Casual** | Qwen 2.5 7B Q4 | ~4–5 GB | ~40–60 t/s | Quick Q&A, reminders, casual conversation. |
| **Device Controller** | Rule-based + 7B fallback | 0–5 GB | Instant / 30 t/s | Windows automation, system ops. |
| **Vision Module** | LLaVA-v1.6 7B / Moondream2 | ~5–6 GB | ~15–25 t/s | Screenshot analysis, UI understanding. |

> **Loading strategy:** Only one specialist loaded at a time (Orchestrator always resident). Ollama handles on-demand loading. VRAM peak: ~9 GB (Reasoner on hybrid CPU+GPU). Everything else fits in VRAM entirely.

---

## Request Lifecycle (Current: V3 Hybrid)

```
[Voice / Text Input]
    ↓
[Silero VAD + Whisper STT]  ← voice path only
    ↓
[Orchestrator: Understand + Route]
    ↓
[Memory Retrieval: semantic + episodic context injected]
    ↓
[Orchestrator: Plan]
    ↓
[Execution Branch]
    ├─ Direct mode: planner steps → tool calls
    └─ Script mode: LLM script → ScriptValidator → ScriptRunner → tool proxies
    ↓
[Security Gate: PermissionGate tier checks before tool execution]
    ↓
[Action Executor: tool runs, result captured]
    ↓
[Audit Log write]
    ↓
[Response Aggregator]
    ↓
[Memory Write: new context stored]
    ↓
[Piper TTS]  ← voice path only
    ↓
[Output to user]
```

### Programmatic Tool Calling (Session 7)

For complex multi-step workflows, Dayzee can now execute a single model-generated
Python script locally instead of forcing one model round-trip per tool call.

Core components:
- `core/script_validator.py` — AST-level safety policy enforcement
- `core/tool_proxy.py` — sandboxed callable wrappers around registered tools
- `core/script_runner.py` — restricted execution, timeout, output capture

Benefits:
- Fewer model round trips for multi-step tasks
- Loops/conditionals/filtering happen inside script execution
- Intermediate tool outputs stay out of long-term conversation context
- Retry/fallback path to direct planner remains available

---

## Orchestration Framework: LangGraph

> **Current status:** Dayzee is currently running a custom Python orchestration loop
> with SemanticRouter + Planner + fallback ReAct + script mode. LangGraph remains
> a planned migration target for richer interrupt/state graphs.

LangGraph is the core state machine. Every specialist is a subgraph. The Orchestrator subgraph routes to the right specialist and coordinates multi-specialist flows.

**Why LangGraph:**
- `interrupt()` is a native construct — security gates are real execution pauses, not prompts
- SQLite checkpointer — full state persists across sessions with zero extra infrastructure
- Streaming support — speak the first sentence while still generating the rest
- Subgraph invocation — each specialist is composable
- Parallel node execution — independent specialists can run simultaneously

---

## Memory

| Layer | Storage | What it holds |
|-------|---------|---------------|
| **Working** | In-memory (LangGraph state) | Active conversation, current task context |
| **Episodic** | SQLite via LangGraph checkpointer | Past conversations, learned preferences, habits |
| **Semantic** | ChromaDB (local vector DB) | Notes, docs, codebase — retrieved via RAG |

**Key:** Dayzee's own source code is indexed in ChromaDB. This enables self-awareness — it can retrieve and reason about its own implementation.

---

## Project Context System (`.jarvis/` Folder)

Dayzee maintains a hidden folder inside each project you work on. This gives it **project-specific, portable memory** that travels with the codebase.

```
your-project/
└── .jarvis/
    ├── project_profile.json    ← Auto-detected: stack, framework, key files, dependencies
    ├── session_history.json    ← Past Dayzee conversations about this project
    ├── decisions.md            ← Architecture decisions made during sessions
    ├── known_issues.md         ← Bugs and problems Dayzee has been told about
    ├── codebase_map.json       ← Auto-generated structure/dependency map
    └── todo.md                 ← What needs doing (Dayzee can update this)
```

**Project-aware greeting when entering a directory:**
```
> cd ~/projects/my-web-app
> dayzee
🤖 Project: my-web-app
   Stack: React + FastAPI + PostgreSQL
   Last session: 2 days ago — you were working on: user authentication
   Tests: 47 passing, 2 failing
   What would you like to work on?
```

This is the core advantage over cloud AI — no cloud assistant can walk into a project and automatically know its history, stack, recent failures, and outstanding issues.

**`.gitignore` strategy:** `.jarvis/` is gitignored by default (contains personal session history). Per-project decision whether to commit `project_profile.json` for portability.

See [ADR-009](DECISIONS.md#adr-009-project-aware-mode-and-jarvis-folder) for the decision record.

---

## Security Model

**Core principle: the LLM is never trusted with security decisions.** All permission gates are enforced at the orchestration layer (LangGraph code).

| Tier | Actions | Gate |
|------|---------|------|
| 0 | Read-only, safe queries, opening apps | Execute immediately |
| 1 | File creation, sandboxed code execution | Execute + audit log |
| 2 | File deletion, sending messages, system settings | `interrupt()` → user confirm |
| 3 | Secrets access, self-modification, financial, bulk ops | `interrupt()` → secondary auth (PIN/TOTP) |

The model cannot override tiers. Every tool has a statically declared `tier: int` field. The LangGraph middleware checks it before any execution.

---

## Self-Improvement Loop

```
Daily use
    ↓
Interaction + outcome logged (success, failure, user feedback)
    ↓
Periodic reflection cycle
    ↓
JARVIS analyzes its own logs → proposes improvements
    ↓
Auto-apply (safe changes: temp, prompt style)
  OR
Propose for approval (prompts, new tools, config changes)
  OR
Flag for supervised work (security, core logic, fine-tuning)
    ↓
Applied change → git commit → re-indexed into semantic memory
```

See [self-improvement.md](components/self-improvement.md) for full architecture.

---

## Tech Stack Summary

| Layer | Technology | Notes |
|-------|-----------|-------|
| Inference | **Ollama** (llama.cpp backend) | OpenAI-compatible API at localhost:11434 |
| Orchestration | **LangGraph** | State machine, interrupt() gates, sqlite checkpointer |
| Vector memory | **ChromaDB** | Local, Python-native, no external service |
| Episodic memory | **SQLite** | Via LangGraph checkpointer |
| Embedding | **all-MiniLM-L6-v2** | ~80 MB, runs on CPU |
| STT | **faster-whisper** (medium) + Silero VAD | ~200ms transcription |
| TTS | **Piper TTS** / Kokoro | ~50ms to first word |
| Wake word | **openwakeword** | Offline, trainable custom word |
| Windows automation | **pywinauto**, pywin32, pyautogui, PowerShell | Layered: accessibility API first |
| System monitoring | **psutil** + **pynvml** | CPU, RAM, GPU, temperatures |
| Secrets | **keyring** (Windows Credential Manager) | Never in .env or agent context |
| Fine-tuning | **Unsloth** + LLaMA-Factory | QLoRA on 4050, direct GGUF export |
| Self-modification VCS | **Git** | Every self-change auto-committed |
| Web UI | **FastAPI** + streaming HTML | Streaming responses |
| Audit log | **SQLite** (append-only) | All tool calls logged immutably |
| Language | **Python** | Primary; PowerShell for system scripts |

---

*Document status: ✅ Decided*
*Last updated: February 2026*
