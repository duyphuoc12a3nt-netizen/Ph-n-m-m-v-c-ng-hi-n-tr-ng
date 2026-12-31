"""Engineering validation rules for CulvertCAD Pro (Section 8 of DAC TA KHUNG TEN.md)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from core.geometry import CulvertGeometry
from core.models import CulvertProject


@dataclass
class ValidationMessage:
    level: Literal["error", "warning", "info"]
    code: str
    message: str


def validate_project(
    project: CulvertProject, geom: CulvertGeometry
) -> list[ValidationMessage]:
    """Kiểm tra hợp lệ hình học & kỹ thuật theo mục 8 của đặc tả."""
    msgs: list[ValidationMessage] = []
    prof = project.profile
    sec = project.section
    road = project.road

    # 1. Đỉnh nắp cống tại tim so với cao độ tim đường
    # Kiểm tra cả 2 quy ước: z_day_tim + H0 + t_nap (đáy lòng) và + t_day
    z_top_tim = geom.z_top_tim
    h_dap = geom.h_dap_tim
    if z_top_tim >= road.z_tim:
        msgs.append(
            ValidationMessage(
                level="error",
                code="TOP_ABOVE_ROAD",
                message=(
                    f"LỖI HÌNH HỌC: Đỉnh bản nắp cống tại tim (Z = {z_top_tim:.2f} m) "
                    f"cao hơn hoặc bằng cao độ tim đường (Z_tim = {road.z_tim:.2f} m)!"
                ),
            )
        )
    elif h_dap < 0.50:
        msgs.append(
            ValidationMessage(
                level="warning",
                code="SHALLOW_COVER",
                message=(
                    f"Cảnh báo cống nông: Chiều dày đất đắp trên nắp cống tại tim "
                    f"h_đắp = {h_dap:.2f} m < 0.50 m. Cần kiểm tra cấu tạo bản nắp chịu tải trực tiếp."
                ),
            )
        )

    # Kiểm tra đỉnh nắp tại TL/HL so với vai đường (nếu cống quá cao so với vai)
    _, _, _, z_vai_phai, _ = road.effective_right()
    if geom.z_top_tl > road.z_vai_trai:
        msgs.append(
            ValidationMessage(
                level="warning",
                code="TL_ABOVE_SHOULDER",
                message=(
                    f"Đỉnh nắp cống thượng lưu ({geom.z_top_tl:.2f} m) cao hơn vai đường trái "
                    f"({road.z_vai_trai:.2f} m)."
                ),
            )
        )
    if geom.z_top_hl > z_vai_phai:
        msgs.append(
            ValidationMessage(
                level="warning",
                code="HL_ABOVE_SHOULDER",
                message=(
                    f"Đỉnh nắp cống hạ lưu ({geom.z_top_hl:.2f} m) cao hơn vai đường phải "
                    f"({z_vai_phai:.2f} m)."
                ),
            )
        )

    # 3. Kiểm tra độ dốc đáy cống
    if prof.z_day_tl < prof.z_day_hl:
        msgs.append(
            ValidationMessage(
                level="error",
                code="REVERSE_SLOPE",
                message=(
                    f"ĐỘ DỐC NGƯỢC: Cao độ đáy thượng lưu ({prof.z_day_tl:.2f} m) thấp hơn "
                    f"hạ lưu ({prof.z_day_hl:.2f} m), i_tb = {geom.i_avg_pct:.2f}%."
                ),
            )
        )
    else:
        if geom.i_avg_pct < 0.5:
            msgs.append(
                ValidationMessage(
                    level="warning",
                    code="FLAT_SLOPE",
                    message=(
                        f"Độ dốc trung bình đáy cống nhỏ (i_tb = {geom.i_avg_pct:.2f}% < 0.5%): "
                        "cống dễ bị bồi lắng bùn cát."
                    ),
                )
            )
        elif geom.i_avg_pct > 10.0:
            msgs.append(
                ValidationMessage(
                    level="warning",
                    code="STEEP_SLOPE",
                    message=(
                        f"Độ dốc trung bình đáy cống lớn (i_tb = {geom.i_avg_pct:.2f}% > 10.0%): "
                        "nguy cơ xói lở hạ lưu, cần kiểm tra gia cố tiêu năng."
                    ),
                )
            )

    # 4. Cống bị lún võng tại tim đường
    if prof.z_day_tim < min(prof.z_day_tl, prof.z_day_hl):
        sag = min(prof.z_day_tl, prof.z_day_hl) - prof.z_day_tim
        msgs.append(
            ValidationMessage(
                level="warning",
                code="CENTER_SAG",
                message=(
                    f"Hiện trạng cống bị lún võng tại tim đường (lún {sag * 100:.1f} cm "
                    f"so với đầu thấp nhất; i1 = {geom.i1_pct:.2f}%, i2 = {geom.i2_pct:.2f}%)."
                ),
            )
        )
    elif prof.z_day_tim > max(prof.z_day_tl, prof.z_day_hl):
        msgs.append(
            ValidationMessage(
                level="warning",
                code="CENTER_HOG",
                message=(
                    "Cao độ đáy cống tại tim đường cao hơn cả hai đầu TL và HL "
                    "(kiểm tra lại số liệu khảo sát cao độ đáy)."
                ),
            )
        )

    # 5. Kiểm tra tỷ lệ bản vẽ so với khổ giấy A3
    if not geom.layout.fits_a3:
        msgs.append(
            ValidationMessage(
                level="warning",
                code="SCALE_OVERFLOW",
                message=geom.layout.overflow_message,
            )
        )

    # Extra check: Natural ground points count
    if len(project.ground.points) < 2:
        msgs.append(
            ValidationMessage(
                level="warning",
                code="FEW_GROUND_POINTS",
                message="Đường mặt đất tự nhiên có ít hơn 2 điểm, đang dùng đường nối mặc định.",
            )
        )

    # Extra check: chamfer size
    if (
        max(sec.vat_tren_ngang, sec.vat_duoi_ngang) > sec.b0 * 0.45
        or max(sec.vat_tren_dung, sec.vat_duoi_dung) > sec.h0 * 0.45
    ):
        msgs.append(
            ValidationMessage(
                level="info",
                code="CHAMFER_CLAMPED",
                message="Kích thước vát nách vượt quá 45% khẩu độ/chiều cao lòng cống, đã tự động giới hạn khi vẽ.",
            )
        )

    # Extra info when culvert is shifted off road centerline
    if abs(geom.dx_cong) >= 0.05:
        side_txt = "sang Trái (Thượng lưu)" if geom.dx_cong < 0 else "sang Phải (Hạ lưu)"
        msgs.append(
            ValidationMessage(
                level="info",
                code="CULVERT_SHIFTED",
                message=f"Toàn bộ cống đang dịch {side_txt} {abs(geom.dx_cong):.2f} m so với tim đường (X = 0).",
            )
        )

    return msgs
