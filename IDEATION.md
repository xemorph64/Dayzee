# Dayzee — Initial Ideation (Session 01)

> Brainstormed: February 20, 2026
> Hardware: i5-13th Gen · RTX 4050 (6 GB VRAM) · 24 GB RAM
> Goal: A fully local, privacy-first personal AI assistant with deep device access, strong security, and the ability to understand and improve itself.

---

> **Note:** This document has been reorganized into structured documentation.
> See the [README](README.md) for the full docs index, or navigate directly to:
> - [docs/VISION.md](docs/VISION.md) — Why this project exists
> - [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — System design
> - [docs/ROADMAP.md](docs/ROADMAP.md) — Phased build plan
> - [docs/DECISIONS.md](docs/DECISIONS.md) — Architecture decisions
> - [docs/brainstorming/](docs/brainstorming/) — All brainstorming sessions
>
> This file is preserved as the raw ideation record from Session 01.

---

---

## Table of Contents

1. [The Brain — Model Strategy](#1-the-brain--model-strategy)
2. [Inference Backend](#2-inference-backend)
3. [Orchestration — The Nervous System](#3-orchestration--the-nervous-system)
4. [Memory Architecture](#4-memory-architecture)
5. [Capabilities & Tool Ecosystem](#5-capabilities--tool-ecosystem)
6. [Device Control Stack](#6-device-control-stack)
7. [Voice Interface](#7-voice-interface)
8. [Security Architecture](#8-security-architecture)
9. [Self-Understanding & Self-Modification](#9-self-understanding--self-modification)
10. [Fine-Tuning Path](#10-fine-tuning-path)
11. [Phased Build Order](#11-phased-build-order)
12. [Open Decisions](#12-open-decisions)

---

## 1. The Brain — Model Strategy

**24 GB RAM + 6 GB VRAM = ~30 GB total addressable memory.**
Instead of one big, slow generalist model, Dayzee uses a **multi-model specialist system** — think less like one genius and more like a coordinated team of experts managed by a smart orchestrator. Only the model needed for the current task is loaded, keeping VRAM usage at 4–8 GB at any time and most tasks at 20+ tokens/s.

### System Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                   DAYZEE ARCHITECTURE                       │
│                                                             │
│  ┌─────────────┐    Not one genius.                        │
│  │     YOU     │    A team of specialists coordinated      │
│  │   (Human)   │    by a smart manager.                    │
│  └──────┬──────┘                                           │
│         │  voice / text                                    │
│         ▼                                                   │
│  ┌──────────────────────────────────────────┐              │
│  │         ORCHESTRATOR / ROUTER            │              │
│  │    (Small fast model ~1–3B or            │              │
│  │     rule-based + small LLM)              │              │
│  │                                          │              │
│  │  Decides: What kind of task is this?     │              │
│  │  Routes to the right specialist          │              │
│  └──┬───────┬───────┬───────┬──────┬───────┘              │
│     │       │       │       │      │                       │
│     ▼       ▼       ▼       ▼      ▼                       │
│  ┌──────┐┌──────┐┌──────┐┌──────┐┌───────┐               │
│  │REASON││ CODE ││CHAT/ ││DEVICE││VISION │               │
│  │  er  ││Writer││Casual││Ctrl  ││Module │               │
│  │      ││      ││      ││      ││       │               │
│  │ 14B  ││  7B  ││  7B  ││Rule  ││  7B   │               │
│  │deep  ││code  ││fast  ││based ││multi  │               │
│  │think ││model ││model ││+LLM  ││modal  │               │
│  └──────┘└──────┘└──────┘└──────┘└───────┘               │
│     │       │       │       │      │                       │
│     └───────┴───────┴───┬───┴──────┘                      │
│                          ▼                                  │
│              ┌─────────────────────┐                       │
│              │   MEMORY SYSTEM     │                       │
│              │  (Vector DB + SQL)  │                       │
│              └─────────────────────┘                       │
│                          │                                  │
│              ┌─────────────────────┐                       │
│              │   SECURITY LAYER    │                       │
│              │  (Auth + Sandboxing)│                       │
│              └─────────────────────┘                       │
│                          │                                  │
│              ┌─────────────────────┐                       │
│              │   DEVICE / OS APIs  │                       │
│              │  (Tools & Actions)  │                       │
│              └─────────────────────┘                       │
└─────────────────────────────────────────────────────────────┘
```

### Why This Beats One Large Model

| Single 70B Model | Multi-Model Specialist System |
|---|---|
| ❌ Slow (~1 t/s on this hardware) | ✅ Fast (20+ t/s for most tasks) |
| ❌ All tasks run at the same slow speed | ✅ Simple tasks are near-instant |
| ❌ One massive model always loaded | ✅ Load only what the task needs |
| ❌ Can't specialize per domain | ✅ Best model per task type |
| ❌ Huge memory footprint (~30 GB) | ✅ Only 4–8 GB active at once |
| ❌ Hard to improve one area | ✅ Swap or upgrade individual specialists |

### The Specialist Roster

| Specialist | Model | VRAM | Speed | Handles |
|---|---|---|---|---|
| **Orchestrator / Router** | Llama 3.2 3B / Qwen 2.5 1.5B | ~2–3 GB | ~60–80 t/s | Classifies intent, routes to the right specialist, coordinates multi-step plans |
| **Reasoner** | Qwen 2.5 14B Q4_K_M | ~8–9 GB hybrid | ~10–15 t/s | Deep thinking, brainstorming, planning, complex problem-solving — only invoked when needed |
| **Code Writer** | Qwen 2.5-Coder 7B Q8 | ~8 GB VRAM | ~20–30 t/s | Code generation, debugging, refactoring, codebase-aware suggestions |
| **Chat / Casual** | Llama 3.2 3B / Qwen 2.5 7B Q4 | ~3–5 GB | ~40–60 t/s | Quick Q&A, reminders, scheduling, casual conversation |
| **Device Controller** | Rule-based + Qwen 2.5 7B fallback | ~0–5 GB | Instant / ~30 t/s | Windows automation, app control, system monitoring, OS-level tasks |
| **Vision Module** | LLaVA-v1.6 7B / Moondream2 | ~5–6 GB | ~15–25 t/s | Screenshot analysis, reading UI state, visual understanding |

> Only one specialist is loaded at a time (except Orchestrator which stays resident). VRAM peak: ~8–9 GB (Reasoner), well within RTX 4050 limits for everything except Reasoner which uses CPU+GPU hybrid.

### Upgrade Path
The architecture is modular — each specialist is a swappable Ollama model tag. Upgrading is dropping in a better model with no architectural changes:

| Specialist | Current | After 64 GB RAM upgrade |
|---|---|---|
| Reasoner | Qwen 2.5 14B Q4_K_M | Llama 3.3 70B Q4_K_M (3–6 t/s, significantly smarter) |
| Code Writer | Qwen 2.5-Coder 7B | Qwen 2.5-Coder 32B Q4_K_M |
| Chat | Qwen 2.5 7B Q4 | Fine-tuned personal 8B model |

---

## 2. Inference Backend

**Ollama** serves all specialist models via a local OpenAI-compatible API at `localhost:11434`.

- Each specialist is a named Ollama model tag (e.g. `dayzee-reasoner`, `dayzee-coder`, `dayzee-chat`)
- Ollama handles model loading/unloading on demand — only one specialist in VRAM at a time
- `--n-gpu-layers` tuned per model: small models fully GPU-resident; Reasoner (14B) uses CPU+GPU hybrid
- All orchestration code calls `http://localhost:11434/v1/chat/completions` — standard OpenAI-compatible, fully swappable
- The Orchestrator (3B) is kept persistently loaded as it's tiny and needed for every request
- Ollama's model keep-alive TTL set per specialist: Chat (60s), Coder (120s), Reasoner (300s) — avoids thrashing

---

## 3. Orchestration — The Nervous System

**LangGraph** is the core state machine coordinating the specialist team. The Orchestrator model routes each request to the right specialist, which then runs its own ReAct loop with access to its domain tools.

```
[Voice / Text Input]
    → [Orchestrator: Intent Classification + Routing]
            │
            ├── Device Controller  → rule-based tool dispatch (instant)
            ├── Chat Specialist    → direct response (quick)
            ├── Code Specialist    → ReAct loop with code tools
            ├── Vision Module      → screenshot/UI analysis
            └── Reasoner           → deep ReAct loop (only when needed)
                    ↓  (reason → pick tool → observe → repeat)
            → [Security Gate: interrupt()]   ← triggers for Tier 2+ actions
                    ↓  (user approves / authenticates)
            → [Action Executor]
                    ↓
            → [Response Aggregator + Memory Write]
```

**Multi-specialist tasks** (e.g. "look at my screen and fix the error in my code") invoke the Vision Module first, then hand the result to the Code Specialist — the Orchestrator coordinates this handoff as a LangGraph subgraph.

### Why LangGraph
- `interrupt()` is a native primitive — MFA gates are real execution pauses, not prompts
- SQLite checkpointer — full agent state persists across sessions with zero extra infrastructure
- Streaming support — critical for voice (speak before full response is generated)
- Subgraph invocation — each specialist runs as a LangGraph subgraph; the Orchestrator composes them
- Parallel node execution — where independent specialists can run simultaneously

### ReAct Loop (per specialist)
Each specialist uses **Reason → Act → Observe** cycles within its own domain:
- The **Reasoner** gets the most iterations and deepest tool access for complex multi-step plans
- The **Code Specialist** has access to code execution, file read/write, and codebase search tools
- The **Device Controller** mostly uses deterministic rule-based dispatch; LLM fallback only for ambiguous commands
- The **Chat Specialist** typically answers in one shot with no tool use — maximizing speed

---

## 4. Memory Architecture

Three layers, entirely local:

| Layer | What It Stores | Storage | Mechanism |
|---|---|---|---|
| **Working memory** | Active conversation context | In-memory (LangGraph state dict) | Automatic |
| **Episodic memory** | Past conversations, learned preferences, habits | SQLite via LangGraph checkpointer | Auto-saved per session |
| **Semantic memory** | Your notes, docs, codebase knowledge | ChromaDB (local vector DB) | RAG — embed docs, retrieve on relevance |

**Key design**: The agent doesn't need a 128K context window if it has good retrieval. It pulls only what's relevant into context, keeping inference fast and token-efficient.

---

## 5. Capabilities & Tool Ecosystem

### Tier 0 — Free (no confirmation needed)
- Web search (DuckDuckGo / local SearXNG instance)
- File reading, directory listing
- System monitoring — CPU/GPU/RAM/temperature via `psutil` + `pynvml`
- Calendar/schedule queries
- Code writing, explanation, debugging (pure text — no execution)
- Knowledge lookups (Wikipedia, local docs)
- Reminder queries

### Tier 1 — Soft log (background notification, no blocking)
- File creation and note-taking
- Code execution in isolated sandbox (restricted subprocess or Docker)
- Adding calendar events
- Opening apps and browser URLs
- Drafting emails (without sending)

### Tier 2 — Hard confirmation (explicit approve/deny prompt)
- File deletion or rename
- Sending emails or messages
- Modifying system settings
- Installing packages or software
- Running PowerShell scripts

### Tier 3 — MFA gate (PIN + spoken passphrase or TOTP)
- Accessing stored credentials / secrets vault
- Any financial-related automation
- Bulk file operations
- Network configuration changes
- System-level changes (registry, startup entries, services)
- **Self-modification of Dayzee's own code** (see Section 9)

### Additional Use Cases
- **System monitoring**: Proactive alerts for high CPU/GPU, thermals, disk usage
- **Coding assistant**: Aware of your active codebase via semantic memory; writes, reviews, refactors
- **Spawning sub-agents**: Main agent can create specialized task agents for complex multi-step jobs
- **On-demand deep brainstorming**: Activates full ReAct reasoning chain only when explicitly triggered

---

## 6. Device Control Stack (Windows)

Layered approach — semantic-first, pixel fallback:

| Layer | Library | Use |
|---|---|---|
| 1st | `pywinauto` | Windows Accessibility API — find UI elements by name/role (most reliable) |
| 2nd | `pywin32` / `win32api` | Direct Windows API for window management and message sending |
| 3rd | PowerShell via `subprocess` | System-level operations — clean, no `shell=True` |
| 4th | `pyautogui` | Last resort — pixel/image-based clicks for apps without accessibility APIs |
| 5th | Windows COM (`win32com`) | Office automation — Outlook, Excel, Word |

**System monitoring**: `psutil` (CPU, RAM, disk, processes) + `pynvml` (NVIDIA GPU stats, temps, VRAM usage).

---

## 7. Voice Interface

```
Mic
 → Silero VAD (voice activity detection, ~20ms)
 → faster-whisper medium (transcription, ~200ms)
 → LangGraph agent (reasoning + tool use)
 → Streaming text output
 → Piper TTS / Kokoro (sentence-by-sentence, ~50ms to first word)
 → Speaker
```

**Perceived latency with Chat specialist (7B): ~400ms–1s to first spoken word.** With Reasoner (14B): ~1–2s. Achieved by streaming LLM output sentence-by-sentence directly into TTS — Dayzee is already speaking the first sentence while still generating the rest.

**Wake word**: `openwakeword` (fully offline, trainable custom wake word — e.g. "Hey Dayzee").

**Text interface**: FastAPI backend + minimal web UI with streaming responses, or a `rich`-based terminal interface. Later: VS Code extension for native IDE integration.

**TTS options**:
- `Piper TTS` — real-time factor 50×, ~50–100ms latency, CPU-only, best for speed
- `Kokoro TTS` (82M params) — higher naturalness, still fast, Apache 2.0
- `XTTS-v2 / Coqui` — voice cloning from 3–6 second sample (personalized voice)

---

## 8. Security Architecture

### Core Principle
> **The LLM is never trusted with security decisions.** All gates are enforced at the orchestration layer (LangGraph code), not by asking the model whether an action is safe.

### Tiered Gate Pattern

Every registered tool has a statically declared `tier: int` field. LangGraph middleware intercepts every tool call, checks its tier, and routes accordingly:

```
Tier 0  → Execute immediately
Tier 1  → Execute + append to audit log
Tier 2  → interrupt() → show user the proposed action → resume only on explicit approval
Tier 3  → interrupt() → challenge for secondary auth (PIN / TOTP / voice passphrase) → resume on success
```

The model cannot override this — it's code, not a prompt.

### Additional Security Measures
- All tool calls logged to a local **append-only SQLite audit log** (timestamp, action type, params, approval status)
- Dayzee runs as a **restricted Windows user account** (not your main admin account)
- All secrets stored in **Windows Credential Manager** via the `keyring` Python library — never in `.env` files or agent context
- No raw screenshots sent to any remote service — all inference stays local
- Allowlist-only tool registration — new capabilities require explicit developer-level modification

---

## 9. Self-Understanding & Self-Modification

This is one of Dayzee's most powerful and unique capabilities — the ability to **understand its own codebase, reason about its own behavior, and propose or apply improvements to itself.**

### Architecture

Dayzee's own source code is treated as a first-class part of its semantic memory:

```
Dayzee's source (Python files, configs, prompts)
    → Indexed into ChromaDB (same vector store as other knowledge)
    → Retrievable via the same RAG pipeline used for any other document
```

When you say *"why do you handle calendar events this way?"* or *"you're too verbose when coding — change that"*, Dayzee:
1. Retrieves the relevant code from its own indexed source
2. Reasons about it using the ReAct loop
3. Proposes a specific diff or change
4. Asks for your approval (always Tier 3 — self-modification is the highest privilege)
5. Applies the change, re-indexes the modified file, and optionally restarts the affected module

### Self-Improvement Loops

**Explicit (you direct it):**
- "Refactor how you handle web search results — they're too long"
- "Add a new tool for controlling Spotify"
- "Your system prompt feels robotic — rewrite it to sound more natural"
- "Look at how you handled my last 10 coding requests and suggest improvements to the coding tool"

**Semi-automatic (you approve it):**
- After each session, Dayzee reviews its tool call success/failure log and proposes fixes for tools that errored frequently
- Dayzee detects when it had to retry something multiple times and suggests a more robust implementation
- Dayzee notices patterns in your requests and proposes new tools to serve them more efficiently

**Passive learning (no code changes):**
- Updates episodic memory with your preferences, communication style, and workflow patterns
- Adjusts its own system prompt's "personality" section based on feedback you give during sessions
- Rated interactions ("that was wrong", "perfect") stored and used as fine-tuning data for later

### What Dayzee Can Modify About Itself

| Component | What Changes | Trigger |
|---|---|---|
| **System prompt** | Tone, verbosity, persona, rules | "Be more concise", "stop asking for confirmation on X" |
| **Tool implementations** | Bug fixes, new parameters, better error handling | Failure log review, explicit instruction |
| **New tools** | Adding entirely new capabilities | "Add a tool that does X" |
| **Router rules** | What counts as "fast" vs "deep" tasks | Pattern detection from usage |
| **Memory retrieval logic** | What to retrieve, how much context to include | Quality feedback |
| **Fine-tuning data** | Curated interaction logs | Continuous passive collection |
| **Its own codebase** | Any Python file in the project | Explicit Tier 3 gated instruction |

### Safety Constraints on Self-Modification

Self-modification is always **Tier 3** — it requires:
1. Dayzee presents the exact diff it wants to apply
2. User reads and explicitly approves
3. Optional: secondary authentication (TOTP / PIN)
4. Dayzee makes the change, writes it to an append-only modification log
5. The original file is backed up before every modification

Additionally:
- Dayzee **cannot modify its own security module** (`security.py` / the tier gate logic) without a separate, hardcoded developer override — this prevents it from lowering its own permission requirements
- All self-modifications are **version-controlled** (git) — every change is a commit with a message written by Dayzee explaining the reasoning
- A **rollback tool** is always available: "revert to yesterday's version" is a Tier 2 action

### Long-Term Vision: Continuous Self-Betterment

```
Use Dayzee → Generate interaction data → Dayzee reviews its own performance
    → Proposes improvements → You approve → Changes applied
    → Over time: fine-tune the fast brain (8B) on your personalized approved interactions
    → Dayzee becomes increasingly calibrated to exactly how you think and work
```

The endgame: a model that is genuinely *yours* — shaped by your preferences, your codebase, your communication style — not just a generic assistant with a custom system prompt.

---

## 10. Fine-Tuning Path

Direct fine-tuning of 70B on 6 GB VRAM is not feasible (QLoRA 70B needs ~48 GB VRAM minimum). The viable path:

| Phase | Action | Tool |
|---|---|---|
| Now | Use specialist team as-is with rich system prompts per specialist encoding your preferences | Ollama |
| Phase 2 | Fine-tune Qwen 2.5 7B / Llama 3.1 8B with QLoRA — this becomes the personalized fast brain | Unsloth |
| Ongoing | Collect approved interactions as training data automatically | Custom logger |
| Later | GRPO/DPO on preference data (your thumbs up/down on responses) | LLaMA-Factory |
| After RAM upgrade | Fine-tune or fully replace with Llama 3.3 70B QLoRA | axolotl / Unsloth |

**Fine-tuning targets for the fast brain:**
- Your style of phrasing requests
- Your codebase's conventions and patterns
- Your preferred response length and format
- Your commonly used workflows

**Tools:**
- `Unsloth` — 2× faster training, 70% less VRAM, direct GGUF export for Ollama
- `LLaMA-Factory` — 100+ model support, web UI (LlamaBoard), great for experimentation
- Training data: logged (with consent) from approved Dayzee interactions, lightly curated

---

## 11. Phased Build Order

### Phase 1 — Working Core (~2–3 weeks)
Get the specialist team running with tools.
- Ollama with initial two specialists: Orchestrator (Qwen 2.5 1.5B) + Chat (Qwen 2.5 7B Q4)
- LangGraph routing graph: Orchestrator → specialist dispatch
- 5 starter tools: web search, file read/write, run code (sandboxed), open app, system info
- Text interface (terminal or minimal web UI)
- Add Code Specialist (Qwen 2.5-Coder 7B) + Reasoner (Qwen 2.5 14B) once routing is stable

### Phase 2 — Voice + Security (~1–2 weeks)
- faster-whisper STT + Piper TTS + openwakeword
- Tiered permission system with LangGraph `interrupt()` gates
- Windows Credential Manager integration
- Audit log

### Phase 3 — Memory (~1 week)
- ChromaDB for semantic memory
- Long-term episodic memory via LangGraph SQLite checkpointer
- "Remember that I prefer…" type commands
- **Index Dayzee's own source code into ChromaDB**

### Phase 4 — Self-Modification Engine (~1–2 weeks)
- Self-code retrieval and diff generation
- Tier 3 gated self-modification toolchain
- Git integration (every self-change = a commit)
- Rollback tool
- Session review + improvement proposal loop

### Phase 5 — Rich Tool Ecosystem (~ongoing)
- Full PC automation suite (pywinauto + pyautogui)
- Calendar integration (CalDAV / Google)
- Email (IMAP/SMTP)
- VS Code extension for native coding assistance
- Home automation hooks (if applicable)
- System monitoring dashboard

### Phase 6 — Personalization & Fine-Tuning (~later)
- Collect interaction data → fine-tune 8B fast brain with Unsloth
- Deploy as custom Ollama model
- Iterative improvement cycles

---

## 12. Open Decisions

| Decision | Options | Notes |
|---|---|---|
| **Assistant name / wake word** | "Dayzee", something else? | Affects wake word training |
| **VS Code integration** | Separate UI vs native extension | Extension = more powerful for coding |
| **Proactive vs reactive** | Only respond when asked, or also monitor + alert? | System monitoring, meeting reminders |
| **Internet policy** | Fully local-only vs web access for research | Privacy tradeoff |
| **Voice identity** | Generic Piper voice vs cloned custom voice (XTTS-v2) | Custom voice needs 3–6s audio sample |
| **RAM upgrade timeline** | When to go to 64 GB to unlock 70B | Biggest single hardware improvement |

---

## Tech Stack Summary

| Layer | Technology |
|---|---|
| **Orchestrator model** | Qwen 2.5 1.5B / Llama 3.2 3B (always resident, ~2 GB VRAM) |
| **Reasoner specialist** | Qwen 2.5 14B Q4_K_M → Llama 3.3 70B Q4_K_M (after RAM upgrade) |
| **Code specialist** | Qwen 2.5-Coder 7B Q8 → Qwen 2.5-Coder 32B (after upgrade) |
| **Chat specialist** | Qwen 2.5 7B Q4 → fine-tuned personal 8B model |
| **Device controller** | Rule-based + Qwen 2.5 7B fallback |
| **Vision module** | LLaVA-v1.6 7B / Moondream2 |
| **Inference backend** | Ollama (llama.cpp), OpenAI-compatible API |
| **Orchestration** | LangGraph (Python) |
| **Vector memory** | ChromaDB (local) |
| **Episodic memory** | SQLite via LangGraph checkpointer |
| **STT** | faster-whisper (medium model) + Silero VAD |
| **TTS** | Piper TTS / Kokoro |
| **Wake word** | openwakeword |
| **Windows automation** | pywinauto, pywin32, pyautogui, PowerShell |
| **System monitoring** | psutil + pynvml |
| **Secrets** | Windows Credential Manager (`keyring`) |
| **Fine-tuning** | Unsloth + LLaMA-Factory |
| **Self-modification VCS** | Git (every change auto-committed) |
| **Web UI** | FastAPI + streaming HTML/JS |
| **Security audit log** | SQLite (append-only) |
