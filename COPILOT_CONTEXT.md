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
├── main.py                     ← Entry point: bootstrap + REPL (stub)
├── dayzee.yaml                 ← Config overrides (all commented = safe defaults)
├── core/
│   ├── config.py               ← IMPLEMENTED: DayzeeConfig, load_config(), save_config()
│   ├── brain.py                ← stub: Ollama wrapper (streaming, /think mode)
│   └── orchestrator.py        ← stub: intent classification + ReAct loop
├── tools/
│   ├── registry.py             ← IMPLEMENTED: @tool decorator, ToolRegistry, Tier enum
│   ├── file_ops.py             ← stub: read_file, write_file, list_dir
│   ├── web_search.py           ← stub: DuckDuckGo search
│   ├── code_runner.py          ← stub: run_python (sandboxed subprocess)
│   ├── app_control.py          ← stub: open_app, close_app
│   └── system_info.py          ← stub: get_system_info (psutil + pynvml)
├── memory/
│   ├── conversation.py         ← stub: SQLite episodic memory
│   └── vector_store.py         ← stub: ChromaDB semantic memory
├── security/
│   └── permissions.py          ← stub: PermissionGate, audit log (NEVER modify via LLM)
├── interfaces/
│   └── cli.py                  ← stub: Rich terminal REPL with streaming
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

**What was confirmed:**
- ✅ venv + all Phase 1 deps installed (`ollama`, `chromadb`, `rich`, `loguru`, `psutil`, `pyyaml`, `duckduckgo-search`)
- ✅ `qwen3:8b` pulled: **23.4 t/s**, reasoning ✓, tool JSON ✓ perfect
- ✅ `qwen2.5-coder:7b` pulled: **26.1 t/s**, tool JSON ✓ perfect
- ✅ `core/config.py` — fully implemented and tested
- ✅ `tools/registry.py` — `@tool` decorator + `ToolRegistry` fully implemented
- ✅ `scripts/benchmark.py` and `scripts/smoke_test.py` created and validated
- ✅ Git repo initialised, all files committed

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

**Now building (Phase 1):**
- `core/brain.py` — implement `_connect()`, `chat()`, `think()`, `call_tool()`, `trim_history()`
- `core/orchestrator.py` — implement `classify_intent()`, `run()`, `_react_loop()`
- Then `interfaces/cli.py` → `main.py` → **first heartbeat**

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
*Last updated: February 2026*
