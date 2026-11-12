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
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

export async function api(path, body, { token = getToken(), signal } = {}) {
  let res;
  try {
    res = await fetch(`/api${path}`, {
      method: body === undefined ? "GET" : "POST",
      headers: {
        "Content-Type": "application/json",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new ApiError("Can't reach the server. Is the backend running?", 0);
  }

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    // A failed old request must not clear a newer login session.
    if (res.status === 401 && token && token === getToken()) setToken(null);
    throw new ApiError(errorMessage(res.status, data.detail), res.status);
  }
  return data;
}

function errorMessage(status, detail) {
  if (status === 501) return "This step isn't available on the server yet.";
  if (typeof detail === "string") return detail;
  // FastAPI validation errors: [{loc, msg, ...}]
  if (Array.isArray(detail) && detail[0]?.msg) return detail[0].msg;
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
