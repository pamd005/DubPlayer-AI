"""FFmpeg utilities: discovery, probing (no ffprobe required), chunk extraction, time-stretch, and encoding."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, Optional, Tuple

import numpy as np
import soundfile as sf


_FFMPEG_CACHE: Optional[str] = None


def get_ffmpeg_exe() -> str:
    """Locate ffmpeg executable (system PATH first, then imageio-ffmpeg bundled binary)."""
    global _FFMPEG_CACHE
    if _FFMPEG_CACHE and Path(_FFMPEG_CACHE).exists():
        return _FFMPEG_CACHE

    sys_ffmpeg = shutil.which("ffmpeg")
    if sys_ffmpeg:
        _FFMPEG_CACHE = sys_ffmpeg
        return sys_ffmpeg

    try:
        import imageio_ffmpeg

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).exists():
            _FFMPEG_CACHE = exe
            return exe
    except Exception:
        pass

    raise RuntimeError("FFmpeg not found. Install ffmpeg or imageio-ffmpeg.")


def get_ffprobe_exe() -> Optional[str]:
    return shutil.which("ffprobe")


def _parse_duration_str(raw: str) -> float:
    m = re.match(r"(\d+):(\d+):(\d+(?:\.\d+)?)", raw.strip())
    if not m:
        return 0.0
    hours, mins, secs = int(m.group(1)), int(m.group(2)), float(m.group(3))
    return hours * 3600.0 + mins * 60.0 + secs


def probe_video(path: Path) -> Dict:
    """Probe video metadata using ffmpeg stderr (works even without ffprobe)."""
    ffmpeg = get_ffmpeg_exe()
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
    )
    info_text = (proc.stderr or "") + "\n" + (proc.stdout or "")

    duration_sec = 0.0
    m_dur = re.search(r"Duration:\s*(\d+:\d+:\d+(?:\.\d+)?)", info_text)
    if m_dur:
        duration_sec = _parse_duration_str(m_dur.group(1))

    format_name = path.suffix.lstrip(".").lower()
    m_fmt = re.search(r"Input #0,\s*([^,\n]+)", info_text)
    if m_fmt:
        format_name = m_fmt.group(1).strip()

    width, height, fps, video_codec = 0, 0, 0.0, ""
    m_vid = re.search(r"Stream #.*Video:\s*([a-zA-Z0-9_]+).*?(\d{2,5})x(\d{2,5})", info_text)
    if m_vid:
        video_codec = m_vid.group(1)
        width = int(m_vid.group(2))
        height = int(m_vid.group(3))
        m_fps = re.search(r"(\d+(?:\.\d+)?)\s*fps", info_text[m_vid.start() : m_vid.start() + 260])
        if m_fps:
            fps = float(m_fps.group(1))

    has_audio = False
    audio_codec = ""
    audio_sample_rate = 0
    audio_channels = 0
    m_aud = re.search(r"Stream #.*Audio:\s*([a-zA-Z0-9_]+)([^\n]*)", info_text)
    if m_aud:
        has_audio = True
        audio_codec = m_aud.group(1)
        rest = m_aud.group(2)
        m_sr = re.search(r"(\d+)\s*Hz", rest)
        if m_sr:
            audio_sample_rate = int(m_sr.group(1))
        if "mono" in rest.lower() or "1 channels" in rest.lower():
            audio_channels = 1
        elif "stereo" in rest.lower() or "2 channels" in rest.lower():
            audio_channels = 2
        elif "5.1" in rest:
            audio_channels = 6
        elif "7.1" in rest:
            audio_channels = 8
        else:
            audio_channels = 2

    return {
        "duration_sec": round(duration_sec, 3),
        "width": width,
        "height": height,
        "fps": round(fps, 2),
        "video_codec": video_codec,
        "audio_codec": audio_codec,
        "audio_sample_rate": audio_sample_rate,
        "audio_channels": audio_channels,
        "has_audio": has_audio,
        "format_name": format_name,
        "size_bytes": path.stat().st_size if path.exists() else 0,
    }


def extract_audio_window(
    video_path: Path,
    start_sec: float,
    duration_sec: float,
    sample_rate: int = 24000,
    channels: int = 2,
) -> np.ndarray:
    """
    Extract an audio window from a video file as float32 numpy array.
    Returns shape (num_samples,) if channels==1, else (num_samples, channels).
    """
    ffmpeg = get_ffmpeg_exe()
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{max(0.0, start_sec):.3f}",
        "-t",
        f"{max(0.05, duration_sec):.3f}",
        "-i",
        str(video_path),
        "-vn",
        "-sn",
        "-dn",
        "-ac",
        str(channels),
        "-ar",
        str(sample_rate),
        "-f",
        "f32le",
        "-acodec",
        "pcm_f32le",
        "pipe:1",
    ]
    proc = subprocess.run(cmd, capture_output=True, timeout=30)
    if proc.returncode != 0 or not proc.stdout:
        target_len = int(round(duration_sec * sample_rate))
        if channels == 1:
            return np.zeros(target_len, dtype=np.float32)
        return np.zeros((target_len, channels), dtype=np.float32)

    audio = np.frombuffer(proc.stdout, dtype=np.float32).copy()
    if channels == 1:
        return audio
    usable = (len(audio) // channels) * channels
    return audio[:usable].reshape(-1, channels)


def resample_audio(audio: np.ndarray, orig_sr: int, target_sr: int) -> np.ndarray:
    """Fast polyphase resampling for 1D or 2D audio arrays."""
    if orig_sr == target_sr or audio.size == 0:
        return audio.astype(np.float32, copy=False)
    from math import gcd
    from scipy.signal import resample_poly

    g = gcd(int(orig_sr), int(target_sr))
    up = int(target_sr) // g
    down = int(orig_sr) // g
    if audio.ndim == 1:
        return resample_poly(audio, up, down).astype(np.float32)
    return resample_poly(audio, up, down, axis=0).astype(np.float32)


def decode_audio_bytes_to_pcm(
    audio_bytes: bytes,
    target_sr: int = 24000,
    channels: int = 1,
    input_format: str = "mp3",
) -> Tuple[np.ndarray, int]:
    """Decode compressed audio bytes (mp3/wav/ogg) to float32 PCM using FFmpeg."""
    if not audio_bytes:
        return np.zeros(0, dtype=np.float32), target_sr
    ffmpeg = get_ffmpeg_exe()
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        input_format,
        "-i",
        "pipe:0",
        "-ac",
        str(channels),
        "-ar",
        str(target_sr),
        "-f",
        "f32le",
        "-acodec",
        "pcm_f32le",
        "pipe:1",
    ]
    proc = subprocess.run(cmd, input=audio_bytes, capture_output=True, timeout=20)
    if proc.returncode != 0 or not proc.stdout:
        # Fallback without explicit format hint
        cmd_auto = [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            "pipe:0",
            "-ac",
            str(channels),
            "-ar",
            str(target_sr),
            "-f",
            "f32le",
            "-acodec",
            "pcm_f32le",
            "pipe:1",
        ]
        proc = subprocess.run(cmd_auto, input=audio_bytes, capture_output=True, timeout=20)
        if proc.returncode != 0 or not proc.stdout:
            return np.zeros(0, dtype=np.float32), target_sr

    pcm = np.frombuffer(proc.stdout, dtype=np.float32).copy()
    if channels > 1:
        usable = (len(pcm) // channels) * channels
        pcm = pcm[:usable].reshape(-1, channels)
    return pcm, target_sr


def _build_atempo_chain(speed: float) -> str:
    """Build chained ffmpeg atempo filter (each stage must be in [0.5, 2.0])."""
    parts = []
    remaining = speed
    while remaining > 2.0:
        parts.append("atempo=2.0")
        remaining /= 2.0
    while remaining < 0.5:
        parts.append("atempo=0.5")
        remaining *= 2.0
    parts.append(f"atempo={remaining:.4f}")
    return ",".join(parts)


def time_stretch_pcm(audio: np.ndarray, sample_rate: int, ratio: float) -> np.ndarray:
    """
    Time-stretch mono float32 PCM by speed factor `ratio` (>1.0 speeds up / shortens duration)
    using FFmpeg atempo (pitch-preserving).
    """
    if audio.size == 0 or abs(ratio - 1.0) < 0.03:
        return audio.astype(np.float32, copy=False)

    ratio = float(np.clip(ratio, 0.72, 1.48))
    ffmpeg = get_ffmpeg_exe()
    af = _build_atempo_chain(ratio)

    mono = audio if audio.ndim == 1 else audio.mean(axis=1)
    pcm_in = mono.astype(np.float32).tobytes()
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "f32le",
        "-ar",
        str(sample_rate),
        "-ac",
        "1",
        "-i",
        "pipe:0",
        "-filter:a",
        af,
        "-f",
        "f32le",
        "-acodec",
        "pcm_f32le",
        "pipe:1",
    ]
    proc = subprocess.run(cmd, input=pcm_in, capture_output=True, timeout=15)
    if proc.returncode != 0 or not proc.stdout:
        return mono.astype(np.float32)
    return np.frombuffer(proc.stdout, dtype=np.float32).copy()


def encode_pcm_to_mp3_bytes(audio: np.ndarray, sample_rate: int = 24000, bitrate: str = "128k") -> bytes:
    """Encode float32 mono or stereo PCM to MP3 bytes via FFmpeg."""
    if audio.size == 0:
        return b""
    ffmpeg = get_ffmpeg_exe()
    channels = 1 if audio.ndim == 1 else audio.shape[1]
    clipped = np.clip(audio, -1.0, 1.0).astype(np.float32)
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "f32le",
        "-ar",
        str(sample_rate),
        "-ac",
        str(channels),
        "-i",
        "pipe:0",
        "-codec:a",
        "libmp3lame",
        "-b:a",
        bitrate,
        "-f",
        "mp3",
        "pipe:1",
    ]
    proc = subprocess.run(cmd, input=clipped.tobytes(), capture_output=True, timeout=20)
    if proc.returncode != 0:
        # Fallback to WAV bytes in case libmp3lame is unavailable
        return encode_pcm_to_wav_bytes(clipped, sample_rate)
    return proc.stdout


def encode_pcm_to_wav_bytes(audio: np.ndarray, sample_rate: int = 24000) -> bytes:
    """Encode float32 PCM to WAV bytes in memory."""
    import io

    buf = io.BytesIO()
    sf.write(buf, np.clip(audio, -1.0, 1.0).astype(np.float32), sample_rate, format="WAV", subtype="PCM_16")
    return buf.getvalue()


def create_demo_video_if_missing(target_path: Path) -> Optional[Path]:
    """
    Create a real playable sample MP4 with spoken English dialogue + stereo background music pad
    using Edge-TTS + numpy + FFmpeg so users can immediately test live dubbing out of the box!
    """
    if target_path.exists() and target_path.stat().st_size > 10_000:
        return target_path
    try:
        import asyncio
        import edge_tts

        script_lines = [
            (0.4, "en-US-GuyNeural", "Welcome aboard the orbital station. Systems are coming online now."),
            (4.8, "en-US-AriaNeural", "Thank you commander. The navigation signals from Earth look crystal clear."),
            (9.6, "en-US-GuyNeural", "Prepare the science bay. In five minutes we begin our first deep space scan."),
            (15.0, "en-US-AriaNeural", "I will monitor the telemetry and keep the audio channel open for updates."),
            (20.0, "en-US-GuyNeural", "Remember, the whole team back home is counting on this mission."),
        ]
        sr = 24000
        total_sec = 25.5
        n_total = int(sr * total_sec)

        # Synthesize warm cinematic stereo ambient music pad + subtle rhythmic pulse
        t = np.linspace(0, total_sec, n_total, endpoint=False, dtype=np.float32)
        chord1 = (np.sin(2 * np.pi * 110.0 * t) + 0.5 * np.sin(2 * np.pi * 164.81 * t) + 0.4 * np.sin(2 * np.pi * 220.0 * t))
        chord2 = (np.sin(2 * np.pi * 130.81 * t) + 0.5 * np.sin(2 * np.pi * 196.0 * t) + 0.4 * np.sin(2 * np.pi * 261.63 * t))
        blend = 0.5 + 0.5 * np.sin(2 * np.pi * 0.08 * t)
        pad = (chord1 * (1.0 - blend) + chord2 * blend)
        pulse = 0.35 + 0.65 * (0.5 + 0.5 * np.sin(2 * np.pi * 1.0 * t)) ** 4
        left_bgm = 0.08 * pad * pulse + 0.025 * np.sin(2 * np.pi * 329.63 * t + 0.7)
        right_bgm = 0.08 * pad * pulse - 0.025 * np.sin(2 * np.pi * 329.63 * t - 0.7)
        mix = np.stack([left_bgm, right_bgm], axis=1).astype(np.float32)

        async def _synth(voice: str, text: str) -> bytes:
            comm = edge_tts.Communicate(text, voice)
            chunks = []
            async for ch in comm.stream():
                if ch["type"] == "audio":
                    chunks.append(ch["data"])
            return b"".join(chunks)

        async def _build_all():
            for offset_s, voice, text in script_lines:
                mp3 = await _synth(voice, text)
                pcm, _ = decode_audio_bytes_to_pcm(mp3, target_sr=sr, channels=1, input_format="mp3")
                start_idx = int(offset_s * sr)
                end_idx = min(n_total, start_idx + len(pcm))
                if end_idx > start_idx:
                    # Place dialogue in center (like cinema mix) so BGM separation shines!
                    seg = pcm[: end_idx - start_idx] * 0.85
                    mix[start_idx:end_idx, 0] += seg
                    mix[start_idx:end_idx, 1] += seg

        asyncio.run(_build_all())
        mix = np.tanh(mix)

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
            wav_path = Path(tf.name)
        try:
            sf.write(str(wav_path), mix, sr, subtype="PCM_16")
            ffmpeg = get_ffmpeg_exe()
            # Generate sleek dark sci-fi visual with live animated waveform + title overlay
            cmd = [
                ffmpeg,
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                f"color=c=#0b1020:s=1280x720:r=24:d={total_sec}",
                "-i",
                str(wav_path),
                "-filter_complex",
                "[1:a]showwaves=s=1280x260:mode=cline:colors=#22d3ee|#818cf8:rate=24[wave];"
                "[0:v][wave]overlay=0:260[v]",
                "-map",
                "[v]",
                "-map",
                "1:a",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "160k",
                "-shortest",
                str(target_path),
            ]
            subprocess.run(cmd, check=True, timeout=60)
        finally:
            if wav_path.exists():
                os.unlink(wav_path)
        return target_path
    except Exception as exc:
        print(f"[DubPlayer] Could not auto-generate demo video: {exc}")
        return None
