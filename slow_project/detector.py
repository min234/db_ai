from __future__ import annotations

import json
from collections import defaultdict
from typing import Dict, List, Any

from baseline_builder import build_baseline
from log_parser import parse_mysql_slowlog
from stats import stats_from_ms, auto_min_from_total_events, confidence_label
from signals import build_signals, suggest_checks
from utils import utc_now_iso
import config


def detect(week_dir: str, current_file: str) -> dict:
    base, base_meta = build_baseline(week_dir)

    try:
        with open(current_file, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except Exception as e:
        return {
            "meta": {"generated_at_utc": utc_now_iso(), "version": "2.1"},
            "inputs": {"week_dir": week_dir, "current_file": current_file},
            "summary": {"error": f"current_file 읽기 실패: {e}"},
            "items_matched": [],
            "items_unmatched": [],
            "top_impact": [],
            "top_regression": [],
            "slow_candidates": [],
            "slow_top3_new": [],
            "action_top3_persistent": [],
        }

    events = parse_mysql_slowlog(text)
    if not events:
        return {
            "meta": {"generated_at_utc": utc_now_iso(), "version": "2.1"},
            "inputs": {"week_dir": week_dir, "current_file": current_file},
            "summary": {
                "baseline_keys": len(base),
                "current_events": 0,
                "note": "current_file에서 파싱된 이벤트가 없습니다(# Time/# Query_time 포맷 확인).",
            },
            "items_matched": [],
            "items_unmatched": [],
            "top_impact": [],
            "top_regression": [],
            "slow_candidates": [],
            "slow_top3_new": [],
            "action_top3_persistent": [],
        }

    cur_hod = events[0].ts.hour

    per_fp: dict[str, list[float]] = defaultdict(list)
    prev: dict[str, str] = {}
    for e in events:
        per_fp[e.fp].append(e.ms)
        prev.setdefault(e.fp, e.preview)

    total_events = len(events)
    chosen_min_current = auto_min_from_total_events(total_events) if (config.AUTO_MIN and total_events > 0) else config.MIN_N_CURRENT_FALLBACK

    # ----------------------------
    # slow_candidates (1h 후보 풀)
    # ----------------------------
    slow_candidates_all: list[dict] = []

    for fp_key, ms_list in per_fp.items():
        if not ms_list:
            continue

        st0 = stats_from_ms(ms_list, prev.get(fp_key, ""))
        ssum = float(sum(ms_list))
        avg = float(ssum / st0.n) if st0.n else 0.0

        b = base.get((cur_hod, fp_key))
        baseline_obj = None
        derived_more: dict = {}
        if b is not None:
            threshold = max(config.ABS_SLOW_P95_MS, b.p95_med * config.REL_MULT)
            rel_ratio = (st0.p95 / b.p95_med) if b.p95_med > 0 else None
            delta_ms = st0.p95 - b.p95_med
            baseline_obj = {
                "hours": b.hours,
                "p95_med_ms": round(b.p95_med, 2),
                "p99_med_ms": round(b.p99_med, 2),
                "max_med_ms": round(b.mx_med, 2),
            }
            derived_more = {
                "threshold_ms": round(threshold, 2),
                "rel_ratio_p95": round(rel_ratio, 4) if rel_ratio is not None else None,
                "delta_p95_ms": round(delta_ms, 2),
                "baseline_hours": b.hours,
            }
            signals = build_signals(st0, b, threshold_ms=threshold)
        else:
            signals = build_signals(st0, None, threshold_ms=float("inf"))
            derived_more = {
                "threshold_ms": None,
                "rel_ratio_p95": None,
                "delta_p95_ms": None,
                "baseline_hours": None,
            }

        row = {
            "key": {"hod": cur_hod, "fp": fp_key},
            "current": {
                "n": st0.n,
                "p95_ms": round(st0.p95, 2),
                "p99_ms": round(st0.p99, 2),
                "max_ms": round(st0.mx, 2),
            },
            "baseline": baseline_obj,
            "derived": {
                "sum_time_ms": round(ssum, 2),
                "avg_ms": round(avg, 2),
                "confidence": confidence_label(st0.n),
                **derived_more,
            },
            "signals": signals,
            "sql_preview": st0.preview or (b.preview if b else ""),
        }
        row["action_checks"] = suggest_checks(row["sql_preview"], row["signals"])
        slow_candidates_all.append(row)

    def _slow_score(x: dict) -> float:
        # regression이 있으면 우선(큰 가중치), 그 다음 impact
        rr = x["derived"].get("rel_ratio_p95") or 0.0
        dm = x["derived"].get("delta_p95_ms") or 0.0
        st = x["derived"].get("sum_time_ms") or 0.0
        mx = x["current"].get("max_ms") or 0.0
        return rr * 10000.0 + dm * 10.0 + st + mx * 0.1

    slow_candidates_all.sort(key=_slow_score, reverse=True)
    slow_candidates = slow_candidates_all[:config.SLOW_CANDIDATES_N]

    # slow_top3_new: NO_BASELINE 위주(신규/커버리지 밖)
    slow_new = [r for r in slow_candidates_all if "NO_BASELINE" in r.get("signals", [])]
    slow_new.sort(key=lambda r: (r["derived"].get("sum_time_ms", 0.0), r["current"].get("max_ms", 0.0)), reverse=True)
    slow_top3_new = slow_new[:config.TOP_N]

    # ----------------------------
    # 기존: top_impact / items_matched / items_unmatched / top_regression
    # ----------------------------
    all_current_rows = slow_candidates_all[:]  # 이미 fp별 1 row로 구성됨

    top_impact = sorted(all_current_rows, key=lambda x: x["derived"]["sum_time_ms"], reverse=True)[:config.TOP_N]

    items_matched: list[dict] = []
    items_unmatched: list[dict] = []

    for r in slow_candidates_all:
        n = int(r["current"]["n"])
        if n < chosen_min_current:
            continue
        if r["baseline"] is None:
            items_unmatched.append(r)
        else:
            items_matched.append(r)

    def _reg_sort_key(x: dict) -> tuple:
        rr = x["derived"].get("rel_ratio_p95") or 0.0
        delta = x["derived"].get("delta_p95_ms") or 0.0
        p95 = x["current"].get("p95_ms") or 0.0
        return (rr, delta, p95)

    items_matched_sorted = sorted(items_matched, key=_reg_sort_key, reverse=True)
    items_unmatched_sorted = sorted(items_unmatched, key=lambda x: x["derived"]["sum_time_ms"], reverse=True)
    top_regression = items_matched_sorted[:config.TOP_N]

    # ----------------------------
    # ✅ action_top3_persistent (현재는 window 집계 없어서 prelim)
    # - 원칙: Action은 slow_candidates를 다시 점검해서 뽑는 것
    # - 지금은 1파일만 있으니 prelim로만 3개 뽑고 신호로 표시
    # ----------------------------
    action_top3_persistent: list[dict] = []
    seen: set[str] = set()

    # 우선 regression 강한 것
    for r in items_matched_sorted:
        fpv = r["key"]["fp"]
        if fpv in seen:
            continue
        seen.add(fpv)
        rr = dict(r)
        rr["signals"] = list(rr.get("signals", [])) + ["ACTION_PRELIM_NO_WINDOW"]
        action_top3_persistent.append(rr)
        if len(action_top3_persistent) >= config.TOP_N:
            break

    # 부족하면 impact로 채움
    if len(action_top3_persistent) < config.TOP_N:
        for r in top_impact:
            fpv = r["key"]["fp"]
            if fpv in seen:
                continue
            seen.add(fpv)
            rr = dict(r)
            rr["signals"] = list(rr.get("signals", [])) + ["ACTION_PRELIM_NO_WINDOW"]
            action_top3_persistent.append(rr)
            if len(action_top3_persistent) >= config.TOP_N:
                break

    # 요약
    over_threshold = sum(1 for it in items_matched_sorted if "P95_OVER_THRESHOLD" in it.get("signals", []))
    severe_spike = sum(1 for it in items_matched_sorted if "MAX_SEVERE_SPIKE" in it.get("signals", []))
    low_sample = sum(1 for it in items_matched_sorted if "LOW_SAMPLE" in it.get("signals", []))
    weak_baseline = sum(1 for it in items_matched_sorted if "WEAK_BASELINE" in it.get("signals", []))

    summary = {
        "baseline_keys": len(base),
        "baseline_meta": base_meta,

        "current_events": total_events,
        "current_hod": cur_hod,
        "current_unique_fp": len(per_fp),

        "auto_min_enabled": config.AUTO_MIN,
        "chosen_min_current_compare": chosen_min_current,
        "chosen_min_baseline_hour": base_meta.get("chosen_min_baseline_hour", config.MIN_N_BASELINE_HOUR_FALLBACK),

        "matched_keys": len(items_matched_sorted),
        "unmatched_keys": len(items_unmatched_sorted),

        "count_p95_over_threshold": over_threshold,
        "count_max_severe_spike": severe_spike,
        "count_low_sample": low_sample,
        "count_weak_baseline": weak_baseline,

        "slow_candidates_target": config.SLOW_CANDIDATES_N,
        "slow_candidates_actual": len(slow_candidates_all),

        "note": (
            "slow_candidates는 1시간 slow 후보 풀(유니크 fp 기준)입니다. "
            "action_top3_persistent는 아직 6h window 집계가 없어서 prelim로만 생성하며 "
            "ACTION_PRELIM_NO_WINDOW 신호가 포함됩니다."
        ),
    }

    return {
        "meta": {"generated_at_utc": utc_now_iso(), "version": "2.1"},
        "inputs": {"week_dir": week_dir, "current_file": current_file},
        "summary": summary,

        "items_matched": items_matched_sorted,
        "items_unmatched": items_unmatched_sorted,

        "top_impact": top_impact,
        "top_regression": top_regression,

        # ✅ 추가 필드
        "slow_candidates": slow_candidates,
        "slow_top3_new": slow_top3_new,
        "action_top3_persistent": action_top3_persistent,
    }
