"""AutoCAD CTB (pmzlibcodec) binary parser using Python standard library zlib.

Cuts the exact 60-byte PIA/pmzlibcodec header before the zlib stream,
extracts all 255 ACI plot styles (`color`, `color_policy`, `screen`, `lineweight`
mapped to mm via `custom_lineweight_table`), and exports `core/ctb_profile.json`.

Usage:
    python -m core.ctb_parser [path/to/file.ctb]
"""

from __future__ import annotations

import json
import re
import sys
import zlib
from functools import lru_cache
from pathlib import Path
from typing import Any

CTB_HEADER_BYTES: int = 60
PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent
DEFAULT_CTB_PROFILE_PATH: Path = Path(__file__).resolve().parent / "ctb_profile.json"


def decompress_ctb_text(ctb_path: str | Path) -> str:
    """Cắt đúng header 60 byte trước luồng zlib của `pmzlibcodec` và giải nén nội dung CTB."""
    p = Path(ctb_path)
    raw = p.read_bytes()
    if len(raw) <= CTB_HEADER_BYTES:
        raise ValueError(f"Tệp CTB không hợp lệ (kích thước <= {CTB_HEADER_BYTES} bytes): {p}")
    header = raw[:CTB_HEADER_BYTES]
    if b"pmzlibcodec" not in header:
        raise ValueError(f"Không tìm thấy chữ ký 'pmzlibcodec' trong 60 byte đầu của {p}")
    decompressed = zlib.decompress(raw[CTB_HEADER_BYTES:])
    return decompressed.decode("latin-1", errors="replace")


def _parse_kv_block(body: str) -> dict[str, str]:
    """Đọc các dòng `key=value` đơn giản trong một khối `{ ... }` của file PIA/CTB."""
    out: dict[str, str] = {}
    for line in body.splitlines():
        s = line.strip()
        if not s or "=" not in s:
            continue
        k, v = s.split("=", 1)
        out[k.strip()] = v.strip().lstrip('"')
    return out


def _decode_ctb_color(
    color_int: int,
    color_policy: int,
    screen: int,
) -> dict[str, Any]:
    """Giải mã trường `color` (int32) và `color_policy` của AutoCAD CTB sang RGB & HEX.

    Quy ước bit trong `color_policy`:
    - bit 0 (1): dithering
    - bit 1 (2): convert to grayscale
    - bit 2 (4): dùng màu tường minh (`color`), nếu = 0 là Use Object Color
    """
    dither = bool(color_policy & 1)
    grayscale = bool(color_policy & 2)
    use_object_color = (color_policy & 4) == 0 or (color_int == -1006632961)

    if use_object_color:
        return {
            "use_object_color": True,
            "rgb": None,
            "rgb_0_1": None,
            "hex": None,
            "dither": dither,
            "grayscale": grayscale,
        }

    u = color_int & 0xFFFFFFFF
    r = (u >> 16) & 0xFF
    g = (u >> 8) & 0xFF
    b = u & 0xFF

    if grayscale:
        lum = int(round(0.299 * r + 0.587 * g + 0.114 * b))
        r = g = b = lum

    # Apply screening percentage (blend toward white 255 when screen < 100)
    sc = max(0, min(100, screen)) / 100.0
    sr = int(round(255 - (255 - r) * sc))
    sg = int(round(255 - (255 - g) * sc))
    sb = int(round(255 - (255 - b) * sc))

    return {
        "use_object_color": False,
        "rgb": [sr, sg, sb],
        "rgb_0_1": [round(sr / 255.0, 4), round(sg / 255.0, 4), round(sb / 255.0, 4)],
        "hex": f"#{sr:02X}{sg:02X}{sb:02X}",
        "dither": dither,
        "grayscale": grayscale,
    }


def parse_ctb_file(ctb_path: str | Path) -> dict[str, Any]:
    """Bóc tách toàn bộ 255 màu ACI và `custom_lineweight_table` từ tệp `.ctb`."""
    p = Path(ctb_path)
    text = decompress_ctb_text(p)

    # 1. Extract custom_lineweight_table{ ... }
    lw_match = re.search(r"custom_lineweight_table\{(.*?)\}", text, re.S)
    if not lw_match:
        raise ValueError("Không tìm thấy khối `custom_lineweight_table` trong file CTB.")
    lw_table_raw = _parse_kv_block(lw_match.group(1))
    custom_lw_table: dict[int, float] = {
        int(k): float(v) for k, v in lw_table_raw.items()
    }

    # 2. Extract global header flags
    desc_m = re.search(r"^description=(.*)$", text, re.M)
    scale_m = re.search(r"^scale_factor=(.*)$", text, re.M)
    apply_m = re.search(r"^apply_factor=(.*)$", text, re.M)
    units_m = re.search(r"^custom_lineweight_display_units=(.*)$", text, re.M)

    scale_factor = float(scale_m.group(1).strip()) if scale_m else 1.0
    apply_factor = (apply_m.group(1).strip().upper() == "TRUE") if apply_m else False
    display_units = int(units_m.group(1).strip()) if units_m else 0  # 0 = mm, 1 = inch

    # 3. Extract plot_style{ 0{...} ... 254{...} }
    ps_match = re.search(r"plot_style\{(.*)\}\s*custom_lineweight_table", text, re.S)
    if not ps_match:
        raise ValueError("Không tìm thấy khối `plot_style` trong file CTB.")

    ps_blocks = re.findall(r"\n\s*(\d+)\{\s*(.*?)\n\s*\}", ps_match.group(1), re.S)
    if len(ps_blocks) != 255:
        raise ValueError(f"Kỳ vọng 255 màu ACI trong plot_style, nhưng đọc được {len(ps_blocks)}.")

    aci_styles: dict[str, dict[str, Any]] = {}
    for idx_str, body in ps_blocks:
        idx = int(idx_str)
        aci = idx + 1
        kv = _parse_kv_block(body)

        color_raw = int(kv.get("color", "-1006632961"))
        mode_color_raw = int(kv.get("mode_color", str(color_raw)))
        color_policy = int(kv.get("color_policy", "1"))
        screen = int(kv.get("screen", "100"))
        lw_idx = int(kv.get("lineweight", "0"))
        linetype = int(kv.get("linetype", "31"))

        if lw_idx == 0:
            lw_mm: float | None = None  # Use object lineweight
        else:
            base_mm = custom_lw_table.get(lw_idx, 0.20)
            if display_units == 1:
                base_mm = base_mm * 25.4
            if apply_factor:
                base_mm = base_mm * scale_factor
            lw_mm = round(base_mm, 3)

        color_info = _decode_ctb_color(color_raw, color_policy, screen)
        aci_styles[str(aci)] = {
            "aci": aci,
            "name": kv.get("name", f"Color_{aci}"),
            "color_raw": color_raw,
            "mode_color_raw": mode_color_raw,
            "color_policy": color_policy,
            "screen": screen,
            "lineweight_index": lw_idx,
            "lineweight_mm": lw_mm,
            "linetype_index": linetype,
            **color_info,
        }

    return {
        "metadata": {
            "source_ctb": p.name,
            "header_bytes_stripped": CTB_HEADER_BYTES,
            "description": desc_m.group(1).strip().lstrip('"') if desc_m else "",
            "scale_factor": scale_factor,
            "apply_factor": apply_factor,
            "display_units": "mm" if display_units == 0 else "inch",
            "total_aci_colors": len(aci_styles),
        },
        "custom_lineweight_table_mm": {str(k): v for k, v in sorted(custom_lw_table.items())},
        "aci_styles": aci_styles,
    }


def export_ctb_profile(
    ctb_path: str | Path,
    output_json: str | Path = DEFAULT_CTB_PROFILE_PATH,
) -> dict[str, Any]:
    """Giải nén file `.ctb` và ghi kết quả bóc tách ra `core/ctb_profile.json`."""
    profile = parse_ctb_file(ctb_path)
    out_p = Path(output_json)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")
    load_ctb_profile.cache_clear()
    return profile


@lru_cache(maxsize=1)
def load_ctb_profile(profile_path: str | Path = DEFAULT_CTB_PROFILE_PATH) -> dict[str, Any]:
    """Nạp `core/ctb_profile.json` cho `pdf_exporter.py` và `dxf_exporter.py`."""
    p = Path(profile_path)
    if not p.exists():
        # Auto-discover any .ctb in project root if JSON has not been generated yet
        ctbs = sorted(PROJECT_ROOT.glob("*.ctb"))
        if ctbs:
            return export_ctb_profile(ctbs[0], p)
        raise FileNotFoundError(f"Không tìm thấy {p} và không có tệp .ctb gốc.")
    return json.loads(p.read_text(encoding="utf-8"))


def get_ctb_pen(aci: int) -> dict[str, Any]:
    """Tra cứu nhanh thông số nét in CTB cho một màu ACI (1..255)."""
    prof = load_ctb_profile()
    styles = prof.get("aci_styles", {})
    key = str(max(1, min(255, int(aci))))
    return styles.get(
        key,
        {
            "aci": aci,
            "lineweight_mm": 0.20,
            "use_object_color": False,
            "rgb": [0, 0, 0],
            "rgb_0_1": [0.0, 0.0, 0.0],
            "hex": "#000000",
            "screen": 100,
            "color_policy": 5,
        },
    )


def mm_to_dxf_lineweight(lw_mm: float | None) -> int:
    """Quy đổi bề dày nét (mm) sang giá trị `lineweight` hợp lệ của AutoCAD DXF (1/100 mm)."""
    if lw_mm is None or lw_mm <= 0:
        return 0
    # Valid AutoCAD DXF standard lineweights (hundredths of mm)
    valid = [0, 5, 9, 13, 15, 18, 20, 25, 30, 35, 40, 50, 53, 60, 70, 80, 90, 100, 106, 120, 140, 158, 200, 211]
    target = int(round(lw_mm * 100))
    return min(valid, key=lambda v: abs(v - target))


def _main() -> None:
    if len(sys.argv) > 1:
        ctb_file = Path(sys.argv[1])
    else:
        ctbs = sorted(PROJECT_ROOT.glob("*.ctb"))
        if not ctbs:
            raise SystemExit("Không tìm thấy tệp *.ctb trong thư mục gốc dự án.")
        ctb_file = ctbs[0]

    profile = export_ctb_profile(ctb_file, DEFAULT_CTB_PROFILE_PATH)
    print(f"Đã bóc tách thành công {ctb_file.name} -> {DEFAULT_CTB_PROFILE_PATH}")
    print(f"Tổng số màu ACI: {profile['metadata']['total_aci_colors']}")
    print("\nBảng tóm tắt các màu ACI chính:")
    print(f"{'ACI':>4} | {'Lineweight (mm)':>15} | {'Màu in CTB':>16} | {'Policy':>6} | {'Screen':>6}")
    print("-" * 60)
    for aci in [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 30, 40, 250, 255]:
        st = profile["aci_styles"][str(aci)]
        col_str = "Object Color" if st["use_object_color"] else f"{st['hex']} {tuple(st['rgb'])}"
        lw_str = f"{st['lineweight_mm']:.2f}" if st["lineweight_mm"] is not None else "ByObject"
        print(f"{aci:4d} | {lw_str:>15} | {col_str:>16} | {st['color_policy']:6d} | {st['screen']:5d}%")


if __name__ == "__main__":
    _main()
