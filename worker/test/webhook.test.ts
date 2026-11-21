/**
 * Cloudflare Worker webhook (SPEC §12.2, §16.3, §22).
 *
 * Importing `worker/src/index.ts` fails until that file exists. That is the
 * correct failure. The default export is `{ fetch(request, env, ctx) }`.
 *
 * HMAC: sign the approval_id alone with HMAC-SHA256 and fake secret
 * "test-hmac", hex-encoded. Callback data is `approve:<approval_id>:<hex>`.
 * A command is authorized by the webhook secret and the chat id only.
 */
import { createHmac } from "node:crypto";
import { afterEach, expect, it, vi } from "vitest";

import worker from "../src/index.ts";

const INSTANT = "\u23f3 Approved \u2014 sending\u2026";
const SECRET = "test-webhook-secret";
const CHAT = "-100555";
const TEST_CHAT = "-100777";
const HMAC_SECRET = "test-hmac";
const DISPATCH = "test-dispatch-token";
const BROKER_KEY = "broker-key-canary";
const BROKER_SECRET = "broker-secret-canary";

type Env = {
  TELEGRAM_WEBHOOK_SECRET: string;
  TELEGRAM_CHAT_ID: string;
  TELEGRAM_TEST_CHAT_ID?: string;
  APPROVAL_HMAC_SECRET: string;
  GH_DISPATCH_TOKEN: string;
  GITHUB_REPOSITORY: string;
  TELEGRAM_BOT_TOKEN: string;
  ALPACA_API_KEY_ID: string;
  ALPACA_API_SECRET_KEY: string;
};

type Call = {
  url: string;
  method: string;
  body: string;
  headers: Record<string, string>;
};

const handler = worker as {
  fetch: (request: Request, env: Env, ctx: ExecutionContext) => Promise<Response>;
};

function env(overrides: Partial<Env> = {}): Env {
  return {
    TELEGRAM_WEBHOOK_SECRET: SECRET,
    TELEGRAM_CHAT_ID: CHAT,
    TELEGRAM_TEST_CHAT_ID: TEST_CHAT,
    APPROVAL_HMAC_SECRET: HMAC_SECRET,
    GH_DISPATCH_TOKEN: DISPATCH,
    GITHUB_REPOSITORY: "hadhwaryu/heman-auto-trade",
    TELEGRAM_BOT_TOKEN: "123456:test-bot-token",
    ALPACA_API_KEY_ID: BROKER_KEY,
    ALPACA_API_SECRET_KEY: BROKER_SECRET,
    ...overrides,
  };
}

// Sign the approval_id alone with HMAC-SHA256; button payloads use the first 16 hex chars
// so callback_data stays within Telegram's 64-byte limit.
function sign(approvalId: string): string {
  return createHmac("sha256", HMAC_SECRET).update(approvalId).digest("hex").slice(0, 16);
}

function signFull(approvalId: string): string {
  return createHmac("sha256", HMAC_SECRET).update(approvalId).digest("hex");
}

function installFetch(options: { dispatchStatus?: number } = {}): Call[] {
  const calls: Call[] = [];
  const dispatchStatus = options.dispatchStatus ?? 204;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const headers: Record<string, string> = {};
    let url: string;
    let method: string;
    let body: string;
    if (typeof input === "string" || input instanceof URL) {
      url = String(input);
      method = init?.method ?? "GET";
      body = typeof init?.body === "string" ? init.body : "";
      new Headers(init?.headers).forEach((value, key) => {
        headers[key] = value;
      });
    } else {
      url = input.url;
      method = input.method;
      body = await input.clone().text();
      input.headers.forEach((value, key) => {
        headers[key] = value;
      });
    }
    calls.push({ url, method, body, headers });
    if (url.includes("api.github.com") && url.includes("/dispatches")) {
      return new Response(dispatchStatus === 204 ? null : "error", { status: dispatchStatus });
    }
    return new Response("{}", { status: 200 });
  });
  return calls;
}

function header(headers: Record<string, string>, name: string): string | undefined {
  const want = name.toLowerCase();
  return Object.entries(headers).find(([key]) => key.toLowerCase() === want)?.[1];
}

function ctx(): { waitUntil: (p: Promise<unknown>) => void; flush: () => Promise<void> } {
  const pending: Promise<unknown>[] = [];
  return {
    waitUntil(p: Promise<unknown>) {
      pending.push(p);
    },
    async flush() {
      await Promise.all(pending);
    },
  };
}

function request(body: unknown, secret: string | null): Request {
  const headers = new Headers({ "content-type": "application/json" });
  if (secret !== null) {
    headers.set("X-Telegram-Bot-Api-Secret-Token", secret);
  }
  return new Request("https://worker.example/telegram", {
    method: "POST",
    headers,
    body: JSON.stringify(body),
  });
}

function tap(
  approvalId: string,
  hmac: string,
  chatId: number = Number(CHAT),
  action: "approve" | "skip" = "approve",
) {
  return {
    update_id: 1,
    callback_query: {
      id: "cq-1",
      data: `${action}:${approvalId}:${hmac}`,
      message: { message_id: 10, chat: { id: chatId, type: "supergroup" } },
    },
  };
}

function chartTap(approvalId: string, chatId: number = Number(CHAT)) {
  return {
    update_id: 1,
    callback_query: {
      id: "cq-chart",
      data: `chart:${approvalId}`,
      message: { message_id: 12, chat: { id: chatId, type: "supergroup" } },
    },
  };
}

function command(text: string, chatId: number = Number(CHAT)) {
  return {
    update_id: 2,
    message: {
      message_id: 11,
      text,
      chat: { id: chatId, type: "supergroup" },
    },
  };
}

async function post(
  body: unknown,
  secret: string | null,
  envOverrides: Partial<Env> = {},
  fetchOptions: { dispatchStatus?: number } = {},
): Promise<{
  status: number;
  text: string;
  calls: Call[];
}> {
  const calls = installFetch(fetchOptions);
  const execution = ctx();
  const response = await handler.fetch(
    request(body, secret),
    env(envOverrides),
    execution as unknown as ExecutionContext,
  );
  await execution.flush();
  return { status: response.status, text: await response.text(), calls };
}

function github(calls: Call[]): Call[] {
  return calls.filter((call) => call.url.includes("api.github.com"));
}

function assertNoBroker(calls: Call[]): void {
  for (const call of calls) {
    const blob = `${call.url}\n${call.body}`.toLowerCase();
    expect(blob).not.toContain("alpaca");
    expect(blob).not.toContain("paper-api");
    expect(blob).not.toContain("apca");
    expect(blob).not.toContain(BROKER_KEY);
    expect(blob).not.toContain(BROKER_SECRET);
  }
}

afterEach(() => {
  vi.unstubAllGlobals();
});

it("rejects a tap with no webhook secret and does not dispatch", async () => {
  const { status, text, calls } = await post(tap("ap-100", sign("ap-100")), null);
  expect(status).toBe(401);
  expect(text).toBe("forbidden");
  expect(github(calls)).toEqual([]);
  assertNoBroker(calls);
});

it("rejects a tap with the wrong webhook secret", async () => {
  const { status, calls } = await post(tap("ap-100", sign("ap-100")), "wrong-secret");
  expect(status).toBe(401);
  expect(github(calls)).toEqual([]);
});

it("rejects a tap from the wrong chat", async () => {
  const { status, calls } = await post(tap("ap-100", sign("ap-100"), -100556), SECRET);
  expect(status).toBe(403);
  expect(github(calls)).toEqual([]);
});

it("rejects a tap whose HMAC is not the approval id", async () => {
  // The signature is of "ap-100" alone. A signature of a different id is rejected.
  const { status, calls } = await post(tap("ap-100", sign("other-id")), SECRET);
  expect(status).toBe(403);
  expect(github(calls)).toEqual([]);
});

it("accepts a valid tap, answers instantly, clears buttons, and dispatches approval", async () => {
  const { status, text, calls } = await post(tap("ap-100", sign("ap-100")), SECRET);
  expect(status).toBe(200);
  expect(text).toBe("ok");
  const telegram = calls.filter((call) => call.url.includes("api.telegram.org"));
  expect(telegram).toHaveLength(2);
  expect(telegram[0]?.method).toBe("POST");
  expect(telegram[0]?.url).toBe(
    "https://api.telegram.org/bot123456:test-bot-token/answerCallbackQuery",
  );
  expect(header(telegram[0]?.headers ?? {}, "content-type")).toBe("application/json");
  expect(telegram[0]?.body).toContain(INSTANT);
  expect(telegram[1]?.url).toBe(
    "https://api.telegram.org/bot123456:test-bot-token/editMessageReplyMarkup",
  );
  const cleared = JSON.parse(telegram[1]?.body ?? "{}") as {
    chat_id: number;
    message_id: number;
    reply_markup: { inline_keyboard: unknown[] };
  };
  expect(cleared.chat_id).toBe(Number(CHAT));
  expect(cleared.message_id).toBe(10);
  expect(cleared.reply_markup.inline_keyboard).toEqual([]);
  expect(telegram.every((call) => !call.body.includes(DISPATCH))).toBe(true);
  const dispatched = github(calls);
  expect(dispatched).toHaveLength(1);
  expect(dispatched[0]?.method).toBe("POST");
  expect(dispatched[0]?.url).toBe(
    "https://api.github.com/repos/hadhwaryu/heman-auto-trade/dispatches",
  );
  expect(header(dispatched[0]?.headers ?? {}, "authorization")).toBe(`Bearer ${DISPATCH}`);
  expect(header(dispatched[0]?.headers ?? {}, "accept")).toBe("application/vnd.github+json");
  expect(header(dispatched[0]?.headers ?? {}, "content-type")).toBe("application/json");
  const payload = JSON.parse(dispatched[0]?.body ?? "{}") as {
    event_type: string;
    client_payload: {
      approval_id: string;
      action: string;
      chat_id: string;
      timestamp: string;
    };
  };
  expect(payload.event_type).toBe("approval");
  expect(payload.client_payload.approval_id).toBe("ap-100");
  expect(payload.client_payload.action).toBe("approve");
  expect(payload.client_payload.chat_id).toBe(CHAT);
  expect(Number.isNaN(Date.parse(payload.client_payload.timestamp))).toBe(false);
  expect(calls.indexOf(telegram[0] as Call)).toBeLessThan(calls.indexOf(dispatched[0] as Call));
  assertNoBroker(calls);
});

it("notifies Telegram when repository_dispatch fails", async () => {
  const { status, text, calls } = await post(
    tap("ap-100", sign("ap-100")),
    SECRET,
    {},
    { dispatchStatus: 401 },
  );
  expect(status).toBe(200);
  expect(text).toBe("ok");
  expect(github(calls)).toHaveLength(1);
  const telegram = calls.filter((call) => call.url.includes("api.telegram.org"));
  const notice = telegram.find((call) => call.url.includes("sendMessage"));
  expect(notice).toBeDefined();
  expect(notice?.body).toContain("GitHub dispatch failed");
  expect(notice?.body).toContain("GH_DISPATCH_TOKEN");
  expect(notice?.body.includes(DISPATCH)).toBe(false);
  assertNoBroker(calls);
});

it("notifies Telegram when a command repository_dispatch fails", async () => {
  const { status, text, calls } = await post(
    command("/halt"),
    SECRET,
    {},
    { dispatchStatus: 401 },
  );
  expect(status).toBe(200);
  expect(text).toBe("ok");
  expect(github(calls)).toHaveLength(1);
  const telegram = calls.filter((call) => call.url.includes("api.telegram.org"));
  const notice = telegram.find((call) => call.url.includes("sendMessage"));
  expect(notice).toBeDefined();
  expect(notice?.body).toContain("command job");
  expect(notice?.body).toContain("GH_DISPATCH_TOKEN");
  expect(notice?.body.includes(DISPATCH)).toBe(false);
  assertNoBroker(calls);
});

it("accepts a valid tap from the test chat and clears buttons", async () => {
  const { status, calls } = await post(
    tap("ap-100", sign("ap-100"), Number(TEST_CHAT)),
    SECRET,
  );
  expect(status).toBe(200);
  expect(github(calls)).toHaveLength(1);
  const telegram = calls.filter((call) => call.url.includes("api.telegram.org"));
  expect(telegram.some((call) => call.url.includes("editMessageReplyMarkup"))).toBe(true);
  const cleared = telegram.find((call) => call.url.includes("editMessageReplyMarkup"));
  const body = JSON.parse(cleared?.body ?? "{}") as { chat_id: number };
  expect(body.chat_id).toBe(Number(TEST_CHAT));
  assertNoBroker(calls);
});

it("rejects a test-chat tap when TELEGRAM_TEST_CHAT_ID is unset", async () => {
  const { status, calls } = await post(
    tap("ap-100", sign("ap-100"), Number(TEST_CHAT)),
    SECRET,
    { TELEGRAM_TEST_CHAT_ID: "" },
  );
  expect(status).toBe(403);
  expect(github(calls)).toEqual([]);
});

it("accepts a valid skip tap and dispatches action skip", async () => {
  const { status, calls } = await post(tap("ap-100", sign("ap-100"), Number(CHAT), "skip"), SECRET);
  expect(status).toBe(200);
  const dispatched = github(calls);
  expect(dispatched).toHaveLength(1);
  const payload = JSON.parse(dispatched[0]?.body ?? "{}") as {
    event_type: string;
    client_payload: { approval_id: string; action: string; chat_id: string };
  };
  expect(payload.event_type).toBe("approval");
  expect(payload.client_payload.approval_id).toBe("ap-100");
  expect(payload.client_payload.action).toBe("skip");
  expect(payload.client_payload.chat_id).toBe(CHAT);
  assertNoBroker(calls);
});

it("answers a chart tap without dispatching or calling the broker", async () => {
  const { status, calls } = await post(chartTap("ap-100"), SECRET);
  expect(status).toBe(200);
  expect(github(calls)).toEqual([]);
  const telegram = calls.filter((call) => call.url.includes("api.telegram.org"));
  expect(telegram).toHaveLength(1);
  expect(telegram[0]?.url).toContain("answerCallbackQuery");
  assertNoBroker(calls);
});

it("rejects a chart tap with no approval id", async () => {
  const body = {
    update_id: 1,
    callback_query: {
      id: "cq-chart",
      data: "chart:",
      message: { chat: { id: Number(CHAT) } },
    },
  };
  const { status, calls } = await post(body, SECRET);
  expect(status).toBe(403);
  expect(calls).toEqual([]);
});

it("rejects an unknown callback action", async () => {
  const body = {
    update_id: 1,
    callback_query: {
      id: "cq-x",
      data: `other:ap-100:${sign("ap-100")}`,
      message: { chat: { id: Number(CHAT) } },
    },
  };
  const { status, calls } = await post(body, SECRET);
  expect(status).toBe(403);
  expect(calls).toEqual([]);
});

it.each([
  "/halt",
  "/resume",
  "/cancel QNEG",
  "/positions",
  "/log QNEG",
  "/resolve",
  "/skip QNEG",
  "/took QNEG 58.18 10",
  "/closed QNEG 63.50",
])("dispatches %s as a command with no broker material", async (text) => {
  const { status, text: body, calls } = await post(command(text), SECRET);
  expect(status).toBe(200);
  expect(body).toBe("ok");
  const dispatched = github(calls);
  expect(dispatched).toHaveLength(1);
  const payload = JSON.parse(dispatched[0]?.body ?? "{}") as {
    event_type: string;
    client_payload: { text: string; chat_id: string | number };
  };
  expect(payload.event_type).toBe("command");
  expect(payload.client_payload.text).toBe(text);
  expect(String(payload.client_payload.chat_id)).toBe(CHAT);
  assertNoBroker(calls);
});

it("rejects a command from the wrong chat", async () => {
  const { status, calls } = await post(command("/halt", -100556), SECRET);
  expect(status).toBe(403);
  expect(github(calls)).toEqual([]);
});

it("rejects a command with no webhook secret and does not dispatch", async () => {
  const { status, calls } = await post(command("/halt"), null);
  expect(status).toBe(401);
  expect(github(calls)).toEqual([]);
  assertNoBroker(calls);
});

const SECRETS = [
  SECRET,
  HMAC_SECRET,
  DISPATCH,
  "123456:test-bot-token",
  BROKER_KEY,
  BROKER_SECRET,
];

it("rejects an empty or truncated HMAC and makes no outbound call", async () => {
  const mac = sign("ap-100");
  const cases = [
    tap("ap-100", ""),
    tap("ap-100", mac.slice(0, 8)),
    tap("ap-100", createHmac("sha256", SECRET).update("ap-100").digest("hex").slice(0, 16)),
    tap("ap-100", signFull("ap-100")),
  ];
  for (const body of cases) {
    const { status, calls } = await post(body, SECRET);
    expect(status).toBe(403);
    expect(calls).toEqual([]);
  }
});

it("rejects a chat id that only starts with the configured id", async () => {
  const tapResult = await post(tap("ap-100", sign("ap-100"), -1005550), SECRET);
  expect(tapResult.status).toBe(403);
  expect(tapResult.calls).toEqual([]);
  const commandResult = await post(command("/halt", -1005550), SECRET);
  expect(commandResult.status).toBe(403);
  expect(commandResult.calls).toEqual([]);
});

it("rejects a tap with no chat", async () => {
  const body = {
    update_id: 1,
    callback_query: { id: "cq-1", data: `approve:ap-100:${sign("ap-100")}` },
  };
  const { status, calls } = await post(body, SECRET);
  expect(status).toBe(403);
  expect(calls).toEqual([]);
});

it("rejects an empty webhook secret header", async () => {
  const { status, calls } = await post(tap("ap-100", sign("ap-100")), "");
  expect(status).toBe(401);
  expect(calls).toEqual([]);
});

it("does not leak secrets on a rejected tap", async () => {
  const bad = await post(tap("ap-100", sign("other-id")), SECRET);
  expect(bad.calls).toEqual([]);
  const response = await handler.fetch(
    request(tap("ap-100", sign("other-id")), SECRET),
    env(),
    ctx() as unknown as ExecutionContext,
  );
  const text = await response.text();
  for (const secret of SECRETS) {
    expect(text).not.toContain(secret);
  }
});

it("does not dispatch a plain message", async () => {
  const { status, calls } = await post(command("hello"), SECRET);
  expect(status).toBe(200);
  expect(github(calls)).toEqual([]);
});

it("keeps secrets out of outbound URLs on a valid tap", async () => {
  const { calls } = await post(tap("ap-100", sign("ap-100")), SECRET);
  for (const call of calls) {
    expect(call.url).not.toContain(SECRET);
    expect(call.url).not.toContain(HMAC_SECRET);
    expect(call.url).not.toContain(DISPATCH);
    if (!call.url.includes("api.telegram.org")) {
      expect(call.url).not.toContain("123456:test-bot-token");
    }
  }
});

it("rejects a tap whose callback has no approval id", async () => {
  const body = {
    update_id: 1,
    callback_query: {
      id: "cq-1",
      data: "approve",
      message: { chat: { id: Number(CHAT) } },
    },
  };
  const { status, calls } = await post(body, SECRET);
  expect(status).toBe(403);
  expect(calls).toEqual([]);
});

it("does not dispatch a message that has no text", async () => {
  const body = { update_id: 1, message: { chat: { id: Number(CHAT) } } };
  const { status, calls } = await post(body, SECRET);
  expect(status).toBe(200);
  expect(github(calls)).toEqual([]);
});

it("rejects a tap whose message has no chat", async () => {
  const body = {
    update_id: 1,
    callback_query: { id: "cq-1", data: `approve:ap-100:${sign("ap-100")}`, message: {} },
  };
  const { status, calls } = await post(body, SECRET);
  expect(status).toBe(403);
  expect(calls).toEqual([]);
});

it("rejects a message that has no chat", async () => {
  const { status, calls } = await post({ update_id: 1, message: { text: "/halt" } }, SECRET);
  expect(status).toBe(403);
  expect(calls).toEqual([]);
});

it("rejects an update that is neither a tap nor a message", async () => {
  const { status, text, calls } = await post({ update_id: 1 }, SECRET);
  expect(status).toBe(403);
  expect(text).toBe("forbidden");
  expect(calls).toEqual([]);
});
