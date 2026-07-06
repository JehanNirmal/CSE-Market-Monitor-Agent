"""Smoke test: runs a full monitor cycle + daily brief with Claude, Telegram,
CSE endpoints and RSS all mocked. No network, no API keys needed.

Usage: python smoke_test.py
"""

import os
import sys
import tempfile
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import brain
import db
import fetch_cse
import fetch_news
import monitor
import notify

FAILURES = []


def check(name, cond):
    print(f"{'PASS' if cond else 'FAIL'}: {name}")
    if not cond:
        FAILURES.append(name)


# --- mocks -------------------------------------------------------------------

SENT_MESSAGES = []

SNAPSHOTS = {
    # JKH: +4.1% move AND 5x volume AND near avg cost 20.73 -> 3 anomalies
    "JKH.N0000": {"symbol": "JKH.N0000", "price": 21.00, "change_pct": 4.1,
                  "volume": 5_000_000, "high": 21.2, "low": 20.1, "prev_close": 20.17},
    # quiet ticker -> no anomalies
    "RCL.N0000": {"symbol": "RCL.N0000", "price": 60.00, "change_pct": 0.4,
                  "volume": 100_000, "high": 60.5, "low": 59.5, "prev_close": 59.75},
    "SAMP.N0000": {"symbol": "SAMP.N0000", "price": 180.00, "change_pct": 0.1,
                   "volume": 50_000, "high": 181, "low": 179, "prev_close": 179.8},
    "VONE.N0000": {"symbol": "VONE.N0000", "price": 100.00, "change_pct": -0.5,
                   "volume": 20_000, "high": 101, "low": 99.5, "prev_close": 100.5},
}


def mock_fetch_company(symbol):
    return SNAPSHOTS.get(symbol)


def mock_fetch_aspi():
    return {"value": 15000.0, "change_pct": -2.5}  # triggers ASPI rule


def mock_fetch_announcements(symbols):
    return [{"id": "ann-001", "symbol": "SAMP.N0000",
             "title": "Interim Financial Statements", "date": "2026-07-06"}]


def mock_poll_feeds(conn, feeds, keywords):
    return [
        {"title": "CBSL holds policy rate steady", "url": "https://x/1", "source": "test"},
        {"title": "John Keells announces new hotel project", "url": "https://x/2", "source": "test"},
    ]


def mock_check_headlines(headlines, portfolio):
    return [{"headline": h["title"], "relevant": True,
             "ticker_impact": "MARKET", "one_line": "mocked relevance"} for h in headlines]


def mock_interpret_anomaly(anomaly, sessions, headlines):
    return "Mocked Claude read: likely institutional buying."


def mock_daily_brief(pnl_lines, aspi, alerts):
    return "Mocked daily brief text."


def mock_send(chat_id, text):
    SENT_MESSAGES.append(text)
    return True


# --- run ---------------------------------------------------------------------

def main():
    fetch_cse.fetch_company = mock_fetch_company
    fetch_cse.fetch_aspi = mock_fetch_aspi
    fetch_cse.fetch_announcements = mock_fetch_announcements
    fetch_news.poll_feeds = mock_poll_feeds
    brain.check_headlines = mock_check_headlines
    brain.interpret_anomaly = mock_interpret_anomaly
    brain.daily_brief = mock_daily_brief
    notify.send = mock_send
    # monitor.py imported these modules; functions are looked up on the module
    # objects at call time, so patching the module attributes above is enough.

    cfg = monitor.load_config()
    tz = ZoneInfo(cfg["market_hours"]["timezone"])

    # market-hours guard
    monday_open = datetime(2026, 7, 6, 10, 0, tzinfo=tz)       # Mon 10:00
    saturday = datetime(2026, 7, 4, 10, 0, tzinfo=tz)          # Sat
    monday_evening = datetime(2026, 7, 6, 18, 0, tzinfo=tz)    # Mon 18:00
    check("market open Mon 10:00", monitor.market_is_open(cfg, monday_open))
    check("market closed Saturday", not monitor.market_is_open(cfg, saturday))
    check("market closed Mon 18:00", not monitor.market_is_open(cfg, monday_evening))

    with tempfile.TemporaryDirectory() as tmp:
        conn = db.connect(os.path.join(tmp, "test.db"))

        # seed 20 prior sessions of JKH volume (avg 1M) so the 5M snapshot is >3x
        for i in range(20):
            d = (monday_open - timedelta(days=i + 1)).date().isoformat()
            db.insert_price(conn, "JKH.N0000", d, f"{d}T14:00:00", 20.0, 0.0, 1_000_000)

        sent = monitor.run_cycle(cfg, conn, now=monday_open)

        joined = "\n---\n".join(sent)
        check("alerts were sent", len(sent) > 0)
        check("volume anomaly alerted", "x the 20-session average" in joined)
        check("price move anomaly alerted", "+4.10% intraday" in joined)
        check("breakeven watch alerted", "avg cost 20.73" in joined)
        check("ASPI move alerted", "ASPI" in joined and "-2.50%" in joined)
        check("filing alerted", "Interim Financial Statements" in joined)
        check("news alerted", "CBSL holds policy rate steady" in joined)
        check("claude read attached", "Mocked Claude read" in joined)
        check("delay reminder attached", notify.DELAY_NOTE in sent[0])

        # second cycle same day: everything deduped, zero new alerts
        before = len(SENT_MESSAGES)
        monitor.run_cycle(cfg, conn, now=monday_open + timedelta(minutes=10))
        check("dedupe: no repeat alerts in same day", len(SENT_MESSAGES) == before)

        # daily brief path
        import daily_brief as db_mod
        pnl = db_mod.build_pnl_lines(cfg, conn)
        check("pnl lines built for all 4 positions", len(pnl) == 4)
        check("pnl math correct for JKH", "+1.3%" in pnl[0])
        text = brain.daily_brief(pnl, mock_fetch_aspi(),
                                 db.alerts_for_date(conn, monday_open.date().isoformat()))
        check("daily brief produced", bool(text))

        conn.close()

    print(f"\n{'ALL CHECKS PASSED' if not FAILURES else f'{len(FAILURES)} FAILURES'}")
    sys.exit(1 if FAILURES else 0)


if __name__ == "__main__":
    main()
