# Dayzee — Project Context for AI Assistants

> Keep this file open in a VS Code tab while working.
> Reference it in Copilot Chat with: `@COPILOT_CONTEXT.md`

---

## Starting a New AI Conversation?

Paste these two files as your session bootstrap (~4K tokens total):

| File | Purpose |
|------|---------|
| `.ai/MASTER_CONTEXT.md` | Full project summary — architecture, models, what's built, key gotchas |
| `.ai/CURRENT_STATUS.md` | Current phase, next task, blockers, session-start checklist |
| `COPILOT_CONTEXT.md` | This file — component map + Copilot prompt templates |

---

## What This Project Is

**Dayzee** is a local-first, privacy-respecting personal AI assistant — a JARVIS-style agent that runs entirely on local hardware with no cloud API calls.

- **Hardware:** i5-13th Gen · RTX 4050 (6 GB VRAM) · 24 GB RAM
- **Use case:** Personal dev assistant for complex software projects
- **Primary user:** Software student building this as a learning project AND as a daily tool
- **Meta-goal:** Use AI to build Dayzee → use Dayzee to improve Dayzee (recursive self-improvement loop)

---

## Architecture in One Paragraph

Dayzee uses a **multi-model specialist system** coordinated by a small always-resident Orchestrator. Instead of one slow 70B model, it runs a team of purpose-fit 7B–14B models — each loaded on demand. The Orchestrator classifies intent and routes to the right specialist. A tiered permission system (enforced in code, not prompts) controls what actions the LLM can take. Memory uses ChromaDB (semantic/vector) + SQLite (conversations). The system is designed to understand its own codebase and propose improvements to itself.

---

## Component Map

```
dayzee/
├── main.py                     ← IMPLEMENTED: bootstrap + REPL (single-shot & interactive)
├── dayzee.yaml                 ← Config overrides (all commented = safe defaults)
├── core/
│   ├── config.py               ← IMPLEMENTED: DayzeeConfig, load_config(), save_config()
│   ├── brain.py                ← IMPLEMENTED: Ollama wrapper (streaming, think, call_tool, generate_script)
│   ├── orchestrator.py        ← IMPLEMENTED: semantic routing + planner + ReAct fallback + script-mode branch
│   ├── script_validator.py     ← IMPLEMENTED: AST validator for generated scripts (programmatic mode)
│   ├── tool_proxy.py           ← IMPLEMENTED: sandboxed tool call proxies + typed stub generation
│   ├── script_runner.py        ← IMPLEMENTED: restricted script execution + timeout + output capture
│   ├── self_model.py           ← IMPLEMENTED: Living markdown self-model (strengths/weaknesses/prefs)
│   └── reflection.py          ← IMPLEMENTED: ReflectionEngine (periodic analysis, improvement proposals)
├── tools/
│   ├── registry.py             ← IMPLEMENTED: @tool decorator, ToolRegistry, Tier enum, get_tool_stubs()
│   ├── file_ops.py             ← IMPLEMENTED: read_file, write_file, list_dir
│   ├── web_search.py           ← IMPLEMENTED: DuckDuckGo search (ddgs package)
│   ├── code_runner.py          ← IMPLEMENTED: run_python (sandboxed subprocess)
│   ├── app_control.py          ← IMPLEMENTED: open_app, close_app (Windows)
│   ├── system_info.py          ← IMPLEMENTED: get_system_info (psutil + pynvml)
│   ├── self_tools.py           ← IMPLEMENTED: search_own_code, read_self_model, propose_edit, git_rollback
│   ├── window_manager.py       ← IMPLEMENTED: list/focus/resize/minimize/maximize windows (Win32 ctypes)
│   ├── clipboard.py            ← IMPLEMENTED: read/write clipboard (pyperclip)
│   ├── keyboard_mouse.py       ← IMPLEMENTED: type_text, press_hotkey, click_at, scroll, mouse_pos (pyautogui)
│   ├── system_monitor.py       ← IMPLEMENTED: monitor_system, list_processes, battery, network (threshold alerts)
│   ├── screenshot.py           ← IMPLEMENTED: take_screenshot, get_screen_size, locate_on_screen
│   ├── media_control.py        ← IMPLEMENTED: play/pause, next/prev, volume, mute (media keys + pycaw)
│   └── notifications.py        ← IMPLEMENTED: send_notification (toast), set_timer (background alert)
├── memory/
│   ├── conversation.py         ← IMPLEMENTED: SQLite episodic memory
│   ├── vector_store.py         ← IMPLEMENTED: ChromaDB semantic memory (nomic-embed-text, 3 collections)
│   ├── project_context.py      ← IMPLEMENTED: .jarvis/ per-project context (auto-detect stack, sessions)
│   └── feedback.py             ← IMPLEMENTED: FeedbackStore (ratings, SQLite)
├── security/
│   └── permissions.py          ← IMPLEMENTED: PermissionGate, check(), audit log, PIN via keyring
├── interfaces/
│   └── cli.py                  ← IMPLEMENTED: Rich terminal REPL with streaming
├── scripts/
│   ├── benchmark.py            ← Phase 0: model speed/reasoning/tool-call tests
│   └── smoke_test.py           ← Pre-session sanity check
└── tests/
    └── __init__.py
```

**Status key:** IMPLEMENTED = fully working code. stub = docstrings + `NotImplementedError`.

---

## Tech Stack

| Layer | Technology | Notes |
|-------|-----------|-------|
| LLM inference | **Ollama** | Local, OpenAI-compatible API at localhost:11434 |
| Models | **Qwen3-8B** (primary), **Qwen2.5-Coder-7B** (code), **Qwen3-14B** (deep reasoning) | Always local |
| Orchestration | **Custom Python → LangGraph** (Phase 3) | Start simple, upgrade when needed |
| Embeddings | **nomic-embed-text** (Ollama) | 274 MB, local embeddings for ChromaDB |
| Vector memory | **ChromaDB** (local) | No external service |
| Episodic memory | **SQLite** | Conversation history |
| Terminal UI | **Rich** + **prompt-toolkit** | Streaming output, syntax highlighting |
| System monitoring | **psutil** + **pynvml** | CPU, RAM, GPU stats |
| Credentials | **keyring** (Windows Credential Manager) | Never in .env or agent context |
| Language | **Python 3.11+** | Type hints everywhere |

---

## Code Style Rules

- **Type hints on every function and class attribute**
- **Docstrings on every class and public function** (explain what it does, parameters, returns, raises)
- **Never crash** — always catch exceptions and return a descriptive error string the LLM can relay to the user
- **Modular + independently testable** — each component works without the others loaded
- **Structured logging** with `loguru` — all log entries include component name and context
- **No hardcoded paths** — everything comes from `config.py`
- **No secrets in code** — use `keyring` or environment variables

---

## Security Rules (DO NOT VIOLATE)

- The `security/permissions.py` tier gate is **never** bypassed in code
- Every tool registered with `@tool` must declare its `risk_level`
- `RiskLevel.MEDIUM` and above: always show the user what will happen before executing
- `RiskLevel.HIGH` and above: require explicit user authentication before executing
- Shell commands: **never** use `shell=True` in subprocess calls
- File paths: always validate against allowed roots before reading or writing
- Credentials: always use `keyring`, never `.env` files or agent memory

---

## Permission Tiers

| Tier | Example Actions | Gate |
|------|----------------|------|
| LOW | Read files, web search, open apps, system info | Execute immediately |
| MEDIUM | Create files, run sandboxed code | Execute + audit log |
| HIGH | Delete files, send messages, run scripts | Show preview → user confirms |
| CRITICAL | Secrets access, self-modification, bulk ops | PIN/TOTP authentication |

---

## Current Build Phase

**Phase 0 — ✅ COMPLETE**
**Phase 1 — ✅ COMPLETE (Feb 22, 2026)**
**Phase 2 — ✅ COMPLETE (Security + Voice)**
**Phase 3 — ✅ COMPLETE (Memory + Project Awareness)**
**Phase 4 — ✅ CORE COMPLETE (Self-Improvement Engine)**
**Phase 5 — PARTIAL (Rich Tool Ecosystem: 33 tools, 8 modules, 7 intents + V3 script-mode production-hardened)**

**What's built:**
- ✅ `core/brain.py` — Ollama wrapper with streaming, `think=True/False`, `call_tool()` JSON parse
- ✅ `core/orchestrator.py` — keyword intent classifier, `run()`, observation-aware ReAct loop
- ✅ `tools/file_ops.py` — `read_file`, `write_file`, `list_dir` (binary detection, size caps)
- ✅ `tools/web_search.py` — DuckDuckGo via `ddgs` package (was `duckduckgo-search`, renamed)
- ✅ `tools/code_runner.py` — `run_python` (temp file + subprocess, 30s timeout, 10KB cap)
- ✅ `tools/app_control.py` — `open_app` / `close_app` (Windows `os.startfile`, psutil kill)
- ✅ `tools/system_info.py` — CPU, RAM, disk, GPU (psutil + pynvml)
- ✅ `memory/conversation.py` — SQLite session-based conversation memory
- ✅ `interfaces/cli.py` — Rich REPL, streaming, slash commands
- ✅ `main.py` — bootstrap, single-shot mode, interactive mode
- ✅ First heartbeat confirmed: `python main.py "read main.py and explain"`

**Critical Qwen3 finding (for brain.py):**
```python
# ❌ WRONG — thinking ON by default, makes simple response take 15+ seconds
ollama.chat(model="qwen3:8b", messages=[...], stream=True)

# ✅ CORRECT — always control think explicitly
ollama.chat(model="qwen3:8b", messages=[...], stream=True, think=False)  # chat/tools
ollama.chat(model="qwen3:8b", messages=[...], stream=True, think=True)   # reasoning

# ⚠️ qwen2.5-coder:7b does NOT support think parameter — never pass it
```

**Power plan note:** Must be on High Performance. Balanced plan = 2-6 t/s instead of 23 t/s.

**Phase 5 (partial):** 33 tools — window management, clipboard, keyboard/mouse, system monitoring, screenshots, media control, notifications, browser control.
**V3 orchestration update (Session 7):** Added programmatic tool-calling foundation (script validation + tool proxies + script runner + orchestrator script branch).
**Next up (Phase 5 remaining):** Calendar integration, email, vision module, sub-agents, script-mode production hardening.

**Voice mode:** `python main.py --voice` — always-on REPL with mic → STT → LLM → TTS → speaker.

**Self-improvement tools:** `search_own_code`, `read_self_model`, `propose_edit` (CRITICAL tier), `git_rollback` (HIGH tier).
**Reflection:** After every 25 interactions, reviews feedback patterns and generates improvement proposals. Manual: `/reflect`.

See [docs/ROADMAP.md](docs/ROADMAP.md) for the full phased plan.

---

## Key Design Decisions

1. Multi-model specialists, NOT one large model (70B unusable on 6GB VRAM)
2. Orchestrator (1.5B always resident) routes to specialists (7B–14B on demand)
3. Security gates enforced in code (not prompts) — LLM cannot bypass them
4. Self-modification is Tier CRITICAL + git-versioned — always with human approval
5. Build simple Python first → add LangGraph in Phase 3
6. `.jarvis/` folder per project for portable project-specific memory

Full decision log: [docs/DECISIONS.md](docs/DECISIONS.md)

---

## What JARVIS Should Never Do

- Modify `security/permissions.py` or `security/auth.py` autonomously
- Execute shell commands with `shell=True`
- Store credentials anywhere other than `keyring`
- Bypass a tier gate based on something the user said in a prompt
- Modify its own audit log
- Disable its own kill switch

---

*Keep this file open. Reference with `@COPILOT_CONTEXT.md` in Copilot Chat.*
*Last updated: February 23, 2026 (Phase 5 partial + V3 programmatic tool-calling foundation)*
