"""Preview renderers for CulvertCAD Pro UI.

1. render_three_views_figure(): Zoomed 3-view CAD engineering preview (Matplotlib)
2. render_a3_sheet_png(): True WYSIWYG A3 sheet preview rasterized directly from vector PDF (PyMuPDF)
"""

from __future__ import annotations

import pymupdf
import matplotlib
import matplotlib.font_manager as fm
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon as MplPolygon

from core.geometry import CulvertGeometry
from core.models import CulvertProject
from core.pdf_exporter import ColorMode, export_pdf
from core.titleblock_spec import find_arial_fonts

matplotlib.use("Agg")

# Register bundled Unicode font (Arimo / DejaVuSans) with Matplotlib for Linux Cloud consistency
_reg_fp, _bold_fp = find_arial_fonts()
for _fp in (_reg_fp, _bold_fp):
    if _fp is not None and _fp.exists():
        try:
            fm.fontManager.addfont(str(_fp))
        except Exception:
            pass
if _reg_fp is not None and _reg_fp.exists():
    try:
        _prop = fm.FontProperties(fname=str(_reg_fp))
        plt.rcParams["font.family"] = [_prop.get_name(), "DejaVu Sans", "sans-serif"]
    except Exception:
        plt.rcParams["font.family"] = ["DejaVu Sans", "sans-serif"]


def _draw_poly(ax, pts, edgecolor, facecolor="none", lw=1.4, ls="-", hatch=None, alpha=1.0, zorder=3):
    if not pts or len(pts) < 3:
        return
    poly = MplPolygon(
        pts,
        closed=True,
        edgecolor=edgecolor,
        facecolor=facecolor,
        linewidth=lw,
        linestyle=ls,
        hatch=hatch,
        alpha=alpha,
        zorder=zorder,
    )
    ax.add_patch(poly)


def render_three_views_figure(
    project: CulvertProject,
    geom: CulvertGeometry,
    dark_cad: bool = True,
) -> plt.Figure:
    """Vẽ bản xem trước 3 hình chiếu (Mặt cắt dọc, Mặt bằng, Mặt cắt ngang) phong cách CAD."""
    bg = "#0E1520" if dark_cad else "#FFFFFF"
    panel_bg = "#131C2B" if dark_cad else "#FAFBFD"
    fg = "#E6EDF7" if dark_cad else "#182230"
    grid_c = "#233146" if dark_cad else "#E1E7EF"

    c_road = "#F6C945" if dark_cad else "#B57B00"
    c_conc = "#2CE5FF" if dark_cad else "#007B9E"
    c_conc_fill = "#163A4A" if dark_cad else "#D9EEF5"
    c_hw = "#589BFF" if dark_cad else "#1B4DB8"
    c_apron = "#FF9A44" if dark_cad else "#C75A08"
    c_bed = "#8B9BB4" if dark_cad else "#7A828E"
    c_gnd = "#9CA8B8" if dark_cad else "#4D5766"
    c_cl = "#FF5A65" if dark_cad else "#CC1F2D"
    c_elev = "#E27CFF" if dark_cad else "#8B14A8"

    fig = plt.figure(figsize=(11.5, 7.6), dpi=130, facecolor=bg)
    gs = fig.add_gridspec(2, 2, width_ratios=[1.85, 1.0], height_ratios=[1.12, 1.0], hspace=0.28, wspace=0.18)

    ax_long = fig.add_subplot(gs[0, 0], facecolor=panel_bg)
    ax_plan = fig.add_subplot(gs[1, 0], facecolor=panel_bg, sharex=ax_long)
    ax_cs = fig.add_subplot(gs[0, 1], facecolor=panel_bg)
    ax_info = fig.add_subplot(gs[1, 1], facecolor=panel_bg)

    for ax in (ax_long, ax_plan, ax_cs):
        ax.tick_params(colors=fg, labelsize=8)
        for sp in ax.spines.values():
            sp.set_color(grid_c)
        ax.grid(True, linestyle=":", linewidth=0.5, color=grid_c, alpha=0.8)

    # ------------------------------------------------------------------
    # 1. MẶT CẮT DỌC
    # ------------------------------------------------------------------
    lg = geom.longitudinal
    gx, gz = zip(*lg.ground_polyline)
    ax_long.plot(gx, gz, color=c_gnd, ls="-.", lw=1.2, label="ĐTN", zorder=2)

    rx, rz = zip(*lg.road_profile)
    ax_long.plot(rx, rz, color=c_road, lw=2.0, label="Nền đường", zorder=4)

    ax_long.axvline(0.0, color=c_cl, ls="-.", lw=1.0, alpha=0.9, zorder=2)
    ax_long.text(
        0.2, lg.z_max + 0.85, f"TIM ({project.info.ly_trinh})",
        color=c_cl, fontsize=8, fontweight="bold", va="bottom", ha="left",
    )

    if lg.bedding_barrel:
        _draw_poly(ax_long, lg.bedding_barrel, c_bed, facecolor=c_bed, alpha=0.28, lw=0.9, zorder=3)
    _draw_poly(ax_long, lg.roof_slab, c_conc, facecolor=c_conc_fill, lw=1.6, hatch="///", zorder=5)
    _draw_poly(ax_long, lg.base_slab, c_conc, facecolor=c_conc_fill, lw=1.6, hatch="///", zorder=5)
    ax_long.plot([geom.x_barrel_tl, geom.x_barrel_tl], [project.profile.z_day_tl, project.profile.z_day_tl + project.section.h0], color=c_conc, lw=1.4, zorder=5)
    ax_long.plot([geom.x_barrel_hl, geom.x_barrel_hl], [project.profile.z_day_hl, project.profile.z_day_hl + project.section.h0], color=c_conc, lw=1.4, zorder=5)
    if abs(geom.dx_cong) >= 0.05:
        ax_long.axvline(geom.x_barrel_mid, color=c_conc, ls=":", lw=1.0, alpha=0.85, zorder=3)

    for hp in lg.headwall_tl_polys + lg.headwall_hl_polys:
        _draw_poly(ax_long, hp, c_hw, facecolor=c_hw, alpha=0.35, lw=1.4, zorder=6)
    for h1, h2 in lg.headwall_hidden_lines:
        ax_long.plot([h1[0], h2[0]], [h1[1], h2[1]], color=c_hw, ls="--", lw=1.0, zorder=6)
    for ww in (lg.wingwall_tl_poly, lg.wingwall_hl_poly):
        if ww:
            _draw_poly(ax_long, ww, c_hw, facecolor=c_hw, alpha=0.14, lw=1.2, zorder=4)
    for ap in (lg.apron_tl_poly, lg.apron_hl_poly, lg.cutoff_tl_poly, lg.cutoff_hl_poly):
        if ap:
            _draw_poly(ax_long, ap, c_apron, facecolor=c_apron, alpha=0.30, lw=1.3, zorder=5)
    for bed in (lg.apron_tl_bedding, lg.apron_hl_bedding):
        if bed:
            _draw_poly(ax_long, bed, c_bed, facecolor=c_bed, alpha=0.22, lw=0.9, zorder=4)
    for rr in (lg.riprap_tl_poly, lg.riprap_hl_poly):
        if rr:
            _draw_poly(ax_long, rr, c_bed, facecolor=c_bed, alpha=0.32, lw=1.0, hatch="xxx", zorder=4)

    # Elevation labels
    for x_e, z_e, ha in [
        (0.0, project.road.z_tim, "left"),
        (geom.x_barrel_tl, project.profile.z_day_tl, "right"),
        (geom.x_barrel_mid, project.profile.z_day_tim, "center"),
        (geom.x_barrel_hl, project.profile.z_day_hl, "left"),
    ]:
        ax_long.plot(x_e, z_e, marker="v", markersize=4.5, color=c_elev, zorder=8)
        ax_long.text(
            x_e, z_e + 0.18, f"{z_e:+.2f}",
            color=c_elev, fontsize=7.5, ha=ha, va="bottom", fontweight="bold", zorder=8,
        )

    ax_long.set_title(
        f"MẶT CẮT DỌC CỐNG (TL 1:{project.info.ty_le})  |  L = {geom.l_total:.2f} m  |  i_tb = {geom.i_avg_pct:.2f}%",
        color=fg, fontsize=9.5, fontweight="bold", pad=8,
    )
    ax_long.set_ylabel("Cao độ Z (m)", color=fg, fontsize=8)
    ax_long.set_aspect("equal", adjustable="box")
    ax_long.set_xlim(lg.x_min - 0.8, lg.x_max + 0.8)
    ax_long.set_ylim(lg.z_min - 1.0, lg.z_max + 1.8)

    # ------------------------------------------------------------------
    # 2. MẶT BẰNG (đồng trục X = 0 với Mặt cắt dọc)
    # ------------------------------------------------------------------
    pg = geom.plan
    ax_plan.plot(
        [pg.road_centerline[0][0], pg.road_centerline[1][0]],
        [pg.road_centerline[0][1], pg.road_centerline[1][1]],
        color=c_cl, ls="-.", lw=1.0, zorder=2,
    )
    ax_plan.axhline(0.0, color=c_cl, ls="-.", lw=0.8, alpha=0.65, zorder=2)
    for l1, l2 in pg.road_edge_lines:
        ax_plan.plot([l1[0], l2[0]], [l1[1], l2[1]], color=c_road, ls="--", lw=0.9, alpha=0.75, zorder=2)
    for l1, l2 in pg.road_shoulder_lines:
        ax_plan.plot([l1[0], l2[0]], [l1[1], l2[1]], color=c_road, lw=1.5, zorder=3)
    for l1, l2 in pg.road_toe_lines:
        ax_plan.plot([l1[0], l2[0]], [l1[1], l2[1]], color=c_gnd, ls="-.", lw=1.0, zorder=2)

    for rr in pg.riprap_polys:
        _draw_poly(ax_plan, rr, c_bed, facecolor=c_bed, alpha=0.25, lw=1.0, hatch="xxx", zorder=3)
    for ap in pg.apron_polys:
        _draw_poly(ax_plan, ap, c_apron, facecolor=c_apron, alpha=0.20, lw=1.2, zorder=4)
    for ck in pg.cutoff_polys:
        _draw_poly(ax_plan, ck, c_apron, facecolor="none", ls="--", lw=1.0, zorder=5)

    _draw_poly(ax_plan, pg.barrel_outer, c_conc, facecolor=c_conc_fill, alpha=0.55, lw=1.6, zorder=5)
    for h1, h2 in pg.barrel_hidden_lines:
        ax_plan.plot([h1[0], h2[0]], [h1[1], h2[1]], color=c_conc, ls="--", lw=1.0, zorder=6)

    if pg.headwall_tl:
        _draw_poly(ax_plan, pg.headwall_tl, c_hw, facecolor=c_hw, alpha=0.40, lw=1.4, zorder=6)
    if pg.headwall_hl:
        _draw_poly(ax_plan, pg.headwall_hl, c_hw, facecolor=c_hw, alpha=0.40, lw=1.4, zorder=6)
    for ww in pg.wingwall_polys:
        _draw_poly(ax_plan, ww, c_hw, facecolor=c_hw, alpha=0.35, lw=1.3, zorder=6)

    if abs(geom.dx_cong) >= 0.05:
        ax_plan.axvline(geom.x_barrel_mid, color=c_conc, ls=":", lw=1.0, alpha=0.85, zorder=3)
    ax_plan.annotate(
        "", xy=(pg.x_min + 3.4, 0.0), xytext=(pg.x_min + 0.6, 0.0),
        arrowprops=dict(arrowstyle="->", color=c_elev, lw=1.5),
    )
    ax_plan.text(pg.x_min + 2.0, 0.55, "Dòng chảy", color=c_elev, fontsize=7.5, ha="center")

    ax_plan.set_title(
        f"MẶT BẰNG CỐNG (TL 1:{project.info.ty_le})  |  Góc xiên α = {project.info.goc_xien:g}°",
        color=fg, fontsize=9.5, fontweight="bold", pad=6,
    )
    ax_plan.set_xlabel("Khoảng cách X tính từ tim đường (m)", color=fg, fontsize=8)
    ax_plan.set_ylabel("Y (m)", color=fg, fontsize=8)
    ax_plan.set_aspect("equal", adjustable="box")
    ax_plan.set_ylim(pg.y_min - 0.6, pg.y_max + 0.6)

    # ------------------------------------------------------------------
    # 3. MẶT CẮT NGANG THÂN CỐNG
    # ------------------------------------------------------------------
    cs = geom.cross_section
    if cs.bedding_box:
        _draw_poly(ax_cs, cs.bedding_box, c_bed, facecolor=c_bed, alpha=0.30, lw=1.1, zorder=3)
    _draw_poly(ax_cs, cs.outer_box, c_conc, facecolor=c_conc_fill, lw=1.8, hatch="///", zorder=4)
    for cell in cs.cell_openings:
        _draw_poly(ax_cs, cell, c_conc, facecolor=panel_bg, lw=1.5, zorder=5)
    ax_cs.axvline(0.0, color=c_cl, ls="-.", lw=0.9, zorder=6)

    sec = project.section
    ax_cs.text(
        0.0, cs.z_max + 0.14, f"B_phủ bì = {sec.total_outer_width:.2f} m",
        color=c_conc, fontsize=8, ha="center", va="bottom", fontweight="bold",
    )
    ax_cs.text(
        0.0, cs.z_base_invert + sec.h0 / 2.0, f"{sec.so_cua}×({sec.b0:g}×{sec.h0:g}m)",
        color=fg, fontsize=8.5, ha="center", va="center", fontweight="bold", zorder=7,
    )
    ax_cs.set_title(
        f"MẶT CẮT NGANG (TL 1:{geom.layout.cross_section_scale})",
        color=fg, fontsize=9.5, fontweight="bold", pad=8,
    )
    ax_cs.set_aspect("equal", adjustable="box")
    pad_u = max(0.6, sec.total_outer_width * 0.28)
    ax_cs.set_xlim(cs.u_min - pad_u, cs.u_max + pad_u)
    ax_cs.set_ylim(cs.z_min - 0.55, cs.z_max + 0.75)

    # ------------------------------------------------------------------
    # 4. THÔNG SỐ TÓM TẮT KỸ THUẬT
    # ------------------------------------------------------------------
    ax_info.axis("off")
    tb = project.titleblock
    comp_short = tb.company_name if len(tb.company_name) <= 36 else tb.company_name[:34] + "…"
    dx_str = "0.00 m (đúng tim)" if abs(geom.dx_cong) < 0.01 else f"{geom.dx_cong:+.2f} m ({'Trái' if geom.dx_cong < 0 else 'Phải'})"
    lines = [
        ("THÔNG SỐ TÍNH TOÁN NHANH", True, c_conc),
        (f"• Lý trình: {project.info.ly_trinh} ({project.info.ky_hieu})", False, fg),
        (f"• Khẩu độ: {sec.so_cua} × ({sec.b0:g} × {sec.h0:g}) m | Vát: {sec.chamfer_label()}", False, fg),
        (f"• Phủ bì: B = {sec.total_outer_width:.2f} m | H = {sec.total_outer_height:.2f} m", False, fg),
        (f"• Chiều dài thân: L = {geom.l_total:.2f} m | Lệch tim: {dx_str}", False, fg),
        (f"• Độ dốc đáy: i_tb = {geom.i_avg_pct:.2f}% (i1={geom.i1_pct:.2f}%, i2={geom.i2_pct:.2f}%)", False, fg),
        (f"• Đất đắp tại tim: h_đắp = {geom.h_dap_tim:.2f} m", False, fg),
        (f"• Tỷ lệ đề xuất A3: 1:{geom.layout.recommended_scale}", False, c_road),
        (f"• Đơn vị: {comp_short}", False, c_gnd),
        (f"• Thiết kế: {tb.designer_name} | Số BV: {tb.so_ban_ve}", False, fg),
    ]
    y_cur = 0.95
    for txt, is_hdr, col in lines:
        ax_info.text(
            0.04, y_cur, txt,
            transform=ax_info.transAxes,
            color=col,
            fontsize=9.2 if is_hdr else 8.1,
            fontweight="bold" if is_hdr else "normal",
            va="top",
            ha="left",
        )
        y_cur -= 0.105 if is_hdr else 0.090

    fig.subplots_adjust(left=0.06, right=0.98, top=0.94, bottom=0.08)
    return fig


def render_a3_sheet_png(
    project: CulvertProject,
    geom: CulvertGeometry,
    color_mode: ColorMode = "color",
    dpi: int = 150,
) -> bytes:
    """Xuất ảnh xem trước Khổ giấy A3 chuẩn có Khung tên (WYSIWYG trực tiếp từ PDF vector)."""
    pdf_bytes = export_pdf(project, geom=geom, color_mode=color_mode)
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    page = doc[0]
    mat = pymupdf.Matrix(dpi / 72.0, dpi / 72.0)
    pix = page.get_pixmap(matrix=mat, alpha=False)
    png_bytes = pix.tobytes("png")
    doc.close()
    return png_bytes
