from __future__ import annotations

from typing import Optional, List

import config
from stats import BucketStats
from baseline_builder import Baseline


def build_signals(st: BucketStats, b: Optional[Baseline], threshold_ms: float) -> list[str]:
    signals: list[str] = []

    if st.mx >= config.SEVERE_MAX_MS:
        signals.append("MAX_SEVERE_SPIKE")

    if st.n < 5:
        signals.append("LOW_SAMPLE")

    if b is None:
        signals.append("NO_BASELINE")
        return signals

    if st.p95 >= threshold_ms:
        signals.append("P95_OVER_THRESHOLD")

    if b.hours < 6:
        signals.append("WEAK_BASELINE")

    return signals


def suggest_checks(preview: str, signals: list[str]) -> list[str]:
    """
    '수정'이 아니라 '확인' 체크리스트만 생성
    (도메인 몰라도 가능한 수준)
    """
    p = (preview or "").lower()
    out: list[str] = []

    # 공통
    out.append("EXPLAIN으로 실행계획 확인 (type/key/rows/Extra)")

    if "select *" in p:
        out.append("SELECT * 사용 여부 확인 (필요 컬럼만 조회 가능?)")

    if " order by " in p and " limit " in p:
        out.append("WHERE + ORDER BY 컬럼 조합 인덱스 적합성 점검")

    if " like " in p:
        out.append("LIKE 패턴 확인 (prefix 검색인지, 선행 % 여부) / 인덱스 또는 FTS 검토")

    if " join " in p:
        out.append("JOIN 컬럼 인덱스/조인 순서 점검")

    # signals 기반
    if "MAX_SEVERE_SPIKE" in signals:
        out.append("Lock/IO 스파이크 가능성 점검 (Lock_time/디스크/CPU/버퍼)")

    if "LOW_SAMPLE" in signals:
        out.append("표본 부족: 6~12시간 윈도우로 재수집하여 n 증가")

    if "NO_BASELINE" in signals:
        out.append("Baseline 커버리지 확장(시간 파일/기간 증가) 또는 신규 쿼리 여부 확인")

    return out[:8]  # 너무 길어지지 않게 컷
