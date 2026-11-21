/**
 * Report → dashboard view model (docs/features/dashboard.md R4, R5).
 */
import { expect, it } from "vitest";

import { buildDashboardView } from "../src/dashboard-view.ts";

const VALID = {
  schema_version: 1,
  date: "2026-09-25",
  breadth50: "31",
  level: "HALF",
  uptrend_ratio: "13",
  index_trend: "UP",
  sector_thirds: { top: ["XLK"], middle: [], bottom: [] },
  open_risk: "1.2",
  risk_budget: "4",
  tickets: [
    {
      ticker: "QBRK",
      strategy: "BRK",
      pivot: "100",
      tier: "FOCUS",
      checklist: [],
      confidence: { total: "72" },
      levels: {
        buy_stop: "101",
        limit: "102",
        stop_loss: "95",
        t1: "110",
        t2: "120",
        reward_to_risk: "2.1",
      },
      catalyst: "earnings",
      headlines: [{ text: "<script>x</script>", url: "https://example.com" }],
      finnhub: { actual: "1", estimate: "1", growth: null },
    },
  ],
  forming: [],
  movers: [],
  positions: [{ ticker: "HOLD", qty: 10, stop: "90" }],
  actions: [{ ticker: "HOLD", rule: "trail", approval: "none", level: "92" }],
  shadow_counts: { tonight: 0 },
};

it("maps a valid report to ready view without inventing levels (R1–R3)", () => {
  const view = buildDashboardView({ kind: "ok", report: VALID });
  expect(view.state).toBe("ready");
  if (view.state !== "ready") {
    return;
  }
  expect(view.date).toBe("2026-09-25");
  expect(view.breadth50).toBe("31");
  expect(view.level).toBe("HALF");
  expect(view.uptrendRatio).toBe("13");
  expect(view.indexTrend).toBe("UP");
  expect(view.openRisk).toBe("1.2");
  expect(view.riskBudget).toBe("4");
  expect(view.statusLine).toMatch(/1 ticket/i);
  expect(view.statusLine).toMatch(/1 action/i);
  expect(view.tickets).toHaveLength(1);
  expect(view.tickets[0]).toMatchObject({
    ticker: "QBRK",
    strategy: "BRK",
    confidence: "72",
    buyStop: "101",
    stopLoss: "95",
    t1: "110",
    t2: "120",
    rewardToRisk: "2.1",
  });
  expect(view.positions).toEqual([{ ticker: "HOLD", qty: 10, stop: "90" }]);
  expect(view.actions).toEqual([
    { ticker: "HOLD", rule: "trail", approval: "none", level: "92" },
  ]);
});

it("returns empty state when report is missing (R4)", () => {
  const view = buildDashboardView({ kind: "missing", sessionDate: "2026-09-25" });
  expect(view.state).toBe("empty");
  if (view.state !== "empty") {
    return;
  }
  expect(view.message).toMatch(/no scan/i);
  expect(view.sessionDate).toBe("2026-09-25");
  expect("tickets" in view).toBe(false);
});

it("returns safe error state for invalid report (R5)", () => {
  const view = buildDashboardView({
    kind: "ok",
    report: { schema_version: 1, date: "2026-09-25" },
  });
  expect(view.state).toBe("error");
  if (view.state !== "error") {
    return;
  }
  expect(view.message).toMatch(/unavailable|invalid|error/i);
  expect(view.message).not.toMatch(/stack|Traceback|at Object/i);
  expect("tickets" in view).toBe(false);
});
