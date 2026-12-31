"""Excel batch import/export module for CulvertCAD Pro (Section 7.4 & Test 4)."""

from __future__ import annotations

import copy
import io
import re
from pathlib import Path

import pandas as pd

from core.models import CulvertProject, GroundPoint, NaturalGround

EXCEL_COLUMNS = [
    "ly_trinh",
    "ky_hieu",
    "goc_xien",
    "ty_le",
    "b_trai",
    "b_phai",
    "z_tim",
    "z_vai_trai",
    "z_vai_phai",
    "m_taluy_trai",
    "m_taluy_phai",
    "so_cua",
    "b0",
    "h0",
    "t_nap",
    "t_day",
    "t_vach_ngoai",
    "z_day_tl",
    "z_day_tim",
    "z_day_hl",
    "che_do_chieu_dai",
    "l_tl",
    "l_hl",
    "co_tuong_dau",
    "co_tuong_canh",
    "goc_loe",
    "co_san_cong",
    "l_sc_tl",
    "l_sc_hl",
    "so_ban_ve",
]


def create_sample_excel_bytes(n_culverts: int = 5) -> bytes:
    """Tạo file Excel mẫu gồm n_culverts cống để nhập hàng loạt."""
    rows = []
    for idx in range(1, n_culverts + 1):
        km = idx * 200
        z_base = 10.0 + (idx - 1) * 0.45
        b0 = 2.0 if idx % 2 == 1 else 1.5
        h0 = 2.0 if idx % 2 == 1 else 1.5
        so_cua = 1 if idx != 3 else 2
        rows.append(
            {
                "ly_trinh": f"Km0+{km:03d}.00",
                "ky_hieu": f"CH-{idx:02d}",
                "goc_xien": 90.0 if idx != 4 else 80.0,
                "ty_le": 100,
                "b_trai": 6.0,
                "b_phai": 6.0,
                "z_tim": round(z_base, 2),
                "z_vai_trai": round(z_base - 0.12, 2),
                "z_vai_phai": round(z_base - 0.12, 2),
                "m_taluy_trai": 1.5,
                "m_taluy_phai": 1.5,
                "so_cua": so_cua,
                "b0": b0,
                "h0": h0,
                "t_nap": 0.25,
                "t_day": 0.25,
                "t_vach_ngoai": 0.25,
                "z_day_tl": round(z_base - 3.50, 2),
                "z_day_tim": round(z_base - 3.65, 2),
                "z_day_hl": round(z_base - 3.80, 2),
                "che_do_chieu_dai": "auto",
                "l_tl": 8.5,
                "l_hl": 8.5,
                "co_tuong_dau": True,
                "co_tuong_canh": True,
                "goc_loe": 30.0,
                "co_san_cong": True,
                "l_sc_tl": 3.5,
                "l_sc_hl": 4.0,
                "so_ban_ve": f"TN-{idx:02d}",
            }
        )
    df = pd.DataFrame(rows, columns=EXCEL_COLUMNS)
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="DanhSachCong")
    return buf.getvalue()


def _increment_drawing_no(base_no: str, index_1based: int) -> str:
    """Tăng dần số bản vẽ (VD TN-01 -> TN-01, TN-02, ...)."""
    m = re.match(r"^(.*?)(\d+)$", base_no.strip())
    if m:
        prefix, num_str = m.group(1), m.group(2)
        start_num = int(num_str)
        width = len(num_str)
        return f"{prefix}{start_num + index_1based - 1:0{width}d}"
    return f"{base_no}-{index_1based:02d}"


def _as_bool(val, default: bool = True) -> bool:
    if pd.isna(val):
        return default
    if isinstance(val, bool):
        return val
    s = str(val).strip().lower()
    return s in ("1", "true", "yes", "co", "có", "x")


def load_projects_from_excel(
    source: str | Path | bytes | io.BytesIO,
    base_project: CulvertProject | None = None,
) -> list[CulvertProject]:
    """Đọc danh sách nhiều cống từ Excel, kế thừa khung tên chuẩn từ base_project."""
    if isinstance(source, bytes):
        source = io.BytesIO(source)
    df = pd.read_excel(source)
    base = base_project if base_project is not None else CulvertProject()
    projects: list[CulvertProject] = []

    for idx, row in df.iterrows():
        p = copy.deepcopy(base)
        row_num = int(idx) + 1

        def get_val(col, fallback):
            if col in df.columns and not pd.isna(row[col]):
                return row[col]
            return fallback

        p.info.ly_trinh = str(get_val("ly_trinh", f"Km0+{row_num * 100:03d}.00"))
        p.info.ky_hieu = str(get_val("ky_hieu", f"CH-{row_num:02d}"))
        p.info.goc_xien = float(get_val("goc_xien", p.info.goc_xien))
        p.info.ty_le = int(get_val("ty_le", p.info.ty_le))
        mode = str(get_val("che_do_chieu_dai", p.info.che_do_chieu_dai)).strip().lower()
        p.info.che_do_chieu_dai = "manual" if mode == "manual" else "auto"

        p.road.b_trai = float(get_val("b_trai", p.road.b_trai))
        p.road.b_phai = float(get_val("b_phai", p.road.b_trai))
        p.road.z_tim = float(get_val("z_tim", p.road.z_tim))
        p.road.z_vai_trai = float(get_val("z_vai_trai", p.road.z_tim - 0.12))
        p.road.z_vai_phai = float(get_val("z_vai_phai", p.road.z_vai_trai))
        p.road.m_taluy_trai = float(get_val("m_taluy_trai", p.road.m_taluy_trai))
        p.road.m_taluy_phai = float(get_val("m_taluy_phai", p.road.m_taluy_trai))
        p.road.doi_xung = (
            abs(p.road.b_trai - p.road.b_phai) < 1e-6
            and abs(p.road.z_vai_trai - p.road.z_vai_phai) < 1e-6
            and abs(p.road.m_taluy_trai - p.road.m_taluy_phai) < 1e-6
        )

        p.section.so_cua = int(get_val("so_cua", p.section.so_cua))
        p.section.b0 = float(get_val("b0", p.section.b0))
        p.section.h0 = float(get_val("h0", p.section.h0))
        p.section.t_nap = float(get_val("t_nap", p.section.t_nap))
        p.section.t_day = float(get_val("t_day", p.section.t_day))
        p.section.t_vach_ngoai = float(get_val("t_vach_ngoai", p.section.t_vach_ngoai))

        p.profile.z_day_tl = float(get_val("z_day_tl", p.profile.z_day_tl))
        p.profile.z_day_tim = float(get_val("z_day_tim", p.profile.z_day_tim))
        p.profile.z_day_hl = float(get_val("z_day_hl", p.profile.z_day_hl))
        p.profile.l_tl = float(get_val("l_tl", p.profile.l_tl))
        p.profile.l_hl = float(get_val("l_hl", p.profile.l_hl))

        p.headwall.enabled = _as_bool(get_val("co_tuong_dau", p.headwall.enabled), True)
        p.wingwall.enabled = _as_bool(get_val("co_tuong_canh", p.wingwall.enabled), True)
        p.wingwall.goc_loe = float(get_val("goc_loe", p.wingwall.goc_loe))
        p.apron.enabled = _as_bool(get_val("co_san_cong", p.apron.enabled), True)
        p.apron.l_sc_tl = float(get_val("l_sc_tl", p.apron.l_sc_tl))
        p.apron.l_sc_hl = float(get_val("l_sc_hl", p.apron.l_sc_hl))

        # Auto-generate consistent natural ground profile following invert
        z_tl, z_tm, z_hl = p.profile.z_day_tl, p.profile.z_day_tim, p.profile.z_day_hl
        p.ground = NaturalGround(
            points=[
                GroundPoint(x=-20.0, z=round(z_tl + 0.45, 2)),
                GroundPoint(x=-12.0, z=round(z_tl + 0.15, 2)),
                GroundPoint(x=0.0, z=round(z_tm - 0.03, 2)),
                GroundPoint(x=12.0, z=round(z_hl - 0.10, 2)),
                GroundPoint(x=20.0, z=round(z_hl - 0.35, 2)),
            ]
        )

        # Update drawing number
        if "so_ban_ve" in df.columns and not pd.isna(row["so_ban_ve"]):
            p.titleblock.so_ban_ve = str(row["so_ban_ve"]).strip()
        else:
            p.titleblock.so_ban_ve = _increment_drawing_no(base.titleblock.so_ban_ve, row_num)

        projects.append(p)

    return projects
