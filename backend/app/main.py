"""DubPlayer AI — FastAPI + WebSocket Real-Time AI Dubbing Backend."""

from __future__ import annotations

import asyncio
import json
import mimetypes
import os
import re
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Dict, List, Optional

import aiofiles
from fastapi import FastAPI, File, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from app.ai.asr import asr_engine
from app.ai.translator import translator_engine
from app.ai.voice_clone import (
    extract_or_update_profile,
    get_available_clone_modes,
)
from app.audio.ffmpeg_utils import (
    create_demo_video_if_missing,
    extract_audio_window,
    get_ffmpeg_exe,
    probe_video,
    resample_audio,
)
from app.audio.separator import get_available_separator_modes, separate_stems
from app.config import (
    SAMPLES_DIR,
    SUPPORTED_LANGUAGES,
    UPLOADS_DIR,
    WEB_PLAYER_DIR,
    get_language_name,
    normalize_lang,
    settings,
)
from app.pipeline.live_dubber import dub_manager
from app.schemas import (
    DetectLanguageResponse,
    EngineStatus,
    LanguageInfo,
    SessionCreateRequest,
    SessionInfo,
    VideoMetadata,
)


# In-memory video registry (rebuilt from disk on startup)
VIDEO_REGISTRY: Dict[str, Dict] = {}


def _register_video_file(video_id: str, path: Path, display_name: Optional[str] = None, is_sample: bool = False) -> VideoMetadata:
    meta = probe_video(path)
    vm = VideoMetadata(
        video_id=video_id,
        filename=display_name or path.name,
        size_bytes=meta["size_bytes"],
        duration_sec=meta["duration_sec"],
        width=meta["width"],
        height=meta["height"],
        fps=meta["fps"],
        video_codec=meta["video_codec"],
        audio_codec=meta["audio_codec"],
        audio_channels=meta["audio_channels"],
        audio_sample_rate=meta["audio_sample_rate"],
        has_audio=meta["has_audio"],
        format_name=meta["format_name"],
        stream_url=f"/api/videos/{video_id}/stream",
        is_sample=is_sample,
    )
    VIDEO_REGISTRY[video_id] = {"path": path, "meta": vm}
    return vm


def _scan_existing_videos() -> None:
    VIDEO_REGISTRY.clear()
    for folder, is_sample in ((SAMPLES_DIR, True), (UPLOADS_DIR, False)):
        if not folder.exists():
            continue
        for p in sorted(folder.iterdir()):
            if p.is_file() and p.suffix.lower() in settings.allowed_extensions:
                vid = f"sample_{p.stem}" if is_sample else p.stem.split("_")[0]
                if len(vid) < 6:
                    vid = p.stem
                try:
                    _register_video_file(vid, p, display_name=p.name, is_sample=is_sample)
                except Exception as exc:
                    print(f"[Registry] Skipping {p.name}: {exc}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Ensure a real spoken-English demo video with stereo BGM exists for instant testing
    demo_path = SAMPLES_DIR / "orbital_mission_demo.mp4"
    if not demo_path.exists():
        print("[Startup] Generating real English + stereo BGM demo video...")
        await asyncio.to_thread(create_demo_video_if_missing, demo_path)
    _scan_existing_videos()
    print(f"[Startup] Registered {len(VIDEO_REGISTRY)} video(s).")
    print(f"[Startup] FFmpeg: {get_ffmpeg_exe()}")
    print(f"[Startup] CUDA available: {asr_engine.cuda_available} ({asr_engine.gpu_name or 'CPU'})")
    # Pre-warm GPU ASR & local NLLB-200 translator in background so live dubbing starts fast with zero 429s
    async def _prewarm():
        await asyncio.to_thread(asr_engine.warm_up)
        await asyncio.to_thread(translator_engine.warm_up_local)
    asyncio.create_task(_prewarm())
    yield


app = FastAPI(
    title="DubPlayer AI — Live AI Dubbing API",
    description="Real-time speech recognition, translation, voice cloning, BGM preservation, and live streaming dubbing backend.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

if WEB_PLAYER_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(WEB_PLAYER_DIR)), name="static")


def _build_language_list() -> List[LanguageInfo]:
    items = [
        LanguageInfo(
            code=spec.code,
            name=spec.name,
            native_name=spec.native_name,
            flag=spec.flag,
            featured=spec.featured,
            voice_female=spec.edge_female,
            voice_male=spec.edge_male,
            xtts_supported=spec.xtts_supported,
        )
        for spec in SUPPORTED_LANGUAGES.values()
    ]
    items.sort(key=lambda x: (not x.featured, x.name))
    return items


@app.get("/", response_class=HTMLResponse)
async def serve_web_player():
    index_path = WEB_PLAYER_DIR / "index.html"
    if index_path.exists():
        return HTMLResponse(index_path.read_text(encoding="utf-8"))
    return HTMLResponse("<h1>DubPlayer AI Backend Running</h1><p>API docs at <a href='/docs'>/docs</a></p>")


@app.get("/api/health", response_model=EngineStatus)
async def health():
    try:
        ff = get_ffmpeg_exe()
        ff_ok = True
    except Exception:
        ff = ""
        ff_ok = False
    return EngineStatus(
        ffmpeg_available=ff_ok,
        ffmpeg_path=ff,
        asr_engine=asr_engine.backend_name,
        whisper_model=settings.whisper_model,
        cuda_available=asr_engine.cuda_available,
        gpu_name=asr_engine.gpu_name,
        translator_engines=translator_engine.available_engines(),
        tts_engine="edge-tts (Azure Neural Voices)",
        voice_clone_modes=get_available_clone_modes(),
        separator_modes=get_available_separator_modes(),
        active_sessions=dub_manager.active_count(),
    )


@app.get("/api/languages", response_model=List[LanguageInfo])
async def list_languages():
    return _build_language_list()


@app.get("/api/videos", response_model=List[VideoMetadata])
async def list_videos():
    return [entry["meta"] for entry in VIDEO_REGISTRY.values()]


@app.post("/api/videos/upload", response_model=VideoMetadata)
async def upload_video(file: UploadFile = File(...)):
    orig_name = Path(file.filename or "video.mp4").name
    ext = Path(orig_name).suffix.lower() or ".mp4"
    if ext not in settings.allowed_extensions:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported video format '{ext}'. Allowed: {', '.join(settings.allowed_extensions)}",
        )
    vid = uuid.uuid4().hex[:10]
    safe_stem = re.sub(r"[^a-zA-Z0-9._-]+", "_", Path(orig_name).stem)[:48]
    dest = UPLOADS_DIR / f"{vid}_{safe_stem}{ext}"

    async with aiofiles.open(dest, "wb") as f:
        while chunk := await file.read(1024 * 1024):
            await f.write(chunk)

    vm = await asyncio.to_thread(_register_video_file, vid, dest, orig_name, False)
    return vm


@app.get("/api/videos/{video_id}", response_model=VideoMetadata)
async def get_video(video_id: str):
    entry = VIDEO_REGISTRY.get(video_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Video not found")
    return entry["meta"]


@app.delete("/api/videos/{video_id}")
async def delete_video(video_id: str):
    entry = VIDEO_REGISTRY.pop(video_id, None)
    if not entry:
        raise HTTPException(status_code=404, detail="Video not found")
    if not entry["meta"].is_sample:
        p: Path = entry["path"]
        if p.exists():
            p.unlink(missing_ok=True)
    return {"deleted": video_id}


@app.get("/api/videos/{video_id}/stream")
async def stream_video(video_id: str, request: Request):
    """HTTP Range-enabled streaming endpoint for smooth seeking in ExoPlayer & Web players."""
    entry = VIDEO_REGISTRY.get(video_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Video not found")
    path: Path = entry["path"]
    if not path.exists():
        raise HTTPException(status_code=404, detail="Video file missing on disk")

    file_size = path.stat().st_size
    content_type, _ = mimetypes.guess_type(str(path))
    if not content_type:
        content_type = "video/mp4"

    range_header = request.headers.get("range")
    if not range_header:
        return FileResponse(str(path), media_type=content_type)

    match = re.match(r"bytes=(\d+)-(\d*)", range_header.strip())
    if not match:
        return FileResponse(str(path), media_type=content_type)

    start = int(match.group(1))
    end = int(match.group(2)) if match.group(2) else min(file_size - 1, start + 4 * 1024 * 1024 - 1)
    end = min(end, file_size - 1)
    if start >= file_size:
        raise HTTPException(status_code=416, detail="Range not satisfiable")

    length = end - start + 1

    async def iter_file():
        async with aiofiles.open(path, "rb") as f:
            await f.seek(start)
            remaining = length
            while remaining > 0:
                chunk = await f.read(min(256 * 1024, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
                yield chunk

    headers = {
        "Content-Range": f"bytes {start}-{end}/{file_size}",
        "Accept-Ranges": "bytes",
        "Content-Length": str(length),
    }
    return StreamingResponse(iter_file(), status_code=206, media_type=content_type, headers=headers)


@app.post("/api/videos/{video_id}/detect-language", response_model=DetectLanguageResponse)
async def detect_language(video_id: str, start_sec: float = 0.0, window_sec: float = 10.0):
    """Automatically detect the spoken language of a video from a short speech window."""
    t0 = time.perf_counter()
    entry = VIDEO_REGISTRY.get(video_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Video not found")
    path: Path = entry["path"]
    meta: VideoMetadata = entry["meta"]
    if not meta.has_audio:
        raise HTTPException(status_code=400, detail="Video has no audio track")

    win = min(max(4.0, window_sec), meta.duration_sec or 10.0)
    sr = settings.sample_rate
    # Try requested window first; if silent, sample near 15% into the video
    probe_starts = [max(0.0, start_sec)]
    if meta.duration_sec > 20.0 and start_sec < 1.0:
        probe_starts.append(min(meta.duration_sec * 0.15, meta.duration_sec - win))

    best_res = None
    best_vocals = None
    for s_sec in probe_starts:
        audio_stereo = await asyncio.to_thread(extract_audio_window, path, s_sec, win, sr, 2)
        vocals, _ = await asyncio.to_thread(separate_stems, audio_stereo, sr)
        mix_mono = audio_stereo.mean(axis=1) if audio_stereo.ndim == 2 else audio_stereo
        a16 = await asyncio.to_thread(resample_audio, mix_mono, sr, settings.asr_sample_rate)
        res = await asyncio.to_thread(asr_engine.detect_language, a16)
        if best_res is None or res.language_probability > best_res.language_probability or (res.text and not best_res.text):
            best_res = res
            best_vocals = vocals
        if res.text and res.language_probability >= 0.60:
            break

    profile = await asyncio.to_thread(
        extract_or_update_profile,
        best_vocals if best_vocals is not None else __import__("numpy").zeros(0),
        sr,
        False,
        None,
    )

    det_lang = normalize_lang(best_res.language if best_res else "en")
    det_name = get_language_name(det_lang)
    conf = float(best_res.language_probability) if best_res else 0.0

    # Put Hindi/English/Marathi/Tamil/Telugu first, excluding source as top suggestion
    langs = _build_language_list()
    suggested = [l for l in langs if l.code != det_lang]
    suggested.sort(key=lambda x: (not x.featured, x.code != "hi", x.name))

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return DetectLanguageResponse(
        video_id=video_id,
        language=det_lang,
        language_name=det_name,
        confidence=round(conf, 3),
        prompt=f"Detected Language: {det_name}. Which language would you like to hear?",
        sample_text=best_res.text if best_res else "",
        speaker_gender_hint=profile.gender_hint,
        speaker_pitch_hz=round(float(profile.median_f0_hz), 1),
        suggested_targets=suggested,
        asr_engine=best_res.engine if best_res else asr_engine.backend_name,
        elapsed_ms=round(elapsed_ms, 1),
    )


@app.post("/api/sessions", response_model=SessionInfo)
async def create_session(req: SessionCreateRequest):
    entry = VIDEO_REGISTRY.get(req.video_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Video not found")
    sess = dub_manager.create_session(req, entry["path"], entry["meta"].duration_sec)
    return sess.to_info()


@app.get("/api/sessions/{session_id}", response_model=SessionInfo)
async def get_session(session_id: str):
    sess = dub_manager.get_session(session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found")
    return sess.to_info()


@app.delete("/api/sessions/{session_id}")
async def close_session(session_id: str):
    ok = dub_manager.delete_session(session_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"closed": session_id, "voice_profile_purged": True}


@app.websocket("/ws/dub/{session_id}")
async def ws_live_dub(websocket: WebSocket, session_id: str):
    """
    Bidirectional live AI dubbing WebSocket.

    Client JSON commands:
      - {"action": "start", "position_sec": 0.0}
      - {"action": "seek", "position_sec": 12.5}
      - {"action": "request_window", "start_sec": 6.4, "duration_sec": 3.2}
      - {"action": "update_config", "target_language": "mr", "voice_cloning_consent": true,
         "preserve_bgm": true, "bgm_gain": 0.8, "duck_amount": 0.45, "translator_engine": "auto"}
      - {"action": "revoke_consent"}
      - {"action": "stop"}
    """
    sess = dub_manager.get_session(session_id)
    if not sess:
        await websocket.close(code=4404, reason="Session not found")
        return

    await websocket.accept()
    await websocket.send_json(
        {
            "type": "session_ready",
            "session": sess.to_info().model_dump(),
        }
    )

    stream_task: Optional[asyncio.Task] = None
    stream_gen_id = 0

    async def _run_rolling_stream(start_pos: float, gen_id: int):
        """
        Concurrent lookahead rolling stream: keeps up to 2 chunks in flight simultaneously
        so network TTS overlaps with GPU ASR/NLLB/separation, while delivering chunks strictly
        in playback order!
        """
        nonlocal stream_gen_id
        cursor = max(0.0, start_pos)
        next_idx = int(cursor / max(0.5, sess.chunk_seconds))
        dur = sess.chunk_seconds
        prefetch = 2
        in_flight: list[tuple[int, float, float, asyncio.Task]] = []

        def _schedule_more():
            nonlocal cursor, next_idx
            while len(in_flight) < prefetch:
                if sess.duration_sec > 0 and cursor >= sess.duration_sec:
                    break
                w_dur = min(dur, sess.duration_sec - cursor) if sess.duration_sec > 0 else dur
                task = asyncio.create_task(
                    dub_manager.process_chunk(sess, next_idx, cursor, w_dur)
                )
                in_flight.append((next_idx, cursor, cursor + w_dur, task))
                cursor += w_dur
                next_idx += 1

        try:
            _schedule_more()
            while stream_gen_id == gen_id and in_flight:
                idx, s_sec, e_sec, task = in_flight.pop(0)
                await websocket.send_json(
                    {
                        "type": "chunk_processing",
                        "session_id": session_id,
                        "chunk_index": idx,
                        "start_sec": round(s_sec, 3),
                        "end_sec": round(e_sec, 3),
                    }
                )
                msg = await task
                if stream_gen_id != gen_id:
                    break
                await websocket.send_json(msg.model_dump())
                _schedule_more()
                await asyncio.sleep(0.01)

            if stream_gen_id == gen_id and (sess.duration_sec <= 0 or cursor >= sess.duration_sec):
                await websocket.send_json(
                    {
                        "type": "stream_complete",
                        "session_id": session_id,
                        "end_sec": sess.duration_sec,
                    }
                )
        except asyncio.CancelledError:
            for _, _, _, t in in_flight:
                t.cancel()
            return
        except WebSocketDisconnect:
            for _, _, _, t in in_flight:
                t.cancel()
            return
        except Exception as exc:
            for _, _, _, t in in_flight:
                t.cancel()
            try:
                await websocket.send_json({"type": "error", "message": str(exc)})
            except Exception:
                pass

    def _cancel_stream():
        nonlocal stream_task, stream_gen_id
        stream_gen_id += 1
        if stream_task and not stream_task.done():
            stream_task.cancel()
        stream_task = None

    try:
        while True:
            raw = await websocket.receive_text()
            data = json.loads(raw)
            action = str(data.get("action", "")).lower()

            if action == "start":
                _cancel_stream()
                pos = float(data.get("position_sec", 0.0))
                my_gen = stream_gen_id
                stream_task = asyncio.create_task(_run_rolling_stream(pos, my_gen))

            elif action == "seek":
                _cancel_stream()
                pos = float(data.get("position_sec", 0.0))
                await websocket.send_json({"type": "seek_ack", "position_sec": round(pos, 3)})
                my_gen = stream_gen_id
                stream_task = asyncio.create_task(_run_rolling_stream(pos, my_gen))

            elif action == "request_window":
                start_s = float(data.get("start_sec", 0.0))
                dur_s = float(data.get("duration_sec", sess.chunk_seconds))
                idx = int(data.get("chunk_index", int(start_s / max(0.5, sess.chunk_seconds))))
                msg = await dub_manager.process_chunk(sess, idx, start_s, dur_s)
                await websocket.send_json(msg.model_dump())

            elif action == "update_config":
                restart_from = data.get("position_sec")
                if "target_language" in data:
                    sess.target_language = normalize_lang(data["target_language"])
                if "source_language" in data:
                    sess.source_language = normalize_lang(data["source_language"])
                if "voice_cloning_consent" in data:
                    consent = bool(data["voice_cloning_consent"])
                    if not consent and sess.voice_cloning_consent:
                        sess.revoke_voice_profile()
                    else:
                        sess.voice_cloning_consent = consent
                        sess.speaker_profile.consent_granted = consent
                if "voice_mode" in data:
                    sess.voice_mode = str(data["voice_mode"])
                if "preserve_bgm" in data:
                    sess.preserve_bgm = bool(data["preserve_bgm"])
                if "bgm_gain" in data:
                    sess.bgm_gain = float(data["bgm_gain"])
                if "dub_gain" in data:
                    sess.dub_gain = float(data["dub_gain"])
                if "duck_amount" in data:
                    sess.duck_amount = float(data["duck_amount"])
                if "translator_engine" in data:
                    sess.translator_engine = str(data["translator_engine"])
                if "chunk_seconds" in data:
                    sess.chunk_seconds = float(max(2.0, min(8.0, float(data["chunk_seconds"]))))

                await websocket.send_json(
                    {
                        "type": "config_updated",
                        "session": sess.to_info().model_dump(),
                    }
                )
                if restart_from is not None:
                    _cancel_stream()
                    my_gen = stream_gen_id
                    stream_task = asyncio.create_task(_run_rolling_stream(float(restart_from), my_gen))

            elif action == "revoke_consent":
                sess.revoke_voice_profile()
                await websocket.send_json(
                    {
                        "type": "consent_revoked",
                        "session": sess.to_info().model_dump(),
                        "voice_profile_purged": True,
                    }
                )

            elif action == "stop":
                _cancel_stream()
                await websocket.send_json({"type": "stopped", "session_id": session_id})

            elif action == "ping":
                await websocket.send_json({"type": "pong", "ts": time.time()})

    except WebSocketDisconnect:
        pass
    finally:
        _cancel_stream()
