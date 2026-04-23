"""
EDS Agent Studio V2 - User Mode
일반 사용자용 간소화 UI.
흐름: 파일 선택 → 데이터셋 자동선택 → 레시피 검색 → 실행 → 리포트
"""

import os
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path


def open_user_mode(config, on_close_to_start=None, on_switch_to_expert=None):
    """일반 사용자 모드 창 열기."""
    if not config.eds_engine_path:
        messagebox.showerror(
            "엔진 없음",
            "eds_v1872 엔진을 찾을 수 없습니다. config.json의 경로를 확인하세요."
        )
        return None

    try:
        from app.ui.main_window import MainWindow
    except Exception as e:
        messagebox.showerror("엔진 로드 실패", str(e))
        return None

    from eds_agent_studio_v2.core.embedding_service import get_embedding_service
    from eds_agent_studio_v2.core.recipe_manager import RecipeManager
    from eds_agent_studio_v2.core import template_engine as tpl
    from eds_agent_studio_v2.agent.interface import EDSInterface
    from eds_agent_studio_v2.agent.llm import OllamaLLM
    from eds_agent_studio_v2.agent.workflow import WorkflowExecutor

    # ── 메인 창 ─────────────────────────────────────────────────────
    win = tk.Toplevel() if tk._default_root else tk.Tk()
    win.title("EDS Agent Studio V2 - 일반 사용자 모드")
    win.geometry("1000x720")

    # ── 메뉴바 ──────────────────────────────────────────────────────
    menubar = tk.Menu(win)
    mode_menu = tk.Menu(menubar, tearoff=0)
    mode_menu.add_command(
        label="🔬 전문가 모드로 전환",
        command=lambda: _switch_to_expert(win, on_switch_to_expert)
    )
    mode_menu.add_command(
        label="🔁 시작 화면으로",
        command=lambda: _back_to_start(win, on_close_to_start)
    )
    mode_menu.add_separator()
    mode_menu.add_command(label="종료", command=win.destroy)
    menubar.add_cascade(label="모드", menu=mode_menu)
    win.config(menu=menubar)

    # ── 기존 엔진은 숨김 상태로 생성 (헤드리스 인터페이스용) ──────
    # MainWindow를 별도의 숨겨진 Toplevel에 생성
    hidden_root = tk.Toplevel(win)
    hidden_root.withdraw()  # 숨김

    try:
        main_frame = ttk.Frame(hidden_root)
        main_frame.pack(fill="both", expand=True)
        hidden_mw = MainWindow(main_frame)
        try:
            hidden_mw.pack(in_=main_frame, fill="both", expand=True)
        except Exception:
            pass
    except Exception as e:
        messagebox.showerror("엔진 초기화 실패", str(e))
        win.destroy()
        return None

    # ── 서비스 초기화 ───────────────────────────────────────────────
    try:
        embedding = get_embedding_service(config.embedding_model)
        recipe_manager = RecipeManager(
            recipes_dir=config.recipes_dir,
            vector_db_dir=config.vector_db_dir,
            embedding_service=embedding,
        )
    except Exception as e:
        messagebox.showerror("초기화 실패",
                             f"임베딩/레시피 매니저 초기화 실패:\n{e}")
        win.destroy()
        return None

    interface = EDSInterface(hidden_mw)
    llm = OllamaLLM(url=config.ollama_url, model=config.ollama_model)

    # 기본 템플릿 찾기
    templates = tpl.list_templates(config.templates_dir)
    default_tpl = None
    for t in templates:
        if t["template_id"] == "standard" and t["type"] == "html":
            default_tpl = t
            break
    if not default_tpl and templates:
        default_tpl = templates[0]

    workflow = WorkflowExecutor(
        interface=interface,
        llm=llm,
        recipe_manager=recipe_manager,
        template_engine=tpl,
        template_info=default_tpl,
        reports_output_dir=config.reports_output_dir,
    )

    # ── UI 구성 ─────────────────────────────────────────────────────
    UserModeUI(win, interface, recipe_manager, workflow, config,
               templates, default_tpl,
               on_switch_to_expert=on_switch_to_expert)

    # ── 창 닫힐 때 ──────────────────────────────────────────────────
    def _on_close():
        try:
            if workflow.is_running():
                workflow.stop()
        except Exception:
            pass
        try:
            hidden_root.destroy()
        except Exception:
            pass
        win.destroy()
        if on_close_to_start:
            on_close_to_start()

    win.protocol("WM_DELETE_WINDOW", _on_close)
    return win


class UserModeUI:
    """일반 사용자 UI 관리."""

    def __init__(self, win, interface, recipe_manager, workflow,
                 config, templates, default_tpl, on_switch_to_expert=None):
        self.win = win
        self.interface = interface
        self.recipe_manager = recipe_manager
        self.workflow = workflow
        self.config = config
        self.templates = templates
        self.current_template = default_tpl
        self.on_switch_to_expert = on_switch_to_expert

        self.current_file = None
        self.search_results = []
        self.selected_recipe = None

        self._build_ui()
        self._wire_workflow_callbacks()

    def _build_ui(self):
        # 상단: 타이틀
        top = ttk.Frame(self.win, padding=(16, 10))
        top.pack(fill="x")
        ttk.Label(top, text="🧪 EDS 간편 분석",
                  font=("", 16, "bold")).pack(side="left")
        ttk.Label(top, text="파일을 열고 레시피를 선택하면 분석이 자동으로 실행됩니다.",
                  foreground="#666").pack(side="left", padx=16)

        # Step 1: 파일 선택
        step1 = ttk.LabelFrame(self.win, text="① 파일 열기", padding=10)
        step1.pack(fill="x", padx=16, pady=6)

        file_row = ttk.Frame(step1)
        file_row.pack(fill="x")
        ttk.Button(file_row, text="📁 파일 선택...",
                   command=self._choose_file).pack(side="left")
        self.file_label = ttk.Label(file_row, text="(파일을 선택하세요)",
                                      foreground="#888")
        self.file_label.pack(side="left", padx=12)
        self.dataset_label = ttk.Label(file_row, text="", foreground="#2c5f8d")
        self.dataset_label.pack(side="left", padx=12)

        # Step 2: 레시피 검색
        step2 = ttk.LabelFrame(self.win, text="② 레시피 선택", padding=10)
        step2.pack(fill="both", expand=True, padx=16, pady=6)

        search_row = ttk.Frame(step2)
        search_row.pack(fill="x", pady=(0, 8))
        ttk.Button(search_row, text="🔍 레시피 검색",
                   command=self._search_recipes).pack(side="left")
        ttk.Button(search_row, text="🔬 전문가 모드로 전환",
                   command=self._go_expert).pack(side="left", padx=8)
        self.search_status = ttk.Label(search_row, text="", foreground="#666")
        self.search_status.pack(side="left", padx=12)

        # 레시피 결과 리스트
        result_frame = ttk.Frame(step2)
        result_frame.pack(fill="both", expand=True)

        cols = ("rank", "name", "similarity", "elements", "author")
        self.tv = ttk.Treeview(result_frame, columns=cols, show="headings", height=6)
        self.tv.heading("rank", text="#")
        self.tv.heading("name", text="이름")
        self.tv.heading("similarity", text="유사도")
        self.tv.heading("elements", text="원소")
        self.tv.heading("author", text="작성자")
        self.tv.column("rank", width=40, anchor="center")
        self.tv.column("name", width=260)
        self.tv.column("similarity", width=80, anchor="center")
        self.tv.column("elements", width=160)
        self.tv.column("author", width=100)
        self.tv.pack(side="left", fill="both", expand=True)

        sb = ttk.Scrollbar(result_frame, orient="vertical", command=self.tv.yview)
        sb.pack(side="right", fill="y")
        self.tv.configure(yscrollcommand=sb.set)

        # Step 3: 실행
        step3 = ttk.LabelFrame(self.win, text="③ 실행 & 리포트", padding=10)
        step3.pack(fill="x", padx=16, pady=6)

        tpl_row = ttk.Frame(step3)
        tpl_row.pack(fill="x", pady=(0, 6))
        ttk.Label(tpl_row, text="리포트 템플릿:").pack(side="left")
        self.tpl_var = tk.StringVar(value=self._template_label(self.current_template))
        tpl_menu = ttk.Combobox(tpl_row, textvariable=self.tpl_var,
                                  values=[self._template_label(t) for t in self.templates],
                                  state="readonly", width=40)
        tpl_menu.pack(side="left", padx=8)
        tpl_menu.bind("<<ComboboxSelected>>", self._on_template_changed)

        run_row = ttk.Frame(step3)
        run_row.pack(fill="x")
        self.run_btn = ttk.Button(run_row, text="▶ 선택한 레시피로 분석 실행",
                                    command=self._run_analysis, state="disabled")
        self.run_btn.pack(side="left")
        ttk.Button(run_row, text="⏹ 중단",
                   command=self.workflow.stop).pack(side="left", padx=6)
        self.progress = ttk.Progressbar(run_row, mode="determinate", length=260)
        self.progress.pack(side="left", padx=12)
        self.progress_label = ttk.Label(run_row, text="", foreground="#666")
        self.progress_label.pack(side="left", padx=6)

        # 하단: 상태 로그
        status_row = ttk.Frame(self.win, padding=(16, 4))
        status_row.pack(fill="x")
        self.status_var = tk.StringVar(value="준비 완료")
        ttk.Label(status_row, textvariable=self.status_var,
                  foreground="#2c5f8d").pack(side="left")

        # 이벤트
        self.tv.bind("<<TreeviewSelect>>", self._on_recipe_selected)

    def _template_label(self, t):
        if not t:
            return "(템플릿 없음)"
        return f"[{t['type'].upper()}] {t.get('name', t['template_id'])}"

    def _on_template_changed(self, _e=None):
        label = self.tpl_var.get()
        for t in self.templates:
            if self._template_label(t) == label:
                self.current_template = t
                self.workflow.template_info = t
                break

    def _choose_file(self):
        filetypes = [
            ("EDS files", "*.bcf *.rpl *.raw *.emd *.h5 *.hdf5 *.msa"),
            ("All files", "*.*"),
        ]
        path = filedialog.askopenfilename(title="파일 선택", filetypes=filetypes)
        if not path:
            return
        self.current_file = path
        self.file_label.config(text=Path(path).name, foreground="#111")
        self.status_var.set(f"파일 로딩 중: {Path(path).name}")
        self.win.update_idletasks()

        # 백그라운드 로드
        threading.Thread(target=self._load_file_bg, args=(path,), daemon=True).start()

    def _load_file_bg(self, path):
        try:
            self.interface.load_file(path)
            self.interface.auto_select_datasets()
            state = self.interface.get_state()
            ds_type = state.get("dataset_type", "")
            ds_id = state.get("current_dataset_id", "")

            def _update():
                self.dataset_label.config(text=f"📊 {ds_type}  ({ds_id})")
                self.status_var.set("파일 로드 완료. 레시피 검색이 가능합니다.")

            self.win.after(0, _update)
        except Exception as e:
            import traceback
            tb = traceback.format_exc()
            self.win.after(0, lambda: messagebox.showerror(
                "파일 로드 실패", f"{e}\n\n{tb}"))

    def _search_recipes(self):
        if not self.current_file:
            messagebox.showwarning("파일 필요", "먼저 파일을 선택하세요.")
            return
        self.search_status.config(text="검색 중...")
        self.win.update_idletasks()

        threading.Thread(target=self._search_recipes_bg, daemon=True).start()

    def _search_recipes_bg(self):
        try:
            spec = self.interface.get_spectrum_data()
            if not spec or "x" not in spec or "y" not in spec:
                raise RuntimeError("스펙트럼 데이터를 가져올 수 없습니다.")

            import numpy as np
            x = np.asarray(spec["x"], dtype=float)
            y = np.asarray(spec["y"], dtype=float)

            # 메타데이터 텍스트
            meta = self.interface.get_metadata_snapshot() or {}
            meta_text = " ".join(str(v) for v in meta.values() if isinstance(v, (str, int, float)))

            results = self.recipe_manager.search(
                spectrum_x=x, spectrum_y=y,
                metadata_text=meta_text[:500],
                top_k=5,
            )

            def _update():
                self.search_results = results
                self.tv.delete(*self.tv.get_children())
                if not results:
                    self.search_status.config(text="일치하는 레시피 없음. 전문가 모드 사용 권장.")
                    self.run_btn.config(state="disabled")
                    return
                for i, r in enumerate(results):
                    rec = r["recipe"]
                    setup = rec.get("analysis_setup", {})
                    sim = r.get("combined_score", 0.0) * 100
                    self.tv.insert("", "end", iid=str(i),
                                   values=(
                                       i + 1,
                                       rec.get("name", "-"),
                                       f"{sim:.1f}%",
                                       ", ".join(setup.get("target_elements", [])),
                                       rec.get("author", ""),
                                   ))
                self.search_status.config(text=f"{len(results)}개 후보 발견")

            self.win.after(0, _update)

        except Exception as e:
            import traceback
            tb = traceback.format_exc()
            self.win.after(0, lambda: (
                self.search_status.config(text=f"검색 실패: {e}"),
                messagebox.showerror("검색 실패", f"{e}\n\n{tb}")
            ))

    def _on_recipe_selected(self, _e=None):
        sel = self.tv.selection()
        if not sel:
            self.run_btn.config(state="disabled")
            self.selected_recipe = None
            return
        idx = int(sel[0])
        if 0 <= idx < len(self.search_results):
            self.selected_recipe = self.search_results[idx]["recipe"]
            self.run_btn.config(state="normal")

    def _run_analysis(self):
        if not self.selected_recipe:
            return
        if self.workflow.is_running():
            messagebox.showwarning("진행 중", "이미 분석이 진행 중입니다.")
            return

        # 레시피의 파라미터를 workflow params로 변환
        params = self._recipe_to_params(self.selected_recipe)

        self.progress["value"] = 0
        self.progress_label.config(text="")
        self.status_var.set("분석 시작...")

        # 기본 전체 스텝 실행 (save_recipe는 제외, 이미 있으므로)
        steps = ["baseline", "pca", "element_fit", "element_map",
                 "quantification", "profile", "generate_report"]
        self.workflow.run_async(user_request="", steps=steps, params=params)

    def _recipe_to_params(self, recipe):
        """레시피의 processing_steps → workflow params."""
        params = {}
        for step in recipe.get("processing_steps", []):
            action = step.get("action", "")
            p = step.get("params", {})
            if action in ("baseline", "pca", "element_fit",
                          "element_map", "quantification", "profile"):
                params[action] = p
        # element_hint_scan은 레시피의 target_elements를 직접 적용
        setup = recipe.get("analysis_setup", {})
        if setup.get("target_elements"):
            params["element_fit"] = params.get("element_fit", {})
            # 워크플로우에서 사전 요소 정보가 필요하면 사용
            params["_preset_elements"] = {
                "target_elements": setup.get("target_elements", []),
                "background_elements": setup.get("background_elements", []),
                "analysis_range": setup.get("analysis_range"),
            }
        return params

    def _wire_workflow_callbacks(self):
        total_steps = 7

        def on_step_start(step, label):
            def _update():
                self.status_var.set(f"진행 중: {label}")
            self.win.after(0, _update)

        def on_step_done(step, result):
            def _update():
                self.progress["value"] = min(100, self.progress["value"] + 100 / total_steps)
                self.progress_label.config(text=f"{int(self.progress['value'])}%")
            self.win.after(0, _update)

        def on_done(summary):
            def _update():
                self.progress["value"] = 100
                self.progress_label.config(text="완료")
                if summary.get("success"):
                    report_path = summary.get("report_path")
                    if report_path and Path(report_path).exists():
                        self.status_var.set(f"완료! 리포트: {report_path}")
                        if messagebox.askyesno("완료",
                                               f"분석이 완료되었습니다.\n\n리포트를 여시겠습니까?\n{report_path}"):
                            self._open_file(report_path)
                    else:
                        self.status_var.set("완료 (리포트 생성 실패)")
                else:
                    failed = summary.get("steps_failed", [])
                    self.status_var.set(f"실패: {len(failed)}개 스텝 에러")
                    messagebox.showerror("분석 실패",
                                         "\n".join(f"- {f['step']}: {f['error']}"
                                                   for f in failed))
            self.win.after(0, _update)

        def on_error(step, err):
            print(f"[UserMode] error in {step}: {err}")

        self.workflow.on_step_start = on_step_start
        self.workflow.on_step_done = on_step_done
        self.workflow.on_done = on_done
        self.workflow.on_error = on_error

    def _open_file(self, path):
        try:
            if hasattr(os, "startfile"):
                os.startfile(str(path))
            elif os.uname().sysname == "Darwin":
                os.system(f'open "{path}"')
            else:
                os.system(f'xdg-open "{path}"')
        except Exception as e:
            print(f"파일 열기 실패: {e}")

    def _go_expert(self):
        if messagebox.askyesno(
            "전문가 모드 전환",
            "일반 사용자 모드를 닫고 전문가 모드로 이동합니다. 계속할까요?"
        ):
            self.win.destroy()
            if self.on_switch_to_expert:
                self.on_switch_to_expert()


def _switch_to_expert(win, callback):
    if not callback:
        messagebox.showinfo("모드 전환", "콜백이 설정되지 않았습니다.")
        return
    if messagebox.askyesno("전문가 모드 전환",
                           "일반 사용자 모드를 닫고 전문가 모드로 이동합니다."):
        win.destroy()
        callback()


def _back_to_start(win, callback):
    if not callback:
        return
    if messagebox.askyesno("시작 화면", "시작 화면으로 이동하시겠습니까?"):
        win.destroy()
        callback()
