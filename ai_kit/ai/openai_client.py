from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any, Dict, Optional, Iterator, List, Tuple
from pathlib import Path
from datetime import datetime, timezone

from openai import OpenAI
from dotenv import load_dotenv

from jsonl_action_filter import filter_action_jsonl  # payload dict or None (dedupe면 None)

# error filter는 있으면 쓰고 없으면 record 그대로 처리

load_dotenv(override=True)

_client: Optional[OpenAI] = None


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def get_client() -> OpenAI:
    global _client
    if _client is None:
        api_key = os.getenv("GPT40_API_KEY") or os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY or GPT40_API_KEY environment variable is not set.")
        _client = OpenAI(api_key=api_key)
    return _client


def _iter_jsonl_records(jsonl_path: Path) -> Iterator[Dict[str, Any]]:
    with jsonl_path.open("r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError as e:
                raise RuntimeError(f"Invalid JSONL at {jsonl_path}:{line_no}\nLine: {line}") from e


def _append_jsonl(path: Path, obj: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def _nonempty_list(v: Any, fallback: str) -> List[str]:
    if isinstance(v, list):
        out = [str(x) for x in v if str(x).strip()]
        if out:
            return out
    return [fallback]


def _require_keys(obj: Dict[str, Any], keys: Tuple[str, ...]) -> None:
    miss = [k for k in keys if k not in obj]
    if miss:
        raise RuntimeError(f"AI JSON missing keys {miss}. got={list(obj.keys())}")


def _safe_str(v: Any, fallback: str = "") -> str:
    s = str(v) if v is not None else ""
    s = s.strip()
    return s if s else fallback


def _detect_record_kind(record: Dict[str, Any], path_hint: str = "") -> str:
    """
    return: "error" | "action" | "unknown"
    - 파일 힌트 우선
    - 섞여 있으면 레코드 형태로 판별
    """
    ph = path_hint.lower()
    if "errors.jsonl" in ph or "/error/" in ph or "\\error\\" in ph:
        return "error"
    if "actions.jsonl" in ph or "/action/" in ph or "\\action\\" in ph:
        return "action"

    # 레코드 기반 판별(혼합 파일 대응)
    if "schema" in record and str(record["schema"]).startswith("ErrorEvent."):
        return "error"
    if "error" in record and isinstance(record.get("error"), dict):
        return "error"
    if "mysql_errno" in record or (isinstance(record.get("context"), dict) and "mysql_errno" in record["context"]):
        return "error"

    # action 쪽은 보통 target_fp / action_result / action 같은 키가 있음 (너 필터 기준)
    if "target_fp" in record or "action_result" in record or "action" in record:
        return "action"

    return "unknown"


@dataclass
class AIClient:
    model: str = "gpt-4o-mini"

    # file: db_Ai/ai_kit/ai/openai_client.py
    BASE_DIR = Path(__file__).resolve().parent           # db_Ai/ai_kit/ai
    PROMPTS_DIR = BASE_DIR / "prompts"                   # db_Ai/ai_kit/ai/prompts
    AI_KIT_DIR = BASE_DIR.parent                         # db_Ai/ai_kit
    PROJECT_ROOT = AI_KIT_DIR.parent                     # db_Ai

    ACTION_DIR = PROJECT_ROOT / "action"                 # db_Ai/action
    ACTION_FILE = ACTION_DIR / "actions.jsonl"           # db_Ai/action/actions.jsonl

    ERROR_DIR = PROJECT_ROOT / "error"                   # db_Ai/error
    ERROR_FILE = ERROR_DIR / "errors.jsonl"              # db_Ai/error/errors.jsonl

    # -------------------------
    # prompts
    # -------------------------
    def load_prompt_for_kind(self, kind: str) -> str:
        if kind == "action":
            p = self.PROMPTS_DIR / "action.md"
        elif kind == "error":
            p = self.PROMPTS_DIR / "error.md"
        else:
            raise RuntimeError(f"Unknown prompt kind: {kind}")

        if not p.exists():
            raise FileNotFoundError(f"Prompt not found: {p}")
        return p.read_text(encoding="utf-8")

    # -------------------------
    # action (기존 스키마 유지)
    # -------------------------
    def run_action_jsonl(
        self,
        *,
        record: Dict[str, Any],
        output_jsonl_path: Optional[str | Path] = None,
        temperature: float = 0.0,
        max_tokens: int = 700,
    ) -> Optional[Dict[str, Any]]:
        payload = filter_action_jsonl(record)
        if payload is None:
            return None

        system_prompt = self.load_prompt_for_kind("action")

        client = get_client()
        resp = client.chat.completions.create(
            model=self.model,
            temperature=temperature,
            max_tokens=max_tokens,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps({"action_result": payload}, ensure_ascii=False)},
            ],
            response_format={"type": "json_object"},
        )

        content = resp.choices[0].message.content
        if not content:
            raise RuntimeError("Empty response from OpenAI")

        try:
            ai = json.loads(content)
        except json.JSONDecodeError as e:
            raise RuntimeError(f"Invalid JSON from AI.\nRaw:\n{content}") from e

        # action은 items 스키마 유지
        _require_keys(ai, ("items",))
        items = ai.get("items") or []
        if not isinstance(items, list):
            raise RuntimeError(f"AI 'items' must be a list. got={type(items)}")

        it = items[0] if items else {}
        if not isinstance(it, dict):
            it = {}

        fp = _safe_str(it.get("fingerprint") or payload.get("target_fp") or "")
        sev = it.get("severity") if it.get("severity") in ("low", "medium", "high") else "low"

        out = {
            "ts_utc": utc_now_iso(),
            "fingerprint": fp,
            "severity": sev,
            "signals": _nonempty_list(it.get("signals"), "근거 신호 부족(입력/프롬프트 확인 필요)"),
            "suspicions": _nonempty_list(it.get("suspicions"), "원인 단정 불가(추가 정보 필요)"),
            "next_checks": _nonempty_list(it.get("next_checks"), "메트릭/로그 추가 확인 필요"),
        }

        if output_jsonl_path is not None:
            _append_jsonl(Path(output_jsonl_path), out)

        return out

    # -------------------------
    # ✅ error (네가 지정한 스키마 강제)
    # -------------------------
    def run_error_jsonl(
        self,
        *,
        record: Dict[str, Any],
        output_jsonl_path: Optional[str | Path] = None,
        temperature: float = 0.0,
        max_tokens: int = 700,
    ) -> Optional[Dict[str, Any]]:
        payload = record
        system_prompt = self.load_prompt_for_kind("error")

        client = get_client()
        resp = client.chat.completions.create(
            model=self.model,
            temperature=temperature,
            max_tokens=max_tokens,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps({"error_event": payload}, ensure_ascii=False)},
            ],
            response_format={"type": "json_object"},
        )

        content = resp.choices[0].message.content
        if not content:
            raise RuntimeError("Empty response from OpenAI")

        try:
            ai = json.loads(content)
        except json.JSONDecodeError as e:
            raise RuntimeError(f"Invalid JSON from AI.\nRaw:\n{content}") from e

        # ✅ 방향 강제: patch/diff 키가 오면 무조건 실패
        forbidden = ("patch", "diff", "changes", "unified_diff")
        bad = [k for k in forbidden if k in ai]
        if bad:
            raise RuntimeError(f"Forbidden keys in error triage output: {bad}. Must ask user first, no patch/diff.")

        # ✅ 새 스키마 강제
        _require_keys(ai, (
            "fingerprint", "severity", "title", "what_happened",
            "where", "ask_user", "files_needed", "safe_notes", "confidence"
        ))

        sev = str(ai["severity"]).upper()
        if sev not in ("ERROR", "CRITICAL"):
            raise RuntimeError(f"AI 'severity' must be ERROR|CRITICAL. got={ai['severity']}")
        ai["severity"] = sev

        # where 구조 체크
        if not isinstance(ai["where"], dict) or "top_frame" not in ai["where"] or "stack_head" not in ai["where"]:
            raise RuntimeError("AI 'where' must include top_frame and stack_head")

        # ask_user 구조 체크
        if not isinstance(ai["ask_user"], dict) or "question" not in ai["ask_user"]:
            raise RuntimeError("AI 'ask_user' must include question")

        # files_needed 타입 체크
        if not isinstance(ai["files_needed"], list):
            raise RuntimeError("AI 'files_needed' must be a list")
        if len(ai["files_needed"]) > 3:
            ai["files_needed"] = ai["files_needed"][:3]  # 안전 컷

        # confidence clamp
        try:
            conf = float(ai["confidence"])
        except Exception:
            conf = 0.0
        ai["confidence"] = max(0.0, min(1.0, conf))

        out = ai

        if output_jsonl_path is not None:
            _append_jsonl(Path(output_jsonl_path), out)

        return out


    # -------------------------
    # ✅ mixed runner: action/error가 같이 들어와도 처리
    # -------------------------
    def run_from_jsonl_files(
        self,
        *,
        input_paths: List[str | Path],
        output_action_jsonl_path: Optional[str | Path] = None,
        output_error_jsonl_path: Optional[str | Path] = None,
        overwrite_output: bool = True,
        temperature: float = 0.0,
        max_tokens_action: int = 700,
        max_tokens_error: int = 900,
    ) -> Iterator[Tuple[str, Dict[str, Any]]]:
        """
        input_paths에 action.jsonl / errors.jsonl / mixed.jsonl 어떤 조합이 와도 됨.
        반환: ("action"|"error", result_dict)
        """
        if overwrite_output:
            if output_action_jsonl_path is not None:
                Path(output_action_jsonl_path).write_text("", encoding="utf-8")
            if output_error_jsonl_path is not None:
                Path(output_error_jsonl_path).write_text("", encoding="utf-8")

        for p in input_paths:
            path = Path(p)
            if not path.exists():
                raise FileNotFoundError(f"Input JSONL file not found: {path}")

            path_hint = str(path)
            for rec in _iter_jsonl_records(path):
                kind = _detect_record_kind(rec, path_hint=path_hint)

                if kind == "action":
                    result = self.run_action_jsonl(
                        record=rec,
                        output_jsonl_path=output_action_jsonl_path,
                        temperature=temperature,
                        max_tokens=max_tokens_action,
                    )
                    if result is not None:
                        yield ("action", result)
                    continue

                if kind == "error":
                    result = self.run_error_jsonl(
                        record=rec,
                        output_jsonl_path=output_error_jsonl_path,
                        temperature=temperature,
                        max_tokens=max_tokens_error,
                    )
                    if result is not None:
                        yield ("error", result)
                    continue

                # unknown은 스킵(원하면 여기서 경고 로그/파일로 남겨도 됨)
                continue


if __name__ == "__main__":
    client = AIClient()

    output_action = AIClient.BASE_DIR / "result_action.jsonl"
    output_error = AIClient.BASE_DIR / "result_error.jsonl"

    inputs = [
        client.ACTION_FILE,
        client.ERROR_FILE,
        # 혼합 파일이 있으면 여기에 추가 가능:
        # AIClient.PROJECT_ROOT / "mixed" / "mixed.jsonl",
    ]

    print("[INFO] inputs:")
    for i in inputs:
        print(" -", i)

    print(f"[INFO] Writing action results to: {output_action}")
    print(f"[INFO] Writing error results  to: {output_error}")

    a = e = 0
    for kind, result in client.run_from_jsonl_files(
        input_paths=[Path(x) for x in inputs],
        output_action_jsonl_path=output_action,
        output_error_jsonl_path=output_error,
        overwrite_output=True,
    ):
        if kind == "action":
            a += 1
        else:
            e += 1

    print(f"[DONE] processed action={a}, error={e}")
