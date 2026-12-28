"""Live test against user's real meeting recording via running FastAPI + WebSocket server."""

import asyncio
import base64
import json
import sys
import time
import urllib.request
from pathlib import Path

import websockets

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

BASE = "http://localhost:8000"


async def main():
    vids = None
    for _ in range(15):
        try:
            vids = json.loads(urllib.request.urlopen(f"{BASE}/api/videos", timeout=5).read())
            break
        except Exception:
            time.sleep(1)

    if not vids:
        raise RuntimeError("Server did not respond on http://localhost:8000")

    print("=== REGISTERED VIDEOS ===")
    for v in vids:
        print(
            f"  {v['video_id']} | {v['filename']} | {v['duration_sec']}s | "
            f"{v['width']}x{v['height']} | ch={v['audio_channels']}"
        )

    target = next(
        (v for v in vids if "ktdoor" in v["video_id"] or "KT_Door" in v["filename"]),
        None,
    )
    if not target:
        raise RuntimeError("Meeting video not found in registry!")

    vid = target["video_id"]

    print("\n=== 1. AUTO LANGUAGE DETECTION ===")
    req = urllib.request.Request(f"{BASE}/api/videos/{vid}/detect-language", method="POST")
    det = json.loads(urllib.request.urlopen(req, timeout=90).read())
    print(f"Prompt: {det['prompt']}")
    print(
        f"Confidence: {det['confidence']} | Pitch: {det['speaker_pitch_hz']} Hz "
        f"({det['speaker_gender_hint']}) | Time: {det['elapsed_ms']} ms"
    )
    print(f"Sample transcript: {det['sample_text']}")

    print("\n=== 2. LIVE WEBSOCKET DUBBING (START 0.0s, EN -> HI, Voice Clone ON) ===")
    sess_req = urllib.request.Request(
        f"{BASE}/api/sessions",
        data=json.dumps(
            {
                "video_id": vid,
                "source_language": det["language"],
                "target_language": "hi",
                "voice_cloning_consent": True,
                "preserve_bgm": True,
                "chunk_seconds": 4.0,
            }
        ).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    sess = json.loads(urllib.request.urlopen(sess_req, timeout=15).read())

    # Also test jumping to 15s (where real meeting dialogue is definitely happening) if 0s is quiet
    ws_url = f"ws://localhost:8000{sess['ws_url']}"
    async with websockets.connect(ws_url, max_size=16 * 1024 * 1024) as ws:
        _ = json.loads(await ws.recv())
        await ws.send(json.dumps({"action": "start", "position_sec": 0.0}))

        collected = []
        while len(collected) < 6:
            msg = json.loads(await ws.recv())
            if msg["type"] == "dub_chunk":
                collected.append(msg)
                t = msg["telemetry"]
                mp3_len = len(base64.b64decode(msg["audio_base64"])) if msg["audio_base64"] else 0
                print(
                    f"Chunk #{msg['chunk_index']} [{msg['start_sec']:.1f}-{msg['end_sec']:.1f}s] "
                    f"speech={msg['has_speech']} clone={msg['voice_clone_applied']} "
                    f"pitch={msg['speaker_pitch_hz']}Hz/{msg['speaker_gender']} "
                    f"voice={msg['voice_used']} stretch={msg['time_stretch_ratio']}x mp3={mp3_len}B "
                    f"total={t['total_ms']}ms (sep={t['separate_ms']} asr={t['asr_ms']} "
                    f"trans={t['translate_ms']} tts={t['tts_ms']} clone={t['clone_ms']})"
                )
                if msg["has_speech"]:
                    print(f"  EN: {msg['original_text']}")
                    print(f"  HI: {msg['translated_text']}")
            elif msg["type"] == "error":
                print("WS ERROR:", msg["message"])
                break

        await ws.send(json.dumps({"action": "stop"}))

    urllib.request.urlopen(
        urllib.request.Request(f"{BASE}/api/sessions/{sess['session_id']}", method="DELETE"),
        timeout=10,
    )
    print("\n=== DONE ===")


if __name__ == "__main__":
    asyncio.run(main())
