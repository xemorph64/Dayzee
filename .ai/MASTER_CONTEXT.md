# Dayzee — Master Project Context
> Feed this file to ANY new AI conversation. ~3K tokens. Replaces 100K+ of chat history.
> **Last updated:** February 25, 2026 | **Phase:** 5 — Rich Tool Ecosystem (substantial) + V3 4-stage orchestrator pipeline ✅ | Phase 1–4 ✅ COMPLETE

---

## What Is This?

**Dayzee** — a local-first AI personal assistant built as a software student project.
The goal: a JARVIS-style agent that runs entirely on local hardware, learns from usage,
and can eventually improve itself.

**Hardware:** i5-13th Gen CPU · RTX 4050 6GB VRAM · 24GB RAM · Windows 11

---

## Architecture (All Decided)

```
User (text/voice)
    ↓
Orchestrator — intent classification, routing, ReAct loop
    ↓ routes to ↓
[chat mode]  [reasoning mode]  [code mode]  [tools]
    ↓                                          ↓
    ←──────── Memory (context injection) ──────┘
    ↓
Security gate (tier check before every tool call)
    ↓
Response (streamed)
```

**Key choices:**
- **Phase 1–2:** Custom Python agent loop (no LangGraph — keep it simple, learn the primitives)
- **Phase 3+:** Migrate to LangGraph when `interrupt()` gates and state persistence are needed
- **One model in Phase 1:** `qwen3:8b` handles chat + orchestration + reasoning + tool calls via mode switching
- **Security in code, never in prompts** — tool tiers hardcoded, LLM cannot bypass them

---

## Tech Stack

| Layer | Choice |
|-------|--------|
| Language | Python 3.11+ |
| LLM inference | Ollama (localhost:11434) |
| Primary model | `qwen3:8b` Q5_K_M |
| Code model | `qwen2.5-coder:7b` |
| Vector memory | ChromaDB (local) |
| Episodic memory | SQLite |
| Terminal UI | rich + prompt-toolkit |
| Voice STT | faster-whisper (CTranslate2) |
| Voice TTS | Piper TTS (ONNX) |
| Voice I/O | sounddevice + WebRTC VAD |
| Logging | loguru |

---

## Models (Phase 0 Benchmarks Confirmed)

| Model | Speed | Reasoning | Tool JSON | Role |
|-------|-------|-----------|-----------|------|
| `qwen3:8b` | 23.4 t/s | ✓ | ✓ perfect | Primary — chat, tools, orchestration |
| `qwen3:14b` | 4.9 (chat) / 7.6 (think) | ✓ | ✓ | Reasoner — deep thinking, loaded on demand |
| `qwen2.5-coder:7b` | 26.1 t/s | ✗ (expected) | ✓ perfect | Code specialist |
| `nomic-embed-text` | N/A | N/A | N/A | Embedding model (274 MB, ChromaDB) |

**⚠️ CRITICAL: Qwen3 thinking mode**
```python
# Thinking is ON by default in Ollama — a "hello" takes 15 seconds without this
ollama.chat(model="qwen3:8b", ..., think=False)  # chat, tools, orchestration
ollama.chat(model="qwen3:8b", ..., think=True)   # reasoning tasks only
# qwen2.5-coder:7b does NOT support the think parameter — never pass it
```

**⚠️ Power plan:** Must be High Performance. Balanced = 2–6 t/s. High Performance = 23 t/s.

---

## Codebase — What Exists Now

```
core/config.py          ← IMPLEMENTED — DayzeeConfig, ScriptModeConfig, load_config(), save_config()
core/brain.py           ← IMPLEMENTED — chat(), think(), call_tool(), generate_script(), trim_history(), model fallback
core/understand.py      ← IMPLEMENTED — Stage 1: intent/entity classification (15 few-shot, JSON output)
core/planner.py         ← IMPLEMENTED — Stage 2: V3 focused planning (schema filtering 41→2-5)
core/executor.py        ← IMPLEMENTED — Stage 3: Act/Observe/Reflect with error classification + retry
core/orchestrator.py    ← IMPLEMENTED — V3 4-stage pipeline dispatcher + fast paths + script-mode + ReAct fallback
core/semantic_router.py ← IMPLEMENTED — embedding-based fast-path signal (nomic-embed-text)
core/script_validator.py← IMPLEMENTED — AST safety checks for generated scripts
core/tool_proxy.py      ← IMPLEMENTED — sandboxed tool proxy generation + typed tool stubs
core/script_runner.py   ← IMPLEMENTED — restricted script execution + timeout + output capture
tools/registry.py       ← IMPLEMENTED — @tool decorator, ToolRegistry, Tier enum, execute() + PermissionGate
tools/file_ops.py       ← IMPLEMENTED — read_file (LOW), write_file (MEDIUM), list_dir (LOW)
tools/web_search.py     ← IMPLEMENTED — web_search (LOW, ddgs package)
tools/code_runner.py    ← IMPLEMENTED — run_python (MEDIUM, subprocess + 30s timeout)
tools/app_control.py    ← IMPLEMENTED — open_app, close_app (both HIGH)
tools/system_info.py    ← IMPLEMENTED — get_system_info (LOW, psutil + pynvml)
tools/window_manager.py ← IMPLEMENTED — list/focus/resize/minimize/maximize windows (Win32 ctypes)
tools/clipboard.py      ← IMPLEMENTED — read/write clipboard (pyperclip)
tools/keyboard_mouse.py ← IMPLEMENTED — type_text, press_hotkey, click_at, scroll, mouse_pos (pyautogui)
tools/system_monitor.py ← IMPLEMENTED — monitor_system, list_processes, battery, network (threshold alerts)
tools/screenshot.py     ← IMPLEMENTED — take_screenshot, get_screen_size, locate_on_screen
tools/media_control.py  ← IMPLEMENTED — play/pause, next/prev, volume, mute (media keys + pycaw)
tools/notifications.py  ← IMPLEMENTED — send_notification (toast), set_timer (background alert)
security/permissions.py ← IMPLEMENTED — PermissionGate.check(), _verify_pin(), audit log
memory/conversation.py  ← IMPLEMENTED — SQLite session memory, add(), get_recent()
interfaces/cli.py       ← IMPLEMENTED — Rich REPL, streaming, slash commands, confirm(), prompt_pin()
voice/stt.py            ← IMPLEMENTED — WhisperSTT (faster-whisper, base model, lazy load)
voice/tts.py            ← IMPLEMENTED — PiperTTS (en_US-lessac-medium, auto-download)
voice/recorder.py       ← IMPLEMENTED — AudioRecorder (sounddevice + WebRTC VAD, utterance capture)
voice/pipeline.py       ← IMPLEMENTED — VoicePipeline (always-on REPL: listen → STT → LLM → TTS)
voice/wake.py           ← STUB — WakeWordDetector placeholder (always triggers, Phase 4 upgrade)
main.py                 ← IMPLEMENTED — bootstrap + --voice + --debug + PermissionGate + VectorStore + ProjectContext

memory/vector_store.py  ← IMPLEMENTED — ChromaDB semantic memory (nomic-embed-text, 3 collections, index_self())
memory/project_context.py ← IMPLEMENTED — .jarvis/ per-project context (auto-detect stack, session history)
memory/feedback.py      ← IMPLEMENTED — FeedbackStore (SQLite, 👍/👎/✏️ ratings on responses)

core/self_model.py      ← IMPLEMENTED — Living markdown self-model (strengths, weaknesses, preferences)
core/reflection.py      ← IMPLEMENTED — ReflectionEngine (periodic feedback analysis, improvement proposals)
tools/self_tools.py     ← IMPLEMENTED — search_own_code, read_self_model, propose_edit (CRITICAL), git_rollback (HIGH)
```

---

## Security Model

4 tiers, enforced in Python code (never in prompts):

| Tier | Examples | Gate |
|------|----------|------|
| LOW (0) | read_file, web_search, system_info | Immediate |
| MEDIUM (1) | write_file, run_python | Show preview → user confirms |
| HIGH (2) | open_app, close_app | Show preview → user confirms |
| CRITICAL (3) | self-modification, delete_file | PIN (keyring) + TOTP |

`security/permissions.py` is never modified at runtime. Dayzee cannot change its own security rules.

---

## Key Decisions (ADR-001 to ADR-009)

| # | Decision | Choice |
|---|----------|--------|
| 001 | Architecture | Multi-model specialists, not one 70B model |
| 002 | Orchestration | Custom Python Phase 1-2 → LangGraph Phase 3+ |
| 003 | Inference | Ollama local |
| 004 | Security enforcement | In Python code, NEVER in prompts |
| 005 | Self-modification | Tier CRITICAL + git-versioned |
| 006 | Primary model | `qwen3:8b` (confirmed by benchmark) |
| 007 | Memory | ChromaDB (semantic) + SQLite (episodic) |
| 008 | Framework | Custom Python first, LangGraph Phase 3 |
| 009 | Project memory | `.jarvis/` folder per project directory |

Full ADR text: `docs/DECISIONS.md`

---

## Code Style Rules

- Type hints on EVERYTHING
- Docstrings on every class and public function
- No hardcoded values — everything from `DayzeeConfig`
- Never crash — return descriptive error strings from tools
- All tool functions return `str` (LLM-readable)
- `security/permissions.py` — NEVER suggest modifying this via AI

---

## Copilot / AI Usage

**Always open in VS Code:**
1. `.ai/MASTER_CONTEXT.md` (this file)
2. `COPILOT_CONTEXT.md`
3. `.ai/CURRENT_STATUS.md`
4. The file you're building
5. Files it depends on

**Copilot Chat starter:**
```
Read @.ai/MASTER_CONTEXT.md and @COPILOT_CONTEXT.md.
I'm building [component] for Dayzee.
[specific request]
```
## Reference Projects (Study, Don't Fork)
- OpenClaw: [what I learned from it]
- Open Interpreter: [what I learned from it]  
- Aider: [what I learned from it]
- Pattern: Study → Note patterns → Build my own informed version

## Why Building From Scratch
- 100% understanding of codebase (needed for self-improvement)
- Architecture perfectly fits my hardware + needs
- Copilot works better with clean code I wrote
- Massive learning value as a student
- JARVIS can modify code it understands

Add new file: .ai/research/codebase-studies.md
- Notes from reading each reference project
- Patterns to steal (with attribution)
- Anti-patterns to avoid

**Detailed daily workflow + verbatim Copilot prompts:** `docs/WORKFLOW.md`

---

## File Map

| Need | File |
|------|------|
| Full architecture decisions | `docs/ARCHITECTURE.md` |
| All ADRs (001–009) | `docs/DECISIONS.md` |
| Phase plan with checkboxes | `docs/ROADMAP.md` |
| Model benchmarks + Qwen3 notes | `docs/research/model-comparison.md` |
| Hardware VRAM budgets | `docs/research/hardware-constraints.md` |
| Component deep dives | `docs/components/*.md` |
| Daily Copilot prompts | `docs/WORKFLOW.md` |
| Copilot context | `COPILOT_CONTEXT.md` |
| Raw brainstorm logs | `docs/brainstorming/session-0*.md` |
| AI session summaries | `.ai/sessions/*.md` |

---

*This file is the session passport. Update when major decisions change or components complete.*
