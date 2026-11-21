/**
 * Pure report → view model for the night desk (no network).
 */

export type DashboardHeadline = {
  text: string;
  url: string;
};

export type DashboardTicket = {
  ticker: string;
  strategy: string;
  confidence: string;
  buyStop: string;
  limit: string;
  stopLoss: string;
  t1: string;
  t2: string;
  rewardToRisk: string;
  pivot: string;
  catalyst: string;
  headline: string;
  headlines: DashboardHeadline[];
  checklist: string[];
  chartUrl: string;
};

export type DashboardPosition = {
  ticker: string;
  qty: number;
  stop: string;
  chartUrl: string;
};

export type DashboardAction = {
  ticker: string;
  rule: string;
  approval: string;
  level: string;
};

export type DashboardView =
  | {
      state: "ready";
      date: string;
      breadth50: string;
      level: string;
      uptrendRatio: string;
      indexTrend: string;
      openRisk: string;
      riskBudget: string;
      statusLine: string;
      tickets: DashboardTicket[];
      positions: DashboardPosition[];
      actions: DashboardAction[];
    }
  | { state: "empty"; sessionDate: string; message: string }
  | { state: "error"; message: string };

export type DashboardInput =
  | { kind: "missing"; sessionDate: string }
  | { kind: "ok"; report: unknown }
  | {
      kind: "fetch_error";
      reason?: "auth" | "network" | "http" | "parse" | "size";
      /** Safe diagnostic (status / token source). Never a secret. */
      detail?: string;
    };

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function moneyStr(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

function tradingViewUrl(ticker: string): string {
  return `https://www.tradingview.com/chart/?symbol=${encodeURIComponent(ticker)}`;
}

function parseTicket(raw: unknown): DashboardTicket | null {
  if (!isRecord(raw)) {
    return null;
  }
  const levels = raw.levels;
  const confidence = raw.confidence;
  if (!isRecord(levels) || !isRecord(confidence)) {
    return null;
  }
  const ticker = typeof raw.ticker === "string" ? raw.ticker : null;
  const strategy = typeof raw.strategy === "string" ? raw.strategy : null;
  const conf = moneyStr(confidence.total);
  const buyStop = moneyStr(levels.buy_stop);
  const limit = moneyStr(levels.limit) ?? "";
  const stopLoss = moneyStr(levels.stop_loss);
  const t1 = moneyStr(levels.t1);
  const t2 = moneyStr(levels.t2);
  const rewardToRisk = moneyStr(levels.reward_to_risk);
  const pivot = moneyStr(raw.pivot) ?? "";
  const catalyst = typeof raw.catalyst === "string" ? raw.catalyst : "";
  if (
    ticker === null ||
    strategy === null ||
    conf === null ||
    buyStop === null ||
    stopLoss === null ||
    t1 === null ||
    t2 === null ||
    rewardToRisk === null
  ) {
    return null;
  }
  const headlines: DashboardHeadline[] = [];
  if (Array.isArray(raw.headlines)) {
    for (const item of raw.headlines) {
      if (isRecord(item) && typeof item.text === "string") {
        headlines.push({
          text: item.text,
          url: typeof item.url === "string" ? item.url : "",
        });
      }
    }
  }
  const checklist: string[] = [];
  if (Array.isArray(raw.checklist)) {
    for (const item of raw.checklist) {
      if (isRecord(item) && typeof item.name === "string") {
        const ok = item.ok === true ? "✓" : "✗";
        checklist.push(`${ok} ${item.name}`);
      }
    }
  }
  return {
    ticker,
    strategy,
    confidence: conf,
    buyStop,
    limit,
    stopLoss,
    t1,
    t2,
    rewardToRisk,
    pivot,
    catalyst,
    headline: headlines[0]?.text ?? "",
    headlines,
    checklist,
    chartUrl: tradingViewUrl(ticker),
  };
}

function parsePosition(raw: unknown): DashboardPosition | null {
  if (!isRecord(raw)) {
    return null;
  }
  if (typeof raw.ticker !== "string" || typeof raw.qty !== "number") {
    return null;
  }
  const stop = moneyStr(raw.stop);
  if (stop === null) {
    return null;
  }
  return {
    ticker: raw.ticker,
    qty: raw.qty,
    stop,
    chartUrl: tradingViewUrl(raw.ticker),
  };
}

function parseAction(raw: unknown): DashboardAction | null {
  if (!isRecord(raw)) {
    return null;
  }
  if (
    typeof raw.ticker !== "string" ||
    typeof raw.rule !== "string" ||
    typeof raw.approval !== "string"
  ) {
    return null;
  }
  const level = typeof raw.level === "string" ? raw.level : null;
  if (level === null) {
    return null;
  }
  return { ticker: raw.ticker, rule: raw.rule, approval: raw.approval, level };
}

function validateReport(report: unknown): DashboardView | null {
  if (!isRecord(report)) {
    return null;
  }
  if (report.schema_version !== 1) {
    return null;
  }
  const date = typeof report.date === "string" ? report.date : null;
  const breadth50 = moneyStr(report.breadth50);
  const level = typeof report.level === "string" ? report.level : null;
  const uptrendRatio =
    report.uptrend_ratio === null ? "—" : moneyStr(report.uptrend_ratio);
  const indexTrend = typeof report.index_trend === "string" ? report.index_trend : null;
  const openRisk = moneyStr(report.open_risk);
  const riskBudget = moneyStr(report.risk_budget);
  if (
    date === null ||
    breadth50 === null ||
    level === null ||
    uptrendRatio === null ||
    indexTrend === null ||
    openRisk === null ||
    riskBudget === null
  ) {
    return null;
  }
  if (!Array.isArray(report.tickets) || !Array.isArray(report.positions) || !Array.isArray(report.actions)) {
    return null;
  }
  const tickets: DashboardTicket[] = [];
  for (const item of report.tickets) {
    const ticket = parseTicket(item);
    if (ticket === null) {
      return null;
    }
    tickets.push(ticket);
  }
  const positions: DashboardPosition[] = [];
  for (const item of report.positions) {
    const position = parsePosition(item);
    if (position === null) {
      return null;
    }
    positions.push(position);
  }
  const actions: DashboardAction[] = [];
  for (const item of report.actions) {
    const action = parseAction(item);
    if (action === null) {
      return null;
    }
    actions.push(action);
  }
  const ticketLabel = tickets.length === 1 ? "1 ticket" : `${tickets.length} tickets`;
  const actionLabel = actions.length === 1 ? "1 action" : `${actions.length} actions`;
  return {
    state: "ready",
    date,
    breadth50,
    level,
    uptrendRatio,
    indexTrend,
    openRisk,
    riskBudget,
    statusLine: `Act now: ${ticketLabel} · ${actionLabel}`,
    tickets,
    positions,
    actions,
  };
}

function errorMessage(
  reason: "auth" | "network" | "http" | "parse" | "size" | undefined,
  detail?: string,
): string {
  const suffix = detail && detail.length > 0 ? ` (${detail})` : "";
  if (reason === "auth") {
    return `GitHub blocked reading reports. Paste the PAT that curls 200 into the Cloudflare Worker secret DASHBOARD_GITHUB_TOKEN (no quotes, no “Bearer”), then hard-refresh.${suffix}`;
  }
  if (reason === "network") {
    return "Could not reach GitHub for tonight’s report. Try again in a minute.";
  }
  if (reason === "size") {
    return "Report file is too large to display.";
  }
  if (reason === "parse") {
    return "Report file on the state branch is not valid JSON.";
  }
  if (reason === "http") {
    return `GitHub returned an unexpected status for the report.${suffix}`;
  }
  return "Report unavailable";
}

export function buildDashboardView(input: DashboardInput): DashboardView {
  if (input.kind === "missing") {
    return {
      state: "empty",
      sessionDate: input.sessionDate,
      message: "No scan tonight",
    };
  }
  if (input.kind === "fetch_error") {
    return { state: "error", message: errorMessage(input.reason, input.detail) };
  }
  const ready = validateReport(input.report);
  if (ready === null) {
    return {
      state: "error",
      message: "Report on the state branch failed validation (schema or fields).",
    };
  }
  return ready;
}
