#!/usr/bin/env python3
"""
Humaira Store Content Studio (100% gratis, tanpa API berbayar / watermark).

Memproduksi konten visual original untuk menaikkan visitor & engagement:
1) Poster produk vertikal 9:16 (1080x1920 JPG) — tanpa garis hitam di TikTok/Reels/Story.
2) Kartu edukasi/tips (1080x1350 JPG) — konten ringan pengundang save & kunjungan profil.
3) Video promo pendek 9:16 (1080x1920 MP4, ~9 detik, H.264) dengan transisi halus & CTA.
"""

import io
import os
import re
import shutil
import subprocess
import tempfile
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

FONT_CANDIDATES_BOLD = [
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
]
FONT_CANDIDATES_REGULAR = [
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
]
FONT_CANDIDATES_SERIF = [
    "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
]

# Palet boutique muslim fashion (hangat, elegan, kontras tinggi)
BG_TOP = (255, 249, 245)
BG_MID = (247, 233, 230)
BG_BOTTOM = (236, 214, 211)
INK_DARK = (59, 36, 39)
INK_MUTED = (118, 86, 90)
ACCENT = (181, 91, 110)
ACCENT_SOFT = (243, 220, 225)
WHITE = (255, 255, 255)


def _load_font(candidates: list[str], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _make_gradient_bg(w: int, h: int) -> Image.Image:
    base = Image.new("RGB", (w, h), BG_TOP)
    draw = ImageDraw.Draw(base)
    mid = int(h * 0.55)
    for y in range(h):
        if y <= mid:
            t = y / max(mid, 1)
            c = tuple(int(BG_TOP[i] + (BG_MID[i] - BG_TOP[i]) * t) for i in range(3))
        else:
            t = (y - mid) / max(h - mid, 1)
            c = tuple(int(BG_MID[i] + (BG_BOTTOM[i] - BG_MID[i]) * t) for i in range(3))
        draw.line([(0, y), (w, y)], fill=c)

    # Lingkaran dekoratif halus di sudut untuk nuansa editorial
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.ellipse([-160, -140, 380, 400], fill=(255, 255, 255, 95))
    od.ellipse([w - 360, h - 420, w + 200, h + 160], fill=(181, 91, 110, 26))
    return Image.alpha_composite(base.convert("RGBA"), overlay).convert("RGB")


def _draw_centered_text(
    draw: ImageDraw.ImageDraw,
    y: int,
    text: str,
    font: ImageFont.ImageFont,
    fill: tuple[int, int, int],
    width: int,
) -> int:
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.text(((width - tw) // 2, y), text, font=font, fill=fill)
    return th


def _draw_pill(
    draw: ImageDraw.ImageDraw,
    cx: int,
    y: int,
    text: str,
    font: ImageFont.ImageFont,
    bg: tuple[int, int, int],
    fg: tuple[int, int, int],
    pad_x: int = 34,
    pad_y: int = 16,
    outline: tuple[int, int, int] | None = None,
) -> int:
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    x0 = cx - tw // 2 - pad_x
    x1 = cx + tw // 2 + pad_x
    y1 = y + th + pad_y * 2
    radius = (y1 - y) // 2
    draw.rounded_rectangle([x0, y, x1, y1], radius=radius, fill=bg, outline=outline, width=2 if outline else 0)
    draw.text((cx - tw // 2, y + pad_y - bbox[1]), text, font=font, fill=fg)
    return y1


def _paste_rounded_card(canvas: Image.Image, photo: Image.Image, box: tuple[int, int, int, int], radius: int = 36) -> None:
    x0, y0, x1, y1 = box
    bw, bh = x1 - x0, y1 - y0

    # Bayangan lembut
    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.rounded_rectangle([x0 + 4, y0 + 18, x1 + 4, y1 + 22], radius=radius, fill=(59, 36, 39, 42))
    shadow = shadow.filter(ImageFilter.GaussianBlur(18))
    canvas.paste(Image.alpha_composite(canvas.convert("RGBA"), shadow).convert("RGB"))

    # Kartu putih dengan padding tipis agar produk utuh tanpa terpotong
    card = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    cd = ImageDraw.Draw(card)
    cd.rounded_rectangle([0, 0, bw, bh], radius=radius, fill=WHITE)

    inner_pad = 18
    fitted = ImageOps.contain(photo, (bw - inner_pad * 2, bh - inner_pad * 2), method=Image.Resampling.LANCZOS)
    px = (bw - fitted.width) // 2
    py = (bh - fitted.height) // 2
    card.paste(fitted, (px, py))

    # Mask sudut membulat
    mask = Image.new("L", (bw, bh), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle([0, 0, bw, bh], radius=radius, fill=255)
    canvas.paste(card.convert("RGB"), (x0, y0), mask)


def _clean_display_title(raw_title: str) -> str:
    t = re.sub(r"[—–-]\s*(?:mulai\s+)?Rp[\s\d.,]+.*$", "", raw_title, flags=re.IGNORECASE)
    t = re.sub(r"[\U00010000-\U0010ffff\u2600-\u27bf\ufe0f]+", "", t)
    t = re.sub(r"\s+by\s+\S+", "", t, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", t).strip().upper()


def generate_product_poster(
    product_image_path: Path,
    title: str,
    price: str,
    colors_summary: str,
    out_path: Path,
    badge: str = "READY STOK • NEW ARRIVAL",
    store_name: str = "HUMAIRA STORE",
    tiktok_handle: str = "@humairastore06",
    admin_wa: str = "081342625488",
    cta_text: str = "CEK KERANJANG KUNING / SHOWCASE",
    footer_text: str = "",
    size: tuple[int, int] = (1080, 1920),
) -> Path:
    """Buat poster vertikal 9:16 siap upload TikTok/Reels/Story tanpa garis hitam."""
    w, h = size
    canvas = _make_gradient_bg(w, h)
    draw = ImageDraw.Draw(canvas)

    f_brand = _load_font(FONT_CANDIDATES_BOLD, 30)
    f_handle = _load_font(FONT_CANDIDATES_REGULAR, 24)
    f_badge = _load_font(FONT_CANDIDATES_BOLD, 24)
    f_title = _load_font(FONT_CANDIDATES_SERIF, 62)
    f_price = _load_font(FONT_CANDIDATES_BOLD, 44)
    f_sub = _load_font(FONT_CANDIDATES_REGULAR, 30)
    f_cta = _load_font(FONT_CANDIDATES_BOLD, 32)
    f_wa = _load_font(FONT_CANDIDATES_REGULAR, 26)

    # Header merek
    y = 78
    _draw_centered_text(draw, y, store_name, f_brand, INK_DARK, w)
    y += 42
    if tiktok_handle.strip():
        _draw_centered_text(draw, y, tiktok_handle, f_handle, INK_MUTED, w)
    y += 58

    # Badge aksen
    y = _draw_pill(draw, w // 2, y, badge, f_badge, ACCENT_SOFT, ACCENT, pad_x=30, pad_y=12)
    y += 32

    # Judul produk (maks 2 baris rapi)
    clean_title = _clean_display_title(title)
    wrapped = textwrap.wrap(clean_title, width=20)[:2]
    for line in wrapped:
        th = _draw_centered_text(draw, y, line, f_title, INK_DARK, w)
        y += th + 14
    y += 20

    # Kartu foto produk utama (tidak terpotong)
    card_top = max(y, 390)
    card_size = 940
    card_h = min(card_size, h - card_top - 420)
    card_x0 = (w - card_size) // 2
    photo = ImageOps.exif_transpose(Image.open(product_image_path)).convert("RGB")
    _paste_rounded_card(canvas, photo, (card_x0, card_top, card_x0 + card_size, card_top + card_h), radius=38)

    # Harga & ringkasan warna di bawah kartu
    y = card_top + card_h + 44
    if price.strip():
        y = _draw_pill(draw, w // 2, y, price.strip(), f_price, ACCENT, WHITE, pad_x=48, pad_y=16)
        y += 26
    if colors_summary.strip():
        for ln in textwrap.wrap(colors_summary.strip(), width=40)[:2]:
            th = _draw_centered_text(draw, y, ln, f_sub, INK_DARK, w)
            y += th + 10

    # CTA footer kuat
    cta_y = h - 220
    cta_y = _draw_pill(
        draw, w // 2, cta_y, cta_text, f_cta, INK_DARK, WHITE, pad_x=42, pad_y=18
    )
    resolved_footer = footer_text.strip() or (f"Order cepat via WA Admin: {admin_wa.strip()}" if admin_wa.strip() else "")
    if resolved_footer:
        _draw_centered_text(draw, cta_y + 24, resolved_footer, f_wa, INK_MUTED, w)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="JPEG", quality=92, optimize=True)
    return out_path


def generate_cta_frame(
    headline: str,
    bullets: list[str],
    out_path: Path,
    store_name: str = "HUMAIRA STORE",
    tiktok_handle: str = "@humairastore06",
    admin_wa: str = "081342625488",
    cta_button_text: str = "FOLLOW & CEK SHOWCASE",
    size: tuple[int, int] = (1080, 1920),
) -> Path:
    """Kartu penutup CTA untuk akhir video promo 9:16."""
    w, h = size
    canvas = _make_gradient_bg(w, h)
    draw = ImageDraw.Draw(canvas)

    f_brand = _load_font(FONT_CANDIDATES_BOLD, 34)
    f_title = _load_font(FONT_CANDIDATES_SERIF, 72)
    f_item = _load_font(FONT_CANDIDATES_REGULAR, 36)
    f_cta = _load_font(FONT_CANDIDATES_BOLD, 36)
    f_wa = _load_font(FONT_CANDIDATES_BOLD, 30)

    y = 380
    _draw_centered_text(draw, y, store_name, f_brand, ACCENT, w)
    y += 96
    for ln in textwrap.wrap(headline, width=16)[:3]:
        th = _draw_centered_text(draw, y, ln, f_title, INK_DARK, w)
        y += th + 18

    y += 68
    card_x0, card_x1 = 100, w - 100
    card_h = max(280, len(bullets) * 92 + 80)
    draw.rounded_rectangle([card_x0, y, card_x1, y + card_h], radius=38, fill=WHITE)
    by = y + 54
    for b in bullets[:4]:
        cx, cy, r = card_x0 + 68, by + 20, 18
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=ACCENT_SOFT)
        draw.line([(cx - 8, cy + 1), (cx - 2, cy + 8), (cx + 9, cy - 6)], fill=ACCENT, width=4)
        draw.text((card_x0 + 106, by), b, font=f_item, fill=INK_DARK)
        by += 88

    y_btn = y + card_h + 90
    y_btn = _draw_pill(draw, w // 2, y_btn, cta_button_text, f_cta, ACCENT, WHITE, pad_x=52, pad_y=22)
    meta_parts = [p for p in (tiktok_handle.strip(), f"WA {admin_wa.strip()}" if admin_wa.strip() else "") if p]
    if meta_parts:
        _draw_centered_text(draw, y_btn + 34, "  •  ".join(meta_parts), f_wa, INK_DARK, w)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="JPEG", quality=92, optimize=True)
    return out_path


def generate_tip_card(
    category_tag: str,
    headline: str,
    tips: list[tuple[str, str]],
    out_path: Path,
    store_name: str = "HUMAIRA STORE",
    footer_cta: str = "Simpan postingan ini & cek koleksi di Showcase!",
    size: tuple[int, int] = (1080, 1350),
) -> Path:
    """Kartu edukasi/tips (4:5) untuk menaikkan save, share, dan kunjungan profil."""
    w, h = size
    canvas = _make_gradient_bg(w, h)
    draw = ImageDraw.Draw(canvas)

    f_tag = _load_font(FONT_CANDIDATES_BOLD, 24)
    f_title = _load_font(FONT_CANDIDATES_SERIF, 58)
    f_num = _load_font(FONT_CANDIDATES_BOLD, 34)
    f_head = _load_font(FONT_CANDIDATES_BOLD, 32)
    f_desc = _load_font(FONT_CANDIDATES_REGULAR, 26)
    f_cta = _load_font(FONT_CANDIDATES_BOLD, 26)
    f_brand = _load_font(FONT_CANDIDATES_REGULAR, 24)

    y = 76
    y = _draw_pill(draw, w // 2, y, category_tag, f_tag, ACCENT_SOFT, ACCENT, pad_x=28, pad_y=12)
    y += 40
    for ln in textwrap.wrap(headline, width=22)[:3]:
        th = _draw_centered_text(draw, y, ln, f_title, INK_DARK, w)
        y += th + 14

    y += 48
    margin_x = 84
    for idx, (t_head, t_desc) in enumerate(tips[:3], start=1):
        box_h = 186
        draw.rounded_rectangle([margin_x, y, w - margin_x, y + box_h], radius=28, fill=WHITE)
        # Lingkaran nomor
        cx, cy, r = margin_x + 58, y + box_h // 2, 34
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=ACCENT)
        nb = draw.textbbox((0, 0), str(idx), font=f_num)
        draw.text((cx - (nb[2] - nb[0]) // 2, cy - (nb[3] - nb[1]) // 2 - nb[1]), str(idx), font=f_num, fill=WHITE)

        tx = margin_x + 120
        draw.text((tx, y + 34), t_head, font=f_head, fill=INK_DARK)
        dy = y + 84
        for dl in textwrap.wrap(t_desc, width=40)[:2]:
            draw.text((tx, dy), dl, font=f_desc, fill=INK_MUTED)
            dy += 34
        y += box_h + 26

    _draw_pill(draw, w // 2, h - 160, footer_cta, f_cta, INK_DARK, WHITE, pad_x=34, pad_y=15)
    _draw_centered_text(draw, h - 78, store_name, f_brand, INK_MUTED, w)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="JPEG", quality=92, optimize=True)
    return out_path


def generate_promo_video(
    poster_path: Path,
    product_image_path: Path,
    title: str,
    price: str,
    colors_list: list[str],
    out_mp4: Path,
    duration_per_scene: float = 3.2,
    store_name: str = "HUMAIRA STORE",
    tiktok_handle: str = "@humairastore06",
    admin_wa: str = "081342625488",
    checkout_bullet: str = "Checkout di keranjang kuning",
    cta_button_text: str = "FOLLOW & CEK SHOWCASE",
) -> Path:
    """
    Render video promo 9:16 (1080x1920 MP4, H.264) ~8.6 detik dengan Ken Burns zoom & xfade halus.
    Tanpa musik berhak cipta agar aman dari mute TikTok/IG/FB.
    """
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg belum terpasang.")

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        s1 = tmp / "s1.jpg"
        shutil.copy2(poster_path, s1)

        s2 = tmp / "s2.jpg"
        bg2 = _make_gradient_bg(1080, 1920)
        d2 = ImageDraw.Draw(bg2)
        _draw_pill(d2, 540, 130, "DETAIL PRODUK & WARNA", _load_font(FONT_CANDIDATES_BOLD, 28), ACCENT, WHITE, 36, 14)
        photo = ImageOps.exif_transpose(Image.open(product_image_path)).convert("RGB")
        _paste_rounded_card(bg2, photo, (60, 260, 1020, 1420), radius=40)
        f_col = _load_font(FONT_CANDIDATES_BOLD, 34)
        col_text = " • ".join(colors_list[:4]) if colors_list else "Ready berbagai warna pilihan"
        for i, ln in enumerate(textwrap.wrap(col_text, width=32)[:2]):
            _draw_centered_text(d2, 1485 + i * 48, ln, f_col, INK_DARK, 1080)
        if price.strip():
            _draw_pill(d2, 540, 1620, price.strip(), _load_font(FONT_CANDIDATES_BOLD, 42), INK_DARK, WHITE, 48, 16)
        bg2.save(s2, format="JPEG", quality=92)

        s3 = tmp / "s3.jpg"
        clean_title = _clean_display_title(title)
        bullets = [
            "Stok ready & warna lengkap",
            f"Harga {price.strip()}" if price.strip() else "Harga ramah & kualitas butik",
            checkout_bullet,
            "Bantuan order via WA Admin",
        ]
        generate_cta_frame(
            f"SUKA {clean_title}?",
            bullets,
            s3,
            store_name=store_name,
            tiktok_handle=tiktok_handle,
            admin_wa=admin_wa,
            cta_button_text=cta_button_text,
        )

        fade = 0.5
        d = duration_per_scene
        frames = int(d * 30)
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(s1),
            "-i", str(s2),
            "-i", str(s3),
            "-filter_complex",
            (
                f"[0:v]scale=1080:1920,zoompan=z='min(zoom+0.0009,1.08)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1080x1920:fps=30,format=yuv420p,settb=AVTB[v0];"
                f"[1:v]scale=1080:1920,zoompan=z='min(zoom+0.0011,1.10)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1080x1920:fps=30,format=yuv420p,settb=AVTB[v1];"
                f"[2:v]scale=1080:1920,zoompan=z='min(zoom+0.0007,1.06)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1080x1920:fps=30,format=yuv420p,settb=AVTB[v2];"
                f"[v0][v1]xfade=transition=fade:duration={fade}:offset={d - fade:.2f}[v01];"
                f"[v01][v2]xfade=transition=fade:duration={fade}:offset={2 * (d - fade):.2f}[vout]"
            ),
            "-map", "[vout]",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "24",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            str(out_mp4),
        ]
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(cmd, check=True)
    return out_mp4


def extract_color_names(text: str, limit: int = 4) -> list[str]:
    """Ekstrak nama warna dari baris stok (contoh: '• Lavender: 96 pcs')."""
    names: list[str] = []
    for ln in (text or "").splitlines():
        m = re.match(r"^[•\-\*]\s*([A-Za-z][A-Za-z\s/-]{1,22}?)\s*:\s*\d+", ln.strip())
        if m:
            cname = m.group(1).strip().title()
            if cname not in names:
                names.append(cname)
        if len(names) >= limit:
            break
    return names


TIPS_LIBRARY: list[dict] = [
    {
        "slug": "warna-mukena-wajah-cerah",
        "tag": "TIPS HUMAIRA • EDUKASI",
        "headline": "3 Warna Mukena yang Bikin Wajah Terlihat Cerah",
        "tips": [
            ("Lavender & Pastel Lembut", "Bikin rona wajah tampak segar dan manis tanpa terlihat mencolok."),
            ("Creamy / Broken White", "Memberi kesan bersih, tenang, dan cocok untuk segala usia."),
            ("Mahogany / Taupe Hangat", "Elegan untuk kulit sawo matang hingga kuning langsat."),
        ],
    },
    {
        "slug": "pilih-gamis-harian-adem",
        "tag": "TIPS HUMAIRA • BAHAN",
        "headline": "3 Cara Memilih Gamis Harian yang Adem & Nyaman",
        "tips": [
            ("Pilih Serat Ringan", "Rayon viscose atau katun adem menyerap keringat untuk aktivitas rumah."),
            ("Perhatikan Lingkar Lengan", "Model lengan berkaret memudahkan wudhu tanpa perlu menggulung tinggi."),
            ("Cek Panjang & Potongan", "Potongan A-line longgar memberi ruang gerak lega sepanjang hari."),
        ],
    },
    {
        "slug": "merawat-mukena-awet",
        "tag": "TIPS HUMAIRA • PERAWATAN",
        "headline": "3 Tips Merawat Mukena Biar Lembut & Tidak Pudar",
        "tips": [
            ("Cuci Lembut Air Dingin", "Gunakan deterjen cair lembut dan hindari pemutih keras."),
            ("Jemur di Tempat Teduh", "Menghindari matahari langsung menjaga warna pastel tetap cerah."),
            ("Lipat di Kantong Khusus", "Simpan di pouch bersih agar renda dan bordir tetap rapi."),
        ],
    },
    {
        "slug": "checklist-mukena-travel",
        "tag": "TIPS HUMAIRA • TRAVEL",
        "headline": "3 Kriteria Mukena Travel Wajib Punya di Tas",
        "tips": [
            ("Ringan & Ringkas", "Ukuran pouch kecil agar mudah masuk tas harian maupun koper."),
            ("Bahan Tidak Mudah Kusut", "Tetap rapi saat langsung dipakai sholat di perjalanan."),
            ("Penutup Dagu Nyaman", "Karet wajah lembut dan tidak meninggalkan bekas di pipi."),
        ],
    },
    {
        "slug": "padu-padan-hijab-netral",
        "tag": "TIPS HUMAIRA • STYLE",
        "headline": "3 Warna Hijab Netral Penyelamat Semua Outfit",
        "tips": [
            ("Milo & Coksu", "Cocok dipadukan dengan dress motif bunga maupun polos terang."),
            ("Charcoal / Abu Tua", "Bikin tampilan terlihat lebih ramping, modern, dan rapi."),
            ("Navy Klasik", "Alternatif hitam yang tetap lembut di kamera dan wajah."),
        ],
    },
    {
        "slug": "tips-belanja-online-baju",
        "tag": "TIPS HUMAIRA • BELANJA",
        "headline": "3 Hal Wajib Dicek Sebelum Checkout Gamis Online",
        "tips": [
            ("Ukur Lingkar Dada (LD)", "Bandingkan dengan baju ternyaman di lemari, bukan ukuran huruf saja."),
            ("Cek Panjang Badan (PB)", "Sesuaikan dengan tinggi badan dan sepatu yang biasa dipakai."),
            ("Tanya Stok Warna Dulu", "Pastikan warna favorit masih ready agar pengiriman lebih cepat."),
        ],
    },
    {
        "slug": "tampil-rapi-dirumah",
        "tag": "TIPS HUMAIRA • DAILY",
        "headline": "3 Alasan Home Dress Cantik Bikin Semangat di Rumah",
        "tips": [
            ("Nyaman Seharian", "Bahan jatuh & adem membuat aktivitas rumah terasa lebih ringan."),
            ("Siap Terima Tamu", "Tidak perlu buru-buru ganti baju saat ada kurir atau kerabat datang."),
            ("Foto Harian Makin Rapi", "Motif lembut enak dipandang dan menambah rasa percaya diri."),
        ],
    },
    {
        "slug": "hadiah-berkesan-muslimah",
        "tag": "TIPS HUMAIRA • KADO",
        "headline": "3 Ide Kado Bermanfaat untuk Ibu & Sahabat",
        "tips": [
            ("Mukena Pastel Eksklusif", "Dipakai setiap hari dan selalu mengingatkan pada pemberinya."),
            ("Home Dress Adem", "Praktis untuk santai di rumah, cocok untuk semua usia."),
            ("Set Bergo Harian", "Warna netral gampang dipadukan dan pasti terpakai."),
        ],
    },
]

