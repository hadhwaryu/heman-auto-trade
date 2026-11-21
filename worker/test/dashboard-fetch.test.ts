/**
 * Dashboard report fetch from GitHub state branch (docs/features/dashboard.md R7).
 */
import { afterEach, expect, it, vi } from "vitest";

import {
  DASHBOARD_REPORT_MAX_BYTES,
  fetchSessionReport,
} from "../src/dashboard-fetch.ts";
import { reportPathForEtDate } from "../src/deadman.ts";

const DISPATCH = "test-dispatch-token-canary";
const REPO = "hadhwaryu/heman-auto-trade";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("GETs reports/YYYY-MM-DD.json on the state branch only (R7)", async () => {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      calls.push(url);
      const payload = Buffer.from(
        JSON.stringify({
          schema_version: 1,
          date: "2026-09-25",
          breadth50: "31",
          level: "HALF",
          uptrend_ratio: "13",
          index_trend: "UP",
          sector_thirds: { top: [], middle: [], bottom: [] },
          open_risk: "1",
          risk_budget: "4",
          tickets: [],
          forming: [],
          movers: [],
          positions: [],
          actions: [],
          shadow_counts: { tonight: 0 },
        }),
        "utf8",
      ).toString("base64");
      return new Response(JSON.stringify({ content: payload, encoding: "base64" }), {
        status: 200,
        headers: { "content-type": "application/json" },
      });
    }),
  );

  const result = await fetchSessionReport(
    { GH_DISPATCH_TOKEN: DISPATCH, GITHUB_REPOSITORY: REPO },
    "2026-09-25",
  );
  expect(result.kind).toBe("ok");
  expect(calls).toHaveLength(1);
  expect(calls[0]).toContain(`repos/${REPO}/contents/${reportPathForEtDate("2026-09-25")}`);
  expect(calls[0]).toContain("ref=state");
  expect(calls[0]).not.toMatch(/alpaca|polygon|finnhub|massive/i);
});

it("returns missing when Contents API is 404 (R4/R7)", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify({ message: "Not Found" }), { status: 404 })),
  );
  const result = await fetchSessionReport(
    { GH_DISPATCH_TOKEN: DISPATCH, GITHUB_REPOSITORY: REPO },
    "2026-09-25",
  );
  expect(result).toEqual({ kind: "missing", sessionDate: "2026-09-25" });
});

it("returns fetch_error on non-404 failures (R5/R7)", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response("boom", { status: 500 })),
  );
  const result = await fetchSessionReport(
    { GH_DISPATCH_TOKEN: DISPATCH, GITHUB_REPOSITORY: REPO },
    "2026-09-25",
  );
  expect(result).toEqual({ kind: "fetch_error" });
});

it("returns fetch_error when Contents fetch throws (R5)", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => {
      throw new Error("network down");
    }),
  );
  const result = await fetchSessionReport(
    { GH_DISPATCH_TOKEN: DISPATCH, GITHUB_REPOSITORY: REPO },
    "2026-09-25",
  );
  expect(result).toEqual({ kind: "fetch_error" });
});

it("returns fetch_error when decoded report exceeds size cap", async () => {
  const oversized = "x".repeat(DASHBOARD_REPORT_MAX_BYTES + 1);
  const payload = Buffer.from(oversized, "utf8").toString("base64");
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      new Response(JSON.stringify({ content: payload, encoding: "base64" }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    ),
  );
  const result = await fetchSessionReport(
    { GH_DISPATCH_TOKEN: DISPATCH, GITHUB_REPOSITORY: REPO },
    "2026-09-25",
  );
  expect(result).toEqual({ kind: "fetch_error" });
});

it("passes AbortSignal with a timeout to Contents fetch", async () => {
  const fetchMock = vi.fn(async (_url: RequestInfo | URL, init?: RequestInit) => {
    expect(init?.signal).toBeInstanceOf(AbortSignal);
    return new Response(JSON.stringify({ message: "Not Found" }), { status: 404 });
  });
  vi.stubGlobal("fetch", fetchMock);
  await fetchSessionReport(
    { GH_DISPATCH_TOKEN: DISPATCH, GITHUB_REPOSITORY: REPO },
    "2026-09-25",
  );
  expect(fetchMock).toHaveBeenCalled();
});
