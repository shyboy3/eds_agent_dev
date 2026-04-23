"""
EDS Agent Studio V2 - Expert Mode
기존 eds_v1872 MainWindow + 하단 Agent Command Frame.
"""

import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path


def open_expert_mode(config, on_close_to_start=None):
    """
    전문가 모드 창 열기.
    - config: Config 싱글톤
    - on_close_to_start: 창 닫을 때 시작 화면으로 돌아갈 콜백 (선택)
    """
    # ── 엔진 경로 확인 ──────────────────────────────────────────────
    if not config.eds_engine_path:
        messagebox.showerror(
            "엔진 없음",
            "eds_v1872 엔진을 찾을 수 없습니다.\n"
            "config.json의 paths.eds_v18_engine 에 경로를 지정하거나,\n"
            "환경변수 EDS_ENGINE_PATH를 설정하세요."
        )
        return None

    # ── 엔진 import ─────────────────────────────────────────────────
    try:
        from app.ui.main_window import MainWindow
    except Exception as e:
        messagebox.showerror(
            "엔진 로드 실패",
            f"eds_v1872 엔진 로드 실패:\n{e}\n\n"
            f"엔진 경로: {config.eds_engine_path}"
        )
        return None

    # ── 코어 모듈 import ────────────────────────────────────────────
    from eds_agent_studio_v2.core.embedding_service import get_embedding_service
    from eds_agent_studio_v2.core.recipe_manager import RecipeManager
    from eds_agent_studio_v2.core import template_engine as tpl
    from eds_agent_studio_v2.agent.interface import EDSInterface
    from eds_agent_studio_v2.agent.llm import OllamaLLM
    from eds_agent_studio_v2.agent.workflow import WorkflowExecutor
    from eds_agent_studio_v2.agent.command_ui import AgentCommandFrame

    # ── 윈도우 생성 ─────────────────────────────────────────────────
    win = tk.Toplevel() if tk._default_root else tk.Tk()
    win.title("EDS Agent Studio V2 - 전문가 모드")
    w = config.get_ui("expert_window_width", 1900)
    h = config.get_ui("expert_window_height", 1300)
    win.geometry(f"{w}x{h}")

    # ── 상단 메뉴바 (모드 전환) ─────────────────────────────────────
    menubar = tk.Menu(win)
    mode_menu = tk.Menu(menubar, tearoff=0)
    mode_menu.add_command(
        label="🔁 모드 변경 (시작 화면으로)",
        command=lambda: _back_to_start(win, on_close_to_start)
    )
    mode_menu.add_separator()
    mode_menu.add_command(label="종료", command=win.destroy)
    menubar.add_cascade(label="모드", menu=mode_menu)
    win.config(menu=menubar)

    # ── 레이아웃: 상단(MainWindow) + 하단(Agent) ───────────────────
    # 세로 PanedWindow로 분리 - 사용자가 드래그 가능
    paned = tk.PanedWindow(win, orient="vertical", sashrelief="raised", sashwidth=6)
    paned.pack(fill="both", expand=True)

    # 상단: 기존 MainWindow 컨텐츠 프레임
    main_frame = ttk.Frame(paned)
    paned.add(main_frame, minsize=600, stretch="always")

    # MainWindow 인스턴스 생성 (기존 eds_v1872 UI)
    # MainWindow는 Tk 인스턴스를 받아서 UI를 빌드하는데,
    # 우리는 Frame에 붙여야 하므로 래핑 방식 사용
    main_win_instance = _instantiate_main_window(main_frame, MainWindow)

    # 하단: Agent Command
    agent_frame_container = ttk.Frame(paned)
    paned.add(agent_frame_container, minsize=260, stretch="never")

    # ── 핵심 서비스 초기화 ──────────────────────────────────────────
    try:
        embedding = get_embedding_service(config.embedding_model)
    except Exception as e:
        print(f"[expert_mode] 임베딩 서비스 초기화 경고: {e}")
        embedding = None

    recipe_manager = None
    try:
        if embedding:
            recipe_manager = RecipeManager(
                recipes_dir=config.recipes_dir,
                vector_db_dir=config.vector_db_dir,
                embedding_service=embedding,
            )
    except Exception as e:
        print(f"[expert_mode] RecipeManager 초기화 경고: {e}")

    # 인터페이스
    interface = EDSInterface(main_win_instance)

    # LLM
    llm = OllamaLLM(
        url=config.ollama_url,
        model=config.ollama_model,
    )

    # 템플릿 정보 (기본으로 standard.html 지정, 레시피 저장/리포트에서 변경 가능)
    templates = tpl.list_templates(config.templates_dir)
    default_template = None
    for t in templates:
        if t["template_id"] == "standard" and t["type"] == "html":
            default_template = t
            break
    if not default_template and templates:
        default_template = templates[0]

    # Workflow Executor
    workflow = WorkflowExecutor(
        interface=interface,
        llm=llm,
        recipe_manager=recipe_manager,
        template_engine=tpl,
        template_info=default_template,
        reports_output_dir=config.reports_output_dir,
    )

    # 템플릿 선택을 보관 (나중에 메뉴에서 변경)
    win._selected_template = default_template
    win._available_templates = templates
    win._config = config
    win._recipe_manager = recipe_manager
    win._template_engine = tpl
    win._workflow = workflow
    win._interface = interface

    # ── 메뉴바에 "리포트" / "레시피" 항목 추가 ──────────────────────
    report_menu = tk.Menu(menubar, tearoff=0)
    report_menu.add_command(
        label="템플릿 선택...",
        command=lambda: _choose_template(win)
    )
    report_menu.add_command(
        label="현재 결과로 리포트 생성",
        command=lambda: _generate_report_now(win)
    )
    menubar.add_cascade(label="리포트", menu=report_menu)

    recipe_menu = tk.Menu(menubar, tearoff=0)
    recipe_menu.add_command(
        label="현재 상태를 레시피로 저장",
        command=lambda: _save_recipe_now(win)
    )
    menubar.add_cascade(label="레시피", menu=recipe_menu)

    # ── Agent Command Frame 삽입 ────────────────────────────────────
    agent_frame = AgentCommandFrame(agent_frame_container, workflow=workflow, llm=llm)
    agent_frame.pack(fill="both", expand=True)

    # 창 닫힐 때
    def _on_close():
        try:
            if workflow.is_running():
                workflow.stop()
        except Exception:
            pass
        win.destroy()
        if on_close_to_start:
            on_close_to_start()

    win.protocol("WM_DELETE_WINDOW", _on_close)

    return win


# ── 헬퍼 ────────────────────────────────────────────────────────────────

def _instantiate_main_window(parent_frame, MainWindow):
    """
    기존 MainWindow를 가져와서 parent_frame에 붙인다.
    MainWindow는 보통 Tk 루트를 받는데, Toplevel/Frame에 붙이기 위해
    생성 후 children을 옮기거나, MainWindow 자체가 frame 기반이면 그대로 사용.
    """
    # eds_v1872의 MainWindow는 Tk 루트를 상속하거나 받는 형태가 흔함.
    # 가장 안전한 방법: Toplevel처럼 사용하지 않고, Frame 안에 MainWindow가
    # 빌드되도록 parent를 넘긴다.
    #
    # 구현 가정: MainWindow(__init__(self, master))가 master 위에 UI를 구성.
    # 만약 MainWindow가 Tk 자체를 상속한다면 내부 wrap 필요.
    try:
        # 가장 자주 쓰이는 패턴: master 인자를 받는 MainWindow
        mw = MainWindow(parent_frame)
    except TypeError:
        try:
            # 인자 없이 생성하는 패턴 (Tk 루트 자체)
            mw = MainWindow()
            # 이 경우 mw 안의 위젯을 parent_frame에 이식해야 하지만 까다로워
            # 별도 Toplevel로 띄우는 fallback
            print("[expert_mode] MainWindow가 독립 Tk를 요구합니다. 별도 창으로 띄웁니다.")
        except Exception as e:
            raise RuntimeError(f"MainWindow 인스턴스화 실패: {e}")

    # MainWindow의 루트 프레임을 parent에 packing
    try:
        if hasattr(mw, "pack"):
            mw.pack(in_=parent_frame, fill="both", expand=True)
        elif hasattr(mw, "frame") and hasattr(mw.frame, "pack"):
            mw.frame.pack(in_=parent_frame, fill="both", expand=True)
    except Exception:
        pass

    return mw


def _back_to_start(win, callback):
    if not callback:
        messagebox.showinfo("모드 변경", "시작 화면 콜백이 설정되지 않았습니다.")
        return
    if messagebox.askyesno("모드 변경", "현재 작업을 닫고 시작 화면으로 이동할까요?"):
        win.destroy()
        callback()


def _choose_template(win):
    """템플릿 선택 다이얼로그."""
    templates = win._available_templates
    if not templates:
        messagebox.showwarning("템플릿 없음", "등록된 템플릿이 없습니다.")
        return

    dlg = tk.Toplevel(win)
    dlg.title("리포트 템플릿 선택")
    dlg.geometry("560x420")
    dlg.transient(win)

    ttk.Label(dlg, text="사용할 리포트 템플릿을 선택하세요:",
              font=("", 10, "bold")).pack(anchor="w", padx=12, pady=(12, 6))

    frm = ttk.Frame(dlg)
    frm.pack(fill="both", expand=True, padx=12, pady=6)

    cols = ("name", "type", "description")
    tv = ttk.Treeview(frm, columns=cols, show="headings", height=12)
    tv.heading("name", text="이름")
    tv.heading("type", text="형식")
    tv.heading("description", text="설명")
    tv.column("name", width=180)
    tv.column("type", width=60, anchor="center")
    tv.column("description", width=280)
    tv.pack(side="left", fill="both", expand=True)

    sb = ttk.Scrollbar(frm, orient="vertical", command=tv.yview)
    sb.pack(side="right", fill="y")
    tv.configure(yscrollcommand=sb.set)

    for t in templates:
        tv.insert("", "end", iid=t["template_id"] + "::" + t["type"],
                  values=(t.get("name", t["template_id"]), t["type"].upper(),
                          t.get("description", "")))

    def _on_ok():
        sel = tv.selection()
        if not sel:
            messagebox.showwarning("선택 필요", "템플릿을 선택하세요.")
            return
        key = sel[0]
        tid, ttype = key.split("::", 1)
        for t in templates:
            if t["template_id"] == tid and t["type"] == ttype:
                win._selected_template = t
                win._workflow.template_info = t
                messagebox.showinfo("템플릿 변경",
                                     f"템플릿이 설정되었습니다: {t.get('name', tid)}")
                break
        dlg.destroy()

    btn_row = ttk.Frame(dlg)
    btn_row.pack(fill="x", padx=12, pady=12)
    ttk.Button(btn_row, text="선택", command=_on_ok).pack(side="right", padx=4)
    ttk.Button(btn_row, text="취소", command=dlg.destroy).pack(side="right")


def _generate_report_now(win):
    """현재 GUI 상태로 즉시 리포트 생성."""
    try:
        tpl = win._template_engine
        iface = win._interface
        recipe_manager = win._recipe_manager
        template_info = win._selected_template

        if not template_info:
            messagebox.showwarning("템플릿 없음", "먼저 템플릿을 선택하세요.")
            return

        # 현재 상태에서 임시 레시피 구성
        state = iface.get_state()
        recipe = {
            "recipe_id": "quick_" + Path(state.get("file_name", "unknown")).stem,
            "name": Path(state.get("file_name", "Report")).stem,
            "description": "즉시 생성된 리포트",
            "author": "user",
            "created": _now_iso(),
            "template_id": template_info["template_id"],
            "source_data": {
                "file_name": state.get("file_name", ""),
                "file_type": state.get("file_type", ""),
                "dataset_type": state.get("dataset_type", ""),
            },
            "analysis_setup": {
                "target_elements": state.get("target_elements", []),
                "background_elements": state.get("background_elements", []),
                "analysis_range": state.get("analysis_range"),
            },
            "processing_steps": [],
        }

        # 결과 이미지 수집 (interface가 제공)
        images = iface.collect_result_images(
            output_dir=win._config.reports_output_dir
        ) if hasattr(iface, "collect_result_images") else {}

        # 출력 파일명
        ext = ".pptx" if template_info["type"] == "pptx" else ".html"
        out_path = win._config.reports_output_dir / f"{recipe['recipe_id']}{ext}"

        tpl.render_report(template_info, recipe, images, out_path)
        messagebox.showinfo("리포트 생성 완료", f"저장됨:\n{out_path}")

        # 탐색기로 열기
        try:
            import os
            if hasattr(os, "startfile"):
                os.startfile(str(out_path))
        except Exception:
            pass

    except Exception as e:
        import traceback
        messagebox.showerror("리포트 생성 실패",
                             f"{e}\n\n{traceback.format_exc()}")


def _save_recipe_now(win):
    """현재 GUI 상태를 레시피로 저장."""
    try:
        recipe_manager = win._recipe_manager
        iface = win._interface
        if not recipe_manager:
            messagebox.showerror("RecipeManager 없음",
                                 "임베딩 서비스 초기화 실패로 레시피 저장 불가.")
            return

        dlg = tk.Toplevel(win)
        dlg.title("레시피 저장")
        dlg.geometry("480x300")
        dlg.transient(win)

        frm = ttk.Frame(dlg)
        frm.pack(fill="both", expand=True, padx=12, pady=12)

        ttk.Label(frm, text="이름:").grid(row=0, column=0, sticky="w", pady=4)
        name_var = tk.StringVar(value=f"Recipe {_now_short()}")
        ttk.Entry(frm, textvariable=name_var, width=40).grid(row=0, column=1, sticky="we", pady=4)

        ttk.Label(frm, text="작성자:").grid(row=1, column=0, sticky="w", pady=4)
        author_var = tk.StringVar(value="")
        ttk.Entry(frm, textvariable=author_var, width=40).grid(row=1, column=1, sticky="we", pady=4)

        ttk.Label(frm, text="설명:").grid(row=2, column=0, sticky="nw", pady=4)
        desc_text = tk.Text(frm, width=40, height=5)
        desc_text.grid(row=2, column=1, sticky="we", pady=4)

        frm.columnconfigure(1, weight=1)

        def _do_save():
            recipe = iface.build_recipe_snapshot(
                name=name_var.get().strip() or "Untitled",
                author=author_var.get().strip(),
                description=desc_text.get("1.0", "end").strip(),
                template_id=(win._selected_template or {}).get("template_id", ""),
            )
            spec = iface.get_spectrum_data() or {}
            import numpy as np
            x = np.asarray(spec.get("x", []), dtype=float)
            y = np.asarray(spec.get("y", []), dtype=float)
            try:
                rid = recipe_manager.save_recipe(recipe, spectrum_x=x, spectrum_y=y)
                messagebox.showinfo("레시피 저장 완료", f"Recipe ID: {rid}")
                dlg.destroy()
            except Exception as e:
                import traceback
                messagebox.showerror("저장 실패", f"{e}\n\n{traceback.format_exc()}")

        btn_row = ttk.Frame(frm)
        btn_row.grid(row=3, column=0, columnspan=2, sticky="e", pady=12)
        ttk.Button(btn_row, text="저장", command=_do_save).pack(side="right", padx=4)
        ttk.Button(btn_row, text="취소", command=dlg.destroy).pack(side="right", padx=4)

    except Exception as e:
        import traceback
        messagebox.showerror("오류", f"{e}\n\n{traceback.format_exc()}")


def _now_iso():
    from datetime import datetime
    return datetime.now().isoformat(timespec="seconds")


def _now_short():
    from datetime import datetime
    return datetime.now().strftime("%Y%m%d_%H%M")
