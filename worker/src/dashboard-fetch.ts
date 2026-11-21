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

function githubToken(env: DashboardFetchEnv): string {
  const dedicated = (env.DASHBOARD_GITHUB_TOKEN ?? "").trim();
  if (dedicated.length > 0) {
    return dedicated;
  }
  return env.GH_DISPATCH_TOKEN;
}

export function shiftEtDate(etDate: string, daysBack: number): string {
  const [y, m, d] = etDate.split("-").map((part) => Number(part));
  const utc = Date.UTC(y, m - 1, d) - daysBack * 24 * 60 * 60 * 1000;
  return new Date(utc).toISOString().slice(0, 10);
}

async function fetchOneReport(
  env: DashboardFetchEnv,
  etDate: string,
): Promise<DashboardInput> {
  const path = reportPathForEtDate(etDate);
  const url =
    `https://api.github.com/repos/${env.GITHUB_REPOSITORY}/contents/${path}?ref=state`;
  const token = githubToken(env);
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), DASHBOARD_FETCH_TIMEOUT_MS);
  let response: Response;
  try {
    response = await fetch(url, {
      headers: {
        // Same shape as deadman Contents checks (proven on this Worker).
        authorization: `Bearer ${token}`,
        accept: "application/vnd.github+json",
        "user-agent": "heman-scan-worker",
        "x-github-api-version": "2022-11-28",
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
    return { kind: "fetch_error", reason: "auth" };
  }
  if (response.status !== 200) {
    return { kind: "fetch_error", reason: "http" };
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
  for (let daysBack = 0; daysBack < DASHBOARD_REPORT_LOOKBACK_DAYS; daysBack += 1) {
    const day = shiftEtDate(etDate, daysBack);
    const result = await fetchOneReport(env, day);
    if (result.kind === "ok") {
      return result;
    }
    if (result.kind === "fetch_error") {
      return result;
    }
  }
  return { kind: "missing", sessionDate: etDate };
}

export function sessionDateForNow(nowMs: number = Date.now()): string {
  return etDateFromUtcMillis(nowMs);
}
