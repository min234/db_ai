from __future__ import annotations
from typing import Any, Dict, Optional, Set

# ✅ 처리된 fp 기록 (프로세스 단위)
_SEEN_FP: Set[str] = set()


def filter_action_jsonl(rec: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    같은 target_fp는 최초 1회만 통과.
    중복이면 None 반환.
    """
    target_fp = rec.get("target_fp")
    if not target_fp:
        return None

    # ✅ 중복 fp 차단
    if target_fp in _SEEN_FP:
        return None

    _SEEN_FP.add(target_fp)

    p = rec.get("payload", {}) if isinstance(rec.get("payload"), dict) else {}

    return {
        "mode": "action",
        "severity": rec.get("severity"),
        "target_fp": target_fp,
        "title": rec.get("title"),
        "message": rec.get("message"),
        "ts_utc": rec.get("ts_utc"),
        "payload": {
            "preview": p.get("preview"),
            "ratio": p.get("ratio"),
            "current_p95": p.get("current_p95"),
            "baseline_p95": p.get("baseline_p95"),
            "current_count": p.get("current_count"),
            "baseline_count": p.get("baseline_count"),
            "samples_ok": p.get("samples_ok"),
        },
    }
