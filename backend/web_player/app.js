// DubPlayer AI — Real-Time Live Dubbing Web Player
const state = {
  languages: [],
  videos: [],
  activeVideo: null,
  detectedLang: "en",
  targetLang: "hi",
  voiceCloneConsent: false,
  audioMode: "original", // "original" | "dubbed"
  session: null,
  ws: null,
  chunks: new Map(), // chunk_index -> chunk metadata + decoded AudioBuffer
  audioCtx: null,
  dubGainNode: null,
  activeSources: new Map(), // chunk_index -> AudioBufferSourceNode
  lastScheduledEnd: 0,
  isDubbing: false,
  isRebuffering: false,
  streamComplete: false,
  maxBufferedSec: 0,
};

const $ = (id) => document.getElementById(id);
const videoEl = $("videoEl");

function fmtTime(s) {
  if (!Number.isFinite(s) || s < 0) return "00:00";
  const m = Math.floor(s / 60);
  const sec = Math.floor(s % 60);
  return `${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}`;
}

function ensureAudioCtx() {
  if (!state.audioCtx) {
    state.audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    state.dubGainNode = state.audioCtx.createGain();
    state.dubGainNode.gain.value = state.audioMode === "dubbed" ? 1.0 : 0.0;
    state.dubGainNode.connect(state.audioCtx.destination);
  }
  if (state.audioCtx.state === "suspended") {
    state.audioCtx.resume().catch(() => {});
  }
}

function stopAllDubSources() {
  for (const src of state.activeSources.values()) {
    try { src.stop(); } catch (_) {}
  }
  state.activeSources.clear();
  state.lastScheduledEnd = 0;
}

function setAudioMode(mode) {
  state.audioMode = mode;
  const isDub = mode === "dubbed";
  // Instant 0ms switch between original video audio & AI dubbed Web Audio track
  videoEl.muted = isDub;
  if (state.dubGainNode && state.audioCtx) {
    const now = state.audioCtx.currentTime;
    state.dubGainNode.gain.setTargetAtTime(isDub ? 1.0 : 0.0, now, 0.015);
  }
  $("audioSwitchBtn").className = `switch-pill ${mode}`;
  $("audioSwitchLabel").textContent = isDub ? "AI Dubbed Audio" : "Original Audio";
  $("audioModeBadge").className = `badge ${isDub ? "badge-dubbed" : "badge-original"}`;
  $("audioModeBadge").textContent = isDub ? "DUBBED" : "ORIGINAL";
  if (isDub) syncDubPlayback();
}

function updateLangBadges() {
  const src = (state.detectedLang || "auto").toUpperCase();
  const dst = (state.targetLang || "hi").toUpperCase();
  $("langPairBadge").textContent = `${src} → ${dst}`;
  $("cloneBadge").classList.toggle("hidden", !state.voiceCloneConsent);
  $("cloneConsentBtn").classList.toggle("active", state.voiceCloneConsent);
  $("revokeConsentBtn").classList.toggle("hidden", !state.voiceCloneConsent);
  $("consentStatusText").textContent = state.voiceCloneConsent
    ? "Active (session-only). Matching original speaker pitch & timbre."
    : "Consent not granted. Using gender-matched neural voices.";
}

function base64ToArrayBuffer(b64) {
  const bin = atob(b64);
  const len = bin.length;
  const bytes = new Uint8Array(len);
  for (let i = 0; i < len; i++) bytes[i] = bin.charCodeAt(i);
  return bytes.buffer;
}

async function fetchHealth() {
  try {
    const r = await fetch("/api/health");
    const h = await r.json();
    const pill = $("gpuPill");
    if (h.cuda_available) {
      pill.textContent = `CUDA Ready • ${h.gpu_name.split(" ").slice(0, 3).join(" ")} • Whisper ${h.whisper_model}`;
      pill.className = "pill pill-ok";
    } else {
      pill.textContent = `CPU Mode • Whisper ${h.whisper_model}`;
      pill.className = "pill pill-live";
    }
  } catch (e) {
    $("gpuPill").textContent = "Backend unreachable";
  }
}

async function fetchLanguages() {
  const r = await fetch("/api/languages");
  state.languages = await r.json();
  const sel = $("targetLangSelect");
  sel.innerHTML = "";
  for (const lang of state.languages) {
    const opt = document.createElement("option");
    opt.value = lang.code;
    opt.textContent = `${lang.flag} ${lang.name} (${lang.native_name})`;
    if (lang.code === state.targetLang) opt.selected = true;
    sel.appendChild(opt);
  }
}

async function fetchVideos(autoSelect = false) {
  const r = await fetch("/api/videos");
  state.videos = await r.json();
  const list = $("videoList");
  list.innerHTML = "";
  if (!state.videos.length) {
    list.innerHTML = `<p class="empty-hint">No videos yet. Upload an MP4/MKV/AVI above.</p>`;
    return;
  }
  for (const v of state.videos) {
    const el = document.createElement("div");
    el.className = `vid-item ${state.activeVideo?.video_id === v.video_id ? "selected" : ""}`;
    el.innerHTML = `
      <div class="vid-name">${v.is_sample ? "★ " : ""}${v.filename}</div>
      <div class="vid-meta">${fmtTime(v.duration_sec)} • ${v.width}×${v.height} • ${(v.audio_codec || "audio").toUpperCase()}</div>
    `;
    el.onclick = () => selectVideo(v);
    list.appendChild(el);
  }
  if (autoSelect && !state.activeVideo && state.videos.length) {
    selectVideo(state.videos[0]);
  }
}

function selectVideo(v) {
  stopLiveDub();
  state.activeVideo = v;
  state.chunks.clear();
  state.maxBufferedSec = 0;
  $("dubBufferBar").style.width = "0%";
  $("transcriptList").innerHTML = `<p class="empty-hint">Click <strong>Detect Language</strong> or start <strong>Live AI Dub</strong>.</p>`;
  $("chunkCounter").textContent = "0 chunks dubbed";
  $("subTranslated").textContent = "";
  $("subOriginal").textContent = "";
  $("activeVideoTitle").textContent = v.filename;
  videoEl.src = v.stream_url;
  videoEl.load();
  setAudioMode("original");
  fetchVideos(false);
}

async function detectVideoLanguage() {
  if (!state.activeVideo) return;
  showBuffer("Detecting spoken language with Whisper...");
  try {
    const r = await fetch(`/api/videos/${state.activeVideo.video_id}/detect-language`, { method: "POST" });
    const d = await r.json();
    state.detectedLang = d.language;
    updateLangBadges();
    $("langModalTitle").textContent = `Detected Language: ${d.language_name} (${Math.round(d.confidence * 100)}%)`;
    $("langModalPrompt").textContent = `Which language would you like to hear?`;
    $("langModalSample").textContent = d.sample_text ? `“${d.sample_text}”` : "";
    $("modalCloneCheck").checked = state.voiceCloneConsent;

    const grid = $("langChoiceGrid");
    grid.innerHTML = "";
    for (const lang of d.suggested_targets) {
      const btn = document.createElement("button");
      btn.className = "lang-chip";
      btn.innerHTML = `<span class="name">${lang.flag} ${lang.name}</span><span class="native">${lang.native_name}</span>`;
      btn.onclick = () => {
        state.targetLang = lang.code;
        $("targetLangSelect").value = lang.code;
        state.voiceCloneConsent = $("modalCloneCheck").checked;
        updateLangBadges();
        $("langModal").classList.add("hidden");
        startLiveDub();
      };
      grid.appendChild(btn);
    }
    $("langModal").classList.remove("hidden");
  } catch (e) {
    alert("Language detection failed: " + e.message);
  } finally {
    hideBuffer();
  }
}

function showBuffer(text) {
  $("bufferText").textContent = text;
  $("bufferBanner").classList.remove("hidden");
}
function hideBuffer() {
  $("bufferBanner").classList.add("hidden");
}

function hasChunkCovering(sec) {
  for (const ch of state.chunks.values()) {
    if (sec >= ch.start_sec - 0.08 && sec < ch.end_sec - 0.05) return true;
  }
  return false;
}

function maybeResumeFromBuffer() {
  if (!state.isDubbing || state.audioMode !== "dubbed" || !state.isRebuffering) return;
  const cur = videoEl.currentTime || 0;
  if (hasChunkCovering(cur)) {
    state.isRebuffering = false;
    hideBuffer();
    if (videoEl.paused) {
      videoEl.play().catch(() => {});
    }
    syncDubPlayback();
  }
}

async function startLiveDub() {
  if (!state.activeVideo) return;
  ensureAudioCtx();
  stopLiveDub(false);
  state.chunks.clear();
  state.maxBufferedSec = 0;
  state.streamComplete = false;
  state.isRebuffering = true;
  $("dubBufferBar").style.width = "0%";
  $("transcriptList").innerHTML = "";
  $("chunkCounter").textContent = "0 chunks dubbed";

  // Pause briefly so user NEVER hears muted silence before first live chunk arrives
  if (!videoEl.paused) videoEl.pause();
  showBuffer(`Starting live AI dub at ${fmtTime(videoEl.currentTime || 0)}...`);

  const payload = {
    video_id: state.activeVideo.video_id,
    source_language: state.detectedLang === "auto" ? null : state.detectedLang,
    target_language: state.targetLang,
    voice_cloning_consent: state.voiceCloneConsent,
    preserve_bgm: $("preserveBgmCheck").checked,
    bgm_gain: Number($("bgmGainRange").value) / 100.0,
    duck_amount: Number($("duckRange").value) / 100.0,
    translator_engine: $("translatorSelect").value,
    chunk_seconds: Number($("chunkSecRange").value),
  };

  const r = await fetch("/api/sessions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  state.session = await r.json();

  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}${state.session.ws_url}`);
  state.ws = ws;
  state.isDubbing = true;
  $("startDubBtn").classList.add("hidden");
  $("stopDubBtn").classList.remove("hidden");
  $("wsPill").textContent = "WS Live";
  $("wsPill").className = "pill pill-live";

  setAudioMode("dubbed");

  ws.onopen = () => {
    ws.send(JSON.stringify({ action: "start", position_sec: videoEl.currentTime || 0 }));
  };

  ws.onmessage = async (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.type === "chunk_processing") {
      if (state.isRebuffering) {
        showBuffer(`Dubbing live ${fmtTime(msg.start_sec)}–${fmtTime(msg.end_sec)}...`);
      }
      return;
    }
    if (msg.type === "dub_chunk") {
      let buffer = null;
      if (msg.audio_base64) {
        try {
          const ab = base64ToArrayBuffer(msg.audio_base64);
          buffer = await state.audioCtx.decodeAudioData(ab);
        } catch (err) {
          console.error("Audio decode failed:", err);
        }
      }
      state.chunks.set(msg.chunk_index, { ...msg, audioBuffer: buffer });
      if (msg.end_sec > state.maxBufferedSec) {
        state.maxBufferedSec = msg.end_sec;
        const pct = videoEl.duration ? Math.min(100, (state.maxBufferedSec / videoEl.duration) * 100) : 0;
        $("dubBufferBar").style.width = `${pct}%`;
      }
      updateTelemetry(msg);
      appendTranscript(msg);
      $("chunkCounter").textContent = `${state.chunks.size} chunk${state.chunks.size === 1 ? "" : "s"} dubbed`;

      maybeResumeFromBuffer();
      syncDubPlayback();
    } else if (msg.type === "error") {
      console.error("WS error:", msg.message);
      showBuffer(`Error: ${msg.message}`);
    } else if (msg.type === "stream_complete") {
      state.streamComplete = true;
      state.isRebuffering = false;
      $("wsPill").textContent = "WS Complete";
      hideBuffer();
    }
  };

  ws.onclose = () => {
    if (state.isDubbing) {
      state.isRebuffering = false;
      hideBuffer();
      $("wsPill").textContent = "WS Closed";
      $("wsPill").className = "pill pill-dim";
    }
  };
}

function stopLiveDub(resetUi = true) {
  stopAllDubSources();
  if (state.ws) {
    try { state.ws.close(); } catch (_) {}
    state.ws = null;
  }
  if (state.session) {
    fetch(`/api/sessions/${state.session.session_id}`, { method: "DELETE" }).catch(() => {});
    state.session = null;
  }
  state.isDubbing = false;
  hideBuffer();
  if (resetUi) {
    $("startDubBtn").classList.remove("hidden");
    $("stopDubBtn").classList.add("hidden");
    $("wsPill").textContent = "WS Idle";
    $("wsPill").className = "pill pill-dim";
    setAudioMode("original");
  }
}

function sendConfigUpdate(restartFromCurrent = false) {
  if (!state.ws || state.ws.readyState !== 1) return;
  const msg = {
    action: "update_config",
    target_language: state.targetLang,
    voice_cloning_consent: state.voiceCloneConsent,
    preserve_bgm: $("preserveBgmCheck").checked,
    bgm_gain: Number($("bgmGainRange").value) / 100.0,
    duck_amount: Number($("duckRange").value) / 100.0,
    translator_engine: $("translatorSelect").value,
    chunk_seconds: Number($("chunkSecRange").value),
  };
  if (restartFromCurrent) {
    stopAllDubSources();
    state.chunks.clear();
    msg.position_sec = videoEl.currentTime || 0;
  }
  state.ws.send(JSON.stringify(msg));
}

function updateTelemetry(msg) {
  const t = msg.telemetry || {};
  $("mTotal").textContent = `${Math.round(t.total_ms || 0)} ms`;
  $("mSep").textContent = `${Math.round(t.separate_ms || 0)} ms`;
  $("mAsr").textContent = `${Math.round(t.asr_ms || 0)} ms`;
  $("mTrans").textContent = `${Math.round(t.translate_ms || 0)} ms`;
  $("mTts").textContent = `${Math.round(t.tts_ms || 0)} ms`;
  $("mClone").textContent = msg.voice_clone_applied ? `${Math.round(t.clone_ms || 0)} ms` : "Off";
  $("mPitch").textContent = msg.speaker_pitch_hz > 0 ? `${Math.round(msg.speaker_pitch_hz)}Hz / ${msg.speaker_gender}` : msg.speaker_gender;
}

function appendTranscript(msg) {
  const list = $("transcriptList");
  const item = document.createElement("div");
  item.className = `tr-item ${msg.has_speech ? "" : "nospeech"}`;
  const cloneTag = msg.voice_clone_applied ? " • Cloned" : "";
  const trEng = msg.extra?.translator_used ? ` • ${msg.extra.translator_used}` : "";
  item.innerHTML = `
    <div class="tr-meta">
      <span>${fmtTime(msg.start_sec)} – ${fmtTime(msg.end_sec)}</span>
      <span>${msg.has_speech ? `${msg.voice_used}${cloneTag}${trEng} • ${Math.round(msg.telemetry.total_ms)}ms` : "Music / Ambient preserved"}</span>
    </div>
    <div class="tr-trans">${msg.has_speech ? msg.translated_text : "♪ Ambient / Background Audio"}</div>
    ${msg.has_speech ? `<div class="tr-orig">${msg.original_text}</div>` : ""}
  `;
  list.appendChild(item);
  list.scrollTop = list.scrollHeight;
}

function syncDubPlayback() {
  if (!state.audioCtx || state.audioMode !== "dubbed" || videoEl.paused) return;
  const cur = videoEl.currentTime;
  const acNow = state.audioCtx.currentTime;

  // Update active subtitles
  let activeChunk = null;
  for (const ch of state.chunks.values()) {
    if (cur >= ch.start_sec && cur <= ch.end_sec) {
      activeChunk = ch;
      break;
    }
  }
  if (activeChunk && activeChunk.has_speech) {
    $("subTranslated").textContent = activeChunk.translated_text;
    $("subOriginal").textContent = activeChunk.original_text;
  } else {
    $("subTranslated").textContent = "";
    $("subOriginal").textContent = "";
  }

  // Schedule current and upcoming decoded chunks accurately against videoEl.currentTime
  const sorted = [...state.chunks.values()].sort((a, b) => a.start_sec - b.start_sec);
  for (const ch of sorted) {
    if (!ch.audioBuffer) continue;
    if (state.activeSources.has(ch.chunk_index)) continue;
    if (ch.end_sec <= cur + 0.05) continue;
    if (ch.start_sec > cur + 12.0) continue;

    const src = state.audioCtx.createBufferSource();
    src.buffer = ch.audioBuffer;
    src.connect(state.dubGainNode);

    const offset = Math.max(0, cur - ch.start_sec);
    const delay = Math.max(0, ch.start_sec - cur);
    try {
      src.start(acNow + delay, offset);
      state.activeSources.set(ch.chunk_index, src);
      src.onended = () => state.activeSources.delete(ch.chunk_index);
    } catch (_) {}
  }
}

// Event bindings
videoEl.addEventListener("loadedmetadata", () => {
  $("timeDur").textContent = fmtTime(videoEl.duration);
  $("seekBar").max = videoEl.duration || 100;
});
videoEl.addEventListener("timeupdate", () => {
  $("timeCur").textContent = fmtTime(videoEl.currentTime);
  if (!$("seekBar").matches(":active")) $("seekBar").value = videoEl.currentTime;

  // Smart live rebuffer gate: never play muted silence past buffered live dub chunks
  if (
    state.isDubbing &&
    state.audioMode === "dubbed" &&
    !state.streamComplete &&
    !videoEl.paused &&
    !hasChunkCovering(videoEl.currentTime)
  ) {
    state.isRebuffering = true;
    stopAllDubSources();
    videoEl.pause();
    showBuffer(`Buffering live dub at ${fmtTime(videoEl.currentTime)}...`);
    return;
  }

  syncDubPlayback();
});
videoEl.addEventListener("play", () => {
  $("playPauseBtn").textContent = "❚❚";
  ensureAudioCtx();
  syncDubPlayback();
});
videoEl.addEventListener("pause", () => {
  $("playPauseBtn").textContent = "▶";
  stopAllDubSources();
});
videoEl.addEventListener("seeked", () => {
  stopAllDubSources();
  if (state.isDubbing && state.ws && state.ws.readyState === 1) {
    const cur = videoEl.currentTime;
    if (!hasChunkCovering(cur)) {
      state.isRebuffering = true;
      state.streamComplete = false;
      if (!videoEl.paused) videoEl.pause();
      showBuffer(`Buffering live dub at ${fmtTime(cur)}...`);
      state.ws.send(JSON.stringify({ action: "seek", position_sec: cur }));
    } else {
      state.isRebuffering = false;
      hideBuffer();
    }
  }
  syncDubPlayback();
});

$("playPauseBtn").onclick = () => (videoEl.paused ? videoEl.play() : videoEl.pause());
$("back10Btn").onclick = () => (videoEl.currentTime = Math.max(0, videoEl.currentTime - 10));
$("fwd10Btn").onclick = () => (videoEl.currentTime = Math.min(videoEl.duration || 0, videoEl.currentTime + 10));
$("seekBar").oninput = (e) => (videoEl.currentTime = Number(e.target.value));
$("fullscreenBtn").onclick = () => {
  if (!document.fullscreenElement) $("playerFrame").requestFullscreen?.();
  else document.exitFullscreen?.();
};

$("detectBtn").onclick = detectVideoLanguage;
$("startDubBtn").onclick = startLiveDub;
$("stopDubBtn").onclick = () => stopLiveDub(true);
$("refreshVideosBtn").onclick = () => fetchVideos(false);

$("audioSwitchBtn").onclick = () => {
  ensureAudioCtx();
  setAudioMode(state.audioMode === "dubbed" ? "original" : "dubbed");
};

$("targetLangSelect").onchange = (e) => {
  state.targetLang = e.target.value;
  updateLangBadges();
  sendConfigUpdate(true);
};
$("translatorSelect").onchange = () => sendConfigUpdate(false);
$("preserveBgmCheck").onchange = () => sendConfigUpdate(true);
$("bgmGainRange").oninput = (e) => {
  $("bgmGainVal").textContent = `${e.target.value}%`;
  sendConfigUpdate(false);
};
$("duckRange").oninput = (e) => {
  $("duckVal").textContent = `${e.target.value}%`;
  sendConfigUpdate(false);
};
$("chunkSecRange").oninput = (e) => {
  $("chunkSecVal").textContent = `${Number(e.target.value).toFixed(1)}s`;
};

// Modals
$("closeLangModalBtn").onclick = () => $("langModal").classList.add("hidden");
$("cloneConsentBtn").onclick = () => {
  if (state.voiceCloneConsent) {
    state.voiceCloneConsent = false;
    updateLangBadges();
    sendConfigUpdate(true);
  } else {
    $("consentModal").classList.remove("hidden");
  }
};
$("cancelConsentBtn").onclick = () => $("consentModal").classList.add("hidden");
$("grantConsentBtn").onclick = () => {
  state.voiceCloneConsent = true;
  $("consentModal").classList.add("hidden");
  updateLangBadges();
  sendConfigUpdate(true);
};
$("revokeConsentBtn").onclick = () => {
  state.voiceCloneConsent = false;
  updateLangBadges();
  if (state.ws && state.ws.readyState === 1) {
    state.ws.send(JSON.stringify({ action: "revoke_consent" }));
  }
};

// Upload video
$("fileInput").onchange = async (e) => {
  const file = e.target.files?.[0];
  if (!file) return;
  showBuffer(`Uploading ${file.name}...`);
  try {
    const fd = new FormData();
    fd.append("file", file);
    const r = await fetch("/api/videos/upload", { method: "POST", body: fd });
    const v = await r.json();
    await fetchVideos(false);
    selectVideo(v);
  } catch (err) {
    alert("Upload failed: " + err.message);
  } finally {
    hideBuffer();
    e.target.value = "";
  }
};

// Init
(async function init() {
  await fetchHealth();
  await fetchLanguages();
  await fetchVideos(true);
  updateLangBadges();
})();
