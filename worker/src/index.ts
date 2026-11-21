/**
 * Telegram webhook: verify, answer, then dispatch. No broker calls (SPEC §12.2, §16.3, §22).
 * Scheduled: dead-man's switch (SPEC §21).
 */

import {
  dashboardSecurityHeaders,
  handleDashboardLogin,
  handleDashboardRequest,
  isDashboardPath,
} from "./dashboard.ts";
import { scheduledDeadman } from "./deadman.ts";

export interface Env {
  TELEGRAM_WEBHOOK_SECRET: string;
  TELEGRAM_CHAT_ID: string;
  /** Optional. Dry-run / nightly test posts use this chat; taps must be allowed too. */
  TELEGRAM_TEST_CHAT_ID?: string;
  APPROVAL_HMAC_SECRET: string;
  GH_DISPATCH_TOKEN: string;
  GITHUB_REPOSITORY: string;
  TELEGRAM_BOT_TOKEN: string;
  ALPACA_API_KEY_ID?: string;
  ALPACA_API_SECRET_KEY?: string;
  DASHBOARD_ACCESS_SECRET?: string;
  DASHBOARD_GITHUB_TOKEN?: string;
}

const INSTANT = "\u23f3 Approved \u2014 sending\u2026";
const SKIP_INSTANT = "\u23ed\ufe0f Skipped \u2014 recording\u2026";
const CHART_ACK = "Open the chart in your usual tool";

async function hmacHex(secret: string, message: string): Promise<string> {
  const key = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
  const signature = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(message));
  return [...new Uint8Array(signature)].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

function unauthorized(status: number): Response {
  return new Response("forbidden", { status });
}

async function telegram(env: Env, method: string, body: Record<string, unknown>): Promise<void> {
  await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/${method}`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
}

async function dispatch(env: Env, eventType: string, clientPayload: Record<string, unknown>): Promise<void> {
  const response = await fetch(`https://api.github.com/repos/${env.GITHUB_REPOSITORY}/dispatches`, {
    method: "POST",
    headers: {
      authorization: `Bearer ${env.GH_DISPATCH_TOKEN}`,
      accept: "application/vnd.github+json",
      "content-type": "application/json",
      "x-github-api-version": "2022-11-28",
    },
    body: JSON.stringify({ event_type: eventType, client_payload: clientPayload }),
  });
  // 204 No Content is success for repository_dispatch.
  if (response.status !== 204) {
    throw new Error(`repository_dispatch failed: HTTP ${response.status}`);
  }
}

function chatAllowed(env: Env, chatId: number | string): boolean {
  const id = String(chatId);
  if (id === env.TELEGRAM_CHAT_ID) {
    return true;
  }
  const testChat = (env.TELEGRAM_TEST_CHAT_ID ?? "").trim();
  return testChat.length > 0 && id === testChat;
}

async function clearInlineKeyboard(
  env: Env,
  chatId: number | string,
  messageId: number,
): Promise<void> {
  await telegram(env, "editMessageReplyMarkup", {
    chat_id: chatId,
    message_id: messageId,
    reply_markup: { inline_keyboard: [] },
  });
}

const worker = {
  async fetch(request: Request, env: Env): Promise<Response> {
    const url = new URL(request.url);
    if (isDashboardPath(url.pathname)) {
      if (url.pathname === "/dashboard/login" && request.method === "POST") {
        return handleDashboardLogin(request, env);
      }
      if (request.method !== "GET") {
        const headers = dashboardSecurityHeaders();
        headers.set("Allow", url.pathname === "/dashboard/login" ? "POST" : "GET");
        headers.set("content-type", "text/plain; charset=utf-8");
        return new Response("method not allowed", { status: 405, headers });
      }
      if (url.pathname === "/dashboard/login") {
        const headers = dashboardSecurityHeaders();
        headers.set("Location", "/dashboard");
        return new Response(null, { status: 303, headers });
      }
      return handleDashboardRequest(request, env, url.pathname);
    }
    const secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token");
    if (secret === null || secret !== env.TELEGRAM_WEBHOOK_SECRET) {
      return unauthorized(401);
    }
    const update = (await request.json()) as {
      callback_query?: {
        id: string;
        data: string;
        message?: { message_id?: number; chat?: { id?: number } };
      };
      message?: { text?: string; chat?: { id?: number } };
    };
    if (update.callback_query) {
      const chatId = update.callback_query.message?.chat?.id;
      const messageId = update.callback_query.message?.message_id;
      if (chatId === undefined || !chatAllowed(env, chatId)) {
        return unauthorized(403);
      }
      const parts = update.callback_query.data.split(":");
      const action = parts[0];
      const approvalId = parts[1] || "";
      if (action === "chart") {
        if (!approvalId) {
          return unauthorized(403);
        }
        await telegram(env, "answerCallbackQuery", {
          callback_query_id: update.callback_query.id,
          text: CHART_ACK,
        });
        return new Response("ok", { status: 200 });
      }
      if (action !== "approve" && action !== "skip") {
        return unauthorized(403);
      }
      const given = parts[2] || "";
      // Truncated MAC: Telegram callback_data max is 64 bytes (full hex is 64 alone).
      const expected = (await hmacHex(env.APPROVAL_HMAC_SECRET, approvalId)).slice(0, 16);
      if (!approvalId || given !== expected) {
        return unauthorized(403);
      }
      await telegram(env, "answerCallbackQuery", {
        callback_query_id: update.callback_query.id,
        text: action === "skip" ? SKIP_INSTANT : INSTANT,
      });
      if (messageId !== undefined) {
        await clearInlineKeyboard(env, chatId, messageId);
      }
      try {
        await dispatch(env, "approval", {
          approval_id: approvalId,
          action,
          chat_id: String(chatId),
          timestamp: new Date().toISOString(),
        });
      } catch {
        await telegram(env, "sendMessage", {
          chat_id: chatId,
          text: "\u274c Could not start approval job (GitHub dispatch failed). Check GH_DISPATCH_TOKEN.",
        });
        return new Response("ok", { status: 200 });
      }
      return new Response("ok", { status: 200 });
    }
    const text = update.message?.text ?? "";
    const chatId = update.message?.chat?.id;
    if (chatId === undefined || !chatAllowed(env, chatId)) {
      return unauthorized(403);
    }
    if (text.startsWith("/")) {
      try {
        await dispatch(env, "command", { text, chat_id: String(chatId) });
      } catch {
        await telegram(env, "sendMessage", {
          chat_id: chatId,
          text: "\u274c Could not start command job (GitHub dispatch failed). Check GH_DISPATCH_TOKEN.",
        });
      }
    }
    return new Response("ok", { status: 200 });
  },

  async scheduled(
    event: { cron: string; scheduledTime: number },
    env: Env,
    ctx: { waitUntil: (p: Promise<unknown>) => void },
  ): Promise<void> {
    ctx.waitUntil(scheduledDeadman(env, event.scheduledTime));
  },
};

export default worker;
