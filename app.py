"""CulvertCAD Pro — Phần mềm Vẽ Cống Hiện Trạng từ Số liệu Khảo sát (AutoCAD DXF + PDF A3).

Run with:
    streamlit run app.py
"""

from __future__ import annotations

import base64
import copy
import json
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st
from PIL import Image

from core.batch_excel import create_sample_excel_bytes, load_projects_from_excel
from core.cross_section_importer import (
    DwgConversionUnavailableError,
    apply_cross_section_to_project,
    import_cross_section,
    list_dxf_layers,
    render_cross_section_overlay_figure,
)
from core.dxf_exporter import export_batch_dxf, export_dxf
from core.geometry import compute_geometry
from core.logo_utils import (
    grab_logo_from_clipboard,
    load_logo_png_bytes,
    validate_and_save_logo,
)
from core.models import CulvertProject, GroundPoint
from core.pdf_exporter import ColorMode, export_batch_pdf, export_pdf
from core.preview import render_a3_sheet_png, render_three_views_figure
from core.titleblock_spec import find_arial_fonts, resolve_template_path
from core.validator import validate_project

_APP_LOGO_PNG = Path(__file__).resolve().parent / "assets" / "logo_cong_hop.png"
_APP_LOGO_SVG = Path(__file__).resolve().parent / "assets" / "logo_cong_hop.svg"
_PAGE_ICON = Image.open(_APP_LOGO_PNG) if _APP_LOGO_PNG.is_file() else "🧱"

st.set_page_config(
    page_title="CulvertCAD Pro — Vẽ Cống Hiện Trạng | TranDuyPhuoc",
    page_icon=_PAGE_ICON,
    layout="wide",
    initial_sidebar_state="collapsed",
)

# Subtle engineering polish CSS
st.markdown(
    """
    <style>
    .block-container { padding-top: 1.0rem; padding-bottom: 1.4rem; max-width: 100%; }
    div[data-testid="stTabs"] button { font-size: 0.84rem; padding: 0.35rem 0.65rem; }
    .metric-card {
        background: #F4F7FB;
        border: 1px solid #DCE5F0;
        border-radius: 8px;
        padding: 0.45rem 0.7rem;
        text-align: center;
    }
    .metric-label { font-size: 0.74rem; color: #54657A; margin-bottom: 0.1rem; }
    .metric-value { font-size: 1.02rem; font-weight: 700; color: #0F2744; }
    .app-brand-bar {
        display: flex;
        align-items: center;
        gap: 12px;
        margin-bottom: 0.35rem;
    }
    .app-brand-title {
        font-size: 1.45rem;
        font-weight: 800;
        color: #0F2744;
        line-height: 1.2;
        margin: 0;
    }
    .app-brand-sub {
        font-size: 0.82rem;
        color: #475569;
        margin-top: 2px;
    }
    .author-badge {
        display: inline-block;
        background: #E0F2FE;
        color: #0369A1;
        border: 1px solid #7DD3FC;
        border-radius: 999px;
        padding: 2px 10px;
        font-size: 0.78rem;
        font-weight: 700;
        margin-left: 6px;
    }
    .app-footer {
        margin-top: 1.6rem;
        padding-top: 0.75rem;
        border-top: 1px solid #E2E8F0;
        text-align: center;
        font-size: 0.82rem;
        color: #64748B;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def _safe_set(obj: object, name: str, value: object) -> None:
    """Gán thuộc tính an toàn cho Pydantic model (chống ValueError khi lệch phiên bản trên Streamlit Cloud)."""
    try:
        setattr(obj, name, value)
    except (ValueError, AttributeError):
        object.__setattr__(obj, name, value)


def _init_state() -> None:
    if "project" not in st.session_state:
        st.session_state.project = CulvertProject()
    else:
        # Auto-migrate stale CulvertProject/RoadEmbankment cached in session_state across hot-reloads
        cur = st.session_state.project
        if (
            not isinstance(cur, CulvertProject)
            or "b_le_dat_trai" not in getattr(type(cur.road), "model_fields", {})
            or "vat_tren_ngang" not in getattr(type(cur.section), "model_fields", {})
            or "dx_cong" not in getattr(type(cur.info), "model_fields", {})
            or "huong_di_dau" not in getattr(type(cur.info), "model_fields", {})
            or "che_do_tuyen_doc" not in getattr(type(cur.profile), "model_fields", {})
        ):
            try:
                st.session_state.project = CulvertProject.from_dict(cur.model_dump())
            except Exception:
                st.session_state.project = CulvertProject()
    if "config_version" not in st.session_state:
        st.session_state.config_version = 0
    if "logo_uploader_ver" not in st.session_state:
        st.session_state.logo_uploader_ver = 0
    if "shift_ver" not in st.session_state:
        st.session_state.shift_ver = 0
    if "xs_raw_bytes" not in st.session_state:
        st.session_state.xs_raw_bytes = None
    if "xs_filename" not in st.session_state:
        st.session_state.xs_filename = ""
    if "xs_preview" not in st.session_state:
        st.session_state.xs_preview = None
    if "xs_backup_project" not in st.session_state:
        st.session_state.xs_backup_project = None
    if "xs_sync_notes" not in st.session_state:
        st.session_state.xs_sync_notes = []


_init_state()
proj: CulvertProject = st.session_state.project
ver: int = st.session_state.config_version
logo_ver: int = st.session_state.logo_uploader_ver
shift_ver: int = st.session_state.shift_ver

# Header bar with Box Culvert logo & TranDuyPhuoc author credit
hdr_left, hdr_right = st.columns([2.35, 1.0])
with hdr_left:
    _logo_html = ""
    if _APP_LOGO_PNG.is_file():
        _b64_logo = base64.b64encode(_APP_LOGO_PNG.read_bytes()).decode("ascii")
        _logo_html = (
            f'<img src="data:image/png;base64,{_b64_logo}" '
            'alt="Logo Cống Hộp" width="46" height="46" '
            'style="border-radius:10px; box-shadow:0 2px 6px rgba(15,39,68,0.18); flex-shrink:0;" />'
        )
    st.markdown(
        f"""
        <div class="app-brand-bar">
            {_logo_html}
            <div>
                <div class="app-brand-title">
                    CulvertCAD Pro — Vẽ Cống Hiện Trạng (AutoCAD DXF + PDF A3)
                </div>
                <div class="app-brand-sub">
                    Phần mềm thiết kế &amp; lập hồ sơ cống hộp hiện trạng
                    <span class="author-badge">✍️ Phần mềm được viết bởi TranDuyPhuoc</span>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
with hdr_right:
    tpl_ok = resolve_template_path() is not None
    reg_font, bold_font = find_arial_fonts()
    status_bits = [
        "✅ Khung tên mẫu A3" if tpl_ok else "⚠️ Chế độ dựng khung tên dự phòng",
        f"✅ Font Unicode ({reg_font.stem})" if reg_font else "⚠️ Thiếu font Unicode",
    ]
    st.caption("  |  ".join(status_bits))

# Main 2-column workspace
col_in, col_prev = st.columns([1.05, 1.45], gap="medium")

with col_in:
    tabs = st.tabs(
        [
            "1. Thông tin",
            "2. Nền đường",
            "3. Tuyến dọc",
            "4. Tiết diện",
            "5. ĐTN (X-Z)",
            "6. Tường đầu",
            "7. Tường cánh",
            "8. Sân & Gia cố",
            "9. Khung tên",
        ]
    )

    # ------------------------------------------------------------------
    # TAB 1: Thông tin cống + Đơn vị & Logo + Nhân sự ký duyệt
    # ------------------------------------------------------------------
    with tabs[0]:
        st.markdown("##### 1. Thông tin định danh cống")
        c1, c2 = st.columns(2)
        proj.info.ly_trinh = c1.text_input("Lý trình", value=proj.info.ly_trinh, key=f"ly_trinh_{ver}")
        proj.info.ky_hieu = c2.text_input("Ký hiệu cống", value=proj.info.ky_hieu, key=f"ky_hieu_{ver}")
        proj.info.ten_cong = st.text_input("Mô tả loại cống", value=proj.info.ten_cong, key=f"ten_cong_{ver}")

        c3, c4 = st.columns(2)
        proj.info.goc_xien = c3.number_input(
            "Góc xiên α (độ)", min_value=30.0, max_value=150.0, value=float(proj.info.goc_xien),
            step=5.0, key=f"goc_xien_{ver}",
        )
        proj.info.ty_le = int(
            c4.number_input(
                "Tỷ lệ bản vẽ 1:S (tùy chỉnh)",
                min_value=10,
                max_value=2000,
                value=int(proj.info.ty_le),
                step=5,
                help="Nhập trực tiếp mẫu số tỷ lệ S mong muốn (VD: 50, 75, 100, 125, 150, 200, 250...).",
                key=f"ty_le_{ver}",
            )
        )

        mode_label = st.radio(
            "Chế độ xác định chiều dài thân cống",
            options=["auto", "manual"],
            index=0 if proj.info.che_do_chieu_dai == "auto" else 1,
            format_func=lambda m: (
                "Tự động giao mái taluy" if m == "auto" else "Nhập chiều dài đo thực tế (L_TL, L_HL)"
            ),
            horizontal=True,
            key=f"che_do_dai_{ver}",
        )
        proj.info.che_do_chieu_dai = mode_label

        st.markdown("##### Ghi chú 2 hướng đi trên mặt bằng")
        _show_dir = st.checkbox(
            "Hiển thị đường cắt (breakline) & mũi tên hướng đi",
            value=bool(getattr(proj.info, "hien_thi_huong_di", True)),
            key=f"hien_thi_huong_di_{ver}",
        )
        _safe_set(proj.info, "hien_thi_huong_di", _show_dir)
        hd1, hd2 = st.columns(2)
        _safe_set(
            proj.info,
            "huong_di_dau",
            hd1.text_input(
                "Hướng 1 (Đầu tuyến / phía dưới mặt bằng)",
                value=str(getattr(proj.info, "huong_di_dau", "ĐẦU ĐỒ ÁN")),
                placeholder="VD: ĐẦU ĐỒ ÁN, ĐI ĐÀ NẴNG, KM0+000...",
                disabled=not _show_dir,
                key=f"huong_di_dau_{ver}",
            ),
        )
        _safe_set(
            proj.info,
            "huong_di_cuoi",
            hd2.text_input(
                "Hướng 2 (Cuối tuyến / phía trên mặt bằng)",
                value=str(getattr(proj.info, "huong_di_cuoi", "CUỐI ĐỒ ÁN")),
                placeholder="VD: CUỐI ĐỒ ÁN, ĐI QUẢNG NAM, KM1+500...",
                disabled=not _show_dir,
                key=f"huong_di_cuoi_{ver}",
            ),
        )

        st.divider()

        # Khối A: Đơn vị & Logo
        tb = proj.titleblock
        st.markdown("##### 2. Đơn vị & Logo công ty")
        tb.company_name = st.text_input(
            "Tên công ty (hiển thị trên khung tên)",
            value=tb.company_name,
            key=f"company_name_{ver}",
        )

        logo_col_left, logo_col_right = st.columns([1.45, 1.0])
        with logo_col_left:
            uploaded_logo = st.file_uploader(
                "Tải logo công ty (PNG, JPG, SVG — tối đa 5 MB)",
                type=["png", "jpg", "jpeg", "svg"],
                key=f"logo_uploader_{ver}_{logo_ver}",
            )
            if uploaded_logo is not None:
                try:
                    rel_path, b64_str, saved_name = validate_and_save_logo(
                        uploaded_logo.getvalue(), uploaded_logo.name
                    )
                    tb.company_logo_path = rel_path
                    tb.company_logo_b64 = b64_str
                    tb.company_logo_filename = saved_name
                    st.session_state.logo_uploader_ver += 1
                    st.toast(f"Đã cập nhật logo công ty: {uploaded_logo.name}", icon="✅")
                    st.rerun()
                except ValueError as err:
                    st.error(f"Logo không hợp lệ: {err}")

            btn_paste, btn_del = st.columns(2)
            if btn_paste.button("📋 Dán logo từ Clipboard", width="stretch", key=f"paste_logo_{ver}"):
                clip_data = grab_logo_from_clipboard()
                if clip_data is None:
                    st.warning(
                        "Không đọc được ảnh từ Clipboard (khi chạy trực tuyến trên Web Cloud, "
                        "vui lòng dùng ô Tải logo công ty bên trên — hỗ trợ PNG/JPG/SVG)."
                    )
                else:
                    try:
                        rel_path, b64_str, saved_name = validate_and_save_logo(clip_data[0], clip_data[1])
                        tb.company_logo_path = rel_path
                        tb.company_logo_b64 = b64_str
                        tb.company_logo_filename = saved_name
                        st.session_state.logo_uploader_ver += 1
                        st.toast("Đã dán logo từ Clipboard!", icon="✅")
                        st.rerun()
                    except ValueError as err:
                        st.error(f"Ảnh Clipboard không hợp lệ: {err}")

            if btn_del.button(
                "🗑️ Xóa logo",
                width="stretch",
                disabled=not tb.has_custom_logo,
                key=f"del_logo_{ver}",
            ):
                tb.clear_logo()
                st.session_state.logo_uploader_ver += 1
                st.toast("Đã xóa logo công ty (quay về logo mẫu mặc định).", icon="ℹ️")
                st.rerun()

        with logo_col_right:
            logo_preview_bytes = (
                load_logo_png_bytes(tb.company_logo_b64, tb.company_logo_path)
                if tb.has_custom_logo
                else None
            )
            if logo_preview_bytes:
                st.image(
                    logo_preview_bytes,
                    caption=tb.company_logo_filename or tb.company_logo_path or "Logo công ty",
                    width="stretch",
                )
            else:
                st.info("Đang dùng logo mặc định từ KHUNG TÊN MẪU.dxf")

        st.divider()

        # Khối B: Nhân sự ký duyệt (7 trường chuẩn)
        st.markdown("##### 3. Nhân sự ký duyệt khung tên")
        r1a, r1b = st.columns(2)
        tb.director_name = r1a.text_input(
            "Tên giám đốc", value=tb.director_name, key=f"director_name_{ver}"
        )
        tb.tech_manager_name = r1b.text_input(
            "Tên quản lý kỹ thuật", value=tb.tech_manager_name, key=f"tech_manager_name_{ver}"
        )

        r2a, r2b = st.columns(2)
        tb.project_lead_name = r2a.text_input(
            "Tên chủ nhiệm dự án", value=tb.project_lead_name, key=f"project_lead_name_{ver}"
        )
        tb.kstk_dept_name = r2b.text_input(
            "Tên phòng KSTK", value=tb.kstk_dept_name, key=f"kstk_dept_name_{ver}"
        )

        r3a, r3b, r3c = st.columns(3)
        tb.drainage_lead_name = r3a.text_input(
            "Chủ trì TK thoát nước", value=tb.drainage_lead_name, key=f"drainage_lead_name_{ver}"
        )
        tb.checker_name = r3b.text_input(
            "Tên kiểm tra", value=tb.checker_name, key=f"checker_name_{ver}"
        )
        tb.designer_name = r3c.text_input(
            "Tên thiết kế", value=tb.designer_name, key=f"designer_name_{ver}"
        )

    # ------------------------------------------------------------------
    # TAB 2: Nền đường & Taluy (+ Import trắc ngang CAD DXF/DWG)
    # ------------------------------------------------------------------
    with tabs[1]:
        # Khu vực Import trắc ngang CAD (.dxf / .dwg)
        with st.expander("📥 Import trắc ngang CAD (.dxf / .dwg) — Tự động đồng bộ Nền đường & ĐTN", expanded=True):
            up_xs = st.file_uploader(
                "Tải tệp bản vẽ trắc ngang (.dxf hoặc .dwg)",
                type=["dxf", "dwg"],
                key="xs_file_uploader",
            )
            sample_xs_path = Path(__file__).resolve().parent / "trac ngang chuan.dxf"
            xs_btn_row1, xs_btn_row2 = st.columns([1.3, 1.0])
            if up_xs is not None:
                st.session_state.xs_raw_bytes = up_xs.getvalue()
                st.session_state.xs_filename = up_xs.name
            if sample_xs_path.is_file():
                if xs_btn_row2.button("📂 Nạp mẫu `trac ngang chuan.dxf`", width="stretch", key="xs_load_sample"):
                    st.session_state.xs_raw_bytes = sample_xs_path.read_bytes()
                    st.session_state.xs_filename = sample_xs_path.name
                    try:
                        st.session_state.xs_preview = import_cross_section(
                            st.session_state.xs_raw_bytes,
                            filename=st.session_state.xs_filename,
                        )
                    except Exception as exc:
                        st.error(f"Lỗi đọc trắc ngang mẫu: {exc}")

            # Optional manual layer & unit overrides when file differs from standard
            xs_overrides: dict[str, str] = {}
            xs_unit_mode = "auto"
            xs_dedup_tol = 0.05
            if st.session_state.xs_raw_bytes is not None:
                with st.expander(f"⚙️ Tùy chọn Layer & Đơn vị ({st.session_state.xs_filename})", expanded=False):
                    u_col1, u_col2 = st.columns(2)
                    xs_unit_mode = u_col1.selectbox(
                        "Đơn vị bản vẽ trắc ngang",
                        options=["auto", "m", "cm", "mm"],
                        format_func=lambda u: {"auto": "Tự động nhận diện", "m": "Mét (m)", "cm": "Centimet (cm)", "mm": "Milimet (mm)"}[u],
                        key="xs_unit_sel",
                    )
                    xs_dedup_tol = u_col2.number_input(
                        "Ngưỡng lọc trùng điểm ĐTN (m)",
                        min_value=0.0, max_value=0.50, value=0.05, step=0.01, format="%.2f",
                        key="xs_dedup_tol",
                    )
                    try:
                        avail_lyrs = list_dxf_layers(
                            st.session_state.xs_raw_bytes, filename=st.session_state.xs_filename
                        )
                    except DwgConversionUnavailableError as exc:
                        st.warning(str(exc))
                        avail_lyrs = []
                    except Exception:
                        avail_lyrs = []

                    if avail_lyrs:
                        opts = ["(Tự động)"] + avail_lyrs
                        ov_roles = [
                            ("natural_ground", "Layer ĐTN (Mặt đất tự nhiên)"),
                            ("centerline", "Layer Tim tuyến"),
                            ("pavement_left", "Layer Mặt đường Trái"),
                            ("pavement_right", "Layer Mặt đường Phải"),
                            ("paved_shoulder_left", "Layer Lề gia cố / Rãnh đan Trái"),
                            ("paved_shoulder_right", "Layer Lề gia cố / Rãnh đan Phải"),
                            ("outer_shoulder_left", "Layer Vỉa hè / Lề ngoài Trái"),
                            ("outer_shoulder_right", "Layer Vỉa hè / Lề ngoài Phải"),
                            ("slope_left", "Layer Mái taluy Trái"),
                            ("slope_right", "Layer Mái taluy Phải"),
                        ]
                        for r_i in range(0, len(ov_roles), 2):
                            oc1, oc2 = st.columns(2)
                            k1, lbl1 = ov_roles[r_i]
                            xs_overrides[k1] = oc1.selectbox(lbl1, options=opts, key=f"xs_ov_{k1}")
                            if r_i + 1 < len(ov_roles):
                                k2, lbl2 = ov_roles[r_i + 1]
                                xs_overrides[k2] = oc2.selectbox(lbl2, options=opts, key=f"xs_ov_{k2}")

                if xs_btn_row1.button("🔍 Đọc & xem trước trắc ngang", type="primary", width="stretch", key="xs_parse_btn"):
                    try:
                        st.session_state.xs_preview = import_cross_section(
                            st.session_state.xs_raw_bytes,
                            filename=st.session_state.xs_filename,
                            layer_overrides=xs_overrides,
                            unit_mode=xs_unit_mode,
                            dedup_tol_m=float(xs_dedup_tol),
                        )
                    except DwgConversionUnavailableError as exc:
                        st.warning(str(exc))
                        st.session_state.xs_preview = None
                    except Exception as exc:
                        st.error(f"Không thể bóc tách tệp trắc ngang: {exc}")
                        st.session_state.xs_preview = None

            # Show preview overlay + extracted table + Apply / Restore controls
            xs_imp = st.session_state.xs_preview
            if xs_imp is not None:
                for w_msg in xs_imp.warnings:
                    st.warning(f"⚠️ {w_msg}")

                fig_xs = render_cross_section_overlay_figure(xs_imp)
                st.pyplot(fig_xs, width="stretch")
                plt.close(fig_xs)

                df_xs_sum = pd.DataFrame(xs_imp.summary_rows(), columns=["Thông số bóc tách", "Giá trị"])
                st.dataframe(df_xs_sum, hide_index=True, width="stretch", height=250)

                opt_sync1, opt_sync2 = st.columns(2)
                sync_station = opt_sync1.checkbox(
                    "Đồng bộ Lý trình (nếu có)", value=True, key="xs_sync_station"
                )
                auto_adj_z = opt_sync2.checkbox(
                    "Tự chỉnh đáy cống nếu lệch cao độ lớn", value=True, key="xs_auto_adj_z"
                )

                act1, act2 = st.columns(2)
                if act1.button("✅ Áp dụng & Đồng bộ toàn bộ", type="primary", width="stretch", key="xs_apply_btn"):
                    if st.session_state.xs_backup_project is None:
                        st.session_state.xs_backup_project = copy.deepcopy(proj)
                    notes = apply_cross_section_to_project(
                        proj,
                        xs_imp,
                        sync_station=sync_station,
                        auto_adjust_culvert_if_invalid=auto_adj_z,
                    )
                    st.session_state.xs_sync_notes = notes
                    st.session_state.config_version += 1
                    st.toast("Đã áp dụng & đồng bộ trắc ngang sang toàn bộ các Tab!", icon="✅")
                    st.rerun()

                if act2.button(
                    "↩️ Khôi phục nhập tay",
                    width="stretch",
                    disabled=st.session_state.xs_backup_project is None,
                    key="xs_restore_btn",
                ):
                    st.session_state.project = copy.deepcopy(st.session_state.xs_backup_project)
                    st.session_state.xs_backup_project = None
                    st.session_state.xs_sync_notes = []
                    st.session_state.config_version += 1
                    st.toast("Đã khôi phục lại số liệu nhập tay trước khi Import!", icon="↩️")
                    st.rerun()

            elif st.session_state.xs_backup_project is not None:
                if st.button("↩️ Khôi phục nhập tay trước khi Import", width="stretch", key="xs_restore_only"):
                    st.session_state.project = copy.deepcopy(st.session_state.xs_backup_project)
                    st.session_state.xs_backup_project = None
                    st.session_state.xs_sync_notes = []
                    st.session_state.config_version += 1
                    st.rerun()

            if st.session_state.xs_sync_notes:
                st.success(" • ".join(st.session_state.xs_sync_notes))

        st.markdown("##### Mặt cắt ngang nền đường & Mái taluy")
        proj.road.doi_xung = st.checkbox(
            "Nền đường đối xứng (Trái = Phải)", value=proj.road.doi_xung, key=f"road_sym_{ver}"
        )
        proj.road.z_tim = st.number_input(
            "Cao độ tim đường Z_tim (m)", value=float(proj.road.z_tim), step=0.05, format="%.2f",
            key=f"z_tim_{ver}",
        )

        cl_l, cl_r = st.columns(2)
        with cl_l:
            st.caption("Phía Trái (Thượng lưu)")
            proj.road.b_trai = st.number_input(
                "Bề rộng nửa nền B_trái (m)", min_value=1.0, value=float(proj.road.b_trai),
                step=0.25, format="%.2f", key=f"b_trai_{ver}",
            )
            proj.road.b_mat_trai = st.number_input(
                "Phần xe chạy trái B_mặt,T (m)", min_value=0.0, value=float(proj.road.b_mat_trai),
                step=0.25, format="%.2f", key=f"b_mat_t_{ver}",
            )
            proj.road.b_le_giaco_trai = st.number_input(
                "Lề gia cố / Rãnh đan trái (m)", min_value=0.0, value=float(proj.road.b_le_giaco_trai),
                step=0.10, format="%.2f", key=f"b_le_t_{ver}",
            )
            _safe_set(
                proj.road,
                "b_le_dat_trai",
                st.number_input(
                    "Lề đất / Vỉa hè trái (m)", min_value=0.0,
                    value=float(getattr(proj.road, "b_le_dat_trai", 1.0)),
                    step=0.25, format="%.2f", key=f"b_ledat_t_{ver}",
                ),
            )
            il1, il2 = st.columns(2)
            _safe_set(
                proj.road,
                "i_mat_trai_pct",
                il1.number_input(
                    "i_mặt,T (%)", value=float(getattr(proj.road, "i_mat_trai_pct", 2.0)),
                    step=0.5, format="%.2f", key=f"imat_t_{ver}",
                ),
            )
            _safe_set(
                proj.road,
                "i_le_trai_pct",
                il2.number_input(
                    "i_lề,T (%)", value=float(getattr(proj.road, "i_le_trai_pct", 2.0)),
                    step=0.5, format="%.2f", key=f"ile_t_{ver}",
                ),
            )
            proj.road.z_vai_trai = st.number_input(
                "Cao độ vai trái Z_vai,T (m)", value=float(proj.road.z_vai_trai),
                step=0.02, format="%.2f", key=f"z_vai_t_{ver}",
            )
            proj.road.m_taluy_trai = st.number_input(
                "Hệ số taluy trái m_T (1:m)", min_value=0.25, value=float(proj.road.m_taluy_trai),
                step=0.25, format="%.2f", key=f"m_t_{ver}",
            )

        with cl_r:
            st.caption("Phía Phải (Hạ lưu)")
            if proj.road.doi_xung:
                proj.road.b_phai = proj.road.b_trai
                proj.road.b_mat_phai = proj.road.b_mat_trai
                proj.road.b_le_giaco_phai = proj.road.b_le_giaco_trai
                _safe_set(proj.road, "b_le_dat_phai", getattr(proj.road, "b_le_dat_trai", 1.0))
                _safe_set(proj.road, "i_mat_phai_pct", getattr(proj.road, "i_mat_trai_pct", 2.0))
                _safe_set(proj.road, "i_le_phai_pct", getattr(proj.road, "i_le_trai_pct", 2.0))
                proj.road.z_vai_phai = proj.road.z_vai_trai
                proj.road.m_taluy_phai = proj.road.m_taluy_trai
                st.info("Đang lấy đối xứng bằng số liệu phía Trái.")
            else:
                proj.road.b_phai = st.number_input(
                    "Bề rộng nửa nền B_phải (m)", min_value=1.0, value=float(proj.road.b_phai),
                    step=0.25, format="%.2f", key=f"b_phai_{ver}",
                )
                proj.road.b_mat_phai = st.number_input(
                    "Phần xe chạy phải B_mặt,P (m)", min_value=0.0, value=float(proj.road.b_mat_phai),
                    step=0.25, format="%.2f", key=f"b_mat_p_{ver}",
                )
                proj.road.b_le_giaco_phai = st.number_input(
                    "Lề gia cố / Rãnh đan phải (m)", min_value=0.0, value=float(proj.road.b_le_giaco_phai),
                    step=0.10, format="%.2f", key=f"b_le_p_{ver}",
                )
                _safe_set(
                    proj.road,
                    "b_le_dat_phai",
                    st.number_input(
                        "Lề đất / Vỉa hè phải (m)", min_value=0.0,
                        value=float(getattr(proj.road, "b_le_dat_phai", 1.0)),
                        step=0.25, format="%.2f", key=f"b_ledat_p_{ver}",
                    ),
                )
                ir1, ir2 = st.columns(2)
                _safe_set(
                    proj.road,
                    "i_mat_phai_pct",
                    ir1.number_input(
                        "i_mặt,P (%)", value=float(getattr(proj.road, "i_mat_phai_pct", 2.0)),
                        step=0.5, format="%.2f", key=f"imat_p_{ver}",
                    ),
                )
                _safe_set(
                    proj.road,
                    "i_le_phai_pct",
                    ir2.number_input(
                        "i_lề,P (%)", value=float(getattr(proj.road, "i_le_phai_pct", 2.0)),
                        step=0.5, format="%.2f", key=f"ile_p_{ver}",
                    ),
                )
                proj.road.z_vai_phai = st.number_input(
                    "Cao độ vai phải Z_vai,P (m)", value=float(proj.road.z_vai_phai),
                    step=0.02, format="%.2f", key=f"z_vai_p_{ver}",
                )
                proj.road.m_taluy_phai = st.number_input(
                    "Hệ số taluy phải m_P (1:m)", min_value=0.25, value=float(proj.road.m_taluy_phai),
                    step=0.25, format="%.2f", key=f"m_p_{ver}",
                )

    # ------------------------------------------------------------------
    # TAB 3: Tuyến dọc (1 đoạn cống thẳng — 1 độ dốc duy nhất)
    # ------------------------------------------------------------------
    with tabs[2]:
        st.markdown("##### Tuyến dọc đáy cống (1 đoạn cống thẳng — 1 độ dốc duy nhất)")
        st.caption(
            "Cao độ đáy tại tim nền đường (X = 0) luôn được nội suy tuyến tính thẳng hàng, "
            "không cho phép gãy khúc 2 độ dốc khác nhau trên cùng một thân cống thẳng."
        )

        td_modes = ["two_ends", "tl_and_slope", "hl_and_slope", "three_points"]
        cur_td_mode = getattr(proj.profile, "che_do_tuyen_doc", "two_ends")
        if cur_td_mode not in td_modes:
            cur_td_mode = "two_ends"
        td_labels = {
            "two_ends": "1️⃣ Nhập cao độ 2 đầu (Z_TL & Z_HL) → Tự tính độ dốc i & Z_tim",
            "tl_and_slope": "2️⃣ Nhập Thượng lưu (Z_TL) + Độ dốc (i %) → Tự tính Z_HL & Z_tim",
            "hl_and_slope": "3️⃣ Nhập Hạ lưu (Z_HL) + Độ dốc (i %) → Tự tính Z_TL & Z_tim",
            "three_points": "4️⃣ Kiểm tra nhập tay cả 3 cao độ (Z_TL, Z_tim, Z_HL — báo lỗi nếu lệch độ dốc)",
        }
        _sel_td_mode = st.radio(
            "Chế độ khai báo tuyến dọc đáy cống",
            options=td_modes,
            index=td_modes.index(cur_td_mode),
            format_func=lambda m: td_labels[m],
            key=f"che_do_tuyen_doc_{ver}",
        )
        _safe_set(proj.profile, "che_do_tuyen_doc", _sel_td_mode)

        if proj.info.che_do_chieu_dai == "manual":
            l1, l2 = st.columns(2)
            proj.profile.l_tl = l1.number_input(
                "Chiều dài thân TL — L_TL (m)", min_value=1.0, value=float(proj.profile.l_tl),
                step=0.5, format="%.2f", key=f"l_tl_{ver}",
            )
            proj.profile.l_hl = l2.number_input(
                "Chiều dài thân HL — L_HL (m)", min_value=1.0, value=float(proj.profile.l_hl),
                step=0.5, format="%.2f", key=f"l_hl_{ver}",
            )
        else:
            st.caption("Chiều dài L_TL và L_HL đang tự động giải theo giao điểm bản nắp cống với mái taluy.")

        # Editable inputs according to selected mode
        if _sel_td_mode == "two_ends":
            p1, p2 = st.columns(2)
            proj.profile.z_day_tl = p1.number_input(
                "Cao độ đáy Thượng lưu Z_TL (m)", value=float(proj.profile.z_day_tl),
                step=0.05, format="%.3f", key=f"z_tl_{ver}",
            )
            proj.profile.z_day_hl = p2.number_input(
                "Cao độ đáy Hạ lưu Z_HL (m)", value=float(proj.profile.z_day_hl),
                step=0.05, format="%.3f", key=f"z_hl_{ver}",
            )
        elif _sel_td_mode == "tl_and_slope":
            p1, p2 = st.columns(2)
            proj.profile.z_day_tl = p1.number_input(
                "Cao độ đáy Thượng lưu Z_TL (m)", value=float(proj.profile.z_day_tl),
                step=0.05, format="%.3f", key=f"z_tl_{ver}",
            )
            _safe_set(
                proj.profile,
                "i_cong_pct",
                p2.number_input(
                    "Độ dốc dọc đáy cống i (%)",
                    value=float(getattr(proj.profile, "i_cong_pct", 1.0)),
                    step=0.10, format="%.3f", key=f"i_cong_{ver}",
                ),
            )
        elif _sel_td_mode == "hl_and_slope":
            p1, p2 = st.columns(2)
            proj.profile.z_day_hl = p1.number_input(
                "Cao độ đáy Hạ lưu Z_HL (m)", value=float(proj.profile.z_day_hl),
                step=0.05, format="%.3f", key=f"z_hl_{ver}",
            )
            _safe_set(
                proj.profile,
                "i_cong_pct",
                p2.number_input(
                    "Độ dốc dọc đáy cống i (%)",
                    value=float(getattr(proj.profile, "i_cong_pct", 1.0)),
                    step=0.10, format="%.3f", key=f"i_cong_{ver}",
                ),
            )
        else:
            p1, p2, p3 = st.columns(3)
            proj.profile.z_day_tl = p1.number_input(
                "Cao độ đáy TL (m)", value=float(proj.profile.z_day_tl), step=0.05, format="%.3f",
                key=f"z_tl_{ver}",
            )
            proj.profile.z_day_tim = p2.number_input(
                "Cao độ đáy Tim cống (m)", value=float(proj.profile.z_day_tim), step=0.05, format="%.3f",
                key=f"z_tim_day_{ver}",
            )
            proj.profile.z_day_hl = p3.number_input(
                "Cao độ đáy HL (m)", value=float(proj.profile.z_day_hl), step=0.05, format="%.3f",
                key=f"z_hl_{ver}",
            )

        # Solve immediately to display synchronized auto-computed read-only values
        geom_td = compute_geometry(proj)
        _z_tl_ro = float(getattr(geom_td, "z_day_tl_eff", proj.profile.z_day_tl))
        _z_mid_ro = float(getattr(geom_td, "z_day_mid_eff", proj.profile.z_day_tim))
        _z_hl_ro = float(getattr(geom_td, "z_day_hl_eff", proj.profile.z_day_hl))
        _z_cl_ro = float(getattr(geom_td, "z_day_at_road_cl", _z_mid_ro))
        _kink_di_ro = float(getattr(geom_td, "kink_di_pct", 0.0))
        _kink_dz_ro = float(getattr(geom_td, "kink_dz_m", 0.0))
        if _sel_td_mode != "three_points":
            proj.profile.z_day_tl = round(_z_tl_ro, 4)
            proj.profile.z_day_tim = round(_z_mid_ro, 4)
            proj.profile.z_day_hl = round(_z_hl_ro, 4)
            _safe_set(proj.profile, "i_cong_pct", round(geom_td.i_avg_pct, 4))

        st.markdown("###### Kết quả tuyến dọc đồng bộ (tự tính khớp 1 đường thẳng)")
        ro1, ro2, ro3, ro4 = st.columns(4)
        ro1.text_input("Z_TL (m)", value=f"{_z_tl_ro:+.3f}", disabled=True, key=f"ro_ztl_{ver}")
        ro2.text_input("Z_tim đường (X=0)", value=f"{_z_cl_ro:+.3f}", disabled=True, key=f"ro_ztim_{ver}")
        ro3.text_input("Z_HL (m)", value=f"{_z_hl_ro:+.3f}", disabled=True, key=f"ro_zhl_{ver}")
        ro4.text_input("Độ dốc i (%)", value=f"{geom_td.i_avg_pct:.3f} %", disabled=True, key=f"ro_i_{ver}")

        if _kink_di_ro > 0.01 or _kink_dz_ro > 0.005:
            st.error(
                f"⛔ LỖI LỆCH ĐỘ DỐC: i1 = {geom_td.i1_pct:.2f}% ≠ i2 = {geom_td.i2_pct:.2f}% "
                f"(|Δi| = {_kink_di_ro:.3f}% > 0.01%, ΔZ = {_kink_dz_ro:.3f} m > 0.005 m). "
                "Vui lòng sửa lại Z_tim cho khớp đường thẳng hoặc chọn chế độ 1–3 để tự động nội suy!"
            )

    # ------------------------------------------------------------------
    # TAB 4: Tiết diện thân cống
    # ------------------------------------------------------------------
    with tabs[3]:
        st.markdown("##### Tiết diện cống hộp BTCT")
        s1, s2, s3 = st.columns(3)
        proj.section.so_cua = int(
            s1.number_input("Số cửa n", min_value=1, max_value=6, value=int(proj.section.so_cua), step=1, key=f"so_cua_{ver}")
        )
        proj.section.b0 = s2.number_input(
            "Khẩu độ B0 (m)", min_value=0.4, value=float(proj.section.b0), step=0.25, format="%.2f", key=f"b0_{ver}"
        )
        proj.section.h0 = s3.number_input(
            "Chiều cao H0 (m)", min_value=0.4, value=float(proj.section.h0), step=0.25, format="%.2f", key=f"h0_{ver}"
        )

        s4, s5, s6 = st.columns(3)
        proj.section.t_nap = s4.number_input(
            "Bản nắp t_t (m)", min_value=0.10, value=float(proj.section.t_nap), step=0.05, format="%.2f", key=f"t_nap_{ver}"
        )
        proj.section.t_day = s5.number_input(
            "Bản đáy t_b (m)", min_value=0.10, value=float(proj.section.t_day), step=0.05, format="%.2f", key=f"t_day_{ver}"
        )
        proj.section.t_vach_ngoai = s6.number_input(
            "Vách ngoài t_w (m)", min_value=0.10, value=float(proj.section.t_vach_ngoai), step=0.05, format="%.2f", key=f"t_w_{ver}"
        )

        s7, s8 = st.columns(2)
        proj.section.t_vach_giua = s7.number_input(
            "Vách giữa t_wm (m)", min_value=0.10, value=float(proj.section.t_vach_giua), step=0.05, format="%.2f", key=f"t_wm_{ver}"
        )
        proj.section.t_dem_than = s8.number_input(
            "Lớp đệm móng (m)", min_value=0.0, value=float(proj.section.t_dem_than), step=0.05, format="%.2f", key=f"t_dem_{ver}"
        )

        st.divider()
        st.markdown("##### Khai báo kích thước vát cống (Vát nách lòng cống)")
        # Quick preset buttons for common culvert chamfers
        p_cols = st.columns(5)
        presets = [
            ("Không vát", 0.0, 0.0),
            ("15×15 cm", 0.15, 0.15),
            ("20×20 cm", 0.20, 0.20),
            ("30×30 cm", 0.30, 0.30),
            ("30×20 cm", 0.30, 0.20),
        ]
        for p_col, (p_lbl, px, py) in zip(p_cols, presets):
            if p_col.button(p_lbl, width="stretch", key=f"vat_pre_{p_lbl}_{ver}"):
                _safe_set(proj.section, "vat_tren_ngang", px)
                _safe_set(proj.section, "vat_tren_dung", py)
                _safe_set(proj.section, "vat_duoi_ngang", px)
                _safe_set(proj.section, "vat_duoi_dung", py)
                proj.section.vat_nach = px
                st.session_state.config_version += 1
                st.rerun()

        _vat_sym = st.checkbox(
            "Vát nách đối xứng (Góc trên = Góc dưới)",
            value=bool(getattr(proj.section, "vat_doi_xung", True)),
            key=f"vat_sym_{ver}",
        )
        _safe_set(proj.section, "vat_doi_xung", _vat_sym)
        vt1, vt2 = st.columns(2)
        _v_tx = vt1.number_input(
            "Vát góc trên — Ngang c_t,x (m)",
            min_value=0.0,
            max_value=float(proj.section.b0 * 0.45),
            value=min(float(getattr(proj.section, "vat_tren_ngang", proj.section.vat_nach)), float(proj.section.b0 * 0.45)),
            step=0.05,
            format="%.2f",
            key=f"vat_tx_{ver}",
        )
        _safe_set(proj.section, "vat_tren_ngang", _v_tx)
        _v_ty = vt2.number_input(
            "Vát góc trên — Đứng c_t,y (m)",
            min_value=0.0,
            max_value=float(proj.section.h0 * 0.45),
            value=min(float(getattr(proj.section, "vat_tren_dung", proj.section.vat_nach)), float(proj.section.h0 * 0.45)),
            step=0.05,
            format="%.2f",
            key=f"vat_ty_{ver}",
        )
        _safe_set(proj.section, "vat_tren_dung", _v_ty)
        if _vat_sym:
            _safe_set(proj.section, "vat_duoi_ngang", _v_tx)
            _safe_set(proj.section, "vat_duoi_dung", _v_ty)
        else:
            vd1, vd2 = st.columns(2)
            _safe_set(
                proj.section,
                "vat_duoi_ngang",
                vd1.number_input(
                    "Vát góc dưới — Ngang c_d,x (m)",
                    min_value=0.0,
                    max_value=float(proj.section.b0 * 0.45),
                    value=min(float(getattr(proj.section, "vat_duoi_ngang", proj.section.vat_nach)), float(proj.section.b0 * 0.45)),
                    step=0.05,
                    format="%.2f",
                    key=f"vat_dx_{ver}",
                ),
            )
            _safe_set(
                proj.section,
                "vat_duoi_dung",
                vd2.number_input(
                    "Vát góc dưới — Đứng c_d,y (m)",
                    min_value=0.0,
                    max_value=float(proj.section.h0 * 0.45),
                    value=min(float(getattr(proj.section, "vat_duoi_dung", proj.section.vat_nach)), float(proj.section.h0 * 0.45)),
                    step=0.05,
                    format="%.2f",
                    key=f"vat_dy_{ver}",
                ),
            )
        proj.section.vat_nach = _v_tx

        st.info(
            f"Phủ bì thân cống: **B_tổng = {proj.section.total_outer_width:.2f} m** × "
            f"**H_tổng = {proj.section.total_outer_height:.2f} m**  |  Vát nách: **{proj.section.chamfer_label()}**"
        )

    # ------------------------------------------------------------------
    # TAB 5: Đường mặt đất tự nhiên (X-Z)
    # ------------------------------------------------------------------
    with tabs[4]:
        st.markdown("##### Bảng điểm khảo sát Đường mặt đất tự nhiên (X, Z)")
        g_btn1, g_btn2 = st.columns(2)
        if g_btn1.button("↕️ Sắp xếp theo X tăng dần", width="stretch"):
            proj.ground.points = [GroundPoint(x=x, z=z) for x, z in proj.ground.sorted_points()]
            st.session_state.config_version += 1
            st.rerun()
        if g_btn2.button("✨ Sinh tự động theo đáy cống", width="stretch"):
            ztl, ztm, zhl = proj.profile.z_day_tl, proj.profile.z_day_tim, proj.profile.z_day_hl
            proj.ground.points = [
                GroundPoint(x=-20.0, z=round(ztl + 0.45, 2)),
                GroundPoint(x=-14.0, z=round(ztl + 0.22, 2)),
                GroundPoint(x=-8.0, z=round(ztl + 0.05, 2)),
                GroundPoint(x=0.0, z=round(ztm - 0.03, 2)),
                GroundPoint(x=8.0, z=round(zhl - 0.05, 2)),
                GroundPoint(x=14.0, z=round(zhl - 0.18, 2)),
                GroundPoint(x=20.0, z=round(zhl - 0.32, 2)),
            ]
            st.session_state.config_version += 1
            st.rerun()

        df_ground = pd.DataFrame(
            [{"X (m)": p.x, "Cao độ Z (m)": p.z} for p in proj.ground.points]
        )
        edited_df = st.data_editor(
            df_ground,
            num_rows="dynamic",
            width="stretch",
            height=290,
            key=f"ground_editor_{ver}",
        )
        valid_pts = []
        for _, row in edited_df.dropna().iterrows():
            try:
                valid_pts.append(GroundPoint(x=float(row["X (m)"]), z=float(row["Cao độ Z (m)"])))
            except (ValueError, TypeError):
                pass
        if len(valid_pts) >= 2:
            proj.ground.points = valid_pts

    # ------------------------------------------------------------------
    # TAB 6: Tường đầu (Headwall)
    # ------------------------------------------------------------------
    with tabs[5]:
        st.markdown("##### Tường đầu cống (Headwall)")
        proj.headwall.enabled = st.checkbox(
            "Bố trí tường đầu", value=proj.headwall.enabled, key=f"hw_en_{ver}"
        )
        if proj.headwall.enabled:
            hw_opts = ["both", "tl", "hl"]
            proj.headwall.vi_tri = st.selectbox(
                "Vị trí bố trí",
                options=hw_opts,
                index=hw_opts.index(proj.headwall.vi_tri),
                format_func=lambda v: {"both": "Cả 2 đầu (TL & HL)", "tl": "Chỉ Thượng lưu", "hl": "Chỉ Hạ lưu"}[v],
                key=f"hw_pos_{ver}",
            )
            h1, h2 = st.columns(2)
            proj.headwall.t_td = h1.number_input(
                "Bề dày tường đầu t_tđ (m)", min_value=0.15, value=float(proj.headwall.t_td),
                step=0.05, format="%.2f", key=f"t_td_{ver}",
            )
            proj.headwall.h_go = h2.number_input(
                "Gờ đỉnh trên nắp h_gờ (m)", min_value=0.0, value=float(proj.headwall.h_go),
                step=0.05, format="%.2f", key=f"h_go_{ver}",
            )
            h3, h4 = st.columns(2)
            proj.headwall.d_mong = h3.number_input(
                "Chiều sâu móng d_m,tđ (m)", min_value=0.2, value=float(proj.headwall.d_mong),
                step=0.1, format="%.2f", key=f"dm_td_{ver}",
            )
            proj.headwall.e_vai = h4.number_input(
                "Mở rộng vai mỗi bên e_tđ (m)", min_value=0.0, value=float(proj.headwall.e_vai),
                step=0.1, format="%.2f", key=f"e_vai_{ver}",
            )

    # ------------------------------------------------------------------
    # TAB 7: Tường cánh (Wingwall)
    # ------------------------------------------------------------------
    with tabs[6]:
        st.markdown("##### Tường cánh cống (Wingwall)")
        proj.wingwall.enabled = st.checkbox(
            "Bố trí tường cánh", value=proj.wingwall.enabled, key=f"ww_en_{ver}"
        )
        if proj.wingwall.enabled:
            w_top1, w_top2 = st.columns(2)
            ww_opts = ["both", "tl", "hl"]
            proj.wingwall.vi_tri = w_top1.selectbox(
                "Vị trí bố trí",
                options=ww_opts,
                index=ww_opts.index(proj.wingwall.vi_tri),
                format_func=lambda v: {"both": "Cả 2 đầu (TL & HL)", "tl": "Chỉ Thượng lưu", "hl": "Chỉ Hạ lưu"}[v],
                key=f"ww_pos_{ver}",
            )
            proj.wingwall.doi_xung = w_top2.checkbox(
                "Đối xứng TL = HL", value=proj.wingwall.doi_xung, key=f"ww_sym_{ver}"
            )
            w1, w2 = st.columns(2)
            proj.wingwall.l_tc_tl = w1.number_input(
                "Chiều dài chiếu dọc TL (m)", min_value=0.5, value=float(proj.wingwall.l_tc_tl),
                step=0.25, format="%.2f", key=f"ltc_tl_{ver}",
            )
            if proj.wingwall.doi_xung:
                proj.wingwall.l_tc_hl = proj.wingwall.l_tc_tl
                w2.metric("Chiều dài chiếu dọc HL (m)", f"{proj.wingwall.l_tc_hl:.2f}")
            else:
                proj.wingwall.l_tc_hl = w2.number_input(
                    "Chiều dài chiếu dọc HL (m)", min_value=0.5, value=float(proj.wingwall.l_tc_hl),
                    step=0.25, format="%.2f", key=f"ltc_hl_{ver}",
                )
            w3, w4 = st.columns(2)
            proj.wingwall.h_tc_ngoai = w3.number_input(
                "Chiều cao đầu ngoài H_tc (m)", min_value=0.3, value=float(proj.wingwall.h_tc_ngoai),
                step=0.1, format="%.2f", key=f"htc_{ver}",
            )
            proj.wingwall.goc_loe = w4.number_input(
                "Góc mở loe α_tc (độ)", min_value=0.0, max_value=60.0, value=float(proj.wingwall.goc_loe),
                step=5.0, format="%.1f", key=f"goc_loe_{ver}",
            )
            w5, w6 = st.columns(2)
            proj.wingwall.t_tc = w5.number_input(
                "Bề dày tường cánh t_tc (m)", min_value=0.15, value=float(proj.wingwall.t_tc),
                step=0.05, format="%.2f", key=f"t_tc_{ver}",
            )
            proj.wingwall.d_mong = w6.number_input(
                "Chiều sâu móng d_m,tc (m)", min_value=0.2, value=float(proj.wingwall.d_mong),
                step=0.1, format="%.2f", key=f"dm_tc_{ver}",
            )

    # ------------------------------------------------------------------
    # TAB 8: Sân cống – Chân khay – Gia cố
    # ------------------------------------------------------------------
    with tabs[7]:
        st.markdown("##### Sân cống, Chân khay & Gia cố đá hộc")
        proj.apron.enabled = st.checkbox(
            "Bố trí sân cống & gia cố", value=proj.apron.enabled, key=f"ap_en_{ver}"
        )
        if proj.apron.enabled:
            a1, a2 = st.columns(2)
            proj.apron.l_sc_tl = a1.number_input(
                "Chiều dài sân TL — L_sc,TL (m)", min_value=0.0, value=float(proj.apron.l_sc_tl),
                step=0.5, format="%.2f", key=f"lsc_tl_{ver}",
            )
            proj.apron.l_sc_hl = a2.number_input(
                "Chiều dài sân HL — L_sc,HL (m)", min_value=0.0, value=float(proj.apron.l_sc_hl),
                step=0.5, format="%.2f", key=f"lsc_hl_{ver}",
            )
            a3, a4, a5 = st.columns(3)
            proj.apron.t_sc = a3.number_input(
                "Dày BT sân t_sc (m)", min_value=0.10, value=float(proj.apron.t_sc),
                step=0.05, format="%.2f", key=f"t_sc_{ver}",
            )
            proj.apron.t_dem = a4.number_input(
                "Lớp đệm sân (m)", min_value=0.0, value=float(proj.apron.t_dem),
                step=0.05, format="%.2f", key=f"t_dem_sc_{ver}",
            )
            proj.apron.i_sc_pct = a5.number_input(
                "Độ dốc sân i_sc (%)", min_value=0.0, max_value=15.0, value=float(proj.apron.i_sc_pct),
                step=0.5, format="%.1f", key=f"i_sc_{ver}",
            )
            a6, a7 = st.columns(2)
            proj.apron.b_ck = a6.number_input(
                "Bề rộng chân khay b_ck (m)", min_value=0.0, value=float(proj.apron.b_ck),
                step=0.05, format="%.2f", key=f"b_ck_{ver}",
            )
            proj.apron.h_ck = a7.number_input(
                "Chiều sâu chân khay h_ck (m)", min_value=0.0, value=float(proj.apron.h_ck),
                step=0.1, format="%.2f", key=f"h_ck_{ver}",
            )
            a8, a9, a10 = st.columns(3)
            proj.apron.l_gc_tl = a8.number_input(
                "Gia cố đá hộc TL (m)", min_value=0.0, value=float(proj.apron.l_gc_tl),
                step=0.5, format="%.2f", key=f"lgc_tl_{ver}",
            )
            proj.apron.l_gc_hl = a9.number_input(
                "Gia cố đá hộc HL (m)", min_value=0.0, value=float(proj.apron.l_gc_hl),
                step=0.5, format="%.2f", key=f"lgc_hl_{ver}",
            )
            proj.apron.t_gc = a10.number_input(
                "Chiều dày đá hộc (m)", min_value=0.0, value=float(proj.apron.t_gc),
                step=0.05, format="%.2f", key=f"t_gc_{ver}",
            )

    # ------------------------------------------------------------------
    # TAB 9: Khung tên A3 & Lưu/Tải cấu hình JSON + Batch Excel
    # ------------------------------------------------------------------
    with tabs[8]:
        st.markdown("##### Thông số Khung tên chuẩn A3 (420 × 297 mm)")
        tb = proj.titleblock

        # Save / Load JSON profile
        j1, j2 = st.columns(2)
        j1.download_button(
            "💾 Lưu cấu hình dự án (JSON)",
            data=proj.to_json(indent=2).encode("utf-8"),
            file_name=f"project_profile_{proj.info.ky_hieu}.json",
            mime="application/json",
            width="stretch",
        )
        j2.download_button(
            "💾 Lưu riêng Khung tên (JSON)",
            data=proj.titleblock_to_json(indent=2).encode("utf-8"),
            file_name="titleblock_profile.json",
            mime="application/json",
            width="stretch",
        )

        uploaded_json = st.file_uploader(
            "📂 Tải lại cấu hình dự án / khung tên (.json)",
            type=["json"],
            key=f"json_up_{ver}",
        )
        if uploaded_json is not None:
            raw_json = uploaded_json.read().decode("utf-8")
            try:
                parsed = json.loads(raw_json)
                if "titleblock" in parsed and "info" in parsed:
                    st.session_state.project = CulvertProject.from_json(raw_json)
                else:
                    proj.apply_titleblock_json(raw_json)
                st.session_state.config_version += 1
                st.success("Đã nạp cấu hình JSON thành công!")
                st.rerun()
            except Exception as exc:
                st.error(f"Không đọc được file JSON: {exc}")

        with st.expander("1️⃣ Chủ đầu tư & Chi tiết Đơn vị tư vấn (Cột 1–2)", expanded=False):
            tb.chu_dau_tu_1 = st.text_input("Chủ đầu tư (Dòng 1)", value=tb.chu_dau_tu_1, key=f"cdt1_{ver}")
            tb.chu_dau_tu_2 = st.text_area("Chủ đầu tư (Dòng 2)", value=tb.chu_dau_tu_2, height=68, key=f"cdt2_{ver}")
            st.caption(
                f"🏢 Tên công ty hiện tại: **{tb.company_name}** "
                f"({'Logo riêng: ' + (tb.company_logo_filename or tb.company_logo_path) if tb.has_custom_logo else 'Logo mẫu mặc định'}) "
                "— *đổi tại Tab 1: Thông tin*"
            )
            tb.tu_van_en = st.text_input("Đơn vị tư vấn (Tiếng Anh — bỏ trống nếu không cần)", value=tb.tu_van_en, key=f"tv_en_{ver}")
            tb.tu_van_diachi = st.text_area("Địa chỉ / Tel / Fax / Email", value=tb.tu_van_diachi, height=88, key=f"tv_dc_{ver}")

        with st.expander("2️⃣ Chức danh & Tóm tắt Nhân sự ký duyệt (Cột 3–9)", expanded=False):
            k1, k2 = st.columns(2)
            tb.chuc_danh_lanh_dao = k1.text_input("Chức danh lãnh đạo (Cột 3)", value=tb.chuc_danh_lanh_dao, key=f"cd_ld_{ver}")
            tb.chu_tri_chuc_danh = k2.text_input("Tiêu đề cột Chủ trì (Cột 7)", value=tb.chu_tri_chuc_danh, key=f"ct_cd_{ver}")
            st.caption(
                f"• Giám đốc: **{tb.director_name}** | QLKT: **{tb.tech_manager_name}** | "
                f"CNDA: **{tb.project_lead_name}** | KSTK: **{tb.kstk_dept_name}** | "
                f"Chủ trì: **{tb.drainage_lead_name}** | Kiểm tra: **{tb.checker_name}** | "
                f"Thiết kế: **{tb.designer_name}** *(chỉnh sửa tại Tab 1: Thông tin)*"
            )

        with st.expander("3️⃣ Dự án, Tên bản vẽ & Phát hành (Cột 10–11)", expanded=True):
            tb.giai_doan_tk = st.text_input("Giai đoạn thiết kế", value=tb.giai_doan_tk, key=f"gd_{ver}")
            tb.ten_du_an_1 = st.text_input("Tên công trình / Dự án (Dòng 1)", value=tb.ten_du_an_1, key=f"da1_{ver}")
            tb.ten_du_an_2 = st.text_input("Tên công trình / Dự án (Dòng 2)", value=tb.ten_du_an_2, key=f"da2_{ver}")
            tb.dia_diem = st.text_input("Địa điểm xây dựng", value=tb.dia_diem, key=f"dd_{ver}")
            tb.ten_ban_ve = st.text_input(
                "Tên bản vẽ (hỗ trợ {ly_trinh}, {ky_hieu}, {n}, {B0}, {H0})",
                value=tb.ten_ban_ve,
                key=f"tbv_{ver}",
            )
            f1, f2, f3, f4 = st.columns(4)
            tb.auto_ty_le = f1.checkbox("Tỷ lệ tự động", value=tb.auto_ty_le, key=f"auto_tl_{ver}")
            if not tb.auto_ty_le:
                tb.ty_le_text = f1.text_input("Tỷ lệ", value=tb.ty_le_text, key=f"tl_txt_{ver}")
            else:
                tb.ty_le_text = f"1:{proj.info.ty_le}"
                f1.caption(f"Tỷ lệ: **{tb.ty_le_text}**")
            tb.thang_nam = f2.text_input("Tháng/Năm", value=tb.thang_nam, key=f"tn_{ver}")
            tb.so_ban_ve = f3.text_input("Số bản vẽ", value=tb.so_ban_ve, key=f"sbv_{ver}")
            tb.lan_xuat_ban = f4.text_input("Lần xuất bản", value=tb.lan_xuat_ban, key=f"lxb_{ver}")
            tb.ghi_chu_le_trai = st.text_input("Ghi chú lề trái (xoay 90°)", value=tb.ghi_chu_le_trai, key=f"gclt_{ver}")

        with st.expander("4️⃣ Xuất hàng loạt nhiều cống từ Excel (Batch DXF + PDF)", expanded=False):
            st.download_button(
                "📥 Tải file Excel mẫu (5 cống)",
                data=create_sample_excel_bytes(5),
                file_name="mau_khao_sat_5_cong.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                width="stretch",
            )
            excel_file = st.file_uploader("Upload bảng Excel danh sách cống (.xlsx)", type=["xlsx"])
            if excel_file is not None:
                try:
                    batch_projects = load_projects_from_excel(excel_file.read(), base_project=proj)
                    st.success(f"Đã đọc thành công **{len(batch_projects)} cống** từ Excel.")
                    b_col1, b_col2 = st.columns(2)
                    batch_color = st.session_state.get("pdf_color_mode", "monochrome")
                    batch_dxf_bytes = export_batch_dxf(batch_projects, spacing_m=10.0)
                    batch_pdf_bytes = export_batch_pdf(batch_projects, color_mode=batch_color)
                    b_col1.download_button(
                        f"⬇️ Xuất DXF tổng hợp ({len(batch_projects)} khung A3)",
                        data=batch_dxf_bytes,
                        file_name="CulvertCAD_Batch_All.dxf",
                        mime="application/dxf",
                        width="stretch",
                    )
                    b_col2.download_button(
                        f"⬇️ Xuất PDF tổng hợp ({len(batch_projects)} trang A3)",
                        data=batch_pdf_bytes,
                        file_name="CulvertCAD_Batch_All_A3.pdf",
                        mime="application/pdf",
                        width="stretch",
                    )
                except Exception as exc:
                    st.error(f"Lỗi đọc file Excel: {exc}")

# Compute geometry & run validator once all inputs are captured
geom = compute_geometry(proj)
validations = validate_project(proj, geom)

# ------------------------------------------------------------------
# RIGHT COLUMN: Interactive Preview & Export Controls
# ------------------------------------------------------------------
with col_prev:
    # Engineering KPI strip
    k_cols = st.columns(4)
    k_data = [
        ("Chiều dài thân L", f"{geom.l_total:.2f} m"),
        ("Độ dốc đáy cống i", f"{geom.i_avg_pct:.2f} %"),
        ("Đất đắp tại tim", f"{geom.h_dap_tim:.2f} m"),
        ("Tỷ lệ bản vẽ", f"1:{proj.info.ty_le} (ĐX 1:{geom.layout.recommended_scale})"),
    ]
    for col_k, (lbl, val) in zip(k_cols, k_data):
        col_k.markdown(
            f'<div class="metric-card"><div class="metric-label">{lbl}</div>'
            f'<div class="metric-value">{val}</div></div>',
            unsafe_allow_html=True,
        )

    st.write("")

    # Control bar: View mode + PDF color mode + Export buttons
    ctrl1, ctrl2 = st.columns([1.25, 1.0])
    view_mode = ctrl1.radio(
        "Chế độ xem trước",
        options=["three_views", "a3_sheet"],
        format_func=lambda m: (
            "📐 Bản vẽ 3 hình chiếu" if m == "three_views" else "📄 Khổ giấy A3 có khung tên chuẩn"
        ),
        horizontal=True,
    )
    pdf_color_mode: ColorMode = ctrl2.radio(
        "Chế độ màu in PDF A3",
        options=["monochrome", "color"],
        format_func=lambda m: "Đen trắng kỹ thuật (CTB)" if m == "monochrome" else "Màu CAD",
        horizontal=True,
        key="pdf_color_mode",
    )

    # ------------------------------------------------------------------
    # THANH CÔNG CỤ DỊCH CHUYỂN CẢ CỐNG TRÁI / PHẢI SO VỚI TIM ĐƯỜNG
    # ------------------------------------------------------------------
    with st.container(border=True):
        _cur_dx = float(getattr(proj.info, "dx_cong", 0.0))
        dir_label = (
            "Đúng tim đường (0.00 m)"
            if abs(_cur_dx) < 0.01
            else (
                f"Dịch Trái / Thượng lưu {abs(_cur_dx):.2f} m"
                if _cur_dx < 0
                else f"Dịch Phải / Hạ lưu {abs(_cur_dx):.2f} m"
            )
        )
        st.caption(f"↔️ **Thanh công cụ dịch toàn bộ cống so với Tim đường (X = 0):** `{dir_label}`")
        tb_cols = st.columns([1, 1, 1, 1.35, 1, 1, 1])
        step_actions = [
            ("⏪ -1.0m", -1.0),
            ("◀ -0.5m", -0.5),
            ("◀ -0.1m", -0.1),
            ("⟲ Tim (0m)", None),
            ("+0.1m ▶", 0.1),
            ("+0.5m ▶", 0.5),
            ("+1.0m ⏩", 1.0),
        ]
        for b_col, (b_lbl, delta) in zip(tb_cols, step_actions):
            if b_col.button(b_lbl, width="stretch", key=f"shift_btn_{b_lbl}_{ver}_{shift_ver}"):
                if delta is None:
                    _safe_set(proj.info, "dx_cong", 0.0)
                else:
                    _safe_set(proj.info, "dx_cong", round(max(-30.0, min(30.0, _cur_dx + delta)), 2))
                st.session_state.shift_ver += 1
                st.rerun()

        sl_col, num_col = st.columns([3.2, 1.0])
        new_dx_slider = sl_col.slider(
            "Kéo dịch cả cống (âm = Trái/TL, dương = Phải/HL, đơn vị m)",
            min_value=-15.0,
            max_value=15.0,
            value=max(-15.0, min(15.0, _cur_dx)),
            step=0.1,
            format="%.1f m",
            label_visibility="collapsed",
            key=f"dx_slider_{ver}_{shift_ver}",
        )
        if abs(new_dx_slider - _cur_dx) >= 1e-4 and abs(_cur_dx) <= 15.0:
            _cur_dx = round(float(new_dx_slider), 2)
            _safe_set(proj.info, "dx_cong", _cur_dx)

        new_dx_num = num_col.number_input(
            "dx (m)",
            min_value=-30.0,
            max_value=30.0,
            value=_cur_dx,
            step=0.1,
            format="%.2f",
            label_visibility="collapsed",
            key=f"dx_num_{ver}_{shift_ver}",
        )
        if abs(new_dx_num - _cur_dx) >= 1e-4:
            _safe_set(proj.info, "dx_cong", round(float(new_dx_num), 2))
            st.session_state.shift_ver += 1
            st.rerun()

    # Recompute geometry after toolbar shift update so preview & downloads reflect live position immediately
    geom = compute_geometry(proj)
    validations = validate_project(proj, geom)

    # Validation alerts
    for msg in validations:
        if msg.level == "error":
            st.error(f"⛔ {msg.message}")
        elif msg.level == "warning":
            st.warning(f"⚠️ {msg.message}")
        else:
            st.info(f"ℹ️ {msg.message}")

    # Render selected preview
    if view_mode == "three_views":
        dark_theme = st.toggle("Nền tối kiểu AutoCAD Model Space", value=True)
        fig = render_three_views_figure(proj, geom, dark_cad=dark_theme)
        st.pyplot(fig, width="stretch")
        plt.close(fig)
    else:
        a3_png = render_a3_sheet_png(proj, geom, color_mode=pdf_color_mode, dpi=150)
        st.image(
            a3_png,
            caption=f"Xem trước WYSIWYG khổ A3 ngang (420 × 297 mm) — Tỷ lệ 1:{proj.info.ty_le} — {proj.titleblock.so_ban_ve}",
            width="stretch",
        )

    # Direct single-culvert export buttons (BLOCKED when any hard error exists, e.g. SLOPE_MISMATCH!)
    blocking_errors = [m for m in validations if m.level == "error"]
    exp1, exp2 = st.columns(2)
    safe_tag = proj.info.ky_hieu.replace(" ", "_").replace("/", "-")
    if blocking_errors:
        st.error(
            "🚫 **Đã chặn xuất file DXF / PDF** do còn lỗi hình học/độ dốc nghiêm trọng bên trên. "
            "Vui lòng sửa lại cao độ cho khớp hoặc chuyển sang chế độ tính độ dốc tự động (Tab 3)."
        )
        exp1.download_button(
            label="🔒 Xuất bản vẽ AutoCAD (.dxf) — Đang bị chặn",
            data=b"",
            file_name=f"CulvertCAD_{safe_tag}_{proj.titleblock.so_ban_ve}.dxf",
            mime="application/dxf",
            disabled=True,
            width="stretch",
        )
        exp2.download_button(
            label="🔒 Xuất bản vẽ PDF A3 — Đang bị chặn",
            data=b"",
            file_name=f"CulvertCAD_{safe_tag}_{proj.titleblock.so_ban_ve}_A3.pdf",
            mime="application/pdf",
            disabled=True,
            width="stretch",
        )
    else:
        dxf_bytes = export_dxf(proj, geom=geom)
        pdf_bytes = export_pdf(proj, geom=geom, color_mode=pdf_color_mode)

        exp1.download_button(
            label="⬇️ Xuất bản vẽ AutoCAD (.dxf)",
            data=dxf_bytes,
            file_name=f"CulvertCAD_{safe_tag}_{proj.titleblock.so_ban_ve}.dxf",
            mime="application/dxf",
            type="primary",
            width="stretch",
        )
        exp2.download_button(
            label=f"⬇️ Xuất bản vẽ PDF A3 ({'CTB Đen trắng' if pdf_color_mode == 'monochrome' else 'Màu CAD'})",
            data=pdf_bytes,
            file_name=f"CulvertCAD_{safe_tag}_{proj.titleblock.so_ban_ve}_A3.pdf",
            mime="application/pdf",
            type="primary",
            width="stretch",
        )

# Footer credit
st.markdown(
    '<div class="app-footer">'
    '<strong>CulvertCAD Pro</strong> — Phần mềm Vẽ Cống Hộp Hiện Trạng (AutoCAD DXF + PDF A3) '
    '&nbsp;|&nbsp; Phần mềm được viết bởi <strong>TranDuyPhuoc</strong>'
    '</div>',
    unsafe_allow_html=True,
)
