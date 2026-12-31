"""Company logo validation, clipboard capture, SVG conversion, and geometry fitting helpers."""

from __future__ import annotations

import base64
import hashlib
import io
import re
from pathlib import Path

import pymupdf
from PIL import Image

MAX_LOGO_BYTES: int = 5 * 1024 * 1024  # 5 MB
ALLOWED_LOGO_EXTS: set[str] = {".png", ".jpg", ".jpeg", ".svg"}
PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent
LOGOS_DIR: Path = PROJECT_ROOT / "assets" / "logos"


def _sanitize_filename(name: str) -> str:
    stem = Path(name).stem or "company_logo"
    safe_stem = re.sub(r"[^A-Za-z0-9_\-]+", "_", stem).strip("_") or "company_logo"
    return safe_stem[:48]


def _svg_bytes_to_png_bytes(svg_bytes: bytes, dpi: int = 240) -> bytes:
    """Rasterize SVG bytes into a crisp transparent PNG using PyMuPDF."""
    doc = pymupdf.open(stream=svg_bytes, filetype="svg")
    try:
        if len(doc) == 0:
            raise ValueError("File SVG rỗng hoặc không hợp lệ.")
        pix = doc[0].get_pixmap(dpi=dpi, alpha=True)
        return pix.tobytes("png")
    finally:
        doc.close()


def _normalize_to_png_bytes(raw_bytes: bytes, ext: str) -> bytes:
    """Validate image bytes (PNG/JPG/SVG) and return normalized PNG bytes."""
    ext_l = ext.lower()
    if ext_l == ".svg":
        png_bytes = _svg_bytes_to_png_bytes(raw_bytes)
        with Image.open(io.BytesIO(png_bytes)) as img:
            img.verify()
        return png_bytes

    with Image.open(io.BytesIO(raw_bytes)) as img:
        img.load()
        # Keep transparency if RGBA/LA/P with transparency, else RGB
        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            out_img = img.convert("RGBA")
        else:
            out_img = img.convert("RGB")
        # Cap excessive resolution while keeping sharp print quality (~1200 px max)
        max_dim = 1200
        if max(out_img.size) > max_dim:
            out_img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        out_img.save(buf, format="PNG", optimize=True)
        return buf.getvalue()


def validate_and_save_logo(
    raw_bytes: bytes,
    filename: str,
) -> tuple[str, str, str]:
    """Validate format & size (<= 5 MB), save normalized PNG to assets/logos/, return metadata.

    Returns:
        (relative_path_posix, base64_png_str, saved_filename)
    """
    if not raw_bytes:
        raise ValueError("Tệp logo rỗng.")
    if len(raw_bytes) > MAX_LOGO_BYTES:
        mb = len(raw_bytes) / (1024 * 1024)
        raise ValueError(f"Dung lượng logo ({mb:.2f} MB) vượt quá giới hạn cho phép 5 MB.")

    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_LOGO_EXTS:
        raise ValueError(
            f"Định dạng '{ext or '(không rõ)'}' không được hỗ trợ. Chỉ chấp nhận PNG, JPG, JPEG, SVG."
        )

    try:
        png_bytes = _normalize_to_png_bytes(raw_bytes, ext)
    except Exception as exc:
        raise ValueError(f"Không thể đọc dữ liệu ảnh logo: {exc}") from exc

    LOGOS_DIR.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha1(png_bytes).hexdigest()[:8]
    safe_name = f"{_sanitize_filename(filename)}_{digest}.png"
    target_path = LOGOS_DIR / safe_name
    target_path.write_bytes(png_bytes)

    rel_path = f"assets/logos/{safe_name}"
    b64_str = base64.b64encode(png_bytes).decode("ascii")
    return rel_path, b64_str, safe_name


def grab_logo_from_clipboard() -> tuple[bytes, str] | None:
    """Capture an image or copied image file from Windows clipboard (if available)."""
    try:
        from PIL import ImageGrab
    except Exception:
        return None

    try:
        clip = ImageGrab.grabclipboard()
    except Exception:
        return None

    if clip is None:
        return None

    if isinstance(clip, Image.Image):
        buf = io.BytesIO()
        clip.save(buf, format="PNG")
        return buf.getvalue(), "clipboard_logo.png"

    # Clipboard may contain a list of copied file paths
    if isinstance(clip, list):
        for item in clip:
            p = Path(str(item))
            if p.is_file() and p.suffix.lower() in ALLOWED_LOGO_EXTS:
                return p.read_bytes(), p.name

    return None


def load_logo_png_bytes(
    logo_b64: str = "",
    logo_path: str = "",
) -> bytes | None:
    """Resolve logo PNG bytes from base64 (priority) or relative/absolute file path."""
    if logo_b64 and logo_b64.strip():
        try:
            raw = base64.b64decode(logo_b64.strip())
            if raw.lstrip().startswith(b"<svg") or b"<svg" in raw[:256]:
                return _svg_bytes_to_png_bytes(raw)
            return raw
        except Exception:
            pass

    if logo_path and logo_path.strip():
        p = Path(logo_path.strip())
        if not p.is_absolute():
            cand = PROJECT_ROOT / p
            if cand.exists():
                p = cand
        if p.exists() and p.is_file():
            raw = p.read_bytes()
            ext = p.suffix.lower()
            if ext == ".svg":
                return _svg_bytes_to_png_bytes(raw)
            try:
                return _normalize_to_png_bytes(raw, ext if ext in ALLOWED_LOGO_EXTS else ".png")
            except Exception:
                return raw
    return None


def ensure_logo_png_file(
    logo_b64: str = "",
    logo_path: str = "",
    filename: str = "",
    copy_next_to_dxf: Path | None = None,
) -> tuple[Path, int, int] | None:
    """Ensure a valid PNG file exists on disk for DXF IMAGE attachment.

    Returns (png_path, width_px, height_px) or None if no custom logo is set.
    """
    png_bytes = load_logo_png_bytes(logo_b64=logo_b64, logo_path=logo_path)
    if not png_bytes:
        return None

    with Image.open(io.BytesIO(png_bytes)) as img:
        w_px, h_px = img.size

    LOGOS_DIR.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha1(png_bytes).hexdigest()[:8]
    out_name = filename if (filename and filename.lower().endswith(".png")) else f"company_logo_{digest}.png"

    # Prefer saving in assets/logos/, and if copy_next_to_dxf is specified, place alongside DXF too
    stored_path = LOGOS_DIR / out_name
    if not stored_path.exists():
        stored_path.write_bytes(png_bytes)

    if copy_next_to_dxf is not None:
        dxf_dir = Path(copy_next_to_dxf).resolve().parent
        dxf_dir.mkdir(parents=True, exist_ok=True)
        sidecar = dxf_dir / out_name
        sidecar.write_bytes(png_bytes)
        return sidecar, w_px, h_px

    return stored_path, w_px, h_px


def compute_centered_logo_rect(
    box_mm: tuple[float, float, float, float],
    w_px: int,
    h_px: int,
    pad_mm: float = 0.4,
) -> tuple[float, float, float, float]:
    """Compute (x_mm, y_mm, width_mm, height_mm) centered inside box_mm preserving aspect ratio."""
    x0, y0, x1, y1 = box_mm
    avail_w = max(1.0, (x1 - x0) - 2.0 * pad_mm)
    avail_h = max(1.0, (y1 - y0) - 2.0 * pad_mm)

    aspect = max(w_px, 1) / max(h_px, 1)
    if avail_w / avail_h >= aspect:
        draw_h = avail_h
        draw_w = draw_h * aspect
    else:
        draw_w = avail_w
        draw_h = draw_w / aspect

    cx = 0.5 * (x0 + x1)
    cy = 0.5 * (y0 + y1)
    return (cx - draw_w / 2.0, cy - draw_h / 2.0, draw_w, draw_h)
