/**
 * Load nightly report JSON from the GitHub `state` branch (Contents API).
 * Same path convention as the dead-man switch — no vendor market APIs.
 */

import type { DashboardInput } from "./dashboard-view.ts";
import { etDateFromUtcMillis, reportPathForEtDate } from "./deadman.ts";

/** Max decoded report JSON bytes (feature security: size-validate untrusted input). */
export const DASHBOARD_REPORT_MAX_BYTES = 512 * 1024;

/** Ceiling for Contents API wait (docs/security.md safe failure). */
export const DASHBOARD_FETCH_TIMEOUT_MS = 8_000;

/** How many prior calendar days to search when today's report is missing. */
export const DASHBOARD_REPORT_LOOKBACK_DAYS = 7;

export type DashboardFetchEnv = {
  GH_DISPATCH_TOKEN: string;
  GITHUB_REPOSITORY: string;
  /** Optional read-only token; preferred for Contents: Read on `state`. */
  DASHBOARD_GITHUB_TOKEN?: string;
};

/** Strip paste accidents: Bearer prefix, quotes, whitespace. Never log the value. */
export function normalizeGithubToken(raw: string): string {
  let token = raw.trim();
  if (token.length >= 7 && token.slice(0, 7).toLowerCase() === "bearer ") {
    token = token.slice(7).trim();
  }
  if (
    (token.startsWith('"') && token.endsWith('"')) ||
    (token.startsWith("'") && token.endsWith("'"))
  ) {
    token = token.slice(1, -1).trim();
  }
  return token;
}

function candidateTokens(env: DashboardFetchEnv): { source: "dedicated" | "dispatch"; token: string }[] {
  const out: { source: "dedicated" | "dispatch"; token: string }[] = [];
  const dedicated = normalizeGithubToken(String(env.DASHBOARD_GITHUB_TOKEN ?? ""));
  const dispatch = normalizeGithubToken(String(env.GH_DISPATCH_TOKEN ?? ""));
  if (dedicated.length > 0) {
    out.push({ source: "dedicated", token: dedicated });
  }
  if (dispatch.length > 0 && dispatch !== dedicated) {
    out.push({ source: "dispatch", token: dispatch });
  }
  return out;
}

export function shiftEtDate(etDate: string, daysBack: number): string {
  const [y, m, d] = etDate.split("-").map((part) => Number(part));
  const utc = Date.UTC(y, m - 1, d) - daysBack * 24 * 60 * 60 * 1000;
  return new Date(utc).toISOString().slice(0, 10);
}

async function fetchOneReport(
  env: DashboardFetchEnv,
  etDate: string,
  token: string,
): Promise<DashboardInput> {
  const path = reportPathForEtDate(etDate);
  const url =
    `https://api.github.com/repos/${env.GITHUB_REPOSITORY}/contents/${path}?ref=state`;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), DASHBOARD_FETCH_TIMEOUT_MS);
  let response: Response;
  try {
    response = await fetch(url, {
      headers: {
        // Identical to deadman Contents checks.
        authorization: `Bearer ${token}`,
        accept: "application/vnd.github+json",
      },
      signal: controller.signal,
    });
  } catch {
    return { kind: "fetch_error", reason: "network" };
  } finally {
    clearTimeout(timer);
  }
  if (response.status === 404) {
    return { kind: "missing", sessionDate: etDate };
  }
  if (response.status === 401 || response.status === 403) {
    return {
      kind: "fetch_error",
      reason: "auth",
      detail: `HTTP ${response.status}`,
    };
  }
  if (response.status !== 200) {
    return { kind: "fetch_error", reason: "http", detail: `HTTP ${response.status}` };
  }

  try {
    const text = await response.text();
    if (text.length > DASHBOARD_REPORT_MAX_BYTES * 2) {
      return { kind: "fetch_error", reason: "size" };
    }
    // GitHub Contents JSON envelope (base64), or raw report JSON.
    const parsed: unknown = JSON.parse(text);
    if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) {
      return { kind: "fetch_error", reason: "parse" };
    }
    if ("content" in parsed && !("schema_version" in parsed)) {
      if (typeof (parsed as { content: unknown }).content !== "string") {
        return { kind: "fetch_error", reason: "parse" };
      }
      const encoding =
        "encoding" in parsed && typeof (parsed as { encoding: unknown }).encoding === "string"
          ? (parsed as { encoding: string }).encoding
          : "base64";
      if (encoding !== "base64") {
        return { kind: "fetch_error", reason: "parse" };
      }
      const b64 = (parsed as { content: string }).content.replaceAll("\n", "");
      if (b64.length > Math.ceil((DASHBOARD_REPORT_MAX_BYTES * 4) / 3) + 4) {
        return { kind: "fetch_error", reason: "size" };
      }
      const raw = atob(b64);
      if (raw.length > DASHBOARD_REPORT_MAX_BYTES) {
        return { kind: "fetch_error", reason: "size" };
      }
      return { kind: "ok", report: JSON.parse(raw) as unknown };
    }
    return { kind: "ok", report: parsed };
  } catch {
    return { kind: "fetch_error", reason: "parse" };
  }
}

export async function fetchSessionReport(
  env: DashboardFetchEnv,
  etDate: string,
): Promise<DashboardInput> {
  const tokens = candidateTokens(env);
  if (tokens.length === 0) {
    return { kind: "fetch_error", reason: "auth", detail: "no GitHub token configured" };
  }

  let lastError: DashboardInput | null = null;
  for (let daysBack = 0; daysBack < DASHBOARD_REPORT_LOOKBACK_DAYS; daysBack += 1) {
    const day = shiftEtDate(etDate, daysBack);
    let sawMissing = false;
    for (const { source, token } of tokens) {
      const result = await fetchOneReport(env, day, token);
      if (result.kind === "ok") {
        return result;
      }
      if (result.kind === "missing") {
        sawMissing = true;
        continue;
      }
      // Token-scoped failure — try the next candidate before giving up on the day.
      if (result.kind === "fetch_error" && result.reason === "auth") {
        lastError = {
          kind: "fetch_error",
          reason: "auth",
          detail: `${result.detail} via ${source}`,
        };
        continue;
      }
      lastError = result;
    }
    if (!sawMissing && lastError !== null) {
      // No missing report; every token failed for this day.
      return lastError;
    }
  }
  if (lastError !== null) {
    return lastError;
  }
  return { kind: "missing", sessionDate: etDate };
}

export function sessionDateForNow(nowMs: number = Date.now()): string {
  return etDateFromUtcMillis(nowMs);
}
