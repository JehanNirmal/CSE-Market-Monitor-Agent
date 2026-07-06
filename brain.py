"""Claude API calls. Invoked ONLY when a rule triggers or new matching headlines exist.

Cost control:
  - claude-haiku-4-5   : batched headline relevance check (one call per cycle)
  - claude-sonnet-4-6  : anomaly interpretation + daily brief
"""

import json
import logging

import anthropic

log = logging.getLogger("brain")

HAIKU = "claude-haiku-4-5"
SONNET = "claude-sonnet-4-6"

_client = None


def _get_client():
    global _client
    if _client is None:
        _client = anthropic.Anthropic()
    return _client


def _text(response) -> str:
    return "".join(b.text for b in response.content if b.type == "text").strip()


def check_headlines(headlines: list[dict], portfolio: list[dict]) -> list[dict]:
    """One batched haiku call for ALL new matching headlines this cycle.

    Returns [{headline, relevant, ticker_impact, one_line}] — only relevant ones.
    """
    if not headlines:
        return []
    holdings = ", ".join(f"{p['symbol']} ({p['name']})" for p in portfolio)
    numbered = "\n".join(f"{i + 1}. {h['title']}" for i, h in enumerate(headlines))
    prompt = (
        f"My Colombo Stock Exchange portfolio: {holdings}.\n"
        f"For each headline below, judge if it is materially relevant to my holdings "
        f"or the Sri Lankan market/macro backdrop.\n\n{numbered}\n\n"
        'Reply with ONLY a JSON array, one object per headline, in order: '
        '[{"headline": "...", "relevant": true/false, "ticker_impact": "SYMBOL or MARKET or null", '
        '"one_line": "why it matters, one sentence"}]'
    )
    try:
        resp = _get_client().messages.create(
            model=HAIKU,
            max_tokens=500,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = _text(resp)
        if raw.startswith("```"):
            raw = raw.strip("`").removeprefix("json").strip()
        results = json.loads(raw)
        return [r for r in results if isinstance(r, dict) and r.get("relevant")]
    except Exception as e:
        log.error("Headline relevance check failed: %s", e)
        return []


def interpret_anomaly(anomaly: dict, sessions: list[dict], headlines: list[dict]) -> str:
    """One sonnet call per triggered anomaly. Returns a short read ('' on failure)."""
    history = "\n".join(
        f"{s['trade_date']}: price {s.get('price')}, change {s.get('change_pct')}%, "
        f"volume {s.get('vol')}"
        for s in sessions
    ) or "no history yet"
    news = "\n".join(f"- {h['title']}" for h in headlines) or "none"
    prompt = (
        f"Colombo Stock Exchange anomaly on {anomaly['symbol']}: {anomaly['fact']}\n\n"
        f"Last sessions:\n{history}\n\nToday's related headlines:\n{news}\n\n"
        "In 3 sentences max: what most likely explains this and what should a "
        "long-term retail holder watch for?"
    )
    try:
        resp = _get_client().messages.create(
            model=SONNET,
            max_tokens=300,
            messages=[{"role": "user", "content": prompt}],
        )
        return _text(resp)
    except Exception as e:
        log.error("Anomaly interpretation failed: %s", e)
        return ""


def daily_brief(pnl_lines: list[str], aspi: dict | None, alerts: list[dict]) -> str:
    """One sonnet call for the end-of-day summary. Returns brief text ('' on failure)."""
    pnl = "\n".join(pnl_lines) or "no price data"
    alert_lines = "\n".join(
        f"- [{a['kind']}] {a.get('symbol') or ''}: {a['message']}" for a in alerts
    ) or "none"
    aspi_line = (
        f"ASPI {aspi['value']:.2f} ({aspi['change_pct']:+.2f}%)" if aspi else "ASPI unavailable"
    )
    prompt = (
        f"End-of-day brief for my Colombo Stock Exchange portfolio.\n\n"
        f"Market: {aspi_line}\n\nPositions (symbol, last price, avg cost, P&L%):\n{pnl}\n\n"
        f"Today's alerts:\n{alert_lines}\n\n"
        "Write a concise daily brief: 1) portfolio P&L table, 2) what mattered today, "
        "3) 2-3 watch items for tomorrow. Plain text, telegram-friendly, no markdown tables."
    )
    try:
        resp = _get_client().messages.create(
            model=SONNET,
            max_tokens=800,
            messages=[{"role": "user", "content": prompt}],
        )
        return _text(resp)
    except Exception as e:
        log.error("Daily brief failed: %s", e)
        return ""
