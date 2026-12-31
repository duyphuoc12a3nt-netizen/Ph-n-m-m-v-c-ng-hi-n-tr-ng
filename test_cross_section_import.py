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
    notes = apply_cross_section_to_project(dummy, imp_ov)
    assert dummy.road.b_trai == 13.5 and dummy.road.b_le_dat_trai == 6.0 and notes
    print("[PASS] Edge cases (manual override + mm unit + stale session model migration) verified!")


if __name__ == "__main__":
    test_import_trac_ngang_chuan()
    test_import_safe_edge_cases()
    print("\nALL CROSS-SECTION IMPORT TESTS PASSED!")
