"""Automatic Road Cross-Section DXF/DWG Importer for CulvertCAD Pro.

Reads Vietnamese standard road cross-section CAD drawings (based on
`core/cross_section_profile.json` extracted from `trac ngang chuan.dxf`) and
extracts:
- Road geometry: B_nen, B_trai, B_phai, B_mat, B_le_giaco, B_le_ngoai
- Cross-slopes & embankment/cut slopes: i_mat (%), i_le (%), 1:m_T, 1:m_P
- Elevations: Z_tim, Z_vai_trai, Z_vai_phai (correctly shifted by Y_MSS + MSS)
- Natural ground polyline (ĐTN X-Z): deduplicated & sorted by X relative to X=0
- Optional station (Km...) and overlay verification figure
"""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import ezdxf
import matplotlib
import matplotlib.pyplot as plt

from core.models import CulvertProject, GroundPoint

matplotlib.use("Agg")

PROFILE_PATH: Path = Path(__file__).resolve().parent / "cross_section_profile.json"
Point2D = tuple[float, float]


class DwgConversionUnavailableError(RuntimeError):
    """Raised when a binary .dwg file is uploaded on a host without a DWG converter."""


@lru_cache(maxsize=1)
def load_cross_section_profile() -> dict[str, Any]:
    """Đọc cấu hình chuẩn nhận diện trắc ngang từ `core/cross_section_profile.json`."""
    return json.loads(PROFILE_PATH.read_text(encoding="utf-8"))


def _find_dwg_converter() -> tuple[str, Path] | None:
    """Tìm công cụ chuyển đổi DWG -> DXF khả dụng trên máy (AutoCAD accoreconsole / ODA / dwg2dxf)."""
    # 1. AutoCAD Core Console (Windows)
    autodesk_root = Path("C:/Program Files/Autodesk")
    if autodesk_root.is_dir():
        for ver_dir in sorted(autodesk_root.glob("AutoCAD*"), reverse=True):
            cand = ver_dir / "accoreconsole.exe"
            if cand.is_file():
                return ("accoreconsole", cand)

    # 2. ODA File Converter (Windows / Linux)
    for oda_cand in [
        Path("C:/Program Files/ODA"),
        Path("C:/Program Files (x86)/ODA"),
        Path("/usr/bin/ODAFileConverter"),
    ]:
        if oda_cand.is_file():
            return ("oda", oda_cand)
        if oda_cand.is_dir():
            for exe in oda_cand.rglob("ODAFileConverter.exe"):
                return ("oda", exe)

    # 3. LibreDWG `dwg2dxf` in PATH
    dwg2dxf = shutil.which("dwg2dxf")
    if dwg2dxf:
        return ("dwg2dxf", Path(dwg2dxf))

    return None


def convert_dwg_bytes_to_dxf_bytes(dwg_bytes: bytes) -> bytes:
    """Chuyển dữ liệu file `.dwg` sang `.dxf` tạm nếu máy có converter, ngược lại báo hướng dẫn thân thiện."""
    conv = _find_dwg_converter()
    if conv is None:
        raise DwgConversionUnavailableError(
            "Môi trường máy chủ hiện tại (Web/Linux Cloud hoặc máy chưa cài AutoCAD/ODA) "
            "không hỗ trợ giải mã trực tiếp tệp `.dwg` nhị phân. "
            "Vui lòng mở tệp trong AutoCAD → chọn **Save As** → định dạng **AutoCAD 2010/2018 DXF (.dxf)** "
            "rồi tải tệp `.dxf` lên phần mềm."
        )

    kind, exe_path = conv
    with tempfile.TemporaryDirectory(prefix="culvert_dwg_") as tmp_dir:
        tmp = Path(tmp_dir)
        in_dwg = tmp / "input_xs.dwg"
        out_dxf = tmp / "output_xs.dxf"
        in_dwg.write_bytes(dwg_bytes)

        if kind == "accoreconsole":
            scr_path = tmp / "conv.scr"
            scr = f"FILEDIA 0\n_DXFOUT\n{out_dxf}\nV\n2010\n16\n_QUIT\n"
            scr_path.write_text(scr, encoding="ascii", errors="ignore")
            subprocess.run(
                [str(exe_path), "/i", str(in_dwg), "/s", str(scr_path), "/l", "en-US"],
                capture_output=True,
                timeout=45,
                check=False,
            )
        elif kind == "oda":
            out_dir = tmp / "out"
            out_dir.mkdir(exist_ok=True)
            subprocess.run(
                [str(exe_path), str(tmp), str(out_dir), "ACAD2010", "DXF", "0", "1", "*.dwg"],
                capture_output=True,
                timeout=45,
                check=False,
            )
            cand_out = out_dir / "input_xs.dxf"
            if cand_out.is_file():
                out_dxf = cand_out
        elif kind == "dwg2dxf":
            subprocess.run(
                [str(exe_path), "-o", str(out_dxf), str(in_dwg)],
                capture_output=True,
                timeout=45,
                check=False,
            )

        if not out_dxf.is_file() or out_dxf.stat().st_size == 0:
            raise DwgConversionUnavailableError(
                "Không thể chuyển đổi tự động tệp `.dwg` sang `.dxf`. "
                "Vui lòng lưu lại dưới dạng **AutoCAD DXF (.dxf)** trong AutoCAD rồi tải lại."
            )
        return out_dxf.read_bytes()


def _load_dxf_document(
    source: str | Path | bytes,
    filename: str = "",
) -> ezdxf.document.Drawing:
    """Đọc DXF/DWG thành đối tượng ezdxf.Drawing."""
    if isinstance(source, (str, Path)):
        p = Path(source)
        ext = p.suffix.lower()
        if ext == ".dwg":
            dxf_bytes = convert_dwg_bytes_to_dxf_bytes(p.read_bytes())
            return _load_dxf_document(dxf_bytes, filename=p.with_suffix(".dxf").name)
        return ezdxf.readfile(str(p))

    # bytes input
    ext = Path(filename).suffix.lower() if filename else ""
    if ext == ".dwg" or source[:6].startswith(b"AC10"):
        # Distinguish binary DWG ("AC10xx" followed by null bytes) from ASCII DXF
        if ext == ".dwg" or (len(source) > 12 and b"\x00" in source[:32]):
            source = convert_dwg_bytes_to_dxf_bytes(source)

    with tempfile.NamedTemporaryFile(suffix=".dxf", delete=False) as tf:
        tf.write(source)
        tmp_path = Path(tf.name)
    try:
        return ezdxf.readfile(str(tmp_path))
    finally:
        tmp_path.unlink(missing_ok=True)


def list_dxf_layers(source: str | Path | bytes, filename: str = "") -> list[str]:
    """Liệt kê tất cả các Layer đang có thực thể trong ModelSpace của file trắc ngang."""
    doc = _load_dxf_document(source, filename=filename)
    used: set[str] = set()
    for ent in doc.modelspace():
        if ent.dxf.hasattr("layer"):
            used.add(str(ent.dxf.layer))
    return sorted(used)


def _match_layer(
    available_layers: list[str],
    role_cfg: dict[str, Any],
    override: str | None = None,
) -> str | None:
    """Tìm tên Layer khớp theo ưu tiên: override thủ công -> primary -> aliases."""
    if override and override != "(Tự động)" and override in available_layers:
        return override
    norm_map = {lyr.strip().casefold(): lyr for lyr in available_layers}
    for cand in role_cfg.get("primary", []):
        hit = norm_map.get(cand.strip().casefold())
        if hit:
            return hit
    for cand in role_cfg.get("aliases", []):
        key = cand.strip().casefold()
        if key in norm_map:
            return norm_map[key]
        # Substring fallback for aliases >= 4 chars
        if len(key) >= 4:
            for norm_k, orig_name in norm_map.items():
                if key in norm_k:
                    return orig_name
    return None


def _extract_polylines_on_layer(msp, layer_name: str | None) -> list[list[Point2D]]:
    """Trích xuất toàn bộ danh sách điểm từ LWPOLYLINE, POLYLINE, LINE trên một Layer."""
    if not layer_name:
        return []
    polys: list[list[Point2D]] = []
    for ent in msp:
        if not ent.dxf.hasattr("layer") or ent.dxf.layer != layer_name:
            continue
        t = ent.dxftype()
        if t == "LWPOLYLINE":
            pts = [(float(p[0]), float(p[1])) for p in ent.get_points("xy")]
            if len(pts) >= 2:
                polys.append(pts)
        elif t == "POLYLINE":
            pts = [(float(v.dxf.location.x), float(v.dxf.location.y)) for v in ent.vertices]
            if len(pts) >= 2:
                polys.append(pts)
        elif t == "LINE":
            p1 = (float(ent.dxf.start.x), float(ent.dxf.start.y))
            p2 = (float(ent.dxf.end.x), float(ent.dxf.end.y))
            polys.append([p1, p2])
    return polys


def _longest_polyline(polys: list[list[Point2D]]) -> list[Point2D]:
    if not polys:
        return []

    def span_len(pts: list[Point2D]) -> float:
        return sum(
            math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
            for i in range(len(pts) - 1)
        )

    return max(polys, key=span_len)


def _extract_texts_on_layer(msp, layer_name: str | None) -> list[tuple[str, float, float]]:
    if not layer_name:
        return []
    out: list[tuple[str, float, float]] = []
    for ent in msp:
        if not ent.dxf.hasattr("layer") or ent.dxf.layer != layer_name:
            continue
        t = ent.dxftype()
        if t == "TEXT":
            ins = ent.dxf.insert
            out.append((str(ent.dxf.text).strip(), float(ins.x), float(ins.y)))
        elif t == "MTEXT":
            ins = ent.dxf.insert
            out.append((str(ent.plain_text()).strip(), float(ins.x), float(ins.y)))
    return out


def _dedup_and_sort_dtn(
    pts: list[Point2D],
    tol_x_m: float = 0.05,
) -> list[Point2D]:
    """Sắp xếp ĐTN theo X tăng dần và lọc các điểm quá sát nhau (< tol_x_m), giữ điểm đầu & cuối."""
    if not pts:
        return []
    sorted_pts = sorted(pts, key=lambda p: p[0])
    if len(sorted_pts) <= 2:
        return [(round(x, 3), round(z, 3)) for x, z in sorted_pts]

    cleaned: list[Point2D] = [sorted_pts[0]]
    for x, z in sorted_pts[1:-1]:
        prev_x, prev_z = cleaned[-1]
        if abs(x - prev_x) < tol_x_m:
            # Keep point only if there is a steep vertical jump > 0.10 m, else skip duplicate
            if abs(z - prev_z) > 0.10:
                cleaned.append((x, z))
        else:
            cleaned.append((x, z))
    # Always preserve final endpoint (unless identical to last kept)
    last_x, last_z = sorted_pts[-1]
    if abs(last_x - cleaned[-1][0]) >= 1e-4 or abs(last_z - cleaned[-1][1]) >= 1e-4:
        cleaned.append((last_x, last_z))
    return [(round(x, 3), round(z, 3)) for x, z in cleaned]


@dataclass
class ImportedCrossSection:
    """Kết quả bóc tách đầy đủ từ một bản vẽ trắc ngang CAD (.dxf / .dwg)."""

    filename: str = ""
    ly_trinh: str = ""
    unit_detected: str = "m"
    unit_scale: float = 1.0

    # Coordinate origin / datum
    x_tim_cad: float = 0.0
    y_mss_cad: float = 0.0
    mss_value: float = 0.0

    # Elevations (real meters)
    z_tim: float = 0.0
    z_vai_trai: float = 0.0
    z_vai_phai: float = 0.0

    # Horizontal widths (meters)
    b_mat_trai: float = 0.0
    b_mat_phai: float = 0.0
    b_mat: float = 0.0
    b_le_giaco_trai: float = 0.0
    b_le_giaco_phai: float = 0.0
    b_le_ngoai_trai: float = 0.0
    b_le_ngoai_phai: float = 0.0
    b_le_trai: float = 0.0
    b_le_phai: float = 0.0
    b_trai: float = 0.0
    b_phai: float = 0.0
    b_nen: float = 0.0

    # Slopes
    i_mat_trai_pct: float = 2.0
    i_mat_phai_pct: float = 2.0
    i_le_giaco_trai_pct: float = 0.0
    i_le_giaco_phai_pct: float = 0.0
    i_le_trai_pct: float = 2.0
    i_le_phai_pct: float = 2.0
    m_taluy_trai: float = 1.5
    m_taluy_phai: float = 1.5
    taluy_trai_type: str = "Đắp"
    taluy_phai_type: str = "Đắp"

    # Natural ground (X relative to centerline = 0, Z real elevation in m)
    dtn_points: list[Point2D] = field(default_factory=list)
    dtn_raw_count: int = 0

    # Normalized polylines (X_rel_m, Z_real_m) for visual overlay verification
    pavement_left_pts: list[Point2D] = field(default_factory=list)
    pavement_right_pts: list[Point2D] = field(default_factory=list)
    paved_shoulder_left_pts: list[Point2D] = field(default_factory=list)
    paved_shoulder_right_pts: list[Point2D] = field(default_factory=list)
    outer_shoulder_left_pts: list[Point2D] = field(default_factory=list)
    outer_shoulder_right_pts: list[Point2D] = field(default_factory=list)
    slope_left_pts: list[Point2D] = field(default_factory=list)
    slope_right_pts: list[Point2D] = field(default_factory=list)

    # Diagnostics
    detected_layers: dict[str, str] = field(default_factory=dict)
    all_layers: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def summary_rows(self) -> list[tuple[str, str]]:
        """Bảng tóm tắt kết quả bóc tách để hiển thị kiểm tra trên UI & báo cáo."""
        return [
            ("Lý trình đọc được", self.ly_trinh or "(Không có)"),
            ("Đơn vị / Hệ quy đổi", f"{self.unit_detected} (hệ số ×{self.unit_scale:g}) | MSS = {self.mss_value:+.2f} m"),
            ("Cao độ tim đường Z_tim", f"{self.z_tim:.3f} m"),
            ("Cao độ vai Trái / Phải", f"{self.z_vai_trai:.3f} m / {self.z_vai_phai:.3f} m"),
            ("Tổng bề rộng nền B_nền", f"{self.b_nen:.2f} m (Trái {self.b_trai:.2f} m + Phải {self.b_phai:.2f} m)"),
            ("Mặt đường xe chạy B_mặt", f"{self.b_mat:.2f} m (Trái {self.b_mat_trai:.2f} m + Phải {self.b_mat_phai:.2f} m)"),
            ("Lề gia cố / Rãnh đan", f"Trái {self.b_le_giaco_trai:.2f} m | Phải {self.b_le_giaco_phai:.2f} m"),
            ("Lề đất / Vỉa hè ngoài", f"Trái {self.b_le_ngoai_trai:.2f} m | Phải {self.b_le_ngoai_phai:.2f} m (Tổng lề: {self.b_le_trai:.2f} / {self.b_le_phai:.2f} m)"),
            ("Độ dốc ngang mặt đường", f"Trái {self.i_mat_trai_pct:.2f}% | Phải {self.i_mat_phai_pct:.2f}%"),
            ("Độ dốc ngang lề ngoài", f"Trái {self.i_le_trai_pct:.2f}% | Phải {self.i_le_phai_pct:.2f}%"),
            ("Mái taluy Trái / Phải", f"Trái {self.taluy_trai_type} 1:{self.m_taluy_trai:.2f} | Phải {self.taluy_phai_type} 1:{self.m_taluy_phai:.2f}"),
            ("Đường mặt đất tự nhiên (ĐTN)", f"{len(self.dtn_points)} điểm sạch (từ {self.dtn_raw_count} đỉnh thô)"),
        ]


def _detect_unit_scale(
    doc: ezdxf.document.Drawing,
    ref_polys: list[list[Point2D]],
    unit_mode: Literal["auto", "m", "cm", "mm"] = "auto",
) -> tuple[str, float]:
    if unit_mode == "m":
        return ("m", 1.0)
    if unit_mode == "cm":
        return ("cm", 0.01)
    if unit_mode == "mm":
        return ("mm", 0.001)

    xs = [p[0] for poly in ref_polys for p in poly]
    span_x = (max(xs) - min(xs)) if len(xs) >= 2 else 0.0
    if span_x > 1200.0:
        return ("mm", 0.001)
    if span_x > 160.0:
        return ("cm", 0.01)
    if span_x > 0.0:
        return ("m", 1.0)

    # Fallback to header $INSUNITS if no geometry found
    ins = int(doc.header.get("$INSUNITS", 6))
    if ins == 4:
        return ("mm", 0.001)
    if ins == 5:
        return ("cm", 0.01)
    return ("m", 1.0)


def _compute_slope_pct(pts: list[Point2D]) -> float:
    """Tính độ dốc ngang (%) của đoạn chính dài nhất trên một polyline (bỏ qua đoạn đứng bó vỉa)."""
    if len(pts) < 2:
        return 2.0
    best_dx = 0.0
    best_slope = 2.0
    for i in range(len(pts) - 1):
        dx = abs(pts[i + 1][0] - pts[i][0])
        dy = abs(pts[i + 1][1] - pts[i][1])
        if dx > best_dx and dx > 0.15:
            # Skip nearly vertical curbs (> 30%) when a longer flatter segment exists
            slope = (dy / dx) * 100.0
            if slope <= 25.0 or best_dx == 0.0:
                best_dx = dx
                best_slope = slope
    return round(best_slope, 2)


def _compute_taluy_m(pts: list[Point2D], fallback: float = 1.5) -> tuple[float, str]:
    """Tính hệ số mái taluy 1:m và phân loại Đắp/Đào từ polyline taluy."""
    if len(pts) < 2:
        return (fallback, "Đắp")
    # Pick the longest sloping segment
    best_len = 0.0
    best_m = fallback
    best_type = "Đắp"
    for i in range(len(pts) - 1):
        dx = abs(pts[i + 1][0] - pts[i][0])
        dz = pts[i + 1][1] - pts[i][1]
        seg_l = math.hypot(dx, dz)
        if seg_l > best_len and abs(dz) > 0.05 and dx > 0.05:
            best_len = seg_l
            best_m = round(dx / abs(dz), 2)
            # Determine cut vs fill by comparing elevation of outer point vs inner point
            # (pts[0] is closer to centerline after ordering, or compare |x|)
            if abs(pts[i + 1][0]) > abs(pts[i][0]):
                best_type = "Đắp" if pts[i + 1][1] < pts[i][1] else "Đào"
            else:
                best_type = "Đắp" if pts[i][1] < pts[i + 1][1] else "Đào"
    best_m = max(0.25, min(10.0, best_m))
    return (best_m, best_type)


def import_cross_section(
    source: str | Path | bytes,
    *,
    filename: str = "",
    layer_overrides: dict[str, str] | None = None,
    unit_mode: Literal["auto", "m", "cm", "mm"] = "auto",
    dedup_tol_m: float | None = None,
) -> ImportedCrossSection:
    """Bóc tách tự động toàn bộ thông số nền đường và ĐTN từ tệp trắc ngang `.dxf` / `.dwg`."""
    profile = load_cross_section_profile()
    roles_cfg = profile["layer_roles"]
    overrides = layer_overrides or {}
    tol_m = float(
        dedup_tol_m
        if dedup_tol_m is not None
        else profile["coordinate_rules"].get("default_dtn_dedup_tol_m", 0.05)
    )

    doc = _load_dxf_document(source, filename=filename)
    msp = doc.modelspace()

    all_layers = sorted(
        {str(e.dxf.layer) for e in msp if e.dxf.hasattr("layer")}
    )

    detected: dict[str, str] = {}
    for role_name, rcfg in roles_cfg.items():
        matched = _match_layer(all_layers, rcfg, override=overrides.get(role_name))
        if matched:
            detected[role_name] = matched

    res = ImportedCrossSection(
        filename=filename or (Path(source).name if isinstance(source, (str, Path)) else "uploaded.dxf"),
        detected_layers=detected,
        all_layers=all_layers,
    )

    # Extract raw CAD polylines for all key structural roles
    dtn_raw_cad = _longest_polyline(_extract_polylines_on_layer(msp, detected.get("natural_ground")))
    pav_l_cad = _longest_polyline(_extract_polylines_on_layer(msp, detected.get("pavement_left")))
    pav_r_cad = _longest_polyline(_extract_polylines_on_layer(msp, detected.get("pavement_right")))
    pav_c_cad = _longest_polyline(_extract_polylines_on_layer(msp, detected.get("pavement_combined")))
    sh_gc_l_cad = _longest_polyline(_extract_polylines_on_layer(msp, detected.get("paved_shoulder_left")))
    sh_gc_r_cad = _longest_polyline(_extract_polylines_on_layer(msp, detected.get("paved_shoulder_right")))
    sh_out_l_cad = _longest_polyline(_extract_polylines_on_layer(msp, detected.get("outer_shoulder_left")))
    sh_out_r_cad = _longest_polyline(_extract_polylines_on_layer(msp, detected.get("outer_shoulder_right")))
    sl_l_cad = _longest_polyline(_extract_polylines_on_layer(msp, detected.get("slope_left")))
    sl_r_cad = _longest_polyline(_extract_polylines_on_layer(msp, detected.get("slope_right")))

    # Detect units (m / cm / mm)
    ref_polys = [p for p in [dtn_raw_cad, pav_l_cad, pav_r_cad, pav_c_cad, sh_out_l_cad, sh_out_r_cad] if p]
    unit_name, u_scale = _detect_unit_scale(doc, ref_polys, unit_mode=unit_mode)
    res.unit_detected = unit_name
    res.unit_scale = u_scale

    # 1. Determine Centerline X_tim (in CAD units) & Station (Km...)
    x_tim_cad: float | None = None
    cl_layer = detected.get("centerline")
    if cl_layer:
        for ent in msp:
            if not ent.dxf.hasattr("layer") or ent.dxf.layer != cl_layer:
                continue
            if ent.dxftype() == "LINE" and abs(ent.dxf.start.x - ent.dxf.end.x) < 0.05 / u_scale:
                x_tim_cad = float(ent.dxf.start.x)
                break
            if ent.dxftype() == "INSERT":
                x_tim_cad = float(ent.dxf.insert.x)
        for txt, _, _ in _extract_texts_on_layer(msp, cl_layer):
            m_km = re.search(r"(KM\s*\d+\s*\+\s*\d+(?:\.\d+)?)", txt, re.I)
            if m_km:
                res.ly_trinh = m_km.group(1).replace(" ", "")

    # Fallback X_tim from shared endpoint of pavement_left & pavement_right
    if x_tim_cad is None and pav_l_cad and pav_r_cad:
        # Left pavement rightmost X & right pavement leftmost X meet at centerline
        x_tim_cad = 0.5 * (max(p[0] for p in pav_l_cad) + min(p[0] for p in pav_r_cad))
    elif x_tim_cad is None and pav_c_cad:
        xs = [p[0] for p in pav_c_cad]
        x_tim_cad = 0.5 * (min(xs) + max(xs))
    elif x_tim_cad is None and dtn_raw_cad:
        xs = [p[0] for p in dtn_raw_cad]
        x_tim_cad = 0.5 * (min(xs) + max(xs))
        res.warnings.append("Không tìm thấy Layer tim tuyến — đang tạm lấy điểm giữa của ĐTN làm gốc X = 0.")
    else:
        if x_tim_cad is None:
            x_tim_cad = 0.0
            res.warnings.append("Không xác định được gốc tim tuyến X_tim, tạm dùng X = 0.")
    res.x_tim_cad = round(x_tim_cad, 4)

    # 2. Determine Elevation Datum (MSS_value and Y_MSS_cad)
    mss_val = 0.0
    mss_found = False
    mss_texts = _extract_texts_on_layer(msp, detected.get("mss_datum_text"))
    if not mss_texts:
        # Fallback search across all texts for 'MSS:'
        for ent in msp.query("TEXT MTEXT"):
            txt = ent.dxf.text if ent.dxftype() == "TEXT" else ent.plain_text()
            if "mss" in txt.lower():
                mss_texts.append((txt, 0.0, 0.0))
    for txt, _, _ in mss_texts:
        m_mss = re.search(r"mss\s*[:=]?\s*([-+]?\d+(?:\.\d+)?)", txt, re.I)
        if m_mss:
            mss_val = float(m_mss.group(1))
            mss_found = True
            break

    # Determine Y_MSS_cad from drop lines (linedongtn / DuongdongTK) or table top line (enttntunhien)
    y_mss_cad: float | None = None
    drop_ys: list[float] = []
    for role_k in ("drop_lines_natural", "drop_lines_design"):
        lyr = detected.get(role_k)
        if not lyr:
            continue
        for ent in msp:
            if ent.dxf.hasattr("layer") and ent.dxf.layer == lyr and ent.dxftype() == "LINE":
                if abs(ent.dxf.start.x - ent.dxf.end.x) < 0.05 / u_scale:
                    drop_ys.append(min(float(ent.dxf.start.y), float(ent.dxf.end.y)))
    if drop_ys:
        # Most common bottom Y of vertical drop lines is exact Y_MSS!
        rounded_ys = [round(y, 3) for y in drop_ys]
        y_mss_cad = max(set(rounded_ys), key=rounded_ys.count)
    elif detected.get("natural_table"):
        # Longest horizontal top line in enttntunhien
        h_lines = []
        for ent in msp:
            if ent.dxf.hasattr("layer") and ent.dxf.layer == detected["natural_table"] and ent.dxftype() == "LINE":
                if abs(ent.dxf.start.y - ent.dxf.end.y) < 1e-3:
                    length = abs(ent.dxf.end.x - ent.dxf.start.x)
                    h_lines.append((float(ent.dxf.start.y), length))
        if h_lines:
            max_len = max(l for _, l in h_lines)
            top_long = [y for y, l in h_lines if l >= max_len * 0.65]
            y_mss_cad = max(top_long)

    if y_mss_cad is None:
        y_mss_cad = 0.0
        if mss_found:
            res.warnings.append("Thấy chữ MSS nhưng không có đường chuẩn Y_MSS — đang lấy Y_CAD làm cao độ thực.")
    res.y_mss_cad = round(y_mss_cad, 4)
    res.mss_value = round(mss_val, 3)

    def to_rel_m(pts_cad: list[Point2D]) -> list[Point2D]:
        return [
            ((px - x_tim_cad) * u_scale, (py - y_mss_cad) * u_scale + mss_val)
            for px, py in pts_cad
        ]

    # Convert all polylines to real metric coordinates centered on X = 0
    dtn_m = to_rel_m(dtn_raw_cad)
    res.dtn_raw_count = len(dtn_m)
    res.dtn_points = _dedup_and_sort_dtn(dtn_m, tol_x_m=tol_m)
    if not res.dtn_points:
        res.warnings.append("Không tìm thấy đường mặt đất tự nhiên (ĐTN) trên Layer đã chọn.")

    # Handle combined pavement polyline fallback if left/right are not split
    pav_l_m = to_rel_m(pav_l_cad)
    pav_r_m = to_rel_m(pav_r_cad)
    if not pav_l_m and not pav_r_m and pav_c_cad:
        comb_m = sorted(to_rel_m(pav_c_cad), key=lambda p: p[0])
        pav_l_m = [p for p in comb_m if p[0] <= 1e-3]
        pav_r_m = [p for p in comb_m if p[0] >= -1e-3]

    sh_gc_l_m = to_rel_m(sh_gc_l_cad)
    sh_gc_r_m = to_rel_m(sh_gc_r_cad)
    sh_out_l_m = to_rel_m(sh_out_l_cad)
    sh_out_r_m = to_rel_m(sh_out_r_cad)
    sl_l_m = to_rel_m(sl_l_cad)
    sl_r_m = to_rel_m(sl_r_cad)

    res.pavement_left_pts = pav_l_m
    res.pavement_right_pts = pav_r_m
    res.paved_shoulder_left_pts = sh_gc_l_m
    res.paved_shoulder_right_pts = sh_gc_r_m
    res.outer_shoulder_left_pts = sh_out_l_m
    res.outer_shoulder_right_pts = sh_out_r_m
    res.slope_left_pts = sl_l_m
    res.slope_right_pts = sl_r_m

    # 3. Extract Road Widths, Elevations, Cross-slopes & Embankment Slopes
    # Centerline elevation Z_tim
    center_z_cands: list[float] = []
    for pts in (pav_l_m, pav_r_m):
        if pts:
            closest = min(pts, key=lambda p: abs(p[0]))
            if abs(closest[0]) < 0.5:
                center_z_cands.append(closest[1])
    if center_z_cands:
        res.z_tim = round(sum(center_z_cands) / len(center_z_cands), 3)
    elif res.dtn_points:
        closest_g = min(res.dtn_points, key=lambda p: abs(p[0]))
        res.z_tim = round(closest_g[1], 3)
        res.warnings.append("Không thấy mặt đường tại tim — tạm lấy cao độ ĐTN tại tim làm Z_tim.")

    # Pavement widths & slopes
    if pav_l_m:
        x_l_edge = min(p[0] for p in pav_l_m)
        res.b_mat_trai = round(abs(x_l_edge), 2)
        res.i_mat_trai_pct = _compute_slope_pct(pav_l_m)
    if pav_r_m:
        x_r_edge = max(p[0] for p in pav_r_m)
        res.b_mat_phai = round(abs(x_r_edge), 2)
        res.i_mat_phai_pct = _compute_slope_pct(pav_r_m)
    res.b_mat = round(res.b_mat_trai + res.b_mat_phai, 2)

    # Paved shoulders (Rãnh đan / Lề gia cố)
    if sh_gc_l_m:
        res.b_le_giaco_trai = round(max(p[0] for p in sh_gc_l_m) - min(p[0] for p in sh_gc_l_m), 2)
        res.i_le_giaco_trai_pct = _compute_slope_pct(sh_gc_l_m)
    if sh_gc_r_m:
        res.b_le_giaco_phai = round(max(p[0] for p in sh_gc_r_m) - min(p[0] for p in sh_gc_r_m), 2)
        res.i_le_giaco_phai_pct = _compute_slope_pct(sh_gc_r_m)

    # Outer shoulders (Vỉa hè / Lề đất)
    if sh_out_l_m:
        res.b_le_ngoai_trai = round(max(p[0] for p in sh_out_l_m) - min(p[0] for p in sh_out_l_m), 2)
        res.i_le_trai_pct = _compute_slope_pct(sh_out_l_m)
    elif sh_gc_l_m:
        res.i_le_trai_pct = res.i_le_giaco_trai_pct
    if sh_out_r_m:
        res.b_le_ngoai_phai = round(max(p[0] for p in sh_out_r_m) - min(p[0] for p in sh_out_r_m), 2)
        res.i_le_phai_pct = _compute_slope_pct(sh_out_r_m)
    elif sh_gc_r_m:
        res.i_le_phai_pct = res.i_le_giaco_phai_pct

    res.b_le_trai = round(res.b_le_giaco_trai + res.b_le_ngoai_trai, 2)
    res.b_le_phai = round(res.b_le_giaco_phai + res.b_le_ngoai_phai, 2)

    # Total half-widths B_trai, B_phai & Shoulder elevations Z_vai_trai, Z_vai_phai
    left_crown_pts = pav_l_m + sh_gc_l_m + sh_out_l_m
    right_crown_pts = pav_r_m + sh_gc_r_m + sh_out_r_m
    if left_crown_pts:
        outer_l = min(left_crown_pts, key=lambda p: p[0])
        res.b_trai = round(abs(outer_l[0]), 2)
        res.z_vai_trai = round(outer_l[1], 3)
    else:
        res.b_trai = round(res.b_mat_trai + res.b_le_trai, 2)
        res.z_vai_trai = res.z_tim

    if right_crown_pts:
        outer_r = max(right_crown_pts, key=lambda p: p[0])
        res.b_phai = round(abs(outer_r[0]), 2)
        res.z_vai_phai = round(outer_r[1], 3)
    else:
        res.b_phai = round(res.b_mat_phai + res.b_le_phai, 2)
        res.z_vai_phai = res.z_tim

    res.b_nen = round(res.b_trai + res.b_phai, 2)

    # Embankment/Cut Slopes (Taluy)
    if sl_l_m:
        res.m_taluy_trai, res.taluy_trai_type = _compute_taluy_m(sl_l_m, fallback=1.5)
    if sl_r_m:
        res.m_taluy_phai, res.taluy_phai_type = _compute_taluy_m(sl_r_m, fallback=1.5)

    # Cross-check slope text annotations (e.g. '1:1.50') if slope polylines were missing
    if (not sl_l_m or not sl_r_m) and detected.get("design_annotations"):
        for txt, tx, _ in _extract_texts_on_layer(msp, detected["design_annotations"]):
            m_sl = re.search(r"1\s*:\s*(\d+(?:\.\d+)?)", txt)
            if m_sl:
                val = float(m_sl.group(1))
                if tx < x_tim_cad and not sl_l_m:
                    res.m_taluy_trai = round(val, 2)
                elif tx >= x_tim_cad and not sl_r_m:
                    res.m_taluy_phai = round(val, 2)

    return res


def _set_model_field(obj: Any, field_name: str, value: Any) -> bool:
    """Gán thuộc tính Pydantic an toàn (tránh ValueError khi session_state giữ model cũ sau hot-reload)."""
    fields = getattr(type(obj), "model_fields", None)
    if fields is not None:
        if field_name not in fields:
            return False
    elif not hasattr(obj, field_name):
        return False
    setattr(obj, field_name, value)
    return True


def apply_cross_section_to_project(
    project: CulvertProject,
    imported: ImportedCrossSection,
    *,
    sync_station: bool = True,
    auto_adjust_culvert_if_invalid: bool = True,
) -> list[str]:
    """Đồng bộ toàn bộ thông số nền đường và ĐTN bóc tách được vào `CulvertProject`."""
    from core.models import RoadEmbankment

    notes: list[str] = []

    if sync_station and imported.ly_trinh:
        _set_model_field(project.info, "ly_trinh", imported.ly_trinh)
        notes.append(f"Đã cập nhật Lý trình: {imported.ly_trinh}")

    # Auto-upgrade stale RoadEmbankment instance (e.g. cached in Streamlit session_state across hot-reload)
    road = project.road
    if not isinstance(road, RoadEmbankment) or "b_le_dat_trai" not in getattr(type(road), "model_fields", {}):
        try:
            road = RoadEmbankment.from_dict(road.model_dump())
            project.road = road
        except Exception:
            pass

    # Sync Tab 2: RoadEmbankment (100% matched to core/models.py fields)
    if imported.b_trai > 0.5:
        _set_model_field(road, "b_trai", imported.b_trai)
    if imported.b_phai > 0.5:
        _set_model_field(road, "b_phai", imported.b_phai)
    _set_model_field(road, "b_mat_trai", imported.b_mat_trai)
    _set_model_field(road, "b_mat_phai", imported.b_mat_phai)
    _set_model_field(road, "b_le_giaco_trai", imported.b_le_giaco_trai)
    _set_model_field(road, "b_le_giaco_phai", imported.b_le_giaco_phai)
    _set_model_field(road, "b_le_dat_trai", imported.b_le_ngoai_trai)
    _set_model_field(road, "b_le_dat_phai", imported.b_le_ngoai_phai)
    _set_model_field(road, "i_mat_trai_pct", imported.i_mat_trai_pct)
    _set_model_field(road, "i_mat_phai_pct", imported.i_mat_phai_pct)
    _set_model_field(road, "i_le_trai_pct", imported.i_le_trai_pct)
    _set_model_field(road, "i_le_phai_pct", imported.i_le_phai_pct)
    _set_model_field(road, "z_tim", round(imported.z_tim, 2))
    _set_model_field(road, "z_vai_trai", round(imported.z_vai_trai, 2))
    _set_model_field(road, "z_vai_phai", round(imported.z_vai_phai, 2))
    _set_model_field(road, "m_taluy_trai", imported.m_taluy_trai)
    _set_model_field(road, "m_taluy_phai", imported.m_taluy_phai)
    _set_model_field(
        road,
        "doi_xung",
        (
            abs(road.b_trai - road.b_phai) < 0.02
            and abs(road.z_vai_trai - road.z_vai_phai) < 0.02
            and abs(road.m_taluy_trai - road.m_taluy_phai) < 0.02
        ),
    )
    notes.append(
        f"Đã đồng bộ Nền đường: B_nền={imported.b_nen:.2f} m, Z_tim={road.z_tim:.2f} m, "
        f"Taluy 1:{road.m_taluy_trai:g} / 1:{road.m_taluy_phai:g}"
    )

    # Sync Tab 5: Natural Ground (ĐTN X-Z)
    if len(imported.dtn_points) >= 2:
        project.ground.points = [GroundPoint(x=x, z=z) for x, z in imported.dtn_points]
        notes.append(f"Đã nạp {len(imported.dtn_points)} điểm ĐTN (X-Z).")

    # Smart safety check for culvert elevation vs newly imported road
    if auto_adjust_culvert_if_invalid:
        sec = project.section
        prof = project.profile
        z_top_tim = prof.z_day_tim + sec.h0 + sec.t_nap
        h_dap = road.z_tim - z_top_tim
        # Only adjust if current culvert is above road or absurdly deep (> 15m below road)
        if h_dap < 0.30 or h_dap > 15.0:
            # Place culvert invert naturally following the lower side of ĐTN or 1.2m cover
            dtn_zs = [z for x, z in imported.dtn_points if -road.b_trai - 6.0 <= x <= road.b_phai + 6.0]
            target_mid = round(min(min(dtn_zs) if dtn_zs else road.z_tim - 3.5, road.z_tim - sec.h0 - sec.t_nap - 1.0), 2)
            prof.z_day_tl = round(target_mid + 0.15, 2)
            prof.z_day_tim = target_mid
            prof.z_day_hl = round(target_mid - 0.15, 2)
            notes.append(
                f"Đã tự điều chỉnh cao độ đáy cống về {prof.z_day_tl:.2f} / {prof.z_day_tim:.2f} / {prof.z_day_hl:.2f} m "
                "để phù hợp với cao độ nền đường mới."
            )

    return notes


def render_cross_section_overlay_figure(imported: ImportedCrossSection) -> plt.Figure:
    """Vẽ biểu đồ overlay kiểm tra trực quan trắc ngang bóc tách (ĐTN + Mặt đường + Lề + Taluy + Tim)."""
    fig, ax = plt.subplots(figsize=(8.2, 3.6), dpi=125, facecolor="#FFFFFF")
    ax.set_facecolor("#FAFBFD")

    # 1. Natural ground (ĐTN)
    if imported.dtn_points:
        gx, gz = zip(*imported.dtn_points)
        ax.plot(gx, gz, color="#2E7D32", ls="-.", lw=1.6, marker="o", markersize=3.0, label=f"ĐTN ({len(imported.dtn_points)} điểm)")

    # 2. Road pavement
    for idx, pts in enumerate((imported.pavement_left_pts, imported.pavement_right_pts)):
        if pts:
            px, pz = zip(*pts)
            ax.plot(px, pz, color="#D32F2F", lw=2.4, label="Mặt đường xe chạy" if idx == 0 else None)

    # 3. Paved shoulders (Rãnh đan / Lề gia cố)
    for idx, pts in enumerate((imported.paved_shoulder_left_pts, imported.paved_shoulder_right_pts)):
        if pts:
            sx, sz = zip(*pts)
            ax.plot(sx, sz, color="#0097A7", lw=2.2, label="Lề gia cố / Rãnh đan" if idx == 0 else None)

    # 4. Outer shoulders (Vỉa hè / Lề đất)
    for idx, pts in enumerate((imported.outer_shoulder_left_pts, imported.outer_shoulder_right_pts)):
        if pts:
            ox, oz = zip(*pts)
            ax.plot(ox, oz, color="#F57C00", lw=2.1, label="Vỉa hè / Lề ngoài" if idx == 0 else None)

    # 5. Slopes (Taluy)
    for idx, pts in enumerate((imported.slope_left_pts, imported.slope_right_pts)):
        if pts:
            tx, tz = zip(*pts)
            ax.plot(tx, tz, color="#6A1B9A", lw=1.9, ls="--", label="Mái taluy" if idx == 0 else None)

    # 6. Centerline X = 0
    ax.axvline(0.0, color="#C62828", ls="-.", lw=1.1, alpha=0.85, label="Tim đường (X = 0)")
    ax.plot(0.0, imported.z_tim, marker="v", color="#C62828", markersize=6)
    all_zs = [p[1] for p in (imported.dtn_points + imported.pavement_left_pts + imported.pavement_right_pts + imported.outer_shoulder_left_pts + imported.outer_shoulder_right_pts)]
    if all_zs:
        z_lo, z_hi = min(all_zs), max(all_zs)
        z_span = max(1.0, z_hi - z_lo)
        ax.set_ylim(z_lo - 0.12 * z_span, z_hi + 0.25 * z_span)
    ax.annotate(
        f"Z_tim = {imported.z_tim:.2f} m",
        xy=(0.0, imported.z_tim),
        xytext=(0.8, imported.z_tim + 0.22),
        fontsize=8,
        fontweight="bold",
        color="#B71C1C",
    )

    title_station = f" — {imported.ly_trinh}" if imported.ly_trinh else ""
    ax.set_title(
        f"Kiểm tra trắc ngang bóc tách{title_station} | B_nền = {imported.b_nen:.2f} m | B_mặt = {imported.b_mat:.2f} m",
        fontsize=9.5,
        fontweight="bold",
        color="#0F2744",
        pad=8,
    )
    ax.set_xlabel("Khoảng cách X tính từ tim đường (m)", fontsize=8)
    ax.set_ylabel("Cao độ thực Z (m)", fontsize=8)
    ax.grid(True, ls=":", lw=0.6, color="#D8E1EC")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.22), ncol=3, fontsize=7.5, frameon=True)
    ax.tick_params(labelsize=8)
    fig.subplots_adjust(bottom=0.28, top=0.88, left=0.09, right=0.98)
    return fig
