"""
EDS Agent Studio V2 - 진입점
시작 화면에서 3개 모드 중 하나를 선택.
"""

import sys
import os
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path


def _ensure_packaged_path():
    """이 파일이 있는 디렉토리의 부모를 sys.path에 추가 (패키지 import용)."""
    here = Path(__file__).parent.resolve()
    parent = str(here.parent)
    if parent not in sys.path:
        sys.path.insert(0, parent)


def main():
    _ensure_packaged_path()

    from eds_agent_studio_v2.core.config import (
        get_config, setup_paths, remove_proxy_env
    )

    # 환경 준비
    remove_proxy_env()
    config = get_config()
    setup_paths(config)

    # 첫 실행 시 기본 PPTX 템플릿 생성
    try:
        _build_default_templates(config)
    except Exception as e:
        print(f"[main] 기본 템플릿 생성 경고: {e}")

    # 시작 화면
    root = tk.Tk()
    root.title("EDS Agent Studio V2")

    StartScreen(root, config)

    root.mainloop()


def _build_default_templates(config):
    """기본 템플릿이 없으면 생성."""
    # HTML 템플릿은 이미 패키지에 있으면 config.templates_dir로 복사
    pkg_templates = Path(__file__).parent / "templates"
    target_templates = config.templates_dir

    if pkg_templates.exists() and pkg_templates != target_templates:
        # HTML 템플릿 복사
        import shutil
        for sub in ("html", "pptx"):
            src_sub = pkg_templates / sub
            dst_sub = target_templates / sub
            dst_sub.mkdir(parents=True, exist_ok=True)
            if src_sub.exists():
                for f in src_sub.glob("*"):
                    dst = dst_sub / f.name
                    if not dst.exists():
                        try:
                            shutil.copy2(f, dst)
                        except Exception:
                            pass

    # PPTX 템플릿 자동 생성 (없을 경우만)
    try:
        sys.path.insert(0, str(pkg_templates))
        from eds_agent_studio_v2.templates._build_default_pptx import (
            create_default_pptx_templates
        )
        create_default_pptx_templates(target_templates)
    except Exception as e:
        print(f"[templates] PPTX 생성 생략: {e}")


class StartScreen:
    """3가지 모드 중 하나를 선택하는 시작 화면."""

    def __init__(self, root, config):
        self.root = root
        self.config = config

        w = config.get_ui("start_window_width", 700)
        h = config.get_ui("start_window_height", 520)

        # 화면 중앙에 배치
        root.update_idletasks()
        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()
        x = (sw - w) // 2
        y = (sh - h) // 2
        root.geometry(f"{w}x{h}+{x}+{y}")
        root.resizable(False, False)

        self._build_ui()

    def _build_ui(self):
        # 배경
        bg_color = "#f5f7fa"
        self.root.configure(bg=bg_color)

        # 헤더
        header = tk.Frame(self.root, bg=bg_color)
        header.pack(pady=(30, 10))

        tk.Label(header, text="🔬 EDS Agent Studio", bg=bg_color,
                 font=("", 28, "bold"), fg="#1a3e5c").pack()
        tk.Label(header, text="Version 2.0  |  AI-Powered EDS Analysis", bg=bg_color,
                 font=("", 11), fg="#666").pack(pady=(4, 0))

        # 모드 선택 버튼들
        btn_frame = tk.Frame(self.root, bg=bg_color)
        btn_frame.pack(pady=30, padx=50, fill="x")

        self._mode_button(
            btn_frame,
            icon="🔬",
            title="전문가 모드",
            subtitle="기존 EDS 분석 GUI + Agent 보조",
            description="모든 분석 기능에 접근 가능. Agent가 파이프라인을 자동 수행하고 레시피를 학습합니다.",
            color="#2c5f8d",
            command=self._open_expert,
        )

        self._mode_button(
            btn_frame,
            icon="👤",
            title="일반 사용자 모드",
            subtitle="파일 열고 → 레시피 선택 → 리포트",
            description="저장된 레시피 중 적절한 것을 자동 추천. 클릭 한 번으로 분석이 실행됩니다.",
            color="#4a90d9",
            command=self._open_user,
        )

        self._mode_button(
            btn_frame,
            icon="📁",
            title="데이터 관리 모드",
            subtitle="레시피 · 템플릿 · 설정 관리",
            description="레시피 CRUD, 템플릿 등록/삭제, 경로·LLM·임베딩 모델 설정.",
            color="#6b7280",
            command=self._open_admin,
        )

        # 하단 정보
        footer = tk.Frame(self.root, bg=bg_color)
        footer.pack(side="bottom", fill="x", pady=10)

        engine_path = self.config.eds_engine_path or "(엔진을 찾을 수 없음)"
        tk.Label(footer, text=f"Engine: {engine_path}", bg=bg_color,
                 font=("", 9), fg="#999").pack()

    def _mode_button(self, parent, icon, title, subtitle, description,
                      color, command):
        frame = tk.Frame(parent, bg="white", relief="ridge", bd=1,
                         cursor="hand2", highlightthickness=0)
        frame.pack(fill="x", pady=4)

        # 왼쪽 아이콘
        left = tk.Frame(frame, bg=color, width=70)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        tk.Label(left, text=icon, bg=color, fg="white",
                 font=("", 28)).pack(expand=True)

        # 오른쪽 텍스트
        right = tk.Frame(frame, bg="white", padx=16, pady=10)
        right.pack(side="left", fill="both", expand=True)

        tk.Label(right, text=title, bg="white", anchor="w",
                 font=("", 13, "bold"), fg=color).pack(anchor="w")
        tk.Label(right, text=subtitle, bg="white", anchor="w",
                 font=("", 10), fg="#333").pack(anchor="w", pady=(1, 4))
        tk.Label(right, text=description, bg="white", anchor="w",
                 font=("", 9), fg="#888", wraplength=480,
                 justify="left").pack(anchor="w")

        # 클릭 이벤트 바인딩 (frame 전체)
        for w in (frame, left, right) + tuple(right.winfo_children()) + tuple(left.winfo_children()):
            w.bind("<Button-1>", lambda _e: command())

        # 호버 효과
        def _on_enter(_e):
            frame.configure(bd=2, relief="solid")
        def _on_leave(_e):
            frame.configure(bd=1, relief="ridge")
        for w in (frame, left, right):
            w.bind("<Enter>", _on_enter)
            w.bind("<Leave>", _on_leave)

    # ── 모드 진입 ───────────────────────────────────────────────────

    def _open_expert(self):
        from eds_agent_studio_v2.modes.expert_mode import open_expert_mode
        self.root.withdraw()
        try:
            open_expert_mode(
                self.config,
                on_close_to_start=self._show_start_again,
            )
        except Exception as e:
            import traceback
            messagebox.showerror("전문가 모드 실패",
                                 f"{e}\n\n{traceback.format_exc()}")
            self.root.deiconify()

    def _open_user(self):
        from eds_agent_studio_v2.modes.user_mode import open_user_mode
        self.root.withdraw()
        try:
            open_user_mode(
                self.config,
                on_close_to_start=self._show_start_again,
                on_switch_to_expert=self._switch_user_to_expert,
            )
        except Exception as e:
            import traceback
            messagebox.showerror("일반 사용자 모드 실패",
                                 f"{e}\n\n{traceback.format_exc()}")
            self.root.deiconify()

    def _open_admin(self):
        from eds_agent_studio_v2.modes.admin_mode import open_admin_mode
        self.root.withdraw()
        try:
            open_admin_mode(
                self.config,
                on_close_to_start=self._show_start_again,
            )
        except Exception as e:
            import traceback
            messagebox.showerror("관리 모드 실패",
                                 f"{e}\n\n{traceback.format_exc()}")
            self.root.deiconify()

    def _show_start_again(self):
        self.root.deiconify()

    def _switch_user_to_expert(self):
        """일반 사용자 → 전문가 모드 전환."""
        from eds_agent_studio_v2.modes.expert_mode import open_expert_mode
        try:
            open_expert_mode(
                self.config,
                on_close_to_start=self._show_start_again,
            )
        except Exception as e:
            import traceback
            messagebox.showerror("전환 실패",
                                 f"{e}\n\n{traceback.format_exc()}")
            self.root.deiconify()


if __name__ == "__main__":
    main()
