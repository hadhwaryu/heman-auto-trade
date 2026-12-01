/**
 * Dashboard auth + web hardening (docs/features/dashboard.md R6, R8, R9).
 *
 * Routes under test (once implemented):
 *   GET /dashboard  — HTML night desk
 *   GET /api/report — JSON view of the same report
 *
 * Auth: Authorization: Bearer <DASHBOARD_ACCESS_SECRET>
 * Telegram webhook secret must NOT unlock these routes.
 */
import { afterEach, expect, it, vi } from "vitest";

import worker from "../src/index.ts";

const WEBHOOK_SECRET = "test-webhook-secret";
const DASHBOARD_SECRET = "test-dashboard-access-secret";
const HMAC_SECRET = "test-hmac-secret-value";
const BOT_TOKEN = "123456:test-bot-token-canary";
const DISPATCH = "test-dispatch-token-canary";
const DASHBOARD_GH = "test-dashboard-github-token-canary";
const BROKER_KEY = "broker-key-canary";
const BROKER_SECRET = "broker-secret-canary";

type Env = {
  TELEGRAM_WEBHOOK_SECRET: string;
  TELEGRAM_CHAT_ID: string;
  APPROVAL_HMAC_SECRET: string;
  GH_DISPATCH_TOKEN: string;
  GITHUB_REPOSITORY: string;
  TELEGRAM_BOT_TOKEN: string;
  ALPACA_API_KEY_ID: string;
  ALPACA_API_SECRET_KEY: string;
  DASHBOARD_ACCESS_SECRET: string;
  DASHBOARD_GITHUB_TOKEN?: string;
};

const handler = worker as {
  fetch: (request: Request, env: Env, ctx?: ExecutionContext) => Promise<Response>;
};

function env(overrides: Partial<Env> = {}): Env {
  return {
    TELEGRAM_WEBHOOK_SECRET: WEBHOOK_SECRET,
    TELEGRAM_CHAT_ID: "-100555",
    APPROVAL_HMAC_SECRET: HMAC_SECRET,
    GH_DISPATCH_TOKEN: DISPATCH,
    GITHUB_REPOSITORY: "hadhwaryu/heman-auto-trade",
    TELEGRAM_BOT_TOKEN: BOT_TOKEN,
    ALPACA_API_KEY_ID: BROKER_KEY,
    ALPACA_API_SECRET_KEY: BROKER_SECRET,
    DASHBOARD_ACCESS_SECRET: DASHBOARD_SECRET,
    ...overrides,
  };
}

function dashboardRequest(
  path: string,
  headers: Record<string, string> = {},
): Request {
  return new Request(`https://worker.example${path}`, {
    method: "GET",
    headers,
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("shows login form on GET /dashboard without Authorization (browser path)", async () => {
  const response = await handler.fetch(dashboardRequest("/dashboard"), env());
  expect(response.status).toBe(200);
  const body = await response.text();
  expect(body).toMatch(/Access secret/i);
  expect(body).toMatch(/<form/i);
  expect(body).not.toMatch(/QBRK|open_risk|breadth50/i);
});

it("rejects GET /api/report with wrong Bearer token (R6)", async () => {
  const response = await handler.fetch(
    dashboardRequest("/api/report", {
      Authorization: "Bearer wrong-token",
    }),
    env(),
  );
  expect(response.status).toBeGreaterThanOrEqual(401);
  expect(response.status).toBeLessThan(500);
  const body = await response.text();
  expect(body).not.toMatch(/breadth|tickets|schema_version/i);
});

it("does not treat Telegram webhook secret as dashboard auth (R6)", async () => {
  const response = await handler.fetch(
    dashboardRequest("/dashboard", {
      "X-Telegram-Bot-Api-Secret-Token": WEBHOOK_SECRET,
    }),
    env(),
  );
  const body = await response.text();
  expect(body).toMatch(/Access secret/i);
  expect(body).not.toMatch(/QBRK|Act now/i);
});

it("never echoes env secrets in dashboard responses (R8)", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      new Response(JSON.stringify({ message: "Not Found" }), { status: 404 }),
    ),
  );
  const response = await handler.fetch(
    dashboardRequest("/dashboard", {
      Authorization: `Bearer ${DASHBOARD_SECRET}`,
    }),
    env(),
  );
  const body = await response.text();
  for (const secret of [
    DASHBOARD_SECRET,
    HMAC_SECRET,
    BOT_TOKEN,
    DISPATCH,
    BROKER_KEY,
    BROKER_SECRET,
    WEBHOOK_SECRET,
  ]) {
    expect(body).not.toContain(secret);
  }
});

it("never echoes GitHub tokens on Contents auth failure (R8)", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response("nope", { status: 401 })));
  const response = await handler.fetch(
    dashboardRequest("/dashboard", {
      Authorization: `Bearer ${DASHBOARD_SECRET}`,
    }),
    env({ DASHBOARD_GITHUB_TOKEN: DASHBOARD_GH }),
  );
  expect(response.status).toBe(200);
  const body = await response.text();
  expect(body).toMatch(/HTTP 401/i);
  expect(body).not.toContain(DASHBOARD_GH);
  expect(body).not.toContain(DISPATCH);
  expect(body).not.toContain(DASHBOARD_SECRET);
});

it("sends CSP and does not allow wide-open CORS on /dashboard (R9)", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      new Response(JSON.stringify({ message: "Not Found" }), { status: 404 }),
    ),
  );
  const response = await handler.fetch(
    dashboardRequest("/dashboard", {
      Authorization: `Bearer ${DASHBOARD_SECRET}`,
    }),
    env(),
  );
  expect(response.status).toBeLessThan(500);
  const csp = response.headers.get("Content-Security-Policy");
  expect(csp).toBeTruthy();
  expect(csp).toMatch(/default-src/i);
  expect(csp).not.toMatch(/script-src[^;]*\*/i);
  const acao = response.headers.get("Access-Control-Allow-Origin");
  expect(acao === null || acao !== "*").toBe(true);
});

it("fails closed when DASHBOARD_ACCESS_SECRET is missing", async () => {
  const response = await handler.fetch(
    dashboardRequest("/dashboard", {
      Authorization: "Bearer anything",
    }),
    env({ DASHBOARD_ACCESS_SECRET: "" }),
  );
  expect(response.status).toBeGreaterThanOrEqual(401);
  const body = await response.text();
  expect(body).not.toMatch(/breadth|tickets/i);
});

it("rejects POST on /dashboard without falling through to webhook", async () => {
  const response = await handler.fetch(
    new Request("https://worker.example/dashboard", {
      method: "POST",
      headers: {
        Authorization: `Bearer ${DASHBOARD_SECRET}`,
        "X-Telegram-Bot-Api-Secret-Token": WEBHOOK_SECRET,
      },
      body: "{}",
    }),
    env(),
  );
  expect(response.status).toBe(405);
  const body = await response.text();
  expect(body).not.toMatch(/breadth|tickets/i);
  expect(response.headers.get("Content-Security-Policy")).toBeTruthy();
});

it("accepts login form POST and sets session cookie for browser", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify({ message: "Not Found" }), { status: 404 })),
  );
  const login = await handler.fetch(
    new Request("https://worker.example/dashboard/login", {
      method: "POST",
      headers: { "content-type": "application/x-www-form-urlencoded" },
      body: `password=${encodeURIComponent(DASHBOARD_SECRET)}`,
    }),
    env(),
  );
  expect(login.status).toBe(303);
  expect(login.headers.get("Location")).toBe("/dashboard");
  const setCookie = login.headers.get("Set-Cookie") ?? "";
  expect(setCookie).toMatch(/heman_desk=/);
  expect(setCookie).toMatch(/HttpOnly/i);
  expect(setCookie).toMatch(/Secure/i);
  expect(setCookie).not.toContain(DASHBOARD_SECRET);

  const cookie = setCookie.split(";")[0] ?? "";
  const desk = await handler.fetch(
    dashboardRequest("/dashboard", { Cookie: cookie }),
    env(),
  );
  expect(desk.status).toBe(200);
  const body = await desk.text();
  expect(body).toMatch(/Night desk/i);
  expect(body).toMatch(/No scan tonight/i);
  expect(body).not.toContain(DASHBOARD_SECRET);
});

it("rejects wrong password on login form", async () => {
  const response = await handler.fetch(
    new Request("https://worker.example/dashboard/login", {
      method: "POST",
      headers: { "content-type": "application/x-www-form-urlencoded" },
      body: "password=wrong",
    }),
    env(),
  );
  expect(response.status).toBe(401);
  const body = await response.text();
  expect(body).toMatch(/Wrong secret/i);
  expect(response.headers.get("Set-Cookie")).toBeNull();
});
