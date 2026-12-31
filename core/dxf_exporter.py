"""AutoCAD DXF exporter for CulvertCAD Pro using ezdxf.

Generates clean AC1024 (AutoCAD 2010+) DXF files with:
- Full engineering layer table & linetypes (Section 6)
- Unicode Arial text styles
- Scale-aware DimStyle (1:S and detail cross-section scale)
- Standard A3 Title Block (KHUNG_TEN_A3) embedded from templates/KHUNG TÊN MẪU.dxf
  (preserving TDIC logo HATCH geometry & exact 420x297 mm borders)
- All 3 engineering views (Longitudinal, Plan, Cross-Section) + Survey Table
- Single culvert export and horizontal batch export (spaced 10 m apart)
"""

from __future__ import annotations

import io
import math
from pathlib import Path
from typing import Iterable

import ezdxf
from ezdxf.enums import TextEntityAlignment

from core.cad_style import load_cad_style_profile
from core.ctb_parser import get_ctb_pen, mm_to_dxf_lineweight
from core.geometry import CulvertGeometry, Point2D, Polygon2D, compute_geometry
from core.logo_utils import compute_centered_logo_rect, ensure_logo_png_file
from core.models import CulvertProject
from core.titleblock_spec import (
    A3_HEIGHT_MM,
    A3_WIDTH_MM,
    BORDER_X0,
    BORDER_X1,
    BORDER_Y0,
    BORDER_Y1,
    GRID_LINES,
    HEAVY_BORDER_LINES,
    HEAVY_BORDER_RECTS,
    LOGO_BOX_MM,
    TB_TOP_Y,
    TEMPLATE_SHIFT_DX,
    TEMPLATE_SHIFT_DY,
    TitleBlockTextItem,
    build_titleblock_texts,
    extract_logo_shapes,
    resolve_template_path,
)

def _get_layer_specs() -> list[tuple[str, int, str, int, bool]]:
    """Build layer specifications from cad_style_profile.json with lineweights driven by core/ctb_profile.json."""
    prof = load_cad_style_profile()
    specs: list[tuple[str, int, str, int, bool]] = []
    for name, cfg in prof["layers"].items():
        aci = int(cfg["aci"])
        plot_flag = bool(cfg.get("plot", True))
        if not plot_flag:
            dxf_lw = 0
        else:
            pen = get_ctb_pen(aci)
            ctb_lw_mm = pen.get("lineweight_mm")
            dxf_lw = (
                mm_to_dxf_lineweight(ctb_lw_mm)
                if ctb_lw_mm is not None
                else int(cfg["dxf_lineweight"])
            )
        specs.append((name, aci, str(cfg["linetype"]), dxf_lw, plot_flag))
    return specs


def _setup_document() -> ezdxf.document.Drawing:
    """Create a fresh DXF R2010 document with layers, linetypes, and Arial Unicode styles."""
    prof = load_cad_style_profile()
    doc = ezdxf.new("R2010", setup=True)
    doc.header["$INSUNITS"] = 6  # Meters
    doc.header["$LTSCALE"] = 0.5
    doc.header["$MEASUREMENT"] = 1  # Metric

    # Ensure custom linetypes exist
    for lt_name, desc, pattern in [
        ("DASHED", "Dashed __ __ __", [0.6, 0.4, -0.2]),
        ("DASHDOT", "Dash dot __ . __ .", [0.8, 0.4, -0.15, 0.0, -0.15]),
        ("CENTER", "Center ____ _ ____ _", [1.2, 0.7, -0.15, 0.15, -0.15]),
    ]:
        if lt_name not in doc.linetypes:
            doc.linetypes.add(lt_name, pattern=pattern, description=desc)

    # Create layers from cad_style_profile.json (aligned with BẢN VẼ MẪU.dwg + TDIC-plot.ctb)
    for name, color, linetype, lw, plot_flag in _get_layer_specs():
        if name in doc.layers:
            lyr = doc.layers.get(name)
            lyr.dxf.color = color
            lyr.dxf.linetype = linetype
            lyr.dxf.lineweight = lw
        else:
            lyr = doc.layers.add(name, color=color, linetype=linetype)
            lyr.dxf.lineweight = lw
        if not plot_flag:
            lyr.dxf.plot = 0

    # Create Unicode Arial text styles (width factor tuned to match VNARIALN proportions)
    for st_name, st_cfg in prof["text_styles"].items():
        if st_name not in doc.styles:
            st = doc.styles.add(st_name, font=str(st_cfg["font"]))
            st.dxf.width = float(st_cfg.get("width_factor", 1.0))

    return doc


def _ensure_dimstyle(
    doc: ezdxf.document.Drawing,
    name: str,
    paper_scale: int,
    linear_factor: float = 1.0,
    is_detail: bool = False,
) -> str:
    """Create or reuse a scale-specific AutoCAD DimStyle matching BẢN VẼ MẪU.dwg."""
    if name in doc.dimstyles:
        return name
    ds_cfg = load_cad_style_profile()["dimstyle_paper_mm"]
    k = paper_scale / 1000.0  # meters per paper mm
    ds = doc.dimstyles.new(name)
    ds.dxf.dimtxt = float(ds_cfg["dimtxt"]) * k
    ds.dxf.dimasz = float(ds_cfg["dimasz"]) * k
    ds.dxf.dimexo = float(ds_cfg["dimexo_detail"] if is_detail else ds_cfg["dimexo"]) * k
    ds.dxf.dimexe = float(ds_cfg["dimexe"]) * k
    ds.dxf.dimgap = float(ds_cfg["dimgap"]) * k
    ds.dxf.dimdec = int(ds_cfg["dimdec"])
    ds.dxf.dimtad = int(ds_cfg["dimtad"])
    ds.dxf.dimtih = int(ds_cfg["dimtih"])
    ds.dxf.dimtoh = int(ds_cfg["dimtoh"])
    ds.dxf.dimtix = int(ds_cfg["dimtix"])
    ds.dxf.dimtofl = int(ds_cfg["dimtofl"])
    ds.dxf.dimclrd = int(ds_cfg["dimclrd"])  # ACI 8 (0.09 mm thin gray dim line)
    ds.dxf.dimclre = int(ds_cfg["dimclre"])  # ACI 8 (0.09 mm thin gray ext line)
    ds.dxf.dimclrt = int(ds_cfg["dimclrt"])  # ACI 4 (0.30 mm crisp cyan text)
    ds.dxf.dimtxsty = str(ds_cfg["dimtxsty"])
    ds.dxf.dimlfac = linear_factor
    ds.dxf.dimzin = int(ds_cfg["dimzin"])
    return name


def _add_tb_text_to_block(blk, item: TitleBlockTextItem) -> None:
    """Add one Unicode Arial TEXT entity into the A3 titleblock block (mm units)."""
    style = "ARIAL_BOLD" if item.bold else "ARIAL_UNI"
    layer = "KHUNG_LUOI"
    if item.align == "left":
        if item.valign == "bottom":
            align = TextEntityAlignment.BOTTOM_LEFT
        else:
            align = TextEntityAlignment.MIDDLE_LEFT
    elif item.align == "right":
        align = TextEntityAlignment.MIDDLE_RIGHT
    else:
        align = TextEntityAlignment.MIDDLE_CENTER

    txt = blk.add_text(
        item.text,
        dxfattribs={
            "layer": layer,
            "style": style,
            "height": item.height_mm,
            "width": max(0.45, min(1.5, item.width_factor)),
            "color": item.color_aci,
            "rotation": item.rotation_deg,
        },
    )
    txt.set_placement((item.x_mm, item.y_mm), align=align)

    if item.underline and item.rotation_deg == 0.0:
        from core.titleblock_spec import measure_text_width_mm

        w_mm = measure_text_width_mm(item.text, item.height_mm, item.bold) * item.width_factor
        y_ul = item.y_mm - item.height_mm * 0.65
        if item.align == "center":
            x_u0, x_u1 = item.x_mm - w_mm / 2.0, item.x_mm + w_mm / 2.0
        elif item.align == "left":
            x_u0, x_u1 = item.x_mm, item.x_mm + w_mm
        else:
            x_u0, x_u1 = item.x_mm - w_mm, item.x_mm
        blk.add_line(
            (x_u0, y_ul),
            (x_u1, y_ul),
            dxfattribs={"layer": layer, "color": item.color_aci},
        )


def build_titleblock_block(
    doc: ezdxf.document.Drawing,
    project: CulvertProject,
    block_name: str = "KHUNG_TEN_A3",
    template_path: str | Path | None = None,
    dxf_output_path: str | Path | None = None,
) -> str:
    """Xây dựng Block Khung tên A3 (420x297 mm) ưu tiên sao chép hình học từ KHUNG TÊN MẪU.dxf.

    Khi người dùng tải logo công ty mới: tự động ẩn logo TDIC gốc và chèn IMAGE logo mới
    vào đúng vùng LOGO_BOX_MM (giữ nguyên tỷ lệ, căn giữa, không đè đường kẻ ô).
    """
    if block_name in doc.blocks:
        doc.blocks.delete_block(block_name, safe=False)
    blk = doc.blocks.new(name=block_name)

    tb = project.titleblock
    tpl_path = resolve_template_path(template_path)
    used_template = False

    if tpl_path is not None:
        try:
            tpl_doc = ezdxf.readfile(str(tpl_path))
            tpl_msp = tpl_doc.modelspace()
            seen_lines: set[tuple[int, int, int, int]] = set()

            for ent in tpl_msp:
                etype = ent.dxftype()
                if etype == "LWPOLYLINE":
                    pts = [
                        (float(p[0]) + TEMPLATE_SHIFT_DX, float(p[1]) + TEMPLATE_SHIFT_DY)
                        for p in ent.get_points("xy")
                    ]
                    orig_layer = ent.dxf.layer if ent.dxf.hasattr("layer") else "sa"
                    cw = float(ent.dxf.get("const_width", 0.0))
                    if orig_layer.lower() == "defpoints":
                        target_layer = "Defpoints"
                        color = 7
                    else:
                        target_layer = "KHUNG_VIEN"
                        color = 1
                    poly = blk.add_lwpolyline(
                        pts,
                        close=bool(ent.closed),
                        dxfattribs={"layer": target_layer, "color": color},
                    )
                    if cw > 0:
                        poly.dxf.const_width = cw

                elif etype == "LINE":
                    p1 = (
                        float(ent.dxf.start.x) + TEMPLATE_SHIFT_DX,
                        float(ent.dxf.start.y) + TEMPLATE_SHIFT_DY,
                    )
                    p2 = (
                        float(ent.dxf.end.x) + TEMPLATE_SHIFT_DX,
                        float(ent.dxf.end.y) + TEMPLATE_SHIFT_DY,
                    )
                    # Deduplicate overlapping lines from the original template
                    key = (
                        round(min(p1[0], p2[0]) * 100),
                        round(min(p1[1], p2[1]) * 100),
                        round(max(p1[0], p2[0]) * 100),
                        round(max(p1[1], p2[1]) * 100),
                    )
                    if key in seen_lines:
                        continue
                    seen_lines.add(key)
                    blk.add_line(p1, p2, dxfattribs={"layer": "KHUNG_LUOI", "color": 3})

            # Embed default TDIC Logo SOLID hatches ONLY when no custom company logo is supplied
            if not tb.has_custom_logo:
                for logo_shape in extract_logo_shapes(str(tpl_path)):
                    hatch = blk.add_hatch(
                        color=logo_shape.color_aci,
                        dxfattribs={"layer": "KHUNG_LUOI"},
                    )
                    hatch.set_solid_fill(color=logo_shape.color_aci)
                    for contour in logo_shape.paths:
                        hatch.paths.add_polyline_path(contour, is_closed=True)

            used_template = True
        except Exception:
            used_template = False

    if not used_template:
        # Fallback Way 2: reconstruct exact A3 frame & 11-column grid from coordinates
        blk.add_lwpolyline(
            [(0.0, 0.0), (A3_WIDTH_MM, 0.0), (A3_WIDTH_MM, A3_HEIGHT_MM), (0.0, A3_HEIGHT_MM)],
            close=True,
            dxfattribs={"layer": "Defpoints", "color": 7},
        )
        for x0, y0, x1, y1 in HEAVY_BORDER_RECTS:
            p = blk.add_lwpolyline(
                [(x0, y0), (x1, y0), (x1, y1), (x0, y1)],
                close=True,
                dxfattribs={"layer": "KHUNG_VIEN", "color": 1},
            )
            p.dxf.const_width = 0.7
        for x0, y0, x1, y1 in HEAVY_BORDER_LINES:
            p = blk.add_lwpolyline(
                [(x0, y0), (x1, y1)],
                close=False,
                dxfattribs={"layer": "KHUNG_VIEN", "color": 1},
            )
            p.dxf.const_width = 0.7
        for x0, y0, x1, y1 in GRID_LINES:
            blk.add_line((x0, y0), (x1, y1), dxfattribs={"layer": "KHUNG_LUOI", "color": 3})

    # Insert custom company logo IMAGE inside LOGO_BOX_MM (strictly preserving aspect ratio)
    if tb.has_custom_logo:
        logo_info = ensure_logo_png_file(
            logo_b64=tb.company_logo_b64,
            logo_path=tb.company_logo_path,
            filename=tb.company_logo_filename,
            copy_next_to_dxf=Path(dxf_output_path) if dxf_output_path else None,
        )
        if logo_info is not None:
            png_path, w_px, h_px = logo_info
            lx, ly, lw, lh = compute_centered_logo_rect(LOGO_BOX_MM, w_px, h_px, pad_mm=0.35)
            ref_name = (
                png_path.name
                if dxf_output_path is not None
                else f"assets/logos/{png_path.name}"
            )
            img_def = doc.add_image_def(filename=ref_name, size_in_pixel=(w_px, h_px))
            blk.add_image(
                insert=(lx, ly),
                size_in_units=(lw, lh),
                image_def=img_def,
                rotation=0.0,
                dxfattribs={"layer": "KHUNG_LUOI"},
            )

    # Add Unicode Arial text items for all fields
    for item in build_titleblock_texts(project):
        _add_tb_text_to_block(blk, item)

    return block_name


# ---------------------------------------------------------------------------
# Coordinate mapping helpers & CAD drawing primitives
# ---------------------------------------------------------------------------
def _add_closed_poly(
    msp,
    pts: Polygon2D,
    layer: str,
    linetype: str | None = None,
    color: int | None = None,
) -> None:
    if len(pts) < 3:
        return
    attrs: dict = {"layer": layer}
    if linetype:
        attrs["linetype"] = linetype
    if color is not None:
        attrs["color"] = color
    msp.add_lwpolyline(pts, close=True, dxfattribs=attrs)


def _add_concrete_hatch(
    msp,
    outer: Polygon2D,
    holes: list[Polygon2D] | None = None,
    scale: float = 0.08,
    pattern: str = "AR-CONC",
) -> None:
    if len(outer) < 3:
        return
    hatch = msp.add_hatch(dxfattribs={"layer": "HATCH_BT"})
    hatch.set_pattern_fill(pattern, scale=scale)
    hatch.paths.add_polyline_path(outer, is_closed=True)
    if holes:
        for h in holes:
            if len(h) >= 3:
                hatch.paths.add_polyline_path(h, is_closed=True)


def _add_elevation_marker(
    msp,
    x: float,
    y: float,
    z_value: float,
    k: float,
    side: int = 1,  # +1 right, -1 left
    above: bool = True,
    prefix: str = "",
) -> None:
    """Vẽ ký hiệu cao độ khớp Block 'CD' trong BẢN VẼ MẪU.dwg (tam giác ±0.9x2.0 + vạch chân ±0.48 + chữ 1.8mm)."""
    cd_cfg = load_cad_style_profile()["symbols_paper_mm"]["elevation_cd"]
    h_tri = float(cd_cfg["triangle_height"]) * k
    hw_tri = float(cd_cfg["triangle_half_width"]) * k
    base_hw = float(cd_cfg["base_tick_half_width"]) * k
    shelf_len = float(cd_cfg["shelf_length"]) * k
    txt_h = float(cd_cfg["text_height"]) * k
    tri_aci = int(cd_cfg["triangle_aci"])
    txt_aci = int(cd_cfg["text_aci"])

    s_dir = 1.0 if above else -1.0
    # Horizontal base tick at exact elevation point (matching CD LWPOLYLINE ±0.48)
    msp.add_line((x - base_hw, y), (x + base_hw, y), dxfattribs={"layer": "CAO_DO", "color": 3})
    # Triangle tip at (x, y)
    p_tip = (x, y)
    p_l = (x - hw_tri, y + s_dir * h_tri)
    p_r = (x + hw_tri, y + s_dir * h_tri)
    msp.add_lwpolyline([p_tip, p_l, p_r, p_tip], dxfattribs={"layer": "CAO_DO", "color": tri_aci})
    # Leader horizontal shelf
    p_shelf_end = (x + side * shelf_len, y + s_dir * h_tri)
    msp.add_line((x, y + s_dir * h_tri), p_shelf_end, dxfattribs={"layer": "CAO_DO", "color": tri_aci})

    label = f"{prefix}{z_value:+.2f}" if z_value >= 0 else f"{prefix}{z_value:.2f}"
    tx = x + side * (shelf_len * 0.55)
    ty = y + s_dir * h_tri + (0.45 * k if above else -2.0 * k)
    t = msp.add_text(
        label,
        dxfattribs={
            "layer": "CAO_DO",
            "style": "ARIAL_UNI",
            "height": txt_h,
            "color": txt_aci,
        },
    )
    t.set_placement((tx, ty), align=TextEntityAlignment.BOTTOM_CENTER if above else TextEntityAlignment.TOP_CENTER)


def _add_slope_arrow(
    msp,
    p1: Point2D,
    p2: Point2D,
    slope_pct: float,
    k: float,
    label_prefix: str = "i",
) -> None:
    """Vẽ mũi tên chỉ hướng dốc khớp Block 'mx1' trong BẢN VẼ MẪU.dwg."""
    mx_cfg = load_cad_style_profile()["symbols_paper_mm"]["slope_arrow_mx1"]
    mx = 0.5 * (p1[0] + p2[0])
    my = 0.5 * (p1[1] + p2[1])
    dx = p2[0] - p1[0]
    dy = p2[1] - p1[1]
    L = math.hypot(dx, dy)
    if L < 1e-4:
        return
    ux, uy = dx / L, dy / L
    arr_len = min(L * 0.55, float(mx_cfg["max_length"]) * k)
    a1 = (mx - ux * arr_len / 2.0, my - uy * arr_len / 2.0)
    a2 = (mx + ux * arr_len / 2.0, my + uy * arr_len / 2.0)
    msp.add_line(a1, a2, dxfattribs={"layer": "CAO_DO"})
    tip = a2 if slope_pct >= 0 else a1
    sgn = 1.0 if slope_pct >= 0 else -1.0
    head_l = float(mx_cfg["barb_length"]) * k
    head_w = float(mx_cfg["barb_half_width"]) * k
    px, py = -uy, ux
    h1 = (tip[0] - sgn * ux * head_l + px * head_w, tip[1] - sgn * uy * head_l + py * head_w)
    h2 = (tip[0] - sgn * ux * head_l - px * head_w, tip[1] - sgn * uy * head_l - py * head_w)
    msp.add_lwpolyline([h1, tip, h2], dxfattribs={"layer": "CAO_DO"})

    txt = msp.add_text(
        f"{label_prefix}={abs(slope_pct):.2f}%",
        dxfattribs={"layer": "CAO_DO", "style": "ARIAL_UNI", "height": float(mx_cfg["text_height"]) * k},
    )
    txt.set_placement((mx, my + 0.9 * k), align=TextEntityAlignment.BOTTOM_CENTER)


def _add_linear_dim(
    msp,
    p1: Point2D,
    p2: Point2D,
    base: Point2D,
    dimstyle: str,
    angle: float = 0.0,
) -> None:
    """Thêm kích thước thẳng và render ngay để AutoCAD hiển thị chuẩn."""
    if math.hypot(p2[0] - p1[0], p2[1] - p1[1]) < 1e-4:
        return
    dim = msp.add_linear_dim(
        base=base,
        p1=p1,
        p2=p2,
        angle=angle,
        dimstyle=dimstyle,
        dxfattribs={"layer": "KICH_THUOC"},
    )
    dim.render()


def _draw_single_sheet_in_msp(
    doc: ezdxf.document.Drawing,
    project: CulvertProject,
    geom: CulvertGeometry,
    sheet_origin_m: Point2D,
    block_name: str,
    template_path: str | Path | None = None,
    dxf_output_path: str | Path | None = None,
) -> None:
    """Vẽ trọn vẹn 1 tờ bản vẽ A3 (Khung tên + 3 hình chiếu + Bảng thông số) vào Model Space."""
    msp = doc.modelspace()
    layout = geom.layout
    S = project.info.ty_le
    k = S / 1000.0  # meters per paper mm
    sx0, sy0 = sheet_origin_m

    def mm_to_m(x_mm: float, y_mm: float) -> Point2D:
        return (sx0 + x_mm * k, sy0 + y_mm * k)

    # 1. Build & insert Title Block KHUNG_TEN_A3
    build_titleblock_block(
        doc,
        project,
        block_name=block_name,
        template_path=template_path,
        dxf_output_path=dxf_output_path,
    )
    msp.add_blockref(
        block_name,
        insert=(sx0, sy0),
        dxfattribs={"layer": "KHUNG_VIEN", "xscale": k, "yscale": k, "zscale": 1.0},
    )

    dim_main = _ensure_dimstyle(doc, f"TL_1_{S}", paper_scale=S, linear_factor=1.0, is_detail=(S <= 50))
    cs_S = layout.cross_section_scale
    cs_ratio = S / cs_S  # model drawing scale multiplier for cross section
    dim_cs = _ensure_dimstyle(
        doc, f"TL_CS_1_{cs_S}_ON_{S}", paper_scale=S, linear_factor=cs_S / S, is_detail=True
    )
    th_cfg = load_cad_style_profile()["text_heights_paper_mm"]
    title_h_mm = float(th_cfg["view_title"])
    title_aci = int(th_cfg["view_title_aci"])
    title_ul_prefix = "%%U" if th_cfg.get("view_title_underline", True) else ""

    # =========================================================================
    # VIEW 1: MẶT CẮT DỌC CỐNG (Longitudinal Section)
    # =========================================================================
    lg = geom.longitudinal

    def to_long(pt: Point2D) -> Point2D:
        x_mm = layout.long_ox_mm + pt[0] * (1000.0 / S)
        y_mm = layout.long_oy_mm + (pt[1] - layout.long_z_ref) * (1000.0 / S)
        return mm_to_m(x_mm, y_mm)

    def poly_long(pts: Iterable[Point2D]) -> list[Point2D]:
        return [to_long(p) for p in pts]

    # Natural ground polyline + ground tick marks
    g_m = poly_long(lg.ground_polyline)
    msp.add_lwpolyline(g_m, dxfattribs={"layer": "DAT_TU_NHIEN"})
    # Ground hatch ticks every ~1.2 m
    tick_len = 2.0 * k
    for i in range(len(g_m) - 1):
        p0, p1 = g_m[i], g_m[i + 1]
        seg_l = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        n_ticks = max(1, int(seg_l / (5.0 * k)))
        for t_i in range(n_ticks):
            frac = (t_i + 0.5) / n_ticks
            gx = p0[0] + frac * (p1[0] - p0[0])
            gy = p0[1] + frac * (p1[1] - p0[1])
            msp.add_line(
                (gx, gy),
                (gx - tick_len * 0.6, gy - tick_len * 0.8),
                dxfattribs={"layer": "DAT_TU_NHIEN"},
            )

    # Road embankment polyline
    road_m = poly_long(lg.road_profile)
    msp.add_lwpolyline(road_m, dxfattribs={"layer": "NEN_DUONG"})
    # Small ticks at pavement edges
    for pm in lg.road_pavement_marks:
        p_top = to_long(pm)
        msp.add_line(
            p_top,
            (p_top[0], p_top[1] - 1.5 * k),
            dxfattribs={"layer": "NEN_DUONG"},
        )

    # Road centerline axis X = 0 (extend cleanly above top 2 road dim chains)
    cl_top = to_long((0.0, lg.z_max))
    cl_top = (cl_top[0], cl_top[1] + 13.5 * k)
    cl_bot = to_long((0.0, lg.z_min - 0.6))
    msp.add_line(cl_bot, cl_top, dxfattribs={"layer": "TIM_DUONG"})
    t_cl = msp.add_text(
        f"TIM ĐƯỜNG ({project.info.ly_trinh})",
        dxfattribs={"layer": "TIM_DUONG", "style": "ARIAL_BOLD", "height": 1.8 * k},
    )
    t_cl.set_placement((cl_top[0], cl_top[1] + 0.6 * k), align=TextEntityAlignment.BOTTOM_CENTER)

    # Bedding under barrel (AR-SAND hatch matching BẢN VẼ MẪU.dwg)
    if lg.bedding_barrel:
        bed_m = poly_long(lg.bedding_barrel)
        _add_closed_poly(msp, bed_m, "LOP_DEM_GIACO")
        _add_concrete_hatch(msp, bed_m, scale=0.06 * (S / 100.0), pattern="AR-SAND")

    # Barrel roof & base slabs + concrete hatch
    roof_m = poly_long(lg.roof_slab)
    base_m = poly_long(lg.base_slab)
    _add_closed_poly(msp, roof_m, "CONG_BETONG")
    _add_closed_poly(msp, base_m, "CONG_BETONG")
    _add_concrete_hatch(msp, roof_m, scale=0.05 * (S / 100.0))
    _add_concrete_hatch(msp, base_m, scale=0.05 * (S / 100.0))
    # Barrel vertical end closing lines
    msp.add_line(
        to_long((geom.x_barrel_tl, project.profile.z_day_tl)),
        to_long((geom.x_barrel_tl, project.profile.z_day_tl + project.section.h0)),
        dxfattribs={"layer": "CONG_BETONG"},
    )
    msp.add_line(
        to_long((geom.x_barrel_hl, project.profile.z_day_hl)),
        to_long((geom.x_barrel_hl, project.profile.z_day_hl + project.section.h0)),
        dxfattribs={"layer": "CONG_BETONG"},
    )
    # Culvert center axis if shifted from road centerline
    if abs(geom.dx_cong) >= 0.05:
        msp.add_line(
            to_long((geom.x_barrel_mid, project.profile.z_day_tim - project.section.t_day - 0.5)),
            to_long((geom.x_barrel_mid, geom.z_top_tim + 0.6)),
            dxfattribs={"layer": "TIM_DUONG"},
        )

    # Headwalls
    for hp in lg.headwall_tl_polys + lg.headwall_hl_polys:
        hp_m = poly_long(hp)
        _add_closed_poly(msp, hp_m, "TUONG_DAU_CANH")
        _add_concrete_hatch(msp, hp_m, scale=0.05 * (S / 100.0))
    for h1, h2 in lg.headwall_hidden_lines:
        msp.add_line(
            to_long(h1),
            to_long(h2),
            dxfattribs={"layer": "TUONG_DAU_CANH", "linetype": "DASHED"},
        )

    # Wingwalls
    for ww_p in (lg.wingwall_tl_poly, lg.wingwall_hl_poly):
        if ww_p:
            _add_closed_poly(msp, poly_long(ww_p), "TUONG_DAU_CANH")

    # Aprons, cut-off walls, bedding, riprap
    for ap_p in (lg.apron_tl_poly, lg.apron_hl_poly, lg.cutoff_tl_poly, lg.cutoff_hl_poly):
        if ap_p:
            ap_m = poly_long(ap_p)
            _add_closed_poly(msp, ap_m, "SAN_CONG")
            _add_concrete_hatch(msp, ap_m, scale=0.04 * (S / 100.0), pattern="ANSI31")
    for bed_p in (lg.apron_tl_bedding, lg.apron_hl_bedding):
        if bed_p:
            _add_closed_poly(msp, poly_long(bed_p), "LOP_DEM_GIACO")
    for rr_p in (lg.riprap_tl_poly, lg.riprap_hl_poly):
        if rr_p:
            rr_m = poly_long(rr_p)
            _add_closed_poly(msp, rr_m, "LOP_DEM_GIACO")
            _add_concrete_hatch(msp, rr_m, scale=0.06 * (S / 100.0), pattern="GRAVEL")

    # Elevation markers (Cao độ tim, vai, đáy TL/Tim/HL)
    _add_elevation_marker(msp, *to_long((0.0, project.road.z_tim)), project.road.z_tim, k, side=1, above=True)
    _add_elevation_marker(msp, *to_long((-geom.b_trai_eff, project.road.z_vai_trai)), project.road.z_vai_trai, k, side=-1, above=True)
    _, _, _, z_vai_p, _ = project.road.effective_right()
    _add_elevation_marker(msp, *to_long((geom.b_phai_eff, z_vai_p)), z_vai_p, k, side=1, above=True)
    _add_elevation_marker(msp, *to_long((geom.x_barrel_tl, project.profile.z_day_tl)), project.profile.z_day_tl, k, side=-1, above=True)
    _add_elevation_marker(msp, *to_long((geom.x_barrel_mid, project.profile.z_day_tim)), project.profile.z_day_tim, k, side=1, above=True)
    _add_elevation_marker(msp, *to_long((geom.x_barrel_hl, project.profile.z_day_hl)), project.profile.z_day_hl, k, side=1, above=True)

    # Slope arrows inside barrel
    z_mid_1 = 0.5 * (project.profile.z_day_tl + project.profile.z_day_tim) + project.section.h0 * 0.55
    z_mid_2 = 0.5 * (project.profile.z_day_tim + project.profile.z_day_hl) + project.section.h0 * 0.55
    _add_slope_arrow(
        msp,
        to_long((geom.x_barrel_mid - geom.l_tl * 0.85, z_mid_1)),
        to_long((geom.x_barrel_mid - geom.l_tl * 0.15, z_mid_1)),
        geom.i1_pct,
        k,
        "i1",
    )
    _add_slope_arrow(
        msp,
        to_long((geom.x_barrel_mid + geom.l_hl * 0.15, z_mid_2)),
        to_long((geom.x_barrel_mid + geom.l_hl * 0.85, z_mid_2)),
        geom.i2_pct,
        k,
        "i2",
    )

    # Upstream / Downstream labels
    t_tl = msp.add_text("THƯỢNG LƯU", dxfattribs={"layer": "GHI_CHU", "style": "ARIAL_BOLD", "height": 2.0 * k})
    t_tl.set_placement(
        mm_to_m(layout.long_box_mm[0] + 2.0, layout.long_oy_mm + (lg.z_max - layout.long_z_ref) * (1000.0 / S) - 2.0),
        align=TextEntityAlignment.MIDDLE_LEFT,
    )
    t_hl = msp.add_text("HẠ LƯU", dxfattribs={"layer": "GHI_CHU", "style": "ARIAL_BOLD", "height": 2.0 * k})
    t_hl.set_placement(
        mm_to_m(layout.long_box_mm[2] - 2.0, layout.long_oy_mm + (lg.z_max - layout.long_z_ref) * (1000.0 / S) - 2.0),
        align=TextEntityAlignment.MIDDLE_RIGHT,
    )

    # =========================================================================
    # FULL DIMENSION CHAINS ON LONGITUDINAL SECTION (Mặt cắt dọc)
    # =========================================================================
    hw = project.headwall
    ww = project.wingwall
    ap = project.apron
    sec = project.section
    prof = project.profile

    # Top horizontal dims: B_trai, B_phai, and total road width B_nen
    y_dim_road_1 = to_long((0.0, project.road.z_tim))[1] + 4.4 * k
    y_dim_road_2 = y_dim_road_1 + 4.2 * k
    _add_linear_dim(
        msp,
        to_long((-geom.b_trai_eff, project.road.z_vai_trai)),
        to_long((0.0, project.road.z_tim)),
        (to_long((-geom.b_trai_eff / 2.0, 0.0))[0], y_dim_road_1),
        dim_main,
    )
    _add_linear_dim(
        msp,
        to_long((0.0, project.road.z_tim)),
        to_long((geom.b_phai_eff, z_vai_p)),
        (to_long((geom.b_phai_eff / 2.0, 0.0))[0], y_dim_road_1),
        dim_main,
    )
    _add_linear_dim(
        msp,
        to_long((-geom.b_trai_eff, project.road.z_vai_trai)),
        to_long((geom.b_phai_eff, z_vai_p)),
        (to_long((0.0, 0.0))[0], y_dim_road_2),
        dim_main,
    )

    # Bottom horizontal dims — 3 clean tiers:
    # Tier 1: L_gc_TL | L_sc_TL | t_td_TL | L_TL | L_HL | t_td_HL | L_sc_HL | L_gc_HL
    # Tier 2: L_tc_TL | L_barrel_total | L_tc_HL
    # Tier 3: L_overall (full structure length)
    y_dim_b1 = to_long((0.0, lg.z_min))[1] - 3.8 * k
    y_dim_b2 = y_dim_b1 - 4.3 * k
    y_dim_b3 = y_dim_b2 - 4.3 * k

    # Eccentricity dimension e = dx_cong between road centerline X=0 and culvert center X=dx_cong
    if abs(geom.dx_cong) >= 0.05:
        y_ecc = to_long((0.0, max(geom.z_top_tl, geom.z_top_tim, geom.z_top_hl)))[1] + 2.8 * k
        _add_linear_dim(
            msp,
            to_long((0.0, geom.z_top_tim)),
            to_long((geom.x_barrel_mid, geom.z_top_tim)),
            (to_long((0.5 * geom.x_barrel_mid, 0.0))[0], y_ecc),
            dim_main,
        )

    # Tier 1 — Barrel halves (measured around culvert center x_barrel_mid)
    _add_linear_dim(
        msp,
        to_long((geom.x_barrel_tl, prof.z_day_tl - sec.t_day)),
        to_long((geom.x_barrel_mid, prof.z_day_tim - sec.t_day)),
        (to_long((0.5 * (geom.x_barrel_tl + geom.x_barrel_mid), 0.0))[0], y_dim_b1),
        dim_main,
    )
    _add_linear_dim(
        msp,
        to_long((geom.x_barrel_mid, prof.z_day_tim - sec.t_day)),
        to_long((geom.x_barrel_hl, prof.z_day_hl - sec.t_day)),
        (to_long((0.5 * (geom.x_barrel_mid + geom.x_barrel_hl), 0.0))[0], y_dim_b1),
        dim_main,
    )
    # Tier 1 — Headwall thicknesses t_td (TL & HL)
    if hw.has_tl:
        _add_linear_dim(
            msp,
            to_long((geom.x_hw_tl_out, prof.z_day_tl - hw.d_mong)),
            to_long((geom.x_barrel_tl, prof.z_day_tl - sec.t_day)),
            (to_long((0.5 * (geom.x_hw_tl_out + geom.x_barrel_tl), 0.0))[0], y_dim_b1),
            dim_main,
        )
    if hw.has_hl:
        _add_linear_dim(
            msp,
            to_long((geom.x_barrel_hl, prof.z_day_hl - sec.t_day)),
            to_long((geom.x_hw_hl_out, prof.z_day_hl - hw.d_mong)),
            (to_long((0.5 * (geom.x_barrel_hl + geom.x_hw_hl_out), 0.0))[0], y_dim_b1),
            dim_main,
        )
    # Tier 1 — Aprons L_sc (TL & HL)
    if ap.enabled and ap.l_sc_tl > 0:
        _add_linear_dim(
            msp,
            to_long((geom.x_apron_tl_end, geom.z_sc_tl_end - ap.t_sc)),
            to_long((geom.x_hw_tl_out, prof.z_day_tl - ap.t_sc)),
            (to_long((0.5 * (geom.x_apron_tl_end + geom.x_hw_tl_out), 0.0))[0], y_dim_b1),
            dim_main,
        )
    if ap.enabled and ap.l_sc_hl > 0:
        _add_linear_dim(
            msp,
            to_long((geom.x_hw_hl_out, prof.z_day_hl - ap.t_sc)),
            to_long((geom.x_apron_hl_end, geom.z_sc_hl_end - ap.t_sc)),
            (to_long((0.5 * (geom.x_hw_hl_out + geom.x_apron_hl_end), 0.0))[0], y_dim_b1),
            dim_main,
        )
    # Tier 1 — Riprap protection L_gc (TL & HL)
    if ap.enabled and ap.l_gc_tl > 0:
        _add_linear_dim(
            msp,
            to_long((geom.x_riprap_tl_end, geom.z_sc_tl_end - ap.t_gc)),
            to_long((geom.x_apron_tl_end, geom.z_sc_tl_end - ap.t_gc)),
            (to_long((0.5 * (geom.x_riprap_tl_end + geom.x_apron_tl_end), 0.0))[0], y_dim_b1),
            dim_main,
        )
    if ap.enabled and ap.l_gc_hl > 0:
        _add_linear_dim(
            msp,
            to_long((geom.x_apron_hl_end, geom.z_sc_hl_end - ap.t_gc)),
            to_long((geom.x_riprap_hl_end, geom.z_sc_hl_end - ap.t_gc)),
            (to_long((0.5 * (geom.x_apron_hl_end + geom.x_riprap_hl_end), 0.0))[0], y_dim_b1),
            dim_main,
        )

    # Tier 2 — Wingwall lengths L_tc (TL & HL) + Total barrel length L
    if ww.has_tl:
        _add_linear_dim(
            msp,
            to_long((geom.x_ww_tl_end, geom.z_ww_tl_base_out - ww.d_mong)),
            to_long((geom.x_hw_tl_out, prof.z_day_tl - ww.d_mong)),
            (to_long((0.5 * (geom.x_ww_tl_end + geom.x_hw_tl_out), 0.0))[0], y_dim_b2),
            dim_main,
        )
    _add_linear_dim(
        msp,
        to_long((geom.x_barrel_tl, prof.z_day_tl - sec.t_day)),
        to_long((geom.x_barrel_hl, prof.z_day_hl - sec.t_day)),
        (to_long((geom.x_barrel_mid, 0.0))[0], y_dim_b2),
        dim_main,
    )
    if ww.has_hl:
        _add_linear_dim(
            msp,
            to_long((geom.x_hw_hl_out, prof.z_day_hl - ww.d_mong)),
            to_long((geom.x_ww_hl_end, geom.z_ww_hl_base_out - ww.d_mong)),
            (to_long((0.5 * (geom.x_hw_hl_out + geom.x_ww_hl_end), 0.0))[0], y_dim_b2),
            dim_main,
        )

    # Tier 3 — Total overall structure length
    _add_linear_dim(
        msp,
        to_long((geom.x_outer_min, lg.z_min)),
        to_long((geom.x_outer_max, lg.z_min)),
        (to_long((0.5 * (geom.x_outer_min + geom.x_outer_max), 0.0))[0], y_dim_b3),
        dim_main,
    )

    # Vertical dimensions on Longitudinal Section:
    # 1. Soil cover h_dap at centerline (offset slightly left so no collision with CL/elev)
    if geom.h_dap_tim > 0.15:
        x_hd = -min(1.6, geom.l_tl * 0.25)
        _add_linear_dim(
            msp,
            to_long((x_hd, geom.z_top_tim)),
            to_long((x_hd, project.road.z_tim)),
            (to_long((x_hd, 0.0))[0], to_long((0.0, 0.5 * (geom.z_top_tim + project.road.z_tim)))[1]),
            dim_main,
            angle=90.0,
        )
    # 2. Clear culvert height H0 inside barrel near culvert center
    x_h0 = geom.x_barrel_mid + min(1.8, geom.l_hl * 0.25)
    _add_linear_dim(
        msp,
        to_long((x_h0, prof.z_day_tim)),
        to_long((x_h0, prof.z_day_tim + sec.h0)),
        (to_long((x_h0, 0.0))[0], to_long((0.0, prof.z_day_tim + sec.h0 * 0.5))[1]),
        dim_main,
        angle=90.0,
    )
    # 3. Headwall curb height h_go & footing depth d_mong at TL
    if hw.has_tl and hw.h_go > 0.05:
        _add_linear_dim(
            msp,
            to_long((geom.x_hw_tl_out, geom.z_top_tl)),
            to_long((geom.x_hw_tl_out, geom.z_top_tl + hw.h_go)),
            (to_long((geom.x_hw_tl_out, 0.0))[0] - 3.6 * k, to_long((0.0, geom.z_top_tl + hw.h_go * 0.5))[1]),
            dim_main,
            angle=90.0,
        )
    # 4. Wingwall outer tip height H_tc (TL & HL)
    if ww.has_tl:
        _add_linear_dim(
            msp,
            to_long((geom.x_ww_tl_end, geom.z_ww_tl_base_out)),
            to_long((geom.x_ww_tl_end, geom.z_ww_tl_top_out)),
            (to_long((geom.x_ww_tl_end, 0.0))[0] - 3.8 * k, to_long((0.0, 0.5 * (geom.z_ww_tl_base_out + geom.z_ww_tl_top_out)))[1]),
            dim_main,
            angle=90.0,
        )
    if ww.has_hl:
        _add_linear_dim(
            msp,
            to_long((geom.x_ww_hl_end, geom.z_ww_hl_base_out)),
            to_long((geom.x_ww_hl_end, geom.z_ww_hl_top_out)),
            (to_long((geom.x_ww_hl_end, 0.0))[0] + 3.8 * k, to_long((0.0, 0.5 * (geom.z_ww_hl_base_out + geom.z_ww_hl_top_out)))[1]),
            dim_main,
            angle=90.0,
        )
    # 5. Cut-off wall depth h_ck at TL/HL apron end
    if ap.enabled and ap.l_sc_hl > 0 and ap.b_ck > 0 and ap.h_ck > 0:
        h_eff = max(ap.h_ck, ap.t_sc + ap.t_dem)
        _add_linear_dim(
            msp,
            to_long((geom.x_apron_hl_end, geom.z_sc_hl_end - h_eff)),
            to_long((geom.x_apron_hl_end, geom.z_sc_hl_end)),
            (to_long((geom.x_riprap_hl_end, 0.0))[0] + 3.5 * k, to_long((0.0, geom.z_sc_hl_end - h_eff * 0.5))[1]),
            dim_main,
            angle=90.0,
        )

    # View 1 Title (3.0 mm underlined, ACI 4 — matching BẢN VẼ MẪU.dwg)
    long_title_pos = mm_to_m(0.5 * (layout.long_box_mm[0] + layout.long_box_mm[2]), layout.long_box_mm[3] - 1.5)
    t1 = msp.add_text(
        f"{title_ul_prefix}MẶT CẮT DỌC CỐNG (TL 1:{S})",
        dxfattribs={"layer": "GHI_CHU", "style": "ARIAL_BOLD", "height": title_h_mm * k, "color": title_aci},
    )
    t1.set_placement(long_title_pos, align=TextEntityAlignment.TOP_CENTER)

    # =========================================================================
    # VIEW 2: MẶT BẰNG CỐNG (Plan View — aligned vertically at X = 0)
    # =========================================================================
    pg = geom.plan

    def to_plan(pt: Point2D) -> Point2D:
        x_mm = layout.plan_ox_mm + pt[0] * (1000.0 / S)
        y_mm = layout.plan_oy_mm + pt[1] * (1000.0 / S)
        return mm_to_m(x_mm, y_mm)

    def poly_plan(pts: Iterable[Point2D]) -> list[Point2D]:
        return [to_plan(p) for p in pts]

    # Road lines in plan
    msp.add_line(to_plan(pg.road_centerline[0]), to_plan(pg.road_centerline[1]), dxfattribs={"layer": "TIM_DUONG"})
    for l1, l2 in pg.road_edge_lines:
        msp.add_line(to_plan(l1), to_plan(l2), dxfattribs={"layer": "NEN_DUONG", "linetype": "DASHED"})
    for l1, l2 in pg.road_shoulder_lines:
        msp.add_line(to_plan(l1), to_plan(l2), dxfattribs={"layer": "NEN_DUONG"})
    for l1, l2 in pg.road_toe_lines:
        msp.add_line(to_plan(l1), to_plan(l2), dxfattribs={"layer": "DAT_TU_NHIEN"})

    # Culvert axis in plan (Y = 0)
    msp.add_line(
        to_plan((pg.x_min, 0.0)),
        to_plan((pg.x_max, 0.0)),
        dxfattribs={"layer": "TIM_DUONG"},
    )

    # Culvert barrel outer & hidden inner walls
    _add_closed_poly(msp, poly_plan(pg.barrel_outer), "CONG_BETONG")
    for h1, h2 in pg.barrel_hidden_lines:
        msp.add_line(
            to_plan(h1),
            to_plan(h2),
            dxfattribs={"layer": "CONG_BETONG", "linetype": "DASHED"},
        )

    # Headwalls in plan
    if pg.headwall_tl:
        _add_closed_poly(msp, poly_plan(pg.headwall_tl), "TUONG_DAU_CANH")
    if pg.headwall_hl:
        _add_closed_poly(msp, poly_plan(pg.headwall_hl), "TUONG_DAU_CANH")

    # Wingwalls, aprons, cut-offs, riprap
    for ww_p in pg.wingwall_polys:
        _add_closed_poly(msp, poly_plan(ww_p), "TUONG_DAU_CANH")
    for ap_p in pg.apron_polys:
        _add_closed_poly(msp, poly_plan(ap_p), "SAN_CONG")
    for ck_p in pg.cutoff_polys:
        _add_closed_poly(msp, poly_plan(ck_p), "SAN_CONG", linetype="DASHED")
    for rr_p in pg.riprap_polys:
        rr_m = poly_plan(rr_p)
        _add_closed_poly(msp, rr_m, "LOP_DEM_GIACO")
        _add_concrete_hatch(msp, rr_m, scale=0.08 * (S / 100.0), pattern="GRAVEL")

    # Flow direction arrow in plan
    fl_a1 = to_plan((pg.x_min + 0.5, 0.0))
    fl_a2 = to_plan((pg.x_min + 3.2, 0.0))
    msp.add_line(fl_a1, fl_a2, dxfattribs={"layer": "CAO_DO"})
    msp.add_lwpolyline(
        [
            (fl_a2[0] - 1.6 * k, fl_a2[1] + 0.7 * k),
            fl_a2,
            (fl_a2[0] - 1.6 * k, fl_a2[1] - 0.7 * k),
        ],
        dxfattribs={"layer": "CAO_DO"},
    )
    t_flow = msp.add_text("DÒNG CHẢY", dxfattribs={"layer": "CAO_DO", "style": "ARIAL_UNI", "height": 1.5 * k})
    t_flow.set_placement((0.5 * (fl_a1[0] + fl_a2[0]), fl_a1[1] + 1.0 * k), align=TextEntityAlignment.BOTTOM_CENTER)

    # =========================================================================
    # FULL DIMENSION CHAINS ON PLAN VIEW (Mặt bằng)
    # =========================================================================
    b_half = sec.total_outer_width / 2.0
    half_hw = b_half + hw.e_vai

    # Top horizontal dims on Plan: road widths B_trai, B_phai
    y_plan_top = to_plan((0.0, pg.y_max))[1] + 2.5 * k
    _add_linear_dim(
        msp,
        to_plan((-geom.b_trai_eff, pg.y_max)),
        to_plan((0.0, pg.y_max)),
        (to_plan((-geom.b_trai_eff / 2.0, 0.0))[0], y_plan_top),
        dim_main,
    )
    _add_linear_dim(
        msp,
        to_plan((0.0, pg.y_max)),
        to_plan((geom.b_phai_eff, pg.y_max)),
        (to_plan((geom.b_phai_eff / 2.0, 0.0))[0], y_plan_top),
        dim_main,
    )

    # Bottom horizontal dims on Plan — 3 full tiers matching Longitudinal Section!
    y_p_b1 = to_plan((0.0, pg.y_min))[1] - 3.4 * k
    y_p_b2 = y_p_b1 - 4.2 * k
    y_p_b3 = y_p_b2 - 4.2 * k

    # Culvert center mark on Plan if shifted from road centerline
    if abs(geom.dx_cong) >= 0.05:
        msp.add_line(
            to_plan((geom.x_barrel_mid, -b_half - 1.0)),
            to_plan((geom.x_barrel_mid, b_half + 1.0)),
            dxfattribs={"layer": "TIM_DUONG"},
        )
        _add_linear_dim(
            msp,
            to_plan((0.0, b_half + 0.5)),
            to_plan((geom.x_barrel_mid, b_half + 0.5)),
            (to_plan((0.5 * geom.x_barrel_mid, 0.0))[0], to_plan((0.0, b_half))[1] + 4.0 * k),
            dim_main,
        )

    # Tier 1: L_gc_TL | L_sc_TL | t_td_TL | L_TL | L_HL | t_td_HL | L_sc_HL | L_gc_HL
    _add_linear_dim(
        msp,
        to_plan((geom.x_barrel_tl, -b_half)),
        to_plan((geom.x_barrel_mid, -b_half)),
        (to_plan((0.5 * (geom.x_barrel_tl + geom.x_barrel_mid), 0.0))[0], y_p_b1),
        dim_main,
    )
    _add_linear_dim(
        msp,
        to_plan((geom.x_barrel_mid, -b_half)),
        to_plan((geom.x_barrel_hl, -b_half)),
        (to_plan((0.5 * (geom.x_barrel_mid + geom.x_barrel_hl), 0.0))[0], y_p_b1),
        dim_main,
    )
    if hw.has_tl:
        _add_linear_dim(
            msp,
            to_plan((geom.x_hw_tl_out, -half_hw)),
            to_plan((geom.x_barrel_tl, -half_hw)),
            (to_plan((0.5 * (geom.x_hw_tl_out + geom.x_barrel_tl), 0.0))[0], y_p_b1),
            dim_main,
        )
    if hw.has_hl:
        _add_linear_dim(
            msp,
            to_plan((geom.x_barrel_hl, -half_hw)),
            to_plan((geom.x_hw_hl_out, -half_hw)),
            (to_plan((0.5 * (geom.x_barrel_hl + geom.x_hw_hl_out), 0.0))[0], y_p_b1),
            dim_main,
        )
    if ap.enabled and ap.l_sc_tl > 0:
        _add_linear_dim(
            msp,
            to_plan((geom.x_apron_tl_end, -geom.y_apron_tl_end)),
            to_plan((geom.x_hw_tl_out, -b_half)),
            (to_plan((0.5 * (geom.x_apron_tl_end + geom.x_hw_tl_out), 0.0))[0], y_p_b1),
            dim_main,
        )
    if ap.enabled and ap.l_sc_hl > 0:
        _add_linear_dim(
            msp,
            to_plan((geom.x_hw_hl_out, -b_half)),
            to_plan((geom.x_apron_hl_end, -geom.y_apron_hl_end)),
            (to_plan((0.5 * (geom.x_hw_hl_out + geom.x_apron_hl_end), 0.0))[0], y_p_b1),
            dim_main,
        )
    if ap.enabled and ap.l_gc_tl > 0:
        _add_linear_dim(
            msp,
            to_plan((geom.x_riprap_tl_end, -geom.y_apron_tl_end)),
            to_plan((geom.x_apron_tl_end, -geom.y_apron_tl_end)),
            (to_plan((0.5 * (geom.x_riprap_tl_end + geom.x_apron_tl_end), 0.0))[0], y_p_b1),
            dim_main,
        )
    if ap.enabled and ap.l_gc_hl > 0:
        _add_linear_dim(
            msp,
            to_plan((geom.x_apron_hl_end, -geom.y_apron_hl_end)),
            to_plan((geom.x_riprap_hl_end, -geom.y_apron_hl_end)),
            (to_plan((0.5 * (geom.x_apron_hl_end + geom.x_riprap_hl_end), 0.0))[0], y_p_b1),
            dim_main,
        )

    # Tier 2: L_tc_TL | L_barrel_total | L_tc_HL
    if ww.has_tl:
        _add_linear_dim(
            msp,
            to_plan((geom.x_ww_tl_end, -geom.y_ww_tl_outer)),
            to_plan((geom.x_hw_tl_out, -b_half)),
            (to_plan((0.5 * (geom.x_ww_tl_end + geom.x_hw_tl_out), 0.0))[0], y_p_b2),
            dim_main,
        )
    _add_linear_dim(
        msp,
        to_plan((geom.x_barrel_tl, -b_half)),
        to_plan((geom.x_barrel_hl, -b_half)),
        (to_plan((geom.x_barrel_mid, 0.0))[0], y_p_b2),
        dim_main,
    )
    if ww.has_hl:
        _add_linear_dim(
            msp,
            to_plan((geom.x_hw_hl_out, -b_half)),
            to_plan((geom.x_ww_hl_end, -geom.y_ww_hl_outer)),
            (to_plan((0.5 * (geom.x_hw_hl_out + geom.x_ww_hl_end), 0.0))[0], y_p_b2),
            dim_main,
        )

    # Tier 3: Total overall length on Plan
    _add_linear_dim(
        msp,
        to_plan((geom.x_outer_min, -geom.y_apron_tl_end)),
        to_plan((geom.x_outer_max, -geom.y_apron_hl_end)),
        (to_plan((0.5 * (geom.x_outer_min + geom.x_outer_max), 0.0))[0], y_p_b3),
        dim_main,
    )

    # Vertical (Y-width) dimensions on Plan View:
    # 1. Culvert outer width B_tong (inside barrel near culvert center)
    x_bm_m = geom.x_barrel_mid + min(2.2, geom.l_hl * 0.3)
    x_b_dim = to_plan((x_bm_m, 0.0))[0]
    _add_linear_dim(
        msp,
        to_plan((x_bm_m, -b_half)),
        to_plan((x_bm_m, b_half)),
        (x_b_dim, to_plan((0.0, 0.0))[1]),
        dim_main,
        angle=90.0,
    )
    # 2. Headwall total width B_td & wing projection e_vai (at TL headwall)
    if hw.has_tl:
        x_hw_dim = to_plan((geom.x_barrel_tl, 0.0))[0] + 3.2 * k
        _add_linear_dim(
            msp,
            to_plan((geom.x_barrel_tl, -half_hw)),
            to_plan((geom.x_barrel_tl, half_hw)),
            (x_hw_dim, to_plan((0.0, 0.0))[1]),
            dim_main,
            angle=90.0,
        )
    # 3. Left outer vertical dims: Apron/Riprap width B_sc_TL & Wingwall outer span B_tc_TL
    x_pl_1 = to_plan((geom.x_outer_min, 0.0))[0] - 4.0 * k
    x_pl_2 = x_pl_1 - 4.5 * k
    if ap.enabled and (ap.l_sc_tl > 0 or ap.l_gc_tl > 0):
        _add_linear_dim(
            msp,
            to_plan((geom.x_outer_min, -geom.y_apron_tl_end)),
            to_plan((geom.x_outer_min, geom.y_apron_tl_end)),
            (x_pl_1, to_plan((0.0, 0.0))[1]),
            dim_main,
            angle=90.0,
        )
    if ww.has_tl:
        _add_linear_dim(
            msp,
            to_plan((geom.x_ww_tl_end, -geom.y_ww_tl_outer)),
            to_plan((geom.x_ww_tl_end, geom.y_ww_tl_outer)),
            (x_pl_2 if (ap.enabled and (ap.l_sc_tl > 0 or ap.l_gc_tl > 0)) else x_pl_1, to_plan((0.0, 0.0))[1]),
            dim_main,
            angle=90.0,
        )
        # Flare angle annotation on TL wingwall
        t_ang_tl = msp.add_text(
            f"α={ww.goc_loe:g}° (t={ww.t_tc:.2f}m)",
            dxfattribs={"layer": "KICH_THUOC", "style": "ARIAL_UNI", "height": 1.5 * k, "color": 4},
        )
        t_ang_tl.set_placement(
            to_plan((0.5 * (geom.x_hw_tl_out + geom.x_ww_tl_end), geom.y_ww_tl_outer + 0.55)),
            align=TextEntityAlignment.BOTTOM_CENTER,
        )

    # 4. Right outer vertical dims: Apron/Riprap width B_sc_HL & Wingwall outer span B_tc_HL
    x_pr_1 = to_plan((geom.x_outer_max, 0.0))[0] + 4.0 * k
    x_pr_2 = x_pr_1 + 4.5 * k
    if ap.enabled and (ap.l_sc_hl > 0 or ap.l_gc_hl > 0):
        _add_linear_dim(
            msp,
            to_plan((geom.x_outer_max, -geom.y_apron_hl_end)),
            to_plan((geom.x_outer_max, geom.y_apron_hl_end)),
            (x_pr_1, to_plan((0.0, 0.0))[1]),
            dim_main,
            angle=90.0,
        )
    if ww.has_hl:
        _add_linear_dim(
            msp,
            to_plan((geom.x_ww_hl_end, -geom.y_ww_hl_outer)),
            to_plan((geom.x_ww_hl_end, geom.y_ww_hl_outer)),
            (x_pr_2 if (ap.enabled and (ap.l_sc_hl > 0 or ap.l_gc_hl > 0)) else x_pr_1, to_plan((0.0, 0.0))[1]),
            dim_main,
            angle=90.0,
        )
        t_ang_hl = msp.add_text(
            f"α={ww.goc_loe:g}° (t={ww.t_tc:.2f}m)",
            dxfattribs={"layer": "KICH_THUOC", "style": "ARIAL_UNI", "height": 1.5 * k, "color": 4},
        )
        t_ang_hl.set_placement(
            to_plan((0.5 * (geom.x_hw_hl_out + geom.x_ww_hl_end), geom.y_ww_hl_outer + 0.55)),
            align=TextEntityAlignment.BOTTOM_CENTER,
        )

    # View 2 Title (3.0 mm underlined, ACI 4 — placed cleanly above Plan top road dims)
    plan_title_y_m = max(
        mm_to_m(0.0, layout.plan_box_mm[3] - 1.2)[1],
        y_plan_top + 6.8 * k,
    )
    plan_title_pos = (mm_to_m(0.5 * (layout.plan_box_mm[0] + layout.plan_box_mm[2]), 0.0)[0], plan_title_y_m)
    t2 = msp.add_text(
        f"{title_ul_prefix}MẶT BẰNG CỐNG (TL 1:{S})",
        dxfattribs={"layer": "GHI_CHU", "style": "ARIAL_BOLD", "height": title_h_mm * k, "color": title_aci},
    )
    t2.set_placement(plan_title_pos, align=TextEntityAlignment.TOP_CENTER)

    # =========================================================================
    # VIEW 3: MẶT CẮT NGANG THÂN CỐNG (Cross-Section at detail scale 1:cs_S)
    # =========================================================================
    cs = geom.cross_section

    def to_cs(pt: Point2D) -> Point2D:
        x_mm = layout.cs_ox_mm + pt[0] * (1000.0 / cs_S)
        y_mm = layout.cs_oy_mm + (pt[1] - layout.cs_z_ref) * (1000.0 / cs_S)
        return mm_to_m(x_mm, y_mm)

    def poly_cs(pts: Iterable[Point2D]) -> list[Point2D]:
        return [to_cs(p) for p in pts]

    # Bedding under barrel
    if cs.bedding_box:
        _add_closed_poly(msp, poly_cs(cs.bedding_box), "LOP_DEM_GIACO")

    # Outer concrete box + cell openings + concrete hatch
    cs_outer_m = poly_cs(cs.outer_box)
    cs_cells_m = [poly_cs(cell) for cell in cs.cell_openings]
    _add_closed_poly(msp, cs_outer_m, "CONG_BETONG")
    for cell_m in cs_cells_m:
        _add_closed_poly(msp, cell_m, "CONG_BETONG")
    _add_concrete_hatch(msp, cs_outer_m, holes=cs_cells_m, scale=0.05 * cs_ratio * (S / 100.0))

    # Symmetry axis of cross section
    msp.add_line(
        to_cs((0.0, cs.z_min - 0.35)),
        to_cs((0.0, cs.z_max + 0.35)),
        dxfattribs={"layer": "TIM_DUONG"},
    )

    # Dimensions on Cross-Section (reading true meters via dim_cs!)
    sec = project.section
    half_b = sec.total_outer_width / 2.0
    z0 = cs.z_base_invert

    # Top dim: B_tong
    _add_linear_dim(
        msp,
        to_cs((-half_b, cs.z_max)),
        to_cs((half_b, cs.z_max)),
        (to_cs((0.0, cs.z_max))[0], to_cs((0.0, cs.z_max))[1] + 5.5 * k),
        dim_cs,
    )
    # Interior cell B0 dims (below top)
    u_cur = -half_b + sec.t_vach_ngoai
    for _ in range(sec.so_cua):
        _add_linear_dim(
            msp,
            to_cs((u_cur, z0 + sec.h0)),
            to_cs((u_cur + sec.b0, z0 + sec.h0)),
            (to_cs((u_cur + sec.b0 / 2.0, z0 + sec.h0 * 0.5))[0], to_cs((0.0, z0 + sec.h0 * 0.5))[1]),
            dim_cs,
        )
        u_cur += sec.b0 + sec.t_vach_giua

    # Left vertical dim: H_tong and H0
    x_cs_dim_l = to_cs((-half_b, 0.0))[0] - 6.0 * k
    _add_linear_dim(
        msp,
        to_cs((-half_b, z0 - sec.t_day)),
        to_cs((-half_b, z0 + sec.h0 + sec.t_nap)),
        (x_cs_dim_l, to_cs((0.0, z0 + sec.h0 / 2.0))[1]),
        dim_cs,
        angle=90.0,
    )
    x_cs_dim_r = to_cs((half_b, 0.0))[0] + 5.5 * k
    _add_linear_dim(
        msp,
        to_cs((half_b, z0)),
        to_cs((half_b, z0 + sec.h0)),
        (x_cs_dim_r, to_cs((0.0, z0 + sec.h0 / 2.0))[1]),
        dim_cs,
        angle=90.0,
    )

    # Chamfer dimensions & callout on Cross-Section
    ctx, cty, cdx, cdy = sec.effective_chamfers()
    u_first_left = -half_b + sec.t_vach_ngoai
    if ctx > 1e-4 and cty > 1e-4:
        _add_linear_dim(
            msp,
            to_cs((u_first_left, z0 + sec.h0)),
            to_cs((u_first_left + ctx, z0 + sec.h0)),
            (to_cs((u_first_left + ctx * 0.5, z0 + sec.h0))[0], to_cs((0.0, z0 + sec.h0))[1] - 2.6 * k),
            dim_cs,
        )
    if not sec.vat_doi_xung and cdx > 1e-4 and cdy > 1e-4:
        _add_linear_dim(
            msp,
            to_cs((u_first_left, z0)),
            to_cs((u_first_left + cdx, z0)),
            (to_cs((u_first_left + cdx * 0.5, z0))[0], to_cs((0.0, z0))[1] + 2.6 * k),
            dim_cs,
        )

    # Thickness & chamfer note below cross section
    note_cs = (
        f"Nắp={sec.t_nap:.2f} | Đáy={sec.t_day:.2f} | Vách={sec.t_vach_ngoai:.2f} | "
        f"Vát: {sec.chamfer_label()} | Đệm={sec.t_dem_than:.2f}m"
    )
    t_cs_note = msp.add_text(
        note_cs,
        dxfattribs={"layer": "GHI_CHU", "style": "ARIAL_UNI", "height": 1.55 * k},
    )
    t_cs_note.set_placement(
        mm_to_m(0.5 * (layout.cs_box_mm[0] + layout.cs_box_mm[2]), layout.cs_box_mm[1] + 2.0),
        align=TextEntityAlignment.BOTTOM_CENTER,
    )

    # View 3 Title (3.0 mm underlined, ACI 4 — matching BẢN VẼ MẪU.dwg)
    cs_title_pos = mm_to_m(0.5 * (layout.cs_box_mm[0] + layout.cs_box_mm[2]), layout.cs_box_mm[3] - 1.5)
    t3 = msp.add_text(
        f"{title_ul_prefix}MẶT CẮT NGANG THÂN CỐNG (TL 1:{cs_S})",
        dxfattribs={"layer": "GHI_CHU", "style": "ARIAL_BOLD", "height": title_h_mm * k, "color": title_aci},
    )
    t3.set_placement(cs_title_pos, align=TextEntityAlignment.TOP_CENTER)

    # =========================================================================
    # VIEW 4: BẢNG THÔNG SỐ KHẢO SÁT CỐNG HIỆN TRẠNG (Bottom-Right)
    # =========================================================================
    _draw_survey_table_dxf(msp, project, geom, mm_to_m, k)


def _survey_table_rows(project: CulvertProject, geom: CulvertGeometry) -> list[tuple[str, str]]:
    """Dữ liệu chuẩn cho Bảng thông số khảo sát (dùng chung cho DXF, PDF & Preview)."""
    info = project.info
    sec = project.section
    prof = project.profile
    road = project.road
    b_p, _, _, z_vp, m_p = road.effective_right()

    sag_note = (
        "Lún võng tim"
        if prof.z_day_tim < min(prof.z_day_tl, prof.z_day_hl)
        else "Bình thường"
    )
    dx_txt = (
        "Đúng tim"
        if abs(geom.dx_cong) < 0.01
        else f"Dịch {'Trái' if geom.dx_cong < 0 else 'Phải'} {abs(geom.dx_cong):.2f}m"
    )
    return [
        ("Lý trình / Ký hiệu", f"{info.ly_trinh}  ({info.ky_hieu})"),
        ("Loại & Khẩu độ", f"Cống hộp {sec.so_cua}×({sec.b0:g}×{sec.h0:g}) m | Vát: {sec.chamfer_label()}"),
        ("Phủ bì thân cống", f"B = {sec.total_outer_width:.2f} m; H = {sec.total_outer_height:.2f} m"),
        ("Góc xiên / Chiều dài L", f"α = {info.goc_xien:g}°; L = {geom.l_total:.2f} m ({dx_txt})"),
        ("Bề rộng nền đường", f"Trái {road.b_trai:.2f} m / Phải {b_p:.2f} m (1:{road.m_taluy_trai:g} & 1:{m_p:g})"),
        ("Cao độ tim / vai đường", f"Tim {road.z_tim:+.2f} m; Vai T {road.z_vai_trai:+.2f} / P {z_vp:+.2f} m"),
        ("Cao độ đáy TL / Tim / HL", f"{prof.z_day_tl:+.2f} / {prof.z_day_tim:+.2f} / {prof.z_day_hl:+.2f} m"),
        ("Độ dốc đáy cống", f"i1={geom.i1_pct:.2f}%; i2={geom.i2_pct:.2f}%; itb={geom.i_avg_pct:.2f}%"),
        ("Chiều dày đất đắp tim", f"h_đắp = {geom.h_dap_tim:.2f} m ({sag_note})"),
        ("Tường đầu / Tường cánh", f"TĐ: {'Có' if project.headwall.enabled else 'Không'} | TC: {'Có ('+str(project.wingwall.goc_loe)+'°)' if project.wingwall.enabled else 'Không'}"),
        ("Sân cống & Gia cố", f"TL {project.apron.l_sc_tl:g}+{project.apron.l_gc_tl:g}m | HL {project.apron.l_sc_hl:g}+{project.apron.l_gc_hl:g}m" if project.apron.enabled else "Không bố trí"),
    ]


def _draw_survey_table_dxf(msp, project: CulvertProject, geom: CulvertGeometry, mm_to_m, k: float) -> None:
    """Vẽ Bảng thông số khảo sát cống hiện trạng tại vùng góc dưới-phải."""
    x0, y0, x1, y1 = geom.layout.table_box_mm
    rows = _survey_table_rows(project, geom)
    title_h = 7.0
    row_h = min(8.8, (y1 - y0 - title_h) / max(len(rows), 1))
    table_top = y1
    table_bot = table_top - title_h - len(rows) * row_h
    col_split = x0 + (x1 - x0) * 0.43

    # Outer frame
    msp.add_lwpolyline(
        [mm_to_m(x0, table_bot), mm_to_m(x1, table_bot), mm_to_m(x1, table_top), mm_to_m(x0, table_top)],
        close=True,
        dxfattribs={"layer": "GHI_CHU"},
    )
    # Header divider
    msp.add_line(
        mm_to_m(x0, table_top - title_h),
        mm_to_m(x1, table_top - title_h),
        dxfattribs={"layer": "GHI_CHU"},
    )
    # Vertical divider between param & value
    msp.add_line(
        mm_to_m(col_split, table_bot),
        mm_to_m(col_split, table_top - title_h),
        dxfattribs={"layer": "GHI_CHU"},
    )
    # Header text
    t_hdr = msp.add_text(
        "BẢNG THÔNG SỐ KHẢO SÁT CỐNG HIỆN TRẠNG",
        dxfattribs={"layer": "GHI_CHU", "style": "ARIAL_BOLD", "height": 2.1 * k},
    )
    t_hdr.set_placement(
        mm_to_m(0.5 * (x0 + x1), table_top - title_h / 2.0),
        align=TextEntityAlignment.MIDDLE_CENTER,
    )

    for idx, (label, val) in enumerate(rows):
        ry_top = table_top - title_h - idx * row_h
        ry_bot = ry_top - row_h
        ry_mid = 0.5 * (ry_top + ry_bot)
        if idx < len(rows) - 1:
            msp.add_line(mm_to_m(x0, ry_bot), mm_to_m(x1, ry_bot), dxfattribs={"layer": "KHUNG_LUOI"})

        t_lbl = msp.add_text(
            label,
            dxfattribs={"layer": "GHI_CHU", "style": "ARIAL_UNI", "height": 1.6 * k, "width": 0.85},
        )
        t_lbl.set_placement(mm_to_m(x0 + 1.8, ry_mid), align=TextEntityAlignment.MIDDLE_LEFT)

        t_val = msp.add_text(
            val,
            dxfattribs={"layer": "GHI_CHU", "style": "ARIAL_BOLD", "height": 1.6 * k, "width": 0.82},
        )
        t_val.set_placement(mm_to_m(col_split + 1.8, ry_mid), align=TextEntityAlignment.MIDDLE_LEFT)


def export_dxf(
    project: CulvertProject,
    geom: CulvertGeometry | None = None,
    output_path: str | Path | None = None,
    template_path: str | Path | None = None,
) -> bytes:
    """Xuất 1 bản vẽ cống ra file .dxf (trả về bytes và ghi ra output_path nếu được cung cấp)."""
    if geom is None:
        geom = compute_geometry(project)
    doc = _setup_document()
    _draw_single_sheet_in_msp(
        doc,
        project,
        geom,
        sheet_origin_m=(0.0, 0.0),
        block_name="KHUNG_TEN_A3",
        template_path=template_path,
        dxf_output_path=output_path,
    )
    if output_path is not None:
        doc.saveas(str(output_path), encoding="utf-8")
    stream = io.StringIO()
    doc.write(stream)
    return stream.getvalue().encode("utf-8")


def export_batch_dxf(
    projects: list[CulvertProject],
    spacing_m: float = 10.0,
    output_path: str | Path | None = None,
    template_path: str | Path | None = None,
) -> bytes:
    """Xuất nhiều cống vào 1 file .dxf với các khung A3 xếp hàng ngang cách nhau spacing_m (10 m)."""
    doc = _setup_document()
    cursor_x_m = 0.0
    for idx, proj in enumerate(projects, start=1):
        geom = compute_geometry(proj)
        k = proj.info.ty_le / 1000.0
        sheet_w_m = A3_WIDTH_MM * k
        _draw_single_sheet_in_msp(
            doc,
            proj,
            geom,
            sheet_origin_m=(cursor_x_m, 0.0),
            block_name=f"KHUNG_TEN_A3_{idx:02d}",
            template_path=template_path,
            dxf_output_path=output_path,
        )
        cursor_x_m += sheet_w_m + spacing_m

    if output_path is not None:
        doc.saveas(str(output_path), encoding="utf-8")
    stream = io.StringIO()
    doc.write(stream)
    return stream.getvalue().encode("utf-8")
