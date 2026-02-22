"""
voice/pipeline.py — Unified voice interaction pipeline for Dayzee.

Ties together the AudioRecorder (mic + VAD), WhisperSTT (transcription),
the Orchestrator (LLM processing), and PiperTTS (speech output) into a
single voice REPL loop.

States:
    IDLE      → Waiting for wake word or push-to-talk
    LISTENING → Recording user speech (VAD-based endpoint detection)
    THINKING  → STT + Orchestrator processing
    SPEAKING  → TTS playback

The pipeline can run in two modes:
    1. always-on:     Continuously listens after each response (no wake word).
    2. wake-word:     Waits for "Hey Dayzee" before each interaction.
                      (Requires openwakeword — see voice/wake.py, Phase 2b)

Usage:
    from voice.pipeline import VoicePipeline
    pipeline = VoicePipeline(config, orchestrator)
    pipeline.run()  # blocks forever
"""

from __future__ import annotations

import threading
from enum import Enum, auto
from typing import Optional

from loguru import logger
from rich.console import Console

from core.config import DayzeeConfig
from core.orchestrator import Orchestrator
from voice.recorder import AudioRecorder
from voice.stt import WhisperSTT
from voice.tts import PiperTTS


class PipelineState(Enum):
    """Voice pipeline state machine states."""

    IDLE = auto()
    LISTENING = auto()
    THINKING = auto()
    SPEAKING = auto()


class VoicePipeline:
    """End-to-end voice interaction loop.

    Coordinates microphone input → STT → Orchestrator → TTS → speaker output.
    Provides both blocking run() and single-interaction process_once() methods.

    Attributes:
        config:        Root DayzeeConfig.
        orchestrator:  The Orchestrator instance for LLM processing.
        recorder:      AudioRecorder with VAD for utterance capture.
        stt:           WhisperSTT for speech-to-text.
        tts:           PiperTTS for text-to-speech.
        state:         Current pipeline state.
        _running:      Whether the pipeline loop is active.
    """

    def __init__(
        self,
        config: DayzeeConfig,
        orchestrator: Orchestrator,
        whisper_model: str = "base",
        piper_voice: str = "en_US-lessac-medium",
        vad_aggressiveness: int = 2,
        silence_ms: int = 800,
    ) -> None:
        """Initialise the VoicePipeline.

        Args:
            config:            Loaded DayzeeConfig.
            orchestrator:      Orchestrator wired with Brain + Tools + Memory.
            whisper_model:     Whisper model size (tiny/base/small/medium).
            piper_voice:       Piper TTS voice name.
            vad_aggressiveness: WebRTC VAD aggressiveness (0–3).
            silence_ms:        Silence duration (ms) before utterance end.
        """
        self.config = config
        self.orchestrator = orchestrator
        self.state = PipelineState.IDLE
        self._running = False
        self._console = Console()

        # Components (lazy-loaded on first use)
        self.recorder = AudioRecorder(
            vad_aggressiveness=vad_aggressiveness,
            silence_ms=silence_ms,
        )
        self.stt = WhisperSTT(model_size=whisper_model)
        self.tts = PiperTTS(voice=piper_voice)

    def run(self) -> None:
        """Run the voice pipeline in always-on mode.

        Continuously listens → transcribes → processes → speaks
        until interrupted with Ctrl+C.

        This is the voice equivalent of CLI.run().
        """
        self._running = True
        self._console.print("[bold blue]Dayzee Voice Mode[/bold blue] — speak to interact (Ctrl+C to stop)")
        self._console.print("[dim]Loading models on first interaction...[/dim]")

        try:
            while self._running:
                self._set_state(PipelineState.IDLE)
                self._console.print("\n[dim]🎤 Listening...[/dim]")

                result = self.process_once()
                if result is None:
                    # No speech detected or error — continue listening
                    continue

        except KeyboardInterrupt:
            self._console.print("\n[yellow]Voice mode stopped.[/yellow]")
        finally:
            self._running = False

    def process_once(self) -> Optional[str]:
        """Process a single voice interaction.

        Records one utterance, transcribes it, sends it through the
        orchestrator, and speaks the response.

        Returns:
            The assistant's text response, or None if no speech was detected.
        """
        # --- LISTEN ---
        self._set_state(PipelineState.LISTENING)
        audio = self.recorder.record_utterance(timeout_s=None)

        if audio is None or len(audio) < self.recorder.sample_rate * 0.3:
            logger.debug("No speech or too short (<0.3s)")
            return None

        # --- TRANSCRIBE ---
        self._set_state(PipelineState.THINKING)
        user_text = self.stt.transcribe(audio)

        if not user_text.strip():
            logger.debug("STT returned empty transcription")
            return None

        self._console.print(f"[green]You:[/green] {user_text}")

        # Check for stop commands
        if user_text.strip().lower() in ("stop", "quit", "exit", "goodbye", "bye"):
            self.tts.speak("Goodbye!")
            self._running = False
            return "Goodbye!"

        # --- PROCESS (LLM) ---
        response_tokens = []
        for token in self.orchestrator.run(user_text):
            response_tokens.append(token)

        response_text = "".join(response_tokens).strip()

        if not response_text:
            response_text = "I didn't have a response for that."

        self._console.print(f"[blue]Dayzee:[/blue] {response_text}")

        # --- SPEAK ---
        self._set_state(PipelineState.SPEAKING)
        self.tts.speak_streamed(response_text)

        return response_text

    def stop(self) -> None:
        """Signal the pipeline to stop after the current interaction."""
        self._running = False

    def _set_state(self, state: PipelineState) -> None:
        """Update the pipeline state and log the transition.

        Args:
            state: The new PipelineState.
        """
        if self.state != state:
            logger.debug("Voice pipeline: {} → {}", self.state.name, state.name)
            self.state = state
