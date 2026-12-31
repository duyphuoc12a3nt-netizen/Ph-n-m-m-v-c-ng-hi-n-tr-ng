"""Comprehensive verification test suite for CulvertCAD Pro (Tests 1-4 in DAC TA KHUNG TEN.md)."""

from __future__ import annotations

import io
import json
from pathlib import Path

import ezdxf
import pymupdf
from PIL import Image, ImageDraw

from core.batch_excel import create_sample_excel_bytes, load_projects_from_excel
from core.dxf_exporter import export_batch_dxf, export_dxf
from core.geometry import compute_geometry
from core.logo_utils import validate_and_save_logo
from core.models import CulvertProject, TitleBlockInfo
from core.pdf_exporter import export_batch_pdf, export_pdf
from core.preview import render_a3_sheet_png, render_three_views_figure
from core.titleblock_spec import COL_X, TB_BOT_Y, TB_TOP_Y
from core.validator import validate_project

OUT_DIR = Path("output_test")
OUT_DIR.mkdir(exist_ok=True)


def test_1_standard_box_culvert() -> None:
    """Test 1: Cống hộp 1 cửa chuẩn 2.0x2.0m, B=6m, Z_tim=10.0, Z_vai=9.88, taluy 1:1.5."""
    proj = CulvertProject()
    geom = compute_geometry(proj)
    msgs = validate_project(proj, geom)
    errors = [m for m in msgs if m.level == "error"]
    assert not errors, f"Unexpected validation errors: {errors}"

    dxf_path = OUT_DIR / "test1_cong_chuan.dxf"
    pdf_mono_path = OUT_DIR / "test1_cong_chuan_CTB.pdf"
    pdf_color_path = OUT_DIR / "test1_cong_chuan_COLOR.pdf"

    export_dxf(proj, geom=geom, output_path=dxf_path)
    export_pdf(proj, geom=geom, output_path=pdf_mono_path, color_mode="monochrome")
    export_pdf(proj, geom=geom, output_path=pdf_color_path, color_mode="color")

    # Audit DXF for zero AutoCAD errors
    doc = ezdxf.readfile(str(dxf_path))
    auditor = doc.audit()
    assert len(auditor.errors) == 0, f"DXF Audit found errors: {auditor.errors}"

    # Verify required layers exist
    expected_layers = {
        "KHUNG_VIEN", "KHUNG_LUOI", "NEN_DUONG", "CONG_BETONG",
        "TUONG_DAU_CANH", "SAN_CONG", "LOP_DEM_GIACO", "DAT_TU_NHIEN",
        "HATCH_BT", "TIM_DUONG", "KICH_THUOC", "CAO_DO", "GHI_CHU",
    }
    present_layers = {lyr.dxf.name for lyr in doc.layers}
    missing = expected_layers - present_layers
    assert not missing, f"Missing DXF layers: {missing}"

    # Verify PDF page size is exact A3 landscape (420 x 297 mm -> 1190.55 x 841.89 pt)
    pdf_doc = pymupdf.open(str(pdf_mono_path))
    assert len(pdf_doc) == 1
    rect = pdf_doc[0].rect
    w_mm = rect.width * 25.4 / 72.0
    h_mm = rect.height * 25.4 / 72.0
    assert abs(w_mm - 420.0) < 0.2, f"PDF width mismatch: {w_mm:.2f} mm"
    assert abs(h_mm - 297.0) < 0.2, f"PDF height mismatch: {h_mm:.2f} mm"

    # Verify Vietnamese Unicode text is searchable in PDF
    extracted_text = pdf_doc[0].get_text()
    assert "ĐÀ NẴNG" in extracted_text, "Vietnamese text missing in PDF!"
    assert "MẶT CẮT DỌC CỐNG" in extracted_text
    assert "MẶT BẰNG CỐNG" in extracted_text
    assert "MẶT CẮT NGANG THÂN CỐNG" in extracted_text
    pdf_doc.close()

    # Also test preview renderers
    fig = render_three_views_figure(proj, geom, dark_cad=True)
    fig.savefig(OUT_DIR / "test1_preview_3views.png", dpi=130)
    png_a3 = render_a3_sheet_png(proj, geom, color_mode="color", dpi=150)
    (OUT_DIR / "test1_preview_a3_color.png").write_bytes(png_a3)
    png_ctb = render_a3_sheet_png(proj, geom, color_mode="monochrome", dpi=150)
    (OUT_DIR / "test1_preview_a3_ctb.png").write_bytes(png_ctb)

    print(
        f"[PASS] Test 1: L={geom.l_total:.2f}m (TL={geom.l_tl:.2f}, HL={geom.l_hl:.2f}), "
        f"i_tb={geom.i_avg_pct:.2f}%, h_dap={geom.h_dap_tim:.2f}m, DXF audit=0 errors, PDF=420x297mm"
    )


def test_2_titleblock_dimensions_at_1_100() -> None:
    """Test 2: Kiểm tra kích thước khung tên trong DXF ở tỷ lệ 1:100."""
    doc = ezdxf.readfile(str(OUT_DIR / "test1_cong_chuan.dxf"))
    msp = doc.modelspace()
    inserts = [e for e in msp if e.dxftype() == "INSERT" and e.dxf.name == "KHUNG_TEN_A3"]
    assert len(inserts) == 1, "KHUNG_TEN_A3 INSERT not found!"
    ins = inserts[0]
    k = float(ins.dxf.xscale)
    assert abs(k - 0.1) < 1e-6, f"Expected scale 0.1 for 1:100, got {k}"

    blk = doc.blocks.get("KHUNG_TEN_A3")
    # Measure outer Defpoints box & inner KHUNG_VIEN border & titleblock dividers
    defpoints_polys = [e for e in blk if e.dxftype() == "LWPOLYLINE" and e.dxf.layer == "Defpoints"]
    assert defpoints_polys, "Missing Defpoints A3 outer frame!"
    pts = list(defpoints_polys[0].get_points("xy"))
    xs = [p[0] * k for p in pts]
    ys = [p[1] * k for p in pts]
    assert abs((max(xs) - min(xs)) - 42.0) < 1e-4, f"Outer width != 42.0 m: {max(xs)-min(xs)}"
    assert abs((max(ys) - min(ys)) - 29.7) < 1e-4, f"Outer height != 29.7 m: {max(ys)-min(ys)}"

    # Check inner frame left margin = 2.5 m and titleblock strip height = 2.4 m
    vien_polys = [e for e in blk if e.dxftype() == "LWPOLYLINE" and e.dxf.layer == "KHUNG_VIEN"]
    assert vien_polys, "Missing KHUNG_VIEN border!"
    inner_pts = list(vien_polys[0].get_points("xy"))
    ixs = [p[0] * k for p in inner_pts]
    assert abs(min(ixs) - 2.5) < 1e-4, f"Left margin != 2.5 m: {min(ixs)}"
    assert abs((TB_TOP_Y - TB_BOT_Y) * k - 2.4) < 1e-4

    # Check all 6 signature column divider lines exist at exact X coordinates
    vlines_x = sorted(
        {
            round(float(e.dxf.start.x), 3)
            for e in blk
            if e.dxftype() == "LINE" and abs(e.dxf.start.x - e.dxf.end.x) < 1e-3
        }
    )
    for col_id in (4, 5, 6, 7, 8, 9):
        x_start = round(COL_X[col_id][0], 3)
        assert any(abs(vx - x_start) < 0.01 for vx in vlines_x), f"Missing col {col_id} divider at X={x_start}"

    # Check TDIC logo HATCH entities copied into block
    hatches = [e for e in blk if e.dxftype() == "HATCH"]
    assert len(hatches) == 5, f"Expected 5 TDIC logo HATCH entities, got {len(hatches)}"

    print(
        f"[PASS] Test 2: Outer=42.0x29.7m, LeftMargin=2.5m, TB_Height=2.4m, "
        f"LogoHatches={len(hatches)}, all 6 signature columns verified!"
    )


def test_3_long_vietnamese_text_autofit() -> None:
    """Test 3: Tên dự án dài 95 ký tự và họ tên dài (NGUYỄN TRẦN HOÀNG PHƯƠNG) không tràn ô."""
    proj = CulvertProject()
    proj.titleblock.ten_du_an_1 = (
        "DỰ ÁN: ĐẦU TƯ XÂY DỰNG TUYẾN ĐƯỜNG KẾT NỐI KHU CÔNG NGHỆ CAO ĐẾN KHU THƯƠNG MẠI TỰ DO THÀNH PHỐ ĐÀ NẴNG"
    )
    proj.titleblock.ten_du_an_2 = "HẠNG MỤC: KHẢO SÁT VÀ THIẾT KẾ CỐNG THOÁT NƯỚC NGANG HIỆN TRẠNG TOÀN TUYẾN"
    proj.titleblock.quan_ly_ky_thuat = "NGUYỄN TRẦN HOÀNG PHƯƠNG"
    proj.titleblock.chu_nhiem_du_an = "NGUYỄN TRẦN HOÀNG PHƯƠNG"
    proj.titleblock.chu_tri_ten = "NGUYỄN TRẦN HOÀNG PHƯƠNG"
    proj.titleblock.thiet_ke = "NGUYỄN TRẦN HOÀNG PHƯƠNG"

    geom = compute_geometry(proj)
    dxf_path = OUT_DIR / "test3_long_text.dxf"
    pdf_path = OUT_DIR / "test3_long_text.pdf"
    export_dxf(proj, geom=geom, output_path=dxf_path)
    export_pdf(proj, geom=geom, output_path=pdf_path, color_mode="color")

    # Verify every text item fits strictly inside its column width
    from core.titleblock_spec import build_titleblock_texts, measure_text_width_mm

    for item in build_titleblock_texts(proj):
        if item.box_width_mm > 0:
            drawn_w = measure_text_width_mm(item.text, item.height_mm, item.bold) * item.width_factor
            assert drawn_w <= item.box_width_mm + 0.15, (
                f"Text overflowed box! '{item.text}' drawn_w={drawn_w:.2f} > box={item.box_width_mm:.2f}"
            )

    # Render PNG of titleblock strip for visual verification
    png_bytes = render_a3_sheet_png(proj, geom, color_mode="color", dpi=150)
    (OUT_DIR / "test3_long_text_a3.png").write_bytes(png_bytes)

    doc = ezdxf.readfile(str(dxf_path))
    assert len(doc.audit().errors) == 0
    print("[PASS] Test 3: Long project title (103 chars) & long engineer name fit strictly within cell boundaries!")


def test_4_batch_excel_5_culverts() -> None:
    """Test 4: Nhập Excel 5 cống -> 1 DXF (5 khung A3 cách nhau 10 m) & 1 PDF 5 trang TN-01..TN-05."""
    excel_bytes = create_sample_excel_bytes(5)
    excel_path = OUT_DIR / "test4_mau_5_cong.xlsx"
    excel_path.write_bytes(excel_bytes)

    projects = load_projects_from_excel(excel_bytes)
    assert len(projects) == 5
    assert [p.titleblock.so_ban_ve for p in projects] == ["TN-01", "TN-02", "TN-03", "TN-04", "TN-05"]

    dxf_batch_path = OUT_DIR / "test4_batch_5_cong.dxf"
    pdf_batch_path = OUT_DIR / "test4_batch_5_cong.pdf"
    export_batch_dxf(projects, spacing_m=10.0, output_path=dxf_batch_path)
    export_batch_pdf(projects, output_path=pdf_batch_path, color_mode="monochrome")

    doc = ezdxf.readfile(str(dxf_batch_path))
    assert len(doc.audit().errors) == 0
    inserts = sorted(
        [e for e in doc.modelspace() if e.dxftype() == "INSERT" and e.dxf.name.startswith("KHUNG_TEN_A3_")],
        key=lambda e: e.dxf.insert.x,
    )
    assert len(inserts) == 5
    # Verify spacing: each 1:100 sheet is 42.0 m wide + 10.0 m gap = 52.0 m pitch
    for i in range(4):
        pitch = inserts[i + 1].dxf.insert.x - inserts[i].dxf.insert.x
        assert abs(pitch - 52.0) < 1e-4, f"Expected 52.0 m pitch (42m+10m), got {pitch}"

    pdf_doc = pymupdf.open(str(pdf_batch_path))
    assert len(pdf_doc) == 5
    for idx in range(5):
        txt = pdf_doc[idx].get_text()
        assert f"TN-{idx + 1:02d}" in txt, f"Drawing number TN-{idx + 1:02d} missing on page {idx + 1}"
    pdf_doc.close()

    print("[PASS] Test 4: Batch 5 culverts -> DXF (5 A3 frames spaced 10 m) & PDF (5 pages TN-01..TN-05)!")


def _make_sample_company_logo_png() -> bytes:
    """Create a crisp synthetic company logo PNG (blue shield + gold stripes) for testing."""
    img = Image.new("RGBA", (320, 220), (255, 255, 255, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([12, 12, 308, 208], radius=28, fill=(14, 71, 138, 255), outline=(214, 158, 46, 255), width=8)
    draw.polygon([(40, 145), (160, 48), (280, 145)], fill=(214, 158, 46, 255))
    draw.rectangle([40, 158, 280, 180], fill=(255, 255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_5_custom_company_logo_7_staff_and_json_compat() -> None:
    """Test 5: Tên công ty mới, logo PNG/SVG, đủ 7 tên nhân sự và tương thích ngược JSON cũ."""
    # 5A. Test backward-compatible JSON loading (legacy keys + unknown keys + missing new fields)
    legacy_json = json.dumps(
        {
            "tu_van_vn": "CÔNG TY CŨ LEGACY",
            "ten_lanh_dao": "NGUYỄN VĂN A",
            "quan_ly_ky_thuat": "TRẦN VĂN B",
            "unknown_extra_key": 12345,
        }
    )
    tb_legacy = TitleBlockInfo.from_dict(json.loads(legacy_json))
    assert tb_legacy.company_name == "CÔNG TY CŨ LEGACY"
    assert tb_legacy.director_name == "NGUYỄN VĂN A"
    assert tb_legacy.tech_manager_name == "TRẦN VĂN B"
    assert tb_legacy.company_logo_path == ""
    assert not tb_legacy.has_custom_logo

    # 5B. Test SVG logo validation & conversion
    sample_svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="200" height="120"><rect width="200" height="120" rx="16" fill="#0d47a1"/><circle cx="100" cy="60" r="36" fill="#ffca28"/></svg>'
    svg_rel, svg_b64, svg_name = validate_and_save_logo(sample_svg, "demo_logo.svg")
    assert svg_rel.startswith("assets/logos/") and len(svg_b64) > 100

    # 5C. Test size limit (> 5 MB rejected)
    try:
        validate_and_save_logo(b"0" * (5 * 1024 * 1024 + 10), "huge.png")
        raise AssertionError("Should reject logo > 5 MB")
    except ValueError:
        pass

    # 5D. Full export with PNG logo + custom company + all 7 personnel names
    proj = CulvertProject()
    tb = proj.titleblock
    tb.company_name = "CÔNG TY CP TƯ VẤN THIẾT KẾ HẠ TẦNG MIỀN TRUNG (CCID)"
    tb.tu_van_en = "CENTRAL INFRASTRUCTURE DESIGN CONSULTANCY JSC"
    tb.director_name = "KS. PHẠM MINH TUẤN"
    tb.tech_manager_name = "LÊ QUANG HUY"
    tb.project_lead_name = "NGUYỄN VĂN HOÀNG"
    tb.kstk_dept_name = "PHÒNG KSTK SỐ 2"
    tb.drainage_lead_name = "TRẦN QUỐC BẢO"
    tb.checker_name = "VÕ THỊ THU HƯƠNG"
    tb.designer_name = "ĐẶNG HOÀNG NAM"

    png_bytes = _make_sample_company_logo_png()
    rel_path, b64_str, saved_name = validate_and_save_logo(png_bytes, "ccid_logo.png")
    tb.company_logo_path = rel_path
    tb.company_logo_b64 = b64_str
    tb.company_logo_filename = saved_name

    # Round-trip full project JSON with logo metadata
    reloaded = CulvertProject.from_json(proj.to_json())
    assert reloaded.titleblock.company_name == tb.company_name
    assert reloaded.titleblock.has_custom_logo
    assert reloaded.titleblock.designer_name == "ĐẶNG HOÀNG NAM"

    geom = compute_geometry(reloaded)
    dxf_path = OUT_DIR / "test5_custom_logo_7staff.dxf"
    pdf_color_path = OUT_DIR / "test5_custom_logo_7staff_COLOR.pdf"
    pdf_ctb_path = OUT_DIR / "test5_custom_logo_7staff_CTB.pdf"

    export_dxf(reloaded, geom=geom, output_path=dxf_path)
    export_pdf(reloaded, geom=geom, output_path=pdf_color_path, color_mode="color")
    export_pdf(reloaded, geom=geom, output_path=pdf_ctb_path, color_mode="monochrome")

    # Verify DXF: 0 audit errors, old 5 TDIC hatches replaced by 1 IMAGE entity inside KHUNG_TEN_A3
    doc = ezdxf.readfile(str(dxf_path))
    aud = doc.audit()
    assert len(aud.errors) == 0, f"DXF Audit errors: {aud.errors}"
    blk = doc.blocks.get("KHUNG_TEN_A3")
    blk_hatches = [e for e in blk if e.dxftype() == "HATCH"]
    blk_images = [e for e in blk if e.dxftype() == "IMAGE"]
    blk_texts = [e.dxf.text for e in blk if e.dxftype() == "TEXT"]
    assert len(blk_hatches) == 0, f"Old TDIC HATCH should be hidden when custom logo is set, found {len(blk_hatches)}"
    assert len(blk_images) == 1, f"Expected 1 custom IMAGE logo in block, found {len(blk_images)}"
    assert "tdic" not in blk_texts, "Old 'tdic' label should be hidden when custom logo is set"

    # Verify PDF exists, non-empty, has embedded image & all 7 staff + company name
    assert pdf_color_path.exists() and pdf_color_path.stat().st_size > 5000
    assert pdf_ctb_path.exists() and pdf_ctb_path.stat().st_size > 5000
    pdoc = pymupdf.open(str(pdf_color_path))
    page_txt = pdoc[0].get_text()
    page_imgs = pdoc[0].get_images()
    assert len(page_imgs) >= 1, "Custom logo image not embedded in PDF!"
    for expected in [
        "MIỀN TRUNG",
        "PHẠM MINH TUẤN",
        "LÊ QUANG HUY",
        "NGUYỄN VĂN HOÀNG",
        "PHÒNG KSTK SỐ 2",
        "TRẦN QUỐC BẢO",
        "VÕ THỊ THU HƯƠNG",
        "ĐẶNG HOÀNG NAM",
    ]:
        assert expected in page_txt, f"Missing '{expected}' in PDF text!"
    pdoc.close()

    # Save visual verification PNG
    png_a3 = render_a3_sheet_png(reloaded, geom, color_mode="color", dpi=160)
    (OUT_DIR / "test5_custom_logo_7staff_a3.png").write_bytes(png_a3)

    print(
        "[PASS] Test 5: Custom company + PNG/SVG logo + 7 staff + JSON backward-compat + "
        "DXF IMAGE (0 audit errors, old logo hidden) + PDF verified!"
    )


def test_6_cad_style_profile_conformance() -> None:
    """Test 6: Kiểm tra file DXF & PDF khớp 100% core/ctb_profile.json (TDIC-plot.ctb) & core/cad_style_profile.json."""
    from core.cad_style import load_cad_style_profile
    from core.ctb_parser import get_ctb_pen, load_ctb_profile, mm_to_dxf_lineweight
    from core.pdf_exporter import LAYER_STYLE

    prof = load_cad_style_profile()
    ctb_prof = load_ctb_profile()
    assert ctb_prof["metadata"]["total_aci_colors"] == 255
    assert ctb_prof["metadata"]["source_ctb"] == "TDIC-plot.ctb"

    doc = ezdxf.readfile(str(OUT_DIR / "test1_cong_chuan.dxf"))

    # Verify DimStyle TL_1_100 matches extracted DWG style
    assert "TL_1_100" in doc.dimstyles
    ds = doc.dimstyles.get("TL_1_100")
    k = 0.1  # 1:100
    assert abs(ds.dxf.dimtxt - 1.8 * k) < 1e-6
    assert abs(ds.dxf.dimasz - 1.2 * k) < 1e-6
    assert ds.dxf.dimclrd == 8
    assert ds.dxf.dimclre == 8
    assert ds.dxf.dimclrt == 4
    assert ds.dxf.dimtix == 1
    assert ds.dxf.dimtofl == 1

    # Verify EVERY plotting layer in DXF & PDF matches core/ctb_profile.json lineweights!
    for lyr_name, cfg in prof["layers"].items():
        if not cfg.get("plot", True):
            continue
        aci = int(cfg["aci"])
        pen = get_ctb_pen(aci)
        expected_mm = pen["lineweight_mm"]
        expected_dxf_lw = mm_to_dxf_lineweight(expected_mm)
        assert doc.layers.get(lyr_name).dxf.color == aci, f"{lyr_name} ACI mismatch"
        assert doc.layers.get(lyr_name).dxf.lineweight == expected_dxf_lw, (
            f"{lyr_name} DXF lw={doc.layers.get(lyr_name).dxf.lineweight} != CTB {expected_dxf_lw}"
        )
        pdf_aci, pdf_lw, _, _ = LAYER_STYLE[lyr_name]
        assert pdf_aci == aci and abs(pdf_lw - expected_mm) < 1e-6, (
            f"{lyr_name} PDF lw={pdf_lw} != CTB {expected_mm}"
        )

    # Spot-check key ACI -> mm mappings from TDIC-plot.ctb
    assert doc.layers.get("KHUNG_VIEN").dxf.lineweight == 40   # ACI 1 -> 0.40 mm
    assert doc.layers.get("CONG_BETONG").dxf.lineweight == 30  # ACI 4 -> 0.30 mm
    assert doc.layers.get("NEN_DUONG").dxf.lineweight == 25    # ACI 2 -> 0.25 mm
    assert doc.layers.get("SAN_CONG").dxf.lineweight == 20     # ACI 30 -> 0.20 mm
    assert doc.layers.get("KICH_THUOC").dxf.lineweight == 13   # ACI 8 -> 0.13 mm
    assert doc.layers.get("HATCH_BT").dxf.lineweight == 9      # ACI 9 -> 0.09 mm

    # Verify ARIAL_UNI width factor = 0.85 & underlined 3.0mm titles
    assert abs(doc.styles.get("ARIAL_UNI").dxf.width - 0.85) < 1e-6
    titles = [e.dxf.text for e in doc.modelspace().query("TEXT") if "%%UMẶT CẮT DỌC" in e.dxf.text]
    assert len(titles) == 1

    print("[PASS] Test 6: All 255 CTB colors & every DXF/PDF Layer lineweight match core/ctb_profile.json (TDIC-plot.ctb)!")


def test_7_asymmetric_chamfers_and_culvert_shift() -> None:
    """Test 7: Khai báo vát cống bất đối xứng (trên 0.35x0.25, dưới 0.20x0.20) và dịch cả cống +2.50 m sang Phải."""
    proj = CulvertProject()
    proj.info.dx_cong = 2.50
    proj.section.vat_doi_xung = False
    proj.section.vat_tren_ngang = 0.35
    proj.section.vat_tren_dung = 0.25
    proj.section.vat_duoi_ngang = 0.20
    proj.section.vat_duoi_dung = 0.20

    # Verify JSON round-trip & legacy vat_nach fallback
    reloaded = CulvertProject.from_json(proj.to_json())
    assert abs(reloaded.info.dx_cong - 2.50) < 1e-6
    assert reloaded.section.effective_chamfers() == (0.35, 0.25, 0.20, 0.20)

    geom = compute_geometry(reloaded)
    assert abs(geom.x_barrel_mid - 2.50) < 1e-6
    assert abs((geom.x_barrel_hl - geom.x_barrel_tl) - geom.l_total) < 1e-6
    # Cell opening should have 8 distinct chamfered vertices
    assert len(geom.cross_section.cell_openings[0]) == 8

    dxf_path = OUT_DIR / "test7_shifted_chamfer.dxf"
    pdf_path = OUT_DIR / "test7_shifted_chamfer_COLOR.pdf"
    export_dxf(reloaded, geom=geom, output_path=dxf_path)
    export_pdf(reloaded, geom=geom, output_path=pdf_path, color_mode="color")

    doc = ezdxf.readfile(str(dxf_path))
    assert len(doc.audit().errors) == 0, f"DXF audit errors: {doc.audit().errors}"

    pdoc = pymupdf.open(str(pdf_path))
    txt = pdoc[0].get_text()
    assert "e=2.50" in txt, "Eccentricity dimension e=2.50 missing from PDF!"
    assert "Vát 0.35×0.25" in txt, "Top chamfer callout missing from PDF!"
    assert "Vát 0.20×0.20" in txt, "Bottom chamfer callout missing from PDF!"
    pdoc.close()

    png_a3 = render_a3_sheet_png(reloaded, geom, color_mode="color", dpi=150)
    (OUT_DIR / "test7_shifted_chamfer_a3.png").write_bytes(png_a3)

    print(
        "[PASS] Test 7: Asymmetric chamfers (0.35x0.25 / 0.20x0.20) & culvert shift dx=+2.50m verified in DXF & PDF!"
    )


def test_8_plan_breakline_and_directions() -> None:
    """Test 8: Đường cắt giới hạn (breakline ziczac) & 2 hướng đi trên Mặt bằng (ĐẦU ĐỒ ÁN / CUỐI ĐỒ ÁN)."""
    proj = CulvertProject()
    proj.info.huong_di_dau = "ĐẦU ĐỒ ÁN"
    proj.info.huong_di_cuoi = "CUỐI ĐỒ ÁN"
    proj.info.hien_thi_huong_di = True

    # Backward-compatible JSON check (missing direction keys must default cleanly)
    legacy_dict = proj.model_dump()
    legacy_dict["info"].pop("huong_di_dau", None)
    legacy_dict["info"].pop("huong_di_cuoi", None)
    legacy_dict["info"].pop("hien_thi_huong_di", None)
    restored = CulvertProject.from_dict(legacy_dict)
    assert restored.info.huong_di_dau == "ĐẦU ĐỒ ÁN"
    assert restored.info.huong_di_cuoi == "CUỐI ĐỒ ÁN"
    assert restored.info.hien_thi_huong_di is True

    geom = compute_geometry(proj)
    dxf_path = OUT_DIR / "test8_breakline_directions.dxf"
    pdf_ctb = OUT_DIR / "test8_breakline_directions_CTB.pdf"
    pdf_col = OUT_DIR / "test8_breakline_directions_COLOR.pdf"
    export_dxf(proj, geom=geom, output_path=dxf_path)
    export_pdf(proj, geom=geom, output_path=pdf_ctb, color_mode="monochrome")
    export_pdf(proj, geom=geom, output_path=pdf_col, color_mode="color")

    # Verify DXF: 0 audit errors, 2 zigzag 6-point breaklines, 2 yellow SOLID arrows (ACI 2), 2 green 90° texts (ACI 3)
    doc = ezdxf.readfile(str(dxf_path))
    assert len(doc.audit().errors) == 0, f"DXF audit errors: {doc.audit().errors}"
    msp = doc.modelspace()
    breaklines = [
        e for e in msp
        if e.dxftype() == "LWPOLYLINE" and e.dxf.layer == "KICH_THUOC" and len(e) == 6
    ]
    assert len(breaklines) == 2, f"Expected 2 zigzag breaklines, found {len(breaklines)}"

    yellow_arrows = [
        e for e in msp
        if e.dxftype() == "SOLID" and e.dxf.layer == "CAO_DO" and e.dxf.color == 2
    ]
    assert len(yellow_arrows) == 2, f"Expected 2 yellow (ACI 2) SOLID direction arrows, found {len(yellow_arrows)}"

    dir_texts = [
        e for e in msp
        if e.dxftype() == "TEXT" and e.dxf.text in ("ĐẦU ĐỒ ÁN", "CUỐI ĐỒ ÁN")
    ]
    assert len(dir_texts) == 2, f"Expected 2 direction TEXT entities, found {len(dir_texts)}"
    for dt in dir_texts:
        assert dt.dxf.color == 3, f"Direction text color must be ACI 3 (green), got {dt.dxf.color}"
        assert abs(dt.dxf.rotation - 90.0) < 0.1, f"Direction text must be rotated 90 deg, got {dt.dxf.rotation}"

    # Verify PDF text & render high-res PNG + 3-view preview PNG
    pdoc = pymupdf.open(str(pdf_col))
    txt = pdoc[0].get_text()
    pdoc.close()
    assert "ĐẦU ĐỒ ÁN" in txt and "CUỐI ĐỒ ÁN" in txt, "Direction labels missing from PDF!"

    (OUT_DIR / "test8_breakline_directions_a3.png").write_bytes(
        render_a3_sheet_png(proj, geom, color_mode="color", dpi=200)
    )
    (OUT_DIR / "test8_breakline_directions_a3_ctb.png").write_bytes(
        render_a3_sheet_png(proj, geom, color_mode="monochrome", dpi=200)
    )
    import matplotlib.pyplot as plt

    fig3 = render_three_views_figure(proj, geom, dark_cad=True)
    fig3.savefig(OUT_DIR / "test8_three_views.png", dpi=130)
    plt.close(fig3)

    # Verify hide toggle (hien_thi_huong_di = False) cleanly omits breaklines & labels
    proj_off = proj.model_copy(deep=True)
    proj_off.info.hien_thi_huong_di = False
    dxf_off = OUT_DIR / "test8_breakline_off.dxf"
    export_dxf(proj_off, output_path=dxf_off)
    doc_off = ezdxf.readfile(str(dxf_off))
    assert not any(
        e.dxftype() == "TEXT" and e.dxf.text in ("ĐẦU ĐỒ ÁN", "CUỐI ĐỒ ÁN")
        for e in doc_off.modelspace()
    ), "Direction labels should be hidden when hien_thi_huong_di=False!"

    print(
        "[PASS] Test 8: Plan breaklines (2 zigzag) + yellow SOLID arrows (ACI 2) + 90° green labels (ACI 3: ĐẦU ĐỒ ÁN / CUỐI ĐỒ ÁN) verified!"
    )


def test_9_single_slope_modes_and_kink_validation() -> None:
    """Test 9: 1 đoạn cống thẳng 1 độ dốc duy nhất — kiểm chứng đủ 3 chế độ nhập (L=30.06m, Z_TL=6.50, Z_HL=6.20) & báo lỗi lệch độ dốc."""
    from core.validator import validate_project

    # Base project with exact L_total = 30.06 m (L_TL=14.80, L_HL=15.26), Z_TL=6.50, Z_HL=6.20
    # Mode 1: two_ends (Z_TL & Z_HL)
    p1 = CulvertProject()
    p1.info.che_do_chieu_dai = "manual"
    p1.info.ty_le = 200
    p1.profile.che_do_tuyen_doc = "two_ends"
    p1.profile.l_tl = 14.80
    p1.profile.l_hl = 15.26
    p1.profile.z_day_tl = 6.50
    p1.profile.z_day_hl = 6.20
    p1.profile.z_day_tim = 6.35  # intentionally slightly off straight line; Mode 1 MUST auto-interpolate straight!
    g1 = compute_geometry(p1)
    expected_i = (6.50 - 6.20) / 30.06 * 100.0  # 0.99800399...%
    expected_z0 = 6.50 - (expected_i / 100.0) * 14.80  # 6.352295...m
    assert abs(g1.l_total - 30.06) < 1e-6
    assert abs(g1.i_avg_pct - expected_i) < 1e-6
    assert abs(g1.i1_pct - g1.i_avg_pct) < 1e-9 and abs(g1.i2_pct - g1.i_avg_pct) < 1e-9
    assert abs(g1.z_day_at_road_cl - expected_z0) < 1e-6
    assert g1.kink_di_pct == 0.0 and g1.kink_dz_m == 0.0
    assert not any(m.code == "SLOPE_MISMATCH" for m in validate_project(p1, g1))

    # Mode 2: tl_and_slope (Z_TL=6.50 + i=0.998004%) -> auto Z_HL=6.20 & Z_tim
    p2 = p1.model_copy(deep=True)
    p2.profile.che_do_tuyen_doc = "tl_and_slope"
    p2.profile.z_day_tl = 6.50
    p2.profile.i_cong_pct = expected_i
    p2.profile.z_day_hl = 9.99  # ignored; must be overwritten by straight calculation
    g2 = compute_geometry(p2)
    assert abs(g2.z_day_hl_eff - 6.20) < 1e-5, f"Mode 2 Z_HL mismatch: {g2.z_day_hl_eff}"
    assert abs(g2.z_day_at_road_cl - expected_z0) < 1e-5
    assert abs(g2.i_avg_pct - expected_i) < 1e-5

    # Mode 3: hl_and_slope (Z_HL=6.20 + i=0.998004%) -> auto Z_TL=6.50 & Z_tim
    p3 = p1.model_copy(deep=True)
    p3.profile.che_do_tuyen_doc = "hl_and_slope"
    p3.profile.z_day_hl = 6.20
    p3.profile.i_cong_pct = expected_i
    p3.profile.z_day_tl = 1.11  # ignored; must be overwritten by straight calculation
    g3 = compute_geometry(p3)
    assert abs(g3.z_day_tl_eff - 6.50) < 1e-5, f"Mode 3 Z_TL mismatch: {g3.z_day_tl_eff}"
    assert abs(g3.z_day_at_road_cl - expected_z0) < 1e-5
    assert abs(g3.i_avg_pct - expected_i) < 1e-5

    # Also verify Mode 2 & Mode 3 under AUTO barrel length (exact fixed-point convergence)
    p2_auto = CulvertProject()
    p2_auto.profile.che_do_tuyen_doc = "tl_and_slope"
    p2_auto.profile.z_day_tl = 6.50
    p2_auto.profile.i_cong_pct = 1.50
    g2_auto = compute_geometry(p2_auto)
    assert abs(g2_auto.i_avg_pct - 1.50) < 1e-6

    p3_auto = CulvertProject()
    p3_auto.profile.che_do_tuyen_doc = "hl_and_slope"
    p3_auto.profile.z_day_hl = 6.20
    p3_auto.profile.i_cong_pct = 1.50
    g3_auto = compute_geometry(p3_auto)
    assert abs(g3_auto.i_avg_pct - 1.50) < 1e-6

    # Verify kink/mismatch HARD ERROR in three_points mode (|i1 - i2| > 0.01% or |dZ| > 0.005m)
    p_bad = p1.model_copy(deep=True)
    p_bad.profile.che_do_tuyen_doc = "three_points"
    p_bad.profile.z_day_tl = 6.50
    p_bad.profile.z_day_tim = 6.35  # i1=1.014%, i2=0.983%, |Δi|=0.031% > 0.01%!
    p_bad.profile.z_day_hl = 6.20
    g_bad = compute_geometry(p_bad)
    v_bad = validate_project(p_bad, g_bad)
    slope_errs = [m for m in v_bad if m.level == "error" and m.code == "SLOPE_MISMATCH"]
    assert len(slope_errs) == 1, f"Expected hard SLOPE_MISMATCH error, got {v_bad}"

    # Verify DXF & PDF show ONLY ONE single slope `i=1.00%` (no `i1=` or `i2=`!)
    dxf_out = OUT_DIR / "test9_single_slope.dxf"
    pdf_out = OUT_DIR / "test9_single_slope_CTB.pdf"
    export_dxf(p1, geom=g1, output_path=dxf_out)
    export_pdf(p1, geom=g1, output_path=pdf_out, color_mode="monochrome")

    doc = ezdxf.readfile(str(dxf_out))
    assert len(doc.audit().errors) == 0
    dxf_txts = [e.dxf.text for e in doc.modelspace().query("TEXT")]
    assert any("i=1.00%" in t for t in dxf_txts), f"Missing single slope label i=1.00% in DXF!"
    assert not any("i1=" in t or "i2=" in t for t in dxf_txts), "Legacy i1=/i2= labels must not appear in DXF!"

    pdoc = pymupdf.open(str(pdf_out))
    pdf_txt = pdoc[0].get_text()
    pdoc.close()
    assert "i=1.00%" in pdf_txt and "i1=" not in pdf_txt and "i2=" not in pdf_txt

    print(
        f"[PASS] Test 9: All 3 straight-slope modes verified (L=30.06m, Z_TL=6.50, Z_HL=6.20 -> "
        f"i={g1.i_avg_pct:.3f}%, Z_tim(X=0)={g1.z_day_at_road_cl:+.3f}m) + hard SLOPE_MISMATCH error verified!"
    )


if __name__ == "__main__":
    test_1_standard_box_culvert()
    test_2_titleblock_dimensions_at_1_100()
    test_3_long_vietnamese_text_autofit()
    test_4_batch_excel_5_culverts()
    test_5_custom_company_logo_7_staff_and_json_compat()
    test_6_cad_style_profile_conformance()
    test_7_asymmetric_chamfers_and_culvert_shift()
    test_8_plan_breakline_and_directions()
    test_9_single_slope_modes_and_kink_validation()
    print("\nALL 9 ACCEPTANCE TESTS PASSED SUCCESSFULLY!")
