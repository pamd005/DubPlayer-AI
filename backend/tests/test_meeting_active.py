"""Live WebSocket test on active dialogue (01:30-01:54) of user's KT Door Style Search meeting recording,
plus saves a 24s Hindi-dubbed review preview MP4."""

import asyncio
import base64
import json
import subprocess
import tempfile
import urllib.request
from pathlib import Path

import numpy as np
import soundfile as sf
import websockets

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.audio.ffmpeg_utils import decode_audio_bytes_to_pcm, get_ffmpeg_exe

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

BASE = "http://localhost:8000"
START_SEC = 90.0
NUM_CHUNKS = 6
CHUNK_SEC = 4.0
SRC_VIDEO = Path(r"D:\videoplayer\KT  Door Style Search-20260213_150233-Meeting Recording (1).mp4")
OUT_PREVIEW = Path(r"D:\videoplayer\KT_Door_Style_Hindi_Preview_01m30s.mp4")


async def main():
    sess_req = urllib.request.Request(
        f"{BASE}/api/sessions",
        data=json.dumps(
            {
                "video_id": "ktdoor01",
                "source_language": "en",
                "target_language": "hi",
                "voice_cloning_consent": True,
                "preserve_bgm": True,
                "chunk_seconds": CHUNK_SEC,
            }
        ).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    sess = json.loads(urllib.request.urlopen(sess_req, timeout=15).read())
    ws_url = f"ws://localhost:8000{sess['ws_url']}"

    chunks_pcm = []
    sr = 24000
    print(f"=== LIVE WEBSOCKET DUBBING: KT Door Style Search [{START_SEC:.0f}s - {START_SEC + NUM_CHUNKS * CHUNK_SEC:.0f}s] EN -> HI ===")
    async with websockets.connect(ws_url, max_size=16 * 1024 * 1024) as ws:
        _ = json.loads(await ws.recv())
        await ws.send(json.dumps({"action": "start", "position_sec": START_SEC}))

        got = 0
        while got < NUM_CHUNKS:
            msg = json.loads(await ws.recv())
            if msg["type"] == "dub_chunk":
                got += 1
                t = msg["telemetry"]
                mp3 = base64.b64decode(msg["audio_base64"]) if msg["audio_base64"] else b""
                print(
                    f"#{msg['chunk_index']} [{msg['start_sec']:.1f}-{msg['end_sec']:.1f}s] "
                    f"speech={msg['has_speech']} clone={msg['voice_clone_applied']} "
                    f"pitch={msg['speaker_pitch_hz']}Hz/{msg['speaker_gender']} "
                    f"voice={msg['voice_used']} stretch={msg['time_stretch_ratio']}x "
                    f"total={t['total_ms']}ms (sep={t['separate_ms']} asr={t['asr_ms']} "
                    f"trans={t['translate_ms']} tts={t['tts_ms']} clone={t['clone_ms']} mix={t['mix_ms']})"
                )
                if msg["has_speech"]:
                    print(f"  EN: {msg['original_text']}")
                    print(f"  HI: {msg['translated_text']}")

                if mp3:
                    pcm, _ = decode_audio_bytes_to_pcm(mp3, target_sr=sr, channels=2, input_format="mp3")
                else:
                    pcm = np.zeros((int(CHUNK_SEC * sr), 2), dtype=np.float32)
                chunks_pcm.append(pcm)
            elif msg["type"] == "error":
                print("WS ERROR:", msg["message"])
                break

        await ws.send(json.dumps({"action": "stop"}))

    urllib.request.urlopen(
        urllib.request.Request(f"{BASE}/api/sessions/{sess['session_id']}", method="DELETE"),
        timeout=10,
    )

    if chunks_pcm:
        full_audio = np.concatenate(chunks_pcm, axis=0)
        total_dur = len(full_audio) / float(sr)
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
            wav_path = Path(tf.name)
        try:
            sf.write(str(wav_path), full_audio, sr, subtype="PCM_16")
            ffmpeg = get_ffmpeg_exe()
            cmd = [
                ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{START_SEC:.2f}", "-t", f"{total_dur:.2f}",
                "-i", str(SRC_VIDEO),
                "-i", str(wav_path),
                "-map", "0:v:0", "-map", "1:a:0",
                "-c:v", "copy",
                "-c:a", "aac", "-b:a", "160k",
                "-shortest",
                str(OUT_PREVIEW),
            ]
            subprocess.run(cmd, check=True, timeout=60)
            print(f"\nSaved Hindi-dubbed preview MP4: {OUT_PREVIEW} ({OUT_PREVIEW.stat().st_size / 1024 / 1024:.2f} MB)")
        finally:
            wav_path.unlink(missing_ok=True)


if __name__ == "__main__":
    asyncio.run(main())
