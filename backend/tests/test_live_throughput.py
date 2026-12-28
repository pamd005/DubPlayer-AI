"""Verify true continuous live streaming throughput on KT Door Style Search meeting recording (01:30-02:02)."""

import asyncio
import base64
import json
import sys
import time
import urllib.request
import websockets

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

BASE = "http://localhost:8000"
START_SEC = 90.0
CHUNK_SEC = 4.0
NUM_CHUNKS = 8


async def main():
    # Wait for server + check health
    for _ in range(20):
        try:
            h = json.loads(urllib.request.urlopen(f"{BASE}/api/health", timeout=5).read())
            break
        except Exception:
            time.sleep(1)

    print("Health:", h["asr_engine"], "| translators:", h["translator_engines"])

    sess_req = urllib.request.Request(
        f"{BASE}/api/sessions",
        data=json.dumps(
            {
                "video_id": "ktdoor01",
                "source_language": "en",
                "target_language": "hi",
                "voice_cloning_consent": True,
                "preserve_bgm": True,
                "translator_engine": "auto",
                "chunk_seconds": CHUNK_SEC,
            }
        ).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    sess = json.loads(urllib.request.urlopen(sess_req, timeout=15).read())

    t_session_start = time.perf_counter()
    prev_arrival = t_session_start
    got = 0

    async with websockets.connect(f"ws://localhost:8000{sess['ws_url']}", max_size=16 * 1024 * 1024) as ws:
        await ws.recv()
        await ws.send(json.dumps({"action": "start", "position_sec": START_SEC}))

        while got < NUM_CHUNKS:
            msg = json.loads(await ws.recv())
            if msg["type"] == "dub_chunk":
                now = time.perf_counter()
                wall_gap = now - prev_arrival
                prev_arrival = now
                got += 1
                t = msg["telemetry"]
                mp3_b = len(base64.b64decode(msg["audio_base64"])) if msg["audio_base64"] else 0
                eng = msg["extra"].get("translator_used", "?")
                print(
                    f"#{msg['chunk_index']} [{msg['start_sec']:.0f}-{msg['end_sec']:.0f}s] "
                    f"wall_gap={wall_gap:.2f}s | {eng} ({t['translate_ms']}ms) | "
                    f"asr={t['asr_ms']}ms | tts={t['tts_ms']}ms | clone={t['clone_ms']}ms | "
                    f"mp3={mp3_b}B | {msg['speaker_gender']}/{msg['voice_used']}"
                )
                print(f"  EN: {msg['original_text']}")
                print(f"  HI: {msg['translated_text']}")
            elif msg["type"] == "error":
                print("ERROR:", msg["message"])
                break

        await ws.send(json.dumps({"action": "stop"}))

    total_wall = time.perf_counter() - t_session_start
    audio_dur = NUM_CHUNKS * CHUNK_SEC
    rtf = total_wall / audio_dur
    print(f"\n=== SUMMARY ===")
    print(f"Audio duration generated: {audio_dur:.1f}s")
    print(f"Total wall-clock time:    {total_wall:.1f}s (RTF = {rtf:.2f}x — <1.0x means FASTER than real-time!)")

    urllib.request.urlopen(
        urllib.request.Request(f"{BASE}/api/sessions/{sess['session_id']}", method="DELETE"),
        timeout=10,
    )


if __name__ == "__main__":
    asyncio.run(main())
