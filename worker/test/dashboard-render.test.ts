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
      limit: "102",
      stopLoss: "95",
      t1: "110",
      t2: "120",
      rewardToRisk: "2.1",
      pivot: "100",
      catalyst: "earnings",
      headline: "<script>alert(1)</script>",
      headlines: [{ text: "<script>alert(1)</script>", url: "https://example.com/a" }],
      checklist: ["✓ volume"],
      chartUrl: "https://www.tradingview.com/chart/?symbol=QBRK",
    },
  ],
  positions: [
    {
      ticker: "HOLD",
      qty: 10,
      stop: "90",
      chartUrl: "https://www.tradingview.com/chart/?symbol=HOLD",
    },
  ],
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

it("renders expandable ticket detail and chart link (R2)", () => {
  const html = renderDashboardHtml(READY);
  expect(html).toContain("QBRK");
  expect(html).toContain("<details");
  expect(html).toContain("101");
  expect(html).toContain("95");
  expect(html).toContain("110");
  expect(html).toContain("120");
  expect(html).toContain("2.1");
  expect(html).toContain("earnings");
  expect(html).toContain("TradingView");
  expect(html).toContain("https://www.tradingview.com/chart/?symbol=QBRK");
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

it("preserves semantic labels, column order, and safe external links", () => {
  const html = renderDashboardHtml(READY);
  const fragments = [
    '<div class="strip" data-date="2026-09-25">',
    '<span>Breadth <strong>31</strong>%</span>',
    '<span>Uptrend <strong>13</strong>%</span>',
    '<span>Risk <strong>1.2</strong> / 4</span>',
    '<p class="status">Act now: 1 ticket · 1 action</p>',
    '<summary>',
    '<span class="muted">BRK · conf 72</span>',
    '<span>R:R 2.1</span>',
    '<dt>Pivot</dt><dd>100</dd>',
    '<dt>Limit</dt><dd>102</dd>',
    '<dt>T1 / T2</dt><dd>110 / 120</dd>',
    '<p>Checklist</p><ul><li>✓ volume</li></ul>',
    '<a href="https://example.com/a" rel="noopener noreferrer" target="_blank">&lt;script&gt;alert(1)&lt;/script&gt;</a>',
    '<a href="https://www.tradingview.com/chart/?symbol=HOLD" rel="noopener noreferrer" target="_blank">HOLD</a></td><td>10</td><td>90</td>',
    '<tr><td>HOLD</td><td>trail</td><td>none</td><td>92</td></tr>',
  ];
  for (const fragment of fragments) {
    expect(html).toContain(fragment);
  }
});

it("labels empty tables and shows unavailable ticket values explicitly", () => {
  if (READY.state !== "ready") throw new Error("Expected a ready dashboard fixture");
  const ticket = { ...READY.tickets[0], pivot: "", limit: "", catalyst: "", headlines: [], checklist: [] };
  const html = renderDashboardHtml({ ...READY, tickets: [ticket], positions: [], actions: [] });
  for (const heading of ["Pivot", "Limit", "Catalyst"]) {
    expect(html).toContain(`<dt>${heading}</dt><dd>—</dd>`);
  }
  expect(html).toContain('<p class="muted">No headlines</p>');
  expect(html).not.toContain('<p>Checklist</p>');
  expect(html).toContain('<td colspan="3" class="muted">None</td>');
  expect(html).toContain('<td colspan="4" class="muted">None</td>');
});
