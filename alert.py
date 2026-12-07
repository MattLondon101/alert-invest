#!/usr/bin/env python3
"""Email when Treasury reports a new T-bill auction investment rate above threshold."""

from __future__ import annotations

import json
import os
import smtplib
import time
from datetime import date, timedelta
from email.message import EmailMessage
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parent
ENV_FILE = ROOT / ".env"
STATE_FILE = ROOT / ".alert_state.json"
TREASURY_API = (
    "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/"
    "v1/accounting/od/auctions_query"
)


def load_env() -> None:
    """Load simple KEY=VALUE settings from .env without external dependencies."""
    if not ENV_FILE.exists():
        raise RuntimeError(".env is missing. Copy the provided settings and configure it.")
    for raw_line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def get_config() -> tuple[list[str], int, float, str, str]:
    recipients = [e.strip() for e in os.environ.get("ALERT_EMAILS", "").split(",") if e.strip()]
    if not recipients:
        raise RuntimeError("Set at least one address in ALERT_EMAILS in .env")
    try:
        interval_minutes = int(os.environ.get("CHECK_INTERVAL_MINUTES", "60"))
        threshold = float(os.environ.get("YIELD_THRESHOLD", "4.3"))
    except ValueError as exc:
        raise RuntimeError("CHECK_INTERVAL_MINUTES and YIELD_THRESHOLD must be numbers") from exc
    if interval_minutes < 1:
        raise RuntimeError("CHECK_INTERVAL_MINUTES must be at least 1")
    gmail_user = os.environ.get("GMAIL_USER", "").strip()
    app_password = os.environ.get("GMAIL_APP_PASSWORD", "").replace(" ", "")
    if not gmail_user or not app_password:
        raise RuntimeError("Set GMAIL_USER and GMAIL_APP_PASSWORD in .env before starting")
    return recipients, interval_minutes, threshold, gmail_user, app_password


def load_state() -> set[str]:
    if not STATE_FILE.exists():
        return set()
    try:
        content = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        return set(content.get("alerted_cusips", []))
    except (OSError, json.JSONDecodeError, AttributeError):
        print("Warning: saved state is unreadable; starting with an empty alert history.")
        return set()


def save_state(alerted: set[str]) -> None:
    STATE_FILE.write_text(
        json.dumps({"alerted_cusips": sorted(alerted)}, indent=2) + "\n",
        encoding="utf-8",
    )


def fetch_recent_bills() -> list[dict[str, str]]:
    # Look back two weeks to allow for publication delays and missed runs.
    start = (date.today() - timedelta(days=14)).isoformat()
    params = {
        "fields": "cusip,security_type,security_term,auction_date,issue_date,maturity_date,high_investment_rate",
        "filter": f"security_type:eq:Bill,auction_date:gte:{start}",
        "sort": "-auction_date",
        "page[size]": "100",
    }
    request = Request(f"{TREASURY_API}?{urlencode(params)}", headers={"User-Agent": "treasury-bill-yield-alert/1.0"})
    with urlopen(request, timeout=30) as response:
        payload = json.load(response)
    return payload.get("data", [])


def send_email(gmail_user: str, app_password: str, recipients: list[str], bill: dict[str, str], rate: float) -> None:
    term = bill.get("security_term", "T-bill")
    subject = f"Treasury bill yield alert: {term} at {rate:.3f}%"
    text_body = (
        f"A new Treasury bill auction result is above your threshold.\n\n"
        f"Term: {term}\nAuction date: {bill.get('auction_date', 'unknown')}\n"
        f"Issue date: {bill.get('issue_date', 'unknown')}\nMaturity date: {bill.get('maturity_date', 'unknown')}\n"
        f"High investment rate: {rate:.3f}%\nCUSIP: {bill.get('cusip', 'unknown')}\n\n"
        "This is an auction result; availability and pricing at a broker may differ."
    )
    message = EmailMessage()
    message["From"] = gmail_user
    message["To"] = ", ".join(recipients)
    message["Subject"] = subject
    message.set_content(text_body)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as smtp:
        smtp.login(gmail_user, app_password)
        smtp.send_message(message, from_addr=gmail_user, to_addrs=recipients)


def check_once(config: tuple[list[str], int, float, str, str]) -> None:
    recipients, _, threshold, gmail_user, app_password = config
    bills = fetch_recent_bills()
    alerted = load_state()
    found = 0
    for bill in bills:
        cusip = bill.get("cusip", "")
        try:
            rate = float(bill.get("high_investment_rate", ""))
        except (TypeError, ValueError):
            continue
        if bill.get("security_type") != "Bill" or not cusip or rate <= threshold or cusip in alerted:
            continue
        send_email(gmail_user, app_password, recipients, bill, rate)
        alerted.add(cusip)
        save_state(alerted)
        found += 1
        print(f"Alert sent for {bill.get('security_term')} CUSIP {cusip}: {rate:.3f}%")
    if not found:
        print(f"{time.strftime('%Y-%m-%d %H:%M:%S')}: no new T-bill auction results above {threshold:.3f}%")


def main() -> None:
    load_env()
    config = get_config()
    interval_minutes = config[1]
    print(f"Checking Treasury bill auction results every {interval_minutes} minute(s). Press Ctrl+C to stop.")
    while True:
        try:
            check_once(config)
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError, smtplib.SMTPException, OSError) as exc:
            print(f"Check failed: {exc}")
        time.sleep(interval_minutes * 60)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Stopped.")
