"""
EDS Agent Studio V2 - Admin Mode
데이터 관리 모드: 레시피 CRUD, 템플릿 관리, 설정.
"""

import json
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
from datetime import datetime


def open_admin_mode(config, on_close_to_start=None):
    """데이터 관리 모드 창 열기."""
    from eds_agent_studio_v2.core.embedding_service import (
        get_embedding_service, EmbeddingService
    )
    from eds_agent_studio_v2.core.recipe_manager import RecipeManager
    from eds_agent_studio_v2.core import template_engine as tpl

    win = tk.Toplevel() if tk._default_root else tk.Tk()
    win.title("EDS Agent Studio V2 - 데이터 관리")
    win.geometry("1200x820")

    # 메뉴
    menubar = tk.Menu(win)
    mode_menu = tk.Menu(menubar, tearoff=0)
    mode_menu.add_command(
        label="🔁 시작 화면으로",
        command=lambda: _back_to_start(win, on_close_to_start)
    )
    mode_menu.add_separator()
    mode_menu.add_command(label="종료", command=win.destroy)
    menubar.add_cascade(label="모드", menu=mode_menu)
    win.config(menu=menubar)

    # 서비스 초기화
    try:
        embedding = get_embedding_service(config.embedding_model)
        recipe_manager = RecipeManager(
            recipes_dir=config.recipes_dir,
            vector_db_dir=config.vector_db_dir,
            embedding_service=embedding,
        )
    except Exception as e:
        messagebox.showwarning("서비스 초기화 경고",
                                f"임베딩 서비스 초기화 실패 (레시피 벡터 검색 불가):\n{e}")
        embedding = None
        recipe_manager = None

    # 탭 노트북
    nb = ttk.Notebook(win)
    nb.pack(fill="both", expand=True, padx=8, pady=8)

    RecipeTab(nb, recipe_manager, config)
    TemplateTab(nb, tpl, config)
    SettingsTab(nb, config, recipe_manager, on_embedding_change=embedding)
    StatsTab(nb, recipe_manager)

    def _on_close():
        win.destroy()
        if on_close_to_start:
            on_close_to_start()
    win.protocol("WM_DELETE_WINDOW", _on_close)

    return win


# ══ 레시피 탭 ═══════════════════════════════════════════════════════

class RecipeTab:
    def __init__(self, notebook, recipe_manager, config):
        self.rm = recipe_manager
        self.config = config

        frame = ttk.Frame(notebook, padding=10)
        notebook.add(frame, text="📋 레시피")
        self.frame = frame

        # 상단 필터 바
        filter_row = ttk.Frame(frame)
        filter_row.pack(fill="x", pady=(0, 8))

        ttk.Label(filter_row, text="원소:").pack(side="left")
        self.element_var = tk.StringVar()
        ttk.Entry(filter_row, textvariable=self.element_var, width=12).pack(side="left", padx=4)

        ttk.Label(filter_row, text="작성자:").pack(side="left", padx=(8, 0))
        self.author_var = tk.StringVar()
        ttk.Entry(filter_row, textvariable=self.author_var, width=12).pack(side="left", padx=4)

        ttk.Button(filter_row, text="🔍 검색", command=self.refresh).pack(side="left", padx=8)
        ttk.Button(filter_row, text="🔄 새로고침", command=self.refresh_all).pack(side="left")

        # 액션 버튼
        action_row = ttk.Frame(frame)
        action_row.pack(fill="x", pady=(0, 8))
        ttk.Button(action_row, text="👁 보기",
                   command=self._view_selected).pack(side="left", padx=2)
        ttk.Button(action_row, text="✏ 편집",
                   command=self._edit_selected).pack(side="left", padx=2)
        ttk.Button(action_row, text="📋 복제",
                   command=self._duplicate_selected).pack(side="left", padx=2)
        ttk.Button(action_row, text="🗑 삭제",
                   command=self._delete_selected).pack(side="left", padx=2)
        ttk.Button(action_row, text="📤 내보내기 (JSON)",
                   command=self._export_selected).pack(side="left", padx=2)
        ttk.Button(action_row, text="📥 가져오기",
                   command=self._import_recipe).pack(side="left", padx=2)

        # 테이블
        cols = ("id", "name", "author", "created", "elements", "type", "template")
        self.tv = ttk.Treeview(frame, columns=cols, show="headings", height=20)
        headers = {"id": ("Recipe ID", 180), "name": ("이름", 220),
                   "author": ("작성자", 100), "created": ("날짜", 100),
                   "elements": ("원소", 160), "type": ("데이터셋", 100),
                   "template": ("템플릿", 120)}
        for key, (title, width) in headers.items():
            self.tv.heading(key, text=title)
            self.tv.column(key, width=width)

        vsb = ttk.Scrollbar(frame, orient="vertical", command=self.tv.yview)
        self.tv.configure(yscrollcommand=vsb.set)
        self.tv.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        self.refresh_all()

    def refresh_all(self):
        self.element_var.set("")
        self.author_var.set("")
        self.refresh()

    def refresh(self):
        self.tv.delete(*self.tv.get_children())
        if not self.rm:
            return
        element = self.element_var.get().strip()
        author = self.author_var.get().strip()
        recipes = self.rm.list_by_filter(
            element=element or None, author=author or None
        ) if (element or author) else self.rm.list_all()

        for r in recipes:
            setup = r.get("analysis_setup", {})
            source = r.get("source_data", {})
            self.tv.insert("", "end", iid=r.get("recipe_id", ""),
                           values=(
                               r.get("recipe_id", ""),
                               r.get("name", ""),
                               r.get("author", ""),
                               r.get("created", "")[:10],
                               ", ".join(setup.get("target_elements", [])),
                               source.get("dataset_type", ""),
                               r.get("template_id", ""),
                           ))

    def _selected_id(self):
        sel = self.tv.selection()
        if not sel:
            messagebox.showwarning("선택 필요", "먼저 레시피를 선택하세요.")
            return None
        return sel[0]

    def _view_selected(self):
        rid = self._selected_id()
        if not rid or not self.rm:
            return
        recipe = self.rm.load_recipe(rid)
        if not recipe:
            return
        self._show_recipe_dialog(recipe, editable=False)

    def _edit_selected(self):
        rid = self._selected_id()
        if not rid or not self.rm:
            return
        recipe = self.rm.load_recipe(rid)
        if not recipe:
            return
        self._show_recipe_dialog(recipe, editable=True)

    def _duplicate_selected(self):
        rid = self._selected_id()
        if not rid or not self.rm:
            return
        new_rid = self.rm.duplicate_recipe(rid)
        if new_rid:
            messagebox.showinfo("복제 완료", f"새 레시피: {new_rid}")
            self.refresh()

    def _delete_selected(self):
        rid = self._selected_id()
        if not rid or not self.rm:
            return
        if messagebox.askyesno("삭제 확인", f"레시피 {rid}를 삭제합니다. 계속할까요?"):
            self.rm.delete_recipe(rid)
            self.refresh()

    def _export_selected(self):
        rid = self._selected_id()
        if not rid or not self.rm:
            return
        recipe = self.rm.load_recipe(rid)
        if not recipe:
            return
        path = filedialog.asksaveasfilename(
            title="레시피 내보내기",
            defaultextension=".json",
            initialfile=f"{rid}.json",
            filetypes=[("JSON", "*.json")]
        )
        if not path:
            return
        with open(path, "w", encoding="utf-8") as f:
            json.dump(recipe, f, indent=2, ensure_ascii=False, default=str)
        messagebox.showinfo("내보내기 완료", str(path))

    def _import_recipe(self):
        if not self.rm:
            return
        path = filedialog.askopenfilename(
            title="레시피 가져오기",
            filetypes=[("JSON", "*.json"), ("All files", "*.*")]
        )
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                recipe = json.load(f)
            self.rm.save_recipe(recipe, skip_vectors=True)
            messagebox.showinfo("가져오기 완료",
                                 f"레시피 가져왔습니다: {recipe.get('recipe_id', '')}\n"
                                 f"(벡터 재계산은 설정 탭에서 가능)")
            self.refresh()
        except Exception as e:
            messagebox.showerror("가져오기 실패", str(e))

    def _show_recipe_dialog(self, recipe, editable=False):
        dlg = tk.Toplevel(self.frame)
        dlg.title(f"레시피: {recipe.get('name', '')}")
        dlg.geometry("820x600")

        # JSON 편집기
        txt = tk.Text(dlg, wrap="none", font=("Consolas", 10))
        vsb = ttk.Scrollbar(dlg, orient="vertical", command=txt.yview)
        hsb = ttk.Scrollbar(dlg, orient="horizontal", command=txt.xview)
        txt.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        txt.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="we")
        dlg.rowconfigure(0, weight=1)
        dlg.columnconfigure(0, weight=1)

        txt.insert("1.0", json.dumps(recipe, indent=2, ensure_ascii=False, default=str))
        if not editable:
            txt.configure(state="disabled")

        btn_row = ttk.Frame(dlg)
        btn_row.grid(row=2, column=0, columnspan=2, sticky="e", padx=8, pady=8)

        if editable:
            def _save():
                try:
                    new_recipe = json.loads(txt.get("1.0", "end"))
                    self.rm.update_recipe(new_recipe)
                    self.refresh()
                    dlg.destroy()
                    messagebox.showinfo("저장 완료", "레시피가 업데이트되었습니다.")
                except Exception as e:
                    messagebox.showerror("JSON 오류", str(e))
            ttk.Button(btn_row, text="💾 저장", command=_save).pack(side="right", padx=4)

        ttk.Button(btn_row, text="닫기", command=dlg.destroy).pack(side="right")


# ══ 템플릿 탭 ═══════════════════════════════════════════════════════

class TemplateTab:
    def __init__(self, notebook, tpl_module, config):
        self.tpl = tpl_module
        self.config = config

        frame = ttk.Frame(notebook, padding=10)
        notebook.add(frame, text="📄 템플릿")
        self.frame = frame

        # 버튼 바
        btn_row = ttk.Frame(frame)
        btn_row.pack(fill="x", pady=(0, 8))
        ttk.Button(btn_row, text="➕ 템플릿 등록...",
                   command=self._register).pack(side="left", padx=2)
        ttk.Button(btn_row, text="🗑 삭제",
                   command=self._delete).pack(side="left", padx=2)
        ttk.Button(btn_row, text="🔄 새로고침",
                   command=self.refresh).pack(side="left", padx=2)
        ttk.Button(btn_row, text="📂 템플릿 폴더 열기",
                   command=self._open_folder).pack(side="left", padx=2)

        # 테이블
        cols = ("id", "type", "name", "description", "author")
        self.tv = ttk.Treeview(frame, columns=cols, show="headings", height=20)
        widths = {"id": 160, "type": 70, "name": 200, "description": 360, "author": 100}
        headers = {"id": "Template ID", "type": "형식", "name": "이름",
                   "description": "설명", "author": "작성자"}
        for k, v in headers.items():
            self.tv.heading(k, text=v)
            self.tv.column(k, width=widths[k],
                           anchor="center" if k == "type" else "w")
        self.tv.pack(side="left", fill="both", expand=True)

        vsb = ttk.Scrollbar(frame, orient="vertical", command=self.tv.yview)
        vsb.pack(side="right", fill="y")
        self.tv.configure(yscrollcommand=vsb.set)

        self.refresh()

    def refresh(self):
        self.tv.delete(*self.tv.get_children())
        templates = self.tpl.list_templates(self.config.templates_dir)
        for t in templates:
            key = t["template_id"] + "::" + t["type"]
            self.tv.insert("", "end", iid=key,
                           values=(t["template_id"], t["type"].upper(),
                                   t.get("name", ""), t.get("description", ""),
                                   t.get("author", "")))

    def _register(self):
        path = filedialog.askopenfilename(
            title="템플릿 파일 선택",
            filetypes=[("HTML/PPT", "*.html *.htm *.pptx"), ("All", "*.*")]
        )
        if not path:
            return
        ext = Path(path).suffix.lower()
        ttype = "pptx" if ext == ".pptx" else "html"

        dlg = tk.Toplevel(self.frame)
        dlg.title("템플릿 등록")
        dlg.geometry("440x260")

        frm = ttk.Frame(dlg, padding=10)
        frm.pack(fill="both", expand=True)

        ttk.Label(frm, text="Template ID:").grid(row=0, column=0, sticky="w", pady=4)
        id_var = tk.StringVar(value=Path(path).stem.lower().replace(" ", "_"))
        ttk.Entry(frm, textvariable=id_var, width=30).grid(row=0, column=1, pady=4, sticky="we")

        ttk.Label(frm, text="표시 이름:").grid(row=1, column=0, sticky="w", pady=4)
        name_var = tk.StringVar(value=Path(path).stem)
        ttk.Entry(frm, textvariable=name_var, width=30).grid(row=1, column=1, pady=4, sticky="we")

        ttk.Label(frm, text="설명:").grid(row=2, column=0, sticky="w", pady=4)
        desc_var = tk.StringVar()
        ttk.Entry(frm, textvariable=desc_var, width=30).grid(row=2, column=1, pady=4, sticky="we")

        ttk.Label(frm, text="작성자:").grid(row=3, column=0, sticky="w", pady=4)
        author_var = tk.StringVar()
        ttk.Entry(frm, textvariable=author_var, width=30).grid(row=3, column=1, pady=4, sticky="we")

        ttk.Label(frm, text=f"형식: {ttype.upper()}",
                  foreground="#666").grid(row=4, column=0, columnspan=2, sticky="w", pady=8)

        frm.columnconfigure(1, weight=1)

        def _ok():
            try:
                self.tpl.register_template(
                    templates_dir=self.config.templates_dir,
                    src_file=path,
                    template_id=id_var.get().strip(),
                    template_type=ttype,
                    name=name_var.get().strip(),
                    description=desc_var.get().strip(),
                    author=author_var.get().strip(),
                )
                dlg.destroy()
                self.refresh()
                messagebox.showinfo("등록 완료", "템플릿이 등록되었습니다.")
            except Exception as e:
                messagebox.showerror("실패", str(e))

        btn_row = ttk.Frame(frm)
        btn_row.grid(row=5, column=0, columnspan=2, sticky="e", pady=8)
        ttk.Button(btn_row, text="등록", command=_ok).pack(side="right", padx=4)
        ttk.Button(btn_row, text="취소", command=dlg.destroy).pack(side="right", padx=4)

    def _delete(self):
        sel = self.tv.selection()
        if not sel:
            return
        key = sel[0]
        tid, ttype = key.split("::", 1)
        if tid in ("standard", "minimal", "detailed"):
            if not messagebox.askyesno("기본 템플릿",
                                        f"'{tid}'는 기본 템플릿입니다. 정말 삭제할까요?\n"
                                        f"(다음 실행 시 자동 재생성됩니다)"):
                return
        if messagebox.askyesno("삭제 확인", f"'{tid}' ({ttype})를 삭제합니다. 계속할까요?"):
            self.tpl.delete_template(self.config.templates_dir, tid, ttype)
            self.refresh()

    def _open_folder(self):
        import os
        import subprocess
        path = self.config.templates_dir
        try:
            if os.name == "nt":
                os.startfile(str(path))
            elif os.uname().sysname == "Darwin":
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
        except Exception as e:
            messagebox.showerror("폴더 열기 실패", str(e))


# ══ 설정 탭 ═════════════════════════════════════════════════════════

class SettingsTab:
    def __init__(self, notebook, config, recipe_manager, on_embedding_change=None):
        self.config = config
        self.rm = recipe_manager

        frame = ttk.Frame(notebook, padding=14)
        notebook.add(frame, text="⚙️ 설정")
        self.frame = frame

        # Paths
        path_frame = ttk.LabelFrame(frame, text="📁 경로", padding=10)
        path_frame.pack(fill="x", pady=(0, 10))

        self.path_vars = {}
        paths = [
            ("eds_v18_engine", "EDS 엔진", False),
            ("recipes_dir", "레시피 저장", True),
            ("vector_db_dir", "벡터 DB", True),
            ("templates_dir", "템플릿", True),
            ("reports_output_dir", "리포트 출력", True),
        ]
        for i, (key, label, is_dir) in enumerate(paths):
            ttk.Label(path_frame, text=label + ":").grid(row=i, column=0, sticky="w", pady=3)
            var = tk.StringVar(value=self.config._data["paths"].get(key, ""))
            self.path_vars[key] = var
            ttk.Entry(path_frame, textvariable=var, width=60).grid(
                row=i, column=1, sticky="we", padx=6, pady=3)
            ttk.Button(path_frame, text="...", width=4,
                       command=lambda v=var, d=is_dir: self._browse(v, d)
                       ).grid(row=i, column=2, pady=3)
        path_frame.columnconfigure(1, weight=1)

        # LLM
        llm_frame = ttk.LabelFrame(frame, text="🤖 LLM (Ollama)", padding=10)
        llm_frame.pack(fill="x", pady=(0, 10))

        ttk.Label(llm_frame, text="URL:").grid(row=0, column=0, sticky="w", pady=3)
        self.ollama_url_var = tk.StringVar(value=self.config.ollama_url)
        ttk.Entry(llm_frame, textvariable=self.ollama_url_var, width=40).grid(
            row=0, column=1, sticky="we", padx=6, pady=3)

        ttk.Label(llm_frame, text="모델:").grid(row=1, column=0, sticky="w", pady=3)
        self.ollama_model_var = tk.StringVar(value=self.config.ollama_model)
        ttk.Entry(llm_frame, textvariable=self.ollama_model_var, width=40).grid(
            row=1, column=1, sticky="we", padx=6, pady=3)

        ttk.Button(llm_frame, text="🔌 연결 테스트",
                   command=self._test_llm).grid(row=0, column=2, rowspan=2,
                                                  padx=8, pady=3)
        llm_frame.columnconfigure(1, weight=1)

        # Embedding
        emb_frame = ttk.LabelFrame(frame, text="🧠 임베딩 모델", padding=10)
        emb_frame.pack(fill="x", pady=(0, 10))

        ttk.Label(emb_frame, text="모델:").grid(row=0, column=0, sticky="w", pady=3)
        self.emb_model_var = tk.StringVar(value=self.config.embedding_model)

        from eds_agent_studio_v2.core.embedding_service import EmbeddingService
        suggestions = EmbeddingService.suggest_models()
        model_names = [m["name"] for m in suggestions]

        self.emb_combo = ttk.Combobox(emb_frame, textvariable=self.emb_model_var,
                                        values=model_names, width=50)
        self.emb_combo.grid(row=0, column=1, sticky="we", padx=6, pady=3)

        # 추천 모델 정보
        info_text = "\n".join([
            f"• {m['name']} ({m['size']}, dim={m['dim']}) — {m['description']}"
            for m in suggestions
        ])
        ttk.Label(emb_frame, text=info_text, foreground="#666",
                  font=("", 9)).grid(row=1, column=0, columnspan=3,
                                       sticky="w", pady=(4, 0))

        ttk.Button(emb_frame, text="🔄 벡터 재계산",
                   command=self._rebuild_vectors).grid(row=2, column=0,
                                                         pady=(8, 0), sticky="w")

        self.rebuild_status = ttk.Label(emb_frame, text="", foreground="#2c5f8d")
        self.rebuild_status.grid(row=2, column=1, columnspan=2, pady=(8, 0), sticky="w")

        emb_frame.columnconfigure(1, weight=1)

        # Save
        btn_row = ttk.Frame(frame)
        btn_row.pack(fill="x", pady=10)
        ttk.Button(btn_row, text="💾 설정 저장",
                   command=self._save_settings).pack(side="right", padx=4)
        ttk.Button(btn_row, text="↩ 되돌리기",
                   command=self._reload).pack(side="right")

    def _browse(self, var, is_dir):
        if is_dir:
            path = filedialog.askdirectory(initialdir=var.get() or ".")
        else:
            path = filedialog.askdirectory(initialdir=var.get() or ".")
        if path:
            var.set(path)

    def _save_settings(self):
        # Paths
        for key, var in self.path_vars.items():
            self.config._data["paths"][key] = var.get()
        # LLM
        self.config.ollama_url = self.ollama_url_var.get()
        self.config.ollama_model = self.ollama_model_var.get()
        # Embedding
        new_model = self.emb_model_var.get().strip()
        old_model = self.config.embedding_model
        self.config.embedding_model = new_model

        self.config.save()

        if new_model != old_model:
            if messagebox.askyesno(
                "벡터 재계산 필요",
                f"임베딩 모델이 변경되었습니다.\n"
                f"  이전: {old_model}\n"
                f"  변경: {new_model}\n\n"
                f"기존 레시피 벡터를 재계산해야 검색이 정확합니다.\n지금 재계산할까요?"
            ):
                self._rebuild_vectors()

        messagebox.showinfo("저장 완료",
                             "설정이 저장되었습니다.\n일부 변경은 재시작 후 적용됩니다.")

    def _reload(self):
        self.config.load()
        for key, var in self.path_vars.items():
            var.set(self.config._data["paths"].get(key, ""))
        self.ollama_url_var.set(self.config.ollama_url)
        self.ollama_model_var.set(self.config.ollama_model)
        self.emb_model_var.set(self.config.embedding_model)

    def _test_llm(self):
        try:
            from eds_agent_studio_v2.agent.llm import OllamaLLM
            llm = OllamaLLM(
                url=self.ollama_url_var.get(),
                model=self.ollama_model_var.get(),
            )
            ok = llm.is_available()
            if ok:
                models = llm.list_models()
                messagebox.showinfo(
                    "연결 성공",
                    f"✓ Ollama 서버 연결 성공\n\n사용 가능한 모델:\n" +
                    "\n".join(f"  • {m}" for m in models[:10])
                )
            else:
                messagebox.showerror("연결 실패", "Ollama 서버에 연결할 수 없습니다.")
        except Exception as e:
            messagebox.showerror("테스트 실패", str(e))

    def _rebuild_vectors(self):
        if not self.rm:
            messagebox.showwarning("레시피 매니저 없음",
                                   "RecipeManager가 초기화되지 않았습니다.")
            return
        if not messagebox.askyesno("벡터 재계산",
                                    "모든 레시피의 검색 벡터를 재계산합니다.\n"
                                    "레시피가 많으면 시간이 오래 걸릴 수 있습니다. 계속할까요?"):
            return

        self.rebuild_status.config(text="재계산 시작...")

        def _progress(i, total, name):
            self.frame.after(0, lambda: self.rebuild_status.config(
                text=f"{i}/{total}: {name[:40]}"
            ))

        def _run():
            try:
                # 새 모델로 embedding service 교체 필요하면
                from eds_agent_studio_v2.core.embedding_service import get_embedding_service
                emb = get_embedding_service(self.emb_model_var.get())
                self.rm.embedding = emb
                success, total = self.rm.rebuild_vectors(progress_callback=_progress)
                self.frame.after(0, lambda: (
                    self.rebuild_status.config(
                        text=f"✓ 완료: {success}/{total}"
                    ),
                    messagebox.showinfo("재계산 완료",
                                         f"{success}/{total} 레시피 벡터 재생성 완료")
                ))
            except Exception as e:
                import traceback
                tb = traceback.format_exc()
                self.frame.after(0, lambda: (
                    self.rebuild_status.config(text=f"실패: {e}", foreground="red"),
                    messagebox.showerror("재계산 실패", f"{e}\n\n{tb}")
                ))

        threading.Thread(target=_run, daemon=True).start()


# ══ 통계 탭 ═════════════════════════════════════════════════════════

class StatsTab:
    def __init__(self, notebook, recipe_manager):
        self.rm = recipe_manager

        frame = ttk.Frame(notebook, padding=14)
        notebook.add(frame, text="📊 통계")
        self.frame = frame

        ttk.Button(frame, text="🔄 통계 새로고침",
                   command=self.refresh).pack(pady=(0, 10), anchor="w")

        self.text = tk.Text(frame, wrap="word", font=("Consolas", 10), height=25)
        self.text.pack(fill="both", expand=True)

        self.refresh()

    def refresh(self):
        self.text.delete("1.0", "end")
        if not self.rm:
            self.text.insert("1.0", "레시피 매니저가 초기화되지 않았습니다.")
            return
        try:
            stats = self.rm.stats()
        except Exception as e:
            self.text.insert("1.0", f"통계 조회 실패: {e}")
            return

        lines = [
            "══════════════════════════════════════════",
            "    EDS Agent Studio V2 - Recipe Statistics",
            "══════════════════════════════════════════",
            "",
            f"총 레시피 수: {stats['total_recipes']}",
            f"인덱싱된 벡터: {stats['indexed_vectors']}",
            "",
            f"고유 원소 ({len(stats['unique_elements'])}): "
            f"{', '.join(stats['unique_elements']) or '(없음)'}",
            "",
            f"작성자 ({len(stats['unique_authors'])}): "
            f"{', '.join(stats['unique_authors']) or '(없음)'}",
            "",
            f"데이터셋 타입 ({len(stats['dataset_types'])}): "
            f"{', '.join(stats['dataset_types']) or '(없음)'}",
            "",
            f"생성 시각: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        ]
        self.text.insert("1.0", "\n".join(lines))


# ══ 헬퍼 ════════════════════════════════════════════════════════════

def _back_to_start(win, callback):
    if not callback:
        win.destroy()
        return
    win.destroy()
    callback()
