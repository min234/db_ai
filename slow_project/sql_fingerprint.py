from __future__ import annotations

import hashlib
import re
from utils import normalize_sql

# ----------------------------
# 마스킹 기반 fp
# ----------------------------

_RE_SQ = re.compile(r"'([^'\\]|\\.)*'")
_RE_DQ = re.compile(r'"([^"\\]|\\.)*"')
_RE_NUM = re.compile(r"\b\d+(\.\d+)?\b")
_RE_HEX = re.compile(r"\b0x[0-9a-fA-F]+\b")


def _mask_literals(sql: str) -> str:
    s = sql
    s = _RE_SQ.sub("'?'", s)
    s = _RE_DQ.sub('"?"', s)
    s = _RE_HEX.sub("?", s)
    s = _RE_NUM.sub("?", s)
    s = normalize_sql(s)
    # IN(?, ?, ?) 축약
    s = re.sub(r"\bIN\s*\((?:\s*\?\s*,)*\s*\?\s*\)", "IN (?)", s, flags=re.IGNORECASE)
    return s


def fp(sql: str) -> str:
    s = _mask_literals(sql).lower()
    return hashlib.sha1(s.encode("utf-8")).hexdigest()

def sql_preview(sql: str, limit: int = 160) -> str:
    return _mask_literals(sql)[:limit]
