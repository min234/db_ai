# error_to_jsonl.py
from __future__ import annotations

import json
import os
import sys
import time
import hashlib
import traceback
import threading
from dataclasses import dataclass
from typing import Any, Dict, Optional


@dataclass(frozen=True)
class ErrorToJsonlConfig:
    app: str = "ai_code"
    env: str = "dev"
    version: str = "0.0.0"
    git_sha: str = "unknown"
    jsonl_path: str = "./errors.jsonl"

    max_stack_chars: int = 12_000
    max_json_chars: int = 25_000  # 한 줄 너무 길어지는 거 방지


def _top_frame(tb_summary: traceback.StackSummary) -> str:
    if not tb_summary:
        return "no_frame"
    fr = tb_summary[-1]
    return f"{os.path.basename(fr.filename)}:{fr.lineno}:{fr.name}"


def _fingerprint(err_type: str, errno: Optional[int], top: str, message: str) -> str:
    raw = f"{err_type}|{errno}|{top}|{message[:160]}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def extract_mysql_errno_and_error(e: BaseException) -> Dict[str, Any]:
    """
    MySQL 기준 최소 추출:
      - mysql_errno (int | None)
      - mysql_error (str | None)  # 어떤 에러인지 짧게
    """
    errno: Optional[int] = None
    msg: Optional[str] = None

    args = getattr(e, "args", None)
    if isinstance(args, tuple) and len(args) >= 2:
        if isinstance(args[0], int):
            errno = args[0]
        if isinstance(args[1], str):
            msg = args[1]

    if msg is None:
        s = str(e)
        msg = s if s else None

    short = None
    if isinstance(msg, str) and msg:
        # "Duplicate entry 'x' for key 'y'" -> 앞부분이 핵심이라 ;/: 기준으로 1차 컷
        short = msg.split(":")[0].strip()
        short = short.split(";")[0].strip()
        if len(short) > 180:
            short = short[:180] + "...(truncated)"

    return {"mysql_errno": errno, "mysql_error": short}


def build_error_event(
    exc: BaseException,
    *,
    where: Optional[Dict[str, Any]] = None,
    context: Optional[Dict[str, Any]] = None,
    severity: str = "error",
    cfg: Optional[ErrorToJsonlConfig] = None,
) -> Dict[str, Any]:
    cfg = cfg or ErrorToJsonlConfig()

    tb_exc = traceback.TracebackException.from_exception(exc)
    stack = "".join(tb_exc.format())
    if len(stack) > cfg.max_stack_chars:
        stack = stack[: cfg.max_stack_chars] + "\n...(truncated)"

    tb_summary = traceback.extract_tb(exc.__traceback__) if exc.__traceback__ else traceback.StackSummary.from_list([])
    top = _top_frame(tb_summary)

    err_type = type(exc).__name__
    msg = str(exc) or repr(exc)

    mysql_ctx = extract_mysql_errno_and_error(exc)
    errno = mysql_ctx.get("mysql_errno")

    fp = _fingerprint(err_type, errno, top, msg)

    event = {
        "schema": "ErrorEvent.v1",
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "severity": severity,
        "fingerprint": fp,
        "app": {
            "name": cfg.app,
            "env": cfg.env,
            "version": cfg.version,
            "git_sha": cfg.git_sha,
        },
        "error": {
            "type": err_type,
            "message": msg,
            "top_frame": top,
            "stacktrace": stack,
        },
        "where": where or {},
        # ✅ MySQL 기준: errno + 어떤 에러인지 + (추가로 네가 넣는 context)
        "context": {**mysql_ctx, **(context or {})},
    }
    return event


def append_jsonl(event: Dict[str, Any], path: str, max_chars: int) -> None:
    """
    실패해도 절대 예외 던지지 않음(에러 처리 경로는 무조건 안전해야 함)
    """
    try:
        line = json.dumps(event, ensure_ascii=False, separators=(",", ":"), default=str)
        if len(line) > max_chars:
            # 너무 길면 stacktrace 잘라서 줄임
            if "error" in event and "stacktrace" in event["error"]:
                st = event["error"]["stacktrace"]
                event["error"]["stacktrace"] = st[: max(1000, max_chars // 2)] + "\n...(truncated_more)"
            line = json.dumps(event, ensure_ascii=False, separators=(",", ":"), default=str)
            if len(line) > max_chars:
                line = line[:max_chars] + "...(hard_truncated)"
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


class JsonlErrorCatcher:
    """
    - catch()로 잡은 에러를 ErrorEvent로 만들고 JSONL 저장
    - global hooks 설치 가능
    """

    def __init__(self, cfg: Optional[ErrorToJsonlConfig] = None) -> None:
        self.cfg = cfg or ErrorToJsonlConfig()

    def catch(
        self,
        exc: BaseException,
        *,
        where: Optional[Dict[str, Any]] = None,
        context: Optional[Dict[str, Any]] = None,
        severity: str = "error",
    ) -> Dict[str, Any]:
        evt = build_error_event(exc, where=where, context=context, severity=severity, cfg=self.cfg)
        append_jsonl(evt, self.cfg.jsonl_path, self.cfg.max_json_chars)
        return evt

    def install_global_hooks(self) -> None:
        # 메인 스레드 uncaught
        def _excepthook(exc_type, exc, tb):
            self.catch(exc, where={"hook": "sys.excepthook"}, context={"exc_type": str(exc_type)})
            sys.__excepthook__(exc_type, exc, tb)

        sys.excepthook = _excepthook

        # 스레드 uncaught (py3.8+)
        if hasattr(threading, "excepthook"):
            def _thread_hook(args):
                self.catch(args.exc_value, where={"hook": "threading.excepthook"}, context={"thread": args.thread.name})
            threading.excepthook = _thread_hook  # type: ignore[attr-defined]
