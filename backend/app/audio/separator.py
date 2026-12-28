"""Real-time vocal / background music & SFX separator and sidechain ducking mixer."""

from __future__ import annotations

from typing import List, Optional, Tuple

import numpy as np
from scipy import signal

from app.config import settings


def get_available_separator_modes() -> List[str]:
    modes = ["mid_side_spectral"]
    if settings.enable_demucs:
        try:
            import demucs  # noqa: F401

            modes.insert(0, "demucs_htdemucs")
        except Exception:
            pass
    return modes


def _stft_vocal_mask(
    audio_mono: np.ndarray,
    sample_rate: int,
    side_mono: Optional[np.ndarray] = None,
    vocal_strength: float = 0.85,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Separate approximate vocals vs background music/SFX using STFT spectral + Mid/Side masking.
    Returns (vocals_mono, bgm_residual_mono) both float32 of same length as audio_mono.
    """
    n_samples = len(audio_mono)
    if n_samples < 512:
        return audio_mono.copy(), np.zeros_like(audio_mono)

    nperseg = 1024
    noverlap = 768
    freqs, _, Z_mid = signal.stft(
        audio_mono, fs=sample_rate, nperseg=nperseg, noverlap=noverlap, window="hann"
    )
    mag_mid = np.abs(Z_mid) + 1e-8

    # Dialogue energy sits primarily between ~150 Hz and ~4400 Hz
    band_weight = np.zeros_like(freqs, dtype=np.float32)
    low_ramp = np.clip((freqs - 110.0) / 140.0, 0.0, 1.0)
    high_ramp = np.clip((5200.0 - freqs) / 1400.0, 0.0, 1.0)
    band_weight = (low_ramp * high_ramp)[:, None]

    if side_mono is not None and len(side_mono) == n_samples:
        _, _, Z_side = signal.stft(
            side_mono, fs=sample_rate, nperseg=nperseg, noverlap=noverlap, window="hann"
        )
        mag_side = np.abs(Z_side) + 1e-8
        # Center dominance ratio: near 1.0 when panned center (dialogue), near 0.0 when wide stereo (music/SFX)
        ratio = (mag_mid ** 2) / (mag_mid ** 2 + (1.35 * mag_side) ** 2 + 1e-10)
        vocal_mask = np.clip(ratio * band_weight * vocal_strength, 0.0, 0.94)
    else:
        # Mono fallback: attenuate dominant vocal-band peaks mildly to keep bass & high SFX
        vocal_mask = np.clip(band_weight * 0.62 * vocal_strength, 0.0, 0.72)

    # Smooth mask slightly in time & frequency to avoid musical noise artifacts
    kernel_t = np.ones((1, 3), dtype=np.float32) / 3.0
    vocal_mask = signal.convolve2d(vocal_mask, kernel_t, mode="same", boundary="symm")

    Z_voc = Z_mid * vocal_mask
    Z_bgm = Z_mid * (1.0 - vocal_mask)

    _, voc = signal.istft(Z_voc, fs=sample_rate, nperseg=nperseg, noverlap=noverlap, window="hann")
    _, bgm_mid = signal.istft(Z_bgm, fs=sample_rate, nperseg=nperseg, noverlap=noverlap, window="hann")

    voc = voc[:n_samples].astype(np.float32)
    bgm_mid = bgm_mid[:n_samples].astype(np.float32)
    if len(voc) < n_samples:
        voc = np.pad(voc, (0, n_samples - len(voc)))
        bgm_mid = np.pad(bgm_mid, (0, n_samples - len(bgm_mid)))
    return voc, bgm_mid


def separate_stems(
    audio_stereo_or_mono: np.ndarray,
    sample_rate: int,
    vocal_strength: float = 0.88,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Fast real-time separation returning:
      - vocals_mono: (N,) float32 suitable for ASR & speaker voice profiling
      - bgm_stereo: (N, 2) float32 preserving wide background music & SFX
    """
    if audio_stereo_or_mono.size == 0:
        return np.zeros(0, dtype=np.float32), np.zeros((0, 2), dtype=np.float32)

    if audio_stereo_or_mono.ndim == 2 and audio_stereo_or_mono.shape[1] >= 2:
        left = audio_stereo_or_mono[:, 0].astype(np.float32)
        right = audio_stereo_or_mono[:, 1].astype(np.float32)
        mid = 0.5 * (left + right)
        side = 0.5 * (left - right)

        voc_mono, bgm_mid = _stft_vocal_mask(mid, sample_rate, side_mono=side, vocal_strength=vocal_strength)
        bgm_left = bgm_mid + side
        bgm_right = bgm_mid - side
        bgm_stereo = np.stack([bgm_left, bgm_right], axis=1).astype(np.float32)
        return voc_mono, bgm_stereo

    mono = audio_stereo_or_mono.reshape(-1).astype(np.float32)
    voc_mono, bgm_mono = _stft_vocal_mask(mono, sample_rate, side_mono=None, vocal_strength=vocal_strength)
    bgm_stereo = np.stack([bgm_mono, bgm_mono], axis=1).astype(np.float32)
    return voc_mono, bgm_stereo


def mix_dub_with_bgm(
    dub_mono: np.ndarray,
    bgm_stereo: np.ndarray,
    sample_rate: int,
    preserve_bgm: bool = True,
    bgm_gain: float = 0.85,
    dub_gain: float = 1.0,
    duck_amount: float = 0.45,
) -> np.ndarray:
    """
    Mix synthesized dubbed dialogue (mono) with preserved stereo BGM/SFX using smooth sidechain ducking.
    Always matches the length of bgm_stereo (the exact video chunk window).
    """
    target_len = bgm_stereo.shape[0] if bgm_stereo.ndim == 2 else len(dub_mono)
    if target_len == 0:
        return np.zeros((0, 2), dtype=np.float32)

    dub = np.zeros(target_len, dtype=np.float32)
    if dub_mono.size > 0:
        copy_len = min(target_len, len(dub_mono))
        dub[:copy_len] = dub_mono[:copy_len].astype(np.float32)
        # Apply gentle 15ms fade in/out to avoid clicks between chunks
        fade_len = min(int(0.015 * sample_rate), copy_len // 4)
        if fade_len > 0:
            dub[:fade_len] *= np.linspace(0.0, 1.0, fade_len, dtype=np.float32)
            dub[copy_len - fade_len : copy_len] *= np.linspace(1.0, 0.0, fade_len, dtype=np.float32)

    dub_scaled = dub * float(dub_gain)

    if not preserve_bgm or bgm_stereo.size == 0:
        out = np.stack([dub_scaled, dub_scaled], axis=1)
        return np.tanh(out).astype(np.float32)

    # Smooth RMS envelope of dubbed speech for sidechain ducking of BGM
    win_len = max(64, int(0.06 * sample_rate))
    sq = dub ** 2
    kernel = np.ones(win_len, dtype=np.float32) / win_len
    rms = np.sqrt(np.convolve(sq, kernel, mode="same") + 1e-10)
    speech_active = np.clip((rms - 0.015) / 0.08, 0.0, 1.0)
    # Attack/release smoothing
    smooth_len = max(64, int(0.14 * sample_rate))
    smooth_kernel = np.ones(smooth_len, dtype=np.float32) / smooth_len
    speech_env = np.convolve(speech_active, smooth_kernel, mode="same")

    duck_gain = (1.0 - float(duck_amount) * speech_env)[:, None]
    bgm_ducked = bgm_stereo[:target_len] * float(bgm_gain) * duck_gain

    out = bgm_ducked.copy()
    out[:, 0] += dub_scaled
    out[:, 1] += dub_scaled

    # Soft peak limiter preserves dynamics without digital clipping
    peak = float(np.max(np.abs(out))) if out.size else 0.0
    if peak > 0.96:
        out = np.tanh(out * 0.95)
    return np.clip(out, -1.0, 1.0).astype(np.float32)
