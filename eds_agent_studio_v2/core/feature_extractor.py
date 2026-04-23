"""
EDS Agent Studio V2 - Feature Extractor
레시피 검색용 스펙트럼/맵 특성 추출.
"""

import numpy as np
from typing import Any, Dict, List, Optional, Tuple


# 표준화된 분석 범위 (모든 스펙트럼을 이 범위로 리샘플링하여 비교)
STANDARD_RANGE_KEV = (0.3, 15.0)
STANDARD_BINS = 500


def resample_spectrum(x: np.ndarray, y: np.ndarray,
                      target_range: Tuple[float, float] = STANDARD_RANGE_KEV,
                      bins: int = STANDARD_BINS) -> np.ndarray:
    """스펙트럼을 고정 범위/bin으로 리샘플링."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    if x.size < 2 or y.size < 2:
        return np.zeros(bins, dtype=float)

    x_new = np.linspace(target_range[0], target_range[1], bins)
    y_new = np.interp(x_new, x, y, left=0.0, right=0.0)
    return y_new


def extract_spectrum_features(x: np.ndarray, y: np.ndarray) -> Dict[str, float]:
    """스펙트럼 정량적 특성 추출."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    if x.size < 2 or y.size < 2:
        return {
            "total_counts": 0.0, "max_intensity": 0.0, "mean_intensity": 0.0,
            "snr": 0.0, "peak_count_estimate": 0, "dominant_peak_energy": 0.0,
            "energy_range_min": 0.0, "energy_range_max": 0.0,
        }

    total = float(np.sum(y))
    mx = float(np.max(y))
    mn = float(np.mean(y))

    # SNR: 가장 낮은 10% 구간의 std를 noise로 추정
    sorted_y = np.sort(y)
    noise_std = float(np.std(sorted_y[:max(5, len(y)//10)]))
    snr = float(mx / noise_std) if noise_std > 1e-9 else 0.0

    # 간이 피크 카운트 (prominence > mean)
    try:
        from scipy.signal import find_peaks
        peaks, _ = find_peaks(y, prominence=max(mn, mx * 0.05))
        peak_count = int(len(peaks))
        if len(peaks):
            dominant = float(x[peaks[np.argmax(y[peaks])]])
        else:
            dominant = float(x[int(np.argmax(y))])
    except Exception:
        peak_count = 0
        dominant = float(x[int(np.argmax(y))])

    return {
        "total_counts": total,
        "max_intensity": mx,
        "mean_intensity": mn,
        "snr": snr,
        "peak_count_estimate": peak_count,
        "dominant_peak_energy": dominant,
        "energy_range_min": float(x[0]),
        "energy_range_max": float(x[-1]),
    }


def extract_roi_features(x: np.ndarray, y: np.ndarray,
                          roi: Tuple[float, float]) -> Dict[str, float]:
    """특정 ROI 범위에서 특성 추출."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    lo, hi = float(roi[0]), float(roi[1])
    mask = (x >= lo) & (x <= hi)

    if not np.any(mask):
        return {
            "roi_total": 0.0, "roi_max": 0.0, "roi_mean": 0.0,
            "roi_peak_energy": 0.0, "roi_signal_ratio": 0.0,
        }

    xr = x[mask]
    yr = y[mask]

    total_in_roi = float(np.sum(yr))
    total_full = float(np.sum(y))
    ratio = total_in_roi / total_full if total_full > 1e-9 else 0.0

    return {
        "roi_total": total_in_roi,
        "roi_max": float(np.max(yr)),
        "roi_mean": float(np.mean(yr)),
        "roi_peak_energy": float(xr[int(np.argmax(yr))]),
        "roi_signal_ratio": ratio,
    }


def normalize_feature_vector(features: Dict[str, float]) -> List[float]:
    """특성 딕셔너리를 정규화된 벡터로 변환 (임베딩 결합용)."""
    # 각 특성별 스케일 정규화
    vec = [
        np.log1p(features.get("total_counts", 0.0)) / 20.0,         # ~0..1
        np.log1p(features.get("max_intensity", 0.0)) / 15.0,
        np.log1p(features.get("mean_intensity", 0.0)) / 10.0,
        min(features.get("snr", 0.0) / 100.0, 1.0),
        min(features.get("peak_count_estimate", 0) / 30.0, 1.0),
        features.get("dominant_peak_energy", 0.0) / 20.0,
        features.get("energy_range_min", 0.0) / 20.0,
        features.get("energy_range_max", 0.0) / 20.0,
    ]
    return [float(v) for v in vec]


def build_search_vector(x: np.ndarray, y: np.ndarray,
                         text_embedding: Optional[np.ndarray] = None) -> np.ndarray:
    """1차 검색용: 리샘플링된 스펙트럼 + 정규화 특성 + 텍스트 임베딩."""
    # 1. 리샘플링된 스펙트럼 (정규화)
    y_resampled = resample_spectrum(x, y)
    max_y = float(np.max(y_resampled))
    if max_y > 1e-9:
        y_resampled = y_resampled / max_y

    # 2. 정량 특성
    stats = extract_spectrum_features(x, y)
    feat_vec = np.array(normalize_feature_vector(stats), dtype=np.float32)

    parts = [y_resampled.astype(np.float32), feat_vec]

    if text_embedding is not None:
        parts.append(np.asarray(text_embedding, dtype=np.float32))

    return np.concatenate(parts)


def extract_element_ratios(solution: Optional[Dict],
                           elements: List[str]) -> Dict[str, float]:
    """피팅 솔루션에서 원소별 강도 비율 추출."""
    if not solution or not elements:
        return {}
    components = solution.get("components", [])
    by_element = {}
    for c in components:
        el = c.get("element")
        if el in elements:
            by_element.setdefault(el, 0.0)
            by_element[el] += float(c.get("area", 0.0))
    total = sum(by_element.values())
    if total < 1e-9:
        return {el: 0.0 for el in elements}
    return {el: v / total for el, v in by_element.items()}


def make_recipe_description_text(recipe: Dict) -> str:
    """레시피 메타를 하나의 텍스트로 결합 (임베딩용)."""
    parts = []
    parts.append(recipe.get("name", ""))
    parts.append(recipe.get("description", ""))

    setup = recipe.get("analysis_setup", {})
    if setup.get("target_elements"):
        parts.append("Target elements: " + ", ".join(setup["target_elements"]))
    if setup.get("background_elements"):
        parts.append("Background: " + ", ".join(setup["background_elements"]))

    src = recipe.get("source_data", {})
    if src.get("file_type"):
        parts.append(f"File type: {src['file_type']}")
    if src.get("dataset_type"):
        parts.append(f"Dataset: {src['dataset_type']}")

    priors = setup.get("data_hint_priors", {})
    enabled = [k for k, v in priors.items() if v]
    if enabled:
        parts.append("Category: " + ", ".join(enabled))

    return " | ".join(p for p in parts if p)
