"""Exact A3 Title Block specification (420 x 297 mm) based on KHUNG TÊN MẪU.dxf.

Coordinate system:
- Origin (0, 0) at bottom-left of A3 landscape sheet
- Top-right (420.0, 297.0) mm
- Shifted from KHUNG TÊN MẪU.dxf by dx = +420.0, dy = +297.0
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

from core.models import CulvertProject

# Paper & Border constants (mm)
A3_WIDTH_MM: float = 420.0
A3_HEIGHT_MM: float = 297.0
TEMPLATE_SHIFT_DX: float = 420.0
TEMPLATE_SHIFT_DY: float = 297.0

BORDER_X0: float = 25.0
BORDER_Y0: float = 10.0
BORDER_X1: float = 410.0
BORDER_Y1: float = 287.0

TB_TOP_Y: float = 34.0
TB_BOT_Y: float = 10.0
TB_HEIGHT_MM: float = 24.0
TB_WIDTH_MM: float = 385.0

# Exact 11 column X boundaries (mm) from KHUNG TÊN MẪU.dxf
COL_X: dict[int, tuple[float, float]] = {
    1: (25.000, 81.344),    # Chủ đầu tư (w = 56.344)
    2: (81.344, 147.879),   # Đơn vị tư vấn & Logo (w = 66.535)
    3: (147.879, 180.375),  # Giám đốc / Lãnh đạo (w = 32.496)
    4: (180.375, 195.375),  # Quản lý kỹ thuật (w = 15.000)
    5: (195.375, 210.375),  # Chủ nhiệm dự án (w = 15.000)
    6: (210.375, 225.375),  # Phòng KSTK (w = 15.000)
    7: (225.375, 239.870),  # Chủ trì TK thoát nước (w = 14.495)
    8: (239.870, 255.057),  # Kiểm tra (w = 15.187)
    9: (255.057, 270.375),  # Thiết kế (w = 15.318)
    10: (270.375, 354.603), # Thông tin dự án (w = 84.228)
    11: (354.603, 410.000), # Tên bản vẽ & 4 ô phát hành (w = 55.397)
}

# Horizontal dividers inside titleblock (mm)
SIGN_HEADER_Y: float = 27.516  # Columns 4..9 header/signature divider
SIGN_NAME_Y: float = 13.945    # Columns 4..9 signature/name divider
COL11_SPLIT_Y: float = 16.114  # Column 11 drawing-name / 4-cell divider

# Column 11 bottom 4 cells (Y = 10.000 .. 16.114)
COL11_CELLS: dict[int, tuple[float, float]] = {
    1: (354.603, 369.437),  # Tỷ lệ (w = 14.834)
    2: (369.437, 383.809),  # Tháng/Năm (w = 14.372)
    3: (383.809, 396.069),  # Số bản vẽ (w = 12.260)
    4: (396.069, 410.000),  # Lần xuất bản (w = 13.931)
}

# Exact Logo bounding box in Column 2 (mm), matching KHUNG TÊN MẪU.dxf logo area
LOGO_BOX_MM: tuple[float, float, float, float] = (82.2, 21.0, 99.8, 33.2)

# Canonical grid lines for fallback / PDF / preview rendering
# Heavy border lines (lineweight ~0.65-0.70 mm, ACI 1)
HEAVY_BORDER_RECTS: list[tuple[float, float, float, float]] = [
    (BORDER_X0, BORDER_Y0, BORDER_X1, BORDER_Y1),
]
HEAVY_BORDER_LINES: list[tuple[float, float, float, float]] = [
    (BORDER_X0, TB_TOP_Y, BORDER_X1, TB_TOP_Y),
]

# Thin titleblock divider lines (lineweight ~0.15-0.18 mm, ACI 3)
GRID_LINES: list[tuple[float, float, float, float]] = [
    # Main vertical dividers between columns 1..11
    (81.344, TB_BOT_Y, 81.344, TB_TOP_Y),
    (147.879, TB_BOT_Y, 147.879, TB_TOP_Y),
    (180.375, TB_BOT_Y, 180.375, TB_TOP_Y),
    (195.375, TB_BOT_Y, 195.375, TB_TOP_Y),
    (210.375, TB_BOT_Y, 210.375, TB_TOP_Y),
    (225.375, TB_BOT_Y, 225.375, TB_TOP_Y),
    (239.870, TB_BOT_Y, 239.870, TB_TOP_Y),
    (255.057, TB_BOT_Y, 255.057, TB_TOP_Y),
    (270.375, TB_BOT_Y, 270.375, TB_TOP_Y),
    (354.603, TB_BOT_Y, 354.603, TB_TOP_Y),
    # Horizontal dividers for signature columns 4..9
    (180.375, SIGN_HEADER_Y, 270.375, SIGN_HEADER_Y),
    (180.375, SIGN_NAME_Y, 270.375, SIGN_NAME_Y),
    # Column 11 horizontal split & 4 sub-cells
    (354.603, COL11_SPLIT_Y, 410.000, COL11_SPLIT_Y),
    (369.437, TB_BOT_Y, 369.437, COL11_SPLIT_Y),
    (383.809, TB_BOT_Y, 383.809, COL11_SPLIT_Y),
    (396.069, TB_BOT_Y, 396.069, COL11_SPLIT_Y),
]

DEFAULT_TEMPLATE_PATHS = [
    Path("templates") / "KHUNG TÊN MẪU.dxf",
    Path("KHUNG TÊN MẪU.dxf"),
]


def _norm_name(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


def resolve_template_path(explicit_path: str | Path | None = None) -> Path | None:
    """Tìm tệp khung tên mẫu KHUNG TÊN MẪU.dxf (an toàn cả Windows & Linux NFC/NFD)."""
    if explicit_path:
        p = Path(explicit_path)
        if p.exists():
            return p
    root = Path(__file__).resolve().parent.parent
    for rel in DEFAULT_TEMPLATE_PATHS:
        cand = root / rel
        if cand.exists():
            return cand
        if rel.exists():
            return rel

    # Linux case-insensitive / Unicode NFC-NFD fallback scan inside templates/ & root
    target_norm = _norm_name("KHUNG TÊN MẪU.dxf")
    for folder in (root / "templates", root):
        if folder.is_dir():
            for child in folder.iterdir():
                if child.is_file() and _norm_name(child.name) == target_norm:
                    return child
    return None


def find_arial_fonts() -> tuple[Path | None, Path | None]:
    """Tìm font Unicode tiếng Việt (ưu tiên font mã nguồn mở trong assets/fonts/ cho Linux Cloud)."""
    root = Path(__file__).resolve().parent.parent
    fonts_dir = root / "assets" / "fonts"

    regular_candidates = [
        # 1. Priority: bundled open-source Unicode fonts in assets/fonts/ (cross-platform Windows & Linux)
        fonts_dir / "Arimo-Regular.ttf",
        fonts_dir / "LiberationSans-Regular.ttf",
        fonts_dir / "DejaVuSans.ttf",
        fonts_dir / "arial.ttf",
        fonts_dir / "Arial.ttf",
        # 2. System fallbacks (Linux & Windows)
        Path("/usr/share/fonts/truetype/arimo/Arimo-Regular.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
        Path("/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("C:/Windows/Fonts/ARIAL.TTF"),
    ]
    bold_candidates = [
        # 1. Priority: bundled open-source Unicode bold fonts in assets/fonts/
        fonts_dir / "Arimo-Bold.ttf",
        fonts_dir / "LiberationSans-Bold.ttf",
        fonts_dir / "DejaVuSans-Bold.ttf",
        fonts_dir / "arialbd.ttf",
        fonts_dir / "Arialbd.ttf",
        # 2. System fallbacks (Linux & Windows)
        Path("/usr/share/fonts/truetype/arimo/Arimo-Bold.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
        Path("/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        Path("C:/Windows/Fonts/arialbd.ttf"),
        Path("C:/Windows/Fonts/ARIALBD.TTF"),
    ]
    reg = next((p for p in regular_candidates if p.exists()), None)
    bold = next((p for p in bold_candidates if p.exists()), None)
    return reg, bold


@dataclass
class LogoHatchShape:
    """Một đối tượng HATCH trong Logo TDIC đã quy đổi về mm (0..420, 0..297)."""

    color_aci: int
    paths: list[list[tuple[float, float]]]  # list of closed polygons (outer + holes)


@lru_cache(maxsize=2)
def extract_logo_shapes(template_path_str: str | None = None) -> list[LogoHatchShape]:
    """Trích xuất chính xác 5 hình HATCH của Logo TDIC từ KHUNG TÊN MẪU.dxf."""
    p = resolve_template_path(template_path_str)
    if p is None:
        return []
    try:
        import ezdxf
        from ezdxf.path import from_hatch

        doc = ezdxf.readfile(str(p))
        msp = doc.modelspace()
        shapes: list[LogoHatchShape] = []
        for ent in msp:
            if ent.dxftype() != "HATCH":
                continue
            aci = int(ent.dxf.color) if ent.dxf.hasattr("color") else 3
            poly_list: list[list[tuple[float, float]]] = []
            for path in from_hatch(ent):
                pts = [
                    (float(v.x) + TEMPLATE_SHIFT_DX, float(v.y) + TEMPLATE_SHIFT_DY)
                    for v in path.flattening(0.04)
                ]
                if len(pts) >= 3:
                    poly_list.append(pts)
            if poly_list:
                shapes.append(LogoHatchShape(color_aci=aci, paths=poly_list))
        return shapes
    except Exception:
        return []


# ---------------------------------------------------------------------------
# True Arial text measurement & auto-fit engine (shared by DXF, PDF & Preview)
# ---------------------------------------------------------------------------
_RL_FONT_REGISTERED = False


def _ensure_rl_font() -> tuple[str, str]:
    """Register Arial Unicode fonts with ReportLab for exact glyph width measurement."""
    global _RL_FONT_REGISTERED
    reg_name, bold_name = "Helvetica", "Helvetica-Bold"
    reg_path, bold_path = find_arial_fonts()
    try:
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont

        if not _RL_FONT_REGISTERED:
            if reg_path is not None:
                pdfmetrics.registerFont(TTFont("ArialUni", str(reg_path)))
            if bold_path is not None:
                pdfmetrics.registerFont(TTFont("ArialUniBold", str(bold_path)))
            _RL_FONT_REGISTERED = True

        registered = pdfmetrics.getRegisteredFontNames()
        if "ArialUni" in registered:
            reg_name = "ArialUni"
        if "ArialUniBold" in registered:
            bold_name = "ArialUniBold"
        elif reg_name == "ArialUni":
            bold_name = "ArialUni"
    except Exception:
        pass
    return reg_name, bold_name


def measure_text_width_mm(text: str, height_mm: float, bold: bool = False) -> float:
    """Đo bề rộng thực tế (mm) của chuỗi Unicode Arial ở chiều cao chữ height_mm.

    Lưu ý: trong AutoCAD/CAD, `height_mm` là chiều cao chữ hoa (cap-height ≈ 0.716 * em),
    nên em-size tương ứng là `height_mm / 0.716`.
    """
    if not text:
        return 0.0
    reg_name, bold_name = _ensure_rl_font()
    font_name = bold_name if bold else reg_name
    # Cap-height of Arial is ~0.716 of font em-size
    em_mm = height_mm / 0.716
    try:
        from reportlab.pdfbase import pdfmetrics

        # stringWidth returns width in font-size units (mm here since we pass em_mm)
        return float(pdfmetrics.stringWidth(text, font_name, em_mm))
    except Exception:
        # Conservative fallback ratio for Arial Vietnamese characters
        factor = 0.80 if bold else 0.74
        return len(text) * height_mm * factor


def _wrap_words_to_lines(
    text: str,
    max_width_mm: float,
    height_mm: float,
    bold: bool,
    min_scale: float,
    max_lines: int,
) -> list[str]:
    """Tự động ngắt dòng theo từ sao cho số dòng <= max_lines và gọn nhất."""
    # Respect explicit newlines first
    raw_paras = [p.strip() for p in text.splitlines() if p.strip()]
    if not raw_paras:
        return []
    if max_lines <= 1:
        return [" ".join(raw_paras)]

    # Allowable unscaled width at min_scale
    eff_limit = max_width_mm / max(min_scale, 0.5)
    lines: list[str] = []
    for para in raw_paras:
        words = para.split()
        if not words:
            continue
        cur = words[0]
        for w in words[1:]:
            cand = f"{cur} {w}"
            if measure_text_width_mm(cand, height_mm, bold) <= eff_limit:
                cur = cand
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)

    # If exceeded max_lines, greedily rebalance by character budget into max_lines
    if len(lines) > max_lines:
        flat_words = " ".join(raw_paras).split()
        total_len = sum(len(w) for w in flat_words) + max(0, len(flat_words) - 1)
        target = total_len / max_lines
        balanced: list[str] = []
        cur_words: list[str] = []
        cur_len = 0
        for idx, w in enumerate(flat_words):
            remaining_lines = max_lines - len(balanced)
            if (
                cur_words
                and remaining_lines > 1
                and cur_len + 1 + len(w) > target * 1.08
            ):
                balanced.append(" ".join(cur_words))
                cur_words = [w]
                cur_len = len(w)
            else:
                cur_words.append(w)
                cur_len += len(w) + (1 if len(cur_words) > 1 else 0)
        if cur_words:
            balanced.append(" ".join(cur_words))
        lines = balanced[:max_lines]
    return lines


@dataclass
class TitleBlockTextItem:
    """Một dòng văn bản đã căn tọa độ & co bề ngang chuẩn trên Khung tên A3 (mm)."""

    text: str
    x_mm: float
    y_mm: float  # vertical center (when valign='middle') or baseline (valign='bottom')
    height_mm: float
    width_factor: float = 1.0
    align: Literal["left", "center", "right"] = "center"
    valign: Literal["middle", "bottom", "top"] = "middle"
    bold: bool = False
    underline: bool = False
    color_aci: int = 3  # 3 = green (text frame), 1 = red (project title / logo)
    rotation_deg: float = 0.0
    box_width_mm: float = 0.0


def fit_text_in_box(
    text: str,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    desired_height: float,
    *,
    max_lines: int = 1,
    min_scale: float = 0.65,
    min_height: float = 0.85,
    pad_x: float = 0.7,
    pad_y: float = 0.4,
    line_spacing: float = 1.35,
    align: Literal["left", "center", "right"] = "center",
    bold: bool = False,
    underline: bool = False,
    color_aci: int = 3,
) -> list[TitleBlockTextItem]:
    """Đặt văn bản vào hộp (x0,y0)-(x1,y1) với cơ chế tự xuống dòng + co ngang + giảm cỡ chữ.

    Đảm bảo tuyệt đối không tràn đường kẻ ô trên cả AutoCAD DXF và PDF.
    """
    cleaned = (text or "").strip()
    if not cleaned:
        return []

    avail_w = max(1.0, (x1 - x0) - 2.0 * pad_x)
    avail_h = max(1.0, (y1 - y0) - 2.0 * pad_y)

    h = desired_height
    best_lines: list[str] = []
    best_wf = 1.0

    # Iteratively refine height & wrapping until text fits horizontally & vertically
    for _ in range(18):
        lines = _wrap_words_to_lines(
            cleaned, avail_w, h, bold, min_scale=min_scale, max_lines=max_lines
        )
        if not lines:
            return []
        max_w = max(measure_text_width_mm(ln, h, bold) for ln in lines)
        needed_h = h if len(lines) == 1 else (len(lines) - 1) * (h * line_spacing) + h

        wf = min(1.0, avail_w / max(max_w, 1e-6))
        if wf >= min_scale and needed_h <= avail_h:
            best_lines = lines
            best_wf = wf
            break

        # Reduce height proportionally
        scale_w = (avail_w / max(max_w * min_scale, 1e-6)) if wf < min_scale else 1.0
        scale_h = (avail_h / max(needed_h, 1e-6)) if needed_h > avail_h else 1.0
        factor = min(scale_w, scale_h, 0.92)
        next_h = max(min_height, h * factor)
        best_lines = lines
        best_wf = max(0.50, min(1.0, avail_w / max(max_w, 1e-6)))
        if abs(next_h - h) < 1e-3:
            # Final strict width clamp at min_height
            max_w_final = max(measure_text_width_mm(ln, next_h, bold) for ln in lines)
            best_wf = min(1.0, avail_w / max(max_w_final, 1e-6))
            h = next_h
            break
        h = next_h

    # Distribute lines vertically centered in [y0+pad_y, y1-pad_y]
    n = len(best_lines)
    pitch = h * line_spacing
    total_block_h = h + (n - 1) * pitch
    y_center_box = 0.5 * (y0 + y1)
    y_top_line_center = y_center_box + 0.5 * (total_block_h - h)

    if align == "left":
        x_pos = x0 + pad_x
    elif align == "right":
        x_pos = x1 - pad_x
    else:
        x_pos = 0.5 * (x0 + x1)

    items: list[TitleBlockTextItem] = []
    for idx, ln in enumerate(best_lines):
        # Compute individual line width factor so shorter lines aren't over-squeezed
        ln_w = measure_text_width_mm(ln, h, bold)
        ln_wf = min(1.0, avail_w / max(ln_w, 1e-6))
        # Use uniform factor if close, otherwise per-line clamped
        wf_use = min(best_wf if n == 1 else ln_wf, 1.0)
        items.append(
            TitleBlockTextItem(
                text=ln,
                x_mm=x_pos,
                y_mm=y_top_line_center - idx * pitch,
                height_mm=h,
                width_factor=wf_use,
                align=align,
                valign="middle",
                bold=bold,
                underline=underline,
                color_aci=color_aci,
                box_width_mm=avail_w,
            )
        )
    return items


def build_titleblock_texts(project: CulvertProject) -> list[TitleBlockTextItem]:
    """Sinh toàn bộ danh sách chữ Unicode chuẩn cho 11 cột + 4 ô phát hành của Khung tên A3."""
    tb = project.titleblock
    items: list[TitleBlockTextItem] = []

    # 1. Cột 1: Chủ đầu tư (25.000 -> 81.344, Y = 10..34)
    x0, x1 = COL_X[1]
    items.extend(
        fit_text_in_box(
            tb.chu_dau_tu_1, x0, 26.5, x1, 33.4, desired_height=2.3,
            max_lines=2, min_scale=0.68, pad_x=1.2, bold=True, color_aci=3,
        )
    )
    items.extend(
        fit_text_in_box(
            tb.chu_dau_tu_2, x0, 10.8, x1, 26.5, desired_height=2.1,
            max_lines=4, min_scale=0.68, pad_x=1.2, bold=True, color_aci=3,
        )
    )

    # 2. Cột 2: Đơn vị tư vấn & Logo (81.344 -> 147.879)
    # Logo sits at LOGO_BOX_MM (X=82.2..99.8, Y=21.0..33.2) -> Company name right of logo (100.4..147.4)
    x0, x1 = COL_X[2]
    # Only emit default red 'tdic' label when no custom company logo is provided
    if not tb.has_custom_logo:
        items.append(
            TitleBlockTextItem(
                text="tdic",
                x_mm=85.79,
                y_mm=29.25,
                height_mm=2.05,
                width_factor=1.18,
                align="left",
                valign="middle",
                bold=True,
                color_aci=1,
            )
        )
    if tb.tu_van_en.strip():
        items.extend(
            fit_text_in_box(
                tb.company_name, 100.4, 28.2, x1, 33.5, desired_height=1.75,
                max_lines=2, min_scale=0.65, pad_x=0.7, bold=True, color_aci=3,
            )
        )
        items.extend(
            fit_text_in_box(
                tb.tu_van_en, 100.4, 21.4, x1, 28.2, desired_height=1.50,
                max_lines=3, min_scale=0.65, pad_x=0.7, bold=False, color_aci=3,
            )
        )
    else:
        items.extend(
            fit_text_in_box(
                tb.company_name, 100.4, 21.6, x1, 33.4, desired_height=2.10,
                max_lines=3, min_scale=0.65, pad_x=0.8, bold=True, color_aci=3,
            )
        )
    # Address lines below logo across full col 2 width (82.8 .. 147.4, Y = 10.5 .. 20.6)
    addr_lines = [ln.strip() for ln in tb.tu_van_diachi.splitlines() if ln.strip()]
    if addr_lines:
        n_addr = min(len(addr_lines), 4)
        band_h = (20.4 - 10.6) / max(n_addr, 1)
        for idx, ln in enumerate(addr_lines[:4]):
            by1 = 20.4 - idx * band_h
            by0 = by1 - band_h
            items.extend(
                fit_text_in_box(
                    ln, x0 + 1.2, by0, x1 - 0.6, by1, desired_height=1.35,
                    max_lines=1, min_scale=0.65, pad_x=0.4, pad_y=0.1,
                    align="left", bold=False, color_aci=3,
                )
            )

    # 3. Cột 3: Giám đốc / Lãnh đạo (147.879 -> 180.375)
    x0, x1 = COL_X[3]
    items.extend(
        fit_text_in_box(
            tb.chuc_danh_lanh_dao, x0, 29.0, x1, 33.4, desired_height=1.6,
            max_lines=2, min_scale=0.68, pad_x=0.8, bold=True, color_aci=3,
        )
    )
    dir_lines = 2 if len(tb.director_name.strip()) > 26 else 1
    items.extend(
        fit_text_in_box(
            tb.director_name, x0, 10.3, x1, 14.3, desired_height=1.55,
            max_lines=dir_lines, min_scale=0.64, min_height=0.85,
            pad_x=0.7, pad_y=0.2, line_spacing=1.22, bold=True, color_aci=3,
        )
    )

    # 4..9. Sáu cột ký tên (Header: 27.516..34.0, Sign: 13.945..27.516, Name: 10.0..13.945)
    sign_cols: list[tuple[int, str, str]] = [
        (4, "QUẢN LÝ\nKỸ THUẬT", tb.tech_manager_name),
        (5, "CHỦ NHIỆM\nDỰ ÁN", tb.project_lead_name),
        (6, "PHÒNG\nKSTK", tb.kstk_dept_name),
        (7, tb.chu_tri_chuc_danh, tb.drainage_lead_name),
        (8, "KIỂM TRA", tb.checker_name),
        (9, "THIẾT KẾ", tb.designer_name),
    ]
    for col_idx, role_title, person_name in sign_cols:
        cx0, cx1 = COL_X[col_idx]
        # Header box: Y = 27.516 .. 34.000
        items.extend(
            fit_text_in_box(
                role_title, cx0, SIGN_HEADER_Y, cx1, TB_TOP_Y, desired_height=1.40,
                max_lines=2, min_scale=0.62, pad_x=0.45, pad_y=0.35, bold=True, color_aci=3,
            )
        )
        # Name box: Y = 10.000 .. 13.945 (allow 2 lines if very long name like 4+ words!)
        max_name_lines = 2 if len(person_name.strip()) > 18 else 1
        items.extend(
            fit_text_in_box(
                person_name, cx0, TB_BOT_Y, cx1, SIGN_NAME_Y, desired_height=1.42,
                max_lines=max_name_lines, min_scale=0.62, min_height=0.80,
                pad_x=0.45, pad_y=0.25, line_spacing=1.22, bold=False, color_aci=3,
            )
        )

    # 10. Cột 10: Thông tin Dự án & Công trình (270.375 -> 354.603)
    x0, x1 = COL_X[10]
    # Nhãn nhỏ "Tên công trình:" ở góc trên-trái
    items.extend(
        fit_text_in_box(
            "Tên công trình:", x0 + 0.3, 30.6, x0 + 18.0, 33.6, desired_height=1.35,
            max_lines=1, min_scale=0.75, pad_x=0.4, pad_y=0.1, align="left", bold=False, color_aci=3,
        )
    )
    # Giai đoạn thiết kế (gạch chân, căn giữa phần trên-phải)
    items.extend(
        fit_text_in_box(
            tb.giai_doan_tk, x0 + 17.5, 30.2, x1 - 0.5, 33.6, desired_height=1.50,
            max_lines=1, min_scale=0.65, pad_x=0.5, pad_y=0.15,
            align="center", bold=True, underline=True, color_aci=3,
        )
    )
    # Tên dự án Dòng 1 & Dòng 2 (màu đỏ ACI 1, nổi bật)
    if tb.ten_du_an_2.strip():
        items.extend(
            fit_text_in_box(
                tb.ten_du_an_1, x0, 22.6, x1, 29.6, desired_height=2.35,
                max_lines=2, min_scale=0.65, pad_x=1.2, pad_y=0.55,
                line_spacing=1.22, align="center", bold=True, color_aci=1,
            )
        )
        items.extend(
            fit_text_in_box(
                tb.ten_du_an_2, x0, 16.4, x1, 22.4, desired_height=2.25,
                max_lines=2, min_scale=0.65, pad_x=1.2, pad_y=0.55,
                line_spacing=1.22, align="center", bold=True, color_aci=1,
            )
        )
    else:
        items.extend(
            fit_text_in_box(
                tb.ten_du_an_1, x0, 16.6, x1, 29.6, desired_height=2.50,
                max_lines=3, min_scale=0.65, pad_x=1.2, pad_y=0.5,
                line_spacing=1.24, align="center", bold=True, color_aci=1,
            )
        )
    # Địa điểm xây dựng
    items.extend(
        fit_text_in_box(
            tb.dia_diem, x0, 10.6, x1, 16.0, desired_height=1.80,
            max_lines=2, min_scale=0.65, pad_x=1.2, pad_y=0.45,
            line_spacing=1.22, align="center", bold=False, color_aci=3,
        )
    )

    # 11. Cột 11: Tên bản vẽ & 4 ô phát hành (354.603 -> 410.000)
    x0, x1 = COL_X[11]
    items.extend(
        fit_text_in_box(
            "Tên bản vẽ:", x0 + 0.3, 30.8, x0 + 18.0, 33.6, desired_height=1.35,
            max_lines=1, min_scale=0.80, pad_x=0.4, pad_y=0.1, align="left", bold=False, color_aci=3,
        )
    )
    resolved_name = tb.resolve_drawing_name(project.info, project.section)
    items.extend(
        fit_text_in_box(
            resolved_name, x0, COL11_SPLIT_Y + 0.4, x1, 30.8, desired_height=2.30,
            max_lines=3, min_scale=0.65, pad_x=1.2, pad_y=0.4,
            align="center", bold=True, color_aci=1,
        )
    )

    # 4 ô nhỏ góc dưới phải (Y = 10.000 .. 16.114)
    scale_txt = tb.resolve_scale_text(project.info)
    sub_cells = [
        (1, "Tỷ lệ:", scale_txt),
        (2, "Tháng/Năm", tb.thang_nam),
        (3, "Số bản vẽ", tb.so_ban_ve),
        (4, "Lần xuất bản", tb.lan_xuat_ban),
    ]
    for cell_id, label, val in sub_cells:
        cx0, cx1 = COL11_CELLS[cell_id]
        items.extend(
            fit_text_in_box(
                label, cx0, 13.1, cx1, COL11_SPLIT_Y, desired_height=1.32,
                max_lines=1, min_scale=0.65, pad_x=0.35, pad_y=0.15, bold=False, color_aci=3,
            )
        )
        items.extend(
            fit_text_in_box(
                val, cx0, TB_BOT_Y, cx1, 13.2, desired_height=1.55,
                max_lines=1, min_scale=0.65, pad_x=0.35, pad_y=0.15, bold=True, color_aci=3,
            )
        )

    # Ghi chú lề trái (xoay 90 độ tại X = 9.13 mm, Y = 13.43 mm)
    if tb.ghi_chu_le_trai.strip():
        items.append(
            TitleBlockTextItem(
                text=tb.ghi_chu_le_trai.strip(),
                x_mm=9.13,
                y_mm=13.43,
                height_mm=1.45,
                width_factor=0.90,
                align="left",
                valign="bottom",
                bold=False,
                color_aci=4,
                rotation_deg=90.0,
            )
        )

    return items
