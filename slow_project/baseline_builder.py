from __future__ import annotations

from dataclasses import dataclass
import os
from collections import defaultdict
from typing import Dict, List, Tuple

from log_parser import parse_mysql_slowlog, Event
from stats import stats_from_ms, auto_min_baseline_hour_from_hour_events
from utils import median, trimmed_median
import config


@dataclass
class Baseline:
    hours: int
    p95_med: float
    p99_med: float
    mx_med: float
    preview: str


def build_baseline(week_dir: str) -> tuple[dict[tuple[int, str], Baseline], dict]:
    files = sorted(
        os.path.join(week_dir, f)
        for f in os.listdir(week_dir)
        if os.path.isfile(os.path.join(week_dir, f))
    )

    per_file_event_counts: list[int] = []
    file_events_cache: list[tuple[str, list[Event]]] = []

    for path in files:
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except Exception:
            continue
        events = parse_mysql_slowlog(text)
        if not events:
            continue
        file_events_cache.append((path, events))
        per_file_event_counts.append(len(events))

    if config.AUTO_MIN and per_file_event_counts:
        med_events = median([float(x) for x in per_file_event_counts])
        min_n_baseline_hour = auto_min_baseline_hour_from_hour_events(med_events)
    else:
        min_n_baseline_hour = config.MIN_N_BASELINE_HOUR_FALLBACK

    p95_hours: dict[tuple[int, str], list[float]] = defaultdict(list)
    p99_hours: dict[tuple[int, str], list[float]] = defaultdict(list)
    mx_hours: dict[tuple[int, str], list[float]] = defaultdict(list)
    preview_map: dict[tuple[int, str], str] = {}

    for _path, events in file_events_cache:
        per_fp: dict[str, list[float]] = defaultdict(list)
        per_prev: dict[str, str] = {}

        for e in events:
            per_fp[e.fp].append(e.ms)
            per_prev.setdefault(e.fp, e.preview)

        hour = events[0].ts.hour

        for fp_key, ms_list in per_fp.items():
            if len(ms_list) < min_n_baseline_hour:
                continue
            st = stats_from_ms(ms_list, per_prev.get(fp_key, ""))
            key = (hour, fp_key)
            p95_hours[key].append(st.p95)
            p99_hours[key].append(st.p99)
            mx_hours[key].append(st.mx)
            preview_map.setdefault(key, st.preview)

    baseline: dict[tuple[int, str], Baseline] = {}
    for key in p95_hours:
        if len(p95_hours[key]) < config.MIN_BASELINE_HOURS:
            continue
        baseline[key] = Baseline(
            hours=len(p95_hours[key]),
            p95_med=trimmed_median(p95_hours[key], config.TRIM_RATIO),
            p99_med=trimmed_median(p99_hours[key], config.TRIM_RATIO),
            mx_med=trimmed_median(mx_hours[key], config.TRIM_RATIO),
            preview=preview_map.get(key, ""),
        )

    meta = {
        "auto_min_enabled": config.AUTO_MIN,
        "chosen_min_baseline_hour": min_n_baseline_hour,
        "baseline_hours_required": config.MIN_BASELINE_HOURS,
        "files_seen": len(file_events_cache),
        "median_events_per_file": float(median([float(x) for x in per_file_event_counts])) if per_file_event_counts else 0.0,
    }
    return baseline, meta
