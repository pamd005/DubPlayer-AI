"""Streaming ASR and automatic language detection via faster-whisper (CUDA/CPU) with openai-whisper fallback."""

from __future__ import annotations

import os
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np

from app.config import get_language_name, normalize_lang, settings


def _register_torch_cuda_dlls() -> None:
    """Expose torch's bundled CUDA/cuDNN DLLs to CTranslate2 on Windows."""
    if sys.platform != "win32":
        return
    try:
        import torch

        torch_lib = Path(torch.__file__).resolve().parent / "lib"
        if torch_lib.is_dir():
            os.add_dll_directory(str(torch_lib))
            os.environ["PATH"] = str(torch_lib) + os.pathsep + os.environ.get("PATH", "")
    except Exception:
        pass


@dataclass
class TranscriptionResult:
    text: str
    language: str
    language_name: str
    language_probability: float
    segments: List[dict]
    engine: str
    elapsed_ms: float


class ASREngine:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._model = None
        self._backend: str = "uninitialized"
        self._device: str = "cpu"
        self._compute_type: str = "int8"
        self._gpu_name: str = ""
        self._cuda_available: bool = False
        self._detect_hardware()

    def _detect_hardware(self) -> None:
        try:
            import torch

            if torch.cuda.is_available():
                self._cuda_available = True
                self._gpu_name = torch.cuda.get_device_name(0)
        except Exception:
            self._cuda_available = False
            self._gpu_name = ""

    @property
    def backend_name(self) -> str:
        return self._backend if self._model is not None else "faster-whisper (lazy-load)"

    @property
    def cuda_available(self) -> bool:
        return self._cuda_available

    @property
    def gpu_name(self) -> str:
        return self._gpu_name

    def _load_model(self) -> None:
        if self._model is not None:
            return
        _register_torch_cuda_dlls()

        preferred_device = settings.whisper_device
        if preferred_device == "auto":
            preferred_device = "cuda" if self._cuda_available else "cpu"

        model_size = settings.whisper_model or "base"

        # Try faster-whisper first (CUDA float16 -> CUDA int8 -> CPU int8)
        attempts: List[Tuple[str, str]] = []
        if preferred_device == "cuda":
            if settings.whisper_compute != "auto":
                attempts.append(("cuda", settings.whisper_compute))
            attempts.extend([("cuda", "float16"), ("cuda", "int8_float16"), ("cpu", "int8")])
        else:
            attempts.append(("cpu", settings.whisper_compute if settings.whisper_compute != "auto" else "int8"))

        last_err: Optional[Exception] = None
        try:
            from faster_whisper import WhisperModel

            for dev, comp in attempts:
                try:
                    print(f"[ASR] Loading faster-whisper '{model_size}' on {dev} ({comp})...")
                    model = WhisperModel(model_size, device=dev, compute_type=comp)
                    # Quick dummy probe to ensure CUDA kernels/cuBLAS actually work
                    if dev == "cuda":
                        dummy = np.zeros(16000, dtype=np.float32)
                        segs, _ = model.transcribe(dummy, beam_size=1, vad_filter=False)
                        list(segs)
                    self._model = model
                    self._backend = f"faster-whisper ({model_size}/{dev}/{comp})"
                    self._device = dev
                    self._compute_type = comp
                    print(f"[ASR] Ready: {self._backend}")
                    return
                except Exception as exc:
                    last_err = exc
                    print(f"[ASR] faster-whisper failed on {dev}/{comp}: {exc}")
        except Exception as exc:
            last_err = exc

        # Fallback to openai-whisper (already installed in this env)
        try:
            import whisper

            dev = "cuda" if self._cuda_available else "cpu"
            print(f"[ASR] Falling back to openai-whisper '{model_size}' on {dev}...")
            self._model = whisper.load_model(model_size, device=dev)
            self._backend = f"openai-whisper ({model_size}/{dev})"
            self._device = dev
            self._compute_type = "fp16" if dev == "cuda" else "fp32"
            print(f"[ASR] Ready: {self._backend}")
            return
        except Exception as exc:
            raise RuntimeError(f"Failed to load any Whisper ASR backend: {last_err} / {exc}") from exc

    def warm_up(self) -> None:
        with self._lock:
            self._load_model()

    def transcribe(
        self,
        audio_16k_mono: np.ndarray,
        language: Optional[str] = None,
        vad_filter: bool = True,
        beam_size: int = 1,
    ) -> TranscriptionResult:
        """Transcribe a 16kHz float32 mono audio buffer and return text + detected language."""
        t0 = time.perf_counter()
        if audio_16k_mono.size < 1600:
            lang = normalize_lang(language)
            return TranscriptionResult(
                text="",
                language=lang,
                language_name=get_language_name(lang),
                language_probability=0.0,
                segments=[],
                engine=self.backend_name,
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
            )

        # Quick silence energy gate before invoking Whisper
        rms = float(np.sqrt(np.mean(audio_16k_mono ** 2) + 1e-12))
        if rms < 0.004:
            lang = normalize_lang(language)
            return TranscriptionResult(
                text="",
                language=lang,
                language_name=get_language_name(lang),
                language_probability=0.0,
                segments=[],
                engine=self.backend_name,
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
            )

        # Normalize level gently for better recognition after vocal separation
        peak = float(np.max(np.abs(audio_16k_mono)))
        pcm = audio_16k_mono.astype(np.float32)
        if 0.01 < peak < 0.65:
            pcm = np.clip(pcm * (0.75 / peak), -1.0, 1.0)

        with self._lock:
            self._load_model()

            if self._backend.startswith("faster-whisper"):
                lang_arg = normalize_lang(language) if language else None
                segments_gen, info = self._model.transcribe(
                    pcm,
                    language=lang_arg,
                    beam_size=beam_size,
                    vad_filter=vad_filter,
                    vad_parameters={"min_silence_duration_ms": 250, "speech_pad_ms": 150},
                    condition_on_previous_text=False,
                    no_speech_threshold=0.55,
                )
                seg_list = []
                texts = []
                for seg in segments_gen:
                    txt = (seg.text or "").strip()
                    if txt:
                        texts.append(txt)
                        seg_list.append(
                            {
                                "start": round(float(seg.start), 3),
                                "end": round(float(seg.end), 3),
                                "text": txt,
                            }
                        )
                det_lang = normalize_lang(getattr(info, "language", None) or language or "en")
                det_prob = float(getattr(info, "language_probability", 0.0) or 0.0)
                full_text = " ".join(texts).strip()
            else:
                opts = {"fp16": self._device == "cuda", "beam_size": beam_size}
                if language:
                    opts["language"] = normalize_lang(language)
                res = self._model.transcribe(pcm, **opts)
                det_lang = normalize_lang(res.get("language") or language or "en")
                det_prob = 0.92 if res.get("text", "").strip() else 0.0
                full_text = (res.get("text") or "").strip()
                seg_list = [
                    {
                        "start": round(float(s["start"]), 3),
                        "end": round(float(s["end"]), 3),
                        "text": (s["text"] or "").strip(),
                    }
                    for s in res.get("segments", [])
                    if (s.get("text") or "").strip()
                ]

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        # Filter common Whisper silence hallucinations
        hallucinations = {"thank you.", "thanks for watching!", "you", ".", "...", "thank you for watching."}
        if full_text.lower().strip() in hallucinations and rms < 0.02:
            full_text = ""

        return TranscriptionResult(
            text=full_text,
            language=det_lang,
            language_name=get_language_name(det_lang),
            language_probability=round(det_prob, 3),
            segments=seg_list,
            engine=self._backend,
            elapsed_ms=round(elapsed_ms, 1),
        )

    def detect_language(self, audio_16k_mono: np.ndarray) -> TranscriptionResult:
        """Auto-detect spoken language from a representative speech sample."""
        res = self.transcribe(audio_16k_mono, language=None, vad_filter=True, beam_size=2)
        if not res.text and audio_16k_mono.size >= 16000:
            # Retry without VAD if background music confused Silero VAD
            res = self.transcribe(audio_16k_mono, language=None, vad_filter=False, beam_size=1)
        return res


asr_engine = ASREngine()
