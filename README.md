# DubPlayer AI — Live AI Dubbing Video Player

A modern, dark-themed MX Player-style video player with **real-time AI voice dubbing**, **automatic spoken language detection**, **consent-gated voice cloning**, and **background music / SFX preservation**.

---

## Architecture

```text
d:\videoplayer\
├── backend/                     # Python FastAPI + WebSockets Live AI Dubbing Server
│   ├── app/
│   │   ├── main.py              # REST API, HTTP Range video streaming, WebSocket /ws/dub/{id}
│   │   ├── config.py            # 19+ languages (hi, en, mr, ta, te, bn, gu, kn, ml, pa, ...)
│   │   ├── audio/
│   │   │   ├── ffmpeg_utils.py  # FFmpeg auto-discovery, probe, chunk extract, atempo sync, MP3 encode
│   │   │   └── separator.py     # Real-time Mid/Side + STFT vocal/BGM separator & sidechain ducking
│   │   ├── ai/
│   │   │   ├── asr.py           # faster-whisper (CUDA/CPU) + Silero VAD + openai-whisper fallback
│   │   │   ├── translator.py    # Multi-tier live translation (Google / Gemini / Ollama) + LRU cache
│   │   │   ├── tts.py           # Real streaming Edge-TTS Azure Neural Voices + gender matching
│   │   │   └── voice_clone.py   # Consent-gated F0 pitch + 64-band LTAS spectral timbre transfer
│   │   └── pipeline/
│   │       └── live_dubber.py   # Rolling-window live orchestrator (2–5s target latency)
│   ├── web_player/              # Built-in dark MX-Player-style live browser test player
│   ├── tests/verify_pipeline.py # End-to-end verification script
│   ├── requirements.txt
│   └── run_server.py
└── flutter_app/                 # Flutter + Native AndroidX Media3/ExoPlayer Android App
    ├── lib/                     # Dark UI, MX gestures, auto-detect popup, consent modal, WS client
    └── android/app/src/main/kotlin/com/dubplayer/ai/
        ├── MainActivity.kt
        ├── Media3VideoPlatformView.kt  # ExoPlayer HW decoding (MP4, MKV, AVI, MOV, WEBM)
        └── AudioSyncCoordinator.kt     # 0ms Original ↔ Dubbed switching & synced MP3 playback
```

---

## Core Features Implemented

- **Real Local Video Support**: Upload/stream MP4, MKV, AVI, MOV, WEBM, TS with HTTP Range seeking and native AndroidX Media3/ExoPlayer hardware decoding.
- **Automatic Spoken Language Detection**: Samples video dialogue with `faster-whisper` and triggers the popup:
  > *"Detected Language: English. Which language would you like to hear?"*
- **Live Streaming Dubbing (No Full-Video Pre-Processing)**: Rolling 2–5 second windows processed continuously ahead of the playback cursor over WebSockets.
- **19+ Languages**: Featured Indian languages — **Hindi (`hi`)**, **English (`en`)**, **Marathi (`mr`)**, **Tamil (`ta`)**, **Telugu (`te`)** — plus Bengali, Gujarati, Kannada, Malayalam, Punjabi, Urdu, Spanish, French, German, Japanese, Korean, Arabic, Portuguese, Chinese.
- **Consent-Gated AI Voice Cloning**: Explicit user consent modal before extracting any speaker voice characteristics. Uses real autocorrelation F0 pitch estimation + 64-band log spectral envelope (LTAS) timbre transfer (ephemeral in-memory profile, wiped immediately on revoke/close). Pluggable upgrade hooks for `ElevenLabs` (`ELEVENLABS_API_KEY`) and local `Coqui XTTS-v2` (`DUBPLAYER_ENABLE_XTTS=true`).
- **Background Music & SFX Preservation**: Real-time Mid/Side + STFT spectral separation isolates center-panned speech from stereo BGM/SFX, with smooth sidechain ducking while dubbed dialogue plays.
- **Timing Synchronization**: Pitch-preserving FFmpeg `atempo` time-stretching aligns translated speech to the original dialogue window.
- **Instant Original ↔ Dubbed Switch**: Zero-millisecond audio crossfade toggle in both the Flutter/Media3 app and the built-in web test player.

---

## 1. Quick Start — Run the Live AI Backend (Works Immediately)

```powershell
cd d:\videoplayer\backend
pip install -r requirements.txt
python run_server.py
```

Open **`http://localhost:8000/`** in your browser to test the full dark MX-Player-style live dubbing studio immediately! On first startup, the backend automatically generates a real spoken-English + stereo ambient music demo video (`orbital_mission_demo.mp4`) so you can test auto-detection, live Hindi/Marathi/Tamil/Telugu dubbing, voice cloning consent, and BGM preservation right away.

API documentation is available at `http://localhost:8000/docs`.

### Optional Configuration (`.env`)

Copy `backend/.env.example` to set environment variables:
- `DUBPLAYER_WHISPER_MODEL`: `tiny`, `base` (default, fastest on 4GB GPU), `small`, or `medium`
- `DUBPLAYER_TRANSLATOR`: `auto`, `google` (~250ms, no key), `gemini` (requires `GOOGLE_API_KEY`), or `ollama` (local LLM)
- `ELEVENLABS_API_KEY`: Optional true zero-shot neural instant voice clone upgrade
- `DUBPLAYER_ENABLE_XTTS`: Optional `true` for local Coqui XTTS-v2

---

## 2. Build & Run the Android App (Flutter + Media3/ExoPlayer)

> **Note:** Building the APK requires **Flutter**, **Java 17 (JDK)**, and the **Android SDK** installed locally.

```powershell
cd d:\videoplayer\flutter_app
flutter pub get
flutter run -d <android-device-or-emulator-id>
```

- **Android Emulator**: Default backend URL `http://10.0.2.2:8000` points straight to your PC's FastAPI server.
- **Physical Phone**: Open Settings inside the app and set the backend URL to `http://<your-pc-lan-ip>:8000` (same Wi-Fi).

---

## 3. Verify End-to-End Pipeline

```powershell
cd d:\videoplayer\backend
python tests\verify_pipeline.py
```
