"""Real streaming neural TTS via Microsoft Edge-TTS with Indian & global languages and speaker pitch matching."""

from __future__ import annotations

import time
from typing import Tuple

import edge_tts
import numpy as np

from app.audio.ffmpeg_utils import decode_audio_bytes_to_pcm
from app.config import SUPPORTED_LANGUAGES, normalize_lang


def select_voice(target_lang: str, speaker_gender: str = "neutral") -> str:
    """Pick the best natural neural voice matching target language and original speaker gender."""
    norm = normalize_lang(target_lang)
    spec = SUPPORTED_LANGUAGES.get(norm)
    if not spec:
        return "hi-IN-SwaraNeural" if speaker_gender == "female" else "hi-IN-MadhurNeural"
    if speaker_gender == "male":
        return spec.edge_male
    return spec.edge_female


async def synthesize_edge_tts(
    text: str,
    target_lang: str,
    speaker_gender: str = "neutral",
    rate: str = "+0%",
    pitch: str = "+0Hz",
    target_sr: int = 24000,
) -> Tuple[np.ndarray, str, float]:
    """
    Stream neural speech synthesis using Edge-TTS and return (mono_float32_pcm, voice_name, elapsed_ms).
    """
    t0 = time.perf_counter()
    cleaned = (text or "").strip()
    voice = select_voice(target_lang, speaker_gender)
    if not cleaned:
        return np.zeros(0, dtype=np.float32), voice, 0.0

    communicate = edge_tts.Communicate(
        text=cleaned,
        voice=voice,
        rate=rate,
        pitch=pitch,
    )
    mp3_chunks = []
    async for chunk in communicate.stream():
        if chunk.get("type") == "audio":
            mp3_chunks.append(chunk["data"])

    mp3_bytes = b"".join(mp3_chunks)
    if not mp3_bytes:
        return np.zeros(0, dtype=np.float32), voice, round((time.perf_counter() - t0) * 1000.0, 1)

    pcm, _ = decode_audio_bytes_to_pcm(mp3_bytes, target_sr=target_sr, channels=1, input_format="mp3")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return pcm, voice, round(elapsed_ms, 1)
