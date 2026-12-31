"""Data models for CulvertCAD Pro (9 input groups matching DAC TA KHUNG TEN.md + company logo & staff fields)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class _SafeModel(BaseModel):
    """Base Pydantic model ignoring unknown keys for forward/backward JSON compatibility."""

    model_config = ConfigDict(extra="ignore")

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> Any:
        """Khởi tạo an toàn từ dict: bỏ qua khóa lạ, điền mặc định cho khóa thiếu."""
        if not isinstance(data, dict):
            return cls()
        return cls.model_validate(data)


class CulvertInfo(_SafeModel):
    """Nhóm 1: Thông tin định danh cống."""

    ly_trinh: str = Field(default="Km0+100.00", description="Lý trình cống")
    ky_hieu: str = Field(default="CH-01", description="Ký hiệu cống")
    ten_cong: str = Field(
        default="Cống hộp BTCT hiện trạng", description="Tên loại cống"
    )
    goc_xien: float = Field(
        default=90.0, ge=30.0, le=150.0, description="Góc xiên tim cống so với tim đường (độ)"
    )
    ty_le: int = Field(default=100, description="Mẫu số tỷ lệ bản vẽ 1:S")
    che_do_chieu_dai: Literal["auto", "manual"] = Field(
        default="auto",
        description="auto = Tự động giao taluy, manual = Nhập đo thực tế",
    )
    dx_cong: float = Field(
        default=0.0,
        ge=-30.0,
        le=30.0,
        description="Độ dịch toàn bộ cống so với tim đường (m): âm = Trái/TL, dương = Phải/HL",
    )

    @field_validator("ty_le")
    @classmethod
    def validate_scale(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("Tỷ lệ bản vẽ phải > 0")
        return v


class RoadEmbankment(_SafeModel):
    """Nhóm 2: Nền đường & Mái taluy."""

    doi_xung: bool = Field(default=True, description="Nền đường đối xứng Trái = Phải")
    b_trai: float = Field(default=6.0, gt=0.5, description="Bề rộng nửa nền đường trái (m)")
    b_phai: float = Field(default=6.0, gt=0.5, description="Bề rộng nửa nền đường phải (m)")
    b_mat_trai: float = Field(default=3.5, ge=0.0, description="Bề rộng phần xe chạy trái (m)")
    b_mat_phai: float = Field(default=3.5, ge=0.0, description="Bề rộng phần xe chạy phải (m)")
    b_le_giaco_trai: float = Field(default=1.5, ge=0.0, description="Bề rộng lề gia cố / rãnh đan trái (m)")
    b_le_giaco_phai: float = Field(default=1.5, ge=0.0, description="Bề rộng lề gia cố / rãnh đan phải (m)")
    b_le_dat_trai: float = Field(default=1.0, ge=0.0, description="Bề rộng lề đất / vỉa hè trái (m)")
    b_le_dat_phai: float = Field(default=1.0, ge=0.0, description="Bề rộng lề đất / vỉa hè phải (m)")
    i_mat_trai_pct: float = Field(default=2.0, description="Độ dốc ngang mặt đường trái (%)")
    i_mat_phai_pct: float = Field(default=2.0, description="Độ dốc ngang mặt đường phải (%)")
    i_le_trai_pct: float = Field(default=2.0, description="Độ dốc ngang lề trái (%)")
    i_le_phai_pct: float = Field(default=2.0, description="Độ dốc ngang lề phải (%)")
    z_tim: float = Field(default=10.0, description="Cao độ tim đường (m)")
    z_vai_trai: float = Field(default=9.88, description="Cao độ vai đường trái (m)")
    z_vai_phai: float = Field(default=9.88, description="Cao độ vai đường phải (m)")
    m_taluy_trai: float = Field(default=1.5, gt=0.1, description="Hệ số mái taluy trái (1:m_T)")
    m_taluy_phai: float = Field(default=1.5, gt=0.1, description="Hệ số mái taluy phải (1:m_P)")

    def effective_right(self) -> tuple[float, float, float, float, float]:
        """Return (b_phai, b_mat_phai, b_le_giaco_phai, z_vai_phai, m_taluy_phai)."""
        if self.doi_xung:
            return (
                self.b_trai,
                self.b_mat_trai,
                self.b_le_giaco_trai,
                self.z_vai_trai,
                self.m_taluy_trai,
            )
        return (
            self.b_phai,
            self.b_mat_phai,
            self.b_le_giaco_phai,
            self.z_vai_phai,
            self.m_taluy_phai,
        )


class CulvertProfile(_SafeModel):
    """Nhóm 3: Tuyến dọc đáy cống (3 điểm khống chế)."""

    z_day_tl: float = Field(default=6.50, description="Cao độ đáy cống tại thượng lưu (m)")
    z_day_tim: float = Field(default=6.35, description="Cao độ đáy cống tại tim đường (m)")
    z_day_hl: float = Field(default=6.20, description="Cao độ đáy cống tại hạ lưu (m)")
    l_tl: float = Field(
        default=8.5, gt=0.5, description="Chiều dài thân cống phía thượng lưu khi nhập tay (m)"
    )
    l_hl: float = Field(
        default=8.5, gt=0.5, description="Chiều dài thân cống phía hạ lưu khi nhập tay (m)"
    )


class CulvertSection(_SafeModel):
    """Nhóm 4: Tiết diện thân cống hộp BTCT."""

    so_cua: int = Field(default=1, ge=1, le=6, description="Số cửa cống n")
    b0: float = Field(default=2.0, gt=0.3, description="Khẩu độ thông thủy 1 cửa B0 (m)")
    h0: float = Field(default=2.0, gt=0.3, description="Chiều cao lòng cống H0 (m)")
    t_nap: float = Field(default=0.25, gt=0.05, description="Chiều dày bản nắp t_t (m)")
    t_day: float = Field(default=0.25, gt=0.05, description="Chiều dày bản đáy t_b (m)")
    t_vach_ngoai: float = Field(default=0.25, gt=0.05, description="Chiều dày vách ngoài t_w (m)")
    t_vach_giua: float = Field(default=0.25, gt=0.05, description="Chiều dày vách giữa t_wm (m)")
    vat_nach: float = Field(default=0.20, ge=0.0, description="Vát nách mặc định c x c (m)")
    vat_doi_xung: bool = Field(default=True, description="Vát nách trên = vát nách dưới")
    vat_tren_ngang: float = Field(default=0.20, ge=0.0, description="Kích thước vát nách trên theo phương ngang (m)")
    vat_tren_dung: float = Field(default=0.20, ge=0.0, description="Kích thước vát nách trên theo phương đứng (m)")
    vat_duoi_ngang: float = Field(default=0.20, ge=0.0, description="Kích thước vát nách dưới theo phương ngang (m)")
    vat_duoi_dung: float = Field(default=0.20, ge=0.0, description="Kích thước vát nách dưới theo phương đứng (m)")
    t_dem_than: float = Field(default=0.15, ge=0.0, description="Lớp đệm móng thân cống (m)")

    @model_validator(mode="before")
    @classmethod
    def _sync_legacy_chamfer(cls, data: Any) -> Any:
        """Tương thích ngược JSON cũ chỉ có `vat_nach`: tự điền 4 kích thước vát trên/dưới."""
        if not isinstance(data, dict):
            return data
        out = dict(data)
        if "vat_nach" in out:
            c = float(out["vat_nach"])
            out.setdefault("vat_tren_ngang", c)
            out.setdefault("vat_tren_dung", c)
            out.setdefault("vat_duoi_ngang", c)
            out.setdefault("vat_duoi_dung", c)
        return out

    def effective_chamfers(self) -> tuple[float, float, float, float]:
        """Trả về (c_tren_ngang, c_tren_dung, c_duoi_ngang, c_duoi_dung) đã giới hạn an toàn theo B0, H0."""
        max_x = self.b0 * 0.45
        max_y = self.h0 * 0.45
        ctx = min(max(0.0, self.vat_tren_ngang), max_x)
        cty = min(max(0.0, self.vat_tren_dung), max_y)
        if self.vat_doi_xung:
            cdx, cdy = ctx, cty
        else:
            cdx = min(max(0.0, self.vat_duoi_ngang), max_x)
            cdy = min(max(0.0, self.vat_duoi_dung), max_y)
        return (ctx, cty, cdx, cdy)

    def chamfer_label(self) -> str:
        """Chuỗi mô tả kích thước vát cống gọn gàng để hiển thị trên bản vẽ & bảng thông số."""
        ctx, cty, cdx, cdy = self.effective_chamfers()
        if max(ctx, cty, cdx, cdy) < 1e-4:
            return "Không vát"
        if abs(ctx - cdx) < 1e-4 and abs(cty - cdy) < 1e-4:
            return f"{ctx:.2f}×{cty:.2f}m"
        return f"Trên {ctx:.2f}×{cty:.2f} / Dưới {cdx:.2f}×{cdy:.2f}m"

    @property
    def total_outer_width(self) -> float:
        """Tổng bề rộng phủ bì thân cống B_tong (m)."""
        return (
            self.so_cua * self.b0
            + 2.0 * self.t_vach_ngoai
            + max(0, self.so_cua - 1) * self.t_vach_giua
        )

    @property
    def total_outer_height(self) -> float:
        """Tổng chiều cao phủ bì thân cống H_tong (m)."""
        return self.t_day + self.h0 + self.t_nap


class GroundPoint(_SafeModel):
    """Một điểm khảo sát đường mặt đất tự nhiên (X, Z)."""

    x: float
    z: float


def default_ground_points() -> list[GroundPoint]:
    """Tạo chuỗi điểm mặt đất tự nhiên mẫu hợp lý theo Test 1."""
    return [
        GroundPoint(x=-20.0, z=6.95),
        GroundPoint(x=-15.0, z=6.72),
        GroundPoint(x=-10.0, z=6.55),
        GroundPoint(x=-5.0, z=6.42),
        GroundPoint(x=0.0, z=6.32),
        GroundPoint(x=5.0, z=6.24),
        GroundPoint(x=10.0, z=6.15),
        GroundPoint(x=15.0, z=6.02),
        GroundPoint(x=20.0, z=5.88),
    ]


class NaturalGround(_SafeModel):
    """Nhóm 5: Đường mặt đất tự nhiên (ĐTN)."""

    points: list[GroundPoint] = Field(default_factory=default_ground_points)

    def sorted_points(self) -> list[tuple[float, float]]:
        return sorted([(p.x, p.z) for p in self.points], key=lambda item: item[0])


class HeadwallSpec(_SafeModel):
    """Nhóm 6: Tường đầu (Headwall)."""

    enabled: bool = Field(default=True, description="Bật/tắt tường đầu")
    vi_tri: Literal["both", "tl", "hl"] = Field(
        default="both", description="Vị trí tường đầu: both / tl / hl"
    )
    t_td: float = Field(default=0.35, gt=0.1, description="Bề dày tường đầu (m)")
    h_go: float = Field(default=0.35, ge=0.0, description="Chiều cao gờ đỉnh trên bản nắp (m)")
    d_mong: float = Field(default=0.80, ge=0.1, description="Chiều sâu móng dưới mặt đáy cống (m)")
    e_vai: float = Field(default=0.50, ge=0.0, description="Mở rộng vai mỗi bên (m)")

    @property
    def has_tl(self) -> bool:
        return self.enabled and self.vi_tri in ("both", "tl")

    @property
    def has_hl(self) -> bool:
        return self.enabled and self.vi_tri in ("both", "hl")


class WingwallSpec(_SafeModel):
    """Nhóm 7: Tường cánh (Wingwall)."""

    enabled: bool = Field(default=True, description="Bật/tắt tường cánh")
    vi_tri: Literal["both", "tl", "hl"] = Field(
        default="both", description="Vị trí tường cánh: both / tl / hl"
    )
    doi_xung: bool = Field(default=True, description="Đối xứng TL = HL")
    l_tc_tl: float = Field(default=3.0, gt=0.3, description="Chiều dài chiếu dọc tường cánh TL (m)")
    l_tc_hl: float = Field(default=3.0, gt=0.3, description="Chiều dài chiếu dọc tường cánh HL (m)")
    h_tc_ngoai: float = Field(default=0.85, gt=0.2, description="Chiều cao đầu ngoài tường cánh (m)")
    goc_loe: float = Field(default=30.0, ge=0.0, le=60.0, description="Góc mở loe tường cánh (độ)")
    t_tc: float = Field(default=0.30, gt=0.1, description="Bề dày tường cánh (m)")
    d_mong: float = Field(default=0.80, ge=0.1, description="Chiều sâu móng tường cánh (m)")

    @property
    def has_tl(self) -> bool:
        return self.enabled and self.vi_tri in ("both", "tl")

    @property
    def has_hl(self) -> bool:
        return self.enabled and self.vi_tri in ("both", "hl")

    @property
    def eff_l_hl(self) -> float:
        return self.l_tc_tl if self.doi_xung else self.l_tc_hl


class ApronSpec(_SafeModel):
    """Nhóm 8: Sân cống, Chân khay & Gia cố."""

    enabled: bool = Field(default=True, description="Bật/tắt sân cống & gia cố")
    l_sc_tl: float = Field(default=2.5, ge=0.0, description="Chiều dài sân cống thượng lưu (m)")
    l_sc_hl: float = Field(default=3.0, ge=0.0, description="Chiều dài sân cống hạ lưu (m)")
    t_sc: float = Field(default=0.25, gt=0.05, description="Chiều dày bê tông sân cống (m)")
    t_dem: float = Field(default=0.15, ge=0.0, description="Chiều dày lớp đệm sân cống (m)")
    i_sc_pct: float = Field(default=1.5, ge=0.0, le=15.0, description="Độ dốc sân cống (%)")
    b_ck: float = Field(default=0.40, ge=0.0, description="Bề rộng chân khay cuối sân (m)")
    h_ck: float = Field(default=0.80, ge=0.0, description="Chiều sâu chân khay từ mặt sân (m)")
    l_gc_tl: float = Field(default=1.5, ge=0.0, description="Chiều dài gia cố đá hộc TL (m)")
    l_gc_hl: float = Field(default=1.5, ge=0.0, description="Chiều dài gia cố đá hộc HL (m)")
    t_gc: float = Field(default=0.30, ge=0.0, description="Chiều dày đá hộc gia cố (m)")


# Backward-compatible mapping between legacy Vietnamese keys & new English keys
_LEGACY_TO_CANONICAL: dict[str, str] = {
    "tu_van_vn": "company_name",
    "ten_lanh_dao": "director_name",
    "quan_ly_ky_thuat": "tech_manager_name",
    "chu_nhiem_du_an": "project_lead_name",
    "phong_kstk": "kstk_dept_name",
    "chu_tri_ten": "drainage_lead_name",
    "kiem_tra": "checker_name",
    "thiet_ke": "designer_name",
}


class TitleBlockInfo(_SafeModel):
    """Nhóm 9: Thông số Khung tên chuẩn A3 (ánh xạ 1-1 vào KHUNG TÊN MẪU.dxf).

    Hỗ trợ đồng bộ các trường đơn vị, logo công ty (PNG/JPG/SVG) và 7 nhân sự ký duyệt,
    tương thích ngược hoàn toàn với file JSON cấu hình cũ.
    """

    # Chủ đầu tư (Cột 1)
    chu_dau_tu_1: str = "UBND THÀNH PHỐ ĐÀ NẴNG"
    chu_dau_tu_2: str = (
        "BAN QUẢN LÝ CÁC DỰ ÁN ĐẦU TƯ CƠ SỞ HẠ TẦNG ƯU TIÊN THÀNH PHỐ ĐÀ NẴNG"
    )

    # Đơn vị & nhận diện (Cột 2)
    company_name: str = "CÔNG TY CP TƯ VẤN ĐTXD & PT CÔNG NGHỆ"
    company_logo_path: str = ""      # Đường dẫn tương đối tới assets/logos/...
    company_logo_b64: str = ""       # Base64 PNG để JSON tự chứa & di động
    company_logo_filename: str = ""  # Tên tệp logo hiển thị
    tu_van_en: str = (
        "TECHNOLOGY DEVELOPMENT & INVESTMENT CONSULTANT JOINT STOCK COMPANY"
    )
    tu_van_diachi: str = (
        "69 - Ly Thuong Kiet Street, Danang, Vietnam\n"
        "Tel: (+84) 236 3889 732 - 6253 103\n"
        "Fax: (+84) 236 3889 732\n"
        "Email address: contact@tdic.vn; khp533@gmail.com"
    )

    # Nhân sự ký duyệt (Cột 3–9)
    chuc_danh_lanh_dao: str = "GIÁM ĐỐC"
    director_name: str = "THS. TRẦN HOÀI NAM"
    tech_manager_name: str = "NGUYỄN DŨNG"
    project_lead_name: str = "TRẦN HOÀI NAM"
    kstk_dept_name: str = "NGUYỄN KIM SA"
    chu_tri_chuc_danh: str = "CHỦ TRÌ TK THOÁT NƯỚC"
    drainage_lead_name: str = "NGUYỄN Đ. TRỌNG"
    checker_name: str = "NGUYỄN KIM SA"
    designer_name: str = "TRẦN DUY PHƯỚC"

    # Dự án & Phát hành (Cột 10–11)
    giai_doan_tk: str = "BÁO CÁO NGHIÊN CỨU KHẢ THI ĐẦU TƯ XÂY DỰNG"
    ten_du_an_1: str = "DỰ ÁN: TUYẾN ĐƯỜNG KẾT NỐI VỊ TRÍ SỐ 4 ĐẾN VỊ TRÍ SỐ 6"
    ten_du_an_2: str = "KHU THƯƠNG MẠI TỰ DO THÀNH PHỐ ĐÀ NẴNG"
    dia_diem: str = "ĐỊA ĐIỂM: XÃ BÀ NÀ VÀ PHƯỜNG LIÊN CHIỂU, THÀNH PHỐ ĐÀ NẴNG"
    ten_ban_ve: str = "CỐNG HỘP HIỆN TRẠNG {ly_trinh} ({n}x{B0}x{H0}m)"
    ty_le_text: str = "1:100"
    auto_ty_le: bool = True
    thang_nam: str = "12/2026"
    so_ban_ve: str = "TN-01"
    lan_xuat_ban: str = "01"
    ghi_chu_le_trai: str = "CulvertCAD Pro - Hồ sơ khảo sát cống hiện trạng"

    @model_validator(mode="before")
    @classmethod
    def _normalize_legacy_keys(cls, data: Any) -> Any:
        """Tự động ánh xạ khóa JSON cũ (tu_van_vn, ten_lanh_dao, ...) và khóa company_logo."""
        if not isinstance(data, dict):
            return data
        out = dict(data)
        for old_k, new_k in _LEGACY_TO_CANONICAL.items():
            if new_k not in out and old_k in out and out[old_k] is not None:
                out[new_k] = out[old_k]
        # Support optional nested or string `company_logo` key
        if "company_logo" in out:
            logo_val = out["company_logo"]
            if isinstance(logo_val, dict):
                out.setdefault("company_logo_path", str(logo_val.get("path", "")))
                out.setdefault("company_logo_b64", str(logo_val.get("b64", "")))
                out.setdefault("company_logo_filename", str(logo_val.get("filename", "")))
            elif isinstance(logo_val, str) and logo_val.strip():
                if not out.get("company_logo_path"):
                    out["company_logo_path"] = logo_val.strip()
        return out

    @property
    def has_custom_logo(self) -> bool:
        return bool(self.company_logo_b64.strip() or self.company_logo_path.strip())

    def clear_logo(self) -> None:
        self.company_logo_path = ""
        self.company_logo_b64 = ""
        self.company_logo_filename = ""

    # Legacy Vietnamese attribute aliases kept in 100% sync with canonical fields
    @property
    def tu_van_vn(self) -> str:
        return self.company_name

    @tu_van_vn.setter
    def tu_van_vn(self, value: str) -> None:
        self.company_name = value

    @property
    def ten_lanh_dao(self) -> str:
        return self.director_name

    @ten_lanh_dao.setter
    def ten_lanh_dao(self, value: str) -> None:
        self.director_name = value

    @property
    def quan_ly_ky_thuat(self) -> str:
        return self.tech_manager_name

    @quan_ly_ky_thuat.setter
    def quan_ly_ky_thuat(self, value: str) -> None:
        self.tech_manager_name = value

    @property
    def chu_nhiem_du_an(self) -> str:
        return self.project_lead_name

    @chu_nhiem_du_an.setter
    def chu_nhiem_du_an(self, value: str) -> None:
        self.project_lead_name = value

    @property
    def phong_kstk(self) -> str:
        return self.kstk_dept_name

    @phong_kstk.setter
    def phong_kstk(self, value: str) -> None:
        self.kstk_dept_name = value

    @property
    def chu_tri_ten(self) -> str:
        return self.drainage_lead_name

    @chu_tri_ten.setter
    def chu_tri_ten(self, value: str) -> None:
        self.drainage_lead_name = value

    @property
    def kiem_tra(self) -> str:
        return self.checker_name

    @kiem_tra.setter
    def kiem_tra(self, value: str) -> None:
        self.checker_name = value

    @property
    def thiet_ke(self) -> str:
        return self.designer_name

    @thiet_ke.setter
    def thiet_ke(self, value: str) -> None:
        self.designer_name = value

    def resolve_drawing_name(self, info: CulvertInfo, section: CulvertSection) -> str:
        """Tự động thay thế placeholder {ly_trinh}, {ky_hieu}, {n}, {B0}, {H0}."""
        try:
            return self.ten_ban_ve.format(
                ly_trinh=info.ly_trinh,
                ky_hieu=info.ky_hieu,
                n=section.so_cua,
                B0=f"{section.b0:g}",
                H0=f"{section.h0:g}",
            )
        except (KeyError, ValueError, IndexError):
            return self.ten_ban_ve

    def resolve_scale_text(self, info: CulvertInfo) -> str:
        if self.auto_ty_le:
            return f"1:{info.ty_le}"
        return self.ty_le_text


class CulvertProject(_SafeModel):
    """Mô hình tổng hợp toàn bộ 9 nhóm thông số của một cống."""

    info: CulvertInfo = Field(default_factory=CulvertInfo)
    road: RoadEmbankment = Field(default_factory=RoadEmbankment)
    profile: CulvertProfile = Field(default_factory=CulvertProfile)
    section: CulvertSection = Field(default_factory=CulvertSection)
    ground: NaturalGround = Field(default_factory=NaturalGround)
    headwall: HeadwallSpec = Field(default_factory=HeadwallSpec)
    wingwall: WingwallSpec = Field(default_factory=WingwallSpec)
    apron: ApronSpec = Field(default_factory=ApronSpec)
    titleblock: TitleBlockInfo = Field(default_factory=TitleBlockInfo)

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.model_dump(), ensure_ascii=False, indent=indent)

    @classmethod
    def from_json(cls, data: str | bytes) -> "CulvertProject":
        raw = data.decode("utf-8") if isinstance(data, bytes) else data
        parsed = json.loads(raw)
        return cls.from_dict(parsed)

    def save_json(self, path: str | Path) -> None:
        Path(path).write_text(self.to_json(), encoding="utf-8")

    @classmethod
    def load_json(cls, path: str | Path) -> "CulvertProject":
        return cls.from_json(Path(path).read_text(encoding="utf-8"))

    def titleblock_to_json(self, indent: int = 2) -> str:
        return json.dumps(self.titleblock.model_dump(), ensure_ascii=False, indent=indent)

    def apply_titleblock_json(self, data: str | bytes) -> None:
        raw = data.decode("utf-8") if isinstance(data, bytes) else data
        parsed = json.loads(raw)
        self.titleblock = TitleBlockInfo.from_dict(parsed)
