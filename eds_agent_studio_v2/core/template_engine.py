"""
EDS Agent Studio V2 - Template Engine
HTML + PPT 리포트 렌더링.
- HTML: Jinja2
- PPT: python-pptx + placeholder 텍스트 교체
"""

import base64
import io
import json
import os
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from PIL import Image


# ── 템플릿 메타 ────────────────────────────────────────────────────────

def _template_meta_path(template_dir: Path, template_id: str) -> Path:
    return template_dir / f"{template_id}.meta.json"


def list_templates(templates_dir: Path) -> List[Dict]:
    """등록된 모든 템플릿 목록."""
    result = []
    for ftype in ("html", "pptx"):
        sub = templates_dir / ftype
        if not sub.exists():
            continue
        for ext in (".html", ".pptx"):
            for p in sub.glob(f"*{ext}"):
                tid = p.stem
                meta_file = _template_meta_path(sub, tid)
                meta = {}
                if meta_file.exists():
                    try:
                        with open(meta_file, "r", encoding="utf-8") as f:
                            meta = json.load(f)
                    except Exception:
                        pass
                result.append({
                    "template_id": tid,
                    "type": ftype,
                    "path": str(p),
                    "name": meta.get("name", tid),
                    "description": meta.get("description", ""),
                    "author": meta.get("author", ""),
                })
    return result


def register_template(templates_dir: Path, src_file: str, template_id: str,
                       template_type: str, name: str,
                       description: str = "", author: str = "") -> Dict:
    """사용자가 HTML/PPT 파일을 템플릿으로 등록."""
    src = Path(src_file)
    if not src.exists():
        raise FileNotFoundError(src)
    sub = templates_dir / template_type
    sub.mkdir(parents=True, exist_ok=True)

    ext = src.suffix.lower()
    if template_type == "html" and ext not in (".html", ".htm"):
        raise ValueError("HTML 템플릿은 .html 파일이어야 합니다.")
    if template_type == "pptx" and ext != ".pptx":
        raise ValueError("PPT 템플릿은 .pptx 파일이어야 합니다.")

    dest = sub / f"{template_id}{ext}"
    shutil.copy2(src, dest)

    meta = {
        "name": name, "description": description, "author": author,
        "registered_at": datetime.now().isoformat(timespec="seconds"),
    }
    with open(_template_meta_path(sub, template_id), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)
    return {"template_id": template_id, "type": template_type, "path": str(dest), **meta}


def delete_template(templates_dir: Path, template_id: str, template_type: str) -> bool:
    sub = templates_dir / template_type
    deleted = False
    for ext in (".html", ".pptx"):
        p = sub / f"{template_id}{ext}"
        if p.exists():
            p.unlink()
            deleted = True
    meta = _template_meta_path(sub, template_id)
    if meta.exists():
        meta.unlink()
    return deleted


# ── 컨텍스트 빌더 ──────────────────────────────────────────────────────

def build_report_context(recipe: Dict, images: Dict[str, str] = None,
                          extra: Dict = None) -> Dict:
    """
    템플릿에 전달할 컨텍스트 구성.
    images: {"spectrum": path, "map_Fe_Ka": path, ...}
    """
    ctx = {
        "recipe": recipe,
        "recipe_id": recipe.get("recipe_id", ""),
        "name": recipe.get("name", ""),
        "description": recipe.get("description", ""),
        "author": recipe.get("author", ""),
        "created": recipe.get("created", ""),
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),

        "target_elements": recipe.get("analysis_setup", {}).get("target_elements", []),
        "background_elements": recipe.get("analysis_setup", {}).get("background_elements", []),
        "analysis_range": recipe.get("analysis_setup", {}).get("analysis_range", []),

        "source_file": recipe.get("source_data", {}).get("file_name", ""),
        "dataset_type": recipe.get("source_data", {}).get("dataset_type", ""),

        "steps": recipe.get("processing_steps", []),
        "images": images or {},
    }
    if extra:
        ctx.update(extra)
    return ctx


# ── HTML 렌더링 (Jinja2) ───────────────────────────────────────────────

def render_html(template_path: Path, context: Dict, output_path: Path) -> Path:
    """Jinja2로 HTML 렌더링. 이미지는 base64 임베드."""
    try:
        from jinja2 import Environment, FileSystemLoader, select_autoescape
    except ImportError:
        raise RuntimeError("jinja2가 필요합니다. pip install jinja2")

    template_path = Path(template_path)
    env = Environment(
        loader=FileSystemLoader(str(template_path.parent)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    template = env.get_template(template_path.name)

    # 이미지를 base64로 변환해서 context에 추가
    images_b64 = {}
    for key, img_path in (context.get("images") or {}).items():
        try:
            with open(img_path, "rb") as f:
                data = base64.b64encode(f.read()).decode("ascii")
            ext = Path(img_path).suffix.lstrip(".").lower() or "png"
            images_b64[key] = f"data:image/{ext};base64,{data}"
        except Exception:
            images_b64[key] = ""
    context["images_b64"] = images_b64

    rendered = template.render(**context)
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(rendered)
    return output_path


# ── PPTX 렌더링 ────────────────────────────────────────────────────────

def render_pptx(template_path: Path, context: Dict, output_path: Path) -> Path:
    """
    PPT 템플릿에서 placeholder 텍스트를 찾아 교체.
    - 텍스트: {{name}}, {{author}} 등 → context 값으로
    - 이미지: {{IMG:spectrum}} 형태의 도형 → 실제 이미지로 교체
    """
    try:
        from pptx import Presentation
        from pptx.util import Inches, Pt
    except ImportError:
        raise RuntimeError("python-pptx가 필요합니다. pip install python-pptx")

    prs = Presentation(str(template_path))
    images = context.get("images", {})

    # 텍스트 치환용 값들 (중첩 제거)
    flat_values = {}
    for k, v in context.items():
        if isinstance(v, (str, int, float)):
            flat_values[k] = str(v)
        elif isinstance(v, list):
            flat_values[k] = ", ".join(str(x) for x in v)

    for slide in prs.slides:
        shapes_to_remove = []
        shapes_to_add = []

        for shape in slide.shapes:
            if not shape.has_text_frame:
                continue

            tf = shape.text_frame
            full_text = tf.text

            # 이미지 플레이스홀더 감지: {{IMG:key}}
            if "{{IMG:" in full_text:
                # 키 추출
                import re
                m = re.search(r"\{\{IMG:([^\}]+)\}\}", full_text)
                if m:
                    img_key = m.group(1).strip()
                    img_path = images.get(img_key)
                    if img_path and Path(img_path).exists():
                        # 도형 위치/크기 기록 후 삭제, 이미지 추가
                        shapes_to_remove.append(shape)
                        shapes_to_add.append({
                            "path": img_path,
                            "left": shape.left,
                            "top": shape.top,
                            "width": shape.width,
                            "height": shape.height,
                        })
                    continue

            # 텍스트 치환
            for para in tf.paragraphs:
                for run in para.runs:
                    text = run.text
                    for k, v in flat_values.items():
                        placeholder = "{{" + k + "}}"
                        if placeholder in text:
                            text = text.replace(placeholder, v)
                    run.text = text

        # 이미지 플레이스홀더 처리
        for shape in shapes_to_remove:
            sp = shape._element
            sp.getparent().remove(sp)
        for info in shapes_to_add:
            try:
                slide.shapes.add_picture(
                    info["path"],
                    info["left"], info["top"],
                    width=info["width"], height=info["height"],
                )
            except Exception as e:
                print(f"[render_pptx] 이미지 삽입 실패: {e}")

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(output_path))
    return output_path


# ── 디스패처 ──────────────────────────────────────────────────────────

def render_report(template_info: Dict, recipe: Dict,
                   images: Dict[str, str], output_path: Path) -> Path:
    """템플릿 타입에 따라 적절히 렌더링."""
    context = build_report_context(recipe, images=images)
    ttype = template_info.get("type", "html")
    tpath = Path(template_info["path"])

    if ttype == "html":
        return render_html(tpath, context, output_path)
    elif ttype == "pptx":
        return render_pptx(tpath, context, output_path)
    else:
        raise ValueError(f"알 수 없는 템플릿 타입: {ttype}")
