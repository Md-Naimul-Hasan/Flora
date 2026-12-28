const LOOPBACK_HOSTS = new Set(["127.0.0.1", "localhost", "[::1]"]);

export class FloraApiError extends Error {
  constructor(message, status = 0) {
    super(message);
    this.name = "FloraApiError";
    this.status = status;
  }
}

export function normalizeBackendUrl(rawUrl) {
  const trimmed = String(rawUrl || "").trim();
  if (!trimmed) {
    throw new FloraApiError("Enter your Flora backend URL.");
  }

  let parsed;
  try {
    parsed = new URL(trimmed);
  } catch {
    throw new FloraApiError("Enter a valid URL (for example, http://127.0.0.1:8000).");
  }

  if (parsed.username || parsed.password) {
    throw new FloraApiError("Do not include credentials inside the backend URL.");
  }
  if (parsed.search || parsed.hash) {
    throw new FloraApiError("Backend URL must not contain query parameters or fragments.");
  }

  const isHttps = parsed.protocol === "https:";
  const isLoopbackHttp = parsed.protocol === "http:" && LOOPBACK_HOSTS.has(parsed.hostname);
  if (!isHttps && !isLoopbackHttp) {
    throw new FloraApiError(
      "Remote servers must use HTTPS. Plain HTTP is allowed only for localhost or 127.0.0.1."
    );
  }

  return parsed.origin;
}

async function fetchWithTimeout(url, options, timeoutMs = 30000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, { ...options, signal: controller.signal });
  } catch (err) {
    if (err && err.name === "AbortError") {
      throw new FloraApiError("Request timed out. Please try again.", 408);
    }
    throw new FloraApiError(
      `Cannot reach Flora backend. Check that it is running and ALLOWED_ORIGINS includes ${window.location.origin}.`
    );
  } finally {
    clearTimeout(timer);
  }
}

async function parseErrorDetail(response) {
  if (response.status === 429) {
    const retryAfter = response.headers.get("Retry-After");
    return retryAfter
      ? `Rate limit reached. Please wait ${retryAfter}s and try again.`
      : "Rate limit reached. Please wait a moment and try again.";
  }

  let detail = "";
  try {
    const data = await response.json();
    if (typeof data?.detail === "string") {
      detail = data.detail;
    } else if (Array.isArray(data?.detail)) {
      detail = data.detail.map((item) => item?.msg || "").filter(Boolean).join(" ");
    }
  } catch {
    detail = "";
  }

  if (response.status === 401) {
    return detail || "Invalid or expired auth token.";
  }
  return detail || `Server error (HTTP ${response.status}).`;
}

function authHeaders(token, extra = {}) {
  return { Authorization: `Bearer ${token}`, ...extra };
}

function validateSessionPayload(data) {
  if (
    typeof data?.access_token !== "string" ||
    !data.access_token ||
    !Number.isFinite(Number(data?.expires_in)) ||
    Number(data.expires_in) <= 0
  ) {
    throw new FloraApiError("Server returned an invalid session response.");
  }
  return data;
}

export async function checkHealth(baseUrl) {
  const res = await fetchWithTimeout(`${baseUrl}/health`, { method: "GET" }, 10000);
  if (!res.ok) {
    throw new FloraApiError(await parseErrorDetail(res), res.status);
  }
  return res.json();
}

export async function pairDevice(baseUrl, masterToken, { deviceLabel } = {}) {
  const res = await fetchWithTimeout(
    `${baseUrl}/api/v1/auth/pair`,
    {
      method: "POST",
      headers: authHeaders(masterToken, { "Content-Type": "application/json" }),
      body: JSON.stringify({ device_label: deviceLabel || "Paired device" }),
    },
    10000
  );
  if (res.status === 404) {
    throw new FloraApiError(
      "Pairing endpoint not found (HTTP 404). Restart the Flora backend with the updated auth code.",
      404
    );
  }
  if (!res.ok) {
    throw new FloraApiError(await parseErrorDetail(res), res.status);
  }
  return validateSessionPayload(await res.json());
}

export async function getSessionInfo(baseUrl, sessionToken) {
  const res = await fetchWithTimeout(
    `${baseUrl}/api/v1/auth/session`,
    { method: "GET", headers: authHeaders(sessionToken) },
    10000
  );
  if (!res.ok) {
    throw new FloraApiError(await parseErrorDetail(res), res.status);
  }
  return res.json();
}

export async function refreshSession(baseUrl, sessionToken) {
  const res = await fetchWithTimeout(
    `${baseUrl}/api/v1/auth/refresh`,
    { method: "POST", headers: authHeaders(sessionToken) },
    10000
  );
  if (!res.ok) {
    throw new FloraApiError(await parseErrorDetail(res), res.status);
  }
  return validateSessionPayload(await res.json());
}

export async function logoutSession(baseUrl, sessionToken) {
  const res = await fetchWithTimeout(
    `${baseUrl}/api/v1/auth/logout`,
    { method: "POST", headers: authHeaders(sessionToken) },
    8000
  );
  if (!res.ok) {
    throw new FloraApiError(await parseErrorDetail(res), res.status);
  }
  return res.json();
}

export async function fetchVoiceConfig(baseUrl, token) {
  const res = await fetchWithTimeout(
    `${baseUrl}/api/v1/voice/config`,
    { method: "GET", headers: authHeaders(token) },
    10000
  );
  if (!res.ok) {
    throw new FloraApiError(await parseErrorDetail(res), res.status);
  }
  return res.json();
}

export async function sendChat(baseUrl, token, { message, history, userName }) {
  const res = await fetchWithTimeout(
    `${baseUrl}/api/v1/chat`,
    {
      method: "POST",
      headers: authHeaders(token, { "Content-Type": "application/json" }),
      body: JSON.stringify({
        message,
        history,
        user_name: userName || null,
      }),
    },
    35000
  );
  if (!res.ok) {
    throw new FloraApiError(await parseErrorDetail(res), res.status);
  }
  return res.json();
}

export async function synthesizeSpeech(baseUrl, token, { text, language }) {
  const res = await fetchWithTimeout(
    `${baseUrl}/api/v1/voice/tts`,
    {
      method: "POST",
      headers: authHeaders(token, { "Content-Type": "application/json" }),
      body: JSON.stringify({ text, language }),
    },
    30000
  );
  if (!res.ok) {
    throw new FloraApiError(await parseErrorDetail(res), res.status);
  }
  const mediaType = (res.headers.get("Content-Type") || "").split(";")[0].trim().toLowerCase();
  if (!mediaType.startsWith("audio/")) {
    throw new FloraApiError("TTS returned an unexpected non-audio response.");
  }
  const blob = await res.blob();
  return {
    blob,
    voice: res.headers.get("X-Flora-Voice") || "",
    language: res.headers.get("X-Flora-Language") || language,
    provider: res.headers.get("X-Flora-Voice-Provider") || "",
  };
}

function mimeToExt(mime) {
  const clean = (mime || "").split(";")[0].trim().toLowerCase();
  if (clean.includes("mp4") || clean.includes("m4a")) return ".m4a";
  if (clean.includes("ogg")) return ".ogg";
  if (clean.includes("wav")) return ".wav";
  if (clean.includes("mpeg") || clean.includes("mp3")) return ".mp3";
  return ".webm";
}

export async function sendVoiceTalk(baseUrl, token, { audioBlob, language, userName }) {
  const mime = (audioBlob.type || "audio/webm").trim();
  const form = new FormData();
  form.append("audio", audioBlob, `flora-input${mimeToExt(mime)}`);
  form.append("language", language || "auto");
  if (userName) {
    form.append("user_name", userName);
  }

  const res = await fetchWithTimeout(
    `${baseUrl}/api/v1/voice/talk`,
    {
      method: "POST",
      headers: authHeaders(token),
      body: form,
    },
    45000
  );
  if (!res.ok) {
    throw new FloraApiError(await parseErrorDetail(res), res.status);
  }
  return res.json();
}
