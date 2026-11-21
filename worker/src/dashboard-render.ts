/**
 * Night-desk HTML from a DashboardView (escaped text only; no JS — use <details>).
 */

import { escapeHtml } from "./dashboard.ts";
import type { DashboardTicket, DashboardView } from "./dashboard-view.ts";

const STYLES = `
:root { color-scheme: dark; --bg:#0c1118; --ink:#e8eef7; --muted:#8b9bb4; --line:#243044; --accent:#7eb8ff; }
* { box-sizing: border-box; }
body {
  margin: 0; min-height: 100vh; color: var(--ink);
  font-family: "Iowan Old Style", "Palatino Linotype", Palatino, Georgia, serif;
  background:
    radial-gradient(1200px 600px at 10% -10%, #1a2a44 0%, transparent 55%),
    radial-gradient(900px 500px at 90% 0%, #152033 0%, transparent 50%),
    var(--bg);
}
main { max-width: 48rem; margin: 0 auto; padding: 3.25rem 1.5rem 4rem; }
.brand { font-size: 0.75rem; letter-spacing: 0.28em; text-transform: uppercase; color: var(--accent); margin: 0; }
h1 { font-weight: 400; font-size: 2rem; margin: 0.7rem 0 1.25rem; }
.strip {
  display: flex; flex-wrap: wrap; gap: 0.65rem 1.25rem;
  font-variant-numeric: tabular-nums; font-size: 0.95rem; color: var(--muted);
  border-top: 1px solid var(--line); border-bottom: 1px solid var(--line);
  padding: 0.85rem 0; margin-bottom: 1rem;
}
.strip strong { color: var(--ink); font-weight: 500; }
.status { font-size: 1.05rem; margin: 0 0 1.75rem; }
h2 { font-size: 0.8rem; letter-spacing: 0.18em; text-transform: uppercase; color: var(--muted); font-weight: 500; margin: 2rem 0 0.75rem; }
table { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; font-size: 0.95rem; }
th { text-align: left; color: var(--muted); font-weight: 500; padding: 0.35rem 0.5rem 0.5rem 0; border-bottom: 1px solid var(--line); }
td { padding: 0.55rem 0.5rem 0.55rem 0; border-bottom: 1px solid var(--line); vertical-align: top; }
.muted { color: var(--muted); }
a { color: var(--accent); }
.ticket {
  border-bottom: 1px solid var(--line);
  padding: 0.85rem 0;
}
.ticket summary {
  cursor: pointer; list-style: none; display: flex; flex-wrap: wrap; gap: 0.5rem 1.25rem;
  align-items: baseline; font-variant-numeric: tabular-nums;
}
.ticket summary::-webkit-details-marker { display: none; }
.ticket summary .sym { font-size: 1.15rem; min-width: 4rem; }
.ticket .detail {
  margin-top: 0.85rem; padding: 0.85rem 0 0.25rem;
  border-top: 1px dashed var(--line); color: var(--muted); font-size: 0.95rem;
}
.ticket .detail dl { display: grid; grid-template-columns: 7rem 1fr; gap: 0.35rem 0.75rem; margin: 0 0 0.75rem; }
.ticket .detail dt { color: var(--muted); }
.ticket .detail dd { margin: 0; color: var(--ink); }
.ticket ul { margin: 0.35rem 0 0.75rem; padding-left: 1.1rem; }
`;

function shell(body: string): string {
  return `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>Heman · Night desk</title>
<style>${STYLES}</style>
</head>
<body>
<main>
<p class="brand">Heman</p>
${body}
</main>
</body>
</html>`;
}

function renderTicket(t: DashboardTicket): string {
  const headlines =
    t.headlines.length === 0
      ? `<p class="muted">No headlines</p>`
      : `<ul>${t.headlines
          .map((h) => {
            const label = escapeHtml(h.text);
            if (h.url) {
              return `<li><a href="${escapeHtml(h.url)}" rel="noopener noreferrer" target="_blank">${label}</a></li>`;
            }
            return `<li>${label}</li>`;
          })
          .join("")}</ul>`;
  const checks =
    t.checklist.length === 0
      ? ""
      : `<p>Checklist</p><ul>${t.checklist.map((c) => `<li>${escapeHtml(c)}</li>`).join("")}</ul>`;
  return `<details class="ticket">
<summary>
  <span class="sym"><strong>${escapeHtml(t.ticker)}</strong></span>
  <span class="muted">${escapeHtml(t.strategy)} · conf ${escapeHtml(t.confidence)}</span>
  <span>Buy ${escapeHtml(t.buyStop)}</span>
  <span>Stop ${escapeHtml(t.stopLoss)}</span>
  <span>T1 ${escapeHtml(t.t1)}</span>
  <span>R:R ${escapeHtml(t.rewardToRisk)}</span>
</summary>
<div class="detail">
  <dl>
    <dt>Pivot</dt><dd>${escapeHtml(t.pivot || "—")}</dd>
    <dt>Limit</dt><dd>${escapeHtml(t.limit || "—")}</dd>
    <dt>Stop</dt><dd>${escapeHtml(t.stopLoss)}</dd>
    <dt>T1 / T2</dt><dd>${escapeHtml(t.t1)} / ${escapeHtml(t.t2)}</dd>
    <dt>Catalyst</dt><dd>${escapeHtml(t.catalyst || "—")}</dd>
  </dl>
  ${checks}
  <p>Headlines</p>
  ${headlines}
  <p><a href="${escapeHtml(t.chartUrl)}" rel="noopener noreferrer" target="_blank">Open chart on TradingView →</a></p>
</div>
</details>`;
}

export function renderDashboardHtml(view: DashboardView): string {
  if (view.state === "empty") {
    return shell(`
<h1>Night desk</h1>
<p class="muted" data-state="empty">${escapeHtml(view.message)} · ${escapeHtml(view.sessionDate)}</p>
`);
  }
  if (view.state === "error") {
    return shell(`
<h1>Night desk</h1>
<p class="muted" data-state="error">${escapeHtml(view.message)}</p>
`);
  }

  const tickets =
    view.tickets.length === 0
      ? `<p class="muted">None</p>`
      : view.tickets.map((t) => renderTicket(t)).join("");

  const positionRows = view.positions
    .map(
      (p) =>
        `<tr><td><a href="${escapeHtml(p.chartUrl)}" rel="noopener noreferrer" target="_blank">${escapeHtml(p.ticker)}</a></td><td>${escapeHtml(String(p.qty))}</td><td>${escapeHtml(p.stop)}</td></tr>`,
    )
    .join("");

  const actionRows = view.actions
    .map(
      (a) =>
        `<tr><td>${escapeHtml(a.ticker)}</td><td>${escapeHtml(a.rule)}</td><td>${escapeHtml(a.approval)}</td><td>${escapeHtml(a.level)}</td></tr>`,
    )
    .join("");

  return shell(`
<h1>Night desk</h1>
<div class="strip" data-date="${escapeHtml(view.date)}">
  <span><strong>${escapeHtml(view.date)}</strong></span>
  <span>Breadth <strong>${escapeHtml(view.breadth50)}</strong>%</span>
  <span>Level <strong>${escapeHtml(view.level)}</strong></span>
  <span>Uptrend <strong>${escapeHtml(view.uptrendRatio)}</strong>%</span>
  <span>QQQ <strong>${escapeHtml(view.indexTrend)}</strong></span>
  <span>Risk <strong>${escapeHtml(view.openRisk)}</strong> / ${escapeHtml(view.riskBudget)}</span>
</div>
<p class="status">${escapeHtml(view.statusLine)}</p>
<h2>Focus tickets</h2>
<p class="muted">Click a ticker to expand levels, catalyst, headlines, and chart.</p>
${tickets}
<h2>Positions</h2>
<table>
<thead><tr><th>Ticker</th><th>Qty</th><th>Stop</th></tr></thead>
<tbody>${positionRows || `<tr><td colspan="3" class="muted">None</td></tr>`}</tbody>
</table>
<h2>Actions</h2>
<table>
<thead><tr><th>Ticker</th><th>Rule</th><th>Approval</th><th>Level</th></tr></thead>
<tbody>${actionRows || `<tr><td colspan="4" class="muted">None</td></tr>`}</tbody>
</table>
`);
}

export function renderDashboardJson(view: DashboardView): string {
  return JSON.stringify(view);
}
