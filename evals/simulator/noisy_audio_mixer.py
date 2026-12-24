from __future__ import annotations

import re
from typing import List, Tuple

import numpy as np

SAMPLE_RATE = 16000
# Loudness the Mock TTS / a normal speaking voice sits at; noise levels are expressed relative to it.
REFERENCE_SPEECH_RMS = 0.1

_PROFILE_RE = re.compile(r"^(cafe_chatter|mic_static)_(\d+)db$")


def rms(samples: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(samples.astype(np.float64))))) if samples.size else 0.0


def _unit_rms(x: np.ndarray) -> np.ndarray:
    r = rms(x)
    return x / r if r > 0 else x


def make_noise(kind: str, n_samples: int, seed: int = 0, sample_rate: int = SAMPLE_RATE) -> np.ndarray:
    """Float noise with RMS == 1.0. 'cafe_chatter' = speech-band babble; 'mic_static' = white hiss."""
    rng = np.random.default_rng(seed)
    white = rng.standard_normal(n_samples)
    if kind == "mic_static":
        return _unit_rms(white)
    # Babble: keep only the 300-3400 Hz speech band, then wobble the loudness at syllable rate.
    spectrum = np.fft.rfft(white)
    freqs = np.fft.rfftfreq(n_samples, d=1.0 / sample_rate)
    spectrum[(freqs < 300) | (freqs > 3400)] = 0
    band = np.fft.irfft(spectrum, n=n_samples)
    t = np.arange(n_samples) / sample_rate
    envelope = 0.65 + 0.35 * np.sin(2 * np.pi * 4.0 * t + rng.uniform(0, 6.28))
    return _unit_rms(band * envelope)


def mix_noise(speech_int16: np.ndarray, noise_unit: np.ndarray, snr_db: float) -> np.ndarray:
    """Add noise to speech so that 20*log10(rms(speech)/rms(noise)) == snr_db. Returns int16."""
    speech = speech_int16.astype(np.float64) / 32768.0
    noise = noise_unit[: speech.size]
    if noise.size < speech.size:
        noise = np.resize(noise, speech.size)
    target_noise_rms = rms(speech) / (10 ** (snr_db / 20.0))
    mixed = speech + noise * target_noise_rms
    return (np.clip(mixed, -1.0, 1.0) * 32767).astype(np.int16)


def parse_profile(profile: str) -> Tuple[str, float] | None:
    """'cafe_chatter_12db' -> ('cafe_chatter', 12.0). 'clean'/'hesitation_pauses' -> None."""
    m = _PROFILE_RE.match(profile)
    return (m.group(1), float(m.group(2))) if m else None


def split_frames(pcm: bytes, chunk_ms: int = 20, sample_rate: int = SAMPLE_RATE) -> List[bytes]:
    size = int(sample_rate * chunk_ms / 1000) * 2
    return [pcm[i : i + size] for i in range(0, len(pcm) - size + 1, size)]


def noise_only_frames(profile: str, duration_ms: int, seed: int = 0) -> List[bytes]:
    """Background noise with no speech in it, at the profile's level below normal speech."""
    parsed = parse_profile(profile)
    if parsed is None:
        return []
    kind, snr_db = parsed
    n = int(SAMPLE_RATE * duration_ms / 1000)
    level = REFERENCE_SPEECH_RMS / (10 ** (snr_db / 20.0))
    pcm = (np.clip(make_noise(kind, n, seed) * level, -1, 1) * 32767)
    return split_frames(pcm.astype(np.int16).tobytes())


def speech_like_frames(duration_ms: int, level: float = REFERENCE_SPEECH_RMS) -> List[bytes]:
    """Loud, voiced-sounding tone burst: energy comfortably above the VAD barge-in threshold."""
    n = int(SAMPLE_RATE * duration_ms / 1000)
    t = np.arange(n) / SAMPLE_RATE
    wave = sum(np.sin(2 * np.pi * 140 * k * t) / k for k in (1, 2, 3, 4))
    wave = wave * (0.7 + 0.3 * np.sin(2 * np.pi * 3.0 * t))
    pcm = _unit_rms(wave) * level
    return split_frames((np.clip(pcm, -1, 1) * 32767).astype(np.int16).tobytes())
