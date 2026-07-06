"""SQLite init + helpers: prices, news_seen, announcements_seen, alerts."""

import sqlite3
from datetime import date

SCHEMA = """
CREATE TABLE IF NOT EXISTS prices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    trade_date TEXT NOT NULL,          -- YYYY-MM-DD (Colombo time)
    ts TEXT NOT NULL,                  -- ISO timestamp of the snapshot
    price REAL,
    change_pct REAL,
    volume INTEGER                     -- cumulative volume for the day
);
CREATE INDEX IF NOT EXISTS idx_prices_symbol_date ON prices(symbol, trade_date);

CREATE TABLE IF NOT EXISTS news_seen (
    url TEXT PRIMARY KEY,
    title TEXT,
    source TEXT,
    published TEXT,
    matched INTEGER DEFAULT 0,         -- passed the keyword prefilter
    ts_seen TEXT
);

CREATE TABLE IF NOT EXISTS announcements_seen (
    ann_id TEXT PRIMARY KEY,
    symbol TEXT,
    title TEXT,
    ts_seen TEXT
);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trade_date TEXT NOT NULL,
    ts TEXT NOT NULL,
    kind TEXT NOT NULL,                -- volume | move | aspi | breakeven | filing | news
    symbol TEXT,
    message TEXT,
    dedupe_key TEXT
);
CREATE INDEX IF NOT EXISTS idx_alerts_date ON alerts(trade_date);
"""


def connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def insert_price(conn, symbol, trade_date, ts, price, change_pct, volume):
    conn.execute(
        "INSERT INTO prices (symbol, trade_date, ts, price, change_pct, volume) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (symbol, trade_date, ts, price, change_pct, volume),
    )
    conn.commit()


def daily_volumes(conn, symbol, before_date: str, limit: int = 20):
    """Cumulative (max) volume per session for the `limit` sessions before `before_date`."""
    rows = conn.execute(
        "SELECT trade_date, MAX(volume) AS vol FROM prices "
        "WHERE symbol = ? AND trade_date < ? AND volume IS NOT NULL "
        "GROUP BY trade_date ORDER BY trade_date DESC LIMIT ?",
        (symbol, before_date, limit),
    ).fetchall()
    return [r["vol"] for r in rows]


def last_sessions(conn, symbol, limit: int = 5):
    """Last `limit` sessions: (date, closing snapshot price, change_pct, volume)."""
    rows = conn.execute(
        "SELECT trade_date, price, change_pct, MAX(volume) AS vol FROM prices "
        "WHERE symbol = ? GROUP BY trade_date ORDER BY trade_date DESC LIMIT ?",
        (symbol, limit),
    ).fetchall()
    return [dict(r) for r in rows]


def latest_price(conn, symbol):
    row = conn.execute(
        "SELECT price FROM prices WHERE symbol = ? AND price IS NOT NULL "
        "ORDER BY ts DESC LIMIT 1",
        (symbol,),
    ).fetchone()
    return row["price"] if row else None


def news_is_seen(conn, url) -> bool:
    return conn.execute("SELECT 1 FROM news_seen WHERE url = ?", (url,)).fetchone() is not None


def mark_news_seen(conn, url, title, source, published, matched, ts):
    conn.execute(
        "INSERT OR IGNORE INTO news_seen (url, title, source, published, matched, ts_seen) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (url, title, source, published, int(matched), ts),
    )
    conn.commit()


def announcement_is_seen(conn, ann_id) -> bool:
    return (
        conn.execute("SELECT 1 FROM announcements_seen WHERE ann_id = ?", (ann_id,)).fetchone()
        is not None
    )


def mark_announcement_seen(conn, ann_id, symbol, title, ts):
    conn.execute(
        "INSERT OR IGNORE INTO announcements_seen (ann_id, symbol, title, ts_seen) "
        "VALUES (?, ?, ?, ?)",
        (ann_id, symbol, title, ts),
    )
    conn.commit()


def already_alerted(conn, dedupe_key, trade_date) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM alerts WHERE dedupe_key = ? AND trade_date = ?",
            (dedupe_key, trade_date),
        ).fetchone()
        is not None
    )


def record_alert(conn, trade_date, ts, kind, symbol, message, dedupe_key):
    conn.execute(
        "INSERT INTO alerts (trade_date, ts, kind, symbol, message, dedupe_key) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (trade_date, ts, kind, symbol, message, dedupe_key),
    )
    conn.commit()


def alerts_for_date(conn, trade_date):
    rows = conn.execute(
        "SELECT ts, kind, symbol, message FROM alerts WHERE trade_date = ? ORDER BY ts",
        (trade_date,),
    ).fetchall()
    return [dict(r) for r in rows]
