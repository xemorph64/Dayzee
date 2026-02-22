"""
voice/stt.py — Speech-to-Text using faster-whisper (CTranslate2).

Wraps the faster-whisper library for local, GPU-accelerated transcription.
The model is loaded lazily on first use to avoid blocking startup.

Supported models: tiny, base, small, medium, large-v3
Default: 'base' — good balance of speed/accuracy for a local assistant.

Usage:
    from voice.stt import WhisperSTT
    stt = WhisperSTT(model_size="base")
    text = stt.transcribe(audio_array, sample_rate=16000)
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import numpy as np
from loguru import logger


class WhisperSTT:
    """Speech-to-text using faster-whisper (CTranslate2 backend).

    Loads the Whisper model lazily on first transcription call.
    Supports CPU and CUDA (auto-detected).

    Attributes:
        model_size: Whisper model variant (tiny/base/small/medium/large-v3).
        device:     "cuda" or "cpu" — auto-detected if not specified.
        _model:     The loaded WhisperModel instance (lazy).
    """

    def __init__(
        self,
        model_size: str = "base",
        device: Optional[str] = None,
        compute_type: Optional[str] = None,
    ) -> None:
        """Initialise WhisperSTT.

        Args:
            model_size:   Whisper model variant. Options: tiny, base, small,
                          medium, large-v3. Larger = more accurate but slower.
            device:       "cuda" or "cpu". If None, auto-detects CUDA availability.
            compute_type: CTranslate2 compute type. Default: "float16" for CUDA,
                          "int8" for CPU.
        """
        self.model_size = model_size
        self._device = device
        self._compute_type = compute_type
        self._model = None

    def _load_model(self) -> None:
        """Lazily load the Whisper model on first use.

        Downloads the model from HuggingFace on first run (~150 MB for 'base').
        Subsequent runs use the cached model.
        """
        from faster_whisper import WhisperModel

        # Auto-detect device
        device = self._device
        if device is None:
            try:
                import ctranslate2
                device = "cuda" if "cuda" in ctranslate2.get_supported_compute_types("cuda") else "cpu"
            except Exception:
                device = "cpu"

        # Auto-select compute type
        compute_type = self._compute_type
        if compute_type is None:
            compute_type = "float16" if device == "cuda" else "int8"

        logger.info(
            "Loading Whisper '{}' model on {} (compute_type={})",
            self.model_size, device, compute_type,
        )

        self._model = WhisperModel(
            self.model_size,
            device=device,
            compute_type=compute_type,
        )
        logger.info("Whisper model loaded successfully")

    def transcribe(
        self,
        audio: np.ndarray,
        sample_rate: int = 16000,
        language: Optional[str] = "en",
    ) -> str:
        """Transcribe an audio array to text.

        Args:
            audio:       NumPy array of audio samples (float32, mono).
                         Expected shape: (num_samples,).
            sample_rate: Sample rate of the audio (must be 16000 for Whisper).
            language:    Language code (e.g., "en"). None = auto-detect.

        Returns:
            Transcribed text string, stripped of leading/trailing whitespace.
            Returns empty string if no speech detected.
        """
        if self._model is None:
            self._load_model()

        # Ensure float32 mono
        if audio.dtype != np.float32:
            audio = audio.astype(np.float32)

        # Resample if needed (Whisper requires 16kHz)
        if sample_rate != 16000:
            logger.warning("Audio sample rate is {} Hz, expected 16000 Hz", sample_rate)

        segments, info = self._model.transcribe(
            audio,
            language=language,
            beam_size=3,
            vad_filter=True,          # Built-in Silero VAD for filtering silence
            vad_parameters=dict(
                min_silence_duration_ms=300,
                speech_pad_ms=200,
            ),
        )

        # Collect all segment texts
        text_parts = []
        for segment in segments:
            text_parts.append(segment.text)

        result = " ".join(text_parts).strip()
        if result:
            logger.debug("Transcribed: '{}' (lang={}, prob={:.2f})", result, info.language, info.language_probability)
        else:
            logger.debug("No speech detected in audio")

        return result

    def is_loaded(self) -> bool:
        """Check if the Whisper model is currently loaded.

        Returns:
            True if the model is loaded and ready for transcription.
        """
        return self._model is not None
