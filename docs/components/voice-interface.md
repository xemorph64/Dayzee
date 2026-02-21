# Component: Voice Interface

> *Sub-second first-word latency — Dayzee is already speaking before it finishes thinking.*

---

## Pipeline

```
Microphone
    ↓
Silero VAD              (~20ms detection of speech start/end)
    ↓
faster-whisper medium   (~200ms transcription)
    ↓
LangGraph agent         (reasoning + tool use — streaming output)
    ↓  (sentence-by-sentence)
Piper TTS / Kokoro      (~50ms to first word)
    ↓
Speaker
```

**Key:** LangGraph streams token output as it's generated. Each complete sentence is immediately passed to TTS. Dayzee begins speaking the first sentence while still generating the rest of the response. This achieves **~400ms to first spoken word** for Chat Specialist responses.

---

## Speech-to-Text: faster-whisper

**Model:** `medium` (769M params, ~1.5 GB)
**Backend:** faster-whisper (CTranslate2 — 4× faster than openai-whisper)
**Device:** CPU (frees GPU for LLM inference)

```python
from faster_whisper import WhisperModel

model = WhisperModel("medium", device="cpu", compute_type="int8")
segments, info = model.transcribe(audio_chunk, beam_size=5)
transcript = " ".join(seg.text for seg in segments)
```

**Accuracy:** ~95%+ for clear speech in English. Handles accents well.
**Latency:** ~150–300ms for a typical utterance.

---

## Voice Activity Detection: Silero VAD

Silero VAD runs lightweight, continuously on CPU. Detects when speech starts and ends to:
1. Begin transcription immediately when speech starts (no polling)
2. Stop recording cleanly at end of utterance (no trailing silence)
3. Avoid sending noise bursts to Whisper

This reduces perceived latency significantly vs polling-based approaches.

---

## Wake Word: openwakeword

**Why openwakeword:** Fully offline, trainable on custom phrases, low false positive rate, CPU-only.

**Default wake word:** "Hey Dayzee" (to be trained)
**Training:** openwakeword provides tools to train a custom wake word from ~5–10 sample audio clips. No GPU required.

**Behavior after wake word:**
1. Play a short chime to confirm activation
2. Start VAD + recording
3. After utterance ends, send to Whisper → agent
4. Speak response
5. Optionally: stay in "conversation mode" for a follow-up window before returning to always-listening-for-wake-word mode

---

## Text-to-Speech Options

| Option | Quality | Latency | Voice Personalization | Notes |
|--------|---------|---------|----------------------|-------|
| **Piper TTS** | Good | ~50ms to first word | Choose from voices | **Recommended for Phase 2.** Very fast, runs on CPU |
| **Kokoro** (82M) | Very good | ~100ms | Choose from voices | Better naturalness than Piper, still fast |
| **XTTS-v2 / Coqui** | Excellent | ~300ms | **Clone from ~5s sample** | Phase 5 option — personalized voice |

**Recommended progression:**
1. Phase 2: Piper TTS — fastest, get voice working quickly
2. Phase 4+: Evaluate Kokoro for better naturalness
3. Phase 5: Consider XTTS-v2 for voice cloning

---

## Streaming Architecture

The streaming pipeline is critical for low perceived latency:

```python
async def stream_voice_response(user_input: str):
    sentence_buffer = ""
    
    # Stream tokens from LangGraph
    async for token in dayzee_agent.stream(user_input):
        sentence_buffer += token
        
        # When a sentence ends, immediately synthesize and speak it
        if sentence_buffer.endswith(('.', '!', '?', '\n')):
            audio = piper_tts.synthesize(sentence_buffer)
            audio_queue.put(audio)
            sentence_buffer = ""
            
    # Handle any remainder
    if sentence_buffer.strip():
        audio = piper_tts.synthesize(sentence_buffer)
        audio_queue.put(audio)

# Audio playback runs in a separate thread, consuming from the queue
```

---

## Latency Budget (Voice Path)

| Step | Expected Time |
|------|-------------|
| Wake word detection | ~20ms (continuous) |
| VAD speech-end detection | ~100–300ms |
| Whisper transcription | ~150–300ms |
| Orchestrator intent classification | ~50–100ms |
| First tokens from Chat Specialist | ~100–200ms |
| Piper TTS synthesis of first sentence | ~50ms |
| Audio output begins | ~50ms |
| **Total: "Hey Dayzee" → first word spoken** | **~600ms–1.2s** |

For Reasoner tasks (14B model): add ~500ms–1s for model load + first tokens. Acceptable for deep analysis.

---

## Interruption Handling

Dayzee should stop speaking if you speak over it — natural conversation flow.

Implementation: while Dayzee is playing audio, VAD continues monitoring. If speech is detected:
1. Stop audio playback immediately
2. Transcribe the interruption
3. Re-route to agent with interruption as new input

---

## Text Interface

For sessions where voice isn't appropriate (public spaces, preference):

**Phase 1:** `rich`-based terminal UI — streaming output, formatted code blocks, clean layout
**Phase 2+:** FastAPI backend + minimal streaming web UI — accessible from any browser on LAN
**Later:** VS Code extension for native IDE integration

---

*Component status: 🟡 Designed — implementation in Phase 2*
*Last updated: February 2026*
