"""2D engineering geometry engine for CulvertCAD Pro.

Computes canonical coordinates (in meters, Model Space) for:
1. Longitudinal Section (Mặt cắt dọc)
2. Plan View (Mặt bằng)
3. Cross Section (Mặt cắt ngang thân cống)
4. A3 Sheet Layout & Auto-scale recommendation
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from core.models import CulvertProject

Point2D = tuple[float, float]
Polygon2D = list[Point2D]


@dataclass
class LongitudinalGeometry:
    """Hình học Mặt cắt dọc cống (hệ tọa độ X: tim đường = 0, Z: cao độ thực, đơn vị m)."""

    # Road embankment & centerline
    road_profile: list[Point2D]
    road_pavement_marks: list[Point2D]  # (x, z) of road edge / shoulder breaks
    toe_left: Point2D
    toe_right: Point2D

    # Natural ground
    ground_polyline: list[Point2D]

    # Culvert barrel polygons
    roof_slab: Polygon2D
    base_slab: Polygon2D
    bedding_barrel: Polygon2D
    invert_line: list[Point2D]
    soffit_line: list[Point2D]

    # Headwalls (upper curb + lower footing + hidden side cheek)
    headwall_tl_polys: list[Polygon2D] = field(default_factory=list)
    headwall_hl_polys: list[Polygon2D] = field(default_factory=list)
    headwall_hidden_lines: list[tuple[Point2D, Point2D]] = field(default_factory=list)

    # Wingwalls
    wingwall_tl_poly: Polygon2D | None = None
    wingwall_hl_poly: Polygon2D | None = None

    # Aprons, cut-off walls, bedding, riprap
    apron_tl_poly: Polygon2D | None = None
    apron_hl_poly: Polygon2D | None = None
    apron_tl_bedding: Polygon2D | None = None
    apron_hl_bedding: Polygon2D | None = None
    cutoff_tl_poly: Polygon2D | None = None
    cutoff_hl_poly: Polygon2D | None = None
    riprap_tl_poly: Polygon2D | None = None
    riprap_hl_poly: Polygon2D | None = None

    # Extents
    x_min: float = 0.0
    x_max: float = 0.0
    z_min: float = 0.0
    z_max: float = 0.0


@dataclass
class PlanGeometry:
    """Hình học Mặt bằng cống (X dọc tim cống, Y vuông góc tim cống, đơn vị m)."""

    barrel_outer: Polygon2D
    barrel_hidden_lines: list[tuple[Point2D, Point2D]]

    headwall_tl: Polygon2D | None = None
    headwall_hl: Polygon2D | None = None

    wingwall_polys: list[Polygon2D] = field(default_factory=list)
    apron_polys: list[Polygon2D] = field(default_factory=list)
    cutoff_polys: list[Polygon2D] = field(default_factory=list)
    riprap_polys: list[Polygon2D] = field(default_factory=list)

    road_centerline: tuple[Point2D, Point2D] = ((0.0, -5.0), (0.0, 5.0))
    road_edge_lines: list[tuple[Point2D, Point2D]] = field(default_factory=list)
    road_shoulder_lines: list[tuple[Point2D, Point2D]] = field(default_factory=list)
    road_toe_lines: list[tuple[Point2D, Point2D]] = field(default_factory=list)

    x_min: float = 0.0
    x_max: float = 0.0
    y_min: float = 0.0
    y_max: float = 0.0


@dataclass
class CrossSectionGeometry:
    """Hình học Mặt cắt ngang thân cống (u ngang thân cống, z cao độ thực, đơn vị m)."""

    outer_box: Polygon2D
    cell_openings: list[Polygon2D]
    bedding_box: Polygon2D
    z_base_invert: float
    b_total: float
    h_total: float
    u_min: float
    u_max: float
    z_min: float
    z_max: float


@dataclass
class A3LayoutSpec:
    """Bố trí 3 hình chiếu và bảng thông số trên khổ A3 (tọa độ giấy mm)."""

    scale: int
    cross_section_scale: int
    # Usable region on A3 paper (mm)
    draw_x_min: float = 25.0
    draw_x_max: float = 410.0
    draw_y_min: float = 34.0
    draw_y_max: float = 287.0

    # Paper origins (mm) where model (0, 0) maps to
    # For longitudinal: (x_m, z_m) -> (long_ox + x_m * mm_per_m, long_oy + (z_m - long_z_ref) * mm_per_m)
    long_ox_mm: float = 150.0
    long_oy_mm: float = 195.0
    long_z_ref: float = 6.0
    long_box_mm: tuple[float, float, float, float] = (30.0, 155.0, 275.0, 275.0)

    # For plan: (x_m, y_m) -> (plan_ox + x_m * mm_per_m, plan_oy + y_m * mm_per_m)
    # plan_ox_mm == long_ox_mm to align road centerline X = 0!
    plan_ox_mm: float = 150.0
    plan_oy_mm: float = 90.0
    plan_box_mm: tuple[float, float, float, float] = (30.0, 42.0, 275.0, 140.0)

    # For cross-section: (u_m, z_m) -> (cs_ox + u_m * cs_mm_per_m, cs_oy + (z_m - cs_z_ref) * cs_mm_per_m)
    cs_ox_mm: float = 345.0
    cs_oy_mm: float = 215.0
    cs_z_ref: float = 6.0
    cs_box_mm: tuple[float, float, float, float] = (288.0, 170.0, 404.0, 275.0)

    # Survey table region (mm)
    table_box_mm: tuple[float, float, float, float] = (288.0, 42.0, 404.0, 158.0)

    fits_a3: bool = True
    recommended_scale: int = 100
    overflow_message: str = ""


@dataclass
class CulvertGeometry:
    """Toàn bộ kết quả tính toán hình học của một cống."""

    # Computed summary dimensions
    dx_cong: float
    x_barrel_tl: float
    x_barrel_mid: float
    x_barrel_hl: float
    l_tl: float
    l_hl: float
    l_total: float
    b_trai_eff: float
    b_phai_eff: float
    m_trai_eff: float
    m_phai_eff: float
    i1_pct: float
    i2_pct: float
    i_avg_pct: float
    z_top_tl: float
    z_top_tim: float
    z_top_hl: float
    h_dap_tim: float
    z_sc_tl_end: float
    z_sc_hl_end: float
    x_hw_tl_out: float
    x_hw_hl_out: float
    x_ww_tl_end: float
    x_ww_hl_end: float
    z_ww_tl_base_out: float
    z_ww_tl_top_out: float
    z_ww_hl_base_out: float
    z_ww_hl_top_out: float
    y_ww_tl_outer: float
    y_ww_hl_outer: float
    y_apron_tl_end: float
    y_apron_hl_end: float
    x_apron_tl_end: float
    x_apron_hl_end: float
    x_riprap_tl_end: float
    x_riprap_hl_end: float
    x_outer_min: float
    x_outer_max: float

    longitudinal: LongitudinalGeometry
    plan: PlanGeometry
    cross_section: CrossSectionGeometry
    layout: A3LayoutSpec


def interpolate_ground(points: list[Point2D], x: float) -> float:
    """Nội suy tuyến tính cao độ mặt đất tự nhiên tại vị trí x."""
    if not points:
        return 0.0
    if len(points) == 1:
        return points[0][1]
    if x <= points[0][0]:
        return points[0][1]
    if x >= points[-1][0]:
        return points[-1][1]
    for i in range(len(points) - 1):
        x0, z0 = points[i]
        x1, z1 = points[i + 1]
        if x0 <= x <= x1:
            if abs(x1 - x0) < 1e-9:
                return z0
            t = (x - x0) / (x1 - x0)
            return z0 + t * (z1 - z0)
    return points[-1][1]


def _find_slope_ground_intersection(
    x_shoulder: float,
    z_shoulder: float,
    m_slope: float,
    direction: int,  # -1 for left, +1 for right
    ground_pts: list[Point2D],
    fallback_z: float,
) -> Point2D:
    """Tìm giao điểm đường mái taluy với đường mặt đất tự nhiên."""
    # Slope line: z(s) = z_shoulder - s / m_slope where s = direction * (x - x_shoulder) >= 0
    max_s = max(40.0, abs(z_shoulder - fallback_z) * m_slope * 2.5 + 10.0)
    steps = 400
    prev_s = 0.0
    prev_x = x_shoulder
    prev_diff = z_shoulder - interpolate_ground(ground_pts, prev_x)

    if prev_diff <= 0:
        # Shoulder is already at or below ground: extend at least slightly
        s_min = max(1.0, abs(z_shoulder - fallback_z) * m_slope)
        x_end = x_shoulder + direction * s_min
        return (x_end, z_shoulder - s_min / m_slope)

    for k in range(1, steps + 1):
        s = max_s * k / steps
        x = x_shoulder + direction * s
        z_line = z_shoulder - s / m_slope
        z_g = interpolate_ground(ground_pts, x)
        diff = z_line - z_g
        if diff <= 0.0:
            # Linear interpolation between prev and current
            denom = prev_diff - diff
            frac = prev_diff / denom if abs(denom) > 1e-9 else 0.0
            s_hit = prev_s + frac * (s - prev_s)
            x_hit = x_shoulder + direction * s_hit
            z_hit = z_shoulder - s_hit / m_slope
            return (x_hit, z_hit)
        prev_s, prev_x, prev_diff = s, x, diff

    # Fallback if no intersection found
    s_fb = max(2.0, max(0.0, z_shoulder - fallback_z) * m_slope)
    return (x_shoulder + direction * s_fb, z_shoulder - s_fb / m_slope)


def _make_rect(x1: float, y1: float, x2: float, y2: float) -> Polygon2D:
    return [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]


def compute_geometry(project: CulvertProject) -> CulvertGeometry:
    """Tính toàn bộ hình học 3 hình chiếu và bố cục A3 cho công trình cống."""
    info = project.info
    road = project.road
    prof = project.profile
    sec = project.section
    hw = project.headwall
    ww = project.wingwall
    ap = project.apron

    b_phai, b_mat_phai, b_le_phai, z_vai_phai, m_phai = road.effective_right()
    b_trai = road.b_trai
    b_mat_trai = road.b_mat_trai
    b_le_trai = road.b_le_giaco_trai
    z_vai_trai = road.z_vai_trai
    m_trai = road.m_taluy_trai

    # Skew factor along culvert axis
    sin_a = max(math.sin(math.radians(info.goc_xien)), 0.35)
    b_trai_eff = b_trai / sin_a
    b_phai_eff = b_phai / sin_a
    m_trai_eff = m_trai / sin_a
    m_phai_eff = m_phai / sin_a

    # Culvert outer roof elevations at TL, Mid (culvert center), HL
    z_top_tl = prof.z_day_tl + sec.h0 + sec.t_nap
    z_top_tim = prof.z_day_tim + sec.h0 + sec.t_nap
    z_top_hl = prof.z_day_hl + sec.h0 + sec.t_nap

    # Determine barrel lengths L_TL and L_HL (computed at centered baseline, then shifted rigidly by dx_cong)
    if info.che_do_chieu_dai == "auto":
        l_tl = b_trai_eff + m_trai_eff * max(0.0, z_vai_trai - z_top_tl)
        l_hl = b_phai_eff + m_phai_eff * max(0.0, z_vai_phai - z_top_hl)
        l_tl = max(l_tl, b_trai_eff + 0.5)
        l_hl = max(l_hl, b_phai_eff + 0.5)
    else:
        l_tl = prof.l_tl
        l_hl = prof.l_hl

    dx_cong = float(info.dx_cong)
    x_barrel_mid = dx_cong
    x_barrel_tl = dx_cong - l_tl
    x_barrel_hl = dx_cong + l_hl

    # Compute culvert roof elevation directly under road centerline X = 0 (for cover check)
    if x_barrel_tl <= 0.0 <= x_barrel_mid and l_tl > 1e-6:
        t_cl = (0.0 - x_barrel_tl) / l_tl
        z_top_at_road_cl = z_top_tl + t_cl * (z_top_tim - z_top_tl)
    elif x_barrel_mid < 0.0 <= x_barrel_hl and l_hl > 1e-6:
        t_cl = (0.0 - x_barrel_mid) / l_hl
        z_top_at_road_cl = z_top_tim + t_cl * (z_top_hl - z_top_tim)
    else:
        z_top_at_road_cl = z_top_tim
    h_dap_tim = road.z_tim - z_top_at_road_cl

    l_total = l_tl + l_hl
    i1_pct = (prof.z_day_tl - prof.z_day_tim) / max(l_tl, 1e-6) * 100.0
    i2_pct = (prof.z_day_tim - prof.z_day_hl) / max(l_hl, 1e-6) * 100.0
    i_avg_pct = (prof.z_day_tl - prof.z_day_hl) / max(l_total, 1e-6) * 100.0

    # Natural ground points
    g_pts = project.ground.sorted_points()
    if len(g_pts) < 2:
        g_pts = [(-25.0, prof.z_day_tl), (25.0, prof.z_day_hl)]

    # Road embankment toes
    toe_left = _find_slope_ground_intersection(
        -b_trai_eff, z_vai_trai, m_trai_eff, -1, g_pts, prof.z_day_tl
    )
    toe_right = _find_slope_ground_intersection(
        b_phai_eff, z_vai_phai, m_phai_eff, +1, g_pts, prof.z_day_hl
    )

    # Road crown polyline
    road_profile: list[Point2D] = [
        toe_left,
        (-b_trai_eff, z_vai_trai),
        (0.0, road.z_tim),
        (b_phai_eff, z_vai_phai),
        toe_right,
    ]
    # Road pavement break marks along crown
    pavement_marks: list[Point2D] = []
    if 0.0 < b_mat_trai < b_trai:
        x_mt = -b_mat_trai / sin_a
        z_mt = road.z_tim + (z_vai_trai - road.z_tim) * (b_mat_trai / b_trai)
        pavement_marks.append((x_mt, z_mt))
    if 0.0 < b_mat_trai + b_le_trai < b_trai:
        x_lt = -(b_mat_trai + b_le_trai) / sin_a
        z_lt = road.z_tim + (z_vai_trai - road.z_tim) * ((b_mat_trai + b_le_trai) / b_trai)
        pavement_marks.append((x_lt, z_lt))
    if 0.0 < b_mat_phai < b_phai:
        x_mp = b_mat_phai / sin_a
        z_mp = road.z_tim + (z_vai_phai - road.z_tim) * (b_mat_phai / b_phai)
        pavement_marks.append((x_mp, z_mp))
    if 0.0 < b_mat_phai + b_le_phai < b_phai:
        x_lp = (b_mat_phai + b_le_phai) / sin_a
        z_lp = road.z_tim + (z_vai_phai - road.z_tim) * ((b_mat_phai + b_le_phai) / b_phai)
        pavement_marks.append((x_lp, z_lp))

    # Barrel longitudinal polygons (shifted rigidly by dx_cong; 3-point profile supports sagged culverts)
    invert_line: list[Point2D] = [
        (x_barrel_tl, prof.z_day_tl),
        (x_barrel_mid, prof.z_day_tim),
        (x_barrel_hl, prof.z_day_hl),
    ]
    soffit_line: list[Point2D] = [
        (x_barrel_tl, prof.z_day_tl + sec.h0),
        (x_barrel_mid, prof.z_day_tim + sec.h0),
        (x_barrel_hl, prof.z_day_hl + sec.h0),
    ]
    roof_slab: Polygon2D = [
        (x_barrel_tl, prof.z_day_tl + sec.h0),
        (x_barrel_mid, prof.z_day_tim + sec.h0),
        (x_barrel_hl, prof.z_day_hl + sec.h0),
        (x_barrel_hl, z_top_hl),
        (x_barrel_mid, z_top_tim),
        (x_barrel_tl, z_top_tl),
    ]
    base_slab: Polygon2D = [
        (x_barrel_tl, prof.z_day_tl),
        (x_barrel_mid, prof.z_day_tim),
        (x_barrel_hl, prof.z_day_hl),
        (x_barrel_hl, prof.z_day_hl - sec.t_day),
        (x_barrel_mid, prof.z_day_tim - sec.t_day),
        (x_barrel_tl, prof.z_day_tl - sec.t_day),
    ]
    bedding_barrel: Polygon2D = []
    if sec.t_dem_than > 0:
        bedding_barrel = [
            (x_barrel_tl, prof.z_day_tl - sec.t_day),
            (x_barrel_mid, prof.z_day_tim - sec.t_day),
            (x_barrel_hl, prof.z_day_hl - sec.t_day),
            (x_barrel_hl, prof.z_day_hl - sec.t_day - sec.t_dem_than),
            (x_barrel_mid, prof.z_day_tim - sec.t_day - sec.t_dem_than),
            (x_barrel_tl, prof.z_day_tl - sec.t_day - sec.t_dem_than),
        ]

    # Headwalls (longitudinal)
    hw_tl_polys: list[Polygon2D] = []
    hw_hl_polys: list[Polygon2D] = []
    hw_hidden: list[tuple[Point2D, Point2D]] = []

    x_hw_tl_out = x_barrel_tl
    if hw.has_tl:
        x_hw_tl_out = x_barrel_tl - hw.t_td
        d_m = max(hw.d_mong, sec.t_day + sec.t_dem_than)
        # Upper headwall curb above soffit
        hw_tl_polys.append(
            _make_rect(x_hw_tl_out, prof.z_day_tl + sec.h0, x_barrel_tl, z_top_tl + hw.h_go)
        )
        # Lower headwall foundation below invert
        hw_tl_polys.append(
            _make_rect(x_hw_tl_out, prof.z_day_tl - d_m, x_barrel_tl, prof.z_day_tl)
        )
        # Hidden vertical projection of headwall cheek across opening
        hw_hidden.append(
            ((x_hw_tl_out, prof.z_day_tl), (x_hw_tl_out, prof.z_day_tl + sec.h0))
        )

    x_hw_hl_out = x_barrel_hl
    if hw.has_hl:
        x_hw_hl_out = x_barrel_hl + hw.t_td
        d_m = max(hw.d_mong, sec.t_day + sec.t_dem_than)
        hw_hl_polys.append(
            _make_rect(x_barrel_hl, prof.z_day_hl + sec.h0, x_hw_hl_out, z_top_hl + hw.h_go)
        )
        hw_hl_polys.append(
            _make_rect(x_barrel_hl, prof.z_day_hl - d_m, x_hw_hl_out, prof.z_day_hl)
        )
        hw_hidden.append(
            ((x_hw_hl_out, prof.z_day_hl), (x_hw_hl_out, prof.z_day_hl + sec.h0))
        )

    # Aprons, cut-offs & riprap (longitudinal)
    z_sc_tl_end = prof.z_day_tl
    z_sc_hl_end = prof.z_day_hl
    x_apron_tl_end = x_hw_tl_out
    x_apron_hl_end = x_hw_hl_out
    x_riprap_tl_end = x_hw_tl_out
    x_riprap_hl_end = x_hw_hl_out

    apron_tl_poly = apron_hl_poly = None
    apron_tl_bed = apron_hl_bed = None
    cutoff_tl_poly = cutoff_hl_poly = None
    riprap_tl_poly = riprap_hl_poly = None

    if ap.enabled:
        slope_sc = ap.i_sc_pct / 100.0
        if ap.l_sc_tl > 0:
            x_apron_tl_end = x_hw_tl_out - ap.l_sc_tl
            z_sc_tl_end = prof.z_day_tl + ap.l_sc_tl * slope_sc
            apron_tl_poly = [
                (x_apron_tl_end, z_sc_tl_end),
                (x_hw_tl_out, prof.z_day_tl),
                (x_hw_tl_out, prof.z_day_tl - ap.t_sc),
                (x_apron_tl_end, z_sc_tl_end - ap.t_sc),
            ]
            if ap.t_dem > 0:
                apron_tl_bed = [
                    (x_apron_tl_end, z_sc_tl_end - ap.t_sc),
                    (x_hw_tl_out, prof.z_day_tl - ap.t_sc),
                    (x_hw_tl_out, prof.z_day_tl - ap.t_sc - ap.t_dem),
                    (x_apron_tl_end, z_sc_tl_end - ap.t_sc - ap.t_dem),
                ]
            if ap.b_ck > 0 and ap.h_ck > 0:
                h_eff = max(ap.h_ck, ap.t_sc + ap.t_dem)
                cutoff_tl_poly = _make_rect(
                    x_apron_tl_end,
                    z_sc_tl_end - h_eff,
                    x_apron_tl_end + ap.b_ck,
                    z_sc_tl_end - ap.t_sc,
                )
        if ap.l_gc_tl > 0 and ap.t_gc > 0:
            x_riprap_tl_end = x_apron_tl_end - ap.l_gc_tl
            riprap_tl_poly = [
                (x_riprap_tl_end, z_sc_tl_end),
                (x_apron_tl_end, z_sc_tl_end),
                (x_apron_tl_end, z_sc_tl_end - ap.t_gc),
                (x_riprap_tl_end, z_sc_tl_end - ap.t_gc),
            ]

        if ap.l_sc_hl > 0:
            x_apron_hl_end = x_hw_hl_out + ap.l_sc_hl
            z_sc_hl_end = prof.z_day_hl - ap.l_sc_hl * slope_sc
            apron_hl_poly = [
                (x_hw_hl_out, prof.z_day_hl),
                (x_apron_hl_end, z_sc_hl_end),
                (x_apron_hl_end, z_sc_hl_end - ap.t_sc),
                (x_hw_hl_out, prof.z_day_hl - ap.t_sc),
            ]
            if ap.t_dem > 0:
                apron_hl_bed = [
                    (x_hw_hl_out, prof.z_day_hl - ap.t_sc),
                    (x_apron_hl_end, z_sc_hl_end - ap.t_sc),
                    (x_apron_hl_end, z_sc_hl_end - ap.t_sc - ap.t_dem),
                    (x_hw_hl_out, prof.z_day_hl - ap.t_sc - ap.t_dem),
                ]
            if ap.b_ck > 0 and ap.h_ck > 0:
                h_eff = max(ap.h_ck, ap.t_sc + ap.t_dem)
                cutoff_hl_poly = _make_rect(
                    x_apron_hl_end - ap.b_ck,
                    z_sc_hl_end - h_eff,
                    x_apron_hl_end,
                    z_sc_hl_end - ap.t_sc,
                )
        if ap.l_gc_hl > 0 and ap.t_gc > 0:
            x_riprap_hl_end = x_apron_hl_end + ap.l_gc_hl
            riprap_hl_poly = [
                (x_apron_hl_end, z_sc_hl_end),
                (x_riprap_hl_end, z_sc_hl_end),
                (x_riprap_hl_end, z_sc_hl_end - ap.t_gc),
                (x_apron_hl_end, z_sc_hl_end - ap.t_gc),
            ]

    # Wingwalls (longitudinal elevation)
    ww_tl_poly = ww_hl_poly = None
    x_ww_tl_end = x_hw_tl_out
    x_ww_hl_end = x_hw_hl_out
    z_ww_tl_base_out = prof.z_day_tl
    z_ww_tl_top_out = z_top_tl
    z_ww_hl_base_out = prof.z_day_hl
    z_ww_hl_top_out = z_top_hl
    slope_sc = ap.i_sc_pct / 100.0 if ap.enabled else 0.0
    if ww.has_tl:
        x_ww_tl_end = x_hw_tl_out - ww.l_tc_tl
        z_top_in = z_top_tl + (hw.h_go if hw.has_tl else 0.0)
        z_ww_tl_base_out = prof.z_day_tl + min(ww.l_tc_tl, ap.l_sc_tl if ap.enabled else 0.0) * slope_sc
        z_ww_tl_top_out = z_ww_tl_base_out + ww.h_tc_ngoai
        z_bot_in = prof.z_day_tl - ww.d_mong
        z_bot_out = z_ww_tl_base_out - ww.d_mong
        ww_tl_poly = [
            (x_ww_tl_end, z_bot_out),
            (x_hw_tl_out, z_bot_in),
            (x_hw_tl_out, z_top_in),
            (x_ww_tl_end, z_ww_tl_top_out),
        ]
    if ww.has_hl:
        l_ww_hl = ww.eff_l_hl
        x_ww_hl_end = x_hw_hl_out + l_ww_hl
        z_top_in = z_top_hl + (hw.h_go if hw.has_hl else 0.0)
        z_ww_hl_base_out = prof.z_day_hl - min(l_ww_hl, ap.l_sc_hl if ap.enabled else 0.0) * slope_sc
        z_ww_hl_top_out = z_ww_hl_base_out + ww.h_tc_ngoai
        z_bot_in = prof.z_day_hl - ww.d_mong
        z_bot_out = z_ww_hl_base_out - ww.d_mong
        ww_hl_poly = [
            (x_hw_hl_out, z_bot_in),
            (x_ww_hl_end, z_bot_out),
            (x_ww_hl_end, z_ww_hl_top_out),
            (x_hw_hl_out, z_top_in),
        ]

    # Collect longitudinal extents
    struct_x_pts = [
        x_barrel_tl,
        x_barrel_hl,
        x_hw_tl_out,
        x_hw_hl_out,
        x_ww_tl_end,
        x_ww_hl_end,
        x_apron_tl_end,
        x_apron_hl_end,
        x_riprap_tl_end,
        x_riprap_hl_end,
    ]
    x_outer_min = min(struct_x_pts)
    x_outer_max = max(struct_x_pts)
    all_x = [toe_left[0], toe_right[0]] + struct_x_pts

    x_struct_min = min(all_x) - 0.8
    x_struct_max = max(all_x) + 0.8

    # Build ground polyline covering [x_struct_min, x_struct_max]
    ground_poly: list[Point2D] = [(x_struct_min, interpolate_ground(g_pts, x_struct_min))]
    for gx, gz in g_pts:
        if x_struct_min < gx < x_struct_max:
            ground_poly.append((gx, gz))
    ground_poly.append((x_struct_max, interpolate_ground(g_pts, x_struct_max)))

    all_z = [p[1] for p in road_profile] + [p[1] for p in ground_poly] + [
        z_top_tl + (hw.h_go if hw.has_tl else 0.0),
        z_top_hl + (hw.h_go if hw.has_hl else 0.0),
        prof.z_day_tl - sec.t_day - sec.t_dem_than,
        prof.z_day_tim - sec.t_day - sec.t_dem_than,
        prof.z_day_hl - sec.t_day - sec.t_dem_than,
        z_sc_tl_end - (ap.h_ck if ap.enabled else 0.0),
        z_sc_hl_end - (ap.h_ck if ap.enabled else 0.0),
    ]
    if hw.has_tl:
        all_z.append(prof.z_day_tl - hw.d_mong)
    if hw.has_hl:
        all_z.append(prof.z_day_hl - hw.d_mong)
    if ww_tl_poly:
        all_z.extend(p[1] for p in ww_tl_poly)
    if ww_hl_poly:
        all_z.extend(p[1] for p in ww_hl_poly)

    long_geom = LongitudinalGeometry(
        road_profile=road_profile,
        road_pavement_marks=pavement_marks,
        toe_left=toe_left,
        toe_right=toe_right,
        ground_polyline=ground_poly,
        roof_slab=roof_slab,
        base_slab=base_slab,
        bedding_barrel=bedding_barrel,
        invert_line=invert_line,
        soffit_line=soffit_line,
        headwall_tl_polys=hw_tl_polys,
        headwall_hl_polys=hw_hl_polys,
        headwall_hidden_lines=hw_hidden,
        wingwall_tl_poly=ww_tl_poly,
        wingwall_hl_poly=ww_hl_poly,
        apron_tl_poly=apron_tl_poly,
        apron_hl_poly=apron_hl_poly,
        apron_tl_bedding=apron_tl_bed,
        apron_hl_bedding=apron_hl_bed,
        cutoff_tl_poly=cutoff_tl_poly,
        cutoff_hl_poly=cutoff_hl_poly,
        riprap_tl_poly=riprap_tl_poly,
        riprap_hl_poly=riprap_hl_poly,
        x_min=x_struct_min,
        x_max=x_struct_max,
        z_min=min(all_z),
        z_max=max(all_z),
    )

    # ------------------------------------------------------------------
    # 2. Plan View Geometry (Mặt bằng)
    # ------------------------------------------------------------------
    b_tong = sec.total_outer_width
    half_b = b_tong / 2.0
    barrel_outer = _make_rect(x_barrel_tl, -half_b, x_barrel_hl, half_b)

    # Hidden lines for inner faces of culvert walls in plan
    barrel_hidden: list[tuple[Point2D, Point2D]] = []
    y_cursor = -half_b + sec.t_vach_ngoai
    for cell_idx in range(sec.so_cua):
        barrel_hidden.append(((x_barrel_tl, y_cursor), (x_barrel_hl, y_cursor)))
        y_cursor += sec.b0
        barrel_hidden.append(((x_barrel_tl, y_cursor), (x_barrel_hl, y_cursor)))
        if cell_idx < sec.so_cua - 1:
            y_cursor += sec.t_vach_giua

    plan_hw_tl = None
    plan_hw_hl = None
    half_hw = half_b + hw.e_vai
    if hw.has_tl:
        plan_hw_tl = _make_rect(x_hw_tl_out, -half_hw, x_barrel_tl, half_hw)
    if hw.has_hl:
        plan_hw_hl = _make_rect(x_barrel_hl, -half_hw, x_hw_hl_out, half_hw)

    # Wingwalls in plan (flared at goc_loe)
    tan_a = math.tan(math.radians(ww.goc_loe))
    cos_a = max(math.cos(math.radians(ww.goc_loe)), 0.25)
    t_proj_y = ww.t_tc / cos_a

    ww_plan_polys: list[Polygon2D] = []
    apron_plan_polys: list[Polygon2D] = []
    cutoff_plan_polys: list[Polygon2D] = []
    riprap_plan_polys: list[Polygon2D] = []

    y_attach = half_b  # inner face of wingwall starts flush with culvert outer wall
    y_max_plan = max(half_hw, half_b) + 1.5
    y_ww_tl_outer = half_b
    y_ww_hl_outer = half_b
    y_apron_tl_end = half_b
    y_apron_hl_end = half_b

    if ww.has_tl:
        x0 = x_hw_tl_out
        x1 = x_hw_tl_out - ww.l_tc_tl
        y1 = y_attach + ww.l_tc_tl * tan_a
        y_ww_tl_outer = y1 + t_proj_y
        y_max_plan = max(y_max_plan, y_ww_tl_outer + 0.9)
        for sign in (+1.0, -1.0):
            ww_plan_polys.append(
                [
                    (x0, sign * y_attach),
                    (x1, sign * y1),
                    (x1, sign * (y1 + t_proj_y)),
                    (x0, sign * (y_attach + t_proj_y)),
                ]
            )

    if ww.has_hl:
        x0 = x_hw_hl_out
        l_ww_hl = ww.eff_l_hl
        x1 = x_hw_hl_out + l_ww_hl
        y1 = y_attach + l_ww_hl * tan_a
        y_ww_hl_outer = y1 + t_proj_y
        y_max_plan = max(y_max_plan, y_ww_hl_outer + 0.9)
        for sign in (+1.0, -1.0):
            ww_plan_polys.append(
                [
                    (x0, sign * y_attach),
                    (x1, sign * y1),
                    (x1, sign * (y1 + t_proj_y)),
                    (x0, sign * (y_attach + t_proj_y)),
                ]
            )

    # Aprons, cut-off walls & riprap in plan view
    if ap.enabled:
        if ap.l_sc_tl > 0:
            flare_len = min(ap.l_sc_tl, ww.l_tc_tl) if ww.has_tl else ap.l_sc_tl * 0.5
            y_end_tl = y_attach + flare_len * (tan_a if ww.has_tl else 0.35)
            y_apron_tl_end = y_end_tl
            y_max_plan = max(y_max_plan, y_end_tl + 0.9)
            apron_plan_polys.append(
                [
                    (x_hw_tl_out, -y_attach),
                    (x_apron_tl_end, -y_end_tl),
                    (x_apron_tl_end, y_end_tl),
                    (x_hw_tl_out, y_attach),
                ]
            )
            if ap.b_ck > 0 and ap.h_ck > 0:
                cutoff_plan_polys.append(
                    _make_rect(x_apron_tl_end, -y_end_tl, x_apron_tl_end + ap.b_ck, y_end_tl)
                )
            if ap.l_gc_tl > 0:
                riprap_plan_polys.append(
                    _make_rect(x_riprap_tl_end, -y_end_tl, x_apron_tl_end, y_end_tl)
                )
        elif ap.l_gc_tl > 0:
            y_apron_tl_end = y_attach
            riprap_plan_polys.append(
                _make_rect(x_riprap_tl_end, -y_attach, x_hw_tl_out, y_attach)
            )

        if ap.l_sc_hl > 0:
            l_ww_hl = ww.eff_l_hl
            flare_len = min(ap.l_sc_hl, l_ww_hl) if ww.has_hl else ap.l_sc_hl * 0.5
            y_end_hl = y_attach + flare_len * (tan_a if ww.has_hl else 0.35)
            y_apron_hl_end = y_end_hl
            y_max_plan = max(y_max_plan, y_end_hl + 0.9)
            apron_plan_polys.append(
                [
                    (x_hw_hl_out, -y_attach),
                    (x_apron_hl_end, -y_end_hl),
                    (x_apron_hl_end, y_end_hl),
                    (x_hw_hl_out, y_attach),
                ]
            )
            if ap.b_ck > 0 and ap.h_ck > 0:
                cutoff_plan_polys.append(
                    _make_rect(x_apron_hl_end - ap.b_ck, -y_end_hl, x_apron_hl_end, y_end_hl)
                )
            if ap.l_gc_hl > 0:
                riprap_plan_polys.append(
                    _make_rect(x_apron_hl_end, -y_end_hl, x_riprap_hl_end, y_end_hl)
                )
        elif ap.l_gc_hl > 0:
            y_apron_hl_end = y_attach
            riprap_plan_polys.append(
                _make_rect(x_hw_hl_out, -y_attach, x_riprap_hl_end, y_attach)
            )

    # Road lines in plan view (tilted if skewed)
    y_road_span = y_max_plan + 0.6
    cot_a = math.cos(math.radians(info.goc_xien)) / sin_a

    def _road_line(x_at_y0: float) -> tuple[Point2D, Point2D]:
        return (
            (x_at_y0 - y_road_span * cot_a, -y_road_span),
            (x_at_y0 + y_road_span * cot_a, y_road_span),
        )

    road_centerline = _road_line(0.0)
    road_edge_lines: list[tuple[Point2D, Point2D]] = []
    if 0.0 < b_mat_trai < b_trai:
        road_edge_lines.append(_road_line(-b_mat_trai / sin_a))
    if 0.0 < b_mat_phai < b_phai:
        road_edge_lines.append(_road_line(b_mat_phai / sin_a))
    road_shoulder_lines = [_road_line(-b_trai_eff), _road_line(b_phai_eff)]
    road_toe_lines = [_road_line(toe_left[0]), _road_line(toe_right[0])]

    plan_geom = PlanGeometry(
        barrel_outer=barrel_outer,
        barrel_hidden_lines=barrel_hidden,
        headwall_tl=plan_hw_tl,
        headwall_hl=plan_hw_hl,
        wingwall_polys=ww_plan_polys,
        apron_polys=apron_plan_polys,
        cutoff_polys=cutoff_plan_polys,
        riprap_polys=riprap_plan_polys,
        road_centerline=road_centerline,
        road_edge_lines=road_edge_lines,
        road_shoulder_lines=road_shoulder_lines,
        road_toe_lines=road_toe_lines,
        x_min=x_struct_min,
        x_max=x_struct_max,
        y_min=-y_road_span,
        y_max=y_road_span,
    )

    # ------------------------------------------------------------------
    # 3. Cross-Section Geometry (Mặt cắt ngang thân cống)
    # ------------------------------------------------------------------
    h_tong = sec.total_outer_height
    z0 = prof.z_day_tim
    outer_box = _make_rect(-half_b, z0 - sec.t_day, half_b, z0 + sec.h0 + sec.t_nap)

    # Bedding under barrel in cross-section (15 cm lateral projection each side)
    bed_ext = 0.15 if sec.t_dem_than > 0 else 0.0
    bedding_box = (
        _make_rect(
            -half_b - bed_ext,
            z0 - sec.t_day - sec.t_dem_than,
            half_b + bed_ext,
            z0 - sec.t_day,
        )
        if sec.t_dem_than > 0
        else []
    )

    # Chamfered cell openings (supports separate top & bottom horizontal/vertical haunches!)
    ctx, cty, cdx, cdy = sec.effective_chamfers()
    cells: list[Polygon2D] = []
    u_cur = -half_b + sec.t_vach_ngoai
    for cell_idx in range(sec.so_cua):
        u0, u1 = u_cur, u_cur + sec.b0
        z_bot, z_top = z0, z0 + sec.h0
        poly: Polygon2D = []
        # Bottom-left -> Bottom-right
        if cdx > 1e-4 and cdy > 1e-4:
            poly.extend([(u0 + cdx, z_bot), (u1 - cdx, z_bot), (u1, z_bot + cdy)])
        else:
            poly.extend([(u0, z_bot), (u1, z_bot)])
        # Top-right -> Top-left
        if ctx > 1e-4 and cty > 1e-4:
            poly.extend([(u1, z_top - cty), (u1 - ctx, z_top), (u0 + ctx, z_top), (u0, z_top - cty)])
        else:
            poly.extend([(u1, z_top), (u0, z_top)])
        # Close back to bottom-left corner
        if cdx > 1e-4 and cdy > 1e-4:
            poly.append((u0, z_bot + cdy))
        cells.append(poly)
        u_cur = u1 + sec.t_vach_giua

    cs_geom = CrossSectionGeometry(
        outer_box=outer_box,
        cell_openings=cells,
        bedding_box=bedding_box,
        z_base_invert=z0,
        b_total=b_tong,
        h_total=h_tong,
        u_min=-half_b - bed_ext,
        u_max=half_b + bed_ext,
        z_min=z0 - sec.t_day - sec.t_dem_than,
        z_max=z0 + sec.h0 + sec.t_nap,
    )

    # ------------------------------------------------------------------
    # 4. A3 Sheet Layout Calculation (mm coordinates)
    # ------------------------------------------------------------------
    layout = compute_a3_layout(info.ty_le, long_geom, plan_geom, cs_geom)

    return CulvertGeometry(
        dx_cong=dx_cong,
        x_barrel_tl=x_barrel_tl,
        x_barrel_mid=x_barrel_mid,
        x_barrel_hl=x_barrel_hl,
        l_tl=l_tl,
        l_hl=l_hl,
        l_total=l_total,
        b_trai_eff=b_trai_eff,
        b_phai_eff=b_phai_eff,
        m_trai_eff=m_trai_eff,
        m_phai_eff=m_phai_eff,
        i1_pct=i1_pct,
        i2_pct=i2_pct,
        i_avg_pct=i_avg_pct,
        z_top_tl=z_top_tl,
        z_top_tim=z_top_tim,
        z_top_hl=z_top_hl,
        h_dap_tim=h_dap_tim,
        z_sc_tl_end=z_sc_tl_end,
        z_sc_hl_end=z_sc_hl_end,
        x_hw_tl_out=x_hw_tl_out,
        x_hw_hl_out=x_hw_hl_out,
        x_ww_tl_end=x_ww_tl_end,
        x_ww_hl_end=x_ww_hl_end,
        z_ww_tl_base_out=z_ww_tl_base_out,
        z_ww_tl_top_out=z_ww_tl_top_out,
        z_ww_hl_base_out=z_ww_hl_base_out,
        z_ww_hl_top_out=z_ww_hl_top_out,
        y_ww_tl_outer=y_ww_tl_outer,
        y_ww_hl_outer=y_ww_hl_outer,
        y_apron_tl_end=y_apron_tl_end,
        y_apron_hl_end=y_apron_hl_end,
        x_apron_tl_end=x_apron_tl_end,
        x_apron_hl_end=x_apron_hl_end,
        x_riprap_tl_end=x_riprap_tl_end,
        x_riprap_hl_end=x_riprap_hl_end,
        x_outer_min=x_outer_min,
        x_outer_max=x_outer_max,
        longitudinal=long_geom,
        plan=plan_geom,
        cross_section=cs_geom,
        layout=layout,
    )


def _check_scale_fits(
    scale: int,
    long_g: LongitudinalGeometry,
    plan_g: PlanGeometry,
    left_w_avail: float,
    left_h_avail: float,
) -> tuple[bool, float, float]:
    """Kiểm tra tỷ lệ 1:scale có vừa cột trái của khổ A3 hay không."""
    mm_per_m = 1000.0 / scale
    # Allow ~10 mm for side labels horizontally, ~50 mm vertically (2 views + titles + dim chains)
    req_w = (long_g.x_max - long_g.x_min) * mm_per_m + 10.0
    req_h = (
        (long_g.z_max - long_g.z_min) * mm_per_m
        + (plan_g.y_max - plan_g.y_min) * mm_per_m
        + 50.0
    )
    return (req_w <= left_w_avail and req_h <= left_h_avail), req_w, req_h


def compute_a3_layout(
    scale: int,
    long_g: LongitudinalGeometry,
    plan_g: PlanGeometry,
    cs_g: CrossSectionGeometry,
) -> A3LayoutSpec:
    """Tính tọa độ bố cục 3 hình chiếu và bảng thông số trong vùng vẽ hữu dụng 385x253 mm."""
    # Usable A3 area: X in [25, 410] (385mm), Y in [34, 287] (253mm)
    pad = 4.0
    # Right column width for cross-section & survey table
    right_w = 98.0
    gap_col = 5.0

    left_x0 = 25.0 + pad
    left_x1 = 410.0 - pad - right_w - gap_col  # 303.0 -> width 274 mm
    right_x0 = left_x1 + gap_col               # 308.0
    right_x1 = 410.0 - pad                     # 406.0

    y_bot = 34.0 + pad   # 38.0
    y_top = 287.0 - pad  # 283.0

    left_w = left_x1 - left_x0   # 274 mm
    left_h = y_top - y_bot       # 245 mm

    mm_per_m = 1000.0 / scale
    fits, req_w, req_h = _check_scale_fits(scale, long_g, plan_g, left_w, left_h)

    # Recommend best standard scale
    rec_scale = 200
    for cand in (50, 100, 150, 200, 250, 300, 500):
        ok, _, _ = _check_scale_fits(cand, long_g, plan_g, left_w, left_h)
        if ok:
            rec_scale = cand
            break

    overflow_msg = ""
    if not fits:
        overflow_msg = (
            f"Ở tỷ lệ 1:{scale}, bản vẽ cần ~{req_w:.0f}×{req_h:.0f} mm "
            f"(vùng vẽ trái: {left_w:.0f}×{left_h:.0f} mm). "
            f"Đề xuất dùng tỷ lệ 1:{rec_scale}."
        )

    # Center X = 0 horizontally in left column based on structure midpoint
    struct_x_mid = 0.5 * (long_g.x_min + long_g.x_max)
    left_center_x = 0.5 * (left_x0 + left_x1)
    ox_mm = left_center_x - struct_x_mid * mm_per_m

    # Vertical distribution between Longitudinal (top) and Plan (bottom)
    long_h_mm = (long_g.z_max - long_g.z_min) * mm_per_m
    plan_h_mm = (plan_g.y_max - plan_g.y_min) * mm_per_m
    long_zone_h = max(long_h_mm + 26.0, left_h * 0.48)
    plan_zone_h = max(plan_h_mm + 22.0, left_h * 0.46)
    total_zones = long_zone_h + plan_zone_h + 6.0
    if total_zones > left_h:
        ratio = (left_h - 6.0) / (long_zone_h + plan_zone_h)
        long_zone_h *= ratio
        plan_zone_h *= ratio

    # Plan box at bottom, Long box at top
    plan_y0 = y_bot
    plan_y1 = plan_y0 + plan_zone_h
    long_y0 = plan_y1 + 6.0
    long_y1 = y_top

    # Place longitudinal baseline so geometry sits centered vertically with room for 3 bottom dim chains
    long_z_mid = 0.5 * (long_g.z_min + long_g.z_max)
    long_oy_mm = 0.5 * (long_y0 + long_y1) + 4.0

    # Place plan Y = 0 slightly higher so 3 bottom dim chains stay cleanly above titleblock Y = 34 mm
    plan_oy_mm = 0.5 * (plan_y0 + plan_y1) + 4.5

    # Cross section on top-right: choose detail scale so cross-section looks crisp and fits
    cs_y0 = 166.0
    cs_y1 = y_top
    cs_avail_w = (right_x1 - right_x0) - 26.0
    cs_avail_h = (cs_y1 - cs_y0) - 28.0
    cs_scale = 50
    for cand_cs in (25, 50, 75, 100, 150, 200):
        c_mm = 1000.0 / cand_cs
        if (cs_g.u_max - cs_g.u_min) * c_mm <= cs_avail_w and (
            cs_g.z_max - cs_g.z_min
        ) * c_mm <= cs_avail_h:
            cs_scale = cand_cs
            break
    else:
        cs_scale = 200

    cs_ox_mm = 0.5 * (right_x0 + right_x1) + 3.0
    cs_z_mid = 0.5 * (cs_g.z_min + cs_g.z_max)
    cs_oy_mm = 0.5 * (cs_y0 + cs_y1) - 2.0

    return A3LayoutSpec(
        scale=scale,
        cross_section_scale=cs_scale,
        long_ox_mm=ox_mm,
        long_oy_mm=long_oy_mm,
        long_z_ref=long_z_mid,
        long_box_mm=(left_x0, long_y0, left_x1, long_y1),
        plan_ox_mm=ox_mm,
        plan_oy_mm=plan_oy_mm,
        plan_box_mm=(left_x0, plan_y0, left_x1, plan_y1),
        cs_ox_mm=cs_ox_mm,
        cs_oy_mm=cs_oy_mm,
        cs_z_ref=cs_z_mid,
        cs_box_mm=(right_x0, cs_y0, right_x1, cs_y1),
        table_box_mm=(right_x0, y_bot, right_x1, cs_y0 - 6.0),
        fits_a3=fits,
        recommended_scale=rec_scale,
        overflow_message=overflow_msg,
    )
