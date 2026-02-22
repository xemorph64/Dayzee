"""
voice — Voice I/O pipeline for Dayzee.

Provides speech-to-text (STT), text-to-speech (TTS), voice activity
detection (VAD), and a unified VoicePipeline that wires them together.

Usage:
    from voice.pipeline import VoicePipeline
    pipeline = VoicePipeline(config, orchestrator)
    pipeline.run()  # blocking voice REPL
"""
