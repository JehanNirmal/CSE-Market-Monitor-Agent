"""Fetchers for cse.lk public JSON endpoints (prices, ASPI, announcements).

The endpoints are the same ones the cse.lk website calls. Their response
shapes are not officially documented and can change, so every fetcher is
defensive: tolerant key lookup, try/except, returns None/[] on any failure.
Verify shapes with:  curl -X POST https://www.cse.lk/api/companyInfoSummery -d symbol=JKH.N0000
"""

import logging

import requests

log = logging.getLogger("cse")

BASE = "https://www.cse.lk/api"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
    ),
    "Accept": "application/json",
    "Origin": "https://www.cse.lk",
    "Referer": "https://www.cse.lk/",
}
TIMEOUT = 20


def _first(d: dict, *keys):
    """Return the first present, non-None value among candidate keys."""
    for k in keys:
        if isinstance(d, dict) and d.get(k) is not None:
            return d[k]
    return None


def _post(path: str, data: dict | None = None):
    try:
        r = requests.post(f"{BASE}/{path}", data=data or {}, headers=HEADERS, timeout=TIMEOUT)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        log.warning("CSE endpoint %s failed: %s", path, e)
        return None


def fetch_company(symbol: str) -> dict | None:
    """Price/volume snapshot for one symbol, or None on failure."""
    payload = _post("companyInfoSummery", {"symbol": symbol})
    if not payload:
        return None
    info = _first(payload, "reqSymbolInfo", "symbolInfo") or payload
    if not isinstance(info, dict):
        return None
    price = _first(info, "lastTradedPrice", "lastTradePrice", "price", "closingPrice")
    if price is None:
        log.warning("No price in companyInfoSummery response for %s", symbol)
        return None
    return {
        "symbol": symbol,
        "price": float(price),
        "change_pct": float(_first(info, "changePercentage", "changePct", "perChange") or 0.0),
        "volume": int(_first(info, "tdyShareVolume", "shareVolume", "volume") or 0),
        "high": _first(info, "hiTrade", "high"),
        "low": _first(info, "lowTrade", "low"),
        "prev_close": _first(info, "previousClose", "previousCloseingPrice"),
    }


def fetch_aspi() -> dict | None:
    """ASPI index level and % change, or None on failure."""
    payload = _post("aspiData")
    if not payload:
        return None
    info = payload if isinstance(payload, dict) else (payload[0] if payload else None)
    if not isinstance(info, dict):
        return None
    value = _first(info, "value", "indexValue", "price")
    if value is None:
        log.warning("No index value in aspiData response")
        return None
    change_pct = _first(info, "changePercentage", "perChange", "changePct")
    if change_pct is None:
        # derive from absolute change if only that is provided
        change = _first(info, "change")
        change_pct = (
            100.0 * float(change) / (float(value) - float(change))
            if change is not None and float(value) != float(change)
            else 0.0
        )
    return {"value": float(value), "change_pct": float(change_pct)}


def fetch_announcements(symbols: list[str]) -> list[dict]:
    """Recent approved corporate announcements filtered to our symbols.

    Returns [{id, symbol, title, date}]. Empty list on failure.
    """
    payload = _post("approvedAnnouncement")
    if not payload:
        return []
    items = _first(payload, "reqBaseAnnouncements", "approvedAnnouncements", "announcements")
    if items is None and isinstance(payload, list):
        items = payload
    if not isinstance(items, list):
        return []
    wanted = {s.split(".")[0].upper() for s in symbols}  # e.g. JKH from JKH.N0000
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        sym = str(_first(it, "symbol", "stockSymbol", "company") or "")
        base_sym = sym.split(".")[0].upper()
        if base_sym not in wanted:
            continue
        ann_id = _first(it, "announcementId", "id", "fileId")
        title = _first(it, "announcementCategory", "category", "title", "subject") or "Announcement"
        date_str = _first(it, "dateOfAnnouncement", "announcementDate", "date", "createdDate")
        out.append(
            {
                "id": str(ann_id) if ann_id is not None else f"{sym}:{title}:{date_str}",
                "symbol": sym,
                "title": str(title),
                "date": str(date_str or ""),
            }
        )
    return out
