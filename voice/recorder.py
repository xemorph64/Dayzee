"""
voice/recorder.py — Microphone recording with Voice Activity Detection (VAD).

Records audio from the default microphone, using WebRTC VAD to detect
when the user starts and stops speaking. Returns the recorded audio
as a NumPy array ready for transcription.

The recorder uses a ring buffer to capture pre-speech audio (so the
beginning of an utterance isn't clipped) and stops recording after
a configurable silence duration.

Usage:
    from voice.recorder import AudioRecorder
    recorder = AudioRecorder()
    audio = recorder.record_utterance()  # blocks until speech + silence
"""

from __future__ import annotations

import collections
import time
from typing import Optional

import numpy as np
import sounddevice as sd
import webrtcvad
from loguru import logger


class AudioRecorder:
    """Record a single utterance from the microphone using VAD.

    Uses WebRTC VAD to detect speech start/end, then returns the
    recorded audio as a NumPy float32 array at 16 kHz (mono).

    Attributes:
        sample_rate:     Recording sample rate (16000 Hz for Whisper).
        vad_aggressiveness: WebRTC VAD aggressiveness (0–3, higher = more aggressive).
        pre_speech_ms:   Milliseconds of audio to keep before speech starts.
        silence_ms:      Milliseconds of silence before ending recording.
        max_duration_s:  Maximum recording duration in seconds (safety cap).
    """

    # WebRTC VAD only supports these frame durations
    _FRAME_DURATION_MS = 30
    _SAMPLE_RATE = 16000  # Whisper requires 16 kHz

    def __init__(
        self,
        vad_aggressiveness: int = 2,
        pre_speech_ms: int = 300,
        silence_ms: int = 800,
        max_duration_s: float = 30.0,
    ) -> None:
        """Initialise the AudioRecorder.

        Args:
            vad_aggressiveness: WebRTC VAD mode (0=least, 3=most aggressive
                                at filtering non-speech). 2 is a good default.
            pre_speech_ms:      How many ms of pre-speech audio to retain
                                so the start of the utterance isn't clipped.
            silence_ms:         How many ms of continuous silence to wait
                                before considering the utterance complete.
            max_duration_s:     Maximum recording time (seconds) as a safety cap.
        """
        self.vad_aggressiveness = vad_aggressiveness
        self.pre_speech_ms = pre_speech_ms
        self.silence_ms = silence_ms
        self.max_duration_s = max_duration_s

        self._vad = webrtcvad.Vad(vad_aggressiveness)
        self._frame_samples = int(self._SAMPLE_RATE * self._FRAME_DURATION_MS / 1000)
        self._pre_speech_frames = max(1, pre_speech_ms // self._FRAME_DURATION_MS)
        self._silence_frames = max(1, silence_ms // self._FRAME_DURATION_MS)

    def record_utterance(self, timeout_s: Optional[float] = None) -> Optional[np.ndarray]:
        """Record a single utterance from the microphone.

        Blocks until the user speaks and then stops, or until timeout.

        States:
            1. WAITING: Listening for speech onset (VAD detects voice).
            2. RECORDING: Capturing audio, counting silence frames.
            3. DONE: Enough silence detected → return recorded audio.

        Args:
            timeout_s: Maximum seconds to wait for speech to begin.
                       None = wait forever. This does NOT limit the
                       utterance duration (max_duration_s does that).

        Returns:
            NumPy float32 array of recorded audio at 16 kHz, or None
            if timeout_s elapsed without detecting speech.
        """
        ring_buffer = collections.deque(maxlen=self._pre_speech_frames)
        recorded_frames: list[bytes] = []
        is_speaking = False
        silence_count = 0
        start_time = time.monotonic()

        logger.debug("Listening for speech (VAD aggressiveness={})...", self.vad_aggressiveness)

        def audio_callback(indata, frames, time_info, status):
            """Sounddevice callback — writes raw audio bytes to the queue."""
            if status:
                logger.warning("Audio input status: {}", status)
            # Convert float32 → int16 for WebRTC VAD
            audio_int16 = (indata[:, 0] * 32767).astype(np.int16)
            self._audio_queue.append(audio_int16.tobytes())

        self._audio_queue: list[bytes] = []

        with sd.InputStream(
            samplerate=self._SAMPLE_RATE,
            channels=1,
            dtype="float32",
            blocksize=self._frame_samples,
            callback=audio_callback,
        ):
            while True:
                # Wait for audio data
                while not self._audio_queue:
                    time.sleep(0.005)

                frame_bytes = self._audio_queue.pop(0)

                # Check timeout (only before speech starts)
                if not is_speaking and timeout_s is not None:
                    if time.monotonic() - start_time > timeout_s:
                        logger.debug("Timeout waiting for speech")
                        return None

                # Check max duration (after speech starts)
                if is_speaking and time.monotonic() - start_time > self.max_duration_s:
                    logger.debug("Max recording duration reached ({:.1f}s)", self.max_duration_s)
                    break

                # Run VAD on this frame
                try:
                    is_speech = self._vad.is_speech(frame_bytes, self._SAMPLE_RATE)
                except Exception:
                    is_speech = False

                if not is_speaking:
                    # WAITING state: buffer frames, check for speech onset
                    ring_buffer.append(frame_bytes)

                    if is_speech:
                        is_speaking = True
                        silence_count = 0
                        # Prepend buffered frames (captures utterance start)
                        recorded_frames.extend(ring_buffer)
                        ring_buffer.clear()
                        logger.debug("Speech detected — recording...")
                else:
                    # RECORDING state: collect frames, count silence
                    recorded_frames.append(frame_bytes)

                    if is_speech:
                        silence_count = 0
                    else:
                        silence_count += 1

                    if silence_count >= self._silence_frames:
                        logger.debug(
                            "End of speech detected ({} frames, {:.1f}s silence)",
                            len(recorded_frames),
                            silence_count * self._FRAME_DURATION_MS / 1000,
                        )
                        break

        if not recorded_frames:
            return None

        # Combine frames → float32 numpy array
        raw = b"".join(recorded_frames)
        audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0

        logger.debug("Recorded {:.2f}s of audio", len(audio) / self._SAMPLE_RATE)
        return audio

    @property
    def sample_rate(self) -> int:
        """The recording sample rate (always 16000 Hz for Whisper)."""
        return self._SAMPLE_RATE
