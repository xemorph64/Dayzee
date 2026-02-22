"""
voice/tts.py — Text-to-Speech using Piper TTS (ONNX, local).

Synthesises speech from text using Piper's ONNX models. Audio is played
through the default output device via sounddevice.

Piper voices are downloaded automatically on first use (~30–60 MB each).
Default voice: en_US-lessac-medium (natural American English).

Usage:
    from voice.tts import PiperTTS
    tts = PiperTTS()
    tts.speak("Hello, I'm Dayzee.")
    # Or get raw audio:
    audio = tts.synthesize("Hello")
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import numpy as np
import sounddevice as sd
from loguru import logger


# Default Piper voice — natural-sounding American English
_DEFAULT_VOICE = "en_US-lessac-medium"


class PiperTTS:
    """Text-to-speech using Piper TTS (local ONNX inference).

    Loads the Piper voice model lazily on first use. Plays audio through
    the system's default output device.

    Attributes:
        voice:       Piper voice name (e.g., "en_US-lessac-medium").
        _piper:      The loaded Piper voice instance (lazy).
        _sample_rate: Sample rate of the loaded voice model.
    """

    def __init__(
        self,
        voice: str = _DEFAULT_VOICE,
        data_dir: Optional[Path] = None,
    ) -> None:
        """Initialise PiperTTS.

        Args:
            voice:    Piper voice name. See https://rhasspy.github.io/piper-samples/
                      for available voices. Default: en_US-lessac-medium.
            data_dir: Directory to store downloaded voice models.
                      Default: data/models/piper/
        """
        self.voice = voice
        self._data_dir = data_dir or Path("data/models/piper")
        self._piper = None
        self._sample_rate: int = 22050  # Piper default, updated on load

    def _load_voice(self) -> None:
        """Lazily download and load the Piper voice model.

        Downloads the ONNX model + config JSON from HuggingFace on first run.
        Subsequent runs use the cached model from data_dir.
        """
        from piper import PiperVoice

        self._data_dir.mkdir(parents=True, exist_ok=True)

        model_path = self._data_dir / f"{self.voice}.onnx"
        config_path = self._data_dir / f"{self.voice}.onnx.json"

        if not model_path.exists():
            logger.info("Downloading Piper voice '{}' (~30-60 MB)...", self.voice)
            self._download_voice(model_path, config_path)

        logger.info("Loading Piper voice '{}'", self.voice)
        self._piper = PiperVoice.load(str(model_path), config_path=str(config_path))
        self._sample_rate = self._piper.config.sample_rate
        logger.info("Piper voice loaded (sample_rate={})", self._sample_rate)

    def _download_voice(self, model_path: Path, config_path: Path) -> None:
        """Download a Piper voice model from HuggingFace.

        Args:
            model_path:  Path to save the ONNX model file.
            config_path: Path to save the config JSON file.
        """
        import urllib.request

        base_url = (
            f"https://huggingface.co/rhasspy/piper-voices/resolve/main/"
            f"en/en_US/lessac/medium/"
        )

        # Map voice name to URL path
        voice_parts = self.voice.split("-")
        if len(voice_parts) >= 3:
            lang = voice_parts[0]  # e.g., "en_US"
            lang_short = lang.split("_")[0]  # e.g., "en"
            speaker = voice_parts[1]  # e.g., "lessac"
            quality = voice_parts[2]  # e.g., "medium"
            base_url = (
                f"https://huggingface.co/rhasspy/piper-voices/resolve/main/"
                f"{lang_short}/{lang}/{speaker}/{quality}/"
            )

        onnx_url = f"{base_url}{self.voice}.onnx"
        json_url = f"{base_url}{self.voice}.onnx.json"

        logger.info("Downloading ONNX model from {}", onnx_url)
        urllib.request.urlretrieve(onnx_url, str(model_path))

        logger.info("Downloading config from {}", json_url)
        urllib.request.urlretrieve(json_url, str(config_path))

        logger.info("Voice '{}' downloaded successfully", self.voice)

    def synthesize(self, text: str) -> np.ndarray:
        """Synthesize text to a NumPy audio array.

        Args:
            text: The text to speak. Can be a single sentence or paragraph.

        Returns:
            NumPy float32 array of audio samples at the voice's sample rate.
        """
        if self._piper is None:
            self._load_voice()

        # Collect raw int16 audio from Piper AudioChunks
        audio_arrays: list[np.ndarray] = []
        for chunk in self._piper.synthesize(text):
            audio_arrays.append(np.array(chunk.audio_int16_array, dtype=np.int16))

        if not audio_arrays:
            return np.array([], dtype=np.float32)

        raw = np.concatenate(audio_arrays)
        audio = raw.astype(np.float32) / 32768.0

        return audio

    def speak(self, text: str) -> None:
        """Synthesize text and play it through the default speaker.

        Blocks until playback is complete. For long texts, consider splitting
        into sentences and calling speak() for each (enables streaming feel).

        Args:
            text: The text to speak aloud.
        """
        if not text.strip():
            return

        audio = self.synthesize(text)
        sd.play(audio, samplerate=self._sample_rate)
        sd.wait()  # Block until playback finishes

    def speak_streamed(self, text: str) -> None:
        """Speak text sentence-by-sentence for a streaming feel.

        Splits text on sentence boundaries and speaks each sentence
        as soon as it's synthesized, giving faster perceived response time.

        Args:
            text: The text to speak, potentially multiple sentences.
        """
        import re
        sentences = re.split(r'(?<=[.!?])\s+', text.strip())

        for sentence in sentences:
            sentence = sentence.strip()
            if sentence:
                self.speak(sentence)

    def is_loaded(self) -> bool:
        """Check if the voice model is currently loaded.

        Returns:
            True if the Piper voice is loaded and ready for synthesis.
        """
        return self._piper is not None

    @property
    def sample_rate(self) -> int:
        """The sample rate of the loaded voice model."""
        return self._sample_rate
