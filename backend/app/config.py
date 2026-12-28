"""Configuration and supported language/voice definitions for DubPlayer AI."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
UPLOADS_DIR = DATA_DIR / "uploads"
CACHE_DIR = DATA_DIR / "cache"
SAMPLES_DIR = DATA_DIR / "samples"
WEB_PLAYER_DIR = BASE_DIR / "web_player"

for _d in (DATA_DIR, UPLOADS_DIR, CACHE_DIR, SAMPLES_DIR):
    _d.mkdir(parents=True, exist_ok=True)


@dataclass(frozen=True)
class LanguageSpec:
    code: str
    name: str
    native_name: str
    translator_code: str
    edge_female: str
    edge_male: str
    flag: str
    featured: bool = False
    xtts_supported: bool = False


SUPPORTED_LANGUAGES: Dict[str, LanguageSpec] = {
    "hi": LanguageSpec(
        code="hi",
        name="Hindi",
        native_name="हिन्दी",
        translator_code="hi",
        edge_female="hi-IN-SwaraNeural",
        edge_male="hi-IN-MadhurNeural",
        flag="🇮🇳",
        featured=True,
        xtts_supported=True,
    ),
    "en": LanguageSpec(
        code="en",
        name="English",
        native_name="English",
        translator_code="en",
        edge_female="en-IN-NeerjaNeural",
        edge_male="en-IN-PrabhatNeural",
        flag="🇬🇧",
        featured=True,
        xtts_supported=True,
    ),
    "mr": LanguageSpec(
        code="mr",
        name="Marathi",
        native_name="मराठी",
        translator_code="mr",
        edge_female="mr-IN-AarohiNeural",
        edge_male="mr-IN-ManoharNeural",
        flag="🇮🇳",
        featured=True,
    ),
    "ta": LanguageSpec(
        code="ta",
        name="Tamil",
        native_name="தமிழ்",
        translator_code="ta",
        edge_female="ta-IN-PallaviNeural",
        edge_male="ta-IN-ValluvarNeural",
        flag="🇮🇳",
        featured=True,
    ),
    "te": LanguageSpec(
        code="te",
        name="Telugu",
        native_name="తెలుగు",
        translator_code="te",
        edge_female="te-IN-ShrutiNeural",
        edge_male="te-IN-MohanNeural",
        flag="🇮🇳",
        featured=True,
    ),
    "bn": LanguageSpec(
        code="bn",
        name="Bengali",
        native_name="বাংলা",
        translator_code="bn",
        edge_female="bn-IN-TanishaaNeural",
        edge_male="bn-IN-BashkarNeural",
        flag="🇮🇳",
    ),
    "gu": LanguageSpec(
        code="gu",
        name="Gujarati",
        native_name="ગુજરાતી",
        translator_code="gu",
        edge_female="gu-IN-DhwaniNeural",
        edge_male="gu-IN-NiranjanNeural",
        flag="🇮🇳",
    ),
    "kn": LanguageSpec(
        code="kn",
        name="Kannada",
        native_name="ಕನ್ನಡ",
        translator_code="kn",
        edge_female="kn-IN-SapnaNeural",
        edge_male="kn-IN-GaganNeural",
        flag="🇮🇳",
    ),
    "ml": LanguageSpec(
        code="ml",
        name="Malayalam",
        native_name="മലയാളം",
        translator_code="ml",
        edge_female="ml-IN-SobhanaNeural",
        edge_male="ml-IN-MidhunNeural",
        flag="🇮🇳",
    ),
    "pa": LanguageSpec(
        code="pa",
        name="Punjabi",
        native_name="ਪੰਜਾਬੀ",
        translator_code="pa",
        edge_female="pa-IN-GurpreetNeural",
        edge_male="pa-IN-OjasNeural",
        flag="🇮🇳",
    ),
    "ur": LanguageSpec(
        code="ur",
        name="Urdu",
        native_name="اردو",
        translator_code="ur",
        edge_female="ur-IN-GulNeural",
        edge_male="ur-IN-SalmanNeural",
        flag="🇮🇳",
    ),
    "es": LanguageSpec(
        code="es",
        name="Spanish",
        native_name="Español",
        translator_code="es",
        edge_female="es-ES-ElviraNeural",
        edge_male="es-ES-AlvaroNeural",
        flag="🇪🇸",
        xtts_supported=True,
    ),
    "fr": LanguageSpec(
        code="fr",
        name="French",
        native_name="Français",
        translator_code="fr",
        edge_female="fr-FR-DeniseNeural",
        edge_male="fr-FR-HenriNeural",
        flag="🇫🇷",
        xtts_supported=True,
    ),
    "de": LanguageSpec(
        code="de",
        name="German",
        native_name="Deutsch",
        translator_code="de",
        edge_female="de-DE-KatjaNeural",
        edge_male="de-DE-ConradNeural",
        flag="🇩🇪",
        xtts_supported=True,
    ),
    "ja": LanguageSpec(
        code="ja",
        name="Japanese",
        native_name="日本語",
        translator_code="ja",
        edge_female="ja-JP-NanamiNeural",
        edge_male="ja-JP-KeitaNeural",
        flag="🇯🇵",
        xtts_supported=True,
    ),
    "ko": LanguageSpec(
        code="ko",
        name="Korean",
        native_name="한국어",
        translator_code="ko",
        edge_female="ko-KR-SunHiNeural",
        edge_male="ko-KR-InJoonNeural",
        flag="🇰🇷",
        xtts_supported=True,
    ),
    "ar": LanguageSpec(
        code="ar",
        name="Arabic",
        native_name="العربية",
        translator_code="ar",
        edge_female="ar-SA-ZariyahNeural",
        edge_male="ar-SA-HamedNeural",
        flag="🇸🇦",
        xtts_supported=True,
    ),
    "pt": LanguageSpec(
        code="pt",
        name="Portuguese",
        native_name="Português",
        translator_code="pt",
        edge_female="pt-BR-FranciscaNeural",
        edge_male="pt-BR-AntonioNeural",
        flag="🇧🇷",
        xtts_supported=True,
    ),
    "zh": LanguageSpec(
        code="zh",
        name="Chinese",
        native_name="中文",
        translator_code="zh-CN",
        edge_female="zh-CN-XiaoxiaoNeural",
        edge_male="zh-CN-YunxiNeural",
        flag="🇨🇳",
        xtts_supported=True,
    ),
}

# Whisper sometimes emits regional aliases or ISO names
LANGUAGE_ALIASES: Dict[str, str] = {
    "zh-cn": "zh",
    "zh-tw": "zh",
    "mandarin": "zh",
    "hindi": "hi",
    "english": "en",
    "marathi": "mr",
    "tamil": "ta",
    "telugu": "te",
    "bengali": "bn",
    "gujarati": "gu",
    "kannada": "kn",
    "malayalam": "ml",
    "punjabi": "pa",
    "urdu": "ur",
    "spanish": "es",
    "french": "fr",
    "german": "de",
    "japanese": "ja",
    "korean": "ko",
    "arabic": "ar",
    "portuguese": "pt",
    "chinese": "zh",
}


def normalize_lang(code: str | None) -> str:
    if not code:
        return "en"
    key = code.strip().lower()
    if key in SUPPORTED_LANGUAGES:
        return key
    if key in LANGUAGE_ALIASES:
        return LANGUAGE_ALIASES[key]
    short = key.split("-")[0].split("_")[0]
    if short in SUPPORTED_LANGUAGES:
        return short
    return short or "en"


def get_language_name(code: str) -> str:
    norm = normalize_lang(code)
    spec = SUPPORTED_LANGUAGES.get(norm)
    return spec.name if spec else norm.upper()


@dataclass
class Settings:
    host: str = os.getenv("DUBPLAYER_HOST", "0.0.0.0")
    port: int = int(os.getenv("DUBPLAYER_PORT", "8000"))

    whisper_model: str = os.getenv("DUBPLAYER_WHISPER_MODEL", "base")
    whisper_device: str = os.getenv("DUBPLAYER_WHISPER_DEVICE", "auto")
    whisper_compute: str = os.getenv("DUBPLAYER_WHISPER_COMPUTE", "auto")

    translator_engine: str = os.getenv("DUBPLAYER_TRANSLATOR", "auto")
    google_api_key: str = os.getenv("GOOGLE_API_KEY", "")
    gemini_model: str = os.getenv("DUBPLAYER_GEMINI_MODEL", "gemini-2.5-flash")
    ollama_url: str = os.getenv("DUBPLAYER_OLLAMA_URL", "http://localhost:11434")
    ollama_model: str = os.getenv("DUBPLAYER_OLLAMA_MODEL", "llama3.2:latest")

    chunk_seconds: float = float(os.getenv("DUBPLAYER_CHUNK_SECONDS", "4.0"))
    overlap_seconds: float = float(os.getenv("DUBPLAYER_OVERLAP_SECONDS", "0.2"))
    lookahead_chunks: int = int(os.getenv("DUBPLAYER_LOOKAHEAD_CHUNKS", "2"))

    elevenlabs_api_key: str = os.getenv("ELEVENLABS_API_KEY", "")
    enable_xtts: bool = os.getenv("DUBPLAYER_ENABLE_XTTS", "false").lower() == "true"
    enable_demucs: bool = os.getenv("DUBPLAYER_ENABLE_DEMUCS", "false").lower() == "true"

    sample_rate: int = 24000
    asr_sample_rate: int = 16000
    allowed_extensions: List[str] = field(
        default_factory=lambda: [".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v", ".ts", ".flv"]
    )


settings = Settings()
