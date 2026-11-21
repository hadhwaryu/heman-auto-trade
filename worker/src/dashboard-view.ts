/**
 * Pure report → view model for the night desk (no network).
 */

export type DashboardTicket = {
  ticker: string;
  strategy: string;
  confidence: string;
  buyStop: string;
  stopLoss: string;
  t1: string;
  t2: string;
  rewardToRisk: string;
  headline: string;
};

export type DashboardPosition = {
  ticker: string;
  qty: number;
  stop: string;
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
  | { kind: "fetch_error" };

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function moneyStr(value: unknown): string | null {
  return typeof value === "string" ? value : null;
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
  const stopLoss = moneyStr(levels.stop_loss);
  const t1 = moneyStr(levels.t1);
  const t2 = moneyStr(levels.t2);
  const rewardToRisk = moneyStr(levels.reward_to_risk);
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
  let headline = "";
  if (Array.isArray(raw.headlines) && raw.headlines.length > 0) {
    const first = raw.headlines[0];
    if (isRecord(first) && typeof first.text === "string") {
      headline = first.text;
    }
  }
  return {
    ticker,
    strategy,
    confidence: conf,
    buyStop,
    stopLoss,
    t1,
    t2,
    rewardToRisk,
    headline,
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
  return { ticker: raw.ticker, qty: raw.qty, stop };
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
    report.uptrend_ratio === null
      ? "—"
      : moneyStr(report.uptrend_ratio);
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

export function buildDashboardView(input: DashboardInput): DashboardView {
  if (input.kind === "missing") {
    return {
      state: "empty",
      sessionDate: input.sessionDate,
      message: "No scan tonight",
    };
  }
  if (input.kind === "fetch_error") {
    return { state: "error", message: "Report unavailable" };
  }
  const ready = validateReport(input.report);
  if (ready === null) {
    return { state: "error", message: "Report unavailable" };
  }
  return ready;
}
