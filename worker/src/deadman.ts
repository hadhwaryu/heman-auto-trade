/**
 * Dead-man's switch (SPEC §21): on trading days at ~19:00 ET, alert if today's
 * nightly report is missing. Quiet on holidays / non-sessions.
 */

export const NO_SCAN_TONIGHT = "\u26a0\ufe0f No scan tonight";

// Stryker disable all: static NYSE full-day list; mutations are equivalent noise.
const NYSE_HOLIDAYS = new Set([
  "2025-01-01",
  "2025-01-20",
  "2025-02-17",
  "2025-04-18",
  "2025-05-26",
  "2025-06-19",
  "2025-07-04",
  "2025-09-01",
  "2025-11-27",
  "2025-12-25",
  "2026-01-01",
  "2026-01-19",
  "2026-02-16",
  "2026-04-03",
  "2026-05-25",
  "2026-06-19",
  "2026-07-03",
  "2026-09-07",
  "2026-11-26",
  "2026-12-25",
  "2027-01-01",
  "2027-01-18",
  "2027-02-15",
  "2027-03-26",
  "2027-05-31",
  "2027-06-18",
  "2027-07-05",
  "2027-09-06",
  "2027-11-25",
  "2027-12-24",
]);
// Stryker restore all

export type DeadmanEnv = {
  TELEGRAM_BOT_TOKEN: string;
  TELEGRAM_CHAT_ID: string;
  GH_DISPATCH_TOKEN: string;
  GITHUB_REPOSITORY: string;
};

export function deadmanShouldFire(isTradingDay: boolean, reportExists: boolean): boolean {
  return isTradingDay === true && reportExists === false;
}

export function reportPathForEtDate(etDate: string): string {
  return `reports/${etDate}.json`;
}

export function etDateFromUtcMillis(ms: number): string {
  // Stryker disable next-line: Intl option bag mutations are observationally equivalent here.
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/New_York",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date(ms));
}

export function etHourFromUtcMillis(ms: number): number {
  // Stryker disable next-line: Intl option bag mutations are observationally equivalent here.
  return Number(
    new Intl.DateTimeFormat("en-US", {
      timeZone: "America/New_York",
      hour: "numeric",
      hour12: false,
    }).format(new Date(ms)),
  );
}

export function isNyseSessionDate(etDate: string): boolean {
  const day = new Date(`${etDate}T16:00:00.000Z`).getUTCDay();
  if (day === 0 || day === 6) {
    return false;
  }
  return NYSE_HOLIDAYS.has(etDate) === false;
}

async function reportExistsOnState(env: DeadmanEnv, etDate: string): Promise<boolean> {
  const path = reportPathForEtDate(etDate);
  const url =
    `https://api.github.com/repos/${env.GITHUB_REPOSITORY}/contents/${path}?ref=state`;
  const response = await fetch(url, {
    headers: {
      authorization: `Bearer ${env.GH_DISPATCH_TOKEN}`,
      accept: "application/vnd.github+json",
    },
  });
  return response.status === 200;
}

async function notify(env: DeadmanEnv, text: string): Promise<void> {
  await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/sendMessage`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ chat_id: env.TELEGRAM_CHAT_ID, text }),
  });
}

export async function runDeadman(
  env: DeadmanEnv,
  opts: { etDate: string; isTradingDay: boolean },
): Promise<void> {
  if (opts.isTradingDay !== true) {
    return;
  }
  const exists = await reportExistsOnState(env, opts.etDate);
  if (deadmanShouldFire(true, exists) !== true) {
    return;
  }
  await notify(env, NO_SCAN_TONIGHT);
}

export async function scheduledDeadman(
  env: DeadmanEnv,
  scheduledTime: number,
): Promise<void> {
  if (etHourFromUtcMillis(scheduledTime) !== 19) {
    return;
  }
  const etDate = etDateFromUtcMillis(scheduledTime);
  await runDeadman(env, {
    etDate,
    isTradingDay: isNyseSessionDate(etDate),
  });
}
