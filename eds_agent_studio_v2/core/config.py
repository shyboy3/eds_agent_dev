"""
EDS Agent Studio V2 - Config
설정 파일 로드 및 경로 처리.
"""

import json
import os
import sys
from pathlib import Path
from typing import Any, Dict


ROOT = Path(__file__).parent.parent.resolve()


def _resolve_path(p: str) -> Path:
    """상대경로면 ROOT 기준으로, 절대경로면 그대로."""
    if not p:
        return Path()
    path = Path(p)
    if path.is_absolute():
        return path
    return (ROOT / p).resolve()


def _find_eds_engine(configured: str = "") -> str:
    """eds_v18 엔진 경로 자동 탐색."""
    def _check(p: Path) -> str:
        if p.exists() and (p / "app").exists() and (p / "app" / "ui" / "main_window.py").exists():
            return str(p.resolve())
        return ""

    # 1) config로 지정된 경로
    if configured:
        r = _check(Path(configured))
        if r:
            return r

    # 2) 환경 변수
    env = os.environ.get("EDS_ENGINE_PATH", "").strip()
    if env:
        r = _check(Path(env))
        if r:
            return r

    # 3) ROOT 기준 상위 6단계 탐색
    base = ROOT
    for _ in range(6):
        for name in ("eds_v1872", "eds_v18", "eds_v17"):
            r = _check(base / name)
            if r:
                return r
        if base.parent == base:
            break
        base = base.parent

    return ""


class Config:
    """설정 관리자. 경로는 자동으로 절대경로로 변환."""

    def __init__(self, config_path: Path = None):
        self.config_path = config_path or (ROOT / "config.json")
        self._data: Dict[str, Any] = {}
        self.load()

    def load(self):
        if self.config_path.exists():
            with open(self.config_path, "r", encoding="utf-8") as f:
                self._data = json.load(f)
        else:
            self._data = {}
        self._ensure_defaults()
        self._resolve_paths()

    def save(self):
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump(self._data, f, indent=2, ensure_ascii=False)

    def _ensure_defaults(self):
        self._data.setdefault("paths", {})
        self._data.setdefault("llm", {})
        self._data.setdefault("embedding", {})
        self._data.setdefault("ui", {})

        paths = self._data["paths"]
        paths.setdefault("eds_v18_engine", "")
        paths.setdefault("recipes_dir", "./data/recipes")
        paths.setdefault("vector_db_dir", "./data/vector_db")
        paths.setdefault("templates_dir", "./templates")
        paths.setdefault("reports_output_dir", "./data/reports")
        paths.setdefault("logs_dir", "./data/logs")

        llm = self._data["llm"]
        llm.setdefault("ollama_url", "http://localhost:11435")
        llm.setdefault("ollama_model", "qwen3:32b")

        emb = self._data["embedding"]
        emb.setdefault("model", "paraphrase-multilingual-MiniLM-L12-v2")

        ui = self._data["ui"]
        ui.setdefault("start_window_width", 700)
        ui.setdefault("start_window_height", 520)
        ui.setdefault("expert_window_width", 1900)
        ui.setdefault("expert_window_height", 1300)

    def _resolve_paths(self):
        """모든 경로를 절대경로로 변환 + 폴더 생성."""
        paths = self._data["paths"]

        # EDS 엔진
        engine = _find_eds_engine(paths.get("eds_v18_engine", ""))
        paths["eds_v18_engine"] = engine  # 탐색 결과 저장

        # 데이터 폴더들
        for key in ("recipes_dir", "vector_db_dir", "templates_dir",
                    "reports_output_dir", "logs_dir"):
            resolved = _resolve_path(paths.get(key, ""))
            paths[key] = str(resolved)
            # 폴더 자동 생성
            try:
                resolved.mkdir(parents=True, exist_ok=True)
            except Exception:
                pass

    # ── 접근자 ─────────────────────────────────────────────────

    @property
    def eds_engine_path(self) -> str:
        return self._data["paths"]["eds_v18_engine"]

    @property
    def recipes_dir(self) -> Path:
        return Path(self._data["paths"]["recipes_dir"])

    @property
    def vector_db_dir(self) -> Path:
        return Path(self._data["paths"]["vector_db_dir"])

    @property
    def templates_dir(self) -> Path:
        return Path(self._data["paths"]["templates_dir"])

    @property
    def reports_output_dir(self) -> Path:
        return Path(self._data["paths"]["reports_output_dir"])

    @property
    def logs_dir(self) -> Path:
        return Path(self._data["paths"]["logs_dir"])

    @property
    def ollama_url(self) -> str:
        return self._data["llm"]["ollama_url"]

    @ollama_url.setter
    def ollama_url(self, v: str):
        self._data["llm"]["ollama_url"] = v

    @property
    def ollama_model(self) -> str:
        return self._data["llm"]["ollama_model"]

    @ollama_model.setter
    def ollama_model(self, v: str):
        self._data["llm"]["ollama_model"] = v

    @property
    def embedding_model(self) -> str:
        return self._data["embedding"]["model"]

    @embedding_model.setter
    def embedding_model(self, v: str):
        self._data["embedding"]["model"] = v

    def get_ui(self, key: str, default: Any = None) -> Any:
        return self._data["ui"].get(key, default)

    def to_dict(self) -> Dict:
        return self._data


# ── 전역 싱글톤 ─────────────────────────────────────────────────────────

_config: Config = None


def get_config() -> Config:
    global _config
    if _config is None:
        _config = Config()
    return _config


def setup_paths(config: Config):
    """프로젝트 경로를 sys.path에 추가."""
    # eds_agent_studio_v2의 부모 폴더 (패키지 import용)
    parent = str(ROOT.parent)
    if parent not in sys.path:
        sys.path.insert(0, parent)

    # eds_v18 엔진 경로
    engine = config.eds_engine_path
    if engine and engine not in sys.path:
        sys.path.insert(0, engine)
        os.environ["EDS_ENGINE_PATH"] = engine


def remove_proxy_env():
    """로컬 Ollama 통신을 위해 프록시 환경변수 제거."""
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY",
              "http_proxy", "https_proxy", "all_proxy"):
        os.environ.pop(k, None)
    os.environ.setdefault("NO_PROXY", "localhost,127.0.0.1,::1")
