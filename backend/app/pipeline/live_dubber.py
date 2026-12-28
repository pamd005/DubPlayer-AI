"""
Real-time rolling-window AI dubbing pipeline.

Processes short audio windows ahead of the playback cursor (targeting 2–5s latency)
without pre-processing the entire video file first.
"""

from __future__ import annotations

import asyncio
import base64
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

from app.ai.asr import asr_engine
from app.ai.translator import translator_engine
from app.ai.tts import synthesize_edge_tts
from app.ai.voice_clone import (
    SpeakerVoiceProfile,
    apply_voice_clone_transfer,
    classify_gender_from_f0,
    estimate_pitch_f0,
    extract_or_update_profile,
)
from app.audio.ffmpeg_utils import (
    encode_pcm_to_mp3_bytes,
    extract_audio_window,
    resample_audio,
    time_stretch_pcm,
)
from app.audio.separator import mix_dub_with_bgm, separate_stems
from app.config import get_language_name, normalize_lang, settings
from app.schemas import SegmentTelemetry, SessionCreateRequest, SessionInfo, WSChunkMessage


@dataclass
class DubSession:
    session_id: str
    video_id: str
    video_path: Path
    duration_sec: float
    source_language: str
    target_language: str
    voice_cloning_consent: bool
    voice_mode: str
    preserve_bgm: bool
    bgm_gain: float
    dub_gain: float
    duck_amount: float
    translator_engine: str
    chunk_seconds: float
    speaker_profile: SpeakerVoiceProfile = field(default_factory=SpeakerVoiceProfile)
    chunk_cache: Dict[Tuple, WSChunkMessage] = field(default_factory=dict)
    created_at: float = field(default_factory=time.time)

    def revoke_voice_profile(self) -> None:
        """Immediately wipe ephemeral speaker voice characteristics."""
        self.voice_cloning_consent = False
        self.speaker_profile = SpeakerVoiceProfile(consent_granted=False)

    def to_info(self) -> SessionInfo:
        return SessionInfo(
            session_id=self.session_id,
            video_id=self.video_id,
            source_language=self.source_language,
            target_language=self.target_language,
            voice_cloning_consent=self.voice_cloning_consent,
            voice_mode=self.voice_mode,
            preserve_bgm=self.preserve_bgm,
            bgm_gain=self.bgm_gain,
            dub_gain=self.dub_gain,
            duck_amount=self.duck_amount,
            translator_engine=self.translator_engine,
            chunk_seconds=self.chunk_seconds,
            ws_url=f"/ws/dub/{self.session_id}",
        )


def _find_speech_bounds(vocals_mono: np.ndarray, sr: int) -> Tuple[int, int]:
    """Find approximate first/last active speech sample indices within the chunk."""
    if vocals_mono.size < 256:
        return 0, len(vocals_mono)
    win = max(64, int(0.03 * sr))
    sq = vocals_mono ** 2
    rms = np.sqrt(np.convolve(sq, np.ones(win, dtype=np.float32) / win, mode="same") + 1e-12)
    peak_rms = float(np.max(rms))
    if peak_rms < 0.012:
        return 0, len(vocals_mono)
    thresh = max(0.012, peak_rms * 0.16)
    active = np.where(rms >= thresh)[0]
    if active.size == 0:
        return 0, len(vocals_mono)
    start_i = max(0, int(active[0]) - int(0.06 * sr))
    end_i = min(len(vocals_mono), int(active[-1]) + int(0.10 * sr))
    return start_i, max(start_i + int(0.4 * sr), end_i)


class LiveDubbingManager:
    def __init__(self) -> None:
        self.sessions: Dict[str, DubSession] = {}

    def create_session(
        self, req: SessionCreateRequest, video_path: Path, duration_sec: float
    ) -> DubSession:
        sid = uuid.uuid4().hex[:12]
        src = normalize_lang(req.source_language) if req.source_language else "auto"
        dst = normalize_lang(req.target_language or "hi")
        chunk_s = float(req.chunk_seconds or settings.chunk_seconds)
        sess = DubSession(
            session_id=sid,
            video_id=req.video_id,
            video_path=video_path,
            duration_sec=duration_sec,
            source_language=src,
            target_language=dst,
            voice_cloning_consent=bool(req.voice_cloning_consent),
            voice_mode=req.voice_mode or "auto",
            preserve_bgm=bool(req.preserve_bgm),
            bgm_gain=float(req.bgm_gain),
            dub_gain=float(req.dub_gain),
            duck_amount=float(req.duck_amount),
            translator_engine=req.translator_engine or "auto",
            chunk_seconds=chunk_s,
        )
        sess.speaker_profile.consent_granted = sess.voice_cloning_consent
        self.sessions[sid] = sess
        return sess

    def get_session(self, session_id: str) -> Optional[DubSession]:
        return self.sessions.get(session_id)

    def delete_session(self, session_id: str) -> bool:
        sess = self.sessions.pop(session_id, None)
        if sess:
            sess.revoke_voice_profile()
            sess.chunk_cache.clear()
            return True
        return False

    def active_count(self) -> int:
        return len(self.sessions)

    async def process_chunk(
        self,
        session: DubSession,
        chunk_index: int,
        start_sec: float,
        duration_sec: float,
    ) -> WSChunkMessage:
        """Process a single live audio window and return the synchronized dubbed chunk message."""
        t_start_all = time.perf_counter()
        end_sec = min(session.duration_sec, start_sec + duration_sec) if session.duration_sec > 0 else start_sec + duration_sec
        actual_dur = max(0.0, end_sec - start_sec)

        cache_key = (
            round(start_sec, 2),
            round(actual_dur, 2),
            session.target_language,
            session.voice_cloning_consent,
            session.voice_mode,
            session.preserve_bgm,
            round(session.bgm_gain, 2),
            round(session.dub_gain, 2),
            round(session.duck_amount, 2),
            session.translator_engine,
        )
        cached = session.chunk_cache.get(cache_key)
        if cached is not None:
            return cached.model_copy(update={"chunk_index": chunk_index})

        sr = settings.sample_rate
        telem = SegmentTelemetry()

        # 1. Extract stereo PCM chunk via FFmpeg
        t0 = time.perf_counter()
        audio_stereo = await asyncio.to_thread(
            extract_audio_window, session.video_path, start_sec, actual_dur, sr, 2
        )
        telem.extract_ms = round((time.perf_counter() - t0) * 1000.0, 1)

        if audio_stereo.size == 0:
            return WSChunkMessage(
                session_id=session.session_id,
                chunk_index=chunk_index,
                start_sec=round(start_sec, 3),
                end_sec=round(end_sec, 3),
                source_language=session.source_language,
                target_language=session.target_language,
                original_text="",
                translated_text="",
                has_speech=False,
                voice_used="none",
                voice_clone_applied=False,
                speaker_gender=session.speaker_profile.gender_hint,
                speaker_pitch_hz=round(session.speaker_profile.median_f0_hz, 1),
                bgm_preserved=session.preserve_bgm,
                time_stretch_ratio=1.0,
                audio_format="mp3",
                sample_rate=sr,
                duration_sec=round(actual_dur, 3),
                audio_base64="",
                telemetry=telem,
            )

        # 2. Real-time Mid/Side + STFT vocal/BGM stem separation
        t0 = time.perf_counter()
        vocals_mono, bgm_stereo = await asyncio.to_thread(separate_stems, audio_stereo, sr)
        telem.separate_ms = round((time.perf_counter() - t0) * 1000.0, 1)

        # 3. ASR + optional auto language detection on 16kHz audio
        mix_mono = audio_stereo.mean(axis=1).astype(np.float32) if audio_stereo.ndim == 2 else audio_stereo
        asr_input_16k = await asyncio.to_thread(resample_audio, mix_mono, sr, settings.asr_sample_rate)
        lang_hint = None if session.source_language == "auto" else session.source_language
        asr_res = await asyncio.to_thread(asr_engine.transcribe, asr_input_16k, lang_hint, True, 1)
        telem.asr_ms = asr_res.elapsed_ms

        if session.source_language == "auto" and asr_res.language_probability >= 0.45:
            session.source_language = asr_res.language

        original_text = asr_res.text.strip()
        has_speech = bool(original_text)

        # 4. Update speaker profile (pitch/gender always for voice matching; timbre envelope ONLY with consent)
        active_gender = session.speaker_profile.gender_hint
        active_pitch = session.speaker_profile.median_f0_hz
        if has_speech:
            chunk_f0, _ = await asyncio.to_thread(estimate_pitch_f0, vocals_mono, sr)
            if chunk_f0 > 0:
                active_pitch = chunk_f0
                active_gender = classify_gender_from_f0(chunk_f0)
            await asyncio.to_thread(
                extract_or_update_profile,
                vocals_mono,
                sr,
                session.voice_cloning_consent,
                session.speaker_profile,
            )

        translated_text = ""
        translator_used = "none"
        voice_used = "none"
        clone_applied = False
        stretch_ratio = 1.0
        dub_aligned = np.zeros(len(vocals_mono), dtype=np.float32)

        if has_speech:
            # 5. Live translation
            src_lang = asr_res.language if session.source_language == "auto" else session.source_language
            try:
                translated_text, translator_used, trans_ms = await translator_engine.translate(
                    original_text, src_lang, session.target_language, session.translator_engine
                )
                telem.translate_ms = trans_ms
            except Exception as exc:
                print(f"[Pipeline] Translation error: {exc}")
                translated_text = original_text
                translator_used = "fallback_original"

            # 6. Neural TTS (Edge-TTS with per-chunk speaker gender-matched voice)
            if translated_text:
                dub_pcm, voice_used, tts_ms = await synthesize_edge_tts(
                    translated_text,
                    session.target_language,
                    speaker_gender=active_gender,
                    target_sr=sr,
                )
                telem.tts_ms = tts_ms

                # 7. Consent-gated voice cloning / speaker timbre transfer
                if (
                    dub_pcm.size > 0
                    and session.voice_cloning_consent
                    and session.voice_mode in ("auto", "clone")
                ):
                    dub_pcm, clone_applied, clone_ms = await asyncio.to_thread(
                        apply_voice_clone_transfer, dub_pcm, sr, session.speaker_profile
                    )
                    telem.clone_ms = clone_ms

                # 8. Timing synchronization: fit dubbed utterance inside original speech bounds
                if dub_pcm.size > 0:
                    s_idx, e_idx = _find_speech_bounds(vocals_mono, sr)
                    avail_samples = max(int(0.6 * sr), len(vocals_mono) - s_idx)
                    # Prefer fitting original active span, allowing slight overflow into trailing pause
                    target_samples = min(avail_samples, max(int(0.75 * sr), e_idx - s_idx + int(0.35 * sr)))
                    if len(dub_pcm) > int(target_samples * 1.05):
                        stretch_ratio = float(np.clip(len(dub_pcm) / float(target_samples), 1.0, 1.42))
                        dub_pcm = await asyncio.to_thread(time_stretch_pcm, dub_pcm, sr, stretch_ratio)
                    elif len(dub_pcm) < int(target_samples * 0.68) and (e_idx - s_idx) > int(1.0 * sr):
                        stretch_ratio = float(np.clip(len(dub_pcm) / float(target_samples), 0.85, 1.0))
                        dub_pcm = await asyncio.to_thread(time_stretch_pcm, dub_pcm, sr, stretch_ratio)

                    copy_len = min(len(dub_aligned) - s_idx, len(dub_pcm))
                    if copy_len > 0:
                        dub_aligned[s_idx : s_idx + copy_len] = dub_pcm[:copy_len]

        # 9. Mix dubbed dialogue + preserved stereo BGM/SFX with sidechain ducking
        t0 = time.perf_counter()
        if has_speech:
            mixed_stereo = await asyncio.to_thread(
                mix_dub_with_bgm,
                dub_aligned,
                bgm_stereo,
                sr,
                session.preserve_bgm,
                session.bgm_gain,
                session.dub_gain,
                session.duck_amount,
            )
        else:
            # Non-speech action/music segment: keep original stereo BGM/SFX cleanly untouched!
            mixed_stereo = (audio_stereo * (session.bgm_gain if session.preserve_bgm else 0.0)).astype(np.float32)

        mp3_bytes = await asyncio.to_thread(encode_pcm_to_mp3_bytes, mixed_stereo, sr, "128k")
        telem.mix_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        telem.total_ms = round((time.perf_counter() - t_start_all) * 1000.0, 1)

        audio_b64 = base64.b64encode(mp3_bytes).decode("ascii") if mp3_bytes else ""
        msg = WSChunkMessage(
            session_id=session.session_id,
            chunk_index=chunk_index,
            start_sec=round(start_sec, 3),
            end_sec=round(end_sec, 3),
            source_language=asr_res.language if has_speech else session.source_language,
            target_language=session.target_language,
            original_text=original_text,
            translated_text=translated_text,
            has_speech=has_speech,
            voice_used=voice_used,
            voice_clone_applied=clone_applied,
            speaker_gender=active_gender,
            speaker_pitch_hz=round(float(active_pitch), 1),
            bgm_preserved=session.preserve_bgm,
            time_stretch_ratio=round(stretch_ratio, 3),
            audio_format="mp3",
            sample_rate=sr,
            duration_sec=round(actual_dur, 3),
            audio_base64=audio_b64,
            telemetry=telem,
            extra={
                "source_language_name": get_language_name(asr_res.language),
                "target_language_name": get_language_name(session.target_language),
                "translator_used": translator_used,
                "asr_engine": asr_res.engine,
                "speaker_profile": session.speaker_profile.to_public_dict(),
            },
        )

        # Keep bounded cache for instant replay/toggle
        if len(session.chunk_cache) > 120:
            oldest_key = next(iter(session.chunk_cache))
            session.chunk_cache.pop(oldest_key, None)
        session.chunk_cache[cache_key] = msg
        return msg


dub_manager = LiveDubbingManager()
