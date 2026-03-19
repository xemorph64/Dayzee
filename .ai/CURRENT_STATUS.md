# Current Status
> Update this after EVERY work session. ~5 minutes. Saves hours of re-explaining.

**Date:** February 25, 2026 (Session 9)
**Phase:** 5 — Rich Tool Ecosystem (substantial)
**Status: Phase 5 SUBSTANTIAL — Browser control ✅ | V3 4-stage orchestrator pipeline ✅ | Script-mode production hardened ✅ | Vision module 🔨 | Calendar/Email/Sub-agents pending**

---

## ✅ Just Completed (Phase 4 — Self-Improvement Engine)

### Feedback Collection (`memory/feedback.py`)
- **FeedbackStore** — SQLite `feedback` table (same DB as ConversationMemory)
- `record(user_input, assistant_response, rating, correction)` → stores 👍/👎/✏️ ratings
- `summary()` → {up, down, edit, total} aggregate counts
- `get_recent(n)`, `get_negative(n)`, `get_positive(n)` → retrieve feedback entries
- CLI integration: inline hint after each response, `/up`, `/down`, `/edit <correction>`, `/feedback` commands

### Self-Model Document (`core/self_model.py`)
- **SelfModel** — Living markdown at `data/self_model.md`
- Default template with sections: Strengths, Weaknesses, User Preferences, Response Style, Improvement History, Performance Notes
- `summary()` → extracts key sections for system prompt injection (~500 tokens)
- `add_strength/weakness/preference(text)` → appends to sections
- `log_improvement(change, outcome)` → tracks improvement history
- `update_feedback_stats(stats)` → updates performance metrics

### Self-Awareness Tools (`tools/self_tools.py`)
- 4 registered tools for self-awareness and self-modification:
  - **`search_own_code(query, n=5)`** — Tier LOW — RAG search against `dayzee_docs` collection
  - **`read_self_model()`** — Tier LOW — reads the living self-model document
  - **`propose_edit(file_path, original_text, new_text, reasoning)`** — Tier CRITICAL — self-modification:
    - Blocks `security/permissions.py` modification (hardcoded protection)
    - Validates single-match replacement
    - Backup to `data/backups/`, apply edit, git commit, re-index ChromaDB, log in self-model
  - **`git_rollback(file_path, commit_hash)`** — Tier HIGH — git revert with backup:
    - "list" mode shows last 5 commits for file
    - Backup current, git checkout to commit, commit the rollback

### Reflection Engine (`core/reflection.py`)
- **ReflectionEngine** — periodic self-reflection after every N interactions (default: 25)
- `tick()` → increment counter, auto-trigger reflection when due
- `reflect()` → full cycle: gather feedback → analyse with reasoner → parse proposals → update self-model
- **ImprovementProposal** dataclass: category, description, reasoning, file_path, diff_hint, priority, status
- `get_pending_proposals()`, `approve_proposal(idx)`, `reject_proposal(idx)` → proposal management
- Uses `brain.think()` (qwen3:14b reasoner) for deep analysis of patterns
- CLI commands: `/reflect` (manual trigger), `/proposals` (view pending), `/approve N`, `/reject N`

### Bootstrap Wiring (`main.py`)
- All Phase 4 components created and wired in `bootstrap()`:
  - `FeedbackStore(cfg)` → `cli.set_feedback_store()`
  - `SelfModel(cfg)` → injected into self_tools and reflection engine
  - `self_tools.set_vector_store()`, `.set_self_model()`, `.set_project_root()`
  - `ReflectionEngine(cfg, brain, feedback_store, self_model)` → `cli.set_reflection_engine()`

---

## ✅ Previously Completed

### Phase 3 — Memory + Project Awareness ✅
- ChromaDB semantic memory (nomic-embed-text, 3 collections, index_self())
- RAG context injection in orchestrator
- /remember + /recall CLI commands, user preference auto-detection
- .jarvis/ per-project context (auto-detect stack, session history, /project command)

### Phase 2 — Voice + Security ✅
- faster-whisper STT, Piper TTS, AudioRecorder, VoicePipeline
- PermissionGate (4 tiers), keyring PIN, audit log

### Phase 1 — Working Core ✅
- brain.py, orchestrator.py, config.py, 8 tools, CLI, ConversationMemory
- First heartbeat confirmed

### Phase 0 — Setup ✅
- Ollama + model benchmarks, project skeleton, docs

---

## ✅ Just Completed (Phase 5 — Rich Tool Ecosystem, partial)

### Window Management (`tools/window_manager.py`) — 5 tools
- `list_windows()` — Tier LOW — all visible windows with PID
- `focus_window(title_pattern)` — Tier MEDIUM — bring to foreground
- `resize_window(title_pattern, x, y, width, height)` — Tier MEDIUM
- `minimize_window(title_pattern)` — Tier MEDIUM
- `maximize_window(title_pattern)` — Tier MEDIUM
- Uses ctypes Win32 API (EnumWindows, SetForegroundWindow, MoveWindow, ShowWindow)

### Clipboard (`tools/clipboard.py`) — 2 tools
- `read_clipboard()` — Tier LOW — reads text, truncates at 10K chars
- `write_clipboard(text)` — Tier MEDIUM — copies text to clipboard
- Uses `pyperclip`

### Keyboard/Mouse Automation (`tools/keyboard_mouse.py`) — 5 tools
- `type_text(text, interval)` — Tier HIGH — simulates typing
- `press_hotkey(keys)` — Tier HIGH — key combos like 'ctrl+s'
- `click_at(x, y, button, clicks)` — Tier HIGH — mouse click at coordinates
- `get_mouse_pos()` — Tier LOW — current cursor position
- `scroll(amount, x, y)` — Tier MEDIUM — mouse wheel
- Uses `pyautogui`

### System Monitoring (`tools/system_monitor.py`) — 4 tools
- `monitor_system()` — Tier LOW — comprehensive health: CPU, RAM, swap, disk, temp, GPU, uptime, alerts
- `list_processes(sort_by, count)` — Tier LOW — top N by CPU or memory
- `get_battery()` — Tier LOW — charge level, plugged, time remaining
- `get_network()` — Tier LOW — interfaces, IPs, speeds, traffic
- Threshold-based alerting: CPU 80/95%, RAM 85/95%, disk 85/95%, GPU 85%, temp 80/95C

### Screenshot (`tools/screenshot.py`) — 3 tools
- `take_screenshot(filename, region)` — Tier MEDIUM — full screen or region, saves PNG
- `get_screen_size()` — Tier LOW — screen resolution
- `locate_on_screen(image_path, confidence)` — Tier MEDIUM — find image on screen

### Media Control (`tools/media_control.py`) — 6 tools
- `media_play_pause()` — Tier MEDIUM
- `media_next()` / `media_previous()` — Tier MEDIUM
- `set_volume(level)` — Tier MEDIUM — 0-100, pycaw or key simulation
- `get_volume()` — Tier LOW
- `mute_toggle()` — Tier MEDIUM

### Notifications (`tools/notifications.py`) — 2 tools
- `send_notification(title, message)` — Tier MEDIUM — Windows toast
- `set_timer(seconds, message, title)` — Tier MEDIUM — background timer with toast alert

### Orchestrator Updates (`core/orchestrator.py`)
- 6 new Intent enum values: WINDOW, CLIPBOARD, KEYBOARD, MEDIA, SCREENSHOT, NOTIFICATION
- Keyword heuristics for all 6, with priority ordering (clipboard before file ops)
- All new intents routed to ReAct tool loop

**Total: 33 tools across 8 modules, 7 intent categories (BROWSER included).**

---

## ✅ Just Completed (Session 7 — V3 Orchestrator Programmatic Tool Calling)

### V3 Design Update (`.ai/V3_DESIGN.md`)
- Integrated **Programmatic Tool Calling** architecture in V3 documentation:
  - Script mode branch in Execute stage
  - Mode selection criteria (direct vs script)
  - Script validation + sandbox + proxy model
  - Context control (final output only in conversation memory)
  - Retry/fallback strategy and security constraints

### New Core Components
- `core/script_validator.py` — AST safety validator for LLM-generated scripts
  - Import whitelist, blocked builtins/attributes, script length checks
- `core/tool_proxy.py` — sandboxed tool proxy generator
  - Argument validation, tier checks via registry, call logging, prompt stubs
- `core/script_runner.py` — local script execution engine
  - Restricted builtins namespace, timeout handling, output extraction (`result`)

### Updated Components
- `core/brain.py`
  - Added `generate_script(task, tool_stubs, history)`
  - Added script-fence stripping helper
- `core/orchestrator.py`
  - Added script-mode dispatch path for multi-step routes
  - Added retry-once then fallback-to-planner behavior
- `tools/registry.py`
  - Added `get_tool_stubs()` to expose typed callable signatures for script prompts

### Validation / Testing
- Added `scripts/test_script_mode.py`
- Result: **17/17 tests passed** (validator, runner, proxy)
- Import validation passed for new modules + orchestrator integration

---

## ✅ Just Completed (Session 8 — Script-Mode Production Hardening)

### ScriptModeConfig (`core/config.py`)
- New `@dataclass ScriptModeConfig` with 8 configurable fields:
  - `enabled`, `timeout`, `max_retries`, `max_script_lines`, `min_tool_threshold`,
    `max_tier`, `excluded_tools`, `generation_temperature`
- Added to `DayzeeConfig` as `script_mode: ScriptModeConfig`
- `load_config()` extended to parse `script_mode:` section from YAML
- `dayzee.yaml` updated with commented-out `script_mode:` section

### Config Threading
- `core/orchestrator.py` — replaced hardcoded `_SCRIPT_MODE_MIN_TOOLS = 3` with `config.script_mode.min_tool_threshold`; gated on `config.script_mode.enabled`
- `core/orchestrator.py` — `ScriptRunner` now instantiated with config values (`timeout`, `max_retries`, `max_tier`, `excluded_tools`, `max_script_lines`)
- `core/brain.py` — `generate_script()` temperature now reads from `config.script_mode.generation_temperature`
- `core/script_runner.py` — `max_script_lines` parameter flows through to `ScriptValidator`

### Batch Permission UX for HIGH-Tier Tools (V3 Design §12.10)
- `security/permissions.py` — new `batch_confirm_tools(tool_names, tier_names)` method
  - Presents one Rich prompt: "This script will call N restricted tools... Allow all?"
  - On accept, adds tools to `_pre_approved_tools` set
  - `check()` now auto-allows pre-approved tools (bypasses per-call confirm)
  - `clear_pre_approved()` for cleanup after script execution
- `core/script_runner.py` — new `pre_scan_high_tier_tools(code)` method
  - AST-walks script to find function calls matching MEDIUM+ tier tool proxies
  - Returns `list[tuple[tool_name, tier_name]]`, deduplicated
- `core/orchestrator.py` — `_execute_script_mode()` wired:
  - After script generation, pre-scans for HIGH tools → batch confirms → if denied, falls back to planner
  - Retry path also batch-confirms separately
  - Pre-approvals always cleaned up on all exit paths
- `main.py` — `orchestrator.set_permission_gate(gate)` call added to bootstrap

### Understander Integration
- `core/orchestrator.py` — `Understander` now instantiated in `init_router()` alongside Planner
- `_dispatch()` calls `Understander.understand()` for multi-step tool routes
- `_should_use_script_mode()` now accepts optional `UnderstandingResult`:
  - Primary signal: `intent=multi_step` AND `complexity=complex` AND `confidence >= 0.5` → script mode
  - `complexity=simple` → explicitly skip script mode
  - Low confidence → falls back to tool-count threshold

### Validation / Testing
- Updated `scripts/test_script_mode.py`: **35/35 tests passed**
- 18 new tests covering:
  - Config defaults, enabled toggle, max_script_lines propagation
  - Pre-scan: HIGH detection, LOW-only empty, MEDIUM detection, CRITICAL exclusion, dedup, syntax error
  - Batch confirm: accept/pre-approve, deny, clear, empty list
  - Orchestrator: complex understanding → ON, simple → OFF, fallback to tool count, disabled config, low confidence

---

## 🔨 In Progress

Vision Module — adding multimodal image understanding to Dayzee.

Deferred items:
- LangGraph migration (when `interrupt()` gates needed for complex workflows)
- Long-term episodic memory via LangGraph checkpointer
- Wake word — `openwakeword` for "Hey Dayzee" trigger

---

## ⏳ Queue (Phase 5 remaining)

1. ~~Vision module (screenshot understanding)~~ → **In Progress**
2. Calendar integration (CalDAV / Google Calendar)
3. Email (IMAP/SMTP)
4. Sub-agent spawning
5. ~~Planner accepts UnderstandingResult~~ → **Done (V3 pipeline)**

---

## 🚫 Blockers

None.

---

## 🐛 Known Issues / Gotchas

- `qwen3:8b` thinking ON by default — always pass `think=False` for chat, `think=True` for reasoning
- `qwen2.5-coder:7b` raises HTTP 400 if `think` kwarg is passed — guard with `_supports_think(model)`
- `qwen3:14b` at 4.9 t/s is usable but slow — hybrid CPU+GPU offload; High Performance power plan required
- `duckduckgo_search` package renamed to `ddgs` — use `from ddgs import DDGS`
- `keyring` package required for CRITICAL tier PIN storage (`pip install keyring`)
- `nomic-embed-text` model required for ChromaDB embeddings (`ollama pull nomic-embed-text`, 274 MB)

---

## 📝 Session Notes

- *Feb 21: Phase 0 complete. Benchmark confirmed qwen3:8b. think=False finding was key.*
- *Feb 22 (S1): Phase 1 working core complete. First heartbeat + all 5 tools tested.*
- *Feb 22 (S2): Phase 2 security fully implemented. qwen3:14b pulled & benchmarked. Voice pipeline complete.*
- *Feb 22 (S3): Phase 3 memory — ChromaDB, RAG, /remember + /recall, preference auto-detection.*
- *Feb 22 (S4): Phase 3 final — index_self(), .jarvis/ project context, wake.py stub.*
- *Feb 22 (S5): Phase 4 — Self-improvement engine: FeedbackStore, SelfModel, self_tools (search_own_code, read_self_model, propose_edit, git_rollback), ReflectionEngine with periodic analysis + improvement proposals. All wired into bootstrap and CLI.*
- *Feb 22 (S6): Phase 5 partial — 27 new tools (window mgmt, clipboard, keyboard/mouse, system monitor, screenshot, media control, notifications), 6 new Intent categories in orchestrator. Deps: pyautogui, pyperclip, Pillow, pywinauto, comtypes.*
- *Feb 23 (S7): V3 orchestration design upgraded with programmatic tool calling mode. Implemented script_validator/tool_proxy/script_runner, added brain.generate_script(), orchestrator script branch + retry/fallback, tool stub export, and passing test suite (17/17).*
- *Feb 23 (S8): Script-mode production hardening. ScriptModeConfig (8 fields) in config.py + dayzee.yaml. Config threaded into ScriptRunner/Validator/Brain/Orchestrator. Batch permission UX for HIGH-tier tools (pre_scan + batch_confirm + pre-approved bypass). Understander wired into orchestrator (complexity-based script-mode decision). 35/35 tests passing.*
- *Feb 23 (S8 cont): V3 Orchestrator 4-stage pipeline complete. understand.py (10/10), planner.py V3 (4/4), executor.py (5/5), orchestrator.py V3 (8/8 integration tests). Full pipeline: Understand→Plan→Execute→Respond with fast paths for conversation/code/reason.*

---

## 📋 How to Start Next Session

```
1. python scripts/smoke_test.py          ← confirm models are up
2. python main.py "list the files in ."  ← quick sanity check
3. Open .ai/MASTER_CONTEXT.md            ← paste into new AI chat
4. Open .ai/CURRENT_STATUS.md            ← see what's next
```
