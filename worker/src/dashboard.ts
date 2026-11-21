/**
 * Read-only night-desk dashboard (docs/features/dashboard.md).
 * Browser: password form → HttpOnly cookie. API/curl: Bearer token.
 * No broker / Massive / Finnhub calls — only GitHub state-branch report JSON.
 */

import { fetchSessionReport, sessionDateForNow } from "./dashboard-fetch.ts";
import { renderDashboardHtml, renderDashboardJson } from "./dashboard-render.ts";
import { buildDashboardView } from "./dashboard-view.ts";

export const DASHBOARD_CSP =
  "default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; base-uri 'none'; form-action 'self'; frame-ancestors 'none'";

export const DASHBOARD_COOKIE = "heman_desk";
const SESSION_PAYLOAD = "dashboard-session-v1";

export type DashboardEnv = {
  DASHBOARD_ACCESS_SECRET?: string;
  GH_DISPATCH_TOKEN: string;
  GITHUB_REPOSITORY: string;
  DASHBOARD_GITHUB_TOKEN?: string;
};

export function isDashboardPath(pathname: string): boolean {
  return (
    pathname === "/dashboard" ||
    pathname === "/dashboard/login" ||
    pathname === "/api/report"
  );
}

/** Constant-time-ish compare for equal-length strings (Worker-safe). */
export function timingSafeEqual(a: string, b: string): boolean {
  if (a.length !== b.length) {
    return false;
  }
  let diff = 0;
  for (let i = 0; i < a.length; i += 1) {
    diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  }
  return diff === 0;
}

/** Constant-time-ish compare for Bearer tokens (Worker-safe). */
export function bearerMatches(header: string | null, secret: string): boolean {
  if (header === null || secret.length === 0) {
    return false;
  }
  const prefix = "Bearer ";
  if (!header.startsWith(prefix)) {
    return false;
  }
  return timingSafeEqual(header.slice(prefix.length), secret);
}

export async function sessionToken(secret: string): Promise<string> {
  const key = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
  const signature = await crypto.subtle.sign(
    "HMAC",
    key,
    new TextEncoder().encode(SESSION_PAYLOAD),
  );
  return [...new Uint8Array(signature)].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

export function readCookie(header: string | null, name: string): string | null {
  if (header === null || header.length === 0) {
    return null;
  }
  for (const part of header.split(";")) {
    const trimmed = part.trim();
    const eq = trimmed.indexOf("=");
    if (eq <= 0) {
      continue;
    }
    if (trimmed.slice(0, eq) === name) {
      return trimmed.slice(eq + 1);
    }
  }
  return null;
}

export async function cookieMatches(cookieHeader: string | null, secret: string): Promise<boolean> {
  const value = readCookie(cookieHeader, DASHBOARD_COOKIE);
  if (value === null || secret.length === 0) {
    return false;
  }
  const expected = await sessionToken(secret);
  return timingSafeEqual(value, expected);
}

export async function isDashboardAuthorized(request: Request, secret: string): Promise<boolean> {
  if (bearerMatches(request.headers.get("Authorization"), secret)) {
    return true;
  }
  return cookieMatches(request.headers.get("Cookie"), secret);
}

export function dashboardSecurityHeaders(): Headers {
  const headers = new Headers();
  headers.set("Content-Security-Policy", DASHBOARD_CSP);
  headers.set("X-Content-Type-Options", "nosniff");
  headers.set("Referrer-Policy", "no-referrer");
  headers.set("X-Frame-Options", "DENY");
  return headers;
}

export function dashboardUnauthorized(): Response {
  const headers = dashboardSecurityHeaders();
  headers.set("content-type", "text/plain; charset=utf-8");
  return new Response("forbidden", { status: 401, headers });
}

export function dashboardMisconfigured(): Response {
  const headers = dashboardSecurityHeaders();
  headers.set("content-type", "text/plain; charset=utf-8");
  return new Response("dashboard unavailable", { status: 503, headers });
}

export function escapeHtml(value: string): string {
  return value
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

export function renderLoginHtml(error: string | null = null): string {
  const err =
    error === null
      ? ""
      : `<p class="muted" data-state="error">${escapeHtml(error)}</p>`;
  return `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>Heman · Night desk</title>
<style>
:root { color-scheme: dark; --bg:#0c1118; --ink:#e8eef7; --muted:#8b9bb4; --accent:#7eb8ff; --line:#243044; }
* { box-sizing: border-box; }
body {
  margin: 0; min-height: 100vh; color: var(--ink);
  font-family: "Iowan Old Style", "Palatino Linotype", Palatino, Georgia, serif;
  background:
    radial-gradient(1200px 600px at 10% -10%, #1a2a44 0%, transparent 55%),
    radial-gradient(900px 500px at 90% 0%, #152033 0%, transparent 50%),
    var(--bg);
}
main { max-width: 24rem; margin: 0 auto; padding: 4rem 1.5rem; }
.brand { font-size: 0.75rem; letter-spacing: 0.28em; text-transform: uppercase; color: var(--accent); }
h1 { font-weight: 400; font-size: 1.75rem; margin: 0.7rem 0 1rem; }
.muted { color: var(--muted); }
label { display: block; font-size: 0.85rem; color: var(--muted); margin-bottom: 0.4rem; }
input[type=password] {
  width: 100%; padding: 0.7rem 0.75rem; border-radius: 6px; border: 1px solid var(--line);
  background: #121a26; color: var(--ink); font-size: 1rem; margin-bottom: 1rem;
}
button {
  width: 100%; padding: 0.75rem 1rem; border: 0; border-radius: 6px;
  background: var(--accent); color: #0c1118; font-size: 1rem; cursor: pointer;
}
</style>
</head>
<body>
<main>
<p class="brand">Heman</p>
<h1>Night desk</h1>
<p class="muted">Enter your dashboard access secret to view tonight’s report.</p>
${err}
<form method="post" action="/dashboard/login" autocomplete="current-password">
  <label for="password">Access secret</label>
  <input id="password" name="password" type="password" required autofocus />
  <button type="submit">Open night desk</button>
</form>
</main>
</body>
</html>`;
}

function loginPage(error: string | null = null, status = 200): Response {
  const headers = dashboardSecurityHeaders();
  headers.set("content-type", "text/html; charset=utf-8");
  return new Response(renderLoginHtml(error), { status, headers });
}

function passwordAccepted(password: string, secret: string): boolean {
  if (password.length !== secret.length) {
    return false;
  }
  return timingSafeEqual(password, secret);
}

export async function handleDashboardLogin(
  request: Request,
  env: DashboardEnv,
): Promise<Response> {
  const secret = env.DASHBOARD_ACCESS_SECRET ?? "";
  if (secret.length === 0) {
    return dashboardMisconfigured();
  }
  let password = "";
  try {
    const form = await request.formData();
    const raw = form.get("password");
    password = typeof raw === "string" ? raw : "";
  } catch {
    return loginPage("Could not read form", 400);
  }
  if (!passwordAccepted(password, secret)) {
    return loginPage("Wrong secret", 401);
  }
  const token = await sessionToken(secret);
  const headers = dashboardSecurityHeaders();
  headers.set(
    "Set-Cookie",
    `${DASHBOARD_COOKIE}=${token}; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=604800`,
  );
  headers.set("Location", "/dashboard");
  return new Response(null, { status: 303, headers });
}

export async function handleDashboardRequest(
  request: Request,
  env: DashboardEnv,
  pathname: string,
): Promise<Response> {
  const secret = env.DASHBOARD_ACCESS_SECRET ?? "";
  if (secret.length === 0) {
    return dashboardMisconfigured();
  }
  const authorized = await isDashboardAuthorized(request, secret);
  if (!authorized) {
    if (pathname === "/api/report") {
      return dashboardUnauthorized();
    }
    return loginPage(null, 200);
  }

  const sessionDate = sessionDateForNow();
  const input = await fetchSessionReport(env, sessionDate);
  const view = buildDashboardView(input);
  const headers = dashboardSecurityHeaders();
  if (pathname === "/api/report") {
    headers.set("content-type", "application/json; charset=utf-8");
    return new Response(renderDashboardJson(view), { status: 200, headers });
  }
  headers.set("content-type", "text/html; charset=utf-8");
  return new Response(renderDashboardHtml(view), { status: 200, headers });
}
