// Thin wrapper around fetch for the FastAPI backend (proxied at /api by Vite).

const TOKEN_KEY = "nrt.token";
export const SESSION_EVENT = "nrt-session-change";
let sessionToken = null;
try {
  sessionToken = localStorage.getItem(TOKEN_KEY);
} catch {
  // Keep the session in memory when browser storage is unavailable.
}

export class ApiError extends Error {
  constructor(message, status, detail) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

/**
 * api("/wallet")                         GET
 * api("/listings", { asset_id, price })  POST JSON
 * api("/assets", formData)               POST multipart
 * api("/listings/3", null, { method: "DELETE" })
 */
export async function api(path, body, { method } = {}) {
  const isForm = typeof FormData !== "undefined" && body instanceof FormData;
  const hasBody = body !== undefined && body !== null;
  const token = getToken();
  let res;
  try {
    res = await fetch(`/api${path}`, {
      method: method ?? (hasBody ? "POST" : "GET"),
      headers: {
        ...(hasBody && !isForm ? { "Content-Type": "application/json" } : {}),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: hasBody ? (isForm ? body : JSON.stringify(body)) : undefined,
    });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new ApiError("Can't reach the server. Is the backend running?", 0);
  }

  if (res.status === 204) return null;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    // An expired or revoked session: drop it everywhere (auth routes report their own errors).
    if (res.status === 401 && token && !path.startsWith("/auth/")) {
      setToken(null);
      window.dispatchEvent(new Event("nrt:signed-out"));
    }
    throw new ApiError(errorMessage(res.status, data.detail), res.status, data.detail);
  }
  return data;
}

export function qs(params) {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") search.set(key, value);
  }
  const s = search.toString();
  return s ? `?${s}` : "";
}

function errorMessage(status, detail) {
  if (status === 501) return "This step isn't available on the server yet.";
  if (typeof detail === "string") return detail;
  if (detail && typeof detail.message === "string") return detail.message;
  // FastAPI validation errors: [{loc, msg, ...}]
  if (Array.isArray(detail) && detail[0]?.msg) return detail[0].msg.replace(/^Value error, /, "");
  return "Something went wrong. Please try again.";
}

export function getToken() {
  return sessionToken;
}

export function setToken(token) {
  sessionToken = token;
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    // The in-memory session still works until this page is closed.
  }
  window.dispatchEvent(new Event(SESSION_EVENT));
}
