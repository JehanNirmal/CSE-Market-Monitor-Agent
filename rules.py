"""Anomaly detection. Pure python — no network, no API calls.

Each rule returns an anomaly dict:
  {kind, symbol, fact, dedupe_key}
"""


def check_volume(symbol: str, today_volume: int, trailing_volumes: list[int], multiple: float):
    """Today's cumulative volume > multiple x trailing 20-session average."""
    if not trailing_volumes or today_volume <= 0:
        return None
    avg = sum(trailing_volumes) / len(trailing_volumes)
    if avg > 0 and today_volume > multiple * avg:
        return {
            "kind": "volume",
            "symbol": symbol,
            "fact": (
                f"Volume {today_volume:,} is {today_volume / avg:.1f}x the "
                f"{len(trailing_volumes)}-session average ({avg:,.0f})"
            ),
            "dedupe_key": f"volume:{symbol}",
        }
    return None


def check_move(symbol: str, change_pct: float, threshold: float, kind: str = "move"):
    """Intraday move >= +/- threshold %. Used for tickers and (kind='aspi') the index."""
    if change_pct is None or abs(change_pct) < threshold:
        return None
    direction = "up" if change_pct > 0 else "down"
    return {
        "kind": kind,
        "symbol": symbol,
        "fact": f"{symbol} {direction} {change_pct:+.2f}% intraday",
        "dedupe_key": f"{kind}:{symbol}:{direction}",
    }


def check_breakeven(symbol: str, price: float, avg_cost: float, pct: float):
    """Price within pct% of my average cost (breakeven watch)."""
    if not price or not avg_cost:
        return None
    dist = 100.0 * abs(price - avg_cost) / avg_cost
    if dist <= pct:
        return {
            "kind": "breakeven",
            "symbol": symbol,
            "fact": (
                f"{symbol} at {price:.2f}, within {dist:.1f}% of avg cost {avg_cost:.2f}"
            ),
            "dedupe_key": f"breakeven:{symbol}",
        }
    return None


def evaluate_ticker(snapshot: dict, avg_cost: float, trailing_volumes: list[int], thresholds: dict):
    """Run all per-ticker rules on one price snapshot. Returns list of anomalies."""
    out = []
    sym = snapshot["symbol"]
    for anomaly in (
        check_volume(sym, snapshot.get("volume") or 0, trailing_volumes,
                     thresholds["volume_multiple"]),
        check_move(sym, snapshot.get("change_pct"), thresholds["ticker_move_pct"]),
        check_breakeven(sym, snapshot.get("price"), avg_cost, thresholds["breakeven_pct"]),
    ):
        if anomaly:
            out.append(anomaly)
    return out


def evaluate_aspi(aspi: dict, thresholds: dict):
    anomaly = check_move("ASPI", aspi.get("change_pct"), thresholds["aspi_move_pct"], kind="aspi")
    return [anomaly] if anomaly else []
