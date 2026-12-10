/**
 * Dashboard report fetch from GitHub state branch (docs/features/dashboard.md R7).
 */
import { afterEach, expect, it, vi } from "vitest";

import {
  DASHBOARD_REPORT_LOOKBACK_DAYS,
  DASHBOARD_REPORT_MAX_BYTES,
  fetchSessionReport,
  normalizeGithubToken,
  sessionDateForNow,
  shiftEtDate,
} from "../src/dashboard-fetch.ts";
import { reportPathForEtDate } from "../src/deadman.ts";

const DISPATCH = "test-dispatch-token-canary";
const REPO = "hadhwaryu/heman-auto-trade";

function reportDoc(date = "2026-09-25"): Record<string, unknown> {
  return {
    schema_version: 1,
    date,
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
  };
}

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
      const payload = Buffer.from(JSON.stringify(reportDoc()), "utf8").toString("base64");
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

it("prefers DASHBOARD_GITHUB_TOKEN when set", async () => {
  const fetchMock = vi.fn(async (_url: RequestInfo | URL, init?: RequestInit) => {
    const headers = init?.headers as Record<string, string>;
    expect(headers.authorization).toBe("Bearer dedicated-read-token");
    return new Response(JSON.stringify(reportDoc()), {
      status: 200,
      headers: { "content-type": "application/vnd.github.raw+json" },
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  const result = await fetchSessionReport(
    {
      GH_DISPATCH_TOKEN: DISPATCH,
      GITHUB_REPOSITORY: REPO,
      DASHBOARD_GITHUB_TOKEN: "dedicated-read-token",
    },
    "2026-09-25",
  );
  expect(result.kind).toBe("ok");
});

it("returns missing when Contents API is 404 for the lookback window (R4/R7)", async () => {
  const fetchMock = vi.fn(
    async () => new Response(JSON.stringify({ message: "Not Found" }), { status: 404 }),
  );
  vi.stubGlobal("fetch", fetchMock);
  const result = await fetchSessionReport(
    { GH_DISPATCH_TOKEN: DISPATCH, GITHUB_REPOSITORY: REPO },
    "2026-09-25",
  );
  expect(result).toEqual({ kind: "missing", sessionDate: "2026-09-25" });
  expect(fetchMock).toHaveBeenCalledTimes(DASHBOARD_REPORT_LOOKBACK_DAYS);
  expect(shiftEtDate("2026-09-25", 1)).toBe("2026-09-24");
});

it("returns older report when today is missing", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("2026-09-25")) {
        return new Response("{}", { status: 404 });
      }
      return new Response(JSON.stringify(reportDoc("2026-09-24")), {
        status: 200,
        headers: { "content-type": "text/plain" },
      });
    }),
  );
  const result = await fetchSessionReport(
    { GH_DISPATCH_TOKEN: DISPATCH, GITHUB_REPOSITORY: REPO },
    "2026-09-25",
  );
  expect(result.kind).toBe("ok");
  if (result.kind === "ok") {
    expect((result.report as { date: string }).date).toBe("2026-09-24");
  }
});

it("returns auth fetch_error on 401 without looking further back", async () => {
  const fetchMock = vi.fn(async () => new Response("nope", { status: 401 }));
  vi.stubGlobal("fetch", fetchMock);
  const result = await fetchSessionReport(
    { GH_DISPATCH_TOKEN: DISPATCH, GITHUB_REPOSITORY: REPO },
    "2026-09-25",
  );
  expect(result).toEqual({
    kind: "fetch_error",
    reason: "auth",
    detail: "HTTP 401 via dispatch",
  });
  expect(fetchMock).toHaveBeenCalledTimes(1);
});

it("strips Bearer/quotes and falls back from dedicated to dispatch", async () => {
  const fetchMock = vi.fn(async (_url: RequestInfo | URL, init?: RequestInit) => {
    const headers = init?.headers as Record<string, string>;
    if (headers.authorization === "Bearer dedicated-read-token") {
      return new Response("nope", { status: 401 });
    }
    if (headers.authorization === `Bearer ${DISPATCH}`) {
      return new Response(JSON.stringify(reportDoc()), {
        status: 200,
        headers: { "content-type": "application/json" },
      });
    }
    return new Response("unexpected", { status: 500 });
  });
  vi.stubGlobal("fetch", fetchMock);
  const result = await fetchSessionReport(
    {
      GH_DISPATCH_TOKEN: DISPATCH,
      GITHUB_REPOSITORY: REPO,
      DASHBOARD_GITHUB_TOKEN: 'Bearer "dedicated-read-token"',
    },
    "2026-09-25",
  );
  expect(result.kind).toBe("ok");
  expect(fetchMock).toHaveBeenCalledTimes(2);
});

it("reports missing token configuration", async () => {
  const result = await fetchSessionReport(
    { GH_DISPATCH_TOKEN: "   ", GITHUB_REPOSITORY: REPO, DASHBOARD_GITHUB_TOKEN: "''" },
    "2026-09-25",
  );
  expect(result).toEqual({
    kind: "fetch_error",
    reason: "auth",
    detail: "no GitHub token configured",
  });
});

it("treats undefined dispatch token as empty", async () => {
  const result = await fetchSessionReport(
    {
      GH_DISPATCH_TOKEN: undefined as unknown as string,
      GITHUB_REPOSITORY: REPO,
    },
    "2026-09-25",
  );
  expect(result).toEqual({
    kind: "fetch_error",
    reason: "auth",
    detail: "no GitHub token configured",
  });
});

it("normalizes double-quoted tokens and treats identical dedicated/dispatch as one", async () => {
  const fetchMock = vi.fn(async (_url: RequestInfo | URL, init?: RequestInit) => {
    const headers = init?.headers as Record<string, string>;
    expect(headers.authorization).toBe(`Bearer ${DISPATCH}`);
    return new Response(JSON.stringify(reportDoc()), { status: 200 });
  });
  vi.stubGlobal("fetch", fetchMock);
  const result = await fetchSessionReport(
    {
      GH_DISPATCH_TOKEN: DISPATCH,
      GITHUB_REPOSITORY: REPO,
      DASHBOARD_GITHUB_TOKEN: `"${DISPATCH}"`,
    },
    "2026-09-25",
  );
  expect(result.kind).toBe("ok");
  expect(fetchMock).toHaveBeenCalledTimes(1);
});

it("returns auth detail when dedicated fails and dispatch is unset", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response("nope", { status: 401 })));
  const result = await fetchSessionReport(
    {
      GH_DISPATCH_TOKEN: "",
      GITHUB_REPOSITORY: REPO,
      DASHBOARD_GITHUB_TOKEN: "only-dedicated",
    },
    "2026-09-25",
  );
  expect(result).toEqual({
    kind: "fetch_error",
    reason: "auth",
    detail: "HTTP 401 via dedicated",
  });
});

it("returns last auth after lookback when every day is missing for dispatch", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_url: RequestInfo | URL, init?: RequestInit) => {
      const headers = init?.headers as Record<string, string>;
      if (headers.authorization === "Bearer bad") {
        return new Response("nope", { status: 401 });
      }
      return new Response("gone", { status: 404 });
    }),
  );
  const result = await fetchSessionReport(
    {
      GH_DISPATCH_TOKEN: DISPATCH,
      GITHUB_REPOSITORY: REPO,
      DASHBOARD_GITHUB_TOKEN: "bad",
    },
    "2026-09-25",
  );
  expect(result).toEqual({
    kind: "fetch_error",
    reason: "auth",
    detail: "HTTP 401 via dedicated",
  });
});

it("keeps looking back when dedicated auth-fails but day is missing for dispatch", async () => {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const headers = init?.headers as Record<string, string>;
    if (url.includes("2026-09-25") && headers.authorization === "Bearer bad") {
      return new Response("nope", { status: 401 });
    }
    if (url.includes("2026-09-25")) {
      return new Response("gone", { status: 404 });
    }
    if (url.includes("2026-09-24") && headers.authorization === `Bearer ${DISPATCH}`) {
      return new Response(JSON.stringify(reportDoc("2026-09-24")), { status: 200 });
    }
    if (headers.authorization === "Bearer bad") {
      return new Response("nope", { status: 401 });
    }
    return new Response("gone", { status: 404 });
  });
  vi.stubGlobal("fetch", fetchMock);
  const result = await fetchSessionReport(
    {
      GH_DISPATCH_TOKEN: DISPATCH,
      GITHUB_REPOSITORY: REPO,
      DASHBOARD_GITHUB_TOKEN: "bad",
    },
    "2026-09-25",
  );
  expect(result.kind).toBe("ok");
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
  expect(result).toEqual({ kind: "fetch_error", reason: "http", detail: "HTTP 500" });
});

it("falls back to dispatch when dedicated hits HTTP 500", async () => {
  const fetchMock = vi.fn(async (_url: RequestInfo | URL, init?: RequestInit) => {
    const headers = init?.headers as Record<string, string>;
    if (headers.authorization === "Bearer dedicated-read-token") {
      return new Response("boom", { status: 500 });
    }
    return new Response(JSON.stringify(reportDoc()), { status: 200 });
  });
  vi.stubGlobal("fetch", fetchMock);
  const result = await fetchSessionReport(
    {
      GH_DISPATCH_TOKEN: DISPATCH,
      GITHUB_REPOSITORY: REPO,
      DASHBOARD_GITHUB_TOKEN: "dedicated-read-token",
    },
    "2026-09-25",
  );
  expect(result.kind).toBe("ok");
  expect(fetchMock).toHaveBeenCalledTimes(2);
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
  expect(result).toEqual({ kind: "fetch_error", reason: "network" });
});

it("returns fetch_error when decoded report exceeds size cap", async () => {
  const hugeB64 = "A".repeat(Math.ceil((DASHBOARD_REPORT_MAX_BYTES * 4) / 3) + 5);
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      new Response(JSON.stringify({ content: hugeB64, encoding: "base64" }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    ),
  );
  const result = await fetchSessionReport(
    { GH_DISPATCH_TOKEN: DISPATCH, GITHUB_REPOSITORY: REPO },
    "2026-09-25",
  );
  expect(result).toEqual({ kind: "fetch_error", reason: "size" });
});

it("returns fetch_error when post-atob size exceeds cap", async () => {
  const realAtob = globalThis.atob.bind(globalThis);
  vi.stubGlobal("atob", (value: string) => {
    const decoded = realAtob(value);
    if (decoded === "SIZEPROBE") {
      return "x".repeat(DASHBOARD_REPORT_MAX_BYTES + 1);
    }
    return decoded;
  });
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      new Response(
        JSON.stringify({
          content: Buffer.from("SIZEPROBE", "utf8").toString("base64"),
          encoding: "base64",
        }),
        { status: 200, headers: { "content-type": "application/json" } },
      ),
    ),
  );
  const result = await fetchSessionReport(
    { GH_DISPATCH_TOKEN: DISPATCH, GITHUB_REPOSITORY: REPO },
    "2026-09-25",
  );
  expect(result).toEqual({ kind: "fetch_error", reason: "size" });
  vi.stubGlobal("atob", realAtob);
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

it("returns size error when response body is enormous", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response("x".repeat(DASHBOARD_REPORT_MAX_BYTES * 2 + 1), { status: 200 })),
  );
  const result = await fetchSessionReport(
    { GH_DISPATCH_TOKEN: DISPATCH, GITHUB_REPOSITORY: REPO },
    "2026-09-25",
  );
  expect(result).toEqual({ kind: "fetch_error", reason: "size" });
});

it("returns auth fetch_error on 403", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response("nope", { status: 403 })));
  expect(
    await fetchSessionReport({ GH_DISPATCH_TOKEN: DISPATCH, GITHUB_REPOSITORY: REPO }, "2026-09-25"),
  ).toEqual({ kind: "fetch_error", reason: "auth", detail: "HTTP 403 via dispatch" });
});

it.each([
  ["  bEaReR 'read-token'  ", "read-token"],
  ['Bearer " read-token "', "read-token"],
  ["Bearerx token", "Bearerx token"],
  ["Bearer", "Bearer"],
  ['"read-token', '"read-token'],
  ['read-token"', 'read-token"'],
  ["'read-token", "'read-token"],
  ["read-token'", "read-token'"],
  ["'read-token\"", "'read-token\""],
])("normalizes a pasted token only when delimiters match", (input, expected) => {
  expect(normalizeGithubToken(input)).toBe(expected);
});

it.each([
  ["2026-09-25", 0, "2026-09-25"],
  ["2026-01-01", 1, "2025-12-31"],
  ["2024-03-01", 2, "2024-02-28"],
  ["2026-04-01", 7, "2026-03-25"],
])("shifts %s by %i calendar days", (date, days, expected) => {
  expect(shiftEtDate(date, days)).toBe(expected);
});

it("uses Eastern time across the UTC date boundary", () => {
  expect(sessionDateForNow(Date.parse("2026-09-25T02:00:00Z"))).toBe("2026-09-24");
});

it("preserves the Contents request and uses one request for equivalent credentials", async () => {
  const report = reportDoc();
  const fetchMock = vi.fn(
    async () => new Response(JSON.stringify(report), { status: 200 }),
  );
  vi.stubGlobal("fetch", fetchMock);
  const environment = {
    GITHUB_REPOSITORY: REPO,
    GH_DISPATCH_TOKEN: "Bearer read-token",
    DASHBOARD_GITHUB_TOKEN: '"read-token"',
  };
  expect(await fetchSessionReport(environment, "2026-09-25")).toEqual({ kind: "ok", report });
  expect(fetchMock).toHaveBeenCalledExactlyOnceWith(
    `https://api.github.com/repos/${REPO}/contents/reports/2026-09-25.json?ref=state`,
    { headers: { authorization: "Bearer read-token", accept: "application/vnd.github+json" }, signal: expect.any(AbortSignal) },
  );
});

it("tries a duplicate credential only once when GitHub denies the request", async () => {
  const fetchMock = vi.fn(async () => new Response(null, { status: 403 }));
  vi.stubGlobal("fetch", fetchMock);
  expect(await fetchSessionReport({
    GITHUB_REPOSITORY: REPO,
    GH_DISPATCH_TOKEN: "Bearer read-token",
    DASHBOARD_GITHUB_TOKEN: '"read-token"',
  }, "2026-09-25")).toEqual({ kind: "fetch_error", reason: "auth", detail: "HTTP 403 via dedicated" });
  expect(fetchMock).toHaveBeenCalledTimes(1);
});

it("aborts an unresponsive request at its timeout", async () => {
  vi.useFakeTimers();
  try {
    const fetchMock = vi.fn((_input: RequestInfo | URL, options?: RequestInit) =>
      new Promise<Response>((_resolve, reject) => {
        options?.signal?.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")));
      }));
    vi.stubGlobal("fetch", fetchMock);
    const result = fetchSessionReport({ GITHUB_REPOSITORY: REPO, GH_DISPATCH_TOKEN: DISPATCH }, "2026-09-25");
    const signal = fetchMock.mock.calls[0]?.[1]?.signal;
    expect(signal).toBeInstanceOf(AbortSignal);
    await vi.advanceTimersByTimeAsync(7_999);
    expect(signal?.aborted).toBe(false);
    await vi.advanceTimersByTimeAsync(1);
    expect(signal?.aborted).toBe(true);
    expect(await result).toEqual({ kind: "fetch_error", reason: "network" });
  } finally {
    vi.useRealTimers();
  }
});

it.each([201, 204, 429, 503])("preserves HTTP %i as an unexpected response", async (status) => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status })));
  expect(await fetchSessionReport({
    GITHUB_REPOSITORY: REPO,
    GH_DISPATCH_TOKEN: DISPATCH,
  }, "2026-09-25")).toEqual({ kind: "fetch_error", reason: "http", detail: `HTTP ${status}` });
});

const invalidContentsPayloads = [null, [], 9, false, { content: 42 }].map((body) => ({ body }));

it.each(invalidContentsPayloads)("rejects invalid Contents payload $body", async ({ body }) => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body))));
  expect(await fetchSessionReport({
    GITHUB_REPOSITORY: REPO,
    GH_DISPATCH_TOKEN: DISPATCH,
  }, "2026-09-25")).toEqual({ kind: "fetch_error", reason: "parse" });
});

it("accepts wrapped base64 with no encoding field", async () => {
  const report = reportDoc();
  const encoded = Buffer.from(JSON.stringify(report)).toString("base64");
  const body = { content: encoded.match(/.{1,25}/g)!.join("\n") };
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body))));
  expect(await fetchSessionReport({
    GITHUB_REPOSITORY: REPO,
    GH_DISPATCH_TOKEN: DISPATCH,
  }, "2026-09-25")).toEqual({ kind: "ok", report });
});

it("treats a typed report with a content field as raw JSON", async () => {
  const report = { ...reportDoc(), content: "annotation" };
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(report))));
  expect(await fetchSessionReport({
    GITHUB_REPOSITORY: REPO,
    GH_DISPATCH_TOKEN: DISPATCH,
  }, "2026-09-25")).toEqual({ kind: "ok", report });
});

it("allows a decoded JSON envelope at the byte limit", async () => {
  const report = { note: "x".repeat(DASHBOARD_REPORT_MAX_BYTES - '{"note":""}'.length) };
  const content = Buffer.from(JSON.stringify(report)).toString("base64");
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ content, encoding: "base64" }))));
  expect(await fetchSessionReport({
    GITHUB_REPOSITORY: REPO,
    GH_DISPATCH_TOKEN: DISPATCH,
  }, "2026-09-25")).toEqual({ kind: "ok", report });
});
