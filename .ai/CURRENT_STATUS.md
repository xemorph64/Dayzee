# Current Status
> Update this after EVERY work session. ~5 minutes. Saves hours of re-explaining.

**Date:** February 22, 2026 (Session 3)
**Phase:** 3 — Memory + Project Awareness
**Status: Phase 3 COMPLETE — ChromaDB ✅  |  RAG ✅  |  /remember + /recall ✅  |  Preferences ✅  |  .jarvis/ ✅  |  Self-index ✅**

---

## ✅ Just Completed (Phase 3 — Memory + Project Awareness)

### ChromaDB Semantic Memory (`memory/vector_store.py`)
- **Fully implemented & tested** — all methods working
  - `add(collection, text, doc_id, metadata)` → upsert with auto-generated hash ID
  - `search(collection, query, n=5)` → semantic similarity search, returns `[{text, metadata, distance}]`
  - `delete(collection, doc_id)` → remove by ID
  - `count(collection)` → document count
  - `index_directory(collection, directory, glob)` → chunk files (~1200 chars, 200 overlap) and index
- Three collections: `dayzee_docs`, `user_notes`, `project_files`
- Uses **Ollama's `nomic-embed-text`** model for local embeddings (no internet needed after initial pull)
- ChromaDB persistent storage at `data/chromadb/`

### RAG Context Injection (`core/orchestrator.py`)
- `_retrieve_rag_context(user_input)` — searches `user_notes` + `project_files` collections
- Injects relevant snippets (distance < 1.5) as context prefix before LLM call
- Format: "Relevant context from memory (use if helpful, ignore if not): ..."

### /remember and /recall Commands (`interfaces/cli.py`)
- `/remember <text>` → saves note to `user_notes` collection in vector store
- `/recall <query>` → semantic search of `user_notes`, displays results in Rich table
- `/history` → now shows actual conversation history from ConversationMemory (was placeholder)

### User Preferences Auto-Detection (`core/orchestrator.py`)
- `_detect_and_store_preference(user_input)` — triggers on phrases like:
  - "remember that", "I prefer", "my favorite", "please always", "default to", etc.
- Auto-stores as `user_notes` with `{"source": "preference", "type": "auto_detected"}`
- Retrieved via RAG during future conversations

### Bootstrap Wiring (`main.py`)
- `VectorStore` created in `bootstrap()` and injected into both:
  - `orchestrator.set_vector_store(vector_store)` → RAG context
  - `cli.set_vector_store(vector_store)` → /remember + /recall commands

### Tests
- **All 7 Phase 3 tests passed:**
  - VectorStore init ✅
  - add() ✅
  - count() ✅
  - search() ✅
  - delete() ✅
  - index_directory() (44 chunks from core/) ✅
  - search indexed code (found orchestrator.py for "classify intent") ✅
  - Orchestrator.set_vector_store() wiring ✅
- Existing smoke test: all 6 checks pass ✅

---

## ✅ Previously Completed

### Security / Permission Gate
- `security/permissions.py` — **fully implemented & tested**
  - `check(tool_name, tier, args)` → tier gate (LOW=auto, MEDIUM/HIGH=confirm, CRITICAL=PIN)
  - `_verify_pin()` → SHA-256 hash via `keyring` (Windows Credential Manager), first-use auto-setup
  - `_write_audit()` → append-only JSONL at `data/logs/audit.jsonl`
- `tools/registry.py` — **PermissionGate integrated**
  - `set_permission_gate(gate)` method added
  - `execute()` calls `gate.check()` before every tool run
- `main.py` — **PermissionGate wired into bootstrap**
  - Creates gate with `cli.confirm` and `cli.prompt_pin` callbacks
  - `tools.set_permission_gate(gate)` called after CLI init
- **All tests pass:**
  - LOW → auto-allow ✅
  - MEDIUM (no handler) → deny ✅
  - MEDIUM (confirm=True) → allow ✅
  - MEDIUM (confirm=False) → deny ✅
  - HIGH (confirm=True) → allow ✅
  - CRITICAL (no pin_fn) → deny ✅
  - Audit log entries written correctly ✅
  - Full ToolRegistry → PermissionGate → tool execution pipeline ✅

### Reasoner Model (qwen3:14b)
- `qwen3:14b` (9.3 GB, Q4_K_M) pulled and benchmarked
  - Chat mode (think=False): **4.9 t/s** (hybrid GPU+CPU offload on 6GB VRAM)
  - Reason mode (think=True): **7.6 t/s** (1307 tokens in 172.9s)
- `core/config.py` → reason preset defaults to `qwen3:14b`
- `core/brain.py` → graceful model fallback: if configured model unavailable, falls back to chat model

### Voice Pipeline (STT + TTS)
- `voice/stt.py` — **WhisperSTT fully implemented & tested**
  - Uses `faster-whisper` (CTranslate2 backend), lazy load on first use
  - Auto-detects CUDA/CPU, uses built-in Silero VAD for silence filtering
  - Default model: `base` (~150 MB, cached after first download)
- `voice/tts.py` — **PiperTTS fully implemented & tested**
  - Uses `piper-tts` (ONNX), lazy load + auto-downloads voice on first use
  - Voice: `en_US-lessac-medium` (natural American English, ~60 MB)
  - `speak()` (blocking), `speak_streamed()` (sentence-by-sentence)
- `voice/recorder.py` — **AudioRecorder fully implemented**
  - Uses `sounddevice` (mic) + `webrtcvad` (VAD endpoint detection)
  - Pre-speech ring buffer (300ms) prevents utterance clipping
  - Configurable silence threshold (800ms default), max duration (30s)
- `voice/pipeline.py` — **VoicePipeline fully implemented**
  - Always-on REPL: listen → STT → Orchestrator → TTS → speaker
  - State machine: IDLE → LISTENING → THINKING → SPEAKING
  - Stop commands: "stop", "quit", "exit", "goodbye", "bye"
- `main.py` — **`--voice` flag added**, launches VoicePipeline
- **All 7 smoke tests passed:**
  - WhisperSTT import & load ✅
  - PiperTTS import & load ✅
  - AudioRecorder import ✅
  - VoicePipeline import ✅
  - Transcribe silence → empty string ✅
  - Synthesize → 34816 samples (1.58s) ✅
  - Playback through speakers ✅

### Previously Completed (Phase 1 — Working Core)
- All core components: `brain.py`, `orchestrator.py`, `config.py`
- All 8 tools: `read_file`, `write_file`, `list_dir`, `web_search`, `run_python`, `open_app`, `close_app`, `get_system_info`
- Memory: `conversation.py` (SQLite)
- Interface: `cli.py` (Rich REPL, streaming, slash commands, confirm/PIN prompts)
- First heartbeat confirmed ✅

---

## 🔨 In Progress

None — Phase 3 is complete.

Phase 2 deferred:
- Wake word — `openwakeword` for "Hey Dayzee" trigger (optional, Phase 4)

---

## ⏳ Queue (Phase 4)

1. LangGraph migration (when `interrupt()` needed)
2. Self-improvement engine
3. Wake word integration
4. Advanced project detection (test runners, failing tests, CI status)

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
- *Feb 22 (S2): Phase 2 security fully implemented. qwen3:14b pulled & benchmarked (4.9/7.6 t/s). PermissionGate wired in and tested. Voice pipeline (STT+TTS+recorder+pipeline) fully implemented and tested.*
- *Feb 22 (S3): Phase 3 memory — ChromaDB vector store with Ollama nomic-embed-text embeddings. RAG context injection in orchestrator. /remember + /recall CLI commands. User preference auto-detection. All tests pass.*
- *Feb 22 (S4): Phase 3 final — VectorStore.index_self() auto-indexes Dayzee source at boot. ProjectContext (.jarvis/) with auto-detect stack, session history, /project command. voice/wake.py stub. All docs updated.*

---

## 📋 How to Start Next Session

```
1. python scripts/smoke_test.py          ← confirm models are up
2. python main.py "list the files in ."  ← quick sanity check
3. Open .ai/MASTER_CONTEXT.md            ← paste into new AI chat
4. Open .ai/CURRENT_STATUS.md            ← see what's next
