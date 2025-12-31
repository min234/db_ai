from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Dict

from openai import OpenAI


@dataclass
class AIClient:
    """
    Minimal OpenAI client wrapper.
    - prompt: md 파일에서 읽은 시스템 프롬프트
    - payload: dict (JSON serializable)
    - output: JSON only
    """
    api_key: str | None = None
    model: str = "gpt-4o-mini"  

    def __post_init__(self) -> None:
        self.client = OpenAI(api_key=self.api_key)

    def run_json(
        self,
        *,
        system_prompt: str,
        payload: Dict[str, Any],
        temperature: float = 0.0,
        max_tokens: int = 800,
    ) -> Dict[str, Any]:
        """
        Execute a single ChatCompletion call.
        Enforces JSON-only output.
        """
        user_content = json.dumps(payload, ensure_ascii=False)

        response = self.client.chat.completions.create(
            model=self.model,
            temperature=temperature,
            max_tokens=max_tokens,
            messages=[
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": user_content,
                },
            ],
            response_format={"type": "json_object"},
        )

        content = response.choices[0].message.content
        if not content:
            raise RuntimeError("Empty response from OpenAI")

        try:
            return json.loads(content)
        except json.JSONDecodeError as e:
            raise RuntimeError(
                f"AI did not return valid JSON.\nRaw output:\n{content}"
            ) from e
