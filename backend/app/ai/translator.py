"""Multi-tier real-time translation engine:
  1. Local GPU NLLB-200 (facebook/nllb-200-distilled-600M, fp16 CUDA) — ZERO rate limits, ~100-350ms, all 19 languages!
  2. Google Gemini (optional, automatic 60s cooldown on 429 Free Tier quota)
  3. Google Translate via deep-translator (optional, automatic 60s cooldown on 429)
  4. Local Ollama LLM (optional fallback)
"""

from __future__ import annotations

import asyncio
import threading
import time
from collections import OrderedDict
from typing import Dict, List, Tuple

import httpx

from app.config import get_language_name, normalize_lang, settings


NLLB_LANG_CODES: Dict[str, str] = {
    "hi": "hin_Deva",
    "en": "eng_Latn",
    "mr": "mar_Deva",
    "ta": "tam_Taml",
    "te": "tel_Telu",
    "bn": "ben_Beng",
    "gu": "guj_Gujr",
    "kn": "kan_Knda",
    "ml": "mal_Mlym",
    "pa": "pan_Guru",
    "ur": "urd_Arab",
    "es": "spa_Latn",
    "fr": "fra_Latn",
    "de": "deu_Latn",
    "ja": "jpn_Jpan",
    "ko": "kor_Hang",
    "ar": "arb_Arab",
    "pt": "por_Latn",
    "zh": "zho_Hans",
}


class LocalNLLBTranslator:
    """Thread-safe local neural translator running facebook/nllb-200-distilled-600M on CUDA/CPU."""

    MODEL_ID = "facebook/nllb-200-distilled-600M"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tokenizer = None
        self._model = None
        self._device = "cpu"
        self._ready = False

    @property
    def is_ready(self) -> bool:
        return self._ready

    @property
    def device(self) -> str:
        return self._device

    def _ensure_loaded(self) -> None:
        if self._ready:
            return
        import torch
        from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

        dev = "cuda" if torch.cuda.is_available() else "cpu"
        dtype = torch.float16 if dev == "cuda" else torch.float32
        print(f"[NLLB] Loading {self.MODEL_ID} on {dev} ({dtype})...")
        try:
            tok = AutoTokenizer.from_pretrained(self.MODEL_ID, local_files_only=True)
            model = AutoModelForSeq2SeqLM.from_pretrained(
                self.MODEL_ID,
                dtype=dtype,
                low_cpu_mem_usage=True,
                use_safetensors=False,
                local_files_only=True,
            ).to(dev)
        except Exception:
            tok = AutoTokenizer.from_pretrained(self.MODEL_ID)
            model = AutoModelForSeq2SeqLM.from_pretrained(
                self.MODEL_ID,
                dtype=dtype,
                low_cpu_mem_usage=True,
                use_safetensors=False,
            ).to(dev)
        model.eval()
        self._tokenizer = tok
        self._model = model
        self._device = dev
        self._ready = True
        print(f"[NLLB] Ready on {dev}!")

    def warm_up(self) -> None:
        with self._lock:
            self._ensure_loaded()

    def translate(self, text: str, src_lang: str, dst_lang: str) -> str:
        import re
        import torch

        src_code = NLLB_LANG_CODES.get(normalize_lang(src_lang))
        dst_code = NLLB_LANG_CODES.get(normalize_lang(dst_lang))
        if not src_code or not dst_code:
            raise ValueError(f"Unsupported NLLB language pair: {src_lang}->{dst_lang}")

        # Split multi-sentence chunks so NLLB-200 never drops the first sentence!
        parts = [p.strip() for p in re.split(r"(?<=[.!?।])\s+", text.strip()) if p.strip()]
        if not parts:
            return ""

        with self._lock:
            self._ensure_loaded()
            self._tokenizer.src_lang = src_code
            inputs = self._tokenizer(
                parts,
                return_tensors="pt",
                padding=True,
                truncation=True,
                max_length=128,
            ).to(self._device)
            forced_bos = self._tokenizer.convert_tokens_to_ids(dst_code)
            with torch.inference_mode():
                gen = self._model.generate(
                    **inputs,
                    forced_bos_token_id=forced_bos,
                    max_new_tokens=128,
                    num_beams=1,  # Greedy decoding: fast, crisp for live dubbing
                    do_sample=False,
                )
            outs = self._tokenizer.batch_decode(gen, skip_special_tokens=True)
            return " ".join(o.strip() for o in outs if o.strip()).strip()


class TranslationEngine:
    def __init__(self, max_cache: int = 4096) -> None:
        self._cache: OrderedDict[Tuple[str, str, str, str], str] = OrderedDict()
        self._cache_lock = threading.Lock()
        self._max_cache = max_cache
        self._nllb = LocalNLLBTranslator()
        self._gemini_client = None
        self._gemini_cooldown_until: float = 0.0
        self._google_cooldown_until: float = 0.0

    def available_engines(self) -> List[str]:
        engines = ["nllb_local_gpu"]
        if settings.google_api_key:
            engines.append("gemini")
        engines.extend(["google", "ollama"])
        return engines

    def warm_up_local(self) -> None:
        try:
            self._nllb.warm_up()
        except Exception as exc:
            print(f"[NLLB] Warm-up warning: {exc}")

    def _get_gemini_client(self):
        if self._gemini_client is None:
            from google import genai

            self._gemini_client = genai.Client(api_key=settings.google_api_key)
        return self._gemini_client

    def _cache_get(self, key: Tuple[str, str, str, str]) -> str | None:
        with self._cache_lock:
            val = self._cache.get(key)
            if val is not None:
                self._cache.move_to_end(key)
            return val

    def _cache_put(self, key: Tuple[str, str, str, str], value: str) -> None:
        with self._cache_lock:
            self._cache[key] = value
            self._cache.move_to_end(key)
            while len(self._cache) > self._max_cache:
                self._cache.popitem(last=False)

    def _translate_nllb(self, text: str, src: str, dst: str) -> str:
        return self._nllb.translate(text, src, dst)

    def _translate_google(self, text: str, src: str, dst: str) -> str:
        if time.time() < self._google_cooldown_until:
            raise RuntimeError("Google Translate rate-limit cooldown active")
        from deep_translator import GoogleTranslator

        src_code = "zh-CN" if src == "zh" else src
        dst_code = "zh-CN" if dst == "zh" else dst
        try:
            result = GoogleTranslator(source=src_code, target=dst_code).translate(text)
            return (result or "").strip()
        except Exception as exc:
            if "too many requests" in str(exc).lower() or "429" in str(exc):
                self._google_cooldown_until = time.time() + 90.0
            raise

    def _translate_gemini(self, text: str, src: str, dst: str) -> str:
        if time.time() < self._gemini_cooldown_until:
            raise RuntimeError("Gemini quota cooldown active")
        from google.genai import types

        client = self._get_gemini_client()
        src_name = get_language_name(src)
        dst_name = get_language_name(dst)
        prompt = (
            f"Translate this spoken dialogue from {src_name} to natural {dst_name} "
            f"for live dubbing. Keep technical/brand terms natural. Output ONLY the translation:\n{text}"
        )
        cfg = types.GenerateContentConfig(
            temperature=0.15,
            max_output_tokens=160,
            thinking_config=types.ThinkingConfig(thinking_budget=0),
        )
        try:
            resp = client.models.generate_content(
                model=settings.gemini_model,
                contents=prompt,
                config=cfg,
            )
            out = (getattr(resp, "text", "") or "").strip()
            return out.strip('"').strip("'")
        except Exception as exc:
            msg = str(exc).lower()
            if "429" in msg or "resource_exhausted" in msg or "quota" in msg:
                self._gemini_cooldown_until = time.time() + 60.0
            raise

    def _translate_ollama(self, text: str, src: str, dst: str) -> str:
        src_name = get_language_name(src)
        dst_name = get_language_name(dst)
        prompt = (
            f"Translate this dialogue from {src_name} to natural spoken {dst_name}. "
            f"Output ONLY the translation:\n{text}"
        )
        with httpx.Client(timeout=8.0) as client:
            r = client.post(
                f"{settings.ollama_url.rstrip('/')}/api/generate",
                json={
                    "model": settings.ollama_model,
                    "prompt": prompt,
                    "stream": False,
                    "options": {"temperature": 0.15, "num_predict": 120},
                },
            )
            r.raise_for_status()
            data = r.json()
            return (data.get("response") or "").strip().strip('"')

    def _translate_sync(
        self, text: str, source_lang: str, target_lang: str, engine: str = "auto"
    ) -> Tuple[str, str, float]:
        t0 = time.perf_counter()
        cleaned = (text or "").strip()
        src = normalize_lang(source_lang)
        dst = normalize_lang(target_lang)

        if not cleaned:
            return "", "none", 0.0
        if src == dst:
            return cleaned, "passthrough", round((time.perf_counter() - t0) * 1000.0, 1)

        chosen = (engine or settings.translator_engine or "auto").lower()
        cache_key = (chosen, src, dst, cleaned)
        cached = self._cache_get(cache_key)
        if cached is not None:
            return cached, f"{chosen}:cache", round((time.perf_counter() - t0) * 1000.0, 1)

        if chosen == "google":
            order = ["google", "nllb", "gemini", "ollama"]
        elif chosen == "gemini":
            order = ["gemini", "nllb", "google", "ollama"]
        elif chosen == "ollama":
            order = ["ollama", "nllb", "google"]
        else:
            # auto / nllb: ALWAYS prioritize local GPU NLLB-200 for rock-solid unlimited live dubbing!
            order = ["nllb", "google", "gemini", "ollama"]

        last_err = None
        for provider in order:
            try:
                if provider == "nllb":
                    out = self._translate_nllb(cleaned, src, dst)
                elif provider == "google":
                    out = self._translate_google(cleaned, src, dst)
                elif provider == "gemini":
                    if not settings.google_api_key:
                        continue
                    out = self._translate_gemini(cleaned, src, dst)
                elif provider == "ollama":
                    out = self._translate_ollama(cleaned, src, dst)
                else:
                    continue

                if out:
                    self._cache_put(cache_key, out)
                    return out, provider, round((time.perf_counter() - t0) * 1000.0, 1)
            except Exception as exc:
                last_err = exc
                print(f"[Translate] {provider} failed ({src}->{dst}): {exc}")

        raise RuntimeError(f"All translation providers failed: {last_err}")

    async def translate(
        self, text: str, source_lang: str, target_lang: str, engine: str = "auto"
    ) -> Tuple[str, str, float]:
        return await asyncio.to_thread(self._translate_sync, text, source_lang, target_lang, engine)


translator_engine = TranslationEngine()
