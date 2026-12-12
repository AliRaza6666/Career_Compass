// Minimal frontend client for the Career Compass auth API (works in any browser, and in Node 18+).
// The token is stored in localStorage here for simplicity. Any JavaScript on your page can read it,
// so never render untrusted HTML (XSS) and never log the token.

const API = "http://localhost:8000";
const TOKEN_KEY = "cc_token";
const SESSION_ENDING_CODES = ["NO_TOKEN", "TOKEN_EXPIRED", "TOKEN_INVALID", "SESSION_REVOKED"];

function getToken() { return localStorage.getItem(TOKEN_KEY); }
function clearSession() { localStorage.removeItem(TOKEN_KEY); /* + reset your user state, redirect to /login */ }

async function api(path, { method = "GET", body, auth = true } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (auth && getToken()) headers.Authorization = `Bearer ${getToken()}`;
  const res = await fetch(API + path, { method, headers, body: body ? JSON.stringify(body) : undefined });
  const data = await res.json();
  // Only these codes mean "your session is over". INVALID_CREDENTIALS (wrong password) must NOT clear anything.
  if (res.status === 401 && SESSION_ENDING_CODES.includes(data.code)) clearSession();
  return { ok: res.ok, status: res.status, data, retryAfter: res.headers.get("Retry-After") };
}

async function register(name, email, password) {
  const r = await api("/api/auth/register", { method: "POST", body: { name, email, password }, auth: false });
  if (r.ok) localStorage.setItem(TOKEN_KEY, r.data.data.token);   // registration also logs the user in
  return r;                                                         // else r.data.code / r.data.errors[] explain why
}

async function login(email, password) {
  const r = await api("/api/auth/login", { method: "POST", body: { email, password }, auth: false });
  if (r.ok) localStorage.setItem(TOKEN_KEY, r.data.data.token);
  return r;
}

async function currentUser() { return api("/api/auth/me"); }   // call on app start to restore a session

async function logout() {
  await api("/api/auth/logout", { method: "POST" });   // revokes the token on the server
  clearSession();                                       // ALWAYS clear locally, even if the request failed
}

if (typeof module !== "undefined") module.exports = { register, login, currentUser, logout, getToken, api };
