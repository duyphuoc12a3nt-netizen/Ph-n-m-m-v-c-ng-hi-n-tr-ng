"""Pure vector A3 Landscape PDF exporter for CulvertCAD Pro using ReportLab.

Features:
- Exact A3 Landscape page size: 420 x 297 mm (no extra margin)
- Embeds Windows/local Arial Unicode TrueType fonts (arial.ttf / arialbd.ttf)
- Monochrome CTB (engineering black/white with exact lineweights) OR Color CAD mode
- Exact A3 Title Block (420x297 mm) with vector TDIC Logo & horizontal auto-fit text
- Pure vector rendering of all 3 views, concrete hatches, dimensions, elevations & table
- Single-page export_pdf() and multi-page export_batch_pdf()
"""

from __future__ import annotations

import io
import math
from pathlib import Path
from typing import Iterable, Literal

from PIL import Image
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from core.cad_style import load_cad_style_profile
from core.ctb_parser import get_ctb_pen
from core.dxf_exporter import _survey_table_rows
from core.geometry import CulvertGeometry, Point2D, Polygon2D, compute_geometry
from core.logo_utils import compute_centered_logo_rect, load_logo_png_bytes
from core.models import CulvertProject
from core.titleblock_spec import (
    A3_HEIGHT_MM,
    A3_WIDTH_MM,
    GRID_LINES,
    HEAVY_BORDER_LINES,
    HEAVY_BORDER_RECTS,
    LOGO_BOX_MM,
    TitleBlockTextItem,
    build_titleblock_texts,
    extract_logo_shapes,
    find_arial_fonts,
    measure_text_width_mm,
)

ColorMode = Literal["monochrome", "color"]

def _build_layer_style() -> dict[str, tuple[int, float, tuple[float, float, float], list[float] | None]]:
    """Build PDF layer style table combining cad_style_profile.json + exact CTB lineweights from core/ctb_profile.json."""
    prof = load_cad_style_profile()
    out: dict[str, tuple[int, float, tuple[float, float, float], list[float] | None]] = {}
    for name, cfg in prof["layers"].items():
        aci = int(cfg["aci"])
        pen = get_ctb_pen(aci)
        ctb_lw = pen.get("lineweight_mm")
        lw = float(ctb_lw) if ctb_lw is not None else float(cfg["pdf_lineweight_mm"])
        rgb = tuple(float(v) for v in cfg["pdf_rgb"])
        dash = [float(d) for d in cfg["dash_mm"]] if cfg.get("dash_mm") else None
        out[name] = (aci, lw, (rgb[0], rgb[1], rgb[2]), dash)
    return out


LAYER_STYLE: dict[str, tuple[int, float, tuple[float, float, float], list[float] | None]] = _build_layer_style()

_PDF_FONTS_READY = False


def _register_unicode_fonts() -> tuple[str, str]:
    """Đăng ký font Arial Unicode (Regular & Bold) cho ReportLab."""
    global _PDF_FONTS_READY
    reg_path, bold_path = find_arial_fonts()
    if not _PDF_FONTS_READY:
        if reg_path is not None and "ArialUni" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont("ArialUni", str(reg_path)))
        if bold_path is not None and "ArialUniBold" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont("ArialUniBold", str(bold_path)))
        _PDF_FONTS_READY = True

    reg_names = pdfmetrics.getRegisteredFontNames()
    reg_font = "ArialUni" if "ArialUni" in reg_names else "Helvetica"
    bold_font = (
        "ArialUniBold"
        if "ArialUniBold" in reg_names
        else ("ArialUni" if "ArialUni" in reg_names else "Helvetica-Bold")
    )
    return reg_font, bold_font


def _set_layer_style(
    c: canvas.Canvas,
    layer: str,
    color_mode: ColorMode,
    override_dash: list[float] | None = None,
    override_lw: float | None = None,
) -> None:
    aci, lw_mm, cad_rgb, dash_mm = LAYER_STYLE.get(layer, (7, 0.20, (0.1, 0.1, 0.1), None))
    pen = get_ctb_pen(aci)
    ctb_lw = pen.get("lineweight_mm")
    eff_lw = override_lw if override_lw is not None else (float(ctb_lw) if ctb_lw is not None else lw_mm)
    c.setLineWidth(eff_lw * mm)

    if color_mode == "monochrome":
        if pen.get("use_object_color") or pen.get("rgb_0_1") is None:
            r, g, b = cad_rgb
        else:
            r, g, b = pen["rgb_0_1"]
        c.setStrokeColorRGB(r, g, b)
        c.setFillColorRGB(r, g, b)
    else:
        c.setStrokeColorRGB(*cad_rgb)
        c.setFillColorRGB(*cad_rgb)

    dash = override_dash if override_dash is not None else dash_mm
    if dash:
        c.setDash([d * mm for d in dash])
    else:
        c.setDash()


def _aci_to_rgb(aci: int, color_mode: ColorMode) -> tuple[float, float, float]:
    mapping = {
        1: (0.80, 0.05, 0.05),
        2: (0.72, 0.45, 0.02),
        3: (0.05, 0.48, 0.15),
        4: (0.00, 0.50, 0.65),
        5: (0.08, 0.25, 0.72),
        6: (0.58, 0.08, 0.58),
        7: (0.10, 0.10, 0.10),
        8: (0.40, 0.40, 0.40),
        9: (0.55, 0.55, 0.55),
        10: (0.82, 0.10, 0.10),
        30: (0.78, 0.36, 0.04),
    }
    cad_rgb = mapping.get(aci, (0.05, 0.05, 0.05))
    if color_mode == "monochrome":
        pen = get_ctb_pen(aci)
        if not pen.get("use_object_color") and pen.get("rgb_0_1") is not None:
            r, g, b = pen["rgb_0_1"]
            return (float(r), float(g), float(b))
    return cad_rgb


def _draw_scaled_text(
    c: canvas.Canvas,
    text: str,
    x_mm: float,
    y_mm: float,
    height_mm: float,
    *,
    width_factor: float = 1.0,
    align: str = "center",
    valign: str = "middle",
    bold: bool = False,
    underline: bool = False,
    rgb: tuple[float, float, float] = (0.0, 0.0, 0.0),
    rotation_deg: float = 0.0,
) -> None:
    """Vẽ văn bản Unicode với co bề ngang chính xác (horizScale) bằng ReportLab."""
    if not text:
        return
    reg_font, bold_font = _register_unicode_fonts()
    font_name = bold_font if bold else reg_font
    font_pt = (height_mm / 0.716) * mm  # Convert CAD cap-height (mm) to font em-size (pt)
    wf = max(0.45, min(1.5, width_factor))

    raw_w_pt = pdfmetrics.stringWidth(text, font_name, font_pt)
    drawn_w_pt = raw_w_pt * wf

    if align == "center":
        dx_pt = -drawn_w_pt / 2.0
    elif align == "right":
        dx_pt = -drawn_w_pt
    else:
        dx_pt = 0.0

    if valign == "middle":
        dy_pt = -height_mm * 0.36 * mm
    elif valign == "top":
        dy_pt = -height_mm * 0.85 * mm
    else:
        dy_pt = 0.0

    c.saveState()
    c.translate(x_mm * mm, y_mm * mm)
    if rotation_deg != 0.0:
        c.rotate(rotation_deg)
    c.setFillColorRGB(*rgb)
    c.setStrokeColorRGB(*rgb)

    tobj = c.beginText(dx_pt, dy_pt)
    tobj.setFont(font_name, font_pt)
    tobj.setHorizScale(wf * 100.0)
    tobj.textOut(text)
    c.drawText(tobj)

    if underline:
        c.setLineWidth(0.16 * mm)
        c.setDash()
        c.line(dx_pt, dy_pt - 0.35 * mm, dx_pt + drawn_w_pt, dy_pt - 0.35 * mm)
    c.restoreState()


def _draw_polyline_mm(c: canvas.Canvas, pts_mm: Iterable[Point2D], closed: bool = False) -> None:
    pts = list(pts_mm)
    if len(pts) < 2:
        return
    p = c.beginPath()
    p.moveTo(pts[0][0] * mm, pts[0][1] * mm)
    for x, y in pts[1:]:
        p.lineTo(x * mm, y * mm)
    if closed:
        p.close()
    c.drawPath(p, stroke=1, fill=0)


def _draw_hatched_polygon_mm(
    c: canvas.Canvas,
    outer_mm: Polygon2D,
    holes_mm: list[Polygon2D] | None = None,
    spacing_mm: float = 1.6,
    angle_deg: float = 45.0,
    color_mode: ColorMode = "monochrome",
    fill_tint: tuple[float, float, float] | None = None,
) -> None:
    """Vẽ hatch đường gạch chéo vector thuần được cắt gọn (clip) trong đa giác (có lỗ rỗng)."""
    if len(outer_mm) < 3:
        return
    xs = [p[0] for p in outer_mm]
    ys = [p[1] for p in outer_mm]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)

    c.saveState()
    clip = c.beginPath()
    clip.moveTo(outer_mm[0][0] * mm, outer_mm[0][1] * mm)
    for x, y in outer_mm[1:]:
        clip.lineTo(x * mm, y * mm)
    clip.close()
    if holes_mm:
        for h in holes_mm:
            if len(h) >= 3:
                clip.moveTo(h[0][0] * mm, h[0][1] * mm)
                for x, y in h[1:]:
                    clip.lineTo(x * mm, y * mm)
                clip.close()

    # Optional subtle light tint fill using even-odd rule
    if fill_tint is not None:
        c.setFillColorRGB(*fill_tint)
        c.drawPath(clip, stroke=0, fill=1, fillMode=0)

    c.clipPath(clip, stroke=0, fill=0, fillMode=0)
    _set_layer_style(c, "HATCH_BT", color_mode)

    rad = math.radians(angle_deg)
    dx = math.cos(rad)
    dy = math.sin(rad)
    diag = math.hypot(max_x - min_x, max_y - min_y) + 2.0
    cx = 0.5 * (min_x + max_x)
    cy = 0.5 * (min_y + max_y)
    nx, ny = -dy, dx

    n_lines = int(diag / max(spacing_mm, 0.5)) + 2
    for i in range(-n_lines, n_lines + 1):
        off = i * spacing_mm
        px = cx + nx * off
        py = cy + ny * off
        c.line(
            (px - dx * diag) * mm,
            (py - dy * diag) * mm,
            (px + dx * diag) * mm,
            (py + dy * diag) * mm,
        )
    c.restoreState()


def _draw_titleblock_pdf(
    c: canvas.Canvas,
    project: CulvertProject,
    color_mode: ColorMode,
    template_path: str | Path | None = None,
) -> None:
    """Vẽ Khung tên chuẩn A3 (420x297 mm) kèm Logo TDIC vector & chữ Unicode."""
    # Heavy outer drawing border & titleblock top line (from CTB ACI 1 = 0.40 mm; template inner frame bold)
    _set_layer_style(c, "KHUNG_VIEN", color_mode, override_lw=0.65)
    for x0, y0, x1, y1 in HEAVY_BORDER_RECTS:
        c.rect(x0 * mm, y0 * mm, (x1 - x0) * mm, (y1 - y0) * mm, stroke=1, fill=0)
    for x0, y0, x1, y1 in HEAVY_BORDER_LINES:
        c.line(x0 * mm, y0 * mm, x1 * mm, y1 * mm)

    # Thin internal column/row grid lines (ACI 3 from CTB, or crisp 0.16 mm for tight titleblock grid)
    _set_layer_style(c, "KHUNG_LUOI", color_mode, override_lw=0.16)
    for x0, y0, x1, y1 in GRID_LINES:
        c.line(x0 * mm, y0 * mm, x1 * mm, y1 * mm)

    # Logo rendering: custom uploaded/pasted company logo OR default TDIC vector logo
    tb = project.titleblock
    custom_logo_drawn = False
    if tb.has_custom_logo:
        png_bytes = load_logo_png_bytes(tb.company_logo_b64, tb.company_logo_path)
        if png_bytes:
            try:
                with Image.open(io.BytesIO(png_bytes)) as pil_img:
                    pil_img.load()
                    w_px, h_px = pil_img.size
                    if color_mode == "monochrome":
                        # Preserve alpha while converting logo cleanly to grayscale for CTB print
                        if pil_img.mode in ("RGBA", "LA"):
                            rgba = pil_img.convert("RGBA")
                            alpha = rgba.split()[-1]
                            gray = rgba.convert("L")
                            render_img = Image.merge("RGBA", (gray, gray, gray, alpha))
                        else:
                            render_img = pil_img.convert("L").convert("RGB")
                    else:
                        render_img = pil_img.copy()
                    img_buf = io.BytesIO()
                    render_img.save(img_buf, format="PNG")
                    img_buf.seek(0)
                lx, ly, lw, lh = compute_centered_logo_rect(LOGO_BOX_MM, w_px, h_px, pad_mm=0.35)
                c.drawImage(
                    ImageReader(img_buf),
                    lx * mm,
                    ly * mm,
                    width=lw * mm,
                    height=lh * mm,
                    preserveAspectRatio=True,
                    anchor="c",
                    mask="auto",
                )
                custom_logo_drawn = True
            except Exception:
                custom_logo_drawn = False

    if not custom_logo_drawn:
        # Vector TDIC Logo from KHUNG TÊN MẪU.dxf (even-odd fill for nested holes)
        # Note: In the original DXF, ACI 3 is the green globe & ACI 7 is the white knockout stripes!
        logo_shapes = extract_logo_shapes(str(template_path) if template_path else None)
        for shape in logo_shapes:
            if shape.color_aci == 7:
                rgb = (1.0, 1.0, 1.0)
            elif color_mode == "monochrome":
                rgb = (0.12, 0.12, 0.12)
            else:
                rgb = _aci_to_rgb(shape.color_aci, color_mode)
            c.saveState()
            c.setFillColorRGB(*rgb)
            p = c.beginPath()
            for contour in shape.paths:
                if len(contour) < 3:
                    continue
                p.moveTo(contour[0][0] * mm, contour[0][1] * mm)
                for vx, vy in contour[1:]:
                    p.lineTo(vx * mm, vy * mm)
                p.close()
            c.drawPath(p, stroke=0, fill=1, fillMode=0)
            c.restoreState()

    # All Unicode Arial text items
    for item in build_titleblock_texts(project):
        rgb = _aci_to_rgb(item.color_aci, color_mode)
        _draw_scaled_text(
            c,
            item.text,
            item.x_mm,
            item.y_mm,
            item.height_mm,
            width_factor=item.width_factor,
            align=item.align,
            valign=item.valign,
            bold=item.bold,
            underline=item.underline,
            rgb=rgb,
            rotation_deg=item.rotation_deg,
        )


def _draw_filled_arrow_mm(
    c: canvas.Canvas,
    tip_x: float,
    tip_y: float,
    dir_x: float,
    dir_y: float,
    length_mm: float = 1.2,
    half_width_mm: float = 0.26,
) -> None:
    """Vẽ mũi tên đặc Closed Filled Arrow khớp DIMBLK='' (DIMASZ=1.2mm) trong BẢN VẼ MẪU.dwg."""
    bx = tip_x - dir_x * length_mm
    by = tip_y - dir_y * length_mm
    px, py = -dir_y, dir_x
    p = c.beginPath()
    p.moveTo(tip_x * mm, tip_y * mm)
    p.lineTo((bx + px * half_width_mm) * mm, (by + py * half_width_mm) * mm)
    p.lineTo((bx - px * half_width_mm) * mm, (by - py * half_width_mm) * mm)
    p.close()
    c.drawPath(p, stroke=0, fill=1)


def _draw_dim_h_mm(
    c: canvas.Canvas,
    x1_mm: float,
    y1_mm: float,
    x2_mm: float,
    y2_mm: float,
    y_dim_mm: float,
    value_text: str,
    color_mode: ColorMode,
    *,
    text_dy_extra: float = 0.0,
    small_font: bool = False,
) -> None:
    """Vẽ kích thước ngang khớp DimStyle BẢN VẼ MẪU.dwg (nét 0.09mm ACI 8 + mũi tên đặc 1.2mm + chữ 1.8mm ACI 4).

    Tự động xử lý khoảng hẹp (< 5.0 mm) bằng mũi tên hướng từ ngoài vào để tuyệt đối không chồng chữ.
    """
    if abs(x2_mm - x1_mm) < 0.6:
        return
    ds_cfg = load_cad_style_profile()["dimstyle_paper_mm"]
    dimtxt = float(ds_cfg["dimtxt"]) * (0.82 if small_font else 1.0)
    dimasz = float(ds_cfg["dimasz"])
    dimexo = float(ds_cfg["dimexo"])
    dimexe = float(ds_cfg["dimexe"])
    dimgap = float(ds_cfg["dimgap"])
    txt_aci = int(ds_cfg["pdf_dim_text_aci"])

    _set_layer_style(c, "KICH_THUOC", color_mode)
    sgn1 = 1.0 if y_dim_mm >= y1_mm else -1.0
    sgn2 = 1.0 if y_dim_mm >= y2_mm else -1.0
    c.line(x1_mm * mm, (y1_mm + sgn1 * dimexo) * mm, x1_mm * mm, (y_dim_mm + sgn1 * dimexe) * mm)
    c.line(x2_mm * mm, (y2_mm + sgn2 * dimexo) * mm, x2_mm * mm, (y_dim_mm + sgn2 * dimexe) * mm)

    xl, xr = min(x1_mm, x2_mm), max(x1_mm, x2_mm)
    span = xr - xl
    c.line(xl * mm, y_dim_mm * mm, xr * mm, y_dim_mm * mm)

    if span >= dimasz * 2.6:
        # Standard internal outward arrows
        _draw_filled_arrow_mm(c, xl, y_dim_mm, -1.0, 0.0, length_mm=dimasz, half_width_mm=dimasz * 0.22)
        _draw_filled_arrow_mm(c, xr, y_dim_mm, +1.0, 0.0, length_mm=dimasz, half_width_mm=dimasz * 0.22)
    else:
        # Narrow span: short external arrows pointing inward
        a_l = dimasz * 0.85
        c.line((xl - a_l * 1.4) * mm, y_dim_mm * mm, xl * mm, y_dim_mm * mm)
        c.line(xr * mm, y_dim_mm * mm, (xr + a_l * 1.4) * mm, y_dim_mm * mm)
        _draw_filled_arrow_mm(c, xl, y_dim_mm, +1.0, 0.0, length_mm=a_l, half_width_mm=a_l * 0.22)
        _draw_filled_arrow_mm(c, xr, y_dim_mm, -1.0, 0.0, length_mm=a_l, half_width_mm=a_l * 0.22)

    rgb = _aci_to_rgb(txt_aci, color_mode)
    w_txt = measure_text_width_mm(value_text, dimtxt, False)
    wf = min(0.88, max(0.62, (max(span, 3.2) - 0.5) / max(w_txt, 1e-6)))
    _draw_scaled_text(
        c,
        value_text,
        0.5 * (xl + xr),
        y_dim_mm + dimgap + dimtxt * 0.45 + text_dy_extra,
        dimtxt,
        width_factor=wf,
        align="center",
        valign="middle",
        rgb=rgb,
    )


def _draw_dim_v_mm(
    c: canvas.Canvas,
    x1_mm: float,
    y1_mm: float,
    x2_mm: float,
    y2_mm: float,
    x_dim_mm: float,
    value_text: str,
    color_mode: ColorMode,
    *,
    text_side: int = -1,  # -1 = left of dim line, +1 = right of dim line
    small_font: bool = False,
) -> None:
    """Vẽ kích thước đứng khớp DimStyle BẢN VẼ MẪU.dwg (mũi tên đặc 1.2mm + chữ 1.8mm ACI 4)."""
    if abs(y2_mm - y1_mm) < 0.6:
        return
    ds_cfg = load_cad_style_profile()["dimstyle_paper_mm"]
    dimtxt = float(ds_cfg["dimtxt"]) * (0.82 if small_font else 1.0)
    dimasz = float(ds_cfg["dimasz"])
    dimexo = float(ds_cfg["dimexo"])
    dimexe = float(ds_cfg["dimexe"])
    dimgap = float(ds_cfg["dimgap"])
    txt_aci = int(ds_cfg["pdf_dim_text_aci"])

    _set_layer_style(c, "KICH_THUOC", color_mode)
    sgn1 = 1.0 if x_dim_mm >= x1_mm else -1.0
    sgn2 = 1.0 if x_dim_mm >= x2_mm else -1.0
    c.line((x1_mm + sgn1 * dimexo) * mm, y1_mm * mm, (x_dim_mm + sgn1 * dimexe) * mm, y1_mm * mm)
    c.line((x2_mm + sgn2 * dimexo) * mm, y2_mm * mm, (x_dim_mm + sgn2 * dimexe) * mm, y2_mm * mm)
    yb, yt = min(y1_mm, y2_mm), max(y1_mm, y2_mm)
    span = yt - yb
    c.line(x_dim_mm * mm, yb * mm, x_dim_mm * mm, yt * mm)

    if span >= dimasz * 2.6:
        _draw_filled_arrow_mm(c, x_dim_mm, yb, 0.0, -1.0, length_mm=dimasz, half_width_mm=dimasz * 0.22)
        _draw_filled_arrow_mm(c, x_dim_mm, yt, 0.0, +1.0, length_mm=dimasz, half_width_mm=dimasz * 0.22)
    else:
        a_l = dimasz * 0.85
        c.line(x_dim_mm * mm, (yb - a_l * 1.4) * mm, x_dim_mm * mm, yb * mm)
        c.line(x_dim_mm * mm, yt * mm, x_dim_mm * mm, (yt + a_l * 1.4) * mm)
        _draw_filled_arrow_mm(c, x_dim_mm, yb, 0.0, +1.0, length_mm=a_l, half_width_mm=a_l * 0.22)
        _draw_filled_arrow_mm(c, x_dim_mm, yt, 0.0, -1.0, length_mm=a_l, half_width_mm=a_l * 0.22)

    rgb = _aci_to_rgb(txt_aci, color_mode)
    _draw_scaled_text(
        c,
        value_text,
        x_dim_mm + text_side * (dimgap + dimtxt * 0.50),
        0.5 * (yb + yt),
        dimtxt,
        width_factor=0.86,
        align="center",
        valign="middle",
        rgb=rgb,
        rotation_deg=90.0,
    )


def _draw_elev_marker_mm(
    c: canvas.Canvas,
    x_mm: float,
    y_mm: float,
    z_val: float,
    color_mode: ColorMode,
    side: int = 1,
    above: bool = True,
) -> None:
    """Vẽ ký hiệu cao độ khớp Block 'CD' trong BẢN VẼ MẪU.dwg (±0.9x2.0mm + vạch chân ±0.48mm + chữ 1.8mm)."""
    cd_cfg = load_cad_style_profile()["symbols_paper_mm"]["elevation_cd"]
    h_tri = float(cd_cfg["triangle_height"])
    hw_tri = float(cd_cfg["triangle_half_width"])
    base_hw = float(cd_cfg["base_tick_half_width"])
    shelf = float(cd_cfg["shelf_length"])
    txt_h = float(cd_cfg["text_height"])
    tri_aci = int(cd_cfg["triangle_aci"])
    txt_aci = int(cd_cfg["text_aci"])

    s_dir = 1.0 if above else -1.0
    # Base tick at exact elevation point
    _set_layer_style(c, "CAO_DO", color_mode)
    c.line((x_mm - base_hw) * mm, y_mm * mm, (x_mm + base_hw) * mm, y_mm * mm)
    # Triangle + leader shelf
    tri_rgb = _aci_to_rgb(tri_aci, color_mode)
    c.setStrokeColorRGB(*tri_rgb)
    _draw_polyline_mm(
        c,
        [(x_mm, y_mm), (x_mm - hw_tri, y_mm + s_dir * h_tri), (x_mm + hw_tri, y_mm + s_dir * h_tri)],
        closed=True,
    )
    c.line(x_mm * mm, (y_mm + s_dir * h_tri) * mm, (x_mm + side * shelf) * mm, (y_mm + s_dir * h_tri) * mm)
    label = f"{z_val:+.2f}" if z_val >= 0 else f"{z_val:.2f}"
    rgb = _aci_to_rgb(txt_aci, color_mode)
    _draw_scaled_text(
        c,
        label,
        x_mm + side * (shelf * 0.55),
        y_mm + s_dir * h_tri + (1.15 if above else -1.25),
        txt_h,
        width_factor=0.86,
        align="center",
        valign="middle",
        rgb=rgb,
    )


def _draw_slope_arrow_mm(
    c: canvas.Canvas,
    p1: Point2D,
    p2: Point2D,
    slope_pct: float,
    color_mode: ColorMode,
    prefix: str = "i",
) -> None:
    """Vẽ mũi tên độ dốc khớp Block 'mx1' trong BẢN VẼ MẪU.dwg."""
    mx_cfg = load_cad_style_profile()["symbols_paper_mm"]["slope_arrow_mx1"]
    _set_layer_style(c, "CAO_DO", color_mode)
    mx = 0.5 * (p1[0] + p2[0])
    my = 0.5 * (p1[1] + p2[1])
    dx = p2[0] - p1[0]
    dy = p2[1] - p1[1]
    L = math.hypot(dx, dy)
    if L < 2.0:
        return
    ux, uy = dx / L, dy / L
    arr_len = min(L * 0.55, float(mx_cfg["max_length"]))
    a1 = (mx - ux * arr_len / 2.0, my - uy * arr_len / 2.0)
    a2 = (mx + ux * arr_len / 2.0, my + uy * arr_len / 2.0)
    c.line(a1[0] * mm, a1[1] * mm, a2[0] * mm, a2[1] * mm)

    tip = a2 if slope_pct >= 0 else a1
    sgn = 1.0 if slope_pct >= 0 else -1.0
    px, py = -uy, ux
    hl = float(mx_cfg["barb_length"])
    hw = float(mx_cfg["barb_half_width"])
    h1 = (tip[0] - sgn * ux * hl + px * hw, tip[1] - sgn * uy * hl + py * hw)
    h2 = (tip[0] - sgn * ux * hl - px * hw, tip[1] - sgn * uy * hl - py * hw)
    _draw_polyline_mm(c, [h1, tip, h2], closed=False)

    rgb = _aci_to_rgb(int(mx_cfg["aci"]), color_mode)
    _draw_scaled_text(
        c,
        f"{prefix}={abs(slope_pct):.2f}%",
        mx,
        my + 1.4,
        float(mx_cfg["text_height"]),
        width_factor=0.86,
        align="center",
        valign="middle",
        rgb=rgb,
    )


def _draw_survey_table_pdf(
    c: canvas.Canvas,
    project: CulvertProject,
    geom: CulvertGeometry,
    color_mode: ColorMode,
) -> None:
    x0, y0, x1, y1 = geom.layout.table_box_mm
    rows = _survey_table_rows(project, geom)
    title_h = 7.0
    row_h = min(8.8, (y1 - y0 - title_h) / max(len(rows), 1))
    table_top = y1
    table_bot = table_top - title_h - len(rows) * row_h
    col_split = x0 + (x1 - x0) * 0.43

    # Subtle header fill
    c.saveState()
    if color_mode == "color":
        c.setFillColorRGB(0.92, 0.96, 0.99)
    else:
        c.setFillColorRGB(0.93, 0.93, 0.93)
    c.rect(x0 * mm, (table_top - title_h) * mm, (x1 - x0) * mm, title_h * mm, stroke=0, fill=1)
    c.restoreState()

    _set_layer_style(c, "GHI_CHU", color_mode, override_lw=0.25)
    c.rect(x0 * mm, table_bot * mm, (x1 - x0) * mm, (table_top - table_bot) * mm, stroke=1, fill=0)
    c.line(x0 * mm, (table_top - title_h) * mm, x1 * mm, (table_top - title_h) * mm)
    c.setLineWidth(0.15 * mm)
    c.line(col_split * mm, table_bot * mm, col_split * mm, (table_top - title_h) * mm)

    hdr_rgb = _aci_to_rgb(7, color_mode)
    _draw_scaled_text(
        c,
        "BẢNG THÔNG SỐ KHẢO SÁT CỐNG HIỆN TRẠNG",
        0.5 * (x0 + x1),
        table_top - title_h / 2.0,
        2.05,
        bold=True,
        align="center",
        rgb=hdr_rgb,
    )

    lbl_avail = (col_split - x0) - 2.6
    val_avail = (x1 - col_split) - 2.6

    for idx, (label, val) in enumerate(rows):
        ry_top = table_top - title_h - idx * row_h
        ry_bot = ry_top - row_h
        ry_mid = 0.5 * (ry_top + ry_bot)
        if idx < len(rows) - 1:
            _set_layer_style(c, "KHUNG_LUOI", color_mode, override_lw=0.12)
            c.line(x0 * mm, ry_bot * mm, x1 * mm, ry_bot * mm)

        wf_l = min(1.0, lbl_avail / max(measure_text_width_mm(label, 1.58, False), 1e-6))
        wf_v = min(1.0, val_avail / max(measure_text_width_mm(val, 1.58, True), 1e-6))
        _draw_scaled_text(
            c, label, x0 + 1.5, ry_mid, 1.58, width_factor=wf_l, align="left", bold=False, rgb=hdr_rgb
        )
        _draw_scaled_text(
            c, val, col_split + 1.5, ry_mid, 1.58, width_factor=wf_v, align="left", bold=True, rgb=hdr_rgb
        )


def _draw_page(
    c: canvas.Canvas,
    project: CulvertProject,
    geom: CulvertGeometry,
    color_mode: ColorMode,
    template_path: str | Path | None = None,
) -> None:
    """Vẽ trọn vẹn 1 trang A3 ngang (420x297 mm) ở dạng vector thuần."""
    layout = geom.layout
    S = project.info.ty_le
    cs_S = layout.cross_section_scale
    mm_per_m = 1000.0 / S
    cs_mm_per_m = 1000.0 / cs_S

    # 1. Title block & A3 frame
    _draw_titleblock_pdf(c, project, color_mode, template_path=template_path)

    # =========================================================================
    # VIEW 1: MẶT CẮT DỌC CỐNG
    # =========================================================================
    lg = geom.longitudinal

    def to_long(pt: Point2D) -> Point2D:
        return (
            layout.long_ox_mm + pt[0] * mm_per_m,
            layout.long_oy_mm + (pt[1] - layout.long_z_ref) * mm_per_m,
        )

    def poly_long(pts: Iterable[Point2D]) -> list[Point2D]:
        return [to_long(p) for p in pts]

    # Natural ground + diagonal ground hatch ticks
    g_mm = poly_long(lg.ground_polyline)
    _set_layer_style(c, "DAT_TU_NHIEN", color_mode)
    _draw_polyline_mm(c, g_mm, closed=False)
    c.setDash()
    c.setLineWidth(0.12 * mm)
    for i in range(len(g_mm) - 1):
        p0, p1 = g_mm[i], g_mm[i + 1]
        seg_l = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        n_ticks = max(1, int(seg_l / 4.5))
        for ti in range(n_ticks):
            f = (ti + 0.5) / n_ticks
            gx = p0[0] + f * (p1[0] - p0[0])
            gy = p0[1] + f * (p1[1] - p0[1])
            c.line(gx * mm, gy * mm, (gx - 1.1) * mm, (gy - 1.5) * mm)

    # Road embankment
    _set_layer_style(c, "NEN_DUONG", color_mode)
    _draw_polyline_mm(c, poly_long(lg.road_profile), closed=False)
    for pm in lg.road_pavement_marks:
        px, py = to_long(pm)
        c.line(px * mm, py * mm, px * mm, (py - 1.4) * mm)

    # Centerline axis X = 0 (extend cleanly above top 2 road dim chains)
    cl_top_base = to_long((0.0, lg.z_max))
    cl_top = (cl_top_base[0], cl_top_base[1] + 13.5)
    cl_bot = to_long((0.0, lg.z_min - 0.6))
    _set_layer_style(c, "TIM_DUONG", color_mode)
    c.line(cl_bot[0] * mm, cl_bot[1] * mm, cl_top[0] * mm, cl_top[1] * mm)
    _draw_scaled_text(
        c,
        f"TIM ĐƯỜNG ({project.info.ly_trinh})",
        cl_top[0],
        cl_top[1] + 1.5,
        1.75,
        bold=True,
        rgb=_aci_to_rgb(1, color_mode),
    )

    # Barrel bedding
    if lg.bedding_barrel:
        bed_mm = poly_long(lg.bedding_barrel)
        _draw_hatched_polygon_mm(c, bed_mm, spacing_mm=2.2, angle_deg=135, color_mode=color_mode)
        _set_layer_style(c, "LOP_DEM_GIACO", color_mode)
        _draw_polyline_mm(c, bed_mm, closed=True)

    # Barrel roof & base slabs
    roof_mm = poly_long(lg.roof_slab)
    base_mm = poly_long(lg.base_slab)
    tint_bt = (0.90, 0.96, 0.98) if color_mode == "color" else (0.92, 0.92, 0.92)
    _draw_hatched_polygon_mm(c, roof_mm, spacing_mm=1.6, angle_deg=45, color_mode=color_mode, fill_tint=tint_bt)
    _draw_hatched_polygon_mm(c, base_mm, spacing_mm=1.6, angle_deg=45, color_mode=color_mode, fill_tint=tint_bt)
    _set_layer_style(c, "CONG_BETONG", color_mode)
    _draw_polyline_mm(c, roof_mm, closed=True)
    _draw_polyline_mm(c, base_mm, closed=True)
    # Barrel opening end lines
    for xe, ze in [(geom.x_barrel_tl, project.profile.z_day_tl), (geom.x_barrel_hl, project.profile.z_day_hl)]:
        p_a = to_long((xe, ze))
        p_b = to_long((xe, ze + project.section.h0))
        c.line(p_a[0] * mm, p_a[1] * mm, p_b[0] * mm, p_b[1] * mm)
    # Culvert center axis if shifted from road centerline
    if abs(geom.dx_cong) >= 0.05:
        _set_layer_style(c, "TIM_DUONG", color_mode)
        cc_b = to_long((geom.x_barrel_mid, project.profile.z_day_tim - project.section.t_day - 0.5))
        cc_t = to_long((geom.x_barrel_mid, geom.z_top_tim + 0.6))
        c.line(cc_b[0] * mm, cc_b[1] * mm, cc_t[0] * mm, cc_t[1] * mm)

    # Headwalls
    for hp in lg.headwall_tl_polys + lg.headwall_hl_polys:
        hp_mm = poly_long(hp)
        _draw_hatched_polygon_mm(c, hp_mm, spacing_mm=1.6, angle_deg=45, color_mode=color_mode, fill_tint=tint_bt)
        _set_layer_style(c, "TUONG_DAU_CANH", color_mode)
        _draw_polyline_mm(c, hp_mm, closed=True)
    _set_layer_style(c, "TUONG_DAU_CANH", color_mode, override_dash=[1.8, 1.0])
    for h1, h2 in lg.headwall_hidden_lines:
        p1, p2 = to_long(h1), to_long(h2)
        c.line(p1[0] * mm, p1[1] * mm, p2[0] * mm, p2[1] * mm)

    # Wingwalls
    _set_layer_style(c, "TUONG_DAU_CANH", color_mode)
    for ww_p in (lg.wingwall_tl_poly, lg.wingwall_hl_poly):
        if ww_p:
            _draw_polyline_mm(c, poly_long(ww_p), closed=True)

    # Aprons, cut-off walls, bedding, riprap
    for ap_p in (lg.apron_tl_poly, lg.apron_hl_poly, lg.cutoff_tl_poly, lg.cutoff_hl_poly):
        if ap_p:
            ap_mm = poly_long(ap_p)
            _draw_hatched_polygon_mm(c, ap_mm, spacing_mm=1.8, angle_deg=45, color_mode=color_mode)
            _set_layer_style(c, "SAN_CONG", color_mode)
            _draw_polyline_mm(c, ap_mm, closed=True)
    for bed_p in (lg.apron_tl_bedding, lg.apron_hl_bedding):
        if bed_p:
            _set_layer_style(c, "LOP_DEM_GIACO", color_mode)
            _draw_polyline_mm(c, poly_long(bed_p), closed=True)
    for rr_p in (lg.riprap_tl_poly, lg.riprap_hl_poly):
        if rr_p:
            rr_mm = poly_long(rr_p)
            _draw_hatched_polygon_mm(c, rr_mm, spacing_mm=1.8, angle_deg=135, color_mode=color_mode)
            _set_layer_style(c, "LOP_DEM_GIACO", color_mode)
            _draw_polyline_mm(c, rr_mm, closed=True)

    # Elevations
    _, _, _, z_vai_p, _ = project.road.effective_right()
    _draw_elev_marker_mm(c, *to_long((0.0, project.road.z_tim)), project.road.z_tim, color_mode, side=1, above=True)
    _draw_elev_marker_mm(c, *to_long((-geom.b_trai_eff, project.road.z_vai_trai)), project.road.z_vai_trai, color_mode, side=-1, above=True)
    _draw_elev_marker_mm(c, *to_long((geom.b_phai_eff, z_vai_p)), z_vai_p, color_mode, side=1, above=True)
    _draw_elev_marker_mm(c, *to_long((geom.x_barrel_tl, project.profile.z_day_tl)), project.profile.z_day_tl, color_mode, side=-1, above=True)
    _draw_elev_marker_mm(c, *to_long((geom.x_barrel_mid, project.profile.z_day_tim)), project.profile.z_day_tim, color_mode, side=1, above=True)
    _draw_elev_marker_mm(c, *to_long((geom.x_barrel_hl, project.profile.z_day_hl)), project.profile.z_day_hl, color_mode, side=1, above=True)

    # Slope arrows inside barrel
    z_m1 = 0.5 * (project.profile.z_day_tl + project.profile.z_day_tim) + project.section.h0 * 0.52
    z_m2 = 0.5 * (project.profile.z_day_tim + project.profile.z_day_hl) + project.section.h0 * 0.52
    _draw_slope_arrow_mm(
        c, to_long((geom.x_barrel_mid - geom.l_tl * 0.85, z_m1)), to_long((geom.x_barrel_mid - geom.l_tl * 0.15, z_m1)), geom.i1_pct, color_mode, "i1"
    )
    _draw_slope_arrow_mm(
        c, to_long((geom.x_barrel_mid + geom.l_hl * 0.15, z_m2)), to_long((geom.x_barrel_mid + geom.l_hl * 0.85, z_m2)), geom.i2_pct, color_mode, "i2"
    )

    # Labels TL / HL
    lbl_rgb = _aci_to_rgb(7, color_mode)
    _draw_scaled_text(c, "THƯỢNG LƯU", layout.long_box_mm[0] + 2.0, to_long((0.0, lg.z_max))[1] - 2.0, 1.9, align="left", bold=True, rgb=lbl_rgb)
    _draw_scaled_text(c, "HẠ LƯU", layout.long_box_mm[2] - 2.0, to_long((0.0, lg.z_max))[1] - 2.0, 1.9, align="right", bold=True, rgb=lbl_rgb)

    # =========================================================================
    # FULL DIMENSION CHAINS ON LONGITUDINAL SECTION (Mặt cắt dọc)
    # =========================================================================
    hw = project.headwall
    ww = project.wingwall
    ap = project.apron
    sec = project.section
    prof = project.profile

    # Top horizontal dims: B_trai, B_phai, and total road width
    y_dim_top_1 = to_long((0.0, project.road.z_tim))[1] + 4.4
    y_dim_top_2 = y_dim_top_1 + 4.2
    p_vl = to_long((-geom.b_trai_eff, project.road.z_vai_trai))
    p_ct = to_long((0.0, project.road.z_tim))
    p_vr = to_long((geom.b_phai_eff, z_vai_p))
    _draw_dim_h_mm(c, p_vl[0], p_vl[1], p_ct[0], p_ct[1], y_dim_top_1, f"{geom.b_trai_eff:.2f}", color_mode)
    _draw_dim_h_mm(c, p_ct[0], p_ct[1], p_vr[0], p_vr[1], y_dim_top_1, f"{geom.b_phai_eff:.2f}", color_mode)
    _draw_dim_h_mm(c, p_vl[0], p_vl[1], p_vr[0], p_vr[1], y_dim_top_2, f"B_nền={geom.b_trai_eff + geom.b_phai_eff:.2f}", color_mode)

    # Bottom horizontal dims — 3 clean tiers:
    # Tier 1: L_gc_TL | L_sc_TL | t_td_TL | L_TL | L_HL | t_td_HL | L_sc_HL | L_gc_HL
    # Tier 2: L_tc_TL | L_barrel_total | L_tc_HL
    # Tier 3: L_overall
    y_dim_b1 = to_long((0.0, lg.z_min))[1] - 3.8
    y_dim_b2 = y_dim_b1 - 4.3
    y_dim_b3 = y_dim_b2 - 4.3

    # Eccentricity dimension e = dx_cong between road centerline X=0 and culvert center
    if abs(geom.dx_cong) >= 0.05:
        pe0 = to_long((0.0, geom.z_top_tim))
        pe1 = to_long((geom.x_barrel_mid, geom.z_top_tim))
        y_ecc = to_long((0.0, max(geom.z_top_tl, geom.z_top_tim, geom.z_top_hl)))[1] + 2.8
        _draw_dim_h_mm(c, pe0[0], pe0[1], pe1[0], pe1[1], y_ecc, f"e={abs(geom.dx_cong):.2f}", color_mode, small_font=True)

    p_bl = to_long((geom.x_barrel_tl, prof.z_day_tl - sec.t_day))
    p_bc = to_long((geom.x_barrel_mid, prof.z_day_tim - sec.t_day))
    p_br = to_long((geom.x_barrel_hl, prof.z_day_hl - sec.t_day))
    _draw_dim_h_mm(c, p_bl[0], p_bl[1], p_bc[0], p_bc[1], y_dim_b1, f"{geom.l_tl:.2f}", color_mode)
    _draw_dim_h_mm(c, p_bc[0], p_bc[1], p_br[0], p_br[1], y_dim_b1, f"{geom.l_hl:.2f}", color_mode)

    # Headwall thickness t_td (stagger text cleanly so it never overlaps L_sc or L_tl)
    if hw.has_tl:
        phw_l = to_long((geom.x_hw_tl_out, prof.z_day_tl - hw.d_mong))
        _draw_dim_h_mm(
            c, phw_l[0], phw_l[1], p_bl[0], p_bl[1], y_dim_b1, f"{hw.t_td:.2f}", color_mode,
            text_dy_extra=1.65, small_font=True,
        )
    if hw.has_hl:
        phw_r = to_long((geom.x_hw_hl_out, prof.z_day_hl - hw.d_mong))
        _draw_dim_h_mm(
            c, p_br[0], p_br[1], phw_r[0], phw_r[1], y_dim_b1, f"{hw.t_td:.2f}", color_mode,
            text_dy_extra=1.65, small_font=True,
        )

    # Aprons L_sc (TL & HL)
    if ap.enabled and ap.l_sc_tl > 0:
        pa0 = to_long((geom.x_apron_tl_end, geom.z_sc_tl_end - ap.t_sc))
        pa1 = to_long((geom.x_hw_tl_out, prof.z_day_tl - ap.t_sc))
        _draw_dim_h_mm(c, pa0[0], pa0[1], pa1[0], pa1[1], y_dim_b1, f"{ap.l_sc_tl:.2f}", color_mode)
    if ap.enabled and ap.l_sc_hl > 0:
        pb0 = to_long((geom.x_hw_hl_out, prof.z_day_hl - ap.t_sc))
        pb1 = to_long((geom.x_apron_hl_end, geom.z_sc_hl_end - ap.t_sc))
        _draw_dim_h_mm(c, pb0[0], pb0[1], pb1[0], pb1[1], y_dim_b1, f"{ap.l_sc_hl:.2f}", color_mode)

    # Riprap protection L_gc (TL & HL)
    if ap.enabled and ap.l_gc_tl > 0:
        pr0 = to_long((geom.x_riprap_tl_end, geom.z_sc_tl_end - ap.t_gc))
        pr1 = to_long((geom.x_apron_tl_end, geom.z_sc_tl_end - ap.t_gc))
        _draw_dim_h_mm(c, pr0[0], pr0[1], pr1[0], pr1[1], y_dim_b1, f"{ap.l_gc_tl:.2f}", color_mode)
    if ap.enabled and ap.l_gc_hl > 0:
        pr2 = to_long((geom.x_apron_hl_end, geom.z_sc_hl_end - ap.t_gc))
        pr3 = to_long((geom.x_riprap_hl_end, geom.z_sc_hl_end - ap.t_gc))
        _draw_dim_h_mm(c, pr2[0], pr2[1], pr3[0], pr3[1], y_dim_b1, f"{ap.l_gc_hl:.2f}", color_mode)

    # Tier 2: Wingwall lengths L_tc (TL & HL) + Total barrel length L
    if ww.has_tl:
        pw0 = to_long((geom.x_ww_tl_end, geom.z_ww_tl_base_out - ww.d_mong))
        pw1 = to_long((geom.x_hw_tl_out, prof.z_day_tl - ww.d_mong))
        _draw_dim_h_mm(c, pw0[0], pw0[1], pw1[0], pw1[1], y_dim_b2, f"L_tc={ww.l_tc_tl:.2f}", color_mode)
    _draw_dim_h_mm(c, p_bl[0], p_bl[1], p_br[0], p_br[1], y_dim_b2, f"L_thân={geom.l_total:.2f}", color_mode)
    if ww.has_hl:
        pw2 = to_long((geom.x_hw_hl_out, prof.z_day_hl - ww.d_mong))
        pw3 = to_long((geom.x_ww_hl_end, geom.z_ww_hl_base_out - ww.d_mong))
        _draw_dim_h_mm(c, pw2[0], pw2[1], pw3[0], pw3[1], y_dim_b2, f"L_tc={ww.eff_l_hl:.2f}", color_mode)

    # Tier 3: Total overall length
    po0 = to_long((geom.x_outer_min, lg.z_min))
    po1 = to_long((geom.x_outer_max, lg.z_min))
    _draw_dim_h_mm(c, po0[0], po0[1], po1[0], po1[1], y_dim_b3, f"L_tổng={geom.x_outer_max - geom.x_outer_min:.2f}", color_mode)

    # Vertical dimensions on Longitudinal Section:
    # 1. Soil cover h_dap
    if geom.h_dap_tim > 0.15:
        x_hd = -min(1.6, geom.l_tl * 0.25)
        phd0 = to_long((x_hd, geom.z_top_tim))
        phd1 = to_long((x_hd, project.road.z_tim))
        _draw_dim_v_mm(c, phd0[0], phd0[1], phd1[0], phd1[1], phd0[0], f"{geom.h_dap_tim:.2f}", color_mode, text_side=-1, small_font=True)
    # 2. Clear culvert height H0 inside barrel
    x_h0 = geom.x_barrel_mid + min(1.8, geom.l_hl * 0.25)
    ph0_b = to_long((x_h0, prof.z_day_tim))
    ph0_t = to_long((x_h0, prof.z_day_tim + sec.h0))
    _draw_dim_v_mm(c, ph0_b[0], ph0_b[1], ph0_t[0], ph0_t[1], ph0_b[0], f"H0={sec.h0:.2f}", color_mode, text_side=1, small_font=True)
    # 3. Headwall curb height h_go at TL
    if hw.has_tl and hw.h_go > 0.05:
        phg0 = to_long((geom.x_hw_tl_out, geom.z_top_tl))
        phg1 = to_long((geom.x_hw_tl_out, geom.z_top_tl + hw.h_go))
        _draw_dim_v_mm(c, phg0[0], phg0[1], phg1[0], phg1[1], phg0[0] - 3.6, f"{hw.h_go:.2f}", color_mode, text_side=-1, small_font=True)
    # 4. Wingwall outer height H_tc (TL & HL)
    if ww.has_tl:
        pwt0 = to_long((geom.x_ww_tl_end, geom.z_ww_tl_base_out))
        pwt1 = to_long((geom.x_ww_tl_end, geom.z_ww_tl_top_out))
        _draw_dim_v_mm(c, pwt0[0], pwt0[1], pwt1[0], pwt1[1], pwt0[0] - 3.6, f"{ww.h_tc_ngoai:.2f}", color_mode, text_side=-1, small_font=True)
    if ww.has_hl:
        pwh0 = to_long((geom.x_ww_hl_end, geom.z_ww_hl_base_out))
        pwh1 = to_long((geom.x_ww_hl_end, geom.z_ww_hl_top_out))
        _draw_dim_v_mm(c, pwh0[0], pwh0[1], pwh1[0], pwh1[1], pwh0[0] + 3.6, f"{ww.h_tc_ngoai:.2f}", color_mode, text_side=1, small_font=True)
    # 5. Cut-off wall depth h_ck at HL outer edge
    if ap.enabled and ap.l_sc_hl > 0 and ap.b_ck > 0 and ap.h_ck > 0:
        h_eff = max(ap.h_ck, ap.t_sc + ap.t_dem)
        pck0 = to_long((geom.x_apron_hl_end, geom.z_sc_hl_end - h_eff))
        pck1 = to_long((geom.x_apron_hl_end, geom.z_sc_hl_end))
        x_ck_dim = to_long((geom.x_riprap_hl_end, 0.0))[0] + 3.5
        _draw_dim_v_mm(c, pck0[0], pck0[1], pck1[0], pck1[1], x_ck_dim, f"{h_eff:.2f}", color_mode, text_side=1, small_font=True)

    # View 1 Title (3.0 mm bold underlined — matching BẢN VẼ MẪU.dwg)
    th_cfg = load_cad_style_profile()["text_heights_paper_mm"]
    title_h = float(th_cfg["view_title"])
    title_ul = bool(th_cfg.get("view_title_underline", True))
    title_rgb = _aci_to_rgb(int(th_cfg["view_title_aci"]), color_mode)
    _draw_scaled_text(
        c,
        f"MẶT CẮT DỌC CỐNG (TL 1:{S})",
        0.5 * (layout.long_box_mm[0] + layout.long_box_mm[2]),
        layout.long_box_mm[3] - 2.2,
        title_h,
        width_factor=0.90,
        bold=True,
        underline=title_ul,
        rgb=title_rgb,
    )

    # =========================================================================
    # VIEW 2: MẶT BẰNG CỐNG
    # =========================================================================
    pg = geom.plan

    def to_plan(pt: Point2D) -> Point2D:
        return (
            layout.plan_ox_mm + pt[0] * mm_per_m,
            layout.plan_oy_mm + pt[1] * mm_per_m,
        )

    def poly_plan(pts: Iterable[Point2D]) -> list[Point2D]:
        return [to_plan(p) for p in pts]

    # Road lines
    _set_layer_style(c, "TIM_DUONG", color_mode)
    r0, r1 = to_plan(pg.road_centerline[0]), to_plan(pg.road_centerline[1])
    c.line(r0[0] * mm, r0[1] * mm, r1[0] * mm, r1[1] * mm)
    # Culvert axis
    ca0, ca1 = to_plan((pg.x_min, 0.0)), to_plan((pg.x_max, 0.0))
    c.line(ca0[0] * mm, ca0[1] * mm, ca1[0] * mm, ca1[1] * mm)

    _set_layer_style(c, "NEN_DUONG", color_mode, override_dash=[2.0, 1.2])
    for l1, l2 in pg.road_edge_lines:
        p1, p2 = to_plan(l1), to_plan(l2)
        c.line(p1[0] * mm, p1[1] * mm, p2[0] * mm, p2[1] * mm)
    _set_layer_style(c, "NEN_DUONG", color_mode)
    for l1, l2 in pg.road_shoulder_lines:
        p1, p2 = to_plan(l1), to_plan(l2)
        c.line(p1[0] * mm, p1[1] * mm, p2[0] * mm, p2[1] * mm)
    _set_layer_style(c, "DAT_TU_NHIEN", color_mode)
    for l1, l2 in pg.road_toe_lines:
        p1, p2 = to_plan(l1), to_plan(l2)
        c.line(p1[0] * mm, p1[1] * mm, p2[0] * mm, p2[1] * mm)

    # Riprap & Aprons
    for rr_p in pg.riprap_polys:
        rr_mm = poly_plan(rr_p)
        _draw_hatched_polygon_mm(c, rr_mm, spacing_mm=2.2, angle_deg=135, color_mode=color_mode)
        _set_layer_style(c, "LOP_DEM_GIACO", color_mode)
        _draw_polyline_mm(c, rr_mm, closed=True)
    for ap_p in pg.apron_polys:
        _set_layer_style(c, "SAN_CONG", color_mode)
        _draw_polyline_mm(c, poly_plan(ap_p), closed=True)
    _set_layer_style(c, "SAN_CONG", color_mode, override_dash=[1.8, 1.0])
    for ck_p in pg.cutoff_polys:
        _draw_polyline_mm(c, poly_plan(ck_p), closed=True)

    # Barrel outer & inner hidden walls
    _set_layer_style(c, "CONG_BETONG", color_mode)
    _draw_polyline_mm(c, poly_plan(pg.barrel_outer), closed=True)
    _set_layer_style(c, "CONG_BETONG", color_mode, override_dash=[2.0, 1.2], override_lw=0.20)
    for h1, h2 in pg.barrel_hidden_lines:
        p1, p2 = to_plan(h1), to_plan(h2)
        c.line(p1[0] * mm, p1[1] * mm, p2[0] * mm, p2[1] * mm)

    # Headwalls & Wingwalls in plan
    _set_layer_style(c, "TUONG_DAU_CANH", color_mode)
    if pg.headwall_tl:
        _draw_polyline_mm(c, poly_plan(pg.headwall_tl), closed=True)
    if pg.headwall_hl:
        _draw_polyline_mm(c, poly_plan(pg.headwall_hl), closed=True)
    for ww_p in pg.wingwall_polys:
        _draw_polyline_mm(c, poly_plan(ww_p), closed=True)

    # Flow direction arrow
    _set_layer_style(c, "CAO_DO", color_mode)
    fa1 = to_plan((pg.x_min + 0.5, 0.0))
    fa2 = to_plan((pg.x_min + 3.2, 0.0))
    c.line(fa1[0] * mm, fa1[1] * mm, fa2[0] * mm, fa2[1] * mm)
    _draw_polyline_mm(c, [(fa2[0] - 1.6, fa2[1] + 0.7), fa2, (fa2[0] - 1.6, fa2[1] - 0.7)], closed=False)
    _draw_scaled_text(c, "DÒNG CHẢY", 0.5 * (fa1[0] + fa2[0]), fa1[1] + 1.5, 1.45, rgb=_aci_to_rgb(6, color_mode))

    # =========================================================================
    # FULL DIMENSION CHAINS ON PLAN VIEW (Mặt bằng)
    # =========================================================================
    b_half = sec.total_outer_width / 2.0
    half_hw = b_half + hw.e_vai

    # Top horizontal dims on Plan: road widths B_trai, B_phai
    y_p_top = to_plan((0.0, pg.y_max))[1] + 2.4
    pr_l = to_plan((-geom.b_trai_eff, pg.y_max))
    pr_c = to_plan((0.0, pg.y_max))
    pr_r = to_plan((geom.b_phai_eff, pg.y_max))
    _draw_dim_h_mm(c, pr_l[0], pr_l[1], pr_c[0], pr_c[1], y_p_top, f"{geom.b_trai_eff:.2f}", color_mode)
    _draw_dim_h_mm(c, pr_c[0], pr_c[1], pr_r[0], pr_r[1], y_p_top, f"{geom.b_phai_eff:.2f}", color_mode)

    # Bottom horizontal dims on Plan — 3 full tiers matching Longitudinal Section
    y_p_b1 = to_plan((0.0, pg.y_min))[1] - 3.4
    y_p_b2 = y_p_b1 - 4.2
    y_p_b3 = y_p_b2 - 4.2

    # Culvert center mark & eccentricity dim on Plan if shifted from road centerline
    if abs(geom.dx_cong) >= 0.05:
        _set_layer_style(c, "TIM_DUONG", color_mode)
        pcm0 = to_plan((geom.x_barrel_mid, -b_half - 1.0))
        pcm1 = to_plan((geom.x_barrel_mid, b_half + 1.0))
        c.line(pcm0[0] * mm, pcm0[1] * mm, pcm1[0] * mm, pcm1[1] * mm)
        pe_p0 = to_plan((0.0, b_half + 0.5))
        pe_p1 = to_plan((geom.x_barrel_mid, b_half + 0.5))
        _draw_dim_h_mm(c, pe_p0[0], pe_p0[1], pe_p1[0], pe_p1[1], to_plan((0.0, b_half))[1] + 4.2, f"e={abs(geom.dx_cong):.2f}", color_mode, small_font=True)

    p_pl = to_plan((geom.x_barrel_tl, -b_half))
    p_pc = to_plan((geom.x_barrel_mid, -b_half))
    p_pr = to_plan((geom.x_barrel_hl, -b_half))
    _draw_dim_h_mm(c, p_pl[0], p_pl[1], p_pc[0], p_pc[1], y_p_b1, f"{geom.l_tl:.2f}", color_mode)
    _draw_dim_h_mm(c, p_pc[0], p_pc[1], p_pr[0], p_pr[1], y_p_b1, f"{geom.l_hl:.2f}", color_mode)

    if hw.has_tl:
        phw_pl = to_plan((geom.x_hw_tl_out, -half_hw))
        _draw_dim_h_mm(
            c, phw_pl[0], phw_pl[1], p_pl[0], p_pl[1], y_p_b1, f"{hw.t_td:.2f}", color_mode,
            text_dy_extra=1.65, small_font=True,
        )
    if hw.has_hl:
        phw_pr = to_plan((geom.x_hw_hl_out, -half_hw))
        _draw_dim_h_mm(
            c, p_pr[0], p_pr[1], phw_pr[0], phw_pr[1], y_p_b1, f"{hw.t_td:.2f}", color_mode,
            text_dy_extra=1.65, small_font=True,
        )
    if ap.enabled and ap.l_sc_tl > 0:
        pa_l0 = to_plan((geom.x_apron_tl_end, -geom.y_apron_tl_end))
        pa_l1 = to_plan((geom.x_hw_tl_out, -b_half))
        _draw_dim_h_mm(c, pa_l0[0], pa_l0[1], pa_l1[0], pa_l1[1], y_p_b1, f"{ap.l_sc_tl:.2f}", color_mode)
    if ap.enabled and ap.l_sc_hl > 0:
        pa_r0 = to_plan((geom.x_hw_hl_out, -b_half))
        pa_r1 = to_plan((geom.x_apron_hl_end, -geom.y_apron_hl_end))
        _draw_dim_h_mm(c, pa_r0[0], pa_r0[1], pa_r1[0], pa_r1[1], y_p_b1, f"{ap.l_sc_hl:.2f}", color_mode)
    if ap.enabled and ap.l_gc_tl > 0:
        pg_l0 = to_plan((geom.x_riprap_tl_end, -geom.y_apron_tl_end))
        pg_l1 = to_plan((geom.x_apron_tl_end, -geom.y_apron_tl_end))
        _draw_dim_h_mm(c, pg_l0[0], pg_l0[1], pg_l1[0], pg_l1[1], y_p_b1, f"{ap.l_gc_tl:.2f}", color_mode)
    if ap.enabled and ap.l_gc_hl > 0:
        pg_r0 = to_plan((geom.x_apron_hl_end, -geom.y_apron_hl_end))
        pg_r1 = to_plan((geom.x_riprap_hl_end, -geom.y_apron_hl_end))
        _draw_dim_h_mm(c, pg_r0[0], pg_r0[1], pg_r1[0], pg_r1[1], y_p_b1, f"{ap.l_gc_hl:.2f}", color_mode)

    # Tier 2: Wingwalls L_tc + Total barrel length
    if ww.has_tl:
        pw_l0 = to_plan((geom.x_ww_tl_end, -geom.y_ww_tl_outer))
        pw_l1 = to_plan((geom.x_hw_tl_out, -b_half))
        _draw_dim_h_mm(c, pw_l0[0], pw_l0[1], pw_l1[0], pw_l1[1], y_p_b2, f"L_tc={ww.l_tc_tl:.2f}", color_mode)
    _draw_dim_h_mm(c, p_pl[0], p_pl[1], p_pr[0], p_pr[1], y_p_b2, f"L_thân={geom.l_total:.2f}", color_mode)
    if ww.has_hl:
        pw_r0 = to_plan((geom.x_hw_hl_out, -b_half))
        pw_r1 = to_plan((geom.x_ww_hl_end, -geom.y_ww_hl_outer))
        _draw_dim_h_mm(c, pw_r0[0], pw_r0[1], pw_r1[0], pw_r1[1], y_p_b2, f"L_tc={ww.eff_l_hl:.2f}", color_mode)

    # Tier 3: Total overall length on Plan
    po_l = to_plan((geom.x_outer_min, -geom.y_apron_tl_end))
    po_r = to_plan((geom.x_outer_max, -geom.y_apron_hl_end))
    _draw_dim_h_mm(c, po_l[0], po_l[1], po_r[0], po_r[1], y_p_b3, f"L_tổng={geom.x_outer_max - geom.x_outer_min:.2f}", color_mode)

    # Vertical (Y-width) dimensions on Plan View:
    # 1. Culvert outer width B_tong inside barrel near culvert center
    x_bm = geom.x_barrel_mid + min(2.2, geom.l_hl * 0.3)
    pb_b1 = to_plan((x_bm, -b_half))
    pb_b2 = to_plan((x_bm, b_half))
    _draw_dim_v_mm(c, pb_b1[0], pb_b1[1], pb_b2[0], pb_b2[1], pb_b1[0], f"B={sec.total_outer_width:.2f}", color_mode, text_side=1, small_font=True)

    # 2. Headwall total width B_td at TL
    if hw.has_tl:
        phw_y1 = to_plan((geom.x_barrel_tl, -half_hw))
        phw_y2 = to_plan((geom.x_barrel_tl, half_hw))
        _draw_dim_v_mm(c, phw_y1[0], phw_y1[1], phw_y2[0], phw_y2[1], phw_y1[0] + 3.2, f"B_tđ={2 * half_hw:.2f}", color_mode, text_side=1, small_font=True)

    # 3. Left outer vertical dims: Apron/Riprap width B_sc_TL & Wingwall span B_tc_TL
    x_pl_1 = to_plan((geom.x_outer_min, 0.0))[0] - 3.8
    x_pl_2 = x_pl_1 - 4.4
    has_ap_tl = ap.enabled and (ap.l_sc_tl > 0 or ap.l_gc_tl > 0)
    if has_ap_tl:
        p_al1 = to_plan((geom.x_outer_min, -geom.y_apron_tl_end))
        p_al2 = to_plan((geom.x_outer_min, geom.y_apron_tl_end))
        _draw_dim_v_mm(c, p_al1[0], p_al1[1], p_al2[0], p_al2[1], x_pl_1, f"{2 * geom.y_apron_tl_end:.2f}", color_mode, text_side=-1, small_font=True)
    if ww.has_tl:
        p_wl1 = to_plan((geom.x_ww_tl_end, -geom.y_ww_tl_outer))
        p_wl2 = to_plan((geom.x_ww_tl_end, geom.y_ww_tl_outer))
        _draw_dim_v_mm(c, p_wl1[0], p_wl1[1], p_wl2[0], p_wl2[1], x_pl_2 if has_ap_tl else x_pl_1, f"{2 * geom.y_ww_tl_outer:.2f}", color_mode, text_side=-1, small_font=True)
        ang_pt = to_plan((0.5 * (geom.x_hw_tl_out + geom.x_ww_tl_end), geom.y_ww_tl_outer + 0.65))
        _draw_scaled_text(c, f"α={ww.goc_loe:g}° (t={ww.t_tc:.2f})", ang_pt[0], ang_pt[1], 1.45, width_factor=0.86, rgb=_aci_to_rgb(4, color_mode))

    # 4. Right outer vertical dims: Apron/Riprap width B_sc_HL & Wingwall span B_tc_HL
    x_pr_1 = to_plan((geom.x_outer_max, 0.0))[0] + 3.8
    x_pr_2 = x_pr_1 + 4.4
    has_ap_hl = ap.enabled and (ap.l_sc_hl > 0 or ap.l_gc_hl > 0)
    if has_ap_hl:
        p_ar1 = to_plan((geom.x_outer_max, -geom.y_apron_hl_end))
        p_ar2 = to_plan((geom.x_outer_max, geom.y_apron_hl_end))
        _draw_dim_v_mm(c, p_ar1[0], p_ar1[1], p_ar2[0], p_ar2[1], x_pr_1, f"{2 * geom.y_apron_hl_end:.2f}", color_mode, text_side=1, small_font=True)
    if ww.has_hl:
        p_wr1 = to_plan((geom.x_ww_hl_end, -geom.y_ww_hl_outer))
        p_wr2 = to_plan((geom.x_ww_hl_end, geom.y_ww_hl_outer))
        _draw_dim_v_mm(c, p_wr1[0], p_wr1[1], p_wr2[0], p_wr2[1], x_pr_2 if has_ap_hl else x_pr_1, f"{2 * geom.y_ww_hl_outer:.2f}", color_mode, text_side=1, small_font=True)
        ang_pt = to_plan((0.5 * (geom.x_hw_hl_out + geom.x_ww_hl_end), geom.y_ww_hl_outer + 0.65))
        _draw_scaled_text(c, f"α={ww.goc_loe:g}° (t={ww.t_tc:.2f})", ang_pt[0], ang_pt[1], 1.45, width_factor=0.86, rgb=_aci_to_rgb(4, color_mode))

    # View 2 Title (3.0 mm bold underlined — placed cleanly above Plan top road dims)
    plan_title_y = max(layout.plan_box_mm[3] - 2.2, y_p_top + 6.8)
    _draw_scaled_text(
        c,
        f"MẶT BẰNG CỐNG (TL 1:{S})",
        0.5 * (layout.plan_box_mm[0] + layout.plan_box_mm[2]),
        plan_title_y,
        title_h,
        width_factor=0.90,
        bold=True,
        underline=title_ul,
        rgb=title_rgb,
    )

    # =========================================================================
    # VIEW 3: MẶT CẮT NGANG THÂN CỐNG
    # =========================================================================
    cs = geom.cross_section

    def to_cs(pt: Point2D) -> Point2D:
        return (
            layout.cs_ox_mm + pt[0] * cs_mm_per_m,
            layout.cs_oy_mm + (pt[1] - layout.cs_z_ref) * cs_mm_per_m,
        )

    def poly_cs(pts: Iterable[Point2D]) -> list[Point2D]:
        return [to_cs(p) for p in pts]

    # Bedding
    if cs.bedding_box:
        bed_cs_mm = poly_cs(cs.bedding_box)
        _draw_hatched_polygon_mm(c, bed_cs_mm, spacing_mm=2.0, angle_deg=135, color_mode=color_mode)
        _set_layer_style(c, "LOP_DEM_GIACO", color_mode)
        _draw_polyline_mm(c, bed_cs_mm, closed=True)

    # Concrete outer box with chamfered cell holes
    cs_outer_mm = poly_cs(cs.outer_box)
    cs_cells_mm = [poly_cs(cell) for cell in cs.cell_openings]
    _draw_hatched_polygon_mm(
        c, cs_outer_mm, holes_mm=cs_cells_mm, spacing_mm=1.8, angle_deg=45, color_mode=color_mode, fill_tint=tint_bt
    )
    _set_layer_style(c, "CONG_BETONG", color_mode)
    _draw_polyline_mm(c, cs_outer_mm, closed=True)
    for cell_mm in cs_cells_mm:
        _draw_polyline_mm(c, cell_mm, closed=True)

    # Symmetry axis
    _set_layer_style(c, "TIM_DUONG", color_mode)
    s0, s1 = to_cs((0.0, cs.z_min - 0.35)), to_cs((0.0, cs.z_max + 0.35))
    c.line(s0[0] * mm, s0[1] * mm, s1[0] * mm, s1[1] * mm)

    # Cross-section dimensions
    sec = project.section
    half_b = sec.total_outer_width / 2.0
    z0 = cs.z_base_invert
    pt_tl = to_cs((-half_b, cs.z_max))
    pt_tr = to_cs((half_b, cs.z_max))
    _draw_dim_h_mm(c, pt_tl[0], pt_tl[1], pt_tr[0], pt_tr[1], pt_tl[1] + 5.2, f"B={sec.total_outer_width:.2f}", color_mode)

    # Cell inner B0 dims
    u_cur = -half_b + sec.t_vach_ngoai
    for _ in range(sec.so_cua):
        c1 = to_cs((u_cur, z0 + sec.h0 * 0.5))
        c2 = to_cs((u_cur + sec.b0, z0 + sec.h0 * 0.5))
        _draw_dim_h_mm(c, c1[0], c1[1], c2[0], c2[1], c1[1], f"{sec.b0:.2f}", color_mode)
        u_cur += sec.b0 + sec.t_vach_giua

    pt_bl = to_cs((-half_b, z0 - sec.t_day))
    _draw_dim_v_mm(c, pt_bl[0], pt_bl[1], pt_tl[0], pt_tl[1], pt_bl[0] - 5.5, f"H={sec.total_outer_height:.2f}", color_mode)
    pt_ir0 = to_cs((half_b, z0))
    pt_ir1 = to_cs((half_b, z0 + sec.h0))
    _draw_dim_v_mm(c, pt_ir0[0], pt_ir0[1], pt_ir1[0], pt_ir1[1], pt_ir0[0] + 5.2, f"H0={sec.h0:.2f}", color_mode)

    # Chamfer callouts right inside the first cell's top/bottom haunches
    ctx, cty, cdx, cdy = sec.effective_chamfers()
    u_first_l = -half_b + sec.t_vach_ngoai
    if ctx > 1e-4 and cty > 1e-4:
        p_ch_t = to_cs((u_first_l + ctx * 0.55, z0 + sec.h0 - cty * 0.55))
        _draw_scaled_text(
            c, f"Vát {ctx:.2f}×{cty:.2f}", p_ch_t[0] + 5.8, p_ch_t[1] - 1.4, 1.35,
            width_factor=0.86, align="left", rgb=_aci_to_rgb(4, color_mode),
        )
        _set_layer_style(c, "KICH_THUOC", color_mode)
        c.line(p_ch_t[0] * mm, p_ch_t[1] * mm, (p_ch_t[0] + 5.2) * mm, (p_ch_t[1] - 1.4) * mm)
    if not sec.vat_doi_xung and cdx > 1e-4 and cdy > 1e-4:
        p_ch_b = to_cs((u_first_l + cdx * 0.55, z0 + cdy * 0.55))
        _draw_scaled_text(
            c, f"Vát {cdx:.2f}×{cdy:.2f}", p_ch_b[0] + 5.8, p_ch_b[1] + 1.4, 1.35,
            width_factor=0.86, align="left", rgb=_aci_to_rgb(4, color_mode),
        )
        _set_layer_style(c, "KICH_THUOC", color_mode)
        c.line(p_ch_b[0] * mm, p_ch_b[1] * mm, (p_ch_b[0] + 5.2) * mm, (p_ch_b[1] + 1.4) * mm)

    note_cs = (
        f"Nắp={sec.t_nap:.2f} | Đáy={sec.t_day:.2f} | Vách={sec.t_vach_ngoai:.2f} | "
        f"Vát: {sec.chamfer_label()} | Đệm={sec.t_dem_than:.2f}m"
    )
    box_w_cs = layout.cs_box_mm[2] - layout.cs_box_mm[0] - 4.0
    wf_note = min(1.0, box_w_cs / max(measure_text_width_mm(note_cs, 1.55, False), 1e-6))
    _draw_scaled_text(
        c,
        note_cs,
        0.5 * (layout.cs_box_mm[0] + layout.cs_box_mm[2]),
        layout.cs_box_mm[1] + 2.5,
        1.55,
        width_factor=wf_note,
        rgb=lbl_rgb,
    )

    # View 3 Title (3.0 mm bold underlined — matching BẢN VẼ MẪU.dwg)
    cs_title_text = f"MẶT CẮT NGANG THÂN CỐNG (TL 1:{cs_S})"
    cs_box_w = layout.cs_box_mm[2] - layout.cs_box_mm[0] - 2.0
    cs_wf = min(0.90, cs_box_w / max(measure_text_width_mm(cs_title_text, title_h, True), 1e-6))
    _draw_scaled_text(
        c,
        cs_title_text,
        0.5 * (layout.cs_box_mm[0] + layout.cs_box_mm[2]),
        layout.cs_box_mm[3] - 2.2,
        title_h,
        width_factor=cs_wf,
        bold=True,
        underline=title_ul,
        rgb=title_rgb,
    )

    # =========================================================================
    # VIEW 4: BẢNG THÔNG SỐ KHẢO SÁT
    # =========================================================================
    _draw_survey_table_pdf(c, project, geom, color_mode)


def export_pdf(
    project: CulvertProject,
    geom: CulvertGeometry | None = None,
    output_path: str | Path | None = None,
    color_mode: ColorMode = "monochrome",
    template_path: str | Path | None = None,
) -> bytes:
    """Xuất 1 trang PDF vector khổ A3 ngang (420x297 mm)."""
    if geom is None:
        geom = compute_geometry(project)
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(A3_WIDTH_MM * mm, A3_HEIGHT_MM * mm))
    c.setTitle(f"CulvertCAD Pro - {project.info.ly_trinh}")
    c.setAuthor("CulvertCAD Pro")
    _draw_page(c, project, geom, color_mode=color_mode, template_path=template_path)
    c.showPage()
    c.save()
    pdf_bytes = buf.getvalue()
    if output_path is not None:
        Path(output_path).write_bytes(pdf_bytes)
    return pdf_bytes


def export_batch_pdf(
    projects: list[CulvertProject],
    output_path: str | Path | None = None,
    color_mode: ColorMode = "monochrome",
    template_path: str | Path | None = None,
) -> bytes:
    """Xuất tệp PDF nhiều trang A3 (mỗi cống 1 trang A3 ngang chuẩn)."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(A3_WIDTH_MM * mm, A3_HEIGHT_MM * mm))
    c.setTitle("CulvertCAD Pro - Hồ sơ cống hiện trạng toàn tuyến")
    c.setAuthor("CulvertCAD Pro")
    for proj in projects:
        geom = compute_geometry(proj)
        _draw_page(c, proj, geom, color_mode=color_mode, template_path=template_path)
        c.showPage()
    c.save()
    pdf_bytes = buf.getvalue()
    if output_path is not None:
        Path(output_path).write_bytes(pdf_bytes)
    return pdf_bytes
