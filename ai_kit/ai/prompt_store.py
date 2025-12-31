from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil

try:
    # Python 3.9+ (패키지 데이터 안전 로드)
    from importlib.resources import files as rfiles
except Exception:  # pragma: no cover
    rfiles = None  # type: ignore


@dataclass(frozen=True)
class PromptStore:
    """
    외부 프로젝트에서 import해서 쓰는 프롬프트 저장소.
    우선순위:
      1) user_dir/prompts/{name}.md (유저가 수정 가능한 곳)
      2) package prompts/{name}.md (배포된 기본값)
    필요 시 package 프롬프트를 user_dir로 복사(bootstrap) 가능.
    """
    user_dir: Path | None = None

    def __post_init__(self) -> None:
        ud = self.user_dir or (Path.home() / ".ai_kit")
        object.__setattr__(self, "user_dir", ud)

    @property
    def user_prompts_dir(self) -> Path:
        return (self.user_dir / "prompts").resolve()

    def bootstrap(self, overwrite: bool = False) -> None:
        """
        기본 프롬프트를 유저 디렉토리로 복사해둔다.
        overwrite=False면 기존 파일은 건드리지 않음.
        """
        self.user_prompts_dir.mkdir(parents=True, exist_ok=True)
        for name in ("predictor", "fixer"):
            dst = self.user_prompts_dir / f"{name}.md"
            if dst.exists() and not overwrite:
                continue
            dst.write_text(self._read_from_package(name), encoding="utf-8")

    def load(self, name: str) -> str:
        if name not in ("predictor", "fixer"):
            raise ValueError(f"Unknown prompt name: {name}")

        # 1) user prompt 우선
        up = self.user_prompts_dir / f"{name}.md"
        if up.exists():
            return up.read_text(encoding="utf-8")

        # 2) package prompt
        return self._read_from_package(name)

    def _read_from_package(self, name: str) -> str:
        # 패키지에 포함된 prompts/{name}.md를 읽는다
        if rfiles is None:
            # fallback: 상대경로(개발 환경)
            here = Path(__file__).resolve().parent
            p = here / "prompts" / f"{name}.md"
            return p.read_text(encoding="utf-8")

        pkg = rfiles("ai_kit")  # type: ignore[arg-type]
        p = pkg.joinpath("prompts").joinpath(f"{name}.md")
        return p.read_text(encoding="utf-8")
