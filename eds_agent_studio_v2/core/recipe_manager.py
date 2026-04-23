"""
EDS Agent Studio V2 - Recipe Manager
ChromaDB + JSON으로 레시피 관리.
- 저장: JSON 파일 + ChromaDB 벡터
- 검색: 1차 전체 스펙트럼, 2차 ROI 재평가
- 관리: CRUD, 필터링
"""

import json
import os
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from .feature_extractor import (
    build_search_vector,
    extract_spectrum_features,
    extract_roi_features,
    normalize_feature_vector,
    make_recipe_description_text,
    resample_spectrum,
    STANDARD_RANGE_KEV,
)
from .embedding_service import EmbeddingService


# ── 컬렉션 이름 ──────────────────────────────────────────────────────────
COLLECTION_FULL = "recipes_full_spectrum"
COLLECTION_ROI = "recipes_roi_features"
COLLECTION_TEXT = "recipes_text"


def _new_recipe_id() -> str:
    return "r_" + datetime.now().strftime("%Y%m%d_%H%M%S_") + uuid.uuid4().hex[:6]


def _sanitize_metadata(meta: Dict) -> Dict:
    """ChromaDB 메타데이터는 str/int/float/bool만 허용."""
    clean = {}
    for k, v in meta.items():
        if v is None:
            continue
        if isinstance(v, (str, int, float, bool)):
            clean[k] = v
        elif isinstance(v, (list, tuple)):
            clean[k] = ", ".join(str(x) for x in v)
        else:
            clean[k] = str(v)
    return clean


class RecipeManager:
    """레시피 저장/검색/관리."""

    def __init__(self, recipes_dir: Path, vector_db_dir: Path,
                 embedding_service: EmbeddingService):
        self.recipes_dir = Path(recipes_dir)
        self.vector_db_dir = Path(vector_db_dir)
        self.embedding = embedding_service

        self.recipes_dir.mkdir(parents=True, exist_ok=True)
        self.vector_db_dir.mkdir(parents=True, exist_ok=True)

        self._client = None
        self._col_full = None
        self._col_roi = None
        self._col_text = None

    # ── ChromaDB 초기화 ──────────────────────────────────────────────

    def _ensure_db(self):
        if self._client is not None:
            return
        try:
            import chromadb
            self._client = chromadb.PersistentClient(path=str(self.vector_db_dir))
            self._col_full = self._client.get_or_create_collection(COLLECTION_FULL)
            self._col_roi = self._client.get_or_create_collection(COLLECTION_ROI)
            self._col_text = self._client.get_or_create_collection(COLLECTION_TEXT)
        except ImportError:
            raise RuntimeError(
                "chromadb가 설치되지 않았습니다. pip install chromadb"
            )

    # ── 저장 ────────────────────────────────────────────────────────

    def save_recipe(self, recipe: Dict,
                     spectrum_x: np.ndarray = None,
                     spectrum_y: np.ndarray = None,
                     skip_vectors: bool = False) -> str:
        """
        레시피 저장.
        - recipe: 레시피 JSON (id 없으면 자동 생성)
        - spectrum_x/y: 스펙트럼 원본 (벡터화용)
        - skip_vectors: True면 JSON만 저장하고 벡터 재생성은 나중에
        """
        # ID 확보
        if not recipe.get("recipe_id"):
            recipe["recipe_id"] = _new_recipe_id()
        if not recipe.get("created"):
            recipe["created"] = datetime.now().isoformat(timespec="seconds")

        rid = recipe["recipe_id"]

        # JSON 파일 저장
        json_path = self.recipes_dir / f"{rid}.json"
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(recipe, f, indent=2, ensure_ascii=False, default=str)

        # 벡터 DB 저장
        if not skip_vectors and spectrum_x is not None and spectrum_y is not None:
            try:
                self._index_recipe(recipe, spectrum_x, spectrum_y)
            except Exception as e:
                print(f"[RecipeManager] 벡터 인덱싱 실패 ({rid}): {e}")

        return rid

    def _index_recipe(self, recipe: Dict,
                       spectrum_x: np.ndarray,
                       spectrum_y: np.ndarray):
        """ChromaDB에 벡터 저장."""
        self._ensure_db()
        rid = recipe["recipe_id"]

        # 메타데이터 구성
        setup = recipe.get("analysis_setup", {})
        source = recipe.get("source_data", {})
        meta = _sanitize_metadata({
            "name": recipe.get("name", ""),
            "author": recipe.get("author", ""),
            "created": recipe.get("created", ""),
            "target_elements": setup.get("target_elements", []),
            "background_elements": setup.get("background_elements", []),
            "file_type": source.get("file_type", ""),
            "dataset_type": source.get("dataset_type", ""),
            "template_id": recipe.get("template_id", ""),
            "analysis_xmin": (setup.get("analysis_range", [0, 0])[0]
                              if setup.get("analysis_range") else 0.0),
            "analysis_xmax": (setup.get("analysis_range", [0, 0])[1]
                              if setup.get("analysis_range") else 0.0),
        })

        # 1. 텍스트 임베딩
        desc = make_recipe_description_text(recipe)
        text_emb = self.embedding.encode_one(desc).tolist()

        # 2. 전체 스펙트럼 벡터 (리샘플링 + 정규화 + 텍스트 임베딩)
        full_vec = build_search_vector(
            spectrum_x, spectrum_y, text_embedding=np.array(text_emb)
        ).tolist()

        # 3. ROI 특성 벡터
        roi = setup.get("analysis_range", STANDARD_RANGE_KEV)
        roi_features = extract_roi_features(spectrum_x, spectrum_y, roi)
        roi_feat_vec = list(roi_features.values())
        # 차원 부족하면 패딩
        while len(roi_feat_vec) < 16:
            roi_feat_vec.append(0.0)

        # 기존 것 있으면 업데이트
        try:
            self._col_full.delete(ids=[rid])
            self._col_roi.delete(ids=[rid])
            self._col_text.delete(ids=[rid])
        except Exception:
            pass

        self._col_full.add(ids=[rid], embeddings=[full_vec], metadatas=[meta])
        self._col_roi.add(ids=[rid], embeddings=[roi_feat_vec], metadatas=[meta])
        self._col_text.add(ids=[rid], embeddings=[text_emb],
                           metadatas=[meta], documents=[desc])

    # ── 조회 ────────────────────────────────────────────────────────

    def load_recipe(self, recipe_id: str) -> Optional[Dict]:
        json_path = self.recipes_dir / f"{recipe_id}.json"
        if not json_path.exists():
            return None
        with open(json_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def list_all(self) -> List[Dict]:
        """모든 레시피 메타데이터 리스트."""
        out = []
        for p in sorted(self.recipes_dir.glob("*.json")):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    out.append(json.load(f))
            except Exception:
                continue
        return out

    def list_summary(self) -> List[Dict]:
        """테이블용 간단한 요약."""
        out = []
        for r in self.list_all():
            setup = r.get("analysis_setup", {})
            source = r.get("source_data", {})
            out.append({
                "recipe_id": r.get("recipe_id", ""),
                "name": r.get("name", ""),
                "author": r.get("author", ""),
                "created": r.get("created", "")[:10],
                "elements": ", ".join(setup.get("target_elements", [])),
                "dataset_type": source.get("dataset_type", ""),
                "template_id": r.get("template_id", ""),
            })
        return out

    # ── 수정/삭제/복제 ──────────────────────────────────────────────

    def delete_recipe(self, recipe_id: str) -> bool:
        json_path = self.recipes_dir / f"{recipe_id}.json"
        deleted = False
        if json_path.exists():
            json_path.unlink()
            deleted = True
        # 벡터DB에서도 삭제
        try:
            self._ensure_db()
            self._col_full.delete(ids=[recipe_id])
            self._col_roi.delete(ids=[recipe_id])
            self._col_text.delete(ids=[recipe_id])
        except Exception:
            pass
        return deleted

    def update_recipe(self, recipe: Dict,
                       spectrum_x: np.ndarray = None,
                       spectrum_y: np.ndarray = None) -> bool:
        """레시피 수정 (JSON + 벡터 재인덱싱)."""
        rid = recipe.get("recipe_id")
        if not rid:
            return False
        # JSON 덮어쓰기
        json_path = self.recipes_dir / f"{rid}.json"
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(recipe, f, indent=2, ensure_ascii=False, default=str)
        # 벡터 업데이트
        if spectrum_x is not None and spectrum_y is not None:
            try:
                self._index_recipe(recipe, spectrum_x, spectrum_y)
            except Exception as e:
                print(f"[RecipeManager] update 벡터 실패: {e}")
        return True

    def duplicate_recipe(self, recipe_id: str, new_name: str = None) -> Optional[str]:
        orig = self.load_recipe(recipe_id)
        if not orig:
            return None
        new = dict(orig)
        new["recipe_id"] = _new_recipe_id()
        new["created"] = datetime.now().isoformat(timespec="seconds")
        if new_name:
            new["name"] = new_name
        else:
            new["name"] = (orig.get("name", "") + " (복제)").strip()
        # 아티팩트 경로는 새로 만들어야 하므로 제거
        new.pop("artifacts", None)
        json_path = self.recipes_dir / f"{new['recipe_id']}.json"
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(new, f, indent=2, ensure_ascii=False, default=str)
        return new["recipe_id"]

    # ── 검색 ────────────────────────────────────────────────────────

    def search(self, spectrum_x: np.ndarray, spectrum_y: np.ndarray,
                metadata_text: str = "", top_k: int = 5,
                filters: Optional[Dict] = None) -> List[Dict]:
        """
        2단계 검색.
        1) 전체 스펙트럼 + 텍스트로 상위 후보 뽑기
        2) 각 후보의 ROI를 새 데이터에 적용하여 재평가
        """
        self._ensure_db()

        # 1차: 전체 스펙트럼 벡터
        text_emb = None
        if metadata_text:
            try:
                text_emb = self.embedding.encode_one(metadata_text)
            except Exception:
                text_emb = None
        query_vec = build_search_vector(spectrum_x, spectrum_y,
                                         text_embedding=text_emb).tolist()

        where = filters if filters else None
        try:
            res = self._col_full.query(
                query_embeddings=[query_vec],
                n_results=min(top_k * 4, 50),
                where=where,
            )
        except Exception as e:
            print(f"[RecipeManager] 1차 검색 실패: {e}")
            return []

        candidate_ids = res.get("ids", [[]])[0] if res.get("ids") else []
        distances = res.get("distances", [[]])[0] if res.get("distances") else []

        # 2차: 각 후보의 ROI로 재평가
        scored = []
        for i, rid in enumerate(candidate_ids):
            recipe = self.load_recipe(rid)
            if not recipe:
                continue
            setup = recipe.get("analysis_setup", {})
            roi = setup.get("analysis_range", STANDARD_RANGE_KEV)

            # 새 데이터에 이 ROI 적용
            roi_features_new = extract_roi_features(spectrum_x, spectrum_y, roi)
            roi_sig = float(roi_features_new.get("roi_signal_ratio", 0.0))

            # 1차 거리 + ROI 신호 비율 결합
            full_score = 1.0 - min(distances[i] / 10.0, 1.0) if i < len(distances) else 0.5
            roi_score = min(roi_sig * 3.0, 1.0)
            combined = 0.6 * full_score + 0.4 * roi_score

            scored.append({
                "recipe_id": rid,
                "recipe": recipe,
                "full_similarity": full_score,
                "roi_signal_ratio": roi_sig,
                "combined_score": combined,
                "roi_features_in_new_data": roi_features_new,
            })

        scored.sort(key=lambda d: -d["combined_score"])
        return scored[:top_k]

    # ── 필터 조회 ───────────────────────────────────────────────────

    def list_by_filter(self, element: str = None, author: str = None) -> List[Dict]:
        out = []
        for r in self.list_all():
            setup = r.get("analysis_setup", {})
            if element and element not in setup.get("target_elements", []):
                continue
            if author and r.get("author", "") != author:
                continue
            out.append(r)
        return out

    # ── 벡터 재생성 ─────────────────────────────────────────────────

    def rebuild_vectors(self, progress_callback=None) -> Tuple[int, int]:
        """모든 레시피의 벡터 재생성. (임베딩 모델 변경 시 사용)"""
        self._ensure_db()
        # 기존 컬렉션 비우기
        try:
            self._client.delete_collection(COLLECTION_FULL)
            self._client.delete_collection(COLLECTION_ROI)
            self._client.delete_collection(COLLECTION_TEXT)
        except Exception:
            pass
        self._col_full = self._client.get_or_create_collection(COLLECTION_FULL)
        self._col_roi = self._client.get_or_create_collection(COLLECTION_ROI)
        self._col_text = self._client.get_or_create_collection(COLLECTION_TEXT)

        recipes = self.list_all()
        total = len(recipes)
        success = 0
        for i, r in enumerate(recipes):
            if progress_callback:
                progress_callback(i, total, r.get("name", ""))
            # 스펙트럼 데이터가 레시피에 스냅샷으로 저장되어 있어야 함
            spec = r.get("spectrum_snapshot", {})
            x = np.asarray(spec.get("x", []), dtype=float)
            y = np.asarray(spec.get("y", []), dtype=float)
            if x.size < 2 or y.size < 2:
                continue
            try:
                self._index_recipe(r, x, y)
                success += 1
            except Exception as e:
                print(f"[RecipeManager] 재인덱싱 실패 {r.get('recipe_id')}: {e}")
        if progress_callback:
            progress_callback(total, total, "완료")
        return success, total

    def stats(self) -> Dict:
        all_recipes = self.list_all()
        elements = set()
        authors = set()
        types = set()
        for r in all_recipes:
            elements.update(r.get("analysis_setup", {}).get("target_elements", []))
            if r.get("author"):
                authors.add(r["author"])
            if r.get("source_data", {}).get("dataset_type"):
                types.add(r["source_data"]["dataset_type"])

        try:
            self._ensure_db()
            vec_count = self._col_full.count()
        except Exception:
            vec_count = 0

        return {
            "total_recipes": len(all_recipes),
            "indexed_vectors": vec_count,
            "unique_elements": sorted(elements),
            "unique_authors": sorted(authors),
            "dataset_types": sorted(types),
        }
