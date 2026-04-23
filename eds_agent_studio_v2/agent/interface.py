"""
EDS Agent Studio V2 - GUI Interface
Agent가 eds_v1872 MainWindow를 제어하는 인터페이스.
모든 GUI 조작은 win.after()를 통해 메인 스레드에서 실행.

v18.8.1 대응:
- Analysis EDS_SI / Analysis HAADF 선택 분리
- Scan data hints 기능 사용
- 카테고리 prior 지원
"""

import threading
import time
from typing import Any, Callable, Dict, List, Optional


class EDSInterface:
    """Agent → GUI 제어 인터페이스."""

    def __init__(self, main_window):
        self.win = main_window

    # ── 공통 헬퍼 ────────────────────────────────────────────────────

    def _run_and_wait(self, fn: Callable, timeout: float = 30.0) -> Dict:
        """GUI 스레드에서 실행하고 완료 대기. 결과 dict 반환."""
        result = {"success": False, "error": "", "data": None}
        done = threading.Event()

        def _wrapped():
            try:
                r = fn()
                result["success"] = True
                if isinstance(r, dict):
                    result.update(r)
                else:
                    result["data"] = r
            except Exception as e:
                result["error"] = str(e)
            finally:
                done.set()

        self.win.after(0, _wrapped)
        if not done.wait(timeout=timeout):
            result["error"] = f"timeout after {timeout}s"
        return result

    # ── 파일 & 데이터셋 ──────────────────────────────────────────────

    def load_file(self, path: str) -> Dict:
        def _do():
            self.win.open_file(path)
            return {
                "summaries": [
                    {
                        "id": s.dataset_id,
                        "type": s.dataset_type,
                        "title": s.title,
                        "shape": s.shape,
                        "hints": list(s.element_hints or []),
                    }
                    for s in (self.win.summaries or [])
                ],
            }
        return self._run_and_wait(_do, timeout=60.0)

    def get_dataset_list(self) -> List[Dict]:
        return [
            {
                "id": s.dataset_id,
                "type": s.dataset_type,
                "title": s.title,
                "shape": s.shape,
                "hints": list(s.element_hints or []),
            }
            for s in (self.win.summaries or [])
        ]

    def set_analysis_eds_si(self, dataset_id: str) -> Dict:
        """Analysis EDS_SI 선택."""
        def _do():
            # v18.8 GUI 구조: analysis_eds_si_var 또는 dataset_tree 선택
            if hasattr(self.win, "analysis_eds_si_var"):
                self.win.analysis_eds_si_var.set(dataset_id)
                if hasattr(self.win, "_on_analysis_eds_si_selected"):
                    self.win._on_analysis_eds_si_selected()
            # fallback
            ids = [s.dataset_id for s in (self.win.summaries or [])]
            if dataset_id in ids:
                self.win.dataset_tree.selection_set(dataset_id)
                self.win._load_selected_dataset(dataset_id)
                return {"dataset_id": dataset_id}
            raise ValueError(f"dataset_id '{dataset_id}' 없음. 사용 가능: {ids}")
        return self._run_and_wait(_do)

    def set_analysis_haadf(self, dataset_id: str) -> Dict:
        """Analysis HAADF 선택."""
        def _do():
            if hasattr(self.win, "analysis_haadf_var"):
                self.win.analysis_haadf_var.set(dataset_id)
                if hasattr(self.win, "_on_analysis_haadf_selected"):
                    self.win._on_analysis_haadf_selected()
            return {"dataset_id": dataset_id}
        return self._run_and_wait(_do)

    def auto_select_datasets(self) -> Dict:
        """EDS_SI 와 HAADF 를 자동 선택."""
        summaries = self.win.summaries or []
        eds_si = None
        haadf = None
        for s in summaries:
            if s.dataset_type == "EDS_SI" and eds_si is None:
                eds_si = s.dataset_id
            # HAADF는 이미지 데이터셋 중 title에 haadf 있거나 첫 이미지
            if s.dataset_type.startswith("IMAGE_") and haadf is None:
                if "haadf" in s.title.lower():
                    haadf = s.dataset_id
        # HAADF 못 찾으면 첫 이미지
        if haadf is None:
            for s in summaries:
                if s.dataset_type.startswith("IMAGE_"):
                    haadf = s.dataset_id
                    break

        result = {"eds_si": eds_si, "haadf": haadf}
        if eds_si:
            self.set_analysis_eds_si(eds_si)
        if haadf:
            self.set_analysis_haadf(haadf)
        return result

    # ── 원소 힌트 스캔 ───────────────────────────────────────────────

    def scan_element_hints(self, priors: Optional[Dict[str, bool]] = None) -> Dict:
        """
        Element Hint Scan:
        1) 메타데이터 힌트 우선 확인
        2) 없으면 Data hint scan 실행 (카테고리 prior 적용)
        """
        def _do():
            # 1) 메타데이터 힌트
            meta_hints = []
            if self.win.loaded and self.win.loaded.metadata_bundle:
                meta_hints = list(self.win.loaded.metadata_bundle.element_hints or [])

            if meta_hints:
                # 메타데이터 힌트 있음 → 그대로 사용
                if hasattr(self.win, "_apply_metadata_hints_as_targets"):
                    self.win._apply_metadata_hints_as_targets()
                return {
                    "source": "metadata",
                    "hints": meta_hints,
                    "used_priors": None,
                }

            # 2) Data hint scan
            # 카테고리 prior 설정
            if priors:
                if "semiconductor" in priors and hasattr(self.win, "data_hint_prior_semiconductor_var"):
                    self.win.data_hint_prior_semiconductor_var.set(priors["semiconductor"])
                if "2d_materials" in priors and hasattr(self.win, "data_hint_prior_2d_var"):
                    self.win.data_hint_prior_2d_var.set(priors["2d_materials"])
                if "nanoparticles" in priors and hasattr(self.win, "data_hint_prior_nanoparticles_var"):
                    self.win.data_hint_prior_nanoparticles_var.set(priors["nanoparticles"])
                if "display" in priors and hasattr(self.win, "data_hint_prior_display_var"):
                    self.win.data_hint_prior_display_var.set(priors["display"])

            # Scan 실행
            if hasattr(self.win, "_scan_data_hints"):
                self.win._scan_data_hints()

            time.sleep(0.5)

            # Apply
            if hasattr(self.win, "_apply_data_hints_as_targets"):
                self.win._apply_data_hints_as_targets()

            # 결과 수집
            cache = getattr(self.win, "_data_hint_cache", {}) or {}
            dataset_id = getattr(self.win, "current_dataset_id", None)
            data_hints = list(cache.get(dataset_id, []))

            return {
                "source": "data_hint_scan",
                "hints": data_hints,
                "used_priors": priors or {},
            }

        return self._run_and_wait(_do, timeout=30.0)

    # ── 원소 설정 ────────────────────────────────────────────────────

    def set_elements(self, targets: List[str],
                     backgrounds: Optional[List[str]] = None) -> Dict:
        def _do():
            self.win.target_elements = list(targets)
            self.win.background_elements = list(backgrounds or [])
            self.win._sync_element_choices()
            return {"targets": self.win.target_elements,
                    "backgrounds": self.win.background_elements}
        return self._run_and_wait(_do)

    def set_reference_line(self, element: str, line: str) -> Dict:
        def _do():
            self.win.reference_overrides[element] = line
            self.win.applied_reference_overrides[element] = line
            return {"element": element, "line": line}
        return self._run_and_wait(_do)

    # ── 분석 범위 ────────────────────────────────────────────────────

    def set_analysis_range(self, xmin: float, xmax: float) -> Dict:
        def _do():
            self.win.analysis_range_mode.set("manual")
            self.win.analysis_xmin_var.set(f"{xmin:.4f}")
            self.win.analysis_xmax_var.set(f"{xmax:.4f}")
            if hasattr(self.win, "_apply_analysis_range"):
                self.win._apply_analysis_range()
            return {"xmin": xmin, "xmax": xmax}
        return self._run_and_wait(_do)

    # ── Baseline ────────────────────────────────────────────────────

    def run_baseline(self, window: int = 101,
                     smooth_sigma: float = 3.0) -> Dict:
        def _do():
            self.win.baseline_window_var.set(str(int(window)))
            self.win.baseline_sigma_var.set(str(float(smooth_sigma)))
            self.win.show_baseline_var.set(True)
            self.win.show_corrected_var.set(True)
            self.win.viewer_tabs.select(self.win.spectrum_panel)
            self.win._schedule_render_loaded()
            return {"window": window, "smooth_sigma": smooth_sigma}
        return self._run_and_wait(_do, timeout=30.0)

    # ── PCA ─────────────────────────────────────────────────────────

    def run_pca(self, components: Optional[int] = None) -> Dict:
        """
        PCA 실행. components가 None이면 Target + Background 원소 개수의 합.
        """
        def _do():
            # 자동 결정
            n = components
            if n is None:
                n = len(self.win.target_elements or []) + len(self.win.background_elements or [])
                if n < 2:
                    n = 3  # 최소값
            self.win.pca_enabled_var.set(True)
            self.win.pca_components_var.set(str(int(n)))
            if hasattr(self.win, "_apply_pca_settings"):
                self.win._apply_pca_settings()
            return {"components": int(n)}
        return self._run_and_wait(_do, timeout=120.0)

    # ── 원소 피팅 ────────────────────────────────────────────────────

    def run_element_fit(self,
                        energy_resolution_keV: float = 0.13,
                        search_half_window_keV: float = 0.12,
                        fit_half_window_keV: float = 0.16,
                        full_global_fitting: bool = True,
                        target_fit_source: str = "Raw - Background",
                        global_reconciliation: bool = True) -> Dict:
        def _do():
            self.win.energy_resolution_var.set(f"{energy_resolution_keV:.4f}")
            self.win.search_half_window_var.set(str(search_half_window_keV))
            self.win.deconv_half_window_var.set(str(fit_half_window_keV))
            self.win.global_reconcile_mode.set(
                "auto" if global_reconciliation else "manual"
            )
            self.win.target_fit_source_var.set(target_fit_source)
            self.win.viewer_tabs.select(self.win.spectrum_panel)

            if full_global_fitting:
                # Full global fitting
                self.win._run_pipeline_clicked()
            else:
                # Target global fitting
                self.win._run_target_global_fit()

            return {
                "energy_resolution_keV": energy_resolution_keV,
                "full_global_fitting": full_global_fitting,
                "target_fit_source": target_fit_source,
                "global_reconciliation": global_reconciliation,
            }
        return self._run_and_wait(_do, timeout=300.0)

    # ── 원소 맵 ─────────────────────────────────────────────────────

    def run_all_element_maps(self, half_window_keV: float = 0.06,
                              sideband_gap_keV: float = 0.03,
                              filter_2d: Optional[Dict] = None) -> Dict:
        def _do():
            self.win.map_window_var.set(str(half_window_keV))
            self.win.map_gap_var.set(str(sideband_gap_keV))
            # 2D 필터
            if filter_2d and filter_2d.get("enabled"):
                self.win.map_filter_enabled_var.set(True)
                self.win.map_filter_method_var.set(filter_2d.get("method", "gaussian"))
                if "param1" in filter_2d:
                    self.win.map_filter_param1_var.set(str(filter_2d["param1"]))
                if "param2" in filter_2d:
                    self.win.map_filter_param2_var.set(str(filter_2d["param2"]))
            self.win.viewer_tabs.select(self.win.map_panel)
            self.win._generate_maps_for_all_targets()
            return {
                "half_window_keV": half_window_keV,
                "sideband_gap_keV": sideband_gap_keV,
                "filter_2d": filter_2d,
                "maps_generated": len(self.win.generated_maps or []),
            }
        return self._run_and_wait(_do, timeout=600.0)

    # ── 정량맵 ──────────────────────────────────────────────────────

    def run_quantification(self, method: str = "CL",
                            factors: Optional[Dict[str, float]] = None,
                            filter_2d: Optional[Dict] = None) -> Dict:
        def _do():
            self.win.quant_method_var.set(method)
            if factors:
                txt = ", ".join(f"{k}={v}" for k, v in factors.items())
                self.win.quant_factors_var.set(txt)
            # 2D 필터
            if filter_2d and filter_2d.get("enabled"):
                self.win.quant_filter_enabled_var.set(True)
                self.win.quant_filter_method_var.set(filter_2d.get("method", "gaussian"))
                if "param1" in filter_2d:
                    self.win.quant_filter_param1_var.set(str(filter_2d["param1"]))
                if "param2" in filter_2d:
                    self.win.quant_filter_param2_var.set(str(filter_2d["param2"]))
            self.win.viewer_tabs.select(self.win.quant_panel)
            self.win._run_quantification()
            return {
                "method": method,
                "factors": factors,
                "filter_2d": filter_2d,
                "quant_maps": len(self.win.quant_maps or []),
            }
        return self._run_and_wait(_do, timeout=300.0)

    # ── 프로파일 (정량맵 기준) ──────────────────────────────────────

    def run_profile(self, direction: str = "horizontal",
                    width_px: int = 5,
                    filter_1d: Optional[Dict] = None) -> Dict:
        """direction: 'horizontal' | 'vertical'"""
        def _do():
            self.win.profile_width_var.set(str(int(width_px)))
            # 1D 필터
            if filter_1d and filter_1d.get("enabled"):
                self.win.profile_filter_enabled_var.set(True)
                self.win.profile_filter_method_var.set(filter_1d.get("method", "savgol"))
                if "param1" in filter_1d:
                    self.win.profile_filter_param1_var.set(str(filter_1d["param1"]))
                if "param2" in filter_1d:
                    self.win.profile_filter_param2_var.set(str(filter_1d["param2"]))
                if hasattr(self.win, "_apply_profile_filter_settings"):
                    self.win._apply_profile_filter_settings()

            # 정량맵으로 전환 후 가로/세로 프로파일
            if self.win.quant_maps:
                self.win.viewer_tabs.select(self.win.quant_panel)
                # 가로/세로 프로파일은 상태에 따라 처리
                if direction == "horizontal":
                    if hasattr(self.win, "_profile_horizontal_center"):
                        self.win._profile_horizontal_center()
                else:
                    # 세로 프로파일: 중앙 세로선
                    if hasattr(self.win, "_profile_vertical_center"):
                        self.win._profile_vertical_center()
                    elif self.win.current_quant_map is not None:
                        import numpy as np
                        arr = np.asarray(self.win.current_quant_map)
                        h, w = arr.shape[:2]
                        self.win._extract_profile_from_points(
                            (w // 2, 0), (w // 2, h - 1),
                            source="quant", width_px=int(width_px),
                        )
            else:
                # 정량맵 없으면 원소맵 사용
                self.win.viewer_tabs.select(self.win.map_panel)
                if direction == "horizontal":
                    self.win._profile_horizontal_center()
            return {"direction": direction, "width_px": width_px, "filter_1d": filter_1d}
        return self._run_and_wait(_do, timeout=60.0)

    # ── 상태 조회 ────────────────────────────────────────────────────

    def get_state(self) -> Dict:
        state = {
            "file_loaded": self.win.current_path is not None,
            "file_path": self.win.current_path,
            "dataset_selected": self.win.current_dataset_id,
            "dataset_type": None,
            "target_elements": list(self.win.target_elements or []),
            "background_elements": list(self.win.background_elements or []),
            "reference_overrides": dict(self.win.reference_overrides or {}),
            "baseline_done": self.win.current_baseline is not None,
            "peaks_detected": len(self.win.current_peaks or []) > 0,
            "fit_done": self.win.current_manual_solution is not None,
            "pca_done": self.win.current_pca_signal is not None,
            "maps_generated": len(self.win.generated_maps or []),
            "quant_done": len(self.win.quant_maps or []) > 0,
            "profile_done": len(getattr(self.win, "profile_history", []) or []) > 0,
        }
        try:
            if self.win.loaded:
                state["dataset_type"] = self.win.loaded.summary.dataset_type
        except Exception:
            pass
        # 파라미터 스냅샷
        state["params"] = {
            "baseline_window": self.win.baseline_window_var.get(),
            "baseline_sigma": self.win.baseline_sigma_var.get(),
            "energy_resolution": self.win.energy_resolution_var.get(),
            "analysis_xmin": self.win.analysis_xmin_var.get(),
            "analysis_xmax": self.win.analysis_xmax_var.get(),
            "map_window": self.win.map_window_var.get(),
            "map_gap": self.win.map_gap_var.get(),
            "quant_method": self.win.quant_method_var.get(),
            "quant_factors": self.win.quant_factors_var.get(),
            "pca_enabled": self.win.pca_enabled_var.get(),
            "pca_components": self.win.pca_components_var.get(),
        }
        return state

    def get_spectrum_data(self):
        """현재 스펙트럼 x, y 반환 (레시피 저장/검색용)"""
        try:
            if self.win.current_preview:
                import numpy as np
                x = np.asarray(self.win.current_preview["x"], dtype=float)
                y = np.asarray(self.win.current_preview["y"], dtype=float)
                return x, y
        except Exception:
            pass
        return None, None

    def get_metadata_snapshot(self) -> Dict:
        """메타데이터 스냅샷 (직렬화 가능한 형태)."""
        try:
            bundle = self.win.loaded.metadata_bundle if self.win.loaded else None
            if bundle is None:
                return {}
            raw = bundle.raw_metadata or {}
            # dict만 추출 (복잡한 객체 제외)
            clean = {}
            for k, v in raw.items():
                if isinstance(v, (str, int, float, bool, list, tuple, dict)):
                    try:
                        import json
                        json.dumps({k: v}, default=str)
                        clean[k] = v
                    except Exception:
                        clean[k] = str(v)
            return clean
        except Exception:
            return {}

    def append_log(self, message: str):
        def _do():
            try:
                self.win._append_logs(f"[Agent] {message}")
            except Exception:
                pass
        self.win.after(0, _do)

    # ── 탭 전환 ─────────────────────────────────────────────────────

    def show_spectrum(self):
        self.win.after(0, lambda: self.win.viewer_tabs.select(self.win.spectrum_panel))

    def show_map(self):
        self.win.after(0, lambda: self.win.viewer_tabs.select(self.win.map_panel))

    def show_quant(self):
        self.win.after(0, lambda: self.win.viewer_tabs.select(self.win.quant_panel))

    def show_profile(self):
        self.win.after(0, lambda: self.win.viewer_tabs.select(self.win.profile_panel))

    # ── 레시피 & 리포트 헬퍼 ────────────────────────────────────────

    def build_recipe_snapshot(self, name: str = "", author: str = "",
                                description: str = "",
                                template_id: str = "") -> Dict:
        """현재 GUI 전체 상태를 레시피 JSON으로 변환 (저장 직전용)."""
        from datetime import datetime
        state = self.get_state()
        spec = self.get_spectrum_data() or {}
        meta = self.get_metadata_snapshot() or {}

        # processing_steps를 현재 GUI 설정값에서 추출
        processing_steps = self._extract_processing_steps()

        recipe = {
            "recipe_id": "",  # RecipeManager가 생성
            "name": name or f"Recipe {datetime.now().strftime('%Y%m%d_%H%M')}",
            "description": description,
            "author": author,
            "created": datetime.now().isoformat(timespec="seconds"),
            "template_id": template_id,

            "source_data": {
                "file_name": state.get("file_name", ""),
                "file_type": state.get("file_type", ""),
                "dataset_id": state.get("current_dataset_id", ""),
                "dataset_type": state.get("dataset_type", ""),
                "shape": state.get("data_shape"),
                "metadata_snapshot": meta,
            },
            "analysis_setup": {
                "target_elements": state.get("target_elements", []),
                "background_elements": state.get("background_elements", []),
                "reference_lines": state.get("reference_overrides", {}),
                "analysis_range": state.get("analysis_range"),
                "data_hint_priors": state.get("data_hint_priors", {}),
            },
            "processing_steps": processing_steps,

            "spectrum_snapshot": {
                "x": list(spec.get("x", [])) if spec else [],
                "y": list(spec.get("y", [])) if spec else [],
            },

            "search_features": {
                "embedding_model": "",  # RecipeManager가 채움
                "text_description": "",
            },

            "artifacts": {
                "report_path": "",
                "bundle_zip": "",
            },
        }
        return recipe

    def _extract_processing_steps(self) -> List[Dict]:
        """GUI의 현재 파라미터를 processing_steps 리스트로 추출."""
        steps = []

        def _get_var(name, default=None):
            try:
                v = getattr(self.win, name, None)
                if v is not None and hasattr(v, "get"):
                    return v.get()
            except Exception:
                pass
            return default

        # Order 1: Element Hint Scan (설정 정보만 기록)
        steps.append({
            "order": 1,
            "action": "element_hint_scan",
            "params": {
                "priors": {
                    "semiconductor": bool(_get_var("data_hint_prior_semiconductor_var", False)),
                    "2d_materials": bool(_get_var("data_hint_prior_2d_var", False)),
                    "nanoparticles": bool(_get_var("data_hint_prior_nanoparticles_var", False)),
                    "display": bool(_get_var("data_hint_prior_display_var", False)),
                },
            },
        })

        # Order 2: Baseline
        steps.append({
            "order": 2,
            "action": "baseline",
            "params": {
                "window": int(_get_var("baseline_window_var", 101) or 101),
                "sigma": float(_get_var("baseline_sigma_var", 5.0) or 5.0),
            },
        })

        # Order 3: PCA
        pca_enabled = bool(_get_var("pca_enabled_var", False))
        pca_components = _get_var("pca_components_var", 0)
        try:
            pca_components = int(pca_components or 0)
        except Exception:
            pca_components = 0
        steps.append({
            "order": 3,
            "action": "pca",
            "params": {
                "enabled": pca_enabled,
                "components": pca_components,
                "auto_components": (pca_components <= 0),
            },
        })

        # Order 4: Element Fit
        reconcile = _get_var("global_reconcile_mode", "full")
        target_fit_source = _get_var("target_fit_source_var", "Raw - Background")
        steps.append({
            "order": 4,
            "action": "element_fit",
            "params": {
                "energy_resolution_keV": float(_get_var("energy_resolution_var", 0.130) or 0.130),
                "search_half_window_keV": float(_get_var("search_half_window_var", 0.12) or 0.12),
                "fit_half_window_keV": float(_get_var("deconv_half_window_var", 0.16) or 0.16),
                "element_order": list(getattr(self.win, "target_elements", []) or []),
                "line_mode": dict(getattr(self.win, "reference_overrides", {}) or {}),
                "global_reconciliation": (reconcile != "off"),
                "reconciliation_mode": reconcile,
                "full_global_fitting": (reconcile == "full"),
                "target_global_fitting": {
                    "enabled": (reconcile == "target"),
                    "source": target_fit_source,
                },
            },
        })

        # Order 5: Element Map
        steps.append({
            "order": 5,
            "action": "element_map",
            "params": {
                "half_window_keV": float(_get_var("map_window_var", 0.06) or 0.06),
                "sideband_gap_keV": float(_get_var("map_gap_var", 0.03) or 0.03),
                "filter_2d": {
                    "enabled": bool(_get_var("map_filter_enabled_var", False)),
                    "method": _get_var("map_filter_method_var", "gaussian"),
                    "param1": _get_var("map_filter_param1_var"),
                    "param2": _get_var("map_filter_param2_var"),
                },
            },
        })

        # Order 6: Quantification
        steps.append({
            "order": 6,
            "action": "quantification",
            "params": {
                "method": _get_var("quant_method_var", "CL"),
                "factors": _get_var("quant_factors_var", ""),
                "filter_2d": {
                    "enabled": bool(_get_var("quant_filter_enabled_var", False)),
                    "method": _get_var("quant_filter_method_var", "gaussian"),
                    "param1": _get_var("quant_filter_param1_var"),
                    "param2": _get_var("quant_filter_param2_var"),
                },
            },
        })

        # Order 7: Profile
        steps.append({
            "order": 7,
            "action": "profile",
            "params": {
                "source": "quant_combined",
                "direction": "horizontal",
                "width_px": int(_get_var("profile_width_var", 5) or 5),
                "filter_1d": {
                    "enabled": bool(_get_var("profile_filter_enabled_var", False)),
                    "method": _get_var("profile_filter_method_var", "savgol"),
                    "param1": _get_var("profile_filter_param1_var"),
                    "param2": _get_var("profile_filter_param2_var"),
                },
            },
        })

        return steps

    def collect_result_images(self, output_dir) -> Dict[str, str]:
        """현재 GUI의 결과 이미지(matplotlib figures)를 파일로 저장 → path dict 반환."""
        from pathlib import Path
        import os
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        images: Dict[str, str] = {}
        timestamp = int(time.time())

        def _save_fig(panel_attr, key):
            panel = getattr(self.win, panel_attr, None)
            if panel is None or not hasattr(panel, "fig"):
                return
            path = output_dir / f"{key}_{timestamp}.png"
            try:
                panel.fig.savefig(str(path), dpi=120, bbox_inches="tight")
                images[key] = str(path)
            except Exception as e:
                print(f"[collect_result_images] {key} 저장 실패: {e}")

        # 스펙트럼
        _save_fig("spectrum_panel", "spectrum")
        # 원소 맵 (단일 panel에 여러 맵이 있다면 하나만)
        _save_fig("map_panel", "map_1")
        # 정량맵
        _save_fig("quant_panel", "quant_1")
        # 프로파일
        _save_fig("profile_panel", "profile")

        return images
