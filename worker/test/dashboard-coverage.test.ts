/**
 * Close Worker coverage gaps for dashboard modules (CI floor 100%).
 */
import { afterEach, expect, it, vi } from "vitest";

import {
  bearerMatches,
  escapeHtml,
  handleDashboardRequest,
} from "../src/dashboard.ts";
import {
  DASHBOARD_REPORT_MAX_BYTES,
  fetchSessionReport,
  sessionDateForNow,
} from "../src/dashboard-fetch.ts";
import { renderDashboardHtml, renderDashboardJson } from "../src/dashboard-render.ts";
import { buildDashboardView } from "../src/dashboard-view.ts";
import worker from "../src/index.ts";

const DASHBOARD_SECRET = "coverage-dashboard-secret";
const DISPATCH = "coverage-dispatch-token";
const REPO = "hadhwaryu/heman-auto-trade";

type Env = {
  TELEGRAM_WEBHOOK_SECRET: string;
  TELEGRAM_CHAT_ID: string;
  APPROVAL_HMAC_SECRET: string;
  GH_DISPATCH_TOKEN: string;
  GITHUB_REPOSITORY: string;
  TELEGRAM_BOT_TOKEN: string;
  DASHBOARD_ACCESS_SECRET: string;
};

const handler = worker as {
  fetch: (request: Request, env: Env) => Promise<Response>;
};

function env(): Env {
  return {
    TELEGRAM_WEBHOOK_SECRET: "wh",
    TELEGRAM_CHAT_ID: "-1",
    APPROVAL_HMAC_SECRET: "hmac",
    GH_DISPATCH_TOKEN: DISPATCH,
    GITHUB_REPOSITORY: REPO,
    TELEGRAM_BOT_TOKEN: "bot",
    DASHBOARD_ACCESS_SECRET: DASHBOARD_SECRET,
  };
}

function validReport(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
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
    ...overrides,
  };
}

function contentsResponse(payload: unknown, encoding = "base64"): Response {
  const raw = typeof payload === "string" ? payload : JSON.stringify(payload);
  const content = Buffer.from(raw, "utf8").toString("base64");
  return new Response(JSON.stringify({ content, encoding }), {
    status: 200,
    headers: { "content-type": "application/json" },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("bearerMatches covers null, prefix, length, and match paths", () => {
  expect(bearerMatches(null, "abc")).toBe(false);
  expect(bearerMatches("Bearer abc", "")).toBe(false);
  expect(bearerMatches("Token abc", "abc")).toBe(false);
  expect(bearerMatches("Bearer ab", "abc")).toBe(false);
  expect(bearerMatches("Bearer abc", "abc")).toBe(true);
  expect(bearerMatches("Bearer abd", "abc")).toBe(false);
});

it("escapeHtml escapes quotes and ampersands", () => {
  expect(escapeHtml(`&<>"'`)).toBe("&amp;&lt;&gt;&quot;&#39;");
});

it("sessionDateForNow returns an ISO-like ET date", () => {
  expect(sessionDateForNow(Date.parse("2026-09-25T20:00:00Z"))).toMatch(/^\d{4}-\d{2}-\d{2}$/);
});

it("buildDashboardView covers fetch_error, null uptrend, plurals, and bad rows", () => {
  expect(buildDashboardView({ kind: "fetch_error" }).state).toBe("error");

  const nullUptrend = buildDashboardView({
    kind: "ok",
    report: validReport({ uptrend_ratio: null }),
  });
  expect(nullUptrend.state).toBe("ready");
  if (nullUptrend.state === "ready") {
    expect(nullUptrend.uptrendRatio).toBe("—");
    expect(nullUptrend.statusLine).toMatch(/0 tickets/);
    expect(nullUptrend.statusLine).toMatch(/0 actions/);
  }

  const two = buildDashboardView({
    kind: "ok",
    report: validReport({
      tickets: [
        {
          ticker: "AAA",
          strategy: "BRK",
          pivot: "1",
          tier: "FOCUS",
          checklist: [],
          confidence: { total: "1" },
          levels: {
            buy_stop: "1",
            limit: "2",
            stop_loss: "0.5",
            t1: "3",
            t2: "4",
            reward_to_risk: "2",
          },
          catalyst: "x",
          headlines: [],
          finnhub: { actual: "1", estimate: "1", growth: null },
        },
        {
          ticker: "BBB",
          strategy: "EP",
          pivot: "1",
          tier: "FOCUS",
          checklist: [],
          confidence: { total: "2" },
          levels: {
            buy_stop: "1",
            limit: "2",
            stop_loss: "0.5",
            t1: "3",
            t2: "4",
            reward_to_risk: "2",
          },
          catalyst: "x",
          headlines: [{ text: "ok", url: "https://example.com" }],
          finnhub: { actual: "1", estimate: "1", growth: null },
        },
      ],
      actions: [
        { ticker: "AAA", rule: "trail", approval: "none", level: "1" },
        { ticker: "BBB", rule: "stop", approval: "none", level: "2" },
      ],
    }),
  });
  expect(two.state).toBe("ready");
  if (two.state === "ready") {
    expect(two.statusLine).toMatch(/2 tickets/);
    expect(two.statusLine).toMatch(/2 actions/);
    expect(two.tickets[0]?.headline).toBe("");
    expect(two.tickets[1]?.headline).toBe("ok");
  }

  expect(buildDashboardView({ kind: "ok", report: null }).state).toBe("error");
  expect(buildDashboardView({ kind: "ok", report: validReport({ schema_version: 2 }) }).state).toBe(
    "error",
  );
  expect(
    buildDashboardView({
      kind: "ok",
      report: validReport({ tickets: ["bad"] }),
    }).state,
  ).toBe("error");
  expect(
    buildDashboardView({
      kind: "ok",
      report: validReport({
        tickets: [
          {
            ticker: "AAA",
            strategy: "BRK",
            confidence: { total: "1" },
            levels: {
              buy_stop: "1",
              limit: "2",
              stop_loss: "0.5",
              t1: "3",
              t2: "4",
              reward_to_risk: "2",
            },
            headlines: [{ nope: true }],
          },
        ],
      }),
    }).state,
  ).toBe("ready");
  expect(
    buildDashboardView({
      kind: "ok",
      report: validReport({
        tickets: [
          {
            ticker: "AAA",
            strategy: "BRK",
            confidence: { total: "1" },
            levels: {
              buy_stop: "1",
              limit: "2",
              stop_loss: "0.5",
              t1: "3",
              t2: "4",
              reward_to_risk: "2",
            },
            headlines: ["not-a-record"],
          },
        ],
      }),
    }).state,
  ).toBe("ready");
  expect(
    buildDashboardView({
      kind: "ok",
      report: validReport({
        tickets: [{ ticker: "AAA", strategy: "BRK", confidence: { total: "1" }, levels: "nope" }],
      }),
    }).state,
  ).toBe("error");
  expect(
    buildDashboardView({
      kind: "ok",
      report: validReport({ positions: [{ ticker: "X", qty: 1, stop: 1 }] }),
    }).state,
  ).toBe("error");
  expect(
    buildDashboardView({
      kind: "ok",
      report: validReport({ positions: [{ ticker: 1, qty: 1, stop: "90" }] }),
    }).state,
  ).toBe("error");
  expect(
    buildDashboardView({
      kind: "ok",
      report: validReport({ positions: [{ ticker: "X", qty: "1", stop: "90" }] }),
    }).state,
  ).toBe("error");
  expect(
    buildDashboardView({
      kind: "ok",
      report: validReport({ actions: [{ ticker: "X", rule: "r", approval: "a", level: 1 }] }),
    }).state,
  ).toBe("error");
  expect(
    buildDashboardView({
      kind: "ok",
      report: validReport({ actions: [{ ticker: 1, rule: "r", approval: "a", level: "1" }] }),
    }).state,
  ).toBe("error");
  expect(
    buildDashboardView({
      kind: "ok",
      report: validReport({ actions: ["nope"] }),
    }).state,
  ).toBe("error");
  expect(
    buildDashboardView({
      kind: "ok",
      report: validReport({ positions: ["nope"] }),
    }).state,
  ).toBe("error");
  expect(
    buildDashboardView({
      kind: "ok",
      report: validReport({
        tickets: [
          {
            ticker: 1,
            strategy: "BRK",
            confidence: { total: "1" },
            levels: {
              buy_stop: "1",
              limit: "2",
              stop_loss: "0.5",
              t1: "3",
              t2: "4",
              reward_to_risk: "2",
            },
          },
        ],
      }),
    }).state,
  ).toBe("error");
  expect(
    buildDashboardView({
      kind: "ok",
      report: validReport({ level: 1 }),
    }).state,
  ).toBe("error");
  expect(
    buildDashboardView({
      kind: "ok",
      report: validReport({ date: 20260925 }),
    }).state,
  ).toBe("error");
  expect(
    buildDashboardView({
      kind: "ok",
      report: validReport({ index_trend: 1 }),
    }).state,
  ).toBe("error");
  expect(
    buildDashboardView({
      kind: "ok",
      report: validReport({ tickets: "nope" }),
    }).state,
  ).toBe("error");
  expect(
    buildDashboardView({
      kind: "ok",
      report: validReport({
        tickets: [
          {
            ticker: "AAA",
            strategy: 1,
            confidence: { total: "1" },
            levels: {
              buy_stop: "1",
              limit: "2",
              stop_loss: "0.5",
              t1: "3",
              t2: "4",
              reward_to_risk: "2",
            },
          },
        ],
      }),
    }).state,
  ).toBe("error");
});

it("renderDashboardHtml covers empty tables, headline branches, and JSON", () => {
  const emptyReady = buildDashboardView({ kind: "ok", report: validReport() });
  expect(emptyReady.state).toBe("ready");
  if (emptyReady.state !== "ready") {
    return;
  }
  expect(renderDashboardHtml(emptyReady)).toMatch(/None/);
  expect(renderDashboardJson(emptyReady)).toContain('"state":"ready"');

  const withHeadline = renderDashboardHtml({
    state: "ready",
    date: "2026-09-25",
    breadth50: "31",
    level: "HALF",
    uptrendRatio: "13",
    indexTrend: "UP",
    openRisk: "1",
    riskBudget: "4",
    statusLine: "Act now: 1 ticket · 0 actions",
    tickets: [
      {
        ticker: "QBRK",
        strategy: "BRK",
        confidence: "72",
        buyStop: "101",
        limit: "102",
        stopLoss: "95",
        t1: "110",
        t2: "120",
        rewardToRisk: "2.1",
        pivot: "100",
        catalyst: "gap",
        headline: "gap up",
        headlines: [{ text: "gap up", url: "" }],
        checklist: [],
        chartUrl: "https://www.tradingview.com/chart/?symbol=QBRK",
      },
      {
        ticker: "QQQ",
        strategy: "EP",
        confidence: "50",
        buyStop: "1",
        limit: "1.1",
        stopLoss: "0.5",
        t1: "2",
        t2: "3",
        rewardToRisk: "1",
        pivot: "1",
        catalyst: "",
        headline: "",
        headlines: [],
        checklist: [],
        chartUrl: "https://www.tradingview.com/chart/?symbol=QQQ",
      },
    ],
    positions: [
      {
        ticker: "HOLD",
        qty: 1,
        stop: "90",
        chartUrl: "https://www.tradingview.com/chart/?symbol=HOLD",
      },
    ],
    actions: [{ ticker: "HOLD", rule: "trail", approval: "none", level: "91" }],
  });
  expect(withHeadline).toContain("gap up");
  expect(withHeadline).toContain("HOLD");
  expect(withHeadline).toContain("<details");

  const linked = renderDashboardHtml({
    state: "ready",
    date: "2026-09-25",
    breadth50: "31",
    level: "HALF",
    uptrendRatio: "13",
    indexTrend: "UP",
    openRisk: "1",
    riskBudget: "4",
    statusLine: "Act now: 1 ticket · 0 actions",
    tickets: [
      {
        ticker: "AAA",
        strategy: "BRK",
        confidence: "1",
        buyStop: "1",
        limit: "1",
        stopLoss: "0.5",
        t1: "2",
        t2: "3",
        rewardToRisk: "1",
        pivot: "1",
        catalyst: "x",
        headline: "with link",
        headlines: [{ text: "with link", url: "https://example.com/n" }],
        checklist: ["✓ a"],
        chartUrl: "https://www.tradingview.com/chart/?symbol=AAA",
      },
    ],
    positions: [],
    actions: [],
  });
  expect(linked).toContain("https://example.com/n");
  expect(linked).not.toContain("No headlines");

  const dashes = renderDashboardHtml({
    state: "ready",
    date: "2026-09-25",
    breadth50: "31",
    level: "HALF",
    uptrendRatio: "13",
    indexTrend: "UP",
    openRisk: "1",
    riskBudget: "4",
    statusLine: "Act now: 1 ticket · 0 actions",
    tickets: [
      {
        ticker: "ZZZ",
        strategy: "EP",
        confidence: "1",
        buyStop: "1",
        limit: "",
        stopLoss: "0.5",
        t1: "2",
        t2: "3",
        rewardToRisk: "1",
        pivot: "",
        catalyst: "",
        headline: "",
        headlines: [{ text: "plain", url: "" }],
        checklist: [],
        chartUrl: "https://www.tradingview.com/chart/?symbol=ZZZ",
      },
    ],
    positions: [],
    actions: [],
  });
  expect(dashes).toContain("—");
  expect(dashes).toContain("plain");
});

it("fetchSessionReport covers malformed bodies, encoding, json errors, and size paths", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response("not-json", { status: 200 })),
  );
  expect(await fetchSessionReport({ GH_DISPATCH_TOKEN: DISPATCH, GITHUB_REPOSITORY: REPO }, "2026-09-25")).toMatchObject(
    { kind: "fetch_error" },
  );

  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify(null), { status: 200, headers: { "content-type": "application/json" } })),
  );
  expect(await fetchSessionReport({ GH_DISPATCH_TOKEN: DISPATCH, GITHUB_REPOSITORY: REPO }, "2026-09-25")).toMatchObject(
    { kind: "fetch_error" },
  );

  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      new Response(JSON.stringify({ content: 1, encoding: "base64" }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    ),
  );
  expect(await fetchSessionReport({ GH_DISPATCH_TOKEN: DISPATCH, GITHUB_REPOSITORY: REPO }, "2026-09-25")).toMatchObject(
    { kind: "fetch_error" },
  );

  vi.stubGlobal(
    "fetch",
    vi.fn(async () => contentsResponse(validReport(), "utf-8")),
  );
  expect(await fetchSessionReport({ GH_DISPATCH_TOKEN: DISPATCH, GITHUB_REPOSITORY: REPO }, "2026-09-25")).toMatchObject(
    { kind: "fetch_error" },
  );

  const hugeB64 = "A".repeat(Math.ceil((DASHBOARD_REPORT_MAX_BYTES * 4) / 3) + 5);
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      new Response(JSON.stringify({ content: hugeB64, encoding: "base64" }), { status: 200 }),
    ),
  );
  expect(await fetchSessionReport({ GH_DISPATCH_TOKEN: DISPATCH, GITHUB_REPOSITORY: REPO }, "2026-09-25")).toMatchObject(
    { kind: "fetch_error" },
  );

  // Force post-atob size rejection while keeping base64 under the pre-check.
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
        { status: 200 },
      ),
    ),
  );
  expect(await fetchSessionReport({ GH_DISPATCH_TOKEN: DISPATCH, GITHUB_REPOSITORY: REPO }, "2026-09-25")).toMatchObject(
    { kind: "fetch_error" },
  );
  vi.stubGlobal("atob", realAtob);

  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      new Response(JSON.stringify({ content: Buffer.from("{", "utf8").toString("base64"), encoding: "base64" }), {
        status: 200,
      }),
    ),
  );
  expect(await fetchSessionReport({ GH_DISPATCH_TOKEN: DISPATCH, GITHUB_REPOSITORY: REPO }, "2026-09-25")).toMatchObject(
    { kind: "fetch_error" },
  );

  // encoding field omitted → defaults to base64
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      new Response(
        JSON.stringify({ content: Buffer.from(JSON.stringify(validReport()), "utf8").toString("base64") }),
        { status: 200 },
      ),
    ),
  );
  const ok = await fetchSessionReport({ GH_DISPATCH_TOKEN: DISPATCH, GITHUB_REPOSITORY: REPO }, "2026-09-25");
  expect(ok.kind).toBe("ok");
});

it("handleDashboardRequest serves /api/report JSON when authorized", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify({ message: "Not Found" }), { status: 404 })),
  );
  const response = await handleDashboardRequest(
    new Request("https://worker.example/api/report", {
      headers: { Authorization: `Bearer ${DASHBOARD_SECRET}` },
    }),
    {
      DASHBOARD_ACCESS_SECRET: DASHBOARD_SECRET,
      GH_DISPATCH_TOKEN: DISPATCH,
      GITHUB_REPOSITORY: REPO,
    },
    "/api/report",
  );
  expect(response.status).toBe(200);
  expect(response.headers.get("content-type")).toMatch(/application\/json/);
  const body = await response.json();
  expect(body).toMatchObject({ state: "empty" });
});

it("handleDashboardRequest treats missing secret binding as misconfigured", async () => {
  const response = await handleDashboardRequest(
    new Request("https://worker.example/dashboard"),
    {
      GH_DISPATCH_TOKEN: DISPATCH,
      GITHUB_REPOSITORY: REPO,
    },
    "/dashboard",
  );
  expect(response.status).toBe(503);
});

it("covers login edge paths and GET /dashboard/login redirect", async () => {
  const { handleDashboardLogin, readCookie, cookieMatches, sessionToken } = await import(
    "../src/dashboard.ts"
  );
  expect(readCookie(null, "heman_desk")).toBeNull();
  expect(readCookie("", "heman_desk")).toBeNull();
  expect(readCookie("a=1; heman_desk=abc", "heman_desk")).toBe("abc");
  expect(readCookie("=bad; x=y", "x")).toBe("y");
  expect(readCookie("other=1", "heman_desk")).toBeNull();
  expect(await cookieMatches(null, DASHBOARD_SECRET)).toBe(false);
  expect(await cookieMatches("heman_desk=nope", DASHBOARD_SECRET)).toBe(false);
  expect(await cookieMatches(`heman_desk=${await sessionToken(DASHBOARD_SECRET)}`, "")).toBe(false);
  const token = await sessionToken(DASHBOARD_SECRET);
  expect(await cookieMatches(`heman_desk=${token}`, DASHBOARD_SECRET)).toBe(true);

  const throwingReq = new Request("https://worker.example/dashboard/login", {
    method: "POST",
    headers: { "content-type": "application/x-www-form-urlencoded" },
    body: "password=x",
  });
  throwingReq.formData = async () => {
    throw new Error("bad form");
  };
  const badForm = await handleDashboardLogin(throwingReq, {
    DASHBOARD_ACCESS_SECRET: DASHBOARD_SECRET,
    GH_DISPATCH_TOKEN: DISPATCH,
    GITHUB_REPOSITORY: REPO,
  });
  expect(badForm.status).toBe(400);

  const fileForm = new FormData();
  fileForm.append("password", new Blob(["x"]), "x.txt");
  const nonString = await handleDashboardLogin(
    new Request("https://worker.example/dashboard/login", {
      method: "POST",
      body: fileForm,
    }),
    {
      DASHBOARD_ACCESS_SECRET: DASHBOARD_SECRET,
      GH_DISPATCH_TOKEN: DISPATCH,
      GITHUB_REPOSITORY: REPO,
    },
  );
  expect(nonString.status).toBe(401);

  const missingSecret = await handleDashboardLogin(
    new Request("https://worker.example/dashboard/login", {
      method: "POST",
      headers: { "content-type": "application/x-www-form-urlencoded" },
      body: "password=x",
    }),
    { GH_DISPATCH_TOKEN: DISPATCH, GITHUB_REPOSITORY: REPO },
  );
  expect(missingSecret.status).toBe(503);

  const redirect = await handler.fetch(
    new Request("https://worker.example/dashboard/login", { method: "GET" }),
    env(),
  );
  expect(redirect.status).toBe(303);
  expect(redirect.headers.get("Location")).toBe("/dashboard");

  const loginPut = await handler.fetch(
    new Request("https://worker.example/dashboard/login", { method: "PUT" }),
    env(),
  );
  expect(loginPut.status).toBe(405);
  expect(loginPut.headers.get("Allow")).toBe("POST");

  // Hit chatAllowed when TELEGRAM_TEST_CHAT_ID is undefined (not just "").
  const noTestChat = { ...env() } as Env & { TELEGRAM_TEST_CHAT_ID?: string };
  delete noTestChat.TELEGRAM_TEST_CHAT_ID;
  const denied = await handler.fetch(
    new Request("https://worker.example/", {
      method: "POST",
      headers: {
        "content-type": "application/json",
        "X-Telegram-Bot-Api-Secret-Token": "wh",
      },
      body: JSON.stringify({
        message: { text: "/halt", chat: { id: -999 } },
      }),
    }),
    noTestChat,
  );
  expect(denied.status).toBe(403);
});

it("worker GET /api/report is authorized end-to-end", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => contentsResponse(validReport())),
  );
  const response = await handler.fetch(
    new Request("https://worker.example/api/report", {
      headers: { Authorization: `Bearer ${DASHBOARD_SECRET}` },
    }),
    env(),
  );
  expect(response.status).toBe(200);
  const body = (await response.json()) as { state: string; tickets: unknown[] };
  expect(body.state).toBe("ready");
  expect(body.tickets).toEqual([]);
});

it("maps all report fields and preserves optional values for the dashboard", () => {
  const report = validReport({
    tickets: [{
      ticker: "ABC/A",
      strategy: "BRK",
      confidence: { total: "72" },
      levels: { buy_stop: "11", limit: "12", stop_loss: "9", t1: "14", t2: "17", reward_to_risk: "2.5" },
      pivot: "10",
      catalyst: "Earnings",
      headlines: [{ text: "First", url: "https://example.com/first" }, { text: "Second", url: null }],
      checklist: [{ name: "Volume", ok: true }, { name: "Breadth", ok: 1 }],
    }],
    positions: [{ ticker: "DEF", qty: 3, stop: "19" }],
    actions: [{ ticker: "DEF", rule: "trail", approval: "none", level: "20" }],
  });
  expect(buildDashboardView({ kind: "ok", report })).toEqual({
    state: "ready", date: "2026-09-25", breadth50: "31", level: "HALF",
    uptrendRatio: "13", indexTrend: "UP", openRisk: "1", riskBudget: "4",
    statusLine: "Act now: 1 ticket · 1 action",
    tickets: [{
      ticker: "ABC/A", strategy: "BRK", confidence: "72", buyStop: "11", limit: "12",
      stopLoss: "9", t1: "14", t2: "17", rewardToRisk: "2.5", pivot: "10",
      catalyst: "Earnings", headline: "First",
      headlines: [{ text: "First", url: "https://example.com/first" }, { text: "Second", url: "" }],
      checklist: ["✓ Volume", "✗ Breadth"],
      chartUrl: "https://www.tradingview.com/chart/?symbol=ABC%2FA",
    }],
    positions: [{ ticker: "DEF", qty: 3, stop: "19", chartUrl: "https://www.tradingview.com/chart/?symbol=DEF" }],
    actions: [{ ticker: "DEF", rule: "trail", approval: "none", level: "20" }],
  });
});

it.each([
  ["date", false], ["breadth50", 31], ["level", 0], ["uptrend_ratio", 13],
  ["index_trend", {}], ["open_risk", 1], ["risk_budget", 4],
  ["tickets", {}], ["positions", {}], ["actions", {}], ["schema_version", "1"],
])("rejects a report with invalid %s", (field, value) => {
  expect(buildDashboardView({ kind: "ok", report: validReport({ [field]: value }) })).toEqual({
    state: "error",
    message: "Report on the state branch failed validation (schema or fields).",
  });
});

it.each([
  [undefined, "Report unavailable"],
  ["network", "Could not reach GitHub for tonight’s report. Try again in a minute."],
  ["http", "GitHub returned an unexpected status for the report. (HTTP 503)"],
  ["parse", "Report file on the state branch is not valid JSON."],
  ["size", "Report file is too large to display."],
] as const)("explains a %s report failure without including arbitrary detail", (reason, message) => {
  expect(buildDashboardView({ kind: "fetch_error", reason, detail: "HTTP 503" })).toEqual({
    state: "error", message,
  });
});

const completeTicket = {
  ticker: "ABC",
  strategy: "BRK",
  confidence: { total: "72" },
  levels: { buy_stop: "11", stop_loss: "9", t1: "14", t2: "17", reward_to_risk: "2.5" },
};

it.each([
  null,
  { ...completeTicket, levels: null },
  { ...completeTicket, confidence: null },
  { ...completeTicket, confidence: { total: 72 } },
  ...["buy_stop", "stop_loss", "t1", "t2", "reward_to_risk"].map((field) => ({
    ...completeTicket,
    levels: { ...completeTicket.levels, [field]: 1 },
  })),
])("rejects malformed ticket %j instead of showing incomplete levels", (ticket) => {
  expect(buildDashboardView({ kind: "ok", report: validReport({ tickets: [ticket] }) }).state).toBe("error");
});

it("ignores malformed optional headline and checklist entries", () => {
  const view = buildDashboardView({
    kind: "ok",
    report: validReport({
      tickets: [{
        ...completeTicket,
        headlines: [null, { text: 42 }, { text: "Valid headline" }],
        checklist: [null, { name: 42 }, { name: "Volume", ok: true }],
      }],
    }),
  });
  expect(view).toMatchObject({
    state: "ready",
    tickets: [{
      headline: "Valid headline",
      headlines: [{ text: "Valid headline", url: "" }],
      checklist: ["✓ Volume"],
    }],
  });
});

it.each([
  { positions: [null] }, { actions: [null] },
  { actions: [{ ticker: "ABC", rule: 1, approval: "none", level: "20" }] },
  { actions: [{ ticker: "ABC", rule: "trail", approval: 1, level: "20" }] },
])("rejects malformed position and action rows", (overrides) => {
  expect(buildDashboardView({ kind: "ok", report: validReport(overrides) }).state).toBe("error");
});
