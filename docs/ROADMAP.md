# Roadmap — Phased Development Plan

> Building from a working core outward — each phase delivers a usable milestone.

---

## Phase 0 — Setup & Benchmarking
**Target: Days 1–3**
**Goal: Environment ready, model chosen, skeleton in place**

- [x] Install Ollama *(v0.16.2 — already installed)*
- [x] Pull candidate models:
  - [x] `ollama pull qwen3:8b` *(5.2 GB, 23.4 t/s, reasoning ✓, tool JSON ✓)*
  - [x] `ollama pull qwen2.5-coder:7b` *(4.7 GB, 26.1 t/s, tool JSON ✓)*
  - [ ] `ollama pull qwen3:4b` *(optional — skip if qwen3:8b is fast enough)*
- [x] Benchmark each model: `python scripts/benchmark.py`
- [x] Choose primary model based on results and update `dayzee.yaml`
  - **Primary:** `qwen3:8b` — chat, reasoning, orchestration, tool calls
  - **Code:** `qwen2.5-coder:7b` — code generation and debugging
- [x] Set up Python project: `venv`, `pip install ollama chromadb rich prompt-toolkit loguru psutil`
- [x] Initialize git repo, create `.gitignore`
- [x] Create project folder structure (empty files with docstrings)
- [x] Finalize `VISION.md`, `DECISIONS.md`, `ROADMAP.md` before first line of code *(done)*

**✅ Phase 0 complete.** `qwen3:8b` confirmed: 23.4 t/s, reasoning ✓, tool JSON perfect.

Key findings:
- High Performance power plan required — Balanced halves GPU speed
- Qwen3 has thinking ON by default in Ollama — pass `think=False` for chat/tools, `think=True` for reasoning

**Scripts:**
- `python scripts/benchmark.py` — full benchmark (speed + reasoning + tool calls)
- `python scripts/benchmark.py --quick` — speed test only
- `python scripts/smoke_test.py` — pre-session sanity check

---

## Phase 1 — Working Core
**Target: Days 4–10**
**Goal: Dayzee lives in the terminal and can read files and run code**

> **Note:** Phase 1 uses custom Python for the agent loop — no LangGraph yet. LangGraph is introduced in Phase 3 when multi-step planning and `interrupt()` gates are needed. Start simple, upgrade when complexity demands it. *(See ADR-008.)*

- [x] Set up Ollama with initial models:
  - Orchestrator/Chat: `qwen3:8b` (primary — handles both routing and responses in Phase 1)
  - Code: `qwen2.5-coder:7b`
- [x] Build simple custom Python agent loop (no LangGraph): `core/orchestrator.py`
- [x] Implement 5 starter tools:
  - [x] Web search (DuckDuckGo)
  - [x] File read / write
  - [x] Run code (sandboxed subprocess)
  - [x] Open app by name
  - [x] System info (CPU, RAM, GPU via psutil + pynvml)
- [x] Text interface: `rich`-based terminal UI with streaming
- [x] Add Reasoner (`qwen3:14b` Q4_K_M) — loaded on demand, 4.9 t/s chat / 7.6 t/s think (hybrid offload)

**First heartbeat test (Day 3 target): ✅ Achieved (Feb 22, 2026)**
```bash
python main.py
# you: read main.py and explain what it does
# 🤖 Dayzee: [reads the file and explains it]
```
If this works: first heartbeat confirmed. Everything after is iteration.

**Deliverable:** Chat with Dayzee, it can read files, answer questions about them, and run sandboxed code.

**Current status:** All 5 tools implemented and tested. Remaining: optional Reasoner model (qwen2.5:14b). Phase 1 effectively complete.

---

## Phase 2 — Voice + Security
**Target: 1–2 weeks**
**Goal: Talk to Dayzee, and it handles dangerous actions safely**

- [x] STT: `faster-whisper` (base model, CPU/CUDA auto-detect) + built-in Silero VAD
- [x] TTS: Piper TTS (en_US-lessac-medium, ONNX, sentence-by-sentence streaming)
- [ ] Wake word: `openwakeword` (custom "Hey Dayzee" trigger)
- [x] Tiered permission system:
  - [x] All tools declare `tier: int` statically
  - [x] `PermissionGate.check()` gates by tier before every tool call
  - [x] CLI `confirm()` for MEDIUM+ → user confirm prompt
  - [x] PIN via `keyring` (Windows Credential Manager) for CRITICAL
  - [ ] Secondary auth (TOTP) for CRITICAL (optional, Phase 3)
- [x] Windows Credential Manager integration (`keyring`)
- [x] Append-only JSONL audit log for all tool calls

**Deliverable:** "Hey Dayzee" → speaks back to you; destructive actions always prompt for confirmation.

---

## Phase 3 — Memory + Project Awareness
**Target: 1 week**
**Goal: Dayzee remembers you and understands your projects**

- [x] ChromaDB setup for semantic memory
  - [x] Index personal documents, notes, codebase on request
  - [x] Relevance-based retrieval injected into context before each call
  - [x] Uses Ollama `nomic-embed-text` for local embeddings (274 MB)
- [x] "Remember that I prefer..." type commands
  - [x] `/remember` and `/recall` CLI commands
  - [x] Auto-detection of preference statements in conversation
- [x] User preference model: tone, verbosity, code style preferences
- [x] **Index Dayzee's own source code into ChromaDB** (enables self-awareness)
  - `VectorStore.index_self()` — auto-indexes at boot, idempotent
- [x] **`.jarvis/` project context system** *(see ADR-009)*:
  - [x] Auto-detect project type and stack when entering a project directory
  - [x] Store project-specific memory in `.jarvis/` folder
  - [x] `project_profile.json`, `session_history.json`, `known_issues.md`, `todo.md`
  - [x] Project-aware greeting: stack, last session, open issues, failing tests
  - [x] `/project` CLI command to display current project context
- [ ] Migrate agent loop to LangGraph (deferred to Phase 4 — current custom loop sufficient)
- [ ] Long-term episodic memory via LangGraph SQLite checkpointer (deferred to Phase 4)

**✅ Phase 3 complete.** ChromaDB semantic memory, RAG context injection, self-indexing, `.jarvis/` project awareness — all working.

**Deliverable:** Dayzee knows what you told it last week; walks into a project directory and immediately knows the context.

---

## Phase 4 — Self-Improvement Engine
**Target: 1–2 weeks**
**Goal: Dayzee can understand and improve itself**

- [ ] **Migrate agent loop to LangGraph** (deferred from Phase 3 — enables `interrupt()` gates, state persistence)
- [ ] **Long-term episodic memory via LangGraph SQLite checkpointer** (deferred from Phase 3)
- [x] Self-code retrieval: RAG queries against own indexed source
- [x] Reflection cycle: after every N interactions, review performance logs
- [x] Improvement proposals: structured diff + reasoning, queued for approval
- [x] Tier 3 gated self-modification toolchain:
  - Backup original file
  - Apply diff
  - Git commit with AI-written message
  - Re-index modified file into ChromaDB
- [x] Rollback tool: "revert to yesterday's version" (Tier 2)
- [x] Self-model document: living markdown of strengths, weaknesses, preferences
- [x] Explicit feedback collection: 👍 / 👎 / ✏️ on responses

**✅ Phase 4 self-improvement core complete.** Feedback collection, self-model, self-tools (search_own_code, read_self_model, propose_edit, git_rollback), and reflection cycle — all working. LangGraph migration deferred.

**Deliverable:** "You're too verbose — fix that" → Dayzee proposes a system prompt edit → you approve → it applies it.

---

## Phase 5 — Rich Tool Ecosystem
**Target: Ongoing**
**Goal: Dayzee can actually run your day**

- [x] Full Windows automation suite (`pywinauto`, `pyautogui`, `ctypes` Win32 API)
  - Window management: list, focus, resize, minimize, maximize
  - Keyboard/mouse: type text, press hotkeys, click, scroll, get mouse position
  - Clipboard: read/write via `pyperclip`
  - Screenshot: full screen, region capture, image locate on screen
- [x] Spotify / media control (play/pause, next/prev, volume, mute — `pyautogui` media keys + optional `pycaw`)
- [x] System monitoring dashboard with proactive alerts (high CPU, thermals, disk)
  - Threshold-based alerting: CPU 80/95%, RAM 85/95%, disk 85/95%, GPU VRAM 85%, temp 80/95C
  - Per-core CPU, battery, network interfaces, top processes
- [x] Windows desktop notifications (PowerShell toast) + timer with alert
- [x] 6 new Intent categories in Orchestrator: WINDOW, CLIPBOARD, KEYBOARD, MEDIA, SCREENSHOT, NOTIFICATION
- [ ] Calendar integration (CalDAV or Google Calendar API)
- [ ] Email (IMAP/SMTP, send with Tier 2 confirmation)
- [x] Browser control (Playwright) — 6 tools: browse_url, browse_search, browse_extract, browse_click, browse_fill, browse_screenshot + BROWSER intent
- [x] V3 programmatic tool-calling foundation:
  - `core/script_validator.py` (AST safety checks)
  - `core/tool_proxy.py` (sandboxed tool proxies + typed stubs)
  - `core/script_runner.py` (restricted script execution + timeout)
  - `core/brain.py` script generation (`generate_script`)
  - `core/orchestrator.py` script-mode branch with retry/fallback
- [x] V3 script-mode production hardening:
  - `ScriptModeConfig` in `core/config.py` + `dayzee.yaml` (8 configurable fields)
  - Config threaded into ScriptRunner/Validator/Brain/Orchestrator
  - Batch permission UX for HIGH-tier tools (`pre_scan_high_tier_tools` + `batch_confirm_tools`)
  - `Understander` wired into orchestrator (complexity-based script-mode decision)
  - 35/35 tests passing
- [x] **Orchestrator V3 — 4-stage pipeline (Understand → Plan → Execute → Respond):**
  - `core/understand.py` — Stage 1: intent/entity classification, 15 few-shot examples, 10/10 tests
  - `core/planner.py` V3 rewrite — Stage 2: focused planning with 2-5 relevant schemas (not all 41), 4/4 tests
  - `core/executor.py` — Stage 3: Act/Observe/Reflect with error classification + retry, 5/5 tests
  - `core/orchestrator.py` V3 rewrite — 4-stage dispatcher with fast paths, script-mode fallback, 8/8 integration tests
  - Fast paths: conversation→chat, clarification→ask user, code→code mode, reason→think mode
  - Multi-step queries work end-to-end: "check sys info and save to file" → 2 tools, file created
- [ ] Vision Module (`LLaVA-v1.6` or `Moondream2`) for screenshot understanding
- [ ] Spawn sub-agents for complex multi-step tasks
- [ ] VS Code extension for native IDE integration (longer term)

**Phase 5 substantial progress.** 33 tools across 8 modules, 7 intent categories. Browser control complete, V3 4-stage orchestration pipeline fully implemented (Understand→Plan→Execute→Respond). Remaining: calendar, email, vision, sub-agents.

---

## Phase 6 — Personalization & Fine-Tuning
**Target: After 2–3 months of daily use**
**Goal: Dayzee is genuinely yours**

- [ ] Curate collected approved interactions into training set (~500+ examples)
- [ ] Fine-tune `qwen2.5:7b` base with QLoRA using Unsloth:
  - Your response style and length preferences
  - Your codebase conventions
  - Common workflow patterns
- [ ] Export fine-tuned weights as GGUF → deploy as custom Ollama model
- [ ] A/B test: fine-tuned vs base model on your actual tasks
- [ ] Iterate: collect more data → re-fine-tune every few months
- [ ] DPO/RLHF on preference pairs (👍 vs 👎'd responses)

**Deliverable:** Dayzee's "Chat" specialist is a model trained on you — responses feel native to how you actually think.

---

## Hardware Upgrade Path

| When | Upgrade | Impact |
|------|---------|--------|
| Now | 24 GB RAM + RTX 4050 6 GB | 7B–8B in VRAM, 14B hybrid |
| ~6 months | 64 GB RAM | Unlock Llama 3.3 70B Q4_K_M (3–6 t/s but significantly smarter Reasoner) |
| ~6 months | 64 GB RAM | Fine-tune 14B model locally |

---

## Open Questions Blocking Progress

| Question | Why it Matters | Status |
|----------|---------------|--------|
| Wake word: "Dayzee" or something else? | Affects openwakeword training | ⬜ Undecided |
| Primary interface: web UI vs terminal vs both? | Scope for Phase 1 | ⬜ Undecided |
| Proactive monitoring: on or off by default? | Scope and battery/CPU impact | ⬜ Undecided |
| Internet policy: local-only or allow web search? | Privacy tradeoff | ⬜ Undecided |
| VS Code extension: Phase 5 or earlier? | Development tool priority | ⬜ Undecided |

See [DECISIONS.md](DECISIONS.md) for decisions that have already been made.

---

*Last updated: February 23, 2026 — Phase 5 partial + V3 programmatic tool-calling foundation implemented*
