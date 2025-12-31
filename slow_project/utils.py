from __future__ import annotations
from datetime import datetime, timezone
import re

TRIM_RATIO = 0.2 # This is also in config.py, but it's used by trimmed_median

def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def parse_iso(ts: str) -> datetime:
    return datetime.fromisoformat(ts.strip().replace("Z", "+00:00")).astimezone(timezone.utc)


def normalize_sql(sql: str) -> str:
    return re.sub(r"\s+", " ", sql.strip())


def percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    k = (len(sorted_vals) - 1) * (p / 100.0)
    f = int(k)
    c = min(f + 1, len(sorted_vals) - 1)
    if f == c:
        return float(sorted_vals[f])
    return float(sorted_vals[f] * (c - k) + sorted_vals[c] * (k - f))


def median(vals: list[float]) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    n = len(s)
    m = n // 2
    return float(s[m]) if n % 2 else float((s[m - 1] + s[m]) / 2.0)


def trimmed_median(vals: list[float], trim_ratio: float = TRIM_RATIO) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    k = int(len(s) * trim_ratio)
    if len(s) - 2 * k <= 0:
        return median(s)
    core = s[k:len(s) - k]
    return median(core)
