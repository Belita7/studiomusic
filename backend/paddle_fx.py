"""Daily Standard Bank Angola FX quotes and safe Paddle subscription repricing.

The worker is deliberately fail-closed: an unavailable, stale, ambiguous, or
out-of-range bank quote never changes a Paddle subscription.
"""
from __future__ import annotations

import logging
import os
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from html.parser import HTMLParser
from typing import Optional
from zoneinfo import ZoneInfo

import requests

logger = logging.getLogger("studiomusic.paddle_fx")
STANDARD_BANK_URL = os.getenv("STANDARD_BANK_RATES_URL", "https://www.standardbank.co.ao/angola/pt/particulares").strip()
USER_AGENT = "Mozilla/5.0 (compatible; StudioMusic.AI/1.0; FX rate reader)"
MAX_RATE_AGE_HOURS = 72
MIN_RATE = Decimal("100")
MAX_RATE = Decimal("5000")
MAX_RATE_AGE_DAYS = 1


class _PageText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.row = []
        self.rows = []
        self.in_cell = False

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        elif tag in ("td", "th"):
            self.in_cell = True
        elif tag in ("script", "style"):
            self.in_cell = False

    def handle_endtag(self, tag):
        if tag in ("td", "th"):
            self.in_cell = False
        elif tag == "tr" and self.row:
            self.rows.append(" | ".join(self.row))

    def handle_data(self, data):
        value = " ".join(data.split())
        if not value:
            return
        self.parts.append(value)
        if self.in_cell:
            self.row.append(value)


def _parse_date(text: str) -> Optional[date]:
    patterns = (
        r"(?<!\d)(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?!\d)",
        r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](\d{4})(?!\d)",
    )
    for pattern in patterns:
        match = re.search(pattern, text)
        if not match:
            continue
        a, b, c = map(int, match.groups())
        try:
            if pattern.startswith("(?<!\\d)(\\d{4})"):
                return date(a, b, c)
            return date(c, b, a)
        except ValueError:
            continue
    return None


def _decimal_candidates(text: str) -> list[Decimal]:
    values = []
    for raw in re.findall(r"(?<![\w])\d{1,3}(?:[ .]\d{3})*(?:,\d{1,4}|\.\d{1,4})?", text):
        normalized = raw.replace(" ", "").replace(".", "").replace(",", ".")
        try:
            value = Decimal(normalized)
        except Exception:
            continue
        if MIN_RATE <= value <= MAX_RATE:
            values.append(value)
    return values


def _bank_rate_values(text: str) -> list[Decimal]:
    """Read decimal FX values only; ignore dates and clock components."""
    values = []
    for raw in re.findall(r"(?<![\w])\d{1,4}[.,]\d{1,4}(?![\w])", text):
        try:
            value = Decimal(raw.replace(",", "."))
        except Exception:
            continue
        if MIN_RATE <= value <= MAX_RATE:
            values.append(value)
    return values


def parse_standard_bank_usd_rate(html: str, today: Optional[date] = None) -> dict:
    """Extract the USD/AOA selling rate and source timestamp from Standard Bank."""
    parser = _PageText()
    parser.feed(html)
    page_text = " ".join(parser.parts)
    matching_rows = list(dict.fromkeys(
        row for row in parser.rows
        if re.search(r"USD\s*/\s*AOA|Dollar\s+US|D[oó]lar\s+US", row, re.I)
    ))

    rate_value = None
    timestamp_text = None
    if len(matching_rows) == 1:
        row = matching_rows[0]
        values = _bank_rate_values(row)
        timestamp_match = re.search(
            r"(20\d{2}-\d{2}-\d{2})\s*\((\d{2}:\d{2}:\d{2})\)",
            row,
        )
        if len(values) >= 2 and timestamp_match:
            rate_value = values[-1]
            timestamp_text = f"{timestamp_match.group(1)} {timestamp_match.group(2)}"
    elif len(matching_rows) > 1:
        raise ValueError("A página do Standard Bank contém várias linhas USD/AOA.")

    # Some Standard Bank pages render the FX widget outside HTML table rows.
    # The personal-banking page exposes its sell quote as:
    # USD/AOA 964.445 2026-12-22 (08:10:02)
    if rate_value is None:
        single_quote = re.search(
            r"USD\s*/\s*AOA\s+([0-9]{2,4}[.,][0-9]{1,4})\s+"
            r"(20\d{2}-\d{2}-\d{2})\s*\((\d{2}:\d{2}:\d{2})\)",
            page_text,
            re.I,
        )
        if single_quote:
            rate_value = Decimal(single_quote.group(1).replace(",", "."))
            timestamp_text = f"{single_quote.group(2)} {single_quote.group(3)}"

    if rate_value is None or timestamp_text is None:
        # Fail closed; include no page contents in the exception/log output.
        raise ValueError("A página do Standard Bank não expôs uma cotação USD/AOA de venda com data/hora.")

    try:
        bank_timestamp = datetime.strptime(
            timestamp_text, "%Y-%m-%d %H:%M:%S"
        ).replace(tzinfo=ZoneInfo("Africa/Luanda"))
    except ValueError as exc:
        raise ValueError("Data/hora da cotação do Standard Bank inválida.") from exc

    now = datetime.now(ZoneInfo("Africa/Luanda"))
    age_hours = (now - bank_timestamp).total_seconds() / 3600
    if age_hours < -1 or age_hours > MAX_RATE_AGE_HOURS:
        raise ValueError("A cotação USD/AOA do Standard Bank está desactualizada ou tem data futura.")

    rate = rate_value.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
    if rate < MIN_RATE or rate > MAX_RATE:
        raise ValueError("A taxa USD/AOA do Standard Bank está fora dos limites permitidos.")
    return {
        "currency": "USD",
        "rate_aoa": rate,
        "rate_date": bank_timestamp.date().isoformat(),
        "source_published_date": bank_timestamp.date().isoformat(),
        "observed_at": now.isoformat(),
        "source_rate_timestamp": bank_timestamp.isoformat(),
        "date_basis": "standard_bank_timestamp",
        "source_url": STANDARD_BANK_URL,
    }


def fetch_standard_bank_usd_rate(session=requests) -> dict:
    response = session.get(
        STANDARD_BANK_URL,
        headers={"User-Agent": USER_AGENT, "Accept": "text/html"},
        timeout=(8, 20),
    )
    response.raise_for_status()
    if "text/html" not in response.headers.get("Content-Type", "").lower():
        raise ValueError("O endereço do Standard Bank não devolveu HTML.")
    try:
        return parse_standard_bank_usd_rate(response.text)
    except ValueError as exc:
        scripts = re.findall(r'<script[^>]+src=["\\']([^"\\']+)', response.text, re.I)
        title = re.search(r'<title[^>]*>(.*?)</title>', response.text, re.I | re.S)
        markers = {}
        lowered = response.text.lower()
        for marker in ("usd", "forex", "exchange", "currency", "rate", "api"):
            index = lowered.find(marker)
            markers[marker] = response.text[max(0, index - 100):index + 220] if index >= 0 else None
        raise ValueError(
            f"{exc} Diagnóstico HTML: bytes={len(response.text)}, "
            f"title={(title.group(1).strip() if title else None)!r}, "
            f"scripts={scripts[:12]!r}, markers={markers!r}"
        ) from exc


def ensure_paddle_fx_schema(get_connection):
    with get_connection() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS paddle_fx_rates (
                rate_date DATE PRIMARY KEY,
                currency TEXT NOT NULL CHECK (currency = 'USD'),
                rate_aoa NUMERIC(12,3) NOT NULL CHECK (rate_aoa > 0),
                source_url TEXT NOT NULL,
                fetched_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                observed_at TIMESTAMPTZ,
                source_published_date DATE
            )
        """)
        connection.execute("ALTER TABLE paddle_fx_rates ADD COLUMN IF NOT EXISTS observed_at TIMESTAMPTZ")
        connection.execute("ALTER TABLE paddle_fx_rates ADD COLUMN IF NOT EXISTS source_published_date DATE")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS paddle_renewal_quotes (
                id BIGSERIAL PRIMARY KEY,
                provider_subscription_id TEXT NOT NULL,
                plan_id BIGINT NOT NULL REFERENCES plans(id),
                billing_period_start TEXT NOT NULL,
                billing_period_end TEXT NOT NULL,
                amount_aoa NUMERIC(12,2) NOT NULL,
                rate_aoa NUMERIC(12,3) NOT NULL,
                rate_date DATE NOT NULL REFERENCES paddle_fx_rates(rate_date),
                amount_usd NUMERIC(12,2) NOT NULL,
                paddle_price_id TEXT,
                status TEXT NOT NULL DEFAULT 'prepared'
                    CHECK (status IN ('prepared','applied','paid','failed')),
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                UNIQUE(provider_subscription_id, billing_period_start)
            )
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_paddle_renewal_quotes_status
            ON paddle_renewal_quotes(status, billing_period_end)
        """)


def save_standard_bank_rate(get_connection, quote: dict) -> None:
    with get_connection() as connection:
        connection.execute("""
            INSERT INTO paddle_fx_rates(rate_date, currency, rate_aoa, source_url, observed_at, source_published_date)
            VALUES (?, 'USD', ?, ?, ?, ?)
            ON CONFLICT (rate_date) DO UPDATE
            SET rate_aoa = EXCLUDED.rate_aoa,
                source_url = EXCLUDED.source_url,
                observed_at = EXCLUDED.observed_at,
                source_published_date = EXCLUDED.source_published_date,
                fetched_at = NOW()
        """, (quote["rate_date"], str(quote["rate_aoa"]), quote["source_url"],
              quote.get("observed_at"), quote.get("source_published_date")))


def amount_usd_for_plan(amount_aoa: Decimal, rate_aoa: Decimal) -> Decimal:
    if amount_aoa <= 0 or rate_aoa < MIN_RATE or rate_aoa > MAX_RATE:
        raise ValueError("Valor AOA ou taxa cambial fora dos limites permitidos.")
    return (amount_aoa / rate_aoa).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _paddle_request(method: str, path: str, payload=None) -> dict:
    api_key = os.getenv("PADDLE_API_KEY", "").strip()
    env = os.getenv("PADDLE_ENV", "sandbox").strip().lower()
    if not api_key:
        raise RuntimeError("PADDLE_API_KEY não configurada.")
    if env not in {"live", "production", "sandbox"}:
        raise RuntimeError("PADDLE_ENV deve ser sandbox ou live.")
    base = "https://sandbox-api.paddle.com" if env == "sandbox" else "https://api.paddle.com"
    response = requests.request(
        method, base + path,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json=payload, timeout=(8, 25),
    )
    response.raise_for_status()
    body = response.json()
    if not isinstance(body, dict) or not isinstance(body.get("data"), dict):
        raise ValueError("Resposta inesperada da API Paddle.")
    return body["data"]


def _next_period_end(start: datetime, cycle: dict) -> datetime:
    interval = str(cycle.get("interval") or "month").lower()
    frequency = int(cycle.get("frequency") or 1)
    if frequency < 1 or frequency > 24:
        raise ValueError("Ciclo de facturação Paddle inválido.")
    if interval == "day":
        return start + timedelta(days=frequency)
    if interval == "week":
        return start + timedelta(weeks=frequency)
    if interval == "month":
        month_index = start.year * 12 + (start.month - 1) + frequency
        year, month0 = divmod(month_index, 12)
        month = month0 + 1
        import calendar
        day = min(start.day, calendar.monthrange(year, month)[1])
        return start.replace(year=year, month=month, day=day)
    if interval == "year":
        import calendar
        year = start.year + frequency
        day = min(start.day, calendar.monthrange(year, start.month)[1])
        return start.replace(year=year, day=day)
    raise ValueError("Intervalo de facturação Paddle não suportado.")


def fetch_paddle_subscription(subscription_id: str) -> dict:
    return _paddle_request("GET", f"/subscriptions/{subscription_id}")


def update_subscription_for_next_period(
    subscription: dict, plan: dict, rate: dict, get_connection
) -> dict:
    subscription_id = subscription.get("provider_subscription_id")
    if not subscription_id:
        raise ValueError("Subscrição sem identificador Paddle.")
    live = fetch_paddle_subscription(subscription_id)
    if live.get("status") != "active":
        return {"skipped": True, "reason": "subscrição Paddle não está activa"}
    next_billed_at = live.get("next_billed_at") or subscription.get("next_billing_at")
    if not next_billed_at:
        raise ValueError("Paddle não devolveu a data da próxima renovação.")
    due = datetime.fromisoformat(str(next_billed_at).replace("Z", "+00:00"))
    now = datetime.now(timezone.utc)
    if due.tzinfo is None:
        due = due.replace(tzinfo=timezone.utc)
    seconds = (due - now).total_seconds()
    if seconds <= 1800 or seconds > 36 * 3600:
        return {"skipped": True, "reason": "fora da janela segura de actualização"}
    if not subscription.get("next_billing_at"):
        with get_connection() as connection:
            connection.execute("""
                UPDATE subscriptions SET next_billing_at=?, updated_at=?
                WHERE provider_subscription_id=? AND billing_provider='paddle'
            """, (str(next_billed_at), datetime.utcnow().isoformat(), subscription_id))
    items = live.get("items") or []
    if len(items) != 1 or not items[0].get("price", {}).get("product_id"):
        raise ValueError("A subscrição não tem exactamente um item recorrente identificável; alteração recusada.")
    period_start = live.get("next_billed_at") or next_billed_at
    # A renewed period starts at next_billed_at; the cycle from the current
    # Paddle price determines its exact end date.
    period_start_dt = datetime.fromisoformat(str(period_start).replace("Z", "+00:00"))
    billing_cycle = (items[0].get("price") or {}).get("billing_cycle") or {"interval": "month", "frequency": 1}
    period_end = _next_period_end(period_start_dt, billing_cycle).isoformat()

    amount_aoa = Decimal(str(plan["price"]))
    rate_aoa = Decimal(str(rate["rate_aoa"]))
    amount_usd = amount_usd_for_plan(amount_aoa, rate_aoa)
    item = items[0]
    product_id = item["price"]["product_id"]
    quantity = int(item.get("quantity") or 1)
    if quantity != 1:
        raise ValueError("A subscrição tem quantidade diferente de 1; alteração automática recusada.")
    payload = {
        "items": [{
            "quantity": quantity,
            "price": {
                "description": f"StudioMusic.AI {plan['code']} — renovação",
                "product_id": product_id,
                "billing_cycle": item["price"].get("billing_cycle") or {"interval": "month", "frequency": 1},
                "tax_mode": item["price"].get("tax_mode") or "account_setting",
                "unit_price": {"amount": str(int(amount_usd * 100)), "currency_code": "USD"},
            },
        }],
        "proration_billing_mode": "do_not_bill",
    }
    # Persist the expected amount before making the remote mutation. If the
    # Paddle PATCH fails, the quote remains prepared and can safely be retried.
    with get_connection() as connection:
        connection.execute("""
            INSERT INTO paddle_renewal_quotes(
                provider_subscription_id, plan_id, billing_period_start,
                billing_period_end, amount_aoa, rate_aoa, rate_date, amount_usd, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'prepared')
            ON CONFLICT(provider_subscription_id, billing_period_start) DO UPDATE
            SET amount_aoa=EXCLUDED.amount_aoa, rate_aoa=EXCLUDED.rate_aoa,
                rate_date=EXCLUDED.rate_date, amount_usd=EXCLUDED.amount_usd,
                status='prepared', updated_at=NOW()
        """, (
            subscription_id, plan["id"], str(period_start), str(period_end),
            str(amount_aoa), str(rate_aoa), rate["rate_date"], str(amount_usd),
        ))
    updated = _paddle_request("PATCH", f"/subscriptions/{subscription_id}", payload)
    with get_connection() as connection:
        connection.execute("""
            UPDATE paddle_renewal_quotes
            SET status='applied', updated_at=NOW()
            WHERE provider_subscription_id=? AND billing_period_start=?
        """, (subscription_id, str(period_start)))
    return {"subscription_id": subscription_id, "amount_aoa": str(amount_aoa),
            "amount_usd": str(amount_usd), "rate_aoa": str(rate_aoa),
            "rate_date": rate["rate_date"], "paddle_status": updated.get("status")}


def run_daily_paddle_fx_job(get_connection) -> dict:
    """Fetch Standard Bank once and reprice eligible Paddle renewals; never use stale FX."""
    rate = fetch_standard_bank_usd_rate()
    save_standard_bank_rate(get_connection, rate)
    updated, skipped, errors = [], [], []
    with get_connection() as connection:
        rows = connection.execute("""
            SELECT s.*, p.code AS plan_code, p.price AS plan_price
            FROM subscriptions s
            JOIN plans p ON p.id=s.plan_id
            WHERE s.billing_provider='paddle'
              AND s.provider_subscription_id IS NOT NULL
              AND s.status='active'
              AND COALESCE(s.cancel_at_period_end, 0)=0
              AND (NULLIF(BTRIM(s.next_billing_at), '') IS NULL OR NULLIF(BTRIM(s.next_billing_at), '')::timestamptz <= NOW() + INTERVAL '36 hours')
              AND p.code IN ('starter','basic','premium')
            ORDER BY s.next_billing_at
        """).fetchall()
    for row in rows:
        try:
            result = update_subscription_for_next_period(
                dict(row),
                {"id": row["plan_id"], "code": row["plan_code"], "price": row["plan_price"]},
                rate, get_connection,
            )
            (skipped if result.get("skipped") else updated).append(result)
        except Exception as exc:
            logger.exception("Falha ao actualizar renovação Paddle %s", row["provider_subscription_id"])
            errors.append({"subscription_id": row["provider_subscription_id"], "error": str(exc)[:300]})
    return {"rate": str(rate["rate_aoa"]), "rate_date": rate["rate_date"],
            "updated": updated, "skipped": skipped, "errors": errors}


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser(description="StudioMusic.AI — Paddle/Standard Bank FX worker")
    parser.add_argument(
        "--check-standard-bank",
        action="store_true",
        help="Lê e valida a taxa indicativa do Standard Bank sem tocar na base de dados nem no Paddle.",
    )
    args = parser.parse_args()

    if args.check_standard_bank:
        # Diagnóstico seguro para executar no Render antes de activar o cron.
        quote = fetch_standard_bank_usd_rate()
        print(json.dumps({
            "ok": True,
            "source": quote["source_url"],
            "currency": quote["currency"],
            "rate_aoa": str(quote["rate_aoa"]),
            "rate_date": quote["rate_date"],
            "source_published_date": quote.get("source_published_date"),
            "observed_at": quote.get("observed_at"),
            "date_basis": quote.get("date_basis"),
            "mode": "read-only",
        }, ensure_ascii=False))
    else:
        from database import get_connection, init_database, migrate_international_billing
        init_database()
        migrate_international_billing()
        ensure_paddle_fx_schema(get_connection)
        result = run_daily_paddle_fx_job(get_connection)
        print(json.dumps(result, ensure_ascii=False, default=str))
