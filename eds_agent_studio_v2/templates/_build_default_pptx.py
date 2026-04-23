"""
EDS Agent Studio V2 - 기본 PPTX 템플릿 생성 스크립트
첫 실행 시 자동으로 실행되어 templates/pptx/ 에 기본 PPT 템플릿 생성.
"""

import os
from pathlib import Path


def create_default_pptx_templates(templates_dir: Path):
    """기본 PPTX 템플릿 2개 생성."""
    try:
        from pptx import Presentation
        from pptx.util import Inches, Pt, Emu
        from pptx.enum.shapes import MSO_SHAPE
        from pptx.dml.color import RGBColor
    except ImportError:
        print("[pptx] python-pptx가 없어 PPT 템플릿 생성을 건너뜁니다.")
        return

    pptx_dir = Path(templates_dir) / "pptx"
    pptx_dir.mkdir(parents=True, exist_ok=True)

    # ── 템플릿 1: 표준 PPT ─────────────────────────────────────────
    std_path = pptx_dir / "standard.pptx"
    if not std_path.exists():
        prs = Presentation()
        prs.slide_width = Inches(13.33)
        prs.slide_height = Inches(7.5)

        # Slide 1: 타이틀
        slide = prs.slides.add_slide(prs.slide_layouts[6])  # blank
        _add_text(slide, "EDS Analysis Report", Inches(1), Inches(1.5),
                  Inches(11.3), Inches(1), size=44, bold=True, color=(26, 62, 92))
        _add_text(slide, "{{name}}", Inches(1), Inches(2.8),
                  Inches(11.3), Inches(0.8), size=28, color=(74, 144, 217))
        _add_text(slide, "Author: {{author}}", Inches(1), Inches(4.5),
                  Inches(11.3), Inches(0.5), size=18)
        _add_text(slide, "Created: {{created}}", Inches(1), Inches(5.1),
                  Inches(11.3), Inches(0.5), size=18)
        _add_text(slide, "Target Elements: {{target_elements}}", Inches(1), Inches(5.7),
                  Inches(11.3), Inches(0.5), size=18)
        _add_text(slide, "Source: {{source_file}}", Inches(1), Inches(6.3),
                  Inches(11.3), Inches(0.5), size=16, color=(100, 100, 100))

        # Slide 2: 스펙트럼
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        _add_text(slide, "Spectrum", Inches(0.5), Inches(0.3),
                  Inches(12), Inches(0.7), size=28, bold=True, color=(26, 62, 92))
        # 이미지 placeholder (직사각형 도형에 텍스트)
        _add_image_placeholder(slide, "{{IMG:spectrum}}",
                                Inches(1), Inches(1.2), Inches(11.3), Inches(5.8))

        # Slide 3: 원소 맵 (4개 grid)
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        _add_text(slide, "Element Maps", Inches(0.5), Inches(0.3),
                  Inches(12), Inches(0.7), size=28, bold=True, color=(26, 62, 92))
        grid_positions = [
            (Inches(0.5), Inches(1.2), Inches(6.2), Inches(3.0)),
            (Inches(6.9), Inches(1.2), Inches(6.2), Inches(3.0)),
            (Inches(0.5), Inches(4.3), Inches(6.2), Inches(3.0)),
            (Inches(6.9), Inches(4.3), Inches(6.2), Inches(3.0)),
        ]
        placeholder_keys = ["map_1", "map_2", "map_3", "map_4"]
        for (l, t, w, h), key in zip(grid_positions, placeholder_keys):
            _add_image_placeholder(slide, "{{IMG:" + key + "}}", l, t, w, h)

        # Slide 4: 정량맵 (동일 레이아웃)
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        _add_text(slide, "Quantification Maps", Inches(0.5), Inches(0.3),
                  Inches(12), Inches(0.7), size=28, bold=True, color=(26, 62, 92))
        quant_keys = ["quant_1", "quant_2", "quant_3", "quant_4"]
        for (l, t, w, h), key in zip(grid_positions, quant_keys):
            _add_image_placeholder(slide, "{{IMG:" + key + "}}", l, t, w, h)

        # Slide 5: Line Profile
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        _add_text(slide, "Line Profile", Inches(0.5), Inches(0.3),
                  Inches(12), Inches(0.7), size=28, bold=True, color=(26, 62, 92))
        _add_image_placeholder(slide, "{{IMG:profile}}",
                                Inches(1), Inches(1.2), Inches(11.3), Inches(5.8))

        prs.save(str(std_path))
        _save_meta(pptx_dir / "standard.meta.json",
                   "PPT 표준 리포트",
                   "타이틀, 스펙트럼, 원소맵 4개, 정량맵 4개, 프로파일 슬라이드 포함")

    # ── 템플릿 2: 간단 PPT ─────────────────────────────────────────
    mini_path = pptx_dir / "minimal.pptx"
    if not mini_path.exists():
        prs = Presentation()
        prs.slide_width = Inches(13.33)
        prs.slide_height = Inches(7.5)

        # Slide 1: 타이틀 + 요약
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        _add_text(slide, "{{name}}", Inches(0.5), Inches(0.5),
                  Inches(12.3), Inches(0.8), size=36, bold=True, color=(26, 62, 92))
        _add_text(slide, "Author: {{author}}  |  {{created}}",
                  Inches(0.5), Inches(1.5), Inches(12.3), Inches(0.4),
                  size=14, color=(100, 100, 100))
        _add_text(slide, "Elements: {{target_elements}}",
                  Inches(0.5), Inches(2.0), Inches(12.3), Inches(0.4), size=16)
        _add_image_placeholder(slide, "{{IMG:spectrum}}",
                                Inches(0.5), Inches(2.8), Inches(12.3), Inches(4.3))

        # Slide 2: 맵 모음
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        _add_text(slide, "Element Maps", Inches(0.5), Inches(0.3),
                  Inches(12), Inches(0.7), size=28, bold=True, color=(26, 62, 92))
        grid_positions = [
            (Inches(0.5), Inches(1.2), Inches(6.2), Inches(3.0)),
            (Inches(6.9), Inches(1.2), Inches(6.2), Inches(3.0)),
            (Inches(0.5), Inches(4.3), Inches(6.2), Inches(3.0)),
            (Inches(6.9), Inches(4.3), Inches(6.2), Inches(3.0)),
        ]
        for (l, t, w, h), key in zip(grid_positions, ["map_1", "map_2", "map_3", "map_4"]):
            _add_image_placeholder(slide, "{{IMG:" + key + "}}", l, t, w, h)

        prs.save(str(mini_path))
        _save_meta(pptx_dir / "minimal.meta.json",
                   "PPT 간단 리포트",
                   "2 슬라이드: 타이틀+스펙트럼, 원소맵 4개")


def _add_text(slide, text, left, top, width, height,
              size=18, bold=False, color=(0, 0, 0)):
    from pptx.util import Pt
    from pptx.dml.color import RGBColor
    box = slide.shapes.add_textbox(left, top, width, height)
    tf = box.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    run = p.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = RGBColor(*color)
    return box


def _add_image_placeholder(slide, placeholder_text, left, top, width, height):
    """이미지 플레이스홀더용 텍스트박스. 렌더링 시 실제 이미지로 교체됨."""
    from pptx.util import Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE

    # 사각형 도형 추가 (테두리 있음)
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, left, top, width, height)
    shape.fill.solid()
    shape.fill.fore_color.rgb = RGBColor(245, 247, 250)
    shape.line.color.rgb = RGBColor(200, 200, 200)

    # 플레이스홀더 텍스트
    tf = shape.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.alignment = 2  # center
    run = p.add_run()
    run.text = placeholder_text
    run.font.size = Pt(14)
    run.font.color.rgb = RGBColor(150, 150, 150)
    return shape


def _save_meta(path: Path, name: str, description: str):
    import json
    from datetime import datetime
    meta = {
        "name": name,
        "description": description,
        "author": "system",
        "registered_at": datetime.now().isoformat(timespec="seconds"),
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    import sys
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent
    create_default_pptx_templates(target)
    print(f"✅ PPTX 템플릿 생성 완료: {target / 'pptx'}")
