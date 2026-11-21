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

export type DashboardFetchEnv = {
  GH_DISPATCH_TOKEN: string;
  GITHUB_REPOSITORY: string;
};

export async function fetchSessionReport(
  env: DashboardFetchEnv,
  etDate: string,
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
        authorization: `Bearer ${env.GH_DISPATCH_TOKEN}`,
        accept: "application/vnd.github+json",
      },
      signal: controller.signal,
    });
  } catch {
    return { kind: "fetch_error" };
  } finally {
    clearTimeout(timer);
  }
  if (response.status === 404) {
    return { kind: "missing", sessionDate: etDate };
  }
  if (response.status !== 200) {
    return { kind: "fetch_error" };
  }
  let body: unknown;
  try {
    body = await response.json();
  } catch {
    return { kind: "fetch_error" };
  }
  if (
    typeof body !== "object" ||
    body === null ||
    !("content" in body) ||
    typeof (body as { content: unknown }).content !== "string"
  ) {
    return { kind: "fetch_error" };
  }
  const encoding =
    "encoding" in body && typeof (body as { encoding: unknown }).encoding === "string"
      ? (body as { encoding: string }).encoding
      : "base64";
  if (encoding !== "base64") {
    return { kind: "fetch_error" };
  }
  const b64 = (body as { content: string }).content.replaceAll("\n", "");
  // Base64 expands ~4/3; reject clearly oversized payloads before atob.
  if (b64.length > Math.ceil((DASHBOARD_REPORT_MAX_BYTES * 4) / 3) + 4) {
    return { kind: "fetch_error" };
  }
  try {
    const raw = atob(b64);
    if (raw.length > DASHBOARD_REPORT_MAX_BYTES) {
      return { kind: "fetch_error" };
    }
    const report = JSON.parse(raw) as unknown;
    return { kind: "ok", report };
  } catch {
    return { kind: "fetch_error" };
  }
}

export function sessionDateForNow(nowMs: number = Date.now()): string {
  return etDateFromUtcMillis(nowMs);
}
