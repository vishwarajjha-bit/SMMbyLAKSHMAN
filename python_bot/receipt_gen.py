"""Official Verified PNG Photo Receipt + A4 PDF Invoice Generator (Pillow + QR Verification)."""

from __future__ import annotations

import io
import os
import qrcode
from PIL import Image, ImageDraw, ImageFont

import config


def _receipt_safe_text(val: object, max_len: int = 30) -> str:
    s = "" if val is None else str(val)
    s = s.replace("•", "-").replace("—", "-").replace("–", "-")
    cleaned = "".join(ch if (0x20 <= ord(ch) <= 0x7E) else " " for ch in s)
    cleaned = " ".join(cleaned.split()).strip()
    return (cleaned or "Telegram User")[:max_len]


def _resolve_ttf_path(bold: bool = False) -> str | None:
    priority = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
    ]
    for fp in priority:
        if os.path.exists(fp):
            return fp
    for sdir in ("/usr/share/fonts", "/usr/local/share/fonts"):
        if not os.path.isdir(sdir):
            continue
        for root, _, files in os.walk(sdir):
            for fn in sorted(files):
                low = fn.lower()
                if not (low.endswith(".ttf") or low.endswith(".otf")):
                    continue
                if any(skip in low for skip in ("emoji", "symbol", "dingbat", "math")):
                    continue
                is_b = "bold" in low or "bd" in low
                if bold == is_b and "italic" not in low:
                    return os.path.join(root, fn)
    return None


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
) -> tuple[bytes, bytes]:
    """Generate crisp verified PNG receipt and matching PDF invoice bytes."""
    W, H = 900, 1180
    img = Image.new("RGB", (W, H), "#0b0f19")
    draw = ImageDraw.Draw(img)

    reg_ttf = _resolve_ttf_path(False)
    bold_ttf = _resolve_ttf_path(True) or reg_ttf

    def load_f(size: int, bold: bool = False):
        fp = bold_ttf if bold else reg_ttf
        if fp:
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                pass
        try:
            return ImageFont.load_default(size=size)
        except TypeError:
            return ImageFont.load_default()

    f_title = load_f(34, True)
    f_sub = load_f(19, False)
    f_sec = load_f(22, True)
    f_lbl = load_f(22, False)
    f_val = load_f(23, True)
    f_big = load_f(44, True)
    f_foot = load_f(17, False)

    credits_val = coins_credited if coins_credited > 0 else round(amount_inr * max(0.01, coins_per_inr), 2)
    safe_coin = _receipt_safe_text(coin_name, 14)

    # Outer frame & top header banner
    draw.rounded_rectangle([35, 35, W - 35, H - 35], radius=28, fill="#131b2e", outline="#2563eb", width=3)
    draw.rounded_rectangle([38, 38, W - 38, 210], radius=26, fill="#1e3a8a")

    draw.text((75, 68), _receipt_safe_text(f"FAMGATEWAY x {bot_title.upper()}", 30), fill="#ffffff", font=f_title)
    draw.text((75, 118), "OFFICIAL VERIFIED UPI CREDIT RECEIPT (PNG / PDF)", fill="#93c5fd", font=f_sub)
    draw.text((75, 152), "MSME Govt. of India Reg: UDYAM-BR-28-0050000", fill="#bfdbfe", font=f_foot)

    # Optional circular Brand Logo uploaded from Admin Panel
    if logo_enabled and os.path.exists(config.BRAND_LOGO_PATH):
        try:
            logo_raw = Image.open(config.BRAND_LOGO_PATH).convert("RGBA").resize((126, 126), Image.Resampling.LANCZOS)
            mask = Image.new("L", (126, 126), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, 126, 126), fill=255)
            lx, ly = W - 200, 60
            draw.ellipse((lx - 4, ly - 4, lx + 130, ly + 130), fill="#38bdf8")
            img.paste(logo_raw, (lx, ly), mask)
        except Exception:
            pass

    # Verified Emerald Amount + Coins Box
    draw.rounded_rectangle([75, 240, W - 75, 395], radius=20, fill="#064e3b", outline="#10b981", width=2)
    draw.text((105, 258), "PAYMENT STATUS: VERIFIED & CREDITED", fill="#34d399", font=f_sec)
    draw.text((105, 302), f"+{config.fmt_coins(credits_val, safe_coin)}", fill="#ffffff", font=f_big)
    draw.text((W - 355, 300), f"Paid: INR {config.fmt_num(amount_inr)}/-", fill="#6ee7b7", font=f_sec)
    draw.text((W - 355, 336), f"Wallet: {config.fmt_coins(new_balance, safe_coin)}", fill="#a7f3d0", font=f_sub)

    # Invoice verification QR
    qr = qrcode.QRCode(box_size=4, border=2)
    qr.add_data(f"https://famgateway.in/transaction-details.php?id={order_id}&utr={utr}")
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="#0b0f19", back_color="#ffffff").convert("RGB").resize((135, 135))

    rows = [
        ("Receipt / Order ID", _receipt_safe_text(order_id, 30)),
        ("Bank UPI UTR No.", _receipt_safe_text(utr or "VERIFIED_INSTANT", 30)),
        ("Date & Time (IST)", _receipt_safe_text(config.full_date_ist(), 30)),
        ("Customer Name", _receipt_safe_text(user_name, 26)),
        ("Customer TG ID", str(user_id)),
        ("Amount Paid", f"Rs. {config.fmt_num(amount_inr)}/- (0% Fee UPI)"),
        ("Credits Added", f"+{config.fmt_coins(credits_val, safe_coin)}"),
        ("Exchange Rate", f"Rs. 100 = {config.fmt_coins(round(100 * coins_per_inr, 2), safe_coin)}"),
        ("Updated Wallet", config.fmt_coins(new_balance, safe_coin)),
        ("Authorized Owner", _receipt_safe_text(f"@{owner_username} ({super_owner_id})", 34)),
    ]

    y = 425
    for label, val in rows:
        draw.text((80, y), label, fill="#94a3b8", font=f_lbl)
        draw.text((390, y), f":  {val}", fill="#f8fafc", font=f_val)
        y += 48
        draw.line([(80, y - 10), (W - 80, y - 10)], fill="#1e293b", width=1)

    img.paste(qr_img, (W - 225, H - 205))
    draw.text((80, H - 190), "Verified Direct UPI Settlement (0% Fee)", fill="#38bdf8", font=f_sec)
    draw.text((80, H - 155), _receipt_safe_text(f"Issued: {config.log_date_ist()} IST - Support: @{owner_username}", 54), fill="#64748b", font=f_foot)
    draw.text((80, H - 120), "Scan QR on the right to verify invoice authenticity.", fill="#475569", font=f_foot)

    png_bio = io.BytesIO()
    img.save(png_bio, format="PNG")
    pdf_bio = io.BytesIO()
    img.save(pdf_bio, format="PDF", resolution=150.0)
    return png_bio.getvalue(), pdf_bio.getvalue()
