"""End-to-end verification of DubPlayer AI's real AI dubbing pipeline."""

import base64
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# Ensure backend package is importable
BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient
from app.main import app


def main():
    with TestClient(app) as client:
        print("\n=== 1. Health Check ===")
        r = client.get("/api/health")
        assert r.status_code == 200, r.text
        health = r.json()
        print(json.dumps(health, indent=2))
        assert health["ffmpeg_available"] is True

        print("\n=== 2. Languages ===")
        langs = client.get("/api/languages").json()
        codes = {l["code"] for l in langs}
        for req_code in ("hi", "en", "mr", "ta", "te"):
            assert req_code in codes, f"Missing language {req_code}"
        print(f"Total languages: {len(langs)} (verified hi, en, mr, ta, te)")

        print("\n=== 3. Videos (auto-generated real English + stereo BGM demo) ===")
        vids = client.get("/api/videos").json()
        assert len(vids) >= 1, "Demo video should be registered!"
        demo = vids[0]
        print(f"Demo video: {demo['filename']} | {demo['duration_sec']}s | {demo['width']}x{demo['height']} | {demo['audio_codec']}")

        print("\n=== 4. Automatic Language Detection (Real Whisper ASR) ===")
        det = client.post(f"/api/videos/{demo['video_id']}/detect-language")
        assert det.status_code == 200, det.text
        det_data = det.json()
        print(f"Prompt: {det_data['prompt']}")
        print(f"Confidence: {det_data['confidence']} | Gender hint: {det_data['speaker_gender_hint']} ({det_data['speaker_pitch_hz']} Hz)")
        print(f"Sample transcript: {det_data['sample_text']}")
        print(f"Engine: {det_data['asr_engine']} | Elapsed: {det_data['elapsed_ms']} ms")
        assert det_data["language"] == "en", f"Expected English, got {det_data['language']}"

        print("\n=== 5. Live WebSocket Dubbing: English -> Hindi (Voice Clone ON + BGM ON) ===")
        sess = client.post(
            "/api/sessions",
            json={
                "video_id": demo["video_id"],
                "source_language": "en",
                "target_language": "hi",
                "voice_cloning_consent": True,
                "preserve_bgm": True,
                "chunk_seconds": 3.5,
            },
        ).json()
        print(f"Session created: {sess['session_id']}")

        received = []
        with client.websocket_connect(sess["ws_url"]) as ws:
            ready = ws.receive_json()
            assert ready["type"] == "session_ready"

            ws.send_json({"action": "start", "position_sec": 0.0})
            while len(received) < 2:
                msg = ws.receive_json()
                if msg["type"] == "dub_chunk":
                    received.append(msg)
                    audio_bytes = base64.b64decode(msg["audio_base64"]) if msg["audio_base64"] else b""
                    print(
                        f"  Chunk #{msg['chunk_index']} [{msg['start_sec']:.1f}-{msg['end_sec']:.1f}s] "
                        f"speech={msg['has_speech']} clone={msg['voice_clone_applied']} "
                        f"voice={msg['voice_used']} mp3={len(audio_bytes)}B "
                        f"stretch={msg['time_stretch_ratio']}x"
                    )
                    print(f"    EN: {msg['original_text']}")
                    print(f"    HI: {msg['translated_text']}")
                    print(f"    Telemetry: {msg['telemetry']}")
                    assert len(audio_bytes) > 1000, "Dubbed MP3 audio should be non-empty!"
                elif msg["type"] == "error":
                    raise RuntimeError(f"WS Error: {msg['message']}")

            # Test consent revocation
            ws.send_json({"action": "revoke_consent"})
            rev = ws.receive_json()
            while rev["type"] not in ("consent_revoked", "error"):
                rev = ws.receive_json()
            assert rev["type"] == "consent_revoked" and rev["voice_profile_purged"] is True
            print("  Consent revocation verified: ephemeral voice profile purged.")

            ws.send_json({"action": "stop"})

        # Verify at least one chunk actually had speech, Hindi translation, and voice clone transfer
        speech_chunks = [c for c in received if c["has_speech"]]
        assert speech_chunks, "Expected at least one speech chunk in demo video!"
        assert any(c["voice_clone_applied"] for c in speech_chunks), "Expected voice clone transfer to apply!"

        print("\n=== 6. Quick Verification for Marathi (mr), Tamil (ta), Telugu (te) ===")
        for lang_code in ("mr", "ta", "te"):
            s2 = client.post(
                "/api/sessions",
                json={
                    "video_id": demo["video_id"],
                    "source_language": "en",
                    "target_language": lang_code,
                    "voice_cloning_consent": False,
                    "preserve_bgm": True,
                    "chunk_seconds": 3.5,
                },
            ).json()
            with client.websocket_connect(s2["ws_url"]) as ws:
                _ = ws.receive_json()
                ws.send_json({"action": "request_window", "start_sec": 0.0, "duration_sec": 3.8, "chunk_index": 0})
                m = ws.receive_json()
                assert m["type"] == "dub_chunk"
                mp3_len = len(base64.b64decode(m["audio_base64"])) if m["audio_base64"] else 0
                print(f"  [{lang_code.upper()}] {m['voice_used']} | {mp3_len}B | {m['translated_text']} ({m['telemetry']['total_ms']}ms)")
                assert m["has_speech"] and mp3_len > 1000
            client.delete(f"/api/sessions/{s2['session_id']}")

        client.delete(f"/api/sessions/{sess['session_id']}")
        print("\nALL END-TO-END CHECKS PASSED!")


if __name__ == "__main__":
    main()
