"""Loader for core/cad_style_profile.json (extracted from BẢN VẼ MẪU.dwg & TDIC-plot.ctb)."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

STYLE_PROFILE_PATH = Path(__file__).resolve().parent / "cad_style_profile.json"


@lru_cache(maxsize=1)
def load_cad_style_profile() -> dict[str, Any]:
    """Đọc cấu hình chuẩn trình bày CAD từ core/cad_style_profile.json."""
    return json.loads(STYLE_PROFILE_PATH.read_text(encoding="utf-8"))
