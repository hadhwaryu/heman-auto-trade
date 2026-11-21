/**
 * Dashboard HTML render (docs/features/dashboard.md R1–R3, XSS escape).
 */
import { expect, it } from "vitest";

import { renderDashboardHtml } from "../src/dashboard-render.ts";
import type { DashboardView } from "../src/dashboard-view.ts";

const READY: DashboardView = {
  state: "ready",
  date: "2026-09-25",
  breadth50: "31",
  level: "HALF",
  uptrendRatio: "13",
  indexTrend: "UP",
  openRisk: "1.2",
  riskBudget: "4",
  statusLine: "Act now: 1 ticket · 1 action",
  tickets: [
    {
      ticker: "QBRK",
      strategy: "BRK",
      confidence: "72",
      buyStop: "101",
      stopLoss: "95",
      t1: "110",
      t2: "120",
      rewardToRisk: "2.1",
      headline: "<script>alert(1)</script>",
    },
  ],
  positions: [{ ticker: "HOLD", qty: 10, stop: "90" }],
  actions: [{ ticker: "HOLD", rule: "trail", approval: "none", level: "92" }],
};

it("renders first-viewport market strip and status (R1)", () => {
  const html = renderDashboardHtml(READY);
  expect(html).toContain("2026-09-25");
  expect(html).toContain("31");
  expect(html).toContain("HALF");
  expect(html).toContain("13");
  expect(html).toContain("UP");
  expect(html).toContain("1.2");
  expect(html).toContain("4");
  expect(html).toMatch(/Act now: 1 ticket/i);
  expect(html).toMatch(/Heman/i);
});

it("renders ticket levels as report strings (R2)", () => {
  const html = renderDashboardHtml(READY);
  expect(html).toContain("QBRK");
  expect(html).toContain("BRK");
  expect(html).toContain("72");
  expect(html).toContain("101");
  expect(html).toContain("95");
  expect(html).toContain("110");
  expect(html).toContain("120");
  expect(html).toContain("2.1");
});

it("renders positions and actions below the fold (R3)", () => {
  const html = renderDashboardHtml(READY);
  expect(html).toMatch(/positions/i);
  expect(html).toContain("HOLD");
  expect(html).toContain("trail");
  expect(html).toContain("90");
  expect(html).toContain("92");
});

it("escapes hostile headline text", () => {
  const html = renderDashboardHtml(READY);
  expect(html).not.toContain("<script>alert(1)</script>");
  expect(html).toContain("&lt;script&gt;alert(1)&lt;/script&gt;");
});

it("renders empty state copy (R4)", () => {
  const html = renderDashboardHtml({
    state: "empty",
    sessionDate: "2026-09-25",
    message: "No scan tonight",
  });
  expect(html).toMatch(/No scan tonight/i);
  expect(html).toContain("2026-09-25");
  expect(html).not.toContain("QBRK");
});

it("renders error state without stack traces (R5)", () => {
  const html = renderDashboardHtml({
    state: "error",
    message: "Report unavailable",
  });
  expect(html).toMatch(/Report unavailable/i);
  expect(html).not.toMatch(/at Object|Traceback|stack/i);
  expect(html).not.toContain("QBRK");
});
