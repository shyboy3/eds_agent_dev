"""
EDS Agent Studio V2 - Workflow Executor
10개 스텝 순차 실행. LLM이 파라미터 결정 (선택적).
"""

import threading
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional


# 공식 스텝 순서
STEP_ORDER = [
    "element_hint_scan",
    "baseline",
    "pca",
    "element_fit",
    "element_map",
    "quantification",
    "profile",
    "save_recipe",
    "generate_report",
]

STEP_LABELS = {
    "element_hint_scan": "원소 힌트 스캔",
    "baseline": "베이스라인",
    "pca": "PCA 노이즈 제거",
    "element_fit": "원소 피팅",
    "element_map": "원소맵 생성",
    "quantification": "정량맵",
    "profile": "프로파일",
    "save_recipe": "레시피 저장",
    "generate_report": "리포트 생성",
}


class WorkflowExecutor:
    """
    스텝 시퀀스를 실행하고 콜백으로 진행상황 통지.
    별도 스레드에서 run() 하면 GUI 멈춤 없음.
    """

    def __init__(self, interface, llm, recipe_manager=None,
                 template_engine=None, template_info=None,
                 reports_output_dir: Path = None):
        self.interface = interface
        self.llm = llm
        self.recipe_manager = recipe_manager
        self.template_engine = template_engine
        self.template_info = template_info
        self.reports_output_dir = Path(reports_output_dir) if reports_output_dir else Path("./reports")

        # 콜백
        self.on_step_start: Callable[[str, str], None] = lambda step, label: None
        self.on_step_done: Callable[[str, Dict], None] = lambda step, result: None
        self.on_log: Callable[[str, str], None] = lambda msg, level: None
        self.on_done: Callable[[Dict], None] = lambda summary: None
        self.on_error: Callable[[str, str], None] = lambda step, err: None

        # 상태
        self._stop = threading.Event()
        self._pause = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._processing_steps: List[Dict] = []
        self._step_order = 0

    # ── 제어 ────────────────────────────────────────────────────────

    def stop(self):
        self._stop.set()

    def pause(self):
        self._pause.set()

    def resume(self):
        self._pause.clear()

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    # ── 실행 ────────────────────────────────────────────────────────

    def run_async(self, user_request: str = "",
                  steps: Optional[List[str]] = None,
                  params: Optional[Dict] = None):
        if self.is_running():
            self._log("이미 실행 중입니다.", "err")
            return
        self._stop.clear()
        self._pause.clear()
        self._thread = threading.Thread(
            target=self._run_impl,
            args=(user_request, steps, params),
            daemon=True,
        )
        self._thread.start()

    def run(self, user_request: str = "",
            steps: Optional[List[str]] = None,
            params: Optional[Dict] = None):
        self._run_impl(user_request, steps, params)

    def _run_impl(self, user_request: str,
                   steps: Optional[List[str]],
                   params: Optional[Dict]):
        self._processing_steps = []
        self._step_order = 0
        params = params or {}
        summary = {"success": False, "steps_done": [], "steps_failed": [],
                   "recipe_id": None, "report_path": None}

        try:
            # 스텝 결정
            if not steps:
                if user_request and self.llm:
                    self._log(f"사용자 요청 해석 중: {user_request}", "info")
                    interpretation = self.llm.interpret_request(
                        user_request, self.interface.get_state()
                    )
                    steps = interpretation.get("steps") or []
                    if interpretation.get("message"):
                        self._log(interpretation["message"], "agent")
                if not steps:
                    # 디폴트: 전체 분석
                    steps = STEP_ORDER

            self._log(f"실행 스텝: {', '.join(steps)}", "info")

            for step in steps:
                if self._stop.is_set():
                    self._log("중단됨.", "err")
                    break
                while self._pause.is_set() and not self._stop.is_set():
                    threading.Event().wait(0.3)

                label = STEP_LABELS.get(step, step)
                self.on_step_start(step, label)
                self._log(f"[{label}] 시작", "info")

                try:
                    result = self._execute_step(step, user_request, params)
                    self.on_step_done(step, result)
                    summary["steps_done"].append(step)
                    if step in ("save_recipe",):
                        summary["recipe_id"] = result.get("recipe_id")
                    if step in ("generate_report",):
                        summary["report_path"] = result.get("report_path")
                    self._log(f"[{label}] 완료", "ok")
                except Exception as e:
                    err = str(e) + "\n" + traceback.format_exc()
                    self._log(f"[{label}] 실패: {e}", "err")
                    self.on_error(step, err)
                    summary["steps_failed"].append({"step": step, "error": str(e)})
                    # 치명적 에러면 중단
                    if step in ("element_hint_scan",) and "file" in str(e).lower():
                        break

            summary["success"] = len(summary["steps_failed"]) == 0
            self.on_done(summary)

        except Exception as e:
            self._log(f"Workflow 치명적 오류: {e}", "err")
            self.on_error("workflow", traceback.format_exc())
            self.on_done(summary)

    # ── 개별 스텝 구현 ──────────────────────────────────────────────

    def _execute_step(self, step: str, user_req: str, params: Dict) -> Dict:
        step_params = params.get(step, {})
        state = self.interface.get_state()

        if step == "element_hint_scan":
            return self._step_element_hint_scan(state, user_req, step_params)
        if step == "baseline":
            return self._step_baseline(state, user_req, step_params)
        if step == "pca":
            return self._step_pca(state, user_req, step_params)
        if step == "element_fit":
            return self._step_element_fit(state, user_req, step_params)
        if step == "element_map":
            return self._step_element_map(state, user_req, step_params)
        if step == "quantification":
            return self._step_quantification(state, user_req, step_params)
        if step == "profile":
            return self._step_profile(state, user_req, step_params)
        if step == "save_recipe":
            return self._step_save_recipe(state, user_req, step_params)
        if step == "generate_report":
            return self._step_generate_report(state, user_req, step_params)
        raise ValueError(f"알 수 없는 스텝: {step}")

    def _step_element_hint_scan(self, state: Dict, user_req: str, params: Dict) -> Dict:
        priors = params.get("priors")
        # params 없으면 LLM이 결정 (사용자가 기본 priors를 넘겨줄 수도 있음)
        if priors is None and user_req and self.llm:
            decision = self.llm.decide_element_hints(
                state, user_req,
                ["semiconductor", "2d_materials", "nanoparticles", "display"],
            )
            priors = {
                "semiconductor": decision["semiconductor"],
                "2d_materials": decision["2d_materials"],
                "nanoparticles": decision["nanoparticles"],
                "display": decision["display"],
            }
            if decision.get("reasoning"):
                self._log(f"  카테고리 판단: {decision['reasoning']}", "agent")

        result = self.interface.scan_element_hints(priors=priors)
        if not result.get("success"):
            raise RuntimeError(result.get("error") or "힌트 스캔 실패")

        self._processing_steps.append({
            "order": self._next_order(),
            "action": "element_hint_scan",
            "params": {
                "source": result.get("source"),
                "priors": priors or {},
            },
            "output": {"hints": result.get("hints", [])},
        })
        return result

    def _step_baseline(self, state: Dict, user_req: str, params: Dict) -> Dict:
        if not params:
            params = self.llm.decide_baseline_params(state, user_req) if self.llm else {}
        window = int(params.get("window", 101))
        sigma = float(params.get("smooth_sigma", 3.0))
        result = self.interface.run_baseline(window=window, smooth_sigma=sigma)
        if not result.get("success"):
            raise RuntimeError(result.get("error") or "베이스라인 실패")

        self._processing_steps.append({
            "order": self._next_order(),
            "action": "baseline",
            "params": {"window": window, "smooth_sigma": sigma},
        })
        return result

    def _step_pca(self, state: Dict, user_req: str, params: Dict) -> Dict:
        # 규칙: target + background 원소 개수의 합
        target_count = len(state.get("target_elements", []))
        bg_count = len(state.get("background_elements", []))
        n = params.get("components")
        if n is None:
            decision = self.llm.decide_pca_components(target_count, bg_count) if self.llm else {}
            n = decision.get("components", max(2, target_count + bg_count))
            if decision.get("reasoning"):
                self._log(f"  PCA components: {decision['reasoning']}", "agent")

        result = self.interface.run_pca(components=int(n))
        if not result.get("success"):
            raise RuntimeError(result.get("error") or "PCA 실패")

        self._processing_steps.append({
            "order": self._next_order(),
            "action": "pca",
            "params": {"components": int(n)},
        })
        return result

    def _step_element_fit(self, state: Dict, user_req: str, params: Dict) -> Dict:
        if not params:
            params = self.llm.decide_fit_params(state, user_req) if self.llm else {}
        p = {
            "energy_resolution_keV": float(params.get("energy_resolution_keV", 0.13)),
            "search_half_window_keV": float(params.get("search_half_window_keV", 0.12)),
            "fit_half_window_keV": float(params.get("fit_half_window_keV", 0.16)),
            "full_global_fitting": bool(params.get("full_global_fitting", True)),
            "target_fit_source": params.get("target_fit_source", "Raw - Background"),
            "global_reconciliation": bool(params.get("global_reconciliation", True)),
        }
        result = self.interface.run_element_fit(**p)
        if not result.get("success"):
            raise RuntimeError(result.get("error") or "원소 피팅 실패")

        # 파라미터 전체 기록 (element_order, line_mode는 GUI에서 가져와야 하는데 여기선 기본값)
        self._processing_steps.append({
            "order": self._next_order(),
            "action": "element_fit",
            "params": {
                **p,
                "element_order": state.get("target_elements", []),
                "line_mode": "major",
            },
        })
        return result

    def _step_element_map(self, state: Dict, user_req: str, params: Dict) -> Dict:
        if not params:
            params = self.llm.decide_map_params(state, user_req) if self.llm else {}
        half = float(params.get("half_window_keV", 0.06))
        gap = float(params.get("sideband_gap_keV", 0.03))
        f2d = params.get("filter_2d") or {"enabled": False}
        result = self.interface.run_all_element_maps(
            half_window_keV=half, sideband_gap_keV=gap, filter_2d=f2d,
        )
        if not result.get("success"):
            raise RuntimeError(result.get("error") or "원소맵 실패")

        self._processing_steps.append({
            "order": self._next_order(),
            "action": "element_map",
            "params": {
                "half_window_keV": half,
                "sideband_gap_keV": gap,
                "filter_2d": f2d,
            },
        })
        return result

    def _step_quantification(self, state: Dict, user_req: str, params: Dict) -> Dict:
        if not params:
            params = self.llm.decide_quant_params(state, user_req) if self.llm else {}
        method = params.get("method", "CL")
        factors = params.get("factors") or {}
        f2d = params.get("filter_2d") or {"enabled": False}
        result = self.interface.run_quantification(
            method=method, factors=factors, filter_2d=f2d,
        )
        if not result.get("success"):
            raise RuntimeError(result.get("error") or "정량맵 실패")

        self._processing_steps.append({
            "order": self._next_order(),
            "action": "quantification",
            "params": {"method": method, "factors": factors, "filter_2d": f2d},
        })
        return result

    def _step_profile(self, state: Dict, user_req: str, params: Dict) -> Dict:
        if not params:
            params = self.llm.decide_profile_params(state, user_req) if self.llm else {}
        direction = params.get("direction", "horizontal")
        width = int(params.get("width_px", 5))
        f1d = params.get("filter_1d") or {"enabled": False}
        result = self.interface.run_profile(
            direction=direction, width_px=width, filter_1d=f1d,
        )
        if not result.get("success"):
            raise RuntimeError(result.get("error") or "프로파일 실패")

        self._processing_steps.append({
            "order": self._next_order(),
            "action": "profile",
            "params": {"direction": direction, "width_px": width, "filter_1d": f1d},
        })
        return result

    def _step_save_recipe(self, state: Dict, user_req: str, params: Dict) -> Dict:
        """레시피 저장."""
        if self.recipe_manager is None:
            raise RuntimeError("RecipeManager 미설정")

        # 현재 스펙트럼
        x, y = self.interface.get_spectrum_data()
        if x is None or y is None:
            raise RuntimeError("스펙트럼 데이터 없음")

        meta = self.interface.get_metadata_snapshot()
        state = self.interface.get_state()

        # 레시피 구성
        name = params.get("name") or f"분석 {datetime.now().strftime('%Y-%m-%d %H:%M')}"
        author = params.get("author", "user")
        description = params.get("description", user_req or "Agent 자동 생성")

        recipe = {
            "name": name,
            "description": description,
            "author": author,
            "template_id": params.get("template_id", "standard"),

            "source_data": {
                "file_name": Path(state.get("file_path") or "").name,
                "file_type": Path(state.get("file_path") or "").suffix,
                "dataset_id": state.get("dataset_selected"),
                "dataset_type": state.get("dataset_type"),
                "metadata_snapshot": meta,
            },

            "analysis_setup": {
                "target_elements": state.get("target_elements", []),
                "background_elements": state.get("background_elements", []),
                "reference_lines": state.get("reference_overrides", {}),
                "analysis_range": [
                    _safe_float(state.get("params", {}).get("analysis_xmin")),
                    _safe_float(state.get("params", {}).get("analysis_xmax")),
                ],
                "data_hint_priors": params.get("data_hint_priors", {}),
            },

            "processing_steps": list(self._processing_steps),

            "spectrum_snapshot": {
                "x": x.tolist() if hasattr(x, "tolist") else list(x),
                "y": y.tolist() if hasattr(y, "tolist") else list(y),
            },

            "search_features": {
                "embedding_model": "",  # RecipeManager가 인덱싱 시 기록
                "text_description": "",
            },

            "artifacts": {},
        }

        rid = self.recipe_manager.save_recipe(recipe, x, y)
        self._log(f"레시피 저장됨: {rid}", "ok")
        return {"recipe_id": rid, "recipe": recipe}

    def _step_generate_report(self, state: Dict, user_req: str, params: Dict) -> Dict:
        """리포트 생성."""
        if self.template_engine is None or self.template_info is None:
            raise RuntimeError("템플릿 미설정")

        # 현재 결과 이미지 수집
        images = self._collect_report_images()

        # 레시피 구성 (save_recipe 안 했을 수도 있으므로 현재 상태로)
        recipe = params.get("recipe")
        if recipe is None:
            # 기본 레시피
            recipe = {
                "recipe_id": "report_" + datetime.now().strftime("%Y%m%d_%H%M%S"),
                "name": params.get("name") or f"분석 리포트 {datetime.now().strftime('%Y-%m-%d')}",
                "author": params.get("author", "user"),
                "created": datetime.now().isoformat(timespec="seconds"),
                "description": user_req or "",
                "analysis_setup": {
                    "target_elements": state.get("target_elements", []),
                    "background_elements": state.get("background_elements", []),
                    "analysis_range": [
                        _safe_float(state.get("params", {}).get("analysis_xmin")),
                        _safe_float(state.get("params", {}).get("analysis_xmax")),
                    ],
                },
                "source_data": {
                    "file_name": Path(state.get("file_path") or "").name,
                    "dataset_type": state.get("dataset_type"),
                },
                "processing_steps": list(self._processing_steps),
            }

        # 출력 경로
        self.reports_output_dir.mkdir(parents=True, exist_ok=True)
        tid = self.template_info.get("template_id", "standard")
        ttype = self.template_info.get("type", "html")
        ext = ".html" if ttype == "html" else ".pptx"
        rid = recipe.get("recipe_id", "report")
        out_path = self.reports_output_dir / f"{rid}_{tid}{ext}"

        from core.template_engine import render_report
        final = render_report(self.template_info, recipe, images, out_path)

        self._log(f"리포트 생성됨: {final}", "ok")
        return {"report_path": str(final), "images": list(images.keys())}

    # ── 이미지 수집 ─────────────────────────────────────────────────

    def _collect_report_images(self) -> Dict[str, str]:
        """현재 GUI의 플롯을 PNG로 저장하고 경로 반환."""
        import tempfile
        tmpdir = Path(tempfile.mkdtemp(prefix="eds_report_"))
        images = {}
        win = self.interface.win

        # 1) 스펙트럼
        try:
            p = tmpdir / "spectrum.png"
            win.spectrum_panel.fig.savefig(str(p), dpi=120, bbox_inches="tight")
            images["spectrum"] = str(p)
        except Exception as e:
            self._log(f"  스펙트럼 캡처 실패: {e}", "err")

        # 2) 원소 맵 (생성된 것들)
        try:
            if hasattr(win, "generated_maps") and win.generated_maps:
                for i, m in enumerate(win.generated_maps[:16]):
                    p = tmpdir / f"map_{i+1}.png"
                    el = m.get("element", f"e{i+1}")
                    ln = m.get("line", "")
                    key = f"map_{el}_{ln}" if ln else f"map_{el}"
                    try:
                        # 맵 패널의 figure에서 각 subplot 캡처가 복잡하므로 전체 저장
                        if i == 0:
                            win.map_panel.fig.savefig(str(p), dpi=120, bbox_inches="tight")
                            images[key] = str(p)
                            # 추가 개별 저장도
                            images["map_1"] = str(p)
                    except Exception:
                        continue
        except Exception as e:
            self._log(f"  원소맵 캡처 실패: {e}", "err")

        # 3) 정량맵
        try:
            if hasattr(win, "quant_maps") and win.quant_maps:
                p = tmpdir / "quant.png"
                win.quant_panel.fig.savefig(str(p), dpi=120, bbox_inches="tight")
                images["quant_1"] = str(p)
                # 원소별 이름
                for i, m in enumerate(win.quant_maps[:4]):
                    el = m.get("element", f"e{i+1}")
                    images[f"quant_{el}"] = str(p)
        except Exception as e:
            self._log(f"  정량맵 캡처 실패: {e}", "err")

        # 4) 프로파일
        try:
            p = tmpdir / "profile.png"
            win.profile_panel.fig.savefig(str(p), dpi=120, bbox_inches="tight")
            images["profile"] = str(p)
        except Exception:
            pass

        return images

    # ── 유틸 ────────────────────────────────────────────────────────

    def _next_order(self) -> int:
        self._step_order += 1
        return self._step_order

    def _log(self, msg: str, level: str = "info"):
        self.on_log(msg, level)


def _safe_float(v, default=0.0):
    try:
        return float(v)
    except Exception:
        return float(default)
