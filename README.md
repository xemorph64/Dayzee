# Dayzee

> A local-first, privacy-respecting personal AI agent with real device control, self-awareness, and the ability to improve itself over time.

---

## What Is Dayzee?

Dayzee is a fully local personal AI assistant — a JARVIS-style agent that runs entirely on your own hardware. No cloud APIs, no data leaving your machine. It understands your context, controls your PC, learns from your patterns, and grows smarter with you over time.

**Current status (Feb 23, 2026):**
- Phase 5 partial complete with 33 tools (including browser control)
- V3 orchestration foundation implemented for programmatic tool calling
- New script execution stack: `script_validator` + `tool_proxy` + `script_runner`
- Remaining Phase 5: calendar, email, vision, sub-agents, script-mode hardening

**Core philosophy:**
- **Local-first** — 100% private, all inference on your machine
- **Modular** — swap any component as better models emerge
- **Security-by-design** — tiered permission system, LLM never trusted with security decisions
- **Self-improving** — aware of its own code, can propose and apply changes to itself

---

## Hardware

| Component | Spec |
|-----------|------|
| CPU | i5-13th Gen |
| GPU | RTX 4050 (6 GB VRAM) |
| RAM | 24 GB |

---

## Documentation

| Document | What It Covers |
|----------|---------------|
| [VISION.md](docs/VISION.md) | Why this project exists, core principles, long-term goals |
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | System design, component overview, data flow |
| [ROADMAP.md](docs/ROADMAP.md) | Phased development plan with milestones |
| [DECISIONS.md](docs/DECISIONS.md) | Key architecture decisions and their reasoning |
| [WORKFLOW.md](docs/WORKFLOW.md) | Daily build practice and Copilot strategy |
| [COPILOT_CONTEXT.md](COPILOT_CONTEXT.md) | Keep open in VS Code — gives Copilot project context |

### Component Docs
| Component | Document |
|-----------|---------|
| Orchestrator / Router | [docs/components/orchestrator.md](docs/components/orchestrator.md) |
| Reasoning Engine | [docs/components/reasoning-engine.md](docs/components/reasoning-engine.md) |
| Memory System | [docs/components/memory-system.md](docs/components/memory-system.md) |
| Device Control | [docs/components/device-control.md](docs/components/device-control.md) |
| Security Architecture | [docs/components/security.md](docs/components/security.md) |
| Self-Improvement Engine | [docs/components/self-improvement.md](docs/components/self-improvement.md) |
| Voice Interface | [docs/components/voice-interface.md](docs/components/voice-interface.md) |

### Research
| Topic | Document |
|-------|---------|
| Model Comparison & Benchmarks | [docs/research/model-comparison.md](docs/research/model-comparison.md) |
| Hardware Constraints & Optimization | [docs/research/hardware-constraints.md](docs/research/hardware-constraints.md) |

### Brainstorming Sessions
| Session | Topic |
|---------|-------|
| [Session 01](docs/brainstorming/session-01-initial-architecture.md) | Initial architecture, hardware constraints, multi-model approach |
| [Session 02](docs/brainstorming/session-02-self-improvement.md) | Self-improvement architecture, feedback loops, knowledge organization |
| [Session 03](docs/brainstorming/session-03-implementation-planning.md) | Build readiness, meta-strategy, day-by-day plan, `.jarvis/` project context |
| [Ideas Parking Lot](docs/brainstorming/ideas-parking-lot.md) | Future ideas not yet prioritized |

---

## Quick Start (Future)

```bash
# Install Ollama
# Pull primary models
ollama pull qwen2.5:1.5b      # Orchestrator
ollama pull qwen2.5:7b-q4_K_M # Chat specialist
ollama pull qwen2.5-coder:7b  # Code specialist

# Run Dayzee
python -m dayzee
```

---

## Project Structure (Target)

```
dayzee/
├── core/
│   ├── orchestrator.py       # LangGraph routing graph
│   ├── inference.py          # Ollama API wrapper
│   └── config.py             # Settings, model registry
├── memory/
│   ├── vector_store.py       # ChromaDB semantic memory
│   └── conversation_log.py   # SQLite episodic memory
├── tools/
│   ├── registry.py           # Tool registry with tier declarations
│   ├── file_tools.py         # File read/write/delete
│   ├── system_tools.py       # psutil, pynvml, system monitoring
│   ├── web_tools.py          # Search, fetch
│   └── windows_tools.py      # pywinauto, win32api automation
├── security/
│   ├── auth.py               # Auth levels, TOTP, PIN
│   └── permissions.py        # Tier gate middleware (LangGraph interrupt())
├── self_improvement/
│   ├── reflection.py         # Session review + improvement proposals
│   ├── code_retrieval.py     # RAG over own source code
│   └── modification.py       # Diff generation + gated application
└── interfaces/
    ├── cli.py                # rich terminal UI
    ├── web.py                # FastAPI + streaming frontend
    └── voice.py              # Whisper STT + Piper TTS + wake word
```

---

*Last updated: February 23, 2026*
