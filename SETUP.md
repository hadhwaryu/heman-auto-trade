# SETUP.md: accounts, keys and handoff (all-cloud, nothing to install)

**Time:** about 60 minutes, once.

**Rules:**
- Every key goes into your **password manager** first, then into **GitHub secrets**.
- Never paste a key into a chat, email, document or code.
- Turn on 2FA everywhere it's offered.

---

## Step 1 · Create the accounts

| # | Account | Where | Save these (exact names) | Notes |
|---|---|---|---|---|
| 1 | GitHub | github.com | — (your login) | 2FA on |
| 2 | Alpaca **paper** | app.alpaca.markets → sign up → switch to the **Paper** account → generate API keys | `ALPACA_API_KEY_ID`, `ALPACA_API_SECRET_KEY` | **Paper keys only.** The secret is shown once. Set paper equity to the size you plan to trade (this becomes `account_size`) |
| 3 | Massive (formerly Polygon) | massive.com → log in → API keys | `MASSIVE_API_KEY` | Confirm the plan is **Stocks Starter** or higher |
| 4 | Finnhub | finnhub.io → register → dashboard | `FINNHUB_API_KEY` | Free tier |
| 5 | Anthropic API | console.anthropic.com → API keys | `ANTHROPIC_API_KEY` | Add $5 credit and **set a monthly spend limit (~$10)**. Separate from your Claude subscription |
| 6 | Telegram bot | Telegram → message **@BotFather** → `/newbot` | `TELEGRAM_BOT_TOKEN` | Then create two groups, **Scanner** and **Scanner Test**, and add the bot to both. Send `/start` in each group (bots in groups only see commands by default, so a plain "hi" won't be seen) |
| 7 | Cloudflare | dash.cloudflare.com → sign up → **API Tokens → Create token → "Edit Cloudflare Workers" template** | `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` (shown on the Workers overview page) | Free tier |

## Step 2 · Generate two random secrets
Use your password manager's generator: **64 characters, letters and digits only**.
- `APPROVAL_HMAC_SECRET`: signs the Approve buttons
- `TELEGRAM_WEBHOOK_SECRET`: proves webhook calls come from Telegram

## Step 3 · Create the repo
github.com → **New repository** → name `heman_scan_auto` → **Private** → add a README → Create.

## Step 4 · Create the Worker's GitHub token
GitHub → Settings → Developer settings → **Fine-grained tokens** → Generate:
- Repository access: **only** `heman_scan_auto`
- Permissions: **Contents: Read**, **Actions: Read and write**
- Expiration: 1 year (set a calendar reminder to rotate it)

Save it as `GH_DISPATCH_TOKEN`.

## Step 5 · Add the secrets to the repo
Repo → **Settings → Secrets and variables → Actions → New repository secret**. Add each one with the exact name:

```
MASSIVE_API_KEY
FINNHUB_API_KEY
ANTHROPIC_API_KEY
ALPACA_API_KEY_ID
ALPACA_API_SECRET_KEY
TELEGRAM_BOT_TOKEN
APPROVAL_HMAC_SECRET
TELEGRAM_WEBHOOK_SECRET
CLOUDFLARE_API_TOKEN
CLOUDFLARE_ACCOUNT_ID
GH_DISPATCH_TOKEN
```

`TELEGRAM_CHAT_ID` and `TELEGRAM_TEST_CHAT_ID` are added in Step 8.

The Worker's secrets are copied from these by the deploy workflow, so you enter each key only once.

## Step 6 · Add the handoff documents
Repo → **Add file → Upload files** → upload `SPEC.md`, `TASKS.md`, `CLAUDE.md`, `SETUP.md` (and `dry_run.py` from the Trading Strategies Project) → Commit to `main`.

## Step 7 · Start the agent
Open **Claude Code on the web** → connect GitHub → select `heman_scan_auto` → first message:

> Read CLAUDE.md, SPEC.md and TASKS.md. Start T0. Follow CLAUDE.md exactly, including the merge policy and test gates. Stop and ask if anything in the spec is unclear.

The agent works one task per PR. You'll get GitHub notifications for each REVIEW PR.

## Step 8 · After T0 merges: run the setup workflows
Repo → **Actions** tab → pick the workflow → **Run workflow**:
1. **setup-telegram-discover**: the job log lists both group chat IDs. Add them as secrets `TELEGRAM_CHAT_ID` (Scanner) and `TELEGRAM_TEST_CHAT_ID` (Scanner Test).
2. **setup-verify-apis**: confirms every key, the Massive plan and the Alpaca behaviors. The results arrive in **Scanner Test**. Share the summary in chat if anything fails.

## Step 9 · After T8 merges
Run **setup-deploy-worker**, then **setup-set-webhook**. Done when **Scanner Test** shows `✅ Setup complete`.

## Step 10 · After T12 merges
The replay runs, you review 20 alerts, and then the paper phase starts. Set up the T13 digest tasks in the Claude app.

---

## Cost summary
| Item | Monthly |
|---|---|
| Massive Stocks Starter | $29 (existing plan) |
| Anthropic API | ~$1–3 |
| GitHub, Alpaca paper, Finnhub, Cloudflare, Telegram | $0 |
| **Total** | **≈ $31** |

## If a key leaks
Revoke it at the provider, generate a new one, and update the GitHub secret. For `TELEGRAM_BOT_TOKEN`, use `/revoke` in @BotFather, then rerun **setup-deploy-worker** and **setup-set-webhook**.
