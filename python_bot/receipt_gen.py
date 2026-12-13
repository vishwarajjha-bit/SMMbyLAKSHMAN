"""Crimson Carbon Pro — Official Verified PNG Photo Receipt + PDF Invoice Generator.

Features:
- Matte woven carbon-fiber dark texture + glowing crimson outer rim + racing diagonal accents
- Top-center circular Admin Brand Logo (uploaded from Admin Panel) with crimson-silver halo
- Zero third-party gateway branding — 100% self-branded with your Bot Brand Name
- Overlapping emerald-crimson VERIFIED PAID seal & frosted dark-glass Coins Hero Box
- Dedicated Customer Profile Strip with real Telegram Profile Photo (DP) + exact Profile Name
- 4-Layer Zero-Tofu Multi-Script Unicode Engine (Hindi/Devanagari, Bengali, Tamil, Telugu,
  Gujarati, Punjabi, Kannada, Malayalam, Arabic/Urdu, Russian, CJK, Stylish Math Unicode & Emojis)
  with pure-Python TTF cmap scanning & on-demand Noto font auto-caching (NEVER draws □□□ boxes)
"""

from __future__ import annotations

import io
import os
import struct
from typing import Any
import unicodedata
import urllib.request
import qrcode
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

import config

_FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
_FONT_CMAP_CACHE: dict[str, set[int]] = {}
_SCANNED_FONT_PATHS: list[str] | None = None
_DOWNLOAD_ATTEMPTED: set[str] = set()

# On-demand tiny Google Noto TTFs (auto-cached into python_bot/fonts/ if VPS lacks them)
_SCRIPT_FONT_URLS: dict[str, tuple[str, str]] = {
    "devanagari": (
        "NotoSansDevanagari-Bold.ttf",
        "https://github.com/notofonts/devanagari/raw/main/fonts/NotoSansDevanagari/full/ttf/NotoSansDevanagari-Bold.ttf",
    ),
    "bengali": (
        "NotoSansBengali-Bold.ttf",
        "https://github.com/notofonts/bengali/raw/main/fonts/NotoSansBengali/full/ttf/NotoSansBengali-Bold.ttf",
    ),
    "gujarati": (
        "NotoSansGujarati-Bold.ttf",
        "https://github.com/notofonts/gujarati/raw/main/fonts/NotoSansGujarati/full/ttf/NotoSansGujarati-Bold.ttf",
    ),
    "gurmukhi": (
        "NotoSansGurmukhi-Bold.ttf",
        "https://github.com/notofonts/gurmukhi/raw/main/fonts/NotoSansGurmukhi/full/ttf/NotoSansGurmukhi-Bold.ttf",
    ),
    "tamil": (
        "NotoSansTamil-Bold.ttf",
        "https://github.com/notofonts/tamil/raw/main/fonts/NotoSansTamil/full/ttf/NotoSansTamil-Bold.ttf",
    ),
    "telugu": (
        "NotoSansTelugu-Bold.ttf",
        "https://github.com/notofonts/telugu/raw/main/fonts/NotoSansTelugu/full/ttf/NotoSansTelugu-Bold.ttf",
    ),
    "kannada": (
        "NotoSansKannada-Bold.ttf",
        "https://github.com/notofonts/kannada/raw/main/fonts/NotoSansKannada/full/ttf/NotoSansKannada-Bold.ttf",
    ),
    "malayalam": (
        "NotoSansMalayalam-Bold.ttf",
        "https://github.com/notofonts/malayalam/raw/main/fonts/NotoSansMalayalam/full/ttf/NotoSansMalayalam-Bold.ttf",
    ),
    "arabic": (
        "NotoNaskhArabic-Bold.ttf",
        "https://github.com/notofonts/arabic/raw/main/fonts/NotoNaskhArabic/full/ttf/NotoNaskhArabic-Bold.ttf",
    ),
    "math": (
        "NotoSansMath-Regular.ttf",
        "https://github.com/notofonts/math/raw/main/fonts/NotoSansMath/full/ttf/NotoSansMath-Regular.ttf",
    ),
    "symbols2": (
        "NotoSansSymbols2-Regular.ttf",
        "https://github.com/notofonts/symbols/raw/main/fonts/NotoSansSymbols2/full/ttf/NotoSansSymbols2-Regular.ttf",
    ),
}


def _read_ttf_cmap(path: str) -> set[int]:
    """Pure-Python TrueType/OpenType cmap table parser (formats 4 & 12) — zero external dependencies."""
    if path in _FONT_CMAP_CACHE:
        return _FONT_CMAP_CACHE[path]
    cps: set[int] = set()
    try:
        with open(path, "rb") as f:
            data = f.read()
        if len(data) < 12:
            _FONT_CMAP_CACHE[path] = cps
            return cps
        # Handle TTC collections by reading first font header offset
        hdr_off = 0
        if data[:4] == b"ttcf" and len(data) >= 16:
            hdr_off = struct.unpack(">I", data[12:16])[0]
        if hdr_off + 12 > len(data):
            _FONT_CMAP_CACHE[path] = cps
            return cps
        num_tables = struct.unpack(">H", data[hdr_off + 4 : hdr_off + 6])[0]
        cmap_off = None
        pos = hdr_off + 12
        for _ in range(num_tables):
            if pos + 16 > len(data):
                break
            tag = data[pos : pos + 4]
            off = struct.unpack(">I", data[pos + 8 : pos + 12])[0]
            if tag == b"cmap":
                cmap_off = off
                break
            pos += 16
        if cmap_off is not None and cmap_off + 4 <= len(data):
            sub_count = struct.unpack(">H", data[cmap_off + 2 : cmap_off + 4])[0]
            for i in range(sub_count):
                rec = cmap_off + 4 + i * 8
                if rec + 8 > len(data):
                    break
                sub_rel = struct.unpack(">I", data[rec + 4 : rec + 8])[0]
                sub = cmap_off + sub_rel
                if sub + 4 > len(data):
                    continue
                fmt = struct.unpack(">H", data[sub : sub + 2])[0]
                if fmt == 4 and sub + 14 <= len(data):
                    seg_x2 = struct.unpack(">H", data[sub + 6 : sub + 8])[0]
                    seg_cnt = seg_x2 // 2
                    end_base = sub + 14
                    start_base = end_base + seg_x2 + 2
                    if start_base + seg_x2 <= len(data):
                        for s_idx in range(seg_cnt):
                            ec = struct.unpack(">H", data[end_base + s_idx * 2 : end_base + s_idx * 2 + 2])[0]
                            sc = struct.unpack(">H", data[start_base + s_idx * 2 : start_base + s_idx * 2 + 2])[0]
                            if sc == 0xFFFF and ec == 0xFFFF:
                                continue
                            for cp in range(sc, min(ec + 1, 0xFFFF)):
                                cps.add(cp)
                elif fmt == 12 and sub + 16 <= len(data):
                    n_groups = struct.unpack(">I", data[sub + 12 : sub + 16])[0]
                    g_base = sub + 16
                    for g_idx in range(min(n_groups, 100000)):
                        gp = g_base + g_idx * 12
                        if gp + 12 > len(data):
                            break
                        sc, ec, _sg = struct.unpack(">III", data[gp : gp + 12])
                        if ec - sc > 65536:
                            continue
                        for cp in range(sc, ec + 1):
                            cps.add(cp)
    except Exception:
        pass
    _FONT_CMAP_CACHE[path] = cps
    return cps


def _detect_script_bucket(cp: int) -> str | None:
    if 0x0900 <= cp <= 0x097F:
        return "devanagari"
    if 0x0980 <= cp <= 0x09FF:
        return "bengali"
    if 0x0A00 <= cp <= 0x0A7F:
        return "gurmukhi"
    if 0x0A80 <= cp <= 0x0AFF:
        return "gujarati"
    if 0x0B80 <= cp <= 0x0BFF:
        return "tamil"
    if 0x0C00 <= cp <= 0x0C7F:
        return "telugu"
    if 0x0C80 <= cp <= 0x0CFF:
        return "kannada"
    if 0x0D00 <= cp <= 0x0D7F:
        return "malayalam"
    if 0x0600 <= cp <= 0x06FF or 0x0750 <= cp <= 0x077F or 0xFB50 <= cp <= 0xFDFF:
        return "arabic"
    if 0x1D400 <= cp <= 0x1D7FF:
        return "math"
    if 0x2600 <= cp <= 0x27BF or 0x1F300 <= cp <= 0x1FAFF:
        return "symbols2"
    return None


def _ensure_script_font_cached(bucket: str) -> str | None:
    if bucket not in _SCRIPT_FONT_URLS:
        return None
    fname, url = _SCRIPT_FONT_URLS[bucket]
    target = os.path.join(_FONT_DIR, fname)
    if os.path.exists(target) and os.path.getsize(target) > 4096:
        return target
    if bucket in _DOWNLOAD_ATTEMPTED:
        return None
    _DOWNLOAD_ATTEMPTED.add(bucket)
    try:
        os.makedirs(_FONT_DIR, exist_ok=True)
        req = urllib.request.Request(url, headers={"User-Agent": "SMMReceiptRenderer/1.0"})
        with urllib.request.urlopen(req, timeout=4.0) as resp:
            blob = resp.read()
        if len(blob) > 4096:
            with open(target, "wb") as f:
                f.write(blob)
            global _SCANNED_FONT_PATHS
            _SCANNED_FONT_PATHS = None
            return target
    except Exception:
        pass
    return None


def _discover_all_fonts() -> list[str]:
    global _SCANNED_FONT_PATHS
    if _SCANNED_FONT_PATHS is not None:
        return _SCANNED_FONT_PATHS
    priority_first = [
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansBengali-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansGujarati-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansGurmukhi-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansTamil-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansTelugu-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansKannada-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansMalayalam-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansMath-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansSymbols-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansSymbols2-Regular.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/NirmalaB.ttf",
        "C:/Windows/Fonts/seguisym.ttf",
    ]
    seen: set[str] = set()
    ordered: list[str] = []

    def _add(p: str) -> None:
        if p not in seen and os.path.isfile(p):
            low = os.path.basename(p).lower()
            # Skip bitmap-only NotoColorEmoji for variable sizes (causes FT_Set_Pixel_Sizes error in Pillow)
            if "coloremoji" in low or "applecoloremoji" in low:
                return
            seen.add(p)
            ordered.append(p)

    # Local auto-cached Noto fonts get top priority for their scripts
    if os.path.isdir(_FONT_DIR):
        for fn in sorted(os.listdir(_FONT_DIR)):
            if fn.lower().endswith((".ttf", ".otf")):
                _add(os.path.join(_FONT_DIR, fn))

    for fp in priority_first:
        _add(fp)

    for sdir in ("/usr/share/fonts", "/usr/local/share/fonts"):
        if not os.path.isdir(sdir):
            continue
        for root, _, files in os.walk(sdir):
            for fn in sorted(files):
                low = fn.lower()
                if not low.endswith((".ttf", ".otf", ".ttc")):
                    continue
                if "italic" in low or "mono" in low:
                    continue
                _add(os.path.join(root, fn))

    _SCANNED_FONT_PATHS = ordered
    return ordered


def _resolve_ui_font_path(bold: bool = False) -> str | None:
    candidates = [
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
    ]
    for fp in candidates:
        if os.path.isfile(fp):
            return fp
    all_f = _discover_all_fonts()
    return all_f[0] if all_f else None


def _pick_font_for_char(ch: str, preferred_paths: list[str], prefer_bold: bool) -> str | None:
    cp = ord(ch)
    # Check primary UI fonts first
    for fp in preferred_paths:
        if cp in _read_ttf_cmap(fp):
            return fp
    # Scan all discovered system/cached fonts (preferring bold if requested)
    all_fonts = _discover_all_fonts()
    fallback_match: str | None = None
    for fp in all_fonts:
        if cp in _read_ttf_cmap(fp):
            low = os.path.basename(fp).lower()
            is_bold = ("bold" in low or "semibold" in low or "medium" in low)
            if prefer_bold == is_bold:
                return fp
            if fallback_match is None:
                fallback_match = fp
    if fallback_match:
        return fallback_match
    # On-demand fetch Google Noto script TTF if missing on VPS
    bucket = _detect_script_bucket(cp)
    if bucket:
        cached = _ensure_script_font_cached(bucket)
        if cached and cp in _read_ttf_cmap(cached):
            return cached
    return None


def _segment_unicode_runs(text: str, preferred_paths: list[str], prefer_bold: bool) -> list[tuple[str, str]]:
    """Split any multi-language/styled Unicode string into zero-tofu (run_text, font_path) segments.

    - Keeps Indic matras/combining marks/ZWJ attached to their base font run so Devanagari/Bengali/Arabic shape cleanly.
    - If a rare styled Unicode character has no glyph in any font, falls back via NFKD base letter ONLY for that char.
    - Guarantees ZERO □□□ tofu boxes ever appear on the receipt.
    """
    raw = " ".join(str(text or "").replace("\r", " ").replace("\n", " ").split()).strip()
    if not raw:
        raw = "Telegram User"

    runs: list[tuple[str, str]] = []
    default_fp = preferred_paths[0] if preferred_paths else (_discover_all_fonts()[0] if _discover_all_fonts() else "")

    for ch in raw:
        cp = ord(ch)
        cat = unicodedata.category(ch)
        # Drop invisible variation selectors / bidi formatting controls that can render boxes in some fonts
        if cp in (0xFE0E, 0xFE0F, 0x200E, 0x200F, 0x202A, 0x202B, 0x202C, 0x202D, 0x202E):
            continue
        if ch == " ":
            fp = runs[-1][1] if runs else default_fp
            if runs and runs[-1][1] == fp:
                runs[-1] = (runs[-1][0] + " ", fp)
            else:
                runs.append((" ", fp))
            continue
        # Combining marks / virama / ZWJ stay glued to the preceding font run if supported
        if (cat in ("Mn", "Mc") or cp == 0x200D) and runs:
            prev_fp = runs[-1][1]
            if cp == 0x200D or cp in _read_ttf_cmap(prev_fp):
                runs[-1] = (runs[-1][0] + ch, prev_fp)
                continue

        fp = _pick_font_for_char(ch, preferred_paths, prefer_bold)
        if fp:
            if runs and runs[-1][1] == fp:
                runs[-1] = (runs[-1][0] + ch, fp)
            else:
                runs.append((ch, fp))
            continue

        # Zero-tofu fallback: try NFKD compatibility decomposition (e.g. fancy 𝐋 -> L, 🅻 -> L)
        decomposed = unicodedata.normalize("NFKD", ch)
        for dch in decomposed:
            if unicodedata.category(dch) in ("Mn", "Cf", "Cc"):
                continue
            dfp = _pick_font_for_char(dch, preferred_paths, prefer_bold)
            if dfp:
                if runs and runs[-1][1] == dfp:
                    runs[-1] = (runs[-1][0] + dch, dfp)
                else:
                    runs.append((dch, dfp))
        # If still unrenderable, skip silently instead of drawing a □ box!

    if not runs and default_fp:
        runs = [("Telegram User", default_fp)]
    return runs


def _load_font_cached(cache: dict[tuple[str, int], Any], fp: str, size: int):
    key = (fp, size)
    if key in cache:
        return cache[key]
    try:
        f = ImageFont.truetype(fp, size)
    except Exception:
        try:
            f = ImageFont.load_default(size=size)
        except TypeError:
            f = ImageFont.load_default()
    cache[key] = f
    return f


def _measure_runs(
    draw: ImageDraw.ImageDraw,
    runs: list[tuple[str, str]],
    size: int,
    font_cache: dict[tuple[str, int], Any],
) -> tuple[int, int]:
    total_w = 0.0
    max_h = size
    for seg, fp in runs:
        font = _load_font_cached(font_cache, fp, size)
        try:
            total_w += float(draw.textlength(seg, font=font))
        except Exception:
            bb = draw.textbbox((0, 0), seg, font=font)
            total_w += float(bb[2] - bb[0])
        bb = draw.textbbox((0, 0), seg, font=font)
        max_h = max(max_h, int(bb[3] - bb[1]))
    return int(round(total_w)), max_h


def _draw_unicode_text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    size: int,
    fill: str | tuple[int, int, int, int],
    preferred_paths: list[str],
    font_cache: dict[tuple[str, int], Any],
    prefer_bold: bool = True,
    max_width: int | None = None,
    min_size: int = 18,
    align: str = "left",
) -> int:
    """Draw any-language Unicode text with automatic font fallback, shrinking, and clean ellipsis — ZERO □ boxes."""
    runs = _segment_unicode_runs(text, preferred_paths, prefer_bold)
    cur_size = size
    w, _h = _measure_runs(draw, runs, cur_size, font_cache)

    if max_width and w > max_width:
        while cur_size > min_size and w > max_width:
            cur_size -= 2
            w, _h = _measure_runs(draw, runs, cur_size, font_cache)
        if w > max_width:
            # Trim characters cleanly and append '...'
            plain = "".join(seg for seg, _ in runs)
            while len(plain) > 3:
                plain = plain[:-1].rstrip()
                runs = _segment_unicode_runs(plain + "...", preferred_paths, prefer_bold)
                w, _h = _measure_runs(draw, runs, cur_size, font_cache)
                if w <= max_width:
                    break

    x, y = xy
    if align == "center":
        x = int(x - w / 2)
    elif align == "right":
        x = int(x - w)

    # Align vertically on common baseline so mixed scripts sit cleanly on the same line
    cx = float(x)
    base_y = y + int(cur_size * 0.82)
    for seg, fp in runs:
        font = _load_font_cached(font_cache, fp, cur_size)
        try:
            draw.text((cx, base_y), seg, fill=fill, font=font, anchor="ls")
        except Exception:
            draw.text((cx, y), seg, fill=fill, font=font)
        try:
            cx += float(draw.textlength(seg, font=font))
        except Exception:
            bb = draw.textbbox((0, 0), seg, font=font)
            cx += float(bb[2] - bb[0])
    return int(round(cx - x))


def _ascii_clean(val: object, max_len: int = 34) -> str:
    s = "" if val is None else str(val)
    s = s.replace("•", "-").replace("—", "-").replace("–", "-")
    cleaned = "".join(ch if (0x20 <= ord(ch) <= 0x7E) else " " for ch in s)
    cleaned = " ".join(cleaned.split()).strip()
    return cleaned[:max_len]


def _make_carbon_background(w: int, h: int) -> Image.Image:
    """Create rich matte woven carbon-fiber background pattern."""
    bg = Image.new("RGBA", (w, h), (11, 13, 17, 255))
    tile = Image.new("RGBA", (12, 12), (12, 14, 19, 255))
    td = ImageDraw.Draw(tile)
    # Subtle 2-tone woven carbon micro-cells
    td.rectangle([0, 0, 5, 5], fill=(18, 21, 27, 255))
    td.rectangle([0, 0, 5, 1], fill=(24, 28, 36, 255))
    td.rectangle([6, 6, 11, 11], fill=(18, 21, 27, 255))
    td.rectangle([6, 6, 11, 7], fill=(24, 28, 36, 255))
    td.rectangle([6, 0, 11, 5], fill=(10, 12, 16, 255))
    td.rectangle([0, 6, 5, 11], fill=(10, 12, 16, 255))
    for yy in range(0, h, 12):
        for xx in range(0, w, 12):
            bg.paste(tile, (xx, yy))
    return bg


def _make_circle_avatar(src_img: Image.Image, size: int) -> Image.Image:
    """Center-crop and anti-aliased circular mask an image at 2x resolution."""
    hi = size * 2
    fitted = ImageOps.fit(src_img.convert("RGBA"), (hi, hi), method=Image.Resampling.LANCZOS)
    mask = Image.new("L", (hi, hi), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, hi - 1, hi - 1), fill=255)
    out = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
    out.paste(fitted, (0, 0), mask)
    return out.resize((size, size), Image.Resampling.LANCZOS)


def _draw_default_brand_emblem(size: int) -> Image.Image:
    """Draw a sharp crimson-and-silver geometric shield V emblem when no Admin Brand Logo is uploaded."""
    hi = size * 2
    im = Image.new("RGBA", (hi, hi), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((0, 0, hi - 1, hi - 1), fill=(18, 20, 26, 255))
    # Subtle concentric crimson accent rings
    d.ellipse((14, 14, hi - 15, hi - 15), outline=(220, 38, 38, 220), width=6)
    d.ellipse((30, 30, hi - 31, hi - 31), outline=(148, 163, 184, 140), width=3)
    # Metallic V / Crown shield chevron in center
    cx, cy = hi // 2, hi // 2
    d.polygon(
        [
            (cx - 56, cy - 36),
            (cx, cy + 56),
            (cx + 56, cy - 36),
            (cx + 30, cy - 36),
            (cx, cy + 16),
            (cx - 30, cy - 36),
        ],
        fill=(241, 245, 249, 255),
    )
    d.polygon(
        [
            (cx - 34, cy - 42),
            (cx, cy - 12),
            (cx + 34, cy - 42),
            (cx, cy - 26),
        ],
        fill=(239, 35, 60, 255),
    )
    return im.resize((size, size), Image.Resampling.LANCZOS)


def _draw_initials_avatar(
    name: str,
    size: int,
    preferred_paths: list[str],
    font_cache: dict[tuple[str, int], Any],
) -> Image.Image:
    """Fallback circular avatar with user's exact initial when Telegram DP is hidden."""
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((0, 0, size - 1, size - 1), fill=(35, 16, 22, 255))
    d.ellipse((4, 4, size - 5, size - 5), fill=(48, 18, 26, 255), outline=(239, 35, 60, 140), width=2)
    clean_n = " ".join(str(name or "").split()).strip()
    parts = [p for p in clean_n.split(" ") if p]
    initials = (parts[0][0] + (parts[1][0] if len(parts) > 1 else "")).upper() if parts else "U"
    _draw_unicode_text(
        d,
        (size // 2, int(size * 0.27)),
        initials,
        size=int(size * 0.40),
        fill="#f8fafc",
        preferred_paths=preferred_paths,
        font_cache=font_cache,
        prefer_bold=True,
        max_width=size - 18,
        align="center",
    )
    return im


def generate_receipt_files(
    order_id: str,
    user_id: int,
    user_name: str,
    amount_inr: float,
    utr: str,
    new_balance: float,
    owner_username: str,
    super_owner_id: int,
    logo_enabled: bool = True,
    bot_title: str = config.BOT_NAME,
    coins_credited: float = 0.0,
    coin_name: str = config.DEFAULT_COIN_NAME,
    coins_per_inr: float = config.DEFAULT_COINS_PER_INR,
    user_username: str = "",
    user_photo_bytes: bytes | None = None,
) -> tuple[bytes, bytes]:
    """Generate Crimson Carbon Pro PNG receipt and matching PDF invoice bytes."""
    W, H = 900, 1260
    canvas = Image.new("RGBA", (W, H), (28, 32, 38, 255))

    reg_ttf = _resolve_ui_font_path(False)
    bold_ttf = _resolve_ui_font_path(True) or reg_ttf
    bold_prefs = [p for p in (bold_ttf, reg_ttf) if p]
    reg_prefs = [p for p in (reg_ttf, bold_ttf) if p]
    font_cache: dict[tuple[str, int], Any] = {}

    def ui_font(size: int, bold: bool = False):
        fp = bold_ttf if bold else reg_ttf
        if fp:
            return _load_font_cached(font_cache, fp, size)
        try:
            return ImageFont.load_default(size=size)
        except TypeError:
            return ImageFont.load_default()

    credits_val = coins_credited if coins_credited > 0 else round(amount_inr * max(0.01, coins_per_inr), 2)
    safe_coin = _ascii_clean(coin_name, 14) or "Coins"
    clean_brand = _ascii_clean(bot_title, 26).upper() or "SMM PRIME"
    clean_owner = _ascii_clean(owner_username, 28).lstrip("@") or "support"
    clean_utr = _ascii_clean(utr or "VERIFIED_INSTANT", 28) or "VERIFIED_INSTANT"
    clean_oid = _ascii_clean(order_id, 28)

    # 1. Outer Card Geometry & Soft Crimson Outer Glow
    card_box = [48, 86, W - 48, H - 46]
    glow_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow_layer)
    gd.rounded_rectangle(card_box, radius=32, outline=(239, 35, 60, 200), width=10)
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(radius=14))
    canvas = Image.alpha_composite(canvas, glow_layer)

    # 2. Carbon-Fiber Card Fill + Racing Diagonal Crimson Stripes (clipped inside rounded card)
    carbon = _make_carbon_background(W, H)
    stripe_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(stripe_layer)
    # Two bold diagonal motorsport crimson bars sweeping across top-right -> bottom-left
    sd.polygon([(W - 140, 86), (W - 72, 86), (260, H - 46), (190, H - 46)], fill=(185, 22, 42, 92))
    sd.polygon([(W - 50, 150), (W - 48, 220), (380, H - 46), (326, H - 46)], fill=(153, 18, 36, 72))
    # Subtle top radial crimson vignette glow behind brand logo
    sd.ellipse((W // 2 - 220, 18, W // 2 + 220, 280), fill=(220, 38, 38, 38))
    stripe_layer = stripe_layer.filter(ImageFilter.GaussianBlur(radius=2))
    carbon = Image.alpha_composite(carbon, stripe_layer)

    card_mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(card_mask).rounded_rectangle(card_box, radius=30, fill=255)
    canvas.paste(carbon, (0, 0), card_mask)

    # Crisp crimson outer card border
    draw = ImageDraw.Draw(canvas, "RGBA")
    draw.rounded_rectangle(card_box, radius=30, outline=(239, 35, 60, 255), width=3)

    # 3. Top-Center Circular Admin Brand Logo (Overlapping Top Rim!)
    logo_size = 132
    lx = W // 2 - logo_size // 2
    ly = 22
    logo_glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    lgd = ImageDraw.Draw(logo_glow)
    lgd.ellipse((lx - 10, ly - 10, lx + logo_size + 10, ly + logo_size + 10), fill=(239, 35, 60, 175))
    logo_glow = logo_glow.filter(ImageFilter.GaussianBlur(radius=12))
    canvas = Image.alpha_composite(canvas, logo_glow)
    draw = ImageDraw.Draw(canvas, "RGBA")

    # Crimson + Metallic Silver double ring around logo
    draw.ellipse((lx - 8, ly - 8, lx + logo_size + 8, ly + logo_size + 8), fill=(239, 35, 60, 255))
    draw.ellipse((lx - 3, ly - 3, lx + logo_size + 3, ly + logo_size + 3), fill=(203, 213, 225, 255))
    draw.ellipse((lx, ly, lx + logo_size, ly + logo_size), fill=(15, 17, 23, 255))

    brand_avatar: Image.Image | None = None
    if logo_enabled and os.path.exists(config.BRAND_LOGO_PATH):
        try:
            with Image.open(config.BRAND_LOGO_PATH) as raw_logo:
                brand_avatar = _make_circle_avatar(raw_logo, logo_size - 4)
        except Exception:
            brand_avatar = None
    if brand_avatar is None:
        brand_avatar = _draw_default_brand_emblem(logo_size - 4)
    canvas.paste(brand_avatar, (lx + 2, ly + 2), brand_avatar)

    # 4. Self-Branded Header Title & Subtitle (100% self-branded)
    draw = ImageDraw.Draw(canvas, "RGBA")
    _draw_unicode_text(
        draw,
        (W // 2, 178),
        clean_brand,
        size=46,
        fill="#ffffff",
        preferred_paths=bold_prefs,
        font_cache=font_cache,
        prefer_bold=True,
        max_width=W - 150,
        min_size=28,
        align="center",
    )
    draw.text(
        (W // 2, 238),
        "OFFICIAL VERIFIED PAYMENT RECEIPT",
        fill=(180, 190, 205, 255),
        font=ui_font(20, False),
        anchor="mt",
    )

    # 5. Dark-Glass Coins Hero Box
    hero_box = [82, 316, W - 82, 548]
    draw.rounded_rectangle(hero_box, radius=22, fill=(19, 22, 30, 235), outline=(148, 163, 184, 72), width=2)
    # Subtle glass top specular highlight
    draw.line([(106, 318), (W - 106, 318)], fill=(255, 255, 255, 55), width=2)

    # Overlapping Emerald-Crimson VERIFIED PAID Shield Badge at top center of Hero Box
    bx1, by1, bx2, by2 = W // 2 - 96, 286, W // 2 + 96, 354
    badge_glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bgd = ImageDraw.Draw(badge_glow)
    bgd.rounded_rectangle([bx1 - 2, by1 - 2, bx2 + 2, by2 + 2], radius=18, outline=(239, 35, 60, 210), width=6)
    bgd.ellipse((W // 2 - 36, by1 - 20, W // 2 + 36, by1 + 28), fill=(239, 35, 60, 180))
    badge_glow = badge_glow.filter(ImageFilter.GaussianBlur(radius=7))
    canvas = Image.alpha_composite(canvas, badge_glow)
    draw = ImageDraw.Draw(canvas, "RGBA")

    # Top notch circle + pill body
    draw.ellipse((W // 2 - 32, by1 - 18, W // 2 + 32, by1 + 32), fill=(16, 24, 24, 255), outline=(239, 35, 60, 255), width=3)
    draw.rounded_rectangle([bx1, by1, bx2, by2], radius=16, fill=(16, 22, 24, 255), outline=(239, 35, 60, 255), width=3)
    # Cover internal seam between top circle and pill
    draw.rectangle([W // 2 - 26, by1 + 1, W // 2 + 26, by1 + 16], fill=(16, 22, 24, 255))
    # Crisp emerald vector checkmark inside top notch
    cx_m = W // 2
    draw.line([(cx_m - 12, by1 + 2), (cx_m - 3, by1 + 11), (cx_m + 14, by1 - 8)], fill=(34, 197, 94, 255), width=5)
    draw.text((W // 2, by1 + 16), "VERIFIED", fill=(34, 197, 94, 255), font=ui_font(22, True), anchor="mt")
    draw.text((W // 2, by1 + 44), "PAID", fill="#ffffff", font=ui_font(16, True), anchor="mt")

    # Hero Coins + Paid INR + Wallet Balance
    coins_headline = f"+{config.fmt_coins(credits_val, safe_coin).upper()}"
    _draw_unicode_text(
        draw,
        (W // 2, 376),
        coins_headline,
        size=58,
        fill="#ffffff",
        preferred_paths=bold_prefs,
        font_cache=font_cache,
        prefer_bold=True,
        max_width=W - 220,
        min_size=34,
        align="center",
    )

    # Split-color Paid line: Crimson "Rs. 100.00" + White " Paid (0% Fee UPI)"
    f_paid = ui_font(25, True)
    f_paid_reg = ui_font(25, False)
    paid_left = f"Rs. {config.fmt_num(amount_inr)}"
    paid_right = " Paid (0% Fee UPI)"
    w_left = float(draw.textlength(paid_left, font=f_paid))
    w_right = float(draw.textlength(paid_right, font=f_paid_reg))
    px = (W - (w_left + w_right)) / 2
    draw.text((px, 456), paid_left, fill=(244, 63, 94, 255), font=f_paid)
    draw.text((px + w_left, 456), paid_right, fill=(241, 245, 249, 255), font=f_paid_reg)

    draw.text(
        (W // 2, 498),
        f"Wallet Balance: {config.fmt_coins(new_balance, safe_coin)}",
        fill=(52, 211, 153, 255),
        font=ui_font(23, False),
        anchor="mt",
    )

    # 6. Dedicated Customer Profile Strip (Real Telegram DP + Exact Multi-Script Name + TG ID)
    prof_box = [82, 578, W - 82, 718]
    draw.rounded_rectangle(prof_box, radius=20, fill=(18, 21, 28, 238), outline=(148, 163, 184, 70), width=2)

    dp_size = 98
    dp_x, dp_y = 108, 599
    # Crimson ring around Customer Profile Photo
    draw.ellipse((dp_x - 5, dp_y - 5, dp_x + dp_size + 5, dp_y + dp_size + 5), fill=(239, 35, 60, 255))
    draw.ellipse((dp_x - 1, dp_y - 1, dp_x + dp_size + 1, dp_y + dp_size + 1), fill=(15, 17, 23, 255))

    cust_avatar: Image.Image | None = None
    if user_photo_bytes:
        try:
            with Image.open(io.BytesIO(user_photo_bytes)) as raw_dp:
                cust_avatar = _make_circle_avatar(raw_dp, dp_size)
        except Exception:
            cust_avatar = None
    if cust_avatar is None:
        cust_avatar = _draw_initials_avatar(user_name, dp_size, bold_prefs, font_cache)
    canvas.paste(cust_avatar, (dp_x, dp_y), cust_avatar)

    draw = ImageDraw.Draw(canvas, "RGBA")
    # Exact Customer Profile Name as-is (Hindi / Regional / Stylish Unicode / Emojis — ZERO boxes!)
    raw_display_name = str(user_name or "").strip() or "Telegram User"
    _draw_unicode_text(
        draw,
        (232, 608),
        raw_display_name,
        size=34,
        fill="#ffffff",
        preferred_paths=bold_prefs,
        font_cache=font_cache,
        prefer_bold=True,
        max_width=370,
        min_size=22,
        align="left",
    )

    clean_u = _ascii_clean(user_username, 28).lstrip("@")
    sub_handle = f"@{clean_u}" if clean_u else "Verified Customer"
    draw.text((232, 660), sub_handle, fill=(148, 163, 184, 255), font=ui_font(22, False))

    # Right-side TG ID column
    draw.text((W - 112, 614), "TG ID", fill=(148, 163, 184, 255), font=ui_font(20, False), anchor="rt")
    draw.text((W - 112, 646), str(user_id), fill="#f8fafc", font=ui_font(24, True), anchor="rt")

    # 7. High-Contrast Crimson-Lined Invoice Ledger + Verification QR Code
    ledger_rows = [
        ("Receipt ID", clean_oid),
        ("Bank UPI UTR", clean_utr),
        ("Date & Time IST", _ascii_clean(config.full_date_ist(), 28)),
        ("Exchange Rate", f"Rs. 100 = {config.fmt_coins(round(100 * coins_per_inr, 2), safe_coin)}"),
        ("Authorized Owner", f"@{clean_owner}"),
    ]

    ly_row = 758
    row_step = 74
    f_l_lbl = ui_font(23, False)
    f_l_val = ui_font(23, True)

    # Top crimson accent hairline above ledger
    draw.line([(82, ly_row - 16), (W - 82, ly_row - 16)], fill=(239, 35, 60, 150), width=2)
    for idx, (label, val) in enumerate(ledger_rows):
        # Bottom two rows stop cleanly left of QR box so zero overlap ever happens
        line_right = (W - 266) if idx >= 3 else (W - 82)
        val_max_w = (line_right - 355)
        draw.text((98, ly_row + 12), label, fill=(203, 213, 225, 255), font=f_l_lbl)
        _draw_unicode_text(
            draw,
            (350, ly_row + 10),
            val,
            size=23,
            fill="#ffffff",
            preferred_paths=bold_prefs,
            font_cache=font_cache,
            prefer_bold=True,
            max_width=max(180, val_max_w),
            min_size=17,
            align="left",
        )
        ly_row += row_step
        draw.line([(82, ly_row - 16), (line_right, ly_row - 16)], fill=(239, 35, 60, 115), width=2)

    # 8. Crimson-Framed Verification QR Code (Bottom Right — clean self-branded verification payload)
    qr = qrcode.QRCode(box_size=5, border=2)
    qr.add_data(
        f"VERIFIED RECEIPT | {clean_brand} | ID: {clean_oid} | UTR: {clean_utr} | "
        f"PAID: Rs.{config.fmt_num(amount_inr)} | CREDITED: +{config.fmt_coins(credits_val, safe_coin)} | TG: {user_id}"
    )
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="#111318", back_color="#ffffff").convert("RGBA").resize((144, 144), Image.Resampling.NEAREST)

    qx, qy = W - 238, H - 252
    qr_glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    qgd = ImageDraw.Draw(qr_glow)
    qgd.rounded_rectangle([qx - 10, qy - 10, qx + 154, qy + 154], radius=18, outline=(239, 35, 60, 210), width=6)
    qr_glow = qr_glow.filter(ImageFilter.GaussianBlur(radius=8))
    canvas = Image.alpha_composite(canvas, qr_glow)
    draw = ImageDraw.Draw(canvas, "RGBA")

    draw.rounded_rectangle([qx - 8, qy - 8, qx + 152, qy + 152], radius=16, fill=(255, 255, 255, 255), outline=(239, 35, 60, 255), width=4)
    canvas.paste(qr_img, (qx, qy), qr_img)

    # 9. Clean Self-Branded Footer
    draw = ImageDraw.Draw(canvas, "RGBA")
    draw.text(
        (98, H - 106),
        f"Support: @{clean_owner}  |  ID: {super_owner_id}",
        fill=(148, 163, 184, 255),
        font=ui_font(17, False),
    )
    draw.text(
        (W - 82, H - 106),
        "Verified Instant UPI Settlement",
        fill=(180, 190, 205, 255),
        font=ui_font(17, False),
        anchor="rt",
    )

    rgb_img = canvas.convert("RGB")
    png_bio = io.BytesIO()
    rgb_img.save(png_bio, format="PNG", optimize=True)
    pdf_bio = io.BytesIO()
    rgb_img.save(pdf_bio, format="PDF", resolution=150.0)
    return png_bio.getvalue(), pdf_bio.getvalue()
