from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import re

from sql_fingerprint import fp, sql_preview
from utils import parse_iso


# ----------------------------
# 파싱 관련 정규식
# ----------------------------

_TIME_RE = re.compile(r"^#\s*Time:\s*(?P<ts>.+?)\s*$")
_QTIME_RE = re.compile(r"#\s*Query_time:\s*(?P<sec>\d+(?:\.\d+)?)\b")


# ----------------------------
# 이벤트 파싱
# ----------------------------

@dataclass
class Event:
    ts: datetime
    ms: float
    fp: str
    preview: str


def parse_mysql_slowlog(text: str) -> list[Event]:
    events: list[Event] = []

    cur_ts: datetime | None = None
    cur_ms: float | None = None
    sql_lines: list[str] = []
    in_block = False

    def flush() -> None:
        nonlocal cur_ts, cur_ms, sql_lines, in_block
        if cur_ts is not None and cur_ms is not None and sql_lines:
            sql = "\n".join(sql_lines).strip().rstrip(";")
            if sql:
                events.append(Event(cur_ts, cur_ms, fp(sql), sql_preview(sql)))
        cur_ts = None
        cur_ms = None
        sql_lines = []
        in_block = False

    for raw in text.splitlines():
        line = raw.rstrip("\n")

        m = _TIME_RE.match(line.strip())
        if m:
            flush()
            cur_ts = parse_iso(m.group("ts"))
            in_block = True
            continue

        if not in_block:
            continue

        mqt = _QTIME_RE.search(line)
        if mqt:
            cur_ms = float(mqt.group("sec")) * 1000.0
            continue

        s = line.lstrip()
        if s.startswith("#") or s.startswith("SET timestamp="):
            continue

        if line.strip():
            sql_lines.append(line)

        if line.strip().endswith(";"):
            flush()

    flush()
    return events
