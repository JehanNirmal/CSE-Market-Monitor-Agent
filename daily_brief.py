"""End-of-day summary at 15:00 Colombo. One Claude (sonnet) call, one telegram message."""

import logging
import os
from datetime import datetime
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

import brain
import db
import fetch_cse
import notify
from monitor import BASE_DIR, load_config, setup_logging


def build_pnl_lines(cfg, conn):
    lines = []
    for pos in cfg["portfolio"]:
        snap = fetch_cse.fetch_company(pos["symbol"])
        price = snap["price"] if snap else db.latest_price(conn, pos["symbol"])
        if price is None:
            lines.append(f"{pos['symbol']}: no price data (avg cost {pos['avg_cost']})")
            continue
        pnl = 100.0 * (price - pos["avg_cost"]) / pos["avg_cost"]
        lines.append(f"{pos['symbol']}: last {price:.2f}, avg cost {pos['avg_cost']:.2f}, "
                     f"P&L {pnl:+.1f}%")
    return lines


def main():
    load_dotenv(os.path.join(BASE_DIR, ".env"))
    cfg = load_config()
    setup_logging(cfg["log_path"])
    log = logging.getLogger("daily_brief")

    tz = ZoneInfo(cfg["market_hours"]["timezone"])
    now = datetime.now(tz)
    if now.weekday() >= 5:
        return  # no brief on weekends

    conn = db.connect(os.path.join(BASE_DIR, cfg["db_path"]))
    try:
        today = now.date().isoformat()
        pnl_lines = build_pnl_lines(cfg, conn)
        aspi = fetch_cse.fetch_aspi()
        alerts = db.alerts_for_date(conn, today)
        text = brain.daily_brief(pnl_lines, aspi, alerts)
        if not text:
            text = "Daily brief unavailable (Claude call failed).\n\n" + "\n".join(pnl_lines)
        notify.send(cfg["telegram"]["chat_id"], f"📊 CSE Daily Brief — {today}\n\n{text}")
        log.info("Daily brief sent for %s", today)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
