import {
  FloraApiError,
  checkHealth,
  fetchVoiceConfig,
  getSessionInfo,
  logoutSession,
  normalizeBackendUrl,
  pairDevice,
  refreshSession,
  sendChat,
  sendVoiceTalk,
  synthesizeSpeech,
} from "./api.js";

const STORAGE_KEY = "flora_session_v2";
const LEGACY_STORAGE_KEY = "flora_session_v1";
const MAX_HISTORY = 20;
const MAX_RECORD_MS = 45000;
const MAX_TIMER_MS = 2147483000;
const SpeechRecognitionCtor = window.SpeechRecognition || window.webkitSpeechRecognition;

const el = {
  toast: document.getElementById("toast"),
  pairingView: document.getElementById("pairing-view"),
  pairForm: document.getElementById("pair-form"),
  backendUrl: document.getElementById("backend-url"),
  authToken: document.getElementById("auth-token"),
  toggleToken: document.getElementById("toggle-token"),
  userName: document.getElementById("user-name"),
  rememberDevice: document.getElementById("remember-device"),
  pairError: document.getElementById("pair-error"),
  pairSubmit: document.getElementById("pair-submit"),
  appView: document.getElementById("app-view"),
  statusDot: document.getElementById("status-dot"),
  connectionLabel: document.getElementById("connection-label"),
  disconnectBtn: document.getElementById("disconnect-btn"),
  orbButton: document.getElementById("orb-button"),
  orbStatusText: document.getElementById("orb-status-text"),
  orbSubText: document.getElementById("orb-sub-text"),
  langGroup: document.getElementById("lang-group"),
  stopAudioBtn: document.getElementById("stop-audio-btn"),
  sttModeBadge: document.getElementById("stt-mode-badge"),
  messages: document.getElementById("messages"),
  chatForm: document.getElementById("chat-form"),
  chatInput: document.getElementById("chat-input"),
  sendBtn: document.getElementById("send-btn"),
};

const state = {
  baseUrl: "",
  token: "",
  sessionId: "",
  expiresAtMs: 0,
  sessionTtlMs: 0,
  rememberDevice: false,
  userName: "",
  lang: "auto",
  voiceConfig: null,
  history: [],
  orbState: "idle",
  busy: false,
  interactionId: 0,
  authGeneration: 0,
  refreshTimer: null,
  refreshPromise: null,
  toastTimer: null,
  currentAudio: null,
  currentAudioUrl: null,
  recognition: null,
  recorder: null,
  mediaStream: null,
  recordChunks: [],
  recordTimer: null,
};

function showToast(message) {
  el.toast.textContent = message;
  el.toast.hidden = false;
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => {
    el.toast.hidden = true;
  }, 4200);
}

function setPairError(message) {
  if (!message) {
    el.pairError.textContent = "";
    el.pairError.hidden = true;
    return;
  }
  el.pairError.textContent = message;
  el.pairError.hidden = false;
}

function clearTokenInput() {
  el.authToken.value = "";
  el.authToken.type = "password";
  el.toggleToken.textContent = "Show";
  el.toggleToken.setAttribute("aria-label", "Show token");
}

function setOrbState(next, statusText, subText) {
  state.orbState = next;
  el.orbButton.dataset.state = next;
  el.statusDot.dataset.state = next;
  el.orbStatusText.textContent = statusText;
  if (subText !== undefined) {
    el.orbSubText.textContent = subText;
  }
}

function resetOrbIdle() {
  setOrbState("idle", "Tap the orb to talk", "Ready for Bangla, Banglish, or English");
}

function appendMessage(role, text, meta = "") {
  const bubble = document.createElement("div");
  bubble.className = `msg ${role === "user" ? "msg-user" : "msg-flora"}`;
  bubble.textContent = text;
  if (meta) {
    const metaEl = document.createElement("span");
    metaEl.className = "msg-meta";
    metaEl.textContent = meta;
    bubble.appendChild(metaEl);
  }
  el.messages.appendChild(bubble);
  el.messages.scrollTop = el.messages.scrollHeight;
}

function pushHistory(role, content) {
  state.history.push({ role, content });
  if (state.history.length > MAX_HISTORY) {
    state.history = state.history.slice(-MAX_HISTORY);
  }
}

function deriveDeviceLabel(userName) {
  const ua = navigator.userAgent || "";
  let platform = "Web";
  if (/Android/i.test(ua)) platform = "Android";
  else if (/iPhone|iPad|iPod/i.test(ua)) platform = "iOS";
  else if (/Windows/i.test(ua)) platform = "Windows";
  else if (/Mac/i.test(ua)) platform = "Mac";
  else if (/Linux/i.test(ua)) platform = "Linux";
  const label = userName ? `Flora PWA (${platform}, ${userName})` : `Flora PWA (${platform})`;
  return label.slice(0, 60);
}

function clearLegacySession() {
  sessionStorage.removeItem(LEGACY_STORAGE_KEY);
  localStorage.removeItem(LEGACY_STORAGE_KEY);
}

function saveSession(remember) {
  const data = JSON.stringify({
    baseUrl: state.baseUrl,
    sessionToken: state.token,
    sessionId: state.sessionId,
    expiresAtMs: state.expiresAtMs,
    sessionTtlMs: state.sessionTtlMs,
    userName: state.userName,
  });
  sessionStorage.setItem(STORAGE_KEY, data);
  if (remember) {
    localStorage.setItem(STORAGE_KEY, data);
  } else {
    localStorage.removeItem(STORAGE_KEY);
  }
}

function loadSavedSession() {
  clearLegacySession();
  const fromSession = sessionStorage.getItem(STORAGE_KEY);
  const fromLocal = localStorage.getItem(STORAGE_KEY);
  const raw = fromSession || fromLocal;
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw);
    if (!parsed?.baseUrl || !parsed?.sessionToken) return null;
    return {
      ...parsed,
      remember: Boolean(fromLocal),
    };
  } catch {
    return null;
  }
}

function clearSavedSession() {
  sessionStorage.removeItem(STORAGE_KEY);
  localStorage.removeItem(STORAGE_KEY);
  clearLegacySession();
}

function getRefreshBufferMs(ttlMs) {
  return Math.min(5 * 60 * 1000, Math.max(10000, Math.floor(ttlMs * 0.2)));
}

function shouldRefreshNow() {
  if (!state.token || !state.expiresAtMs) return false;
  return Date.now() >= state.expiresAtMs - getRefreshBufferMs(state.sessionTtlMs);
}

function updateConnectionLabel() {
  if (!state.baseUrl) return;
  const host = new URL(state.baseUrl).host;
  const mins = Math.max(1, Math.round((state.expiresAtMs - Date.now()) / 60000));
  const ttlLabel = mins >= 60 ? `${Math.round(mins / 60)}h` : `${mins}m`;
  el.connectionLabel.textContent = `${host} · Session ${ttlLabel}`;
}

function scheduleSessionRefresh() {
  clearTimeout(state.refreshTimer);
  state.refreshTimer = null;
  if (!state.token || !state.expiresAtMs) return;

  const bufferMs = getRefreshBufferMs(state.sessionTtlMs);
  const delayMs = Math.min(
    Math.max(0, state.expiresAtMs - Date.now() - bufferMs),
    MAX_TIMER_MS
  );
  const gen = state.authGeneration;
  state.refreshTimer = setTimeout(() => {
    if (gen === state.authGeneration) {
      refreshActiveSession().catch(() => {});
    }
  }, delayMs);
}

function applySession(session, ttlOverrideMs = 0) {
  const expiresInMs = Math.max(1000, Number(session.expires_in) * 1000);
  state.token = session.access_token;
  state.sessionId = session.session_id || state.sessionId;
  state.expiresAtMs = Date.now() + expiresInMs;
  state.sessionTtlMs = Math.max(ttlOverrideMs || 0, expiresInMs);
  saveSession(state.rememberDevice);
  updateConnectionLabel();
  scheduleSessionRefresh();
}

async function refreshActiveSession() {
  if (state.refreshPromise) return state.refreshPromise;
  const gen = state.authGeneration;
  const baseUrl = state.baseUrl;
  const oldToken = state.token;
  if (!baseUrl || !oldToken) return null;

  const promise = (async () => {
    try {
      const next = await refreshSession(baseUrl, oldToken);
      if (gen !== state.authGeneration) {
        logoutSession(baseUrl, next.access_token).catch(() => {});
        return null;
      }
      applySession(next);
      return next.access_token;
    } catch (err) {
      if (gen !== state.authGeneration) return null;
      if (err?.status === 401) {
        showToast("Session expired. Please pair again.");
        disconnect({ notifyServer: false, pairMessage: "Session expired. Please pair again." });
        return null;
      }
      const remainingMs = state.expiresAtMs - Date.now();
      if (remainingMs <= 0) {
        disconnect({
          notifyServer: false,
          pairMessage: "Session expired while offline. Please pair again.",
        });
        return null;
      }
      const retryMs = Math.min(30000, Math.max(5000, Math.floor(remainingMs / 2)));
      clearTimeout(state.refreshTimer);
      state.refreshTimer = setTimeout(() => {
        if (gen === state.authGeneration) {
          refreshActiveSession().catch(() => {});
        }
      }, retryMs);
      if (remainingMs <= 60000) {
        showToast("Could not refresh session yet; retrying shortly.");
      }
      return state.token;
    } finally {
      if (state.refreshPromise === promise) {
        state.refreshPromise = null;
      }
    }
  })();

  state.refreshPromise = promise;
  return promise;
}

async function ensureFreshSession() {
  if (state.refreshPromise) return state.refreshPromise;
  if (shouldRefreshNow()) return refreshActiveSession();
  return state.token || null;
}

function stopAudioPlayback() {
  if (state.currentAudio) {
    state.currentAudio.pause();
    state.currentAudio.onended = null;
    state.currentAudio.onerror = null;
    state.currentAudio = null;
  }
  if (state.currentAudioUrl) {
    URL.revokeObjectURL(state.currentAudioUrl);
    state.currentAudioUrl = null;
  }
  el.stopAudioBtn.hidden = true;
}

function stopActiveCapture() {
  clearTimeout(state.recordTimer);
  state.recordTimer = null;
  if (state.recognition) {
    try {
      state.recognition.abort();
    } catch {
      // Ignore already-stopped recognition.
    }
    state.recognition = null;
  }
  if (state.recorder) {
    state.recorder.onstop = null;
    try {
      if (state.recorder.state !== "inactive") state.recorder.stop();
    } catch {
      // Ignore already-stopped recorder.
    }
    state.recorder = null;
  }
  if (state.mediaStream) {
    state.mediaStream.getTracks().forEach((track) => track.stop());
    state.mediaStream = null;
  }
  state.recordChunks = [];
}

function base64ToAudioBlob(base64Str, mediaType) {
  const cleanMime = String(mediaType || "").split(";")[0].trim().toLowerCase();
  if (!cleanMime.startsWith("audio/")) {
    throw new FloraApiError("Server returned an invalid audio format.");
  }
  let binary;
  try {
    binary = atob(base64Str);
  } catch {
    throw new FloraApiError("Received corrupted audio data.");
  }
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return new Blob([bytes], { type: cleanMime });
}

async function playAudioBlob(blob, tokenId, voiceLabel = "") {
  stopAudioPlayback();
  if (tokenId !== state.interactionId) return;

  const url = URL.createObjectURL(blob);
  const audio = new Audio(url);
  state.currentAudioUrl = url;
  state.currentAudio = audio;
  el.stopAudioBtn.hidden = false;
  setOrbState("speaking", "Flora is speaking...", voiceLabel || "Tap Stop or the orb to interrupt");

  const finish = () => {
    if (state.currentAudio === audio) {
      stopAudioPlayback();
      if (state.orbState === "speaking") resetOrbIdle();
    }
  };
  audio.onended = finish;
  audio.onerror = () => {
    finish();
    showToast("Could not play Flora's voice audio.");
  };

  try {
    await audio.play();
  } catch {
    finish();
    showToast("Browser blocked autoplay. Allow audio playback or tap Stop/retry.");
  }
}

function updateModeBadge() {
  const stt = state.voiceConfig?.stt_provider || "browser";
  const tts = state.voiceConfig?.tts_provider || "edge";
  if (stt === "browser") {
    el.sttModeBadge.textContent = SpeechRecognitionCtor
      ? `Voice: Browser mic + ${tts} TTS`
      : `Voice: Text only (no browser mic STT) + ${tts} TTS`;
  } else {
    el.sttModeBadge.textContent = `Voice: ${stt} STT + ${tts} TTS`;
  }
}

function handleApiError(err, tokenId) {
  if (tokenId !== undefined && tokenId !== state.interactionId) return;
  const message = err?.message || "Something went wrong.";
  if (err?.status === 401) {
    showToast(`${message} Please pair again.`);
    disconnect({ notifyServer: false, pairMessage: message });
    return;
  }
  setOrbState("error", "Request failed", message);
  showToast(message);
  setTimeout(() => {
    if (state.orbState === "error") resetOrbIdle();
  }, 2600);
}

async function handleTextSubmit(text) {
  const clean = text.trim();
  if (!clean || state.busy) return;

  stopAudioPlayback();
  stopActiveCapture();
  const tokenId = ++state.interactionId;
  state.busy = true;
  el.sendBtn.disabled = true;

  const priorHistory = state.history.slice();
  appendMessage("user", clean);
  pushHistory("user", clean);
  setOrbState("thinking", "Flora is thinking...", "Generating reply");

  try {
    const activeToken = await ensureFreshSession();
    if (!activeToken || tokenId !== state.interactionId) return;

    const chat = await sendChat(state.baseUrl, activeToken, {
      message: clean,
      history: priorHistory,
      userName: state.userName,
    });
    if (tokenId !== state.interactionId) return;

    appendMessage("flora", chat.reply, `${chat.provider} / ${chat.model}`);
    pushHistory("assistant", chat.reply);

    const maxChars = state.voiceConfig?.max_tts_chars || 1200;
    const ttsText = chat.reply.length > maxChars ? chat.reply.slice(0, maxChars) : chat.reply;
    if (chat.reply.length > maxChars) {
      showToast("Reply was long; speaking the first part only.");
    }

    setOrbState("thinking", "Preparing voice...", "Synthesizing audio");
    try {
      const ttsToken = await ensureFreshSession();
      if (!ttsToken || tokenId !== state.interactionId) return;
      const audio = await synthesizeSpeech(state.baseUrl, ttsToken, {
        text: ttsText,
        language: state.lang,
      });
      await playAudioBlob(audio.blob, tokenId, audio.voice);
    } catch (ttsErr) {
      if (ttsErr?.status === 401) {
        handleApiError(ttsErr, tokenId);
        return;
      }
      if (tokenId === state.interactionId) {
        showToast(ttsErr?.message || "Reply shown as text (voice unavailable).");
        resetOrbIdle();
      }
    }
  } catch (err) {
    handleApiError(err, tokenId);
  } finally {
    if (tokenId === state.interactionId) {
      state.busy = false;
      el.sendBtn.disabled = false;
    }
  }
}

function startBrowserRecognition() {
  if (!SpeechRecognitionCtor) {
    showToast("Browser speech recognition is unavailable here. Type below or enable server STT.");
    return;
  }

  stopAudioPlayback();
  const recognition = new SpeechRecognitionCtor();
  recognition.lang = state.lang === "bn" ? "bn-BD" : "en-US";
  recognition.interimResults = true;
  recognition.maxAlternatives = 1;

  let finalTranscript = "";
  state.recognition = recognition;
  setOrbState(
    "listening",
    state.lang === "bn" ? "শুনছি..." : "Listening...",
    state.lang === "auto" ? "Tip: pick বাংলা for Bangla script mic" : "Tap the orb to stop"
  );

  recognition.onresult = (event) => {
    let interim = "";
    for (let i = event.resultIndex; i < event.results.length; i += 1) {
      const piece = event.results[i][0]?.transcript || "";
      if (event.results[i].isFinal) {
        finalTranscript += `${piece} `;
      } else {
        interim += piece;
      }
    }
    const preview = (finalTranscript + interim).trim();
    if (preview) el.orbSubText.textContent = preview;
  };

  recognition.onerror = (event) => {
    state.recognition = null;
    if (event.error === "aborted") return;
    const msg =
      event.error === "not-allowed"
        ? "Microphone permission denied. Enable mic access in browser settings."
        : `Voice error: ${event.error}`;
    showToast(msg);
    resetOrbIdle();
  };

  recognition.onend = () => {
    state.recognition = null;
    const text = finalTranscript.trim();
    if (text) {
      handleTextSubmit(text);
    } else if (state.orbState === "listening") {
      resetOrbIdle();
    }
  };

  try {
    recognition.start();
  } catch {
    state.recognition = null;
    showToast("Could not start microphone.");
    resetOrbIdle();
  }
}

function pickSupportedRecorderMime() {
  if (!window.MediaRecorder) return "";
  const candidates = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg"];
  return candidates.find((type) => MediaRecorder.isTypeSupported(type)) || "";
}

async function uploadRecordedAudio(blob) {
  if (!blob || blob.size === 0) {
    resetOrbIdle();
    return;
  }
  const maxBytes = state.voiceConfig?.max_audio_bytes || 5 * 1024 * 1024;
  if (blob.size > maxBytes) {
    showToast("Recording is too large. Please keep voice messages shorter.");
    resetOrbIdle();
    return;
  }

  const tokenId = ++state.interactionId;
  state.busy = true;
  el.sendBtn.disabled = true;
  setOrbState("thinking", "Processing voice...", "Transcribing and replying");

  try {
    const activeToken = await ensureFreshSession();
    if (!activeToken || tokenId !== state.interactionId) return;

    const result = await sendVoiceTalk(state.baseUrl, activeToken, {
      audioBlob: blob,
      language: state.lang,
      userName: state.userName,
    });
    if (tokenId !== state.interactionId) return;

    appendMessage("user", result.transcript, `STT: ${result.stt_provider}`);
    pushHistory("user", result.transcript);
    appendMessage("flora", result.reply, `${result.llm_provider} / ${result.tts_voice}`);
    pushHistory("assistant", result.reply);

    const audioBlob = base64ToAudioBlob(result.audio_base64, result.audio_media_type);
    await playAudioBlob(audioBlob, tokenId, result.tts_voice);
  } catch (err) {
    handleApiError(err, tokenId);
  } finally {
    if (tokenId === state.interactionId) {
      state.busy = false;
      el.sendBtn.disabled = false;
    }
  }
}

async function startServerRecording() {
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
    showToast("Audio recording is not supported on this browser. Use text input below.");
    return;
  }
  stopAudioPlayback();
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch {
    showToast("Microphone permission denied. Enable mic access and try again.");
    return;
  }

  const mimeType = pickSupportedRecorderMime();
  const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
  state.mediaStream = stream;
  state.recorder = recorder;
  state.recordChunks = [];

  recorder.ondataavailable = (event) => {
    if (event.data && event.data.size > 0) {
      state.recordChunks.push(event.data);
    }
  };
  recorder.onstop = () => {
    clearTimeout(state.recordTimer);
    const finalMime = recorder.mimeType || mimeType || "audio/webm";
    const blob = new Blob(state.recordChunks, { type: finalMime });
    stream.getTracks().forEach((track) => track.stop());
    state.mediaStream = null;
    state.recorder = null;
    state.recordChunks = [];
    uploadRecordedAudio(blob);
  };

  recorder.start();
  setOrbState("listening", "Recording...", "Tap the orb when you finish speaking");
  state.recordTimer = setTimeout(() => {
    if (state.recorder && state.recorder.state === "recording") {
      state.recorder.stop();
    }
  }, MAX_RECORD_MS);
}

function handleOrbClick() {
  if (state.orbState === "speaking") {
    state.interactionId += 1;
    stopAudioPlayback();
    resetOrbIdle();
    return;
  }
  if (state.orbState === "listening") {
    if (state.recognition) {
      state.recognition.stop();
    } else if (state.recorder && state.recorder.state === "recording") {
      state.recorder.stop();
    }
    return;
  }
  if (state.busy) return;

  const sttMode = state.voiceConfig?.stt_provider || "browser";
  if (sttMode === "browser") {
    startBrowserRecognition();
  } else {
    startServerRecording();
  }
}

function enterAppView({ baseUrl, session, ttlMs, userName, remember, voiceConfig }) {
  state.baseUrl = baseUrl;
  state.userName = userName;
  state.rememberDevice = remember;
  state.voiceConfig = voiceConfig;
  state.history = [];
  applySession(session, ttlMs);

  el.messages.textContent = "";
  updateModeBadge();
  resetOrbIdle();

  el.pairingView.hidden = true;
  el.appView.hidden = false;
  setPairError("");

  const greeting = userName
    ? `Hi ${userName}! I am Flora. Tap the orb to talk or type below.`
    : "Hi! I am Flora. Tap the orb to talk or type below.";
  appendMessage("flora", greeting, "session active");
}

async function pairAndEnter(baseUrl, masterToken, userName, remember) {
  const gen = ++state.authGeneration;
  await checkHealth(baseUrl);
  const session = await pairDevice(baseUrl, masterToken, {
    deviceLabel: deriveDeviceLabel(userName),
  });
  if (gen !== state.authGeneration) {
    logoutSession(baseUrl, session.access_token).catch(() => {});
    return;
  }
  clearTokenInput();

  let voiceConfig;
  try {
    voiceConfig = await fetchVoiceConfig(baseUrl, session.access_token);
  } catch (err) {
    logoutSession(baseUrl, session.access_token).catch(() => {});
    throw err;
  }
  if (gen !== state.authGeneration) {
    logoutSession(baseUrl, session.access_token).catch(() => {});
    return;
  }

  enterAppView({
    baseUrl,
    session,
    ttlMs: Number(session.expires_in) * 1000,
    userName,
    remember,
    voiceConfig,
  });
}

async function restoreSavedSession(saved) {
  const gen = ++state.authGeneration;
  let baseUrl;
  try {
    baseUrl = normalizeBackendUrl(saved.baseUrl);
  } catch {
    clearSavedSession();
    return;
  }

  try {
    await checkHealth(baseUrl);
    const info = await getSessionInfo(baseUrl, saved.sessionToken);
    if (gen !== state.authGeneration) return;
    if (info.auth_type !== "session" || !Number.isFinite(Number(info.expires_in))) {
      clearSavedSession();
      return;
    }

    let activeToken = saved.sessionToken;
    let sessionId = info.session_id || saved.sessionId || "";
    let expiresIn = Number(info.expires_in);
    const ttlMs = Math.max(Number(saved.sessionTtlMs) || 0, expiresIn * 1000);

    if (expiresIn * 1000 <= getRefreshBufferMs(ttlMs)) {
      const refreshed = await refreshSession(baseUrl, activeToken);
      if (gen !== state.authGeneration) {
        logoutSession(baseUrl, refreshed.access_token).catch(() => {});
        return;
      }
      activeToken = refreshed.access_token;
      sessionId = refreshed.session_id;
      expiresIn = Number(refreshed.expires_in);
    }

    const voiceConfig = await fetchVoiceConfig(baseUrl, activeToken);
    if (gen !== state.authGeneration) return;

    enterAppView({
      baseUrl,
      session: {
        access_token: activeToken,
        session_id: sessionId,
        expires_in: expiresIn,
      },
      ttlMs: Math.max(ttlMs, expiresIn * 1000),
      userName: saved.userName || "",
      remember: saved.remember,
      voiceConfig,
    });
  } catch {
    if (gen !== state.authGeneration) return;
    clearSavedSession();
    el.appView.hidden = true;
    el.pairingView.hidden = false;
  }
}

function disconnect({ notifyServer = true, pairMessage = "" } = {}) {
  const prevBaseUrl = state.baseUrl;
  const prevToken = state.token;

  state.authGeneration += 1;
  state.interactionId += 1;
  clearTimeout(state.refreshTimer);
  state.refreshTimer = null;
  state.refreshPromise = null;

  stopAudioPlayback();
  stopActiveCapture();
  clearSavedSession();

  state.baseUrl = "";
  state.token = "";
  state.sessionId = "";
  state.expiresAtMs = 0;
  state.sessionTtlMs = 0;
  state.rememberDevice = false;
  state.voiceConfig = null;
  state.history = [];
  state.busy = false;
  el.sendBtn.disabled = false;
  el.messages.textContent = "";
  clearTokenInput();
  el.appView.hidden = true;
  el.pairingView.hidden = false;
  setPairError(pairMessage);
  resetOrbIdle();

  if (notifyServer && prevBaseUrl && prevToken) {
    logoutSession(prevBaseUrl, prevToken).catch((err) => {
      if (err?.status !== 401) {
        showToast("Signed out locally (server could not confirm revoke).");
      }
    });
  }
}

el.toggleToken.addEventListener("click", () => {
  const show = el.authToken.type === "password";
  el.authToken.type = show ? "text" : "password";
  el.toggleToken.textContent = show ? "Hide" : "Show";
  el.toggleToken.setAttribute("aria-label", show ? "Hide token" : "Show token");
});

el.pairForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  setPairError("");
  let baseUrl;
  try {
    baseUrl = normalizeBackendUrl(el.backendUrl.value);
  } catch (err) {
    setPairError(err.message);
    return;
  }

  const masterToken = el.authToken.value.trim();
  if (masterToken.length < 16) {
    setPairError("Auth token must be at least 16 characters long.");
    return;
  }
  const userName = el.userName.value.trim().slice(0, 40);
  el.pairSubmit.disabled = true;
  el.pairSubmit.textContent = "Pairing...";

  try {
    await pairAndEnter(baseUrl, masterToken, userName, el.rememberDevice.checked);
  } catch (err) {
    setPairError(err?.message || "Failed to pair with Flora.");
  } finally {
    el.pairSubmit.disabled = false;
    el.pairSubmit.textContent = "Pair & Launch Flora";
  }
});

el.disconnectBtn.addEventListener("click", () => disconnect());
el.orbButton.addEventListener("click", handleOrbClick);
el.stopAudioBtn.addEventListener("click", () => {
  state.interactionId += 1;
  stopAudioPlayback();
  resetOrbIdle();
});

el.langGroup.addEventListener("click", (event) => {
  const btn = event.target.closest(".lang-btn");
  if (!btn) return;
  state.lang = btn.dataset.lang || "auto";
  el.langGroup.querySelectorAll(".lang-btn").forEach((item) => {
    item.classList.toggle("is-active", item === btn);
  });
});

el.chatForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const value = el.chatInput.value;
  if (!value.trim() || state.busy) return;
  el.chatInput.value = "";
  handleTextSubmit(value);
});

document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && state.token && shouldRefreshNow()) {
    refreshActiveSession().catch(() => {});
  }
});

if ("serviceWorker" in navigator) {
  const isLocal = ["localhost", "127.0.0.1"].includes(window.location.hostname);
  if (window.location.protocol === "https:" || isLocal) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    });
  }
}

const saved = loadSavedSession();
if (saved) {
  el.backendUrl.value = saved.baseUrl;
  el.userName.value = saved.userName || "";
  el.rememberDevice.checked = saved.remember;
  restoreSavedSession(saved);
}
