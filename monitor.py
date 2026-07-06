"""Main loop entrypoint. Runs ONE cycle; cron re-runs it every 10 minutes.

Claude is called only when a rule triggers or new relevant headlines exist.
"""

import logging
import os
from datetime import datetime, time as dtime
from logging.handlers import RotatingFileHandler
from zoneinfo import ZoneInfo

import yaml
from dotenv import load_dotenv

import brain
import db
import fetch_cse
import fetch_news
import notify
import rules

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def load_config():
    with open(os.path.join(BASE_DIR, "config.yaml")) as f:
        return yaml.safe_load(f)


def setup_logging(log_path: str):
    handler = RotatingFileHandler(
        os.path.join(BASE_DIR, log_path), maxBytes=1_000_000, backupCount=3
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])


def market_is_open(cfg: dict, now: datetime | None = None) -> bool:
    mh = cfg["market_hours"]
    tz = ZoneInfo(mh["timezone"])
    now = now.astimezone(tz) if now else datetime.now(tz)
    if now.weekday() >= 5:  # Sat/Sun
        return False
    open_t = dtime(*map(int, mh["open"].split(":")))
    close_t = dtime(*map(int, mh["close"].split(":")))
    return open_t <= now.time() <= close_t


def run_cycle(cfg: dict, conn, now: datetime | None = None) -> list[str]:
    """One monitoring cycle. Returns the telegram messages that were sent."""
    log = logging.getLogger("monitor")
    tz = ZoneInfo(cfg["market_hours"]["timezone"])
    now = now.astimezone(tz) if now else datetime.now(tz)
    today = now.date().isoformat()
    ts = now.isoformat(timespec="seconds")
    chat_id = cfg["telegram"]["chat_id"]
    thresholds = cfg["thresholds"]
    portfolio = cfg["portfolio"]
    sent = []

    anomalies = []

    # --- prices: my tickers ------------------------------------------------
    for pos in portfolio:
        snap = fetch_cse.fetch_company(pos["symbol"])
        if snap is None:
            log.warning("Skipping %s: fetch failed", pos["symbol"])
            continue
        trailing = db.daily_volumes(conn, pos["symbol"], today, limit=20)
        db.insert_price(conn, pos["symbol"], today, ts, snap["price"],
                        snap["change_pct"], snap["volume"])
        anomalies.extend(rules.evaluate_ticker(snap, pos["avg_cost"], trailing, thresholds))

    # --- ASPI index ---------------------------------------------------------
    aspi = fetch_cse.fetch_aspi()
    if aspi:
        db.insert_price(conn, "ASPI", today, ts, aspi["value"], aspi["change_pct"], None)
        anomalies.extend(rules.evaluate_aspi(aspi, thresholds))

    # --- new CSE announcements for my tickers -------------------------------
    for ann in fetch_cse.fetch_announcements([p["symbol"] for p in portfolio]):
        if db.announcement_is_seen(conn, ann["id"]):
            continue
        db.mark_announcement_seen(conn, ann["id"], ann["symbol"], ann["title"], ts)
        anomalies.append({
            "kind": "filing",
            "symbol": ann["symbol"],
            "fact": f"New CSE filing: {ann['title']} ({ann['date']})",
            "dedupe_key": f"filing:{ann['id']}",
        })

    # --- news: keyword prefilter, then ONE batched haiku call ---------------
    keywords = list(cfg["news_keywords"])
    for p in portfolio:
        keywords.extend(p.get("keywords", []))
    matched = fetch_news.poll_feeds(conn, cfg["rss_feeds"], keywords)
    todays_headlines = matched  # context for anomaly interpretation

    if matched:
        for item in brain.check_headlines(matched, portfolio):
            key = f"news:{item.get('headline', '')[:80]}"
            if db.already_alerted(conn, key, today):
                continue
            fact = item.get("headline", "")
            msg = notify.format_alert("news", item.get("ticker_impact"), fact,
                                      item.get("one_line", ""))
            if notify.send(chat_id, msg):
                sent.append(msg)
            db.record_alert(conn, today, ts, "news", item.get("ticker_impact"), fact, key)

    # --- anomalies: dedupe, interpret (one sonnet call each), alert ---------
    for anomaly in anomalies:
        if db.already_alerted(conn, anomaly["dedupe_key"], today):
            continue
        sessions = db.last_sessions(conn, anomaly["symbol"], limit=5)
        read = brain.interpret_anomaly(anomaly, sessions, todays_headlines)
        msg = notify.format_alert(anomaly["kind"], anomaly["symbol"], anomaly["fact"], read)
        if notify.send(chat_id, msg):
            sent.append(msg)
        db.record_alert(conn, today, ts, anomaly["kind"], anomaly["symbol"],
                        anomaly["fact"], anomaly["dedupe_key"])

    log.info("Cycle done: %d anomalies, %d matched headlines, %d alerts sent",
             len(anomalies), len(matched), len(sent))
    return sent


def main():
    load_dotenv(os.path.join(BASE_DIR, ".env"))
    cfg = load_config()
    setup_logging(cfg["log_path"])
    if not market_is_open(cfg):
        return  # exit fast when market is closed; no logging noise
    conn = db.connect(os.path.join(BASE_DIR, cfg["db_path"]))
    try:
        run_cycle(cfg, conn)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
