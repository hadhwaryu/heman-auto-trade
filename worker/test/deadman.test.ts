/**
 * SPEC §21 dead-man's switch: alert when today's report is missing on a trading day;
 * stay quiet on holidays / non-sessions.
 */
import { afterEach, expect, it, vi } from "vitest";

import {
  NO_SCAN_TONIGHT,
  deadmanShouldFire,
  etDateFromUtcMillis,
  etHourFromUtcMillis,
  isNyseSessionDate,
  reportPathForEtDate,
  runDeadman,
  scheduledDeadman,
} from "../src/deadman.ts";
import worker from "../src/index.ts";

type Env = {
  TELEGRAM_WEBHOOK_SECRET: string;
  TELEGRAM_CHAT_ID: string;
  APPROVAL_HMAC_SECRET: string;
  GH_DISPATCH_TOKEN: string;
  GITHUB_REPOSITORY: string;
  TELEGRAM_BOT_TOKEN: string;
};

function env(): Env {
  return {
    TELEGRAM_WEBHOOK_SECRET: "test-webhook-secret",
    TELEGRAM_CHAT_ID: "-100555",
    APPROVAL_HMAC_SECRET: "test-hmac",
    GH_DISPATCH_TOKEN: "test-dispatch-token",
    GITHUB_REPOSITORY: "hadhwaryu/heman-auto-trade",
    TELEGRAM_BOT_TOKEN: "123456:test-bot-token",
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("deadmanShouldFire is true only on trading days when the report is missing", () => {
  expect(deadmanShouldFire(true, false)).toBe(true);
  expect(deadmanShouldFire(true, true)).toBe(false);
  expect(deadmanShouldFire(false, false)).toBe(false);
  expect(deadmanShouldFire(false, true)).toBe(false);
  // Strict boolean: truthy/falsy stand-ins must not pass.
  expect(deadmanShouldFire(1 as unknown as boolean, false)).toBe(false);
  expect(deadmanShouldFire(true, 0 as unknown as boolean)).toBe(false);
});

it("reportPathForEtDate uses reports/YYYY-MM-DD.json", () => {
  expect(reportPathForEtDate("2026-09-25")).toBe("reports/2026-09-25.json");
});

it("runDeadman posts No scan tonight when the report is missing on a trading day", async () => {
  const calls: {
    url: string;
    body: string;
    method: string;
    headers: Record<string, string>;
  }[] = [];
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(typeof input === "string" || input instanceof URL ? input : input.url);
    const body = typeof init?.body === "string" ? init.body : "";
    const headers: Record<string, string> = {};
    new Headers(init?.headers).forEach((value, key) => {
      headers[key.toLowerCase()] = value;
    });
    calls.push({ url, body, method: init?.method ?? "GET", headers });
    if (url.includes("api.github.com")) {
      return new Response("Not Found", { status: 404 });
    }
    return new Response(JSON.stringify({ ok: true }), { status: 200 });
  });
  expect(NO_SCAN_TONIGHT.length).toBeGreaterThan(0);
  await runDeadman(env(), {
    etDate: "2026-09-25",
    isTradingDay: true,
  });
  const github = calls.find((c) => c.url.includes("api.github.com"));
  expect(github).toBeTruthy();
  expect(github!.headers.authorization).toBe("Bearer test-dispatch-token");
  expect(github!.headers.accept).toBe("application/vnd.github+json");
  const telegram = calls.find((c) => c.url.includes("api.telegram.org"));
  expect(telegram).toBeTruthy();
  expect(telegram!.method).toBe("POST");
  expect(telegram!.headers["content-type"]).toBe("application/json");
  expect(telegram!.body).toContain(NO_SCAN_TONIGHT);
  expect(JSON.parse(telegram!.body)).toEqual({
    chat_id: "-100555",
    text: NO_SCAN_TONIGHT,
  });
});

it("runDeadman stays quiet on holidays even when the report is missing", async () => {
  const calls: { url: string }[] = [];
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(typeof input === "string" || input instanceof URL ? input : input.url);
    calls.push({ url });
    return new Response("Not Found", { status: 404 });
  });
  await runDeadman(env(), {
    etDate: "2026-12-25",
    isTradingDay: false,
  });
  expect(calls.every((c) => !c.url.includes("api.telegram.org"))).toBe(true);
});

it("runDeadman stays quiet when the report exists", async () => {
  const calls: { url: string }[] = [];
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(typeof input === "string" || input instanceof URL ? input : input.url);
    calls.push({ url });
    if (url.includes("api.github.com")) {
      return new Response(JSON.stringify({ content: "e30=", encoding: "base64" }), {
        status: 200,
      });
    }
    return new Response(JSON.stringify({ ok: true }), { status: 200 });
  });
  await runDeadman(env(), { etDate: "2026-09-25", isTradingDay: true });
  expect(calls.every((c) => !c.url.includes("api.telegram.org"))).toBe(true);
});

it("isNyseSessionDate is false on weekends and listed holidays", () => {
  expect(isNyseSessionDate("2026-09-26")).toBe(false); // Saturday
  expect(isNyseSessionDate("2026-09-27")).toBe(false); // Sunday
  expect(isNyseSessionDate("2026-12-25")).toBe(false); // holiday
  expect(isNyseSessionDate("2026-09-25")).toBe(true); // Friday session
});

it("etDateFromUtcMillis and etHourFromUtcMillis use America/New_York", () => {
  const ms = Date.parse("2026-09-25T23:00:00Z"); // 19:00 EDT
  expect(etDateFromUtcMillis(ms)).toBe("2026-09-25");
  expect(etHourFromUtcMillis(ms)).toBe(19);
});

it("scheduledDeadman no-ops when ET hour is not 19", async () => {
  const calls: { url: string }[] = [];
  vi.stubGlobal("fetch", async (input: RequestInfo | URL) => {
    calls.push({
      url: String(typeof input === "string" || input instanceof URL ? input : input.url),
    });
    return new Response("Not Found", { status: 404 });
  });
  await scheduledDeadman(env(), Date.parse("2026-09-25T18:00:00Z")); // 14:00 EDT
  expect(calls).toEqual([]);
});

it("scheduledDeadman alerts at 19:00 ET on a session day when report missing", async () => {
  const calls: { url: string; body: string }[] = [];
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(typeof input === "string" || input instanceof URL ? input : input.url);
    const body = typeof init?.body === "string" ? init.body : "";
    calls.push({ url, body });
    if (url.includes("api.github.com")) {
      return new Response("Not Found", { status: 404 });
    }
    return new Response(JSON.stringify({ ok: true }), { status: 200 });
  });
  await scheduledDeadman(env(), Date.parse("2026-09-25T23:00:00Z"));
  expect(calls.some((c) => c.body.includes(NO_SCAN_TONIGHT))).toBe(true);
});

it("worker scheduled export invokes dead-man", async () => {
  const calls: { url: string; body: string }[] = [];
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(typeof input === "string" || input instanceof URL ? input : input.url);
    const body = typeof init?.body === "string" ? init.body : "";
    calls.push({ url, body });
    if (url.includes("api.github.com")) {
      return new Response("Not Found", { status: 404 });
    }
    return new Response(JSON.stringify({ ok: true }), { status: 200 });
  });
  const scheduled = (
    worker as {
      scheduled?: (
        event: { cron: string; scheduledTime: number },
        env: Env,
        ctx: { waitUntil: (p: Promise<unknown>) => void },
      ) => void | Promise<void>;
    }
  ).scheduled;
  expect(typeof scheduled).toBe("function");
  const pending: Promise<unknown>[] = [];
  await scheduled!(
    { cron: "0 23 * * 1-5", scheduledTime: Date.parse("2026-09-25T23:00:00Z") },
    env(),
    {
      waitUntil(p) {
        pending.push(p);
      },
    },
  );
  await Promise.all(pending);
  expect(calls.some((c) => c.url.includes("api.github.com") || c.url.includes("telegram"))).toBe(
    true,
  );
});
