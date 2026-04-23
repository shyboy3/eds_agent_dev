"""
EDS Agent Studio V2 - Embedding Service
sentence-transformers 래퍼. 모델 교체 가능.
"""

import os
import threading
from pathlib import Path
from typing import List, Optional

import numpy as np


class EmbeddingService:
    """
    텍스트 임베딩 서비스.
    모델은 lazy loading (실제 호출 시 로드).
    """

    def __init__(self, model_name: str = "paraphrase-multilingual-MiniLM-L12-v2"):
        self.model_name = model_name
        self._model = None
        self._dim = None
        self._lock = threading.Lock()

    def _load(self):
        if self._model is not None:
            return
        with self._lock:
            if self._model is not None:
                return
            try:
                from sentence_transformers import SentenceTransformer
                self._model = SentenceTransformer(self.model_name)
                # 샘플 임베딩으로 차원 확인
                sample = self._model.encode(["test"], convert_to_numpy=True)
                self._dim = int(sample.shape[1])
            except Exception as e:
                raise RuntimeError(
                    f"임베딩 모델 '{self.model_name}' 로드 실패: {e}\n"
                    f"  pip install sentence-transformers 를 실행하세요.\n"
                    f"  또는 설정에서 다른 모델을 선택하세요."
                )

    def encode(self, texts: List[str]) -> np.ndarray:
        """텍스트 리스트 → 임베딩 벡터 배열 (N, dim)."""
        self._load()
        if not texts:
            return np.zeros((0, self._dim or 384), dtype=np.float32)
        return np.asarray(
            self._model.encode(texts, convert_to_numpy=True, show_progress_bar=False),
            dtype=np.float32,
        )

    def encode_one(self, text: str) -> np.ndarray:
        """단일 텍스트 → 임베딩 벡터."""
        return self.encode([text])[0]

    @property
    def dimension(self) -> int:
        """임베딩 차원 (모델 로드 후에만 확실함)."""
        self._load()
        return self._dim

    def change_model(self, new_model_name: str):
        """모델 교체. 기존 모델은 메모리에서 해제."""
        if new_model_name == self.model_name:
            return
        self.model_name = new_model_name
        self._model = None
        self._dim = None

    def is_loaded(self) -> bool:
        return self._model is not None

    @staticmethod
    def suggest_models() -> List[dict]:
        """사용자에게 추천할 모델 목록."""
        return [
            {
                "name": "paraphrase-multilingual-MiniLM-L12-v2",
                "size": "120 MB",
                "dim": 384,
                "description": "빠른 속도, 한국어/영어 지원",
            },
            {
                "name": "paraphrase-multilingual-mpnet-base-v2",
                "size": "970 MB",
                "dim": 768,
                "description": "중간 속도, 더 정확한 의미 검색",
            },
            {
                "name": "intfloat/multilingual-e5-large",
                "size": "2.2 GB",
                "dim": 1024,
                "description": "느림, 최고 정확도",
            },
            {
                "name": "BAAI/bge-m3",
                "size": "2.3 GB",
                "dim": 1024,
                "description": "느림, 최신 모델",
            },
        ]


# ── 전역 싱글톤 ─────────────────────────────────────────────────────────

_service: Optional[EmbeddingService] = None


def get_embedding_service(model_name: str = None) -> EmbeddingService:
    global _service
    if _service is None:
        _service = EmbeddingService(
            model_name=model_name or "paraphrase-multilingual-MiniLM-L12-v2"
        )
    elif model_name and model_name != _service.model_name:
        _service.change_model(model_name)
    return _service
