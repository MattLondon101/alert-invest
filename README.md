# Treasury bill yield email alert

This small Python app checks the U.S. Treasury Fiscal Data auction results API and emails configured recipients when a newly reported T-bill auction's **high investment rate** is greater than the configured threshold. It remembers alerted CUSIPs in `.alert_state.json` so the same auction is not emailed repeatedly.

It checks auction results, not broker inventory or a live secondary-market quote. The Treasury data is public and does not require an API key. Email delivery uses Gmail SMTP with an app password.

## Setup

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/). `uv` will install and manage Python 3.10 or newer as needed. No Python packages are required.
2. Edit `.env` (already gitignored):
   - `ALERT_EMAILS`: one or more comma-separated recipient addresses.
   - `CHECK_INTERVAL_MINUTES`: how often to poll.
   - `YIELD_THRESHOLD`: percentage threshold, default `4.3`.
   - `GMAIL_USER`: the Gmail account that will send the alerts.
   - `GMAIL_APP_PASSWORD`: an app password for that account (Google requires 2-Step Verification to use app passwords).
3. Install/sync the project environment and start the checker:

```sh
uv sync
uv run python alert.py
```

The first check scans auction results from the previous 14 days and sends alerts for qualifying results it finds. Keep the process running (or run it under a process manager) for ongoing checks. The local state file is also gitignored.

## Data source

`https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/od/auctions_query`

The app reads `high_investment_rate` for records where `security_type` is `Bill`. Treasury auction results may be published after the auction, so this alert is not a prediction or a guarantee that a matching bill is currently available to purchase.
