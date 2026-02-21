# Research: Hardware Constraints & Optimization

> *Understanding what the RTX 4050 (6GB VRAM) + i5-13th Gen + 24GB RAM setup can and can't do.*

---

## Hardware Summary

| Component | Spec | Bottleneck? |
|-----------|------|------------|
| CPU | i5-13th Gen (~10–14 cores) | Yes, for CPU-offloaded inference |
| GPU | RTX 4050 (6 GB VRAM) | **Primary bottleneck — hard ceiling** |
| RAM | 24 GB | Allows hybrid CPU+GPU for 14B Q4 models |

---

## VRAM Budget Analysis

Total VRAM: 6 GB
Memory reserved by OS/drivers: ~0.3–0.5 GB
Practical available: **~5.5 GB**

### Always-Resident Budget
```
Orchestrator (qwen2.5:1.5b Q8)    ~2.0 GB
Embedding model (MiniLM-L6)       ~0.1 GB
Overhead (context KV cache, etc.) ~0.5 GB
──────────────────────────────────────────
Reserved:                         ~2.6 GB
Remaining for specialist:         ~3.0 GB
```

### Specialist Options Given Remaining VRAM
| Available | Can Fully Fit in VRAM | Can Hybrid (GPU + CPU RAM) |
|-----------|----------------------|---------------------------|
| ~3 GB | 3B Q8, 1.5B Q8 | 7B Q4 (some layers on CPU) |
| ~5.5 GB (unload orchestrator) | 7B Q4_K_M full, 7B Q8 partial | 14B Q4 hybrid, 13B Q4 hybrid |

**Strategy for Reasoner (14B):** Unload orchestrator → load Reasoner with GPU+CPU hybrid layers. Route Orchestrator to CPU-only inference during Reasoner sessions (slow for orchestrator, but it's not making realtime decisions during deep reasoning anyway).

**Better strategy:** Keep orchestrator on GPU, run Reasoner in full CPU+GPU hybrid. With 24 GB RAM, a 14B Q4 model uses ~9 GB total — ~3 GB on GPU, ~6 GB in RAM. This is feasible.

---

## Speed Benchmarks (Expected)

These are estimates based on similar hardware configurations. Run actual benchmarks after setup and record results in this file.

| Model | Quantization | Layer Distribution | Expected Speed |
|-------|-------------|-------------------|---------------|
| `qwen2.5:1.5b` | Q8 | All GPU | ~70–90 t/s |
| `qwen2.5:7b` | Q4_K_M | All GPU | ~35–50 t/s |
| `qwen2.5-coder:7b` | Q8 | All GPU | ~20–30 t/s |
| `qwen2.5:14b` | Q4_K_M | GPU+CPU hybrid | ~10–15 t/s |
| Any 30B+ dense | Q4 | Mostly CPU | ~2–5 t/s |
| Whisper medium | — | CPU | ~200ms/utterance |
| Piper TTS | — | CPU | ~50ms to first word |

---

## Inference Optimization Checklist

When setting up Ollama/llama.cpp, apply these optimizations:

```bash
# Set optimal GPU layers per model in Ollama Modelfile
# or via OLLAMA_NUM_GPU_LAYERS environment variable

# For 7B Q4 (fully in VRAM):
OLLAMA_NUM_GPU_LAYERS=999  # all layers on GPU

# For 14B Q4 (hybrid):
OLLAMA_NUM_GPU_LAYERS=20   # tune to fit ~3GB in VRAM

# Flash Attention (saves VRAM, faster):
OLLAMA_FLASH_ATTENTION=1

# KV cache quantization (saves VRAM at slight quality cost):
OLLAMA_KV_CACHE_TYPE=q8_0  # or q4_0 if tight on VRAM
```

**Additional optimizations:**
- **Speculative decoding:** Use a small draft model (1.5B) to predict tokens, verify with larger model. Can give 1.5–2× speedup on generation (currently experimental in Ollama).
- **Prompt caching:** Reuse KV cache for repeated system prompts. Saves ~100ms per request.
- **Keep-alive TTL:** Set per model to avoid frequent reloads without wasting VRAM.

---

## Thermal Management

The RTX 4050 in a laptop form factor can throttle under sustained load.

**Monitoring:**
```python
import pynvml
pynvml.nvmlInit()
handle = pynvml.nvmlDeviceGetHandleByIndex(0)
temp = pynvml.nvmlDeviceGetTemperature(handle, pynvml.NVML_TEMPERATURE_GPU)
power = pynvml.nvmlDeviceGetPowerUsage(handle) / 1000  # watts
```

**Rules to follow:**
- If GPU temp > 85°C → log a warning, suggest user take a break or lower GPU layers
- If sustained > 90°C → Dayzee proactively reduces `num_gpu_layers` as a safety measure

---

## RAM Upgrade Impact Analysis

| RAM | Now (24 GB) | 32 GB | 64 GB |
|-----|------------|-------|-------|
| 7B models | Fully in VRAM, no RAM used | Same | Same |
| 14B Q4 hybrid | ✅ Works (~9 GB total) | Same | Same |
| 30B MoE (qwen3-30b-a3b) | ✅ ~18 GB total — just fits | More comfortable | Comfortable |
| 70B Q4 | ❌ ~42 GB — won't fit | ❌ | ✅ Fits (42 GB), ~3–6 t/s |
| Fine-tuning 7B QLoRA | ✅ Fits with Unsloth | Same | Comfortable |
| Fine-tuning 14B QLoRA | ❌ ~18 GB VRAM needed | ❌ | ✅ With tricks |

**Recommendation:** 32 GB is a marginal upgrade. **64 GB** is the meaningful upgrade — unlocks 70B reasoning and 14B fine-tuning.

---

## Actual Benchmark Log

*(Fill in after testing)*

| Date | Model | Quant | GPU Layers | Speed (t/s) | Context Size | Notes |
|------|-------|-------|-----------|------------|-------------|-------|
| | | | | | | |

---

*Last updated: February 2026*
