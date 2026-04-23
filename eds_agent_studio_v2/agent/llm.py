"""
EDS Agent Studio V2 - LLM Layer
Ollama 래퍼. 로컬 LLM이므로 단순한 JSON 응답 중심.
프록시 환경에서 로컬 통신 문제 방지.
"""

import json
import re
import urllib.request
import urllib.error
from typing import Any, Dict, List, Optional


class OllamaLLM:
    """Ollama 로컬 LLM 래퍼."""

    def __init__(self, url: str = "http://localhost:11435",
                 model: str = "qwen3:32b",
                 timeout: float = 120.0):
        self.url = url.rstrip("/")
        self.model = model
        self.timeout = timeout

    # ── 기본 호출 ────────────────────────────────────────────────────

    def chat(self, prompt: str, system: str = None,
             temperature: float = 0.1) -> str:
        """단일 프롬프트 → 응답 텍스트."""
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        body = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": float(temperature)},
        }
        data = json.dumps(body).encode("utf-8")
        endpoint = f"{self.url}/api/chat"

        req = urllib.request.Request(
            endpoint, data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            # 프록시 bypass
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(req, timeout=self.timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            msg = payload.get("message", {}) or {}
            return str(msg.get("content", ""))
        except urllib.error.URLError as e:
            raise RuntimeError(f"Ollama 연결 실패 ({endpoint}): {e}")

    def _parse_json(self, text: str) -> Optional[Dict]:
        """응답에서 JSON 블록 추출. thinking 태그, 코드 블록 제거."""
        if not text:
            return None
        # <think>...</think> 제거
        text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE)
        # ```json ... ``` 추출
        m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
        if m:
            try:
                return json.loads(m.group(1))
            except Exception:
                pass
        # 가장 바깥 {} 블록 시도
        m = re.search(r"(\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\})", text, flags=re.DOTALL)
        if m:
            try:
                return json.loads(m.group(1))
            except Exception:
                pass
        return None

    # ── 가용성 확인 ──────────────────────────────────────────────────

    def is_available(self) -> bool:
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(f"{self.url}/api/tags", timeout=5.0) as resp:
                return resp.status == 200
        except Exception:
            return False

    def list_models(self) -> List[str]:
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(f"{self.url}/api/tags", timeout=5.0) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            return [m.get("name", "") for m in payload.get("models", [])]
        except Exception:
            return []

    # ── 의사결정 메서드들 ────────────────────────────────────────────

    def decide_element_hints(self, state: Dict, user_req: str,
                              available_priors: List[str]) -> Dict:
        """사용자 요청을 바탕으로 data_hint 카테고리 prior 결정."""
        system = (
            "당신은 EDS(Energy-Dispersive X-ray Spectroscopy) 분석 전문가입니다. "
            "사용자 요청과 데이터 정보를 보고 어떤 카테고리가 적합한지 JSON으로만 응답하세요. "
            "다른 텍스트 없이 JSON만 출력."
        )
        prompt = f"""사용자 요청: {user_req}
데이터 타입: {state.get('dataset_type', 'unknown')}
파일: {state.get('file_path', '')}

다음 카테고리 중 이 데이터에 적용할 것을 True로 설정하세요 (여러 개 가능):
- semiconductor: 반도체 (Si, Ge, 금속 산화물 절연막 등)
- 2d_materials: 2D 물질 (그래핀, MoS2, TMD 등)
- nanoparticles: 나노입자 (Au, Ag, Pt 등)
- display: 디스플레이 (OLED, LCD의 유기물/금속 필름)

사용자 요청에서 단서가 없으면 모두 False로 두세요 (general 모드).

응답 형식 (JSON만):
{{"semiconductor": false, "2d_materials": false, "nanoparticles": false, "display": false, "reasoning": "..."}}
"""
        try:
            resp = self.chat(prompt, system=system)
            parsed = self._parse_json(resp) or {}
            return {
                "semiconductor": bool(parsed.get("semiconductor", False)),
                "2d_materials": bool(parsed.get("2d_materials", False)),
                "nanoparticles": bool(parsed.get("nanoparticles", False)),
                "display": bool(parsed.get("display", False)),
                "reasoning": parsed.get("reasoning", ""),
            }
        except Exception as e:
            return {
                "semiconductor": False, "2d_materials": False,
                "nanoparticles": False, "display": False,
                "reasoning": f"LLM 실패: {e}. general 모드 사용.",
            }

    def decide_baseline_params(self, state: Dict, user_req: str) -> Dict:
        """Baseline 파라미터 결정."""
        system = "EDS 베이스라인 파라미터 결정 전문가. JSON만 응답."
        prompt = f"""사용자: {user_req}
스펙트럼 상태: peak 감지됨={state.get('peaks_detected', False)}

응답 JSON:
{{"window": 101, "smooth_sigma": 3.0}}

일반적 범위: window 51-201, sigma 1-10. 노이즈 많으면 window/sigma 크게.
"""
        try:
            parsed = self._parse_json(self.chat(prompt, system=system)) or {}
            return {
                "window": int(parsed.get("window", 101)),
                "smooth_sigma": float(parsed.get("smooth_sigma", 3.0)),
            }
        except Exception:
            return {"window": 101, "smooth_sigma": 3.0}

    def decide_pca_components(self, target_count: int, bg_count: int) -> Dict:
        """PCA 컴포넌트 개수 = target + background (규칙 기반, LLM 불필요)."""
        n = max(2, target_count + bg_count)
        return {"components": int(n),
                "reasoning": f"target({target_count}) + background({bg_count}) = {n}"}

    def decide_fit_params(self, state: Dict, user_req: str) -> Dict:
        """원소 피팅 파라미터."""
        system = "EDS 원소 피팅 파라미터 전문가. JSON만 응답."
        prompt = f"""사용자: {user_req}
현재 원소: {state.get('target_elements', [])}
Background: {state.get('background_elements', [])}

응답 JSON:
{{
  "energy_resolution_keV": 0.13,
  "search_half_window_keV": 0.12,
  "fit_half_window_keV": 0.16,
  "full_global_fitting": true,
  "target_fit_source": "Raw - Background",
  "global_reconciliation": true
}}

target_fit_source는 "Raw" 또는 "Raw - Background" 중 하나.
full_global_fitting=true면 전체 파이프라인, false면 target only.
"""
        try:
            parsed = self._parse_json(self.chat(prompt, system=system)) or {}
            src = parsed.get("target_fit_source", "Raw - Background")
            if src not in ("Raw", "Raw - Background"):
                src = "Raw - Background"
            return {
                "energy_resolution_keV": float(parsed.get("energy_resolution_keV", 0.13)),
                "search_half_window_keV": float(parsed.get("search_half_window_keV", 0.12)),
                "fit_half_window_keV": float(parsed.get("fit_half_window_keV", 0.16)),
                "full_global_fitting": bool(parsed.get("full_global_fitting", True)),
                "target_fit_source": src,
                "global_reconciliation": bool(parsed.get("global_reconciliation", True)),
            }
        except Exception:
            return {
                "energy_resolution_keV": 0.13,
                "search_half_window_keV": 0.12,
                "fit_half_window_keV": 0.16,
                "full_global_fitting": True,
                "target_fit_source": "Raw - Background",
                "global_reconciliation": True,
            }

    def decide_map_params(self, state: Dict, user_req: str) -> Dict:
        """원소 맵 파라미터."""
        system = "EDS 원소맵 파라미터 전문가. JSON만 응답."
        prompt = f"""사용자: {user_req}
원소: {state.get('target_elements', [])}

응답 JSON:
{{
  "half_window_keV": 0.06,
  "sideband_gap_keV": 0.03,
  "filter_2d": {{"enabled": false, "method": "gaussian", "param1": 1.0}}
}}

노이즈 많은 데이터면 filter_2d.enabled=true.
"""
        try:
            parsed = self._parse_json(self.chat(prompt, system=system)) or {}
            return {
                "half_window_keV": float(parsed.get("half_window_keV", 0.06)),
                "sideband_gap_keV": float(parsed.get("sideband_gap_keV", 0.03)),
                "filter_2d": parsed.get("filter_2d") or {"enabled": False},
            }
        except Exception:
            return {
                "half_window_keV": 0.06,
                "sideband_gap_keV": 0.03,
                "filter_2d": {"enabled": False},
            }

    def decide_quant_params(self, state: Dict, user_req: str) -> Dict:
        """정량맵 파라미터."""
        system = "EDS 정량 분석 파라미터 전문가. JSON만 응답."
        prompt = f"""사용자: {user_req}
원소: {state.get('target_elements', [])}

응답 JSON:
{{"method": "CL", "factors": {{}}, "filter_2d": {{"enabled": false}}}}

method는 "CL" (Cliff-Lorimer) 또는 "ZAF".
factors 비어있으면 기본 k-factor 사용.
"""
        try:
            parsed = self._parse_json(self.chat(prompt, system=system)) or {}
            method = parsed.get("method", "CL")
            if method not in ("CL", "ZAF"):
                method = "CL"
            return {
                "method": method,
                "factors": parsed.get("factors") or {},
                "filter_2d": parsed.get("filter_2d") or {"enabled": False},
            }
        except Exception:
            return {"method": "CL", "factors": {}, "filter_2d": {"enabled": False}}

    def decide_profile_params(self, state: Dict, user_req: str) -> Dict:
        """프로파일 파라미터."""
        req_lower = user_req.lower()
        direction = "horizontal"
        if any(w in req_lower for w in ("세로", "vertical", "수직")):
            direction = "vertical"
        return {
            "direction": direction,
            "width_px": 5,
            "filter_1d": {"enabled": False},
        }

    def interpret_request(self, user_req: str, state: Dict) -> Dict:
        """
        사용자 요청 → 실행할 스텝 목록으로 해석.
        (고정된 10개 스텝 중 필요한 것만)
        """
        system = (
            "당신은 EDS 분석 워크플로우 플래너입니다. "
            "사용자 요청을 보고 어떤 스텝을 실행할지 JSON으로 응답. 다른 텍스트 금지."
        )
        prompt = f"""사용자 요청: {user_req}

현재 상태:
- 파일 로드: {state.get('file_loaded', False)}
- 원소 설정: {state.get('target_elements', [])}
- 베이스라인: {state.get('baseline_done', False)}
- 피팅: {state.get('fit_done', False)}
- 원소맵: {state.get('maps_generated', 0)} 개
- 정량맵: {state.get('quant_done', False)}

사용 가능한 스텝 (순서 중요):
1. element_hint_scan - 원소 힌트 스캔
2. baseline - 베이스라인 제거
3. pca - PCA 노이즈 제거
4. element_fit - 원소 피팅
5. element_map - 원소맵 생성
6. quantification - 정량맵 생성
7. profile - 라인 프로파일
8. save_recipe - 레시피 저장
9. generate_report - 리포트 생성

응답 JSON:
{{"steps": ["element_hint_scan", "baseline", "element_fit"], "message": "사용자에게 보여줄 안내"}}

"전체" 요청이면 모든 분석 스텝 (element_hint_scan부터 profile까지) 포함.
"""
        try:
            parsed = self._parse_json(self.chat(prompt, system=system)) or {}
            steps = parsed.get("steps", [])
            valid = {
                "element_hint_scan", "baseline", "pca", "element_fit",
                "element_map", "quantification", "profile",
                "save_recipe", "generate_report",
            }
            steps = [s for s in steps if s in valid]
            return {
                "steps": steps,
                "message": parsed.get("message", ""),
            }
        except Exception as e:
            return {"steps": [], "message": f"LLM 파싱 실패: {e}"}

    def generate_summary(self, recipe: Dict, state: Dict) -> str:
        """분석 결과 요약문 생성 (리포트용)."""
        system = "EDS 분석 결과를 한국어로 간결하게 요약하는 전문가."
        prompt = f"""다음 EDS 분석 결과를 3-5문장으로 요약:

원소: {recipe.get('analysis_setup', {}).get('target_elements', [])}
Background: {recipe.get('analysis_setup', {}).get('background_elements', [])}
처리 단계: {[s.get('action') for s in recipe.get('processing_steps', [])]}
맵 생성: {state.get('maps_generated', 0)}개
정량 완료: {state.get('quant_done', False)}

간결한 한국어 요약문만 출력.
"""
        try:
            return self.chat(prompt, system=system)[:500]
        except Exception as e:
            return f"(요약 생성 실패: {e})"
