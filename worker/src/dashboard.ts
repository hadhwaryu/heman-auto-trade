/**
 * Read-only night-desk dashboard (docs/features/dashboard.md).
 * No broker / Massive / Finnhub calls — only GitHub state-branch report JSON.
 */

import { fetchSessionReport, sessionDateForNow } from "./dashboard-fetch.ts";
import { renderDashboardHtml, renderDashboardJson } from "./dashboard-render.ts";
import { buildDashboardView } from "./dashboard-view.ts";

export const DASHBOARD_CSP =
  "default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'";

export type DashboardEnv = {
  DASHBOARD_ACCESS_SECRET?: string;
  GH_DISPATCH_TOKEN: string;
  GITHUB_REPOSITORY: string;
};

export function isDashboardPath(pathname: string): boolean {
  return pathname === "/dashboard" || pathname === "/api/report";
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
  const token = header.slice(prefix.length);
  if (token.length !== secret.length) {
    return false;
  }
  let diff = 0;
  for (let i = 0; i < token.length; i += 1) {
    diff |= token.charCodeAt(i) ^ secret.charCodeAt(i);
  }
  return diff === 0;
}

export function dashboardSecurityHeaders(): Headers {
  const headers = new Headers();
  headers.set("Content-Security-Policy", DASHBOARD_CSP);
  headers.set("X-Content-Type-Options", "nosniff");
  headers.set("Referrer-Policy", "no-referrer");
  headers.set("X-Frame-Options", "DENY");
  // Intentionally omit Access-Control-Allow-Origin (same-origin only).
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

export async function handleDashboardRequest(
  request: Request,
  env: DashboardEnv,
  pathname: string,
): Promise<Response> {
  const secret = env.DASHBOARD_ACCESS_SECRET ?? "";
  if (secret.length === 0) {
    return dashboardMisconfigured();
  }
  if (!bearerMatches(request.headers.get("Authorization"), secret)) {
    return dashboardUnauthorized();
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
