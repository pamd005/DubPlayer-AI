"""Pydantic schemas for DubPlayer AI REST and WebSocket APIs."""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class LanguageInfo(BaseModel):
    code: str
    name: str
    native_name: str
    flag: str
    featured: bool = False
    voice_female: str
    voice_male: str
    xtts_supported: bool = False


class VideoMetadata(BaseModel):
    video_id: str
    filename: str
    size_bytes: int
    duration_sec: float
    width: int = 0
    height: int = 0
    fps: float = 0.0
    video_codec: str = ""
    audio_codec: str = ""
    audio_channels: int = 0
    audio_sample_rate: int = 0
    has_audio: bool = True
    format_name: str = ""
    stream_url: str
    is_sample: bool = False


class DetectLanguageResponse(BaseModel):
    video_id: str
    language: str
    language_name: str
    confidence: float
    prompt: str
    sample_text: str = ""
    speaker_gender_hint: str = "neutral"
    speaker_pitch_hz: float = 0.0
    suggested_targets: List[LanguageInfo] = Field(default_factory=list)
    asr_engine: str = ""
    elapsed_ms: float = 0.0


class SessionCreateRequest(BaseModel):
    video_id: str
    source_language: Optional[str] = None
    target_language: str = "hi"
    voice_cloning_consent: bool = False
    voice_mode: str = "auto"  # auto | clone | neural
    preserve_bgm: bool = True
    bgm_gain: float = Field(default=0.82, ge=0.0, le=1.5)
    dub_gain: float = Field(default=1.0, ge=0.0, le=2.0)
    duck_amount: float = Field(default=0.45, ge=0.0, le=1.0)
    translator_engine: str = "auto"
    chunk_seconds: Optional[float] = Field(default=None, ge=2.0, le=8.0)


class SessionInfo(BaseModel):
    session_id: str
    video_id: str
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
    ws_url: str


class EngineStatus(BaseModel):
    ffmpeg_available: bool
    ffmpeg_path: str
    asr_engine: str
    whisper_model: str
    cuda_available: bool
    gpu_name: str
    translator_engines: List[str]
    tts_engine: str
    voice_clone_modes: List[str]
    separator_modes: List[str]
    active_sessions: int


class SegmentTelemetry(BaseModel):
    extract_ms: float = 0.0
    separate_ms: float = 0.0
    asr_ms: float = 0.0
    translate_ms: float = 0.0
    tts_ms: float = 0.0
    clone_ms: float = 0.0
    mix_ms: float = 0.0
    total_ms: float = 0.0


class WSChunkMessage(BaseModel):
    type: str = "dub_chunk"
    session_id: str
    chunk_index: int
    start_sec: float
    end_sec: float
    source_language: str
    target_language: str
    original_text: str
    translated_text: str
    has_speech: bool
    voice_used: str
    voice_clone_applied: bool
    speaker_gender: str
    speaker_pitch_hz: float
    bgm_preserved: bool
    time_stretch_ratio: float
    audio_format: str = "mp3"
    sample_rate: int = 24000
    duration_sec: float
    audio_base64: str = ""
    telemetry: SegmentTelemetry
    extra: Dict[str, Any] = Field(default_factory=dict)
