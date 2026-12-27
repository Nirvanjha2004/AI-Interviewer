from __future__ import annotations

import numpy as np

from app.voice.vad import VADEventType, VoiceActivityDetector


def make_pcm_chunk(amplitude: float, duration_ms: int = 20, sample_rate: int = 16000) -> bytes:
    """Create a 16-bit mono PCM audio slice (amplitude 0.0 = silence, 0.3 = clear speech)."""
    num_samples = int(sample_rate * duration_ms / 1000)
    t = np.arange(num_samples) / sample_rate
    wave = (amplitude * np.sin(2 * np.pi * 440.0 * t) * 32767).astype(np.int16)
    return wave.tobytes()


def test_silence_never_triggers_speech_events():
    vad = VoiceActivityDetector(
        sample_rate=16000,
        chunk_ms=20,
        energy_threshold=0.02,
        barge_in_ms=200,
        end_of_turn_silence_ms=600,
    )
    silence = make_pcm_chunk(0.0)
    events = [e for _ in range(50) for e in vad.process_chunk(silence)]
    assert events == []
    assert vad.is_speaking is False


def test_short_desk_tap_does_not_trigger_speech_or_barge_in():
    vad = VoiceActivityDetector(
        sample_rate=16000,
        chunk_ms=20,
        energy_threshold=0.02,
        barge_in_ms=200,
        end_of_turn_silence_ms=600,
    )
    tap = make_pcm_chunk(0.25)  # 20ms loud noise
    silence = make_pcm_chunk(0.0)

    # 3 chunks = 60ms tap, followed by silence (below 200ms threshold)
    events = []
    for _ in range(3):
        events.extend(vad.process_chunk(tap, ai_is_speaking=True))
    for _ in range(20):
        events.extend(vad.process_chunk(silence, ai_is_speaking=True))

    assert VADEventType.SPEECH_START not in events
    assert VADEventType.BARGE_IN not in events
    assert vad.is_speaking is False


def test_sustained_speech_triggers_start_and_silence_triggers_end_of_turn():
    vad = VoiceActivityDetector(
        sample_rate=16000,
        chunk_ms=20,
        energy_threshold=0.02,
        barge_in_ms=200,
        end_of_turn_silence_ms=600,
    )
    speech = make_pcm_chunk(0.25)
    silence = make_pcm_chunk(0.0)

    # Speak for 300ms (15 chunks)
    events = []
    for _ in range(15):
        events.extend(vad.process_chunk(speech))
    assert VADEventType.SPEECH_START in events
    assert vad.is_speaking is True

    # Brief 120ms breath pause (6 chunks) should NOT end the turn!
    breath_events = []
    for _ in range(6):
        breath_events.extend(vad.process_chunk(silence))
    assert VADEventType.SPEECH_END not in breath_events
    assert vad.is_speaking is True

    # Keep speaking for 200ms, then pause for 600ms (30 chunks) -> triggers SPEECH_END!
    for _ in range(10):
        vad.process_chunk(speech)
    end_events = []
    for _ in range(30):
        end_events.extend(vad.process_chunk(silence))
    assert VADEventType.SPEECH_END in end_events
    assert vad.is_speaking is False


def test_sustained_speech_while_ai_speaking_emits_barge_in():
    vad = VoiceActivityDetector(
        sample_rate=16000,
        chunk_ms=20,
        energy_threshold=0.02,
        barge_in_ms=200,
        end_of_turn_silence_ms=600,
    )
    speech = make_pcm_chunk(0.30)

    events = []
    for _ in range(12):  # 240ms > 200ms barge-in threshold
        events.extend(vad.process_chunk(speech, ai_is_speaking=True))

    assert VADEventType.BARGE_IN in events
    assert VADEventType.SPEECH_START in events


def feed(vad, pattern: str, ai_is_speaking: bool = False):
    """One character per 20ms chunk: "#" is loud, "." is quiet."""
    sound = {"#": make_pcm_chunk(0.25), ".": make_pcm_chunk(0.0)}
    return [e for c in pattern for e in vad.process_chunk(sound[c], ai_is_speaking=ai_is_speaking)]


def test_gaps_between_syllables_do_not_restart_the_count():
    """Seen in the browser: "I would use a token bucket" took 1.5s to be noticed."""
    assert VADEventType.SPEECH_START in feed(VoiceActivityDetector(), "####..#####.")
    assert VADEventType.BARGE_IN in feed(VoiceActivityDetector(), "####..#######", ai_is_speaking=True)


def test_scattered_clicks_are_not_speech():
    for clicks in ("#.........", "##........", "###......."):  # five loud keystrokes a second
        for ai_is_speaking in (False, True):
            assert feed(VoiceActivityDetector(), clicks * 30, ai_is_speaking) == []


def test_interrupting_the_ai_needs_more_voice_than_starting_to_speak():
    assert VADEventType.SPEECH_START in feed(VoiceActivityDetector(), "#" * 8)
    assert feed(VoiceActivityDetector(), "#" * 9 + "." * 20, ai_is_speaking=True) == []


def test_loud_chunks_from_before_the_silence_do_not_count_for_the_next_turn():
    vad = VoiceActivityDetector()
    assert feed(vad, "#" * 10 + "." * 30)[-1] == VADEventType.SPEECH_END
    assert feed(vad, "#" * 7 + "." * 20) == []
    assert feed(vad, "#" * 7 + "." * 20) == []
