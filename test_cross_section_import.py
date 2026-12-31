"""End-to-end verification test for CAD Cross-Section Importer using `trac ngang chuan.dxf`."""

from __future__ import annotations

from pathlib import Path

import ezdxf
import matplotlib.pyplot as plt
import pymupdf

from core.cross_section_importer import (
    apply_cross_section_to_project,
    import_cross_section,
    list_dxf_layers,
    render_cross_section_overlay_figure,
)
from core.dxf_exporter import export_dxf
from core.geometry import compute_geometry
from core.models import CulvertProject
from core.pdf_exporter import export_pdf
from core.preview import render_a3_sheet_png

OUT_DIR = Path("output_test")
OUT_DIR.mkdir(exist_ok=True)


def test_import_trac_ngang_chuan() -> None:
    dxf_path = Path("trac ngang chuan.dxf")
    assert dxf_path.is_file(), "Thiếu file mẫu trac ngang chuan.dxf!"

    layers = list_dxf_layers(dxf_path)
    assert "plinetntn" in layers and "Mat duong 1 Trai" in layers

    imp = import_cross_section(dxf_path)

    # Verify exact extracted engineering numbers against trac ngang chuan.dxf
    assert imp.ly_trinh == "KM0+087.90", f"Station mismatch: {imp.ly_trinh}"
    assert imp.unit_detected == "m" and abs(imp.unit_scale - 1.0) < 1e-6
    assert abs(imp.z_tim - 9.535) < 0.01, f"Z_tim mismatch: {imp.z_tim}"
    assert abs(imp.z_vai_trai - 9.616) < 0.01, f"Z_vai_trai mismatch: {imp.z_vai_trai}"
    assert abs(imp.z_vai_phai - 9.616) < 0.01, f"Z_vai_phai mismatch: {imp.z_vai_phai}"
    assert abs(imp.b_nen - 27.0) < 0.02, f"B_nen mismatch: {imp.b_nen}"
    assert abs(imp.b_trai - 13.5) < 0.02
    assert abs(imp.b_phai - 13.5) < 0.02
    assert abs(imp.b_mat - 14.4) < 0.02, f"B_mat mismatch: {imp.b_mat}"
    assert abs(imp.b_mat_trai - 7.2) < 0.02
    assert abs(imp.b_mat_phai - 7.2) < 0.02
    assert abs(imp.b_le_giaco_trai - 0.30) < 0.02
    assert abs(imp.b_le_giaco_phai - 0.30) < 0.02
    assert abs(imp.b_le_ngoai_trai - 6.00) < 0.02
    assert abs(imp.b_le_ngoai_phai - 6.00) < 0.02
    assert abs(imp.i_mat_trai_pct - 2.0) < 0.05
    assert abs(imp.i_mat_phai_pct - 2.0) < 0.05
    assert abs(imp.i_le_trai_pct - 2.0) < 0.05
    assert abs(imp.i_le_phai_pct - 2.0) < 0.05
    assert abs(imp.m_taluy_trai - 1.50) < 0.02
    assert abs(imp.m_taluy_phai - 1.50) < 0.02
    assert imp.dtn_raw_count == 20
    assert len(imp.dtn_points) == 18  # 2 near-duplicate vertices (<0.05m) cleaned!
    # Verify strictly ascending X in ĐTN
    xs = [p[0] for p in imp.dtn_points]
    assert xs == sorted(xs) and xs[0] < -20.0 and xs[-1] > 20.0

    # Render overlay verification chart
    fig = render_cross_section_overlay_figure(imp)
    fig.savefig(OUT_DIR / "xs_import_overlay.png", dpi=130)
    plt.close(fig)

    # Apply to CulvertProject & export full DXF + PDF A3 (auto scale 1:200 fits 27m road nicely!)
    proj = CulvertProject()
    notes = apply_cross_section_to_project(proj, imp, sync_station=True, auto_adjust_culvert_if_invalid=True)
    proj.info.ty_le = 200  # 27m wide urban road fits cleanly on A3 at 1:200!
    geom = compute_geometry(proj)

    dxf_out = OUT_DIR / "xs_import_synced.dxf"
    pdf_out = OUT_DIR / "xs_import_synced_CTB.pdf"
    export_dxf(proj, geom=geom, output_path=dxf_out)
    export_pdf(proj, geom=geom, output_path=pdf_out, color_mode="monochrome")

    doc = ezdxf.readfile(str(dxf_out))
    assert len(doc.audit().errors) == 0, f"Synced DXF audit errors: {doc.audit().errors}"
    pdoc = pymupdf.open(str(pdf_out))
    assert len(pdoc) == 1 and "KM0+087.90" in pdoc[0].get_text()
    pdoc.close()

    (OUT_DIR / "xs_import_a3.png").write_bytes(render_a3_sheet_png(proj, geom, color_mode="color", dpi=150))

    print("=== KẾT QUẢ BÓC TÁCH THỰC TẾ TỪ `trac ngang chuan.dxf` ===")
    for k, v in imp.summary_rows():
        print(f"  {k:32s}: {v}")
    print("\nSync notes:", notes)
    print(f"Synced Culvert L_total={geom.l_total:.2f} m (TL={geom.l_tl:.2f}, HL={geom.l_hl:.2f}), rec_scale=1:{geom.layout.recommended_scale}")
    print("[PASS] Import + Sync + DXF (0 audit errors) + PDF A3 verified!")


def test_import_safe_edge_cases() -> None:
    """Verify safe handling of manual layer override & missing layers without crashing."""
    imp_ov = import_cross_section(
        Path("trac ngang chuan.dxf"),
        layer_overrides={"natural_ground": "plinetntn", "pavement_left": "Mat duong 1 Trai"},
        unit_mode="m",
        dedup_tol_m=0.05,
    )
    assert len(imp_ov.dtn_points) == 18

    # Minimal DXF with only a natural ground polyline in mm (no MSS, no road layers)
    doc = ezdxf.new("R2010")
    doc.layers.add("DTN")
    doc.modelspace().add_lwpolyline([(-10000, 5000), (0, 5200), (10000, 4800)], dxfattribs={"layer": "DTN"})
    tmp_dxf = OUT_DIR / "xs_minimal_mm.dxf"
    doc.saveas(str(tmp_dxf))
    imp_mm = import_cross_section(tmp_dxf)
    assert imp_mm.unit_detected == "mm" and abs(imp_mm.unit_scale - 0.001) < 1e-6
    assert len(imp_mm.dtn_points) == 3
    assert abs(imp_mm.dtn_points[0][0] - (-10.0)) < 1e-3
    assert abs(imp_mm.z_tim - 5.2) < 1e-2

    # Simulate a stale/legacy RoadEmbankment model (missing newer fields) to verify zero ValueError
    from pydantic import BaseModel

    class LegacyRoad(BaseModel):
        doi_xung: bool = True
        b_trai: float = 6.0
        b_phai: float = 6.0
        b_mat_trai: float = 3.5
        b_mat_phai: float = 3.5
        b_le_giaco_trai: float = 1.5
        b_le_giaco_phai: float = 1.5
        z_tim: float = 10.0
        z_vai_trai: float = 9.88
        z_vai_phai: float = 9.88
        m_taluy_trai: float = 1.5
        m_taluy_phai: float = 1.5

    class DummyProj:
        def __init__(self):
            base = CulvertProject()
            self.info = base.info
            self.road = LegacyRoad()
            self.profile = base.profile
            self.section = base.section
            self.ground = base.ground

    dummy = DummyProj()
    notes = apply_cross_section_to_project(dummy, imp_ov, sync_station=True, auto_adjust_culvert_if_invalid=True)
    assert dummy.road.b_trai == 13.5 and dummy.road.b_le_dat_trai == 6.0 and dummy.info.ly_trinh == "KM0+087.90" and notes

    # Explicitly exercise auto_adjust_culvert_if_invalid=True branch (both shallow <0.3m & deep >15m)
    import copy

    imp_high = copy.deepcopy(imp_ov)
    imp_high.z_tim = 35.0
    imp_high.z_vai_trai = 34.8
    imp_high.z_vai_phai = 34.8
    imp_high.dtn_points = [(x, round(z + 25.0, 2)) for x, z in imp_ov.dtn_points]
    p_high = CulvertProject()
    notes_high = apply_cross_section_to_project(p_high, imp_high, sync_station=True, auto_adjust_culvert_if_invalid=True)
    assert p_high.info.ly_trinh == "KM0+087.90"
    assert p_high.profile.z_day_tim > 25.0
    assert any("tự điều chỉnh cao độ đáy cống" in n for n in notes_high)

    imp_low = copy.deepcopy(imp_ov)
    imp_low.z_tim = 7.0
    imp_low.z_vai_trai = 6.9
    imp_low.z_vai_phai = 6.9
    imp_low.dtn_points = [(x, round(z - 4.0, 2)) for x, z in imp_ov.dtn_points]
    p_low = CulvertProject()
    notes_low = apply_cross_section_to_project(p_low, imp_low, sync_station=True, auto_adjust_culvert_if_invalid=True)
    assert p_low.profile.z_day_tim < 4.5
    assert any("tự điều chỉnh cao độ đáy cống" in n for n in notes_low)

    print("[PASS] Edge cases (manual override + mm unit + stale model + auto-adjust high/low road) verified!")


def test_verify_e2_b27_rules() -> None:
    """Verify the 3 presentation rules with exact user scenario:
    e = 2.00 m (dx_cong = -2.00 m), B_nền = 27.00 m (trac ngang chuan.dxf),
    L_tc = 3.00 m, t_td = 0.35 m, scale 1:200.
    """
    imp = import_cross_section(Path("trac ngang chuan.dxf"))
    proj = CulvertProject()
    apply_cross_section_to_project(proj, imp, sync_station=True, auto_adjust_culvert_if_invalid=True)
    proj.info.ty_le = 200
    proj.info.dx_cong = -2.00  # shifted left by 2.00 m (e = 2.00 m, culvert center at X = -2.00 m)
    proj.wingwall.l_tc_tl = 3.00
    proj.wingwall.l_tc_hl = 3.00
    proj.headwall.t_td = 0.35

    geom = compute_geometry(proj)

    # 1. Exact linear interpolation of culvert invert elevation at ROAD CENTERLINE (X = 0)
    # Single straight slope from (x_barrel_tl, z_day_tl_eff) to (x_barrel_hl, z_day_hl_eff)
    assert abs(geom.i1_pct - geom.i_avg_pct) < 1e-9 and abs(geom.i2_pct - geom.i_avg_pct) < 1e-9
    expected_z0 = geom.z_day_tl_eff + ((0.0 - geom.x_barrel_tl) / geom.l_total) * (
        geom.z_day_hl_eff - geom.z_day_tl_eff
    )
    assert abs(geom.z_day_at_road_cl - expected_z0) < 1e-6, (
        f"Interpolated Z_day at X=0 mismatch: got {geom.z_day_at_road_cl}, expected {expected_z0}"
    )
    expected_hdap = proj.road.z_tim - geom.z_top_at_road_cl
    assert abs(geom.h_dap_tim - expected_hdap) < 1e-6

    # Also verify opposite shift dx_cong = +2.00 m (still single straight slope at X = 0)
    proj_pos = proj.model_copy(deep=True)
    proj_pos.info.dx_cong = +2.00
    geom_pos = compute_geometry(proj_pos)
    expected_z0_pos = geom_pos.z_day_tl_eff + ((0.0 - geom_pos.x_barrel_tl) / geom_pos.l_total) * (
        geom_pos.z_day_hl_eff - geom_pos.z_day_tl_eff
    )
    assert abs(geom_pos.z_day_at_road_cl - expected_z0_pos) < 1e-6

    # 2. Export DXF & PDF (CTB + Color)
    dxf_out = OUT_DIR / "verify_e2_b27.dxf"
    pdf_ctb = OUT_DIR / "verify_e2_b27_CTB.pdf"
    pdf_col = OUT_DIR / "verify_e2_b27_COLOR.pdf"
    export_dxf(proj, geom=geom, output_path=dxf_out)
    export_pdf(proj, geom=geom, output_path=pdf_ctb, color_mode="monochrome")
    export_pdf(proj, geom=geom, output_path=pdf_col, color_mode="color")

    # 3. Verify DXF rules programmatically
    doc = ezdxf.readfile(str(dxf_out))
    assert len(doc.audit().errors) == 0, f"DXF audit errors: {doc.audit().errors}"
    custom_ds = [ds for ds in doc.dimstyles if ds.dxf.name.startswith("TL_")]
    assert len(custom_ds) >= 1, f"No custom TL_* dimstyle found: {[d.dxf.name for d in doc.dimstyles]}"
    for ds in custom_ds:
        assert ds.dxf.dimse1 == 0 and ds.dxf.dimse2 == 0, (
            f"DXF DimStyle {ds.dxf.name} must enable extension lines (DIMSE1=0, DIMSE2=0)"
        )

    # Verify riprap & cut-off wall align strictly with wingwall outer tips (X and Y)
    assert abs(geom.x_apron_tl_end - geom.x_ww_tl_end) < 1e-6, "TL apron/riprap inner X must match TL wingwall tip!"
    assert abs(geom.x_apron_hl_end - geom.x_ww_hl_end) < 1e-6, "HL apron/riprap inner X must match HL wingwall tip!"
    for rr_poly in geom.plan.riprap_polys:
        ys = [abs(p[1]) for p in rr_poly]
        assert abs(max(ys) - geom.y_ww_tl_outer) < 1e-3, (
            f"Riprap width half-span {max(ys):.3f} must match wingwall outer tip {geom.y_ww_tl_outer:.3f}!"
        )
    for ck_poly in geom.plan.cutoff_polys:
        ys = [abs(p[1]) for p in ck_poly]
        assert abs(max(ys) - geom.y_ww_tl_outer) < 1e-3, (
            f"Cut-off wall width half-span {max(ys):.3f} must match wingwall outer tip {geom.y_ww_tl_outer:.3f}!"
        )

    msp = doc.modelspace()
    texts = [
        (e.dxf.text if e.dxftype() == "TEXT" else e.text, e)
        for e in msp
        if e.dxftype() in ("TEXT", "MTEXT")
    ]
    tl_tags = [e for txt, e in texts if txt.strip() == "THƯỢNG LƯU"]
    hl_tags = [e for txt, e in texts if txt.strip() == "HẠ LƯU"]
    assert len(tl_tags) == 2, f"Expected 2 'THƯỢNG LƯU' tags (Long + Plan), found {len(tl_tags)}"
    assert len(hl_tags) == 2, f"Expected 2 'HẠ LƯU' tags (Long + Plan), found {len(hl_tags)}"

    # Verify middle invert elevation triangle sits strictly on X = 0 (road centerline), NOT X = -2.00
    k = proj.info.ty_le / 1000.0
    long_ox_m = geom.layout.long_ox_mm * k
    long_oy_m = geom.layout.long_oy_mm * k
    z_ref = geom.layout.long_z_ref
    expected_y_m = long_oy_m + (geom.z_day_at_road_cl - z_ref)
    shifted_x_m = long_ox_m + geom.x_barrel_mid
    shifted_y_m = long_oy_m + (proj.profile.z_day_tim - z_ref)

    cd_tris = [
        list(e.get_points("xy"))
        for e in msp
        if e.dxftype() == "LWPOLYLINE" and e.dxf.layer == "CAO_DO" and len(e) == 4
    ]
    mid_cd_at_road_cl = [
        pts for pts in cd_tris
        if abs(pts[0][0] - long_ox_m) < 0.01 and abs(pts[0][1] - expected_y_m) < 0.01
    ]
    mid_cd_at_shifted = [
        pts for pts in cd_tris
        if abs(pts[0][0] - shifted_x_m) < 0.01 and abs(pts[0][1] - shifted_y_m) < 0.01
    ]
    assert len(mid_cd_at_road_cl) == 1, (
        f"Middle invert triangle must sit strictly on Road CL (X=0 -> {long_ox_m:.3f}, Y={expected_y_m:.3f}), found {len(mid_cd_at_road_cl)}"
    )
    assert len(mid_cd_at_shifted) == 0, "Middle invert triangle must NOT be placed at shifted culvert center (X=-2.00)"

    # 4. Verify PDF text & render high-res PNG for visual inspection
    pdoc = pymupdf.open(str(pdf_ctb))
    pdf_txt = pdoc[0].get_text()
    pdoc.close()
    assert pdf_txt.count("THƯỢNG LƯU") >= 2, "PDF must contain 'THƯỢNG LƯU' on both Longitudinal and Plan"
    assert pdf_txt.count("HẠ LƯU") >= 2, "PDF must contain 'HẠ LƯU' on both Longitudinal and Plan"
    assert "e=2.00" in pdf_txt
    assert f"{geom.z_day_at_road_cl:+.2f}" in pdf_txt
    assert "B_nền=27.00" in pdf_txt

    (OUT_DIR / "verify_e2_b27_a3.png").write_bytes(render_a3_sheet_png(proj, geom, color_mode="color", dpi=200))
    (OUT_DIR / "verify_e2_b27_a3_ctb.png").write_bytes(render_a3_sheet_png(proj, geom, color_mode="monochrome", dpi=200))

    l_tong = geom.x_outer_max - geom.x_outer_min
    print(
        f"[PASS] Verify e=2.00m B_nền=27.00m: Z_day(tim cống X=-2.00)={proj.profile.z_day_tim:+.3f} m -> "
        f"Z_day(tim đường X=0)={geom.z_day_at_road_cl:+.3f} m (hiển thị {geom.z_day_at_road_cl:+.2f}), "
        f"H_đắp(X=0)={geom.h_dap_tim:.2f} m, L_thân={geom.l_total:.2f} m, L_tổng={l_tong:.2f} m"
    )


def test_verify_custom_scale_and_station_titles() -> None:
    """Verify custom scale 1:175, removal of TIM ĐƯỜNG (KM...), and station in view titles (plus empty station fallback)."""
    imp = import_cross_section(Path("trac ngang chuan.dxf"))
    proj = CulvertProject()
    apply_cross_section_to_project(proj, imp, sync_station=True, auto_adjust_culvert_if_invalid=True)
    proj.info.ty_le = 175  # custom user-entered scale (fits 27m road cleanly on A3!)
    proj.info.dx_cong = -2.00
    geom = compute_geometry(proj)
    assert geom.layout.fits_a3, f"Custom scale 1:175 should fit cleanly on A3: {geom.layout.overflow_message}"

    dxf_out = OUT_DIR / "verify_km_scale175.dxf"
    pdf_ctb = OUT_DIR / "verify_km_scale175_CTB.pdf"
    pdf_col = OUT_DIR / "verify_km_scale175_COLOR.pdf"
    export_dxf(proj, geom=geom, output_path=dxf_out)
    export_pdf(proj, geom=geom, output_path=pdf_ctb, color_mode="monochrome")
    export_pdf(proj, geom=geom, output_path=pdf_col, color_mode="color")

    # DXF assertions
    doc = ezdxf.readfile(str(dxf_out))
    assert len(doc.audit().errors) == 0, f"DXF audit errors: {doc.audit().errors}"
    assert "TL_1_175" in doc.dimstyles, "Custom DimStyle TL_1_175 must be created!"
    dxf_txts = [e.dxf.text for e in doc.modelspace().query("TEXT")]
    assert not any("TIM ĐƯỜNG" in t for t in dxf_txts), "TIM ĐƯỜNG (KM...) label must be removed from DXF!"
    assert any("MẶT CẮT DỌC CỐNG - KM0+087.90 (TL 1:175)" in t for t in dxf_txts)
    assert any("MẶT BẰNG CỐNG - KM0+087.90 (TL 1:175)" in t for t in dxf_txts)

    # PDF assertions
    pdoc = pymupdf.open(str(pdf_ctb))
    pdf_txt = pdoc[0].get_text()
    pdoc.close()
    assert "TIM ĐƯỜNG" not in pdf_txt, "TIM ĐƯỜNG (KM...) label must be removed from PDF!"
    assert "MẶT CẮT DỌC CỐNG - KM0+087.90 (TL 1:175)" in pdf_txt
    assert "MẶT BẰNG CỐNG - KM0+087.90 (TL 1:175)" in pdf_txt
    assert "1:175" in pdf_txt

    (OUT_DIR / "verify_km_scale175_a3.png").write_bytes(render_a3_sheet_png(proj, geom, color_mode="color", dpi=180))

    # Empty station check (must NOT show stray '-' or '()')
    proj_empty = proj.model_copy(deep=True)
    proj_empty.info.ly_trinh = "   "
    pdf_empty = OUT_DIR / "verify_empty_station.pdf"
    export_pdf(proj_empty, output_path=pdf_empty, color_mode="monochrome")
    pdoc2 = pymupdf.open(str(pdf_empty))
    txt_empty = pdoc2[0].get_text()
    pdoc2.close()
    assert "MẶT CẮT DỌC CỐNG (TL 1:175)" in txt_empty
    assert "MẶT BẰNG CỐNG (TL 1:175)" in txt_empty
    assert "CỐNG -  (" not in txt_empty and "()" not in txt_empty

    print("[PASS] Verify custom scale 1:175 + station titles (KM0+087.90 & empty fallback) + removed TIM ĐƯỜNG label!")


if __name__ == "__main__":
    test_import_trac_ngang_chuan()
    test_import_safe_edge_cases()
    test_verify_e2_b27_rules()
    test_verify_custom_scale_and_station_titles()
    print("\nALL CROSS-SECTION IMPORT TESTS PASSED!")
