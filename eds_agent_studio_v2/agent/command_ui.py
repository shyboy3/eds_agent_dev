"""
EDS Agent Studio V2 - Agent Command UI
전문가 모드 하단에 붙는 Agent 커맨드 창.
"""

import queue
import threading
import tkinter as tk
from tkinter import ttk, messagebox


LEVEL_COLORS = {
    "info": "#cccccc",
    "ok": "#4ade80",
    "err": "#f87171",
    "agent": "#60a5fa",
    "user": "#fbbf24",
}


class AgentCommandFrame(ttk.Frame):
    """Agent 명령창. 로그 + 입력 + 빠른 버튼."""

    def __init__(self, master, workflow, llm, **kwargs):
        super().__init__(master, **kwargs)
        self.workflow = workflow
        self.llm = llm
        self._log_queue = queue.Queue()
        self._build_ui()
        self._wire_workflow_callbacks()
        self._poll_logs()

    # ── UI 구성 ──────────────────────────────────────────────────────

    def _build_ui(self):
        self.configure(padding=6)

        # 타이틀 바
        header = ttk.Frame(self)
        header.pack(fill="x", pady=(0, 4))
        ttk.Label(header, text="🤖 Agent Command",
                  font=("", 11, "bold")).pack(side="left")
        self.status_var = tk.StringVar(value="대기 중")
        ttk.Label(header, textvariable=self.status_var,
                  foreground="#666").pack(side="left", padx=12)
        ttk.Button(header, text="⚙ LLM 설정",
                   command=self._open_llm_settings,
                   width=12).pack(side="right")

        # 메인 split: 왼쪽 로그, 오른쪽 빠른버튼
        body = ttk.Frame(self)
        body.pack(fill="both", expand=True)

        # ── 왼쪽: 로그 창 ─────────────────────────────────
        left = ttk.Frame(body)
        left.pack(side="left", fill="both", expand=True)

        log_wrap = ttk.Frame(left)
        log_wrap.pack(fill="both", expand=True)
        self.log_text = tk.Text(log_wrap, bg="#1e1e1e", fg="#d4d4d4",
                                  font=("Consolas", 10), wrap="word",
                                  height=8, state="disabled",
                                  insertbackground="#ffffff")
        sb = ttk.Scrollbar(log_wrap, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=sb.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        # 태그
        for lvl, color in LEVEL_COLORS.items():
            self.log_text.tag_configure(lvl, foreground=color)

        # 입력줄
        input_row = ttk.Frame(left)
        input_row.pack(fill="x", pady=(6, 0))
        self.input_var = tk.StringVar()
        self.input_entry = ttk.Entry(input_row, textvariable=self.input_var)
        self.input_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.input_entry.bind("<Return>", lambda e: self._send_input())
        self.send_btn = ttk.Button(input_row, text="전송 ▶",
                                    command=self._send_input, width=10)
        self.send_btn.pack(side="left", padx=(0, 4))
        self.pause_btn = ttk.Button(input_row, text="⏸ 일시정지",
                                     command=self._toggle_pause, width=12,
                                     state="disabled")
        self.pause_btn.pack(side="left", padx=(0, 4))
        self.stop_btn = ttk.Button(input_row, text="■ 중단",
                                    command=self._stop_workflow, width=8,
                                    state="disabled")
        self.stop_btn.pack(side="left")

        # ── 오른쪽: 빠른 버튼 ──────────────────────────────
        right = ttk.LabelFrame(body, text="빠른 명령")
        right.pack(side="right", fill="y", padx=(6, 0))

        quick_buttons = [
            ("1) 원소 힌트 스캔", "element_hint_scan"),
            ("2) 베이스라인", "baseline"),
            ("3) PCA 노이즈 제거", "pca"),
            ("4) 원소 피팅", "element_fit"),
            ("5) 원소 맵", "element_map"),
            ("6) 정량맵", "quantification"),
            ("7) 프로파일", "profile"),
            ("— 레시피 확인", "save_recipe"),
            ("— 리포트 생성", "generate_report"),
            ("ℹ 상태 확인", "_status"),
        ]
        for label, step in quick_buttons:
            btn = ttk.Button(right, text=label, width=20,
                             command=lambda s=step: self._quick_run(s))
            btn.pack(fill="x", padx=4, pady=2)

        # 초기 로그
        self._log("Agent 준비 완료. 명령어를 입력하거나 빠른 명령을 사용하세요.", "info")

    # ── 로그 ────────────────────────────────────────────────────────

    def _log(self, msg: str, level: str = "info"):
        self._log_queue.put((msg, level))

    def _poll_logs(self):
        try:
            while True:
                msg, level = self._log_queue.get_nowait()
                self.log_text.configure(state="normal")
                self.log_text.insert("end", msg + "\n", level)
                self.log_text.see("end")
                self.log_text.configure(state="disabled")
        except queue.Empty:
            pass
        self.after(100, self._poll_logs)

    # ── Workflow 콜백 ───────────────────────────────────────────────

    def _wire_workflow_callbacks(self):
        self.workflow.on_step_start = lambda step, label: (
            self._log(f"▶ {label}", "agent"),
            self._set_status(f"실행 중: {label}"),
        )
        self.workflow.on_step_done = lambda step, result: (
            self._log(f"  ✔ {step} 완료", "ok")
        )
        self.workflow.on_log = lambda msg, level: self._log(msg, level)
        self.workflow.on_done = self._on_workflow_done
        self.workflow.on_error = lambda step, err: self._log(f"  ✖ {step} 에러", "err")

    def _on_workflow_done(self, summary):
        self._log("━" * 40, "info")
        if summary.get("success"):
            self._log(f"✅ 완료. {len(summary.get('steps_done', []))}개 스텝 성공.", "ok")
        else:
            failed = summary.get("steps_failed", [])
            self._log(f"⚠ 일부 실패: {len(failed)}개", "err")
        if summary.get("recipe_id"):
            self._log(f"레시피 ID: {summary['recipe_id']}", "info")
        if summary.get("report_path"):
            self._log(f"리포트: {summary['report_path']}", "info")
        self._set_status("대기 중")
        self._set_running(False)

    # ── 입력 처리 ───────────────────────────────────────────────────

    def _send_input(self):
        text = self.input_var.get().strip()
        if not text:
            return
        self.input_var.set("")
        self._log(f"❯ {text}", "user")
        self._set_running(True)
        self.workflow.run_async(user_request=text)

    def _quick_run(self, step: str):
        if step == "_status":
            self._log_state()
            return
        if self.workflow.is_running():
            self._log("현재 실행 중입니다.", "err")
            return
        label = {
            "element_hint_scan": "원소 힌트 스캔",
            "baseline": "베이스라인",
            "pca": "PCA 노이즈 제거",
            "element_fit": "원소 피팅",
            "element_map": "원소 맵",
            "quantification": "정량맵",
            "profile": "프로파일",
            "save_recipe": "레시피 저장",
            "generate_report": "리포트 생성",
        }.get(step, step)
        self._log(f"❯ [빠른 명령] {label}", "user")
        self._set_running(True)
        self.workflow.run_async(steps=[step])

    def _log_state(self):
        try:
            state = self.workflow.interface.get_state()
            self._log(f"파일: {state.get('file_path') or '-'}", "info")
            self._log(f"데이터셋: {state.get('dataset_selected')} ({state.get('dataset_type')})", "info")
            self._log(f"원소: {state.get('target_elements')}", "info")
            self._log(f"베이스라인: {state.get('baseline_done')}, "
                       f"피팅: {state.get('fit_done')}, "
                       f"맵: {state.get('maps_generated')}개", "info")
        except Exception as e:
            self._log(f"상태 조회 실패: {e}", "err")

    # ── 제어 버튼 ────────────────────────────────────────────────────

    def _toggle_pause(self):
        if self.workflow._pause.is_set():
            self.workflow.resume()
            self.pause_btn.configure(text="⏸ 일시정지")
            self._log("재개", "info")
        else:
            self.workflow.pause()
            self.pause_btn.configure(text="▶ 재개")
            self._log("일시정지", "info")

    def _stop_workflow(self):
        self.workflow.stop()
        self._log("중단 요청됨. 현재 스텝 완료 후 멈춥니다.", "err")

    def _set_running(self, running: bool):
        state = "disabled" if running else "normal"
        self.send_btn.configure(state=state)
        self.pause_btn.configure(state="normal" if running else "disabled")
        self.stop_btn.configure(state="normal" if running else "disabled")

    def _set_status(self, text: str):
        self.status_var.set(text)

    # ── 설정 ────────────────────────────────────────────────────────

    def _open_llm_settings(self):
        from core.config import get_config
        cfg = get_config()
        dialog = tk.Toplevel(self)
        dialog.title("LLM 설정")
        dialog.geometry("500x280")
        dialog.transient(self.winfo_toplevel())

        frm = ttk.Frame(dialog, padding=12)
        frm.pack(fill="both", expand=True)

        ttk.Label(frm, text="Ollama URL:").grid(row=0, column=0, sticky="w", pady=4)
        url_var = tk.StringVar(value=cfg.ollama_url)
        ttk.Entry(frm, textvariable=url_var, width=40).grid(row=0, column=1, sticky="ew", pady=4)

        ttk.Label(frm, text="Model:").grid(row=1, column=0, sticky="w", pady=4)
        model_var = tk.StringVar(value=cfg.ollama_model)
        model_combo = ttk.Combobox(frm, textvariable=model_var, width=38)
        model_combo.grid(row=1, column=1, sticky="ew", pady=4)

        # 상태
        status_var = tk.StringVar(value="")
        ttk.Label(frm, textvariable=status_var, foreground="#666").grid(
            row=2, column=0, columnspan=2, sticky="w", pady=4)

        def _test():
            from .llm import OllamaLLM
            llm = OllamaLLM(url=url_var.get(), model=model_var.get())
            if llm.is_available():
                models = llm.list_models()
                model_combo["values"] = models
                status_var.set(f"✅ 연결됨. 모델 {len(models)}개 발견")
            else:
                status_var.set("❌ 연결 실패")

        def _save():
            cfg.ollama_url = url_var.get()
            cfg.ollama_model = model_var.get()
            cfg.save()
            # LLM 재설정
            self.llm.url = url_var.get().rstrip("/")
            self.llm.model = model_var.get()
            status_var.set("저장됨")
            dialog.after(800, dialog.destroy)

        btn_row = ttk.Frame(frm)
        btn_row.grid(row=3, column=0, columnspan=2, pady=12)
        ttk.Button(btn_row, text="연결 테스트", command=_test).pack(side="left", padx=4)
        ttk.Button(btn_row, text="저장", command=_save).pack(side="left", padx=4)
        ttk.Button(btn_row, text="취소", command=dialog.destroy).pack(side="left", padx=4)

        frm.columnconfigure(1, weight=1)
