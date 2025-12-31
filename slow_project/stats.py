from __future__ import annotations
from dataclasses import dataclass
from utils import percentile, median


@dataclass
class BucketStats:
    n: int
    p95: float
    p99: float
    mx: float
    preview: str


def stats_from_ms(ms_list: list[float], preview: str) -> BucketStats:
    ms_list.sort()
    n = len(ms_list)
    mx = float(ms_list[-1]) if ms_list else 0.0
    return BucketStats(
        n=n,
        p95=percentile(ms_list, 95),
        p99=percentile(ms_list, 99),
        mx=mx,
        preview=preview,
    )


# ----------------------------
# Auto MIN
# ----------------------------

def auto_min_from_total_events(total_events: int) -> int:
    if total_events < 50:
        return 1
    if total_events < 200:
        return 2
    if total_events < 1000:
        return 3
    if total_events < 3000:
        return 4
    return 5


def auto_min_baseline_hour_from_hour_events(median_events_per_file: float) -> int:
    if median_events_per_file < 80:
        return 1
    if median_events_per_file < 400:
        return 2
    return 3


def confidence_label(n: int) -> str:
    if n >= 10:
        return "HIGH"
    if n >= 3:
        return "MED"
    return "LOW"
