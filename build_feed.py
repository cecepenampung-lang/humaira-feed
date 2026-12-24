#!/usr/bin/env python3
"""
Generator RSS 2.0 + MRSS + Studio Konten (Poster 9:16, Tips 4:5, Video MP4)
khusus TikTok untuk Humaira Store (Publer Professional).

Sumber publik saja (TANPA token/secret/webhook):
- https://www.faniahijab.id/ (harga asli & stok live, skip stok 0)
- Bank kartu tips edukasi internal (TIPS_LIBRARY) untuk menaikkan save & kunjungan profil

Affiliate khusus TikTok (TANPA link Shopee):
- tiktok_affiliate_links.json:
  * "products": pencocokan kata kunci nama produk -> link produk Affiliate TikTok Shop
  * "default_showcase_url": link Showcase TikTok HUMAIRA STORE06
"""

import argparse
import html
import io
import json
import os
import re
import shutil
import tempfile
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from xml.etree import ElementTree as ET

from PIL import Image, ImageOps

import content_studio as cs
from web_scraper import (
    DEFAULT_WEB_BASE_URL,
    fetch_latest_product_slugs,
    fetch_product_bundle,
)

USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"
WIB = timezone(timedelta(hours=7))
WITA = timezone(timedelta(hours=8))

REPO_OWNER = os.environ.get("REPO_OWNER", "cecepenampung-lang")
REPO_NAME = os.environ.get("REPO_NAME", "humaira-feed")
DEFAULT_SITE_BASE_URL = os.environ.get(
    "SITE_BASE_URL",
    f"https://{REPO_OWNER}.github.io/{REPO_NAME}",
).rstrip("/")
RAW_MEDIA_BASE_URL = os.environ.get(
    "RAW_MEDIA_BASE_URL",
    f"https://raw.githubusercontent.com/{REPO_OWNER}/{REPO_NAME}/main",
).rstrip("/")

STORE_NAME = os.environ.get("STORE_NAME", "Humaira Store")
TIKTOK_HANDLE = os.environ.get("TIKTOK_HANDLE", "HUMAIRA STORE06")
TIKTOK_AT = os.environ.get("TIKTOK_AT", "@humairastore06")
ADMIN_WA = os.environ.get("ADMIN_WA", "081342625488")
MAX_FEED_ITEMS = int(os.environ.get("MAX_FEED_ITEMS", "25"))
MAX_VIDEOS = int(os.environ.get("MAX_VIDEOS", "10"))
INITIAL_SEED_COUNT = int(os.environ.get("INITIAL_SEED_COUNT", "5"))
MAX_NEW_PER_RUN = int(os.environ.get("MAX_NEW_PER_RUN", "1"))
MAX_POSTS_PER_DAY = int(os.environ.get("MAX_POSTS_PER_DAY", "8"))
ACTIVE_HOURS_WIB = os.environ.get("ACTIVE_HOURS_WIB", "7-22")
STUDIO_POSTER_ENABLED = os.environ.get("STUDIO_POSTER_ENABLED", "true").lower() in ("1", "true", "yes", "on")
STUDIO_VIDEO_ENABLED = os.environ.get("STUDIO_VIDEO_ENABLED", "true").lower() in ("1", "true", "yes", "on")
DAILY_TIP_ENABLED = os.environ.get("DAILY_TIP_ENABLED", "true").lower() in ("1", "true", "yes", "on")

AFFILIATE_MODE = os.environ.get("AFFILIATE_MODE", "shopee").strip().lower()
SHOPEE_AFFILIATE_ID = os.environ.get("SHOPEE_AFFILIATE_ID", "11071210030")
TELEGRAM_GROUP_LINK = os.environ.get("TELEGRAM_GROUP_LINK", "https://t.me/+qOrE17BZWodiOTA1")

ROOT_DIR = Path(__file__).resolve().parent
MEDIA_DIR = ROOT_DIR / "media"
VIDEOS_DIR = ROOT_DIR / "videos"
ITEMS_DIR = ROOT_DIR / "items"
FEED_FILE = ROOT_DIR / "feed.xml"
CATALOG_FILE = ROOT_DIR / "catalog.json"
STATE_FILE = ROOT_DIR / "feed_state.json"
TIKTOK_MAP_FILE = ROOT_DIR / "tiktok_affiliate_links.json"

CATEGORY_WORDS = {
    "mukena", "gamis", "dress", "hijab", "jilbab", "khimar", "bergo",
    "pashmina", "abaya", "tunik", "kemeja", "koko", "sarimbit", "baju",
    "set", "setelan", "kaftan", "oneset", "kebaya", "blouse", "rok",
    "celana", "tas", "sepatu", "sandal",
}

STOCK_LINE_RE = re.compile(
    r"(?:\b\d+\s*(?:pcs?|pc|pasang|set|lusin)\b|\b(?:xs|s|m|l|xl|xxl|xxxl|2xl|3xl|4xl)\s*\d+\b)",
    re.IGNORECASE,
)
PRICE_RE = re.compile(
    r"(?:rp\.?\s*[\d.,]+(?:\s*(?:rb|ribu|ribuan|k))?|\b\d{2,4}\s*(?:ribuan|ribu|rb|k)\b)",
    re.IGNORECASE,
)

OLD_CTA_LINE = "Tulis MAU + warna/ukuran di komentar atau kirim pesan ke halaman untuk dibantu admin."
TIKTOK_CTA_LINE = f"Cek keranjang kuning / Showcase di profil {TIKTOK_HANDLE}, atau tulis MAU + warna di komentar."
SHOPEE_CTA_LINE = "Tulis MAU + warna/ukuran di komentar atau cek link Shopee di bawah untuk checkout cepat."

ET.register_namespace("media", "http://search.yahoo.com/mrss/")
ET.register_namespace("atom", "http://www.w3.org/2005/Atom")


def fetch_bytes(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def strip_emojis(text: str) -> str:
    return re.sub(r"[\U00010000-\U0010ffff\u2600-\u27bf\ufe0f]+", "", text)


def format_stock_line(line: str) -> str:
    s = line.strip()
    m = re.match(
        r"^([A-Za-z][A-Za-z\s/-]*?)\s+(\d+\s*(?:pcs?|pc|pasang|set|lusin)\b.*)$",
        s,
        flags=re.IGNORECASE,
    )
    if m:
        return f"{m.group(1).strip()}: {m.group(2).strip()}"
    return s


def format_headline_price(price: str) -> str:
    return re.sub(r"\brp\b", "Rp", price.strip().lower())


def extract_price_from_title(title: str) -> str:
    m = re.search(r"((?:mulai\s+)?Rp\s*[\d.,]+)", title or "", flags=re.IGNORECASE)
    return format_headline_price(m.group(1)) if m else ""


def load_tiktok_links(path: Path = TIKTOK_MAP_FILE) -> tuple[str, dict[str, str]]:
    if not path.exists():
        return "", {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return "", {}
        default_url = str(raw.get("default_showcase_url") or "").strip()
        products_raw = raw.get("products")
        products: dict[str, str] = {}
        if isinstance(products_raw, dict):
            for k, v in products_raw.items():
                kk = str(k).strip().lower()
                vv = str(v).strip()
                if kk and vv:
                    products[kk] = vv
        return default_url, products
    except (json.JSONDecodeError, OSError):
        return "", {}


def resolve_tiktok_link(
    title: str,
    slug: str = "",
    tiktok_config: tuple[str, dict[str, str]] | None = None,
) -> tuple[str, str]:
    default_url, products = tiktok_config if tiktok_config is not None else load_tiktok_links()
    haystack = re.sub(r"[^a-z0-9]+", " ", f"{title} {slug}".lower()).strip()

    for keyword in sorted(products.keys(), key=len, reverse=True):
        norm_kw = re.sub(r"[^a-z0-9]+", " ", keyword.lower()).strip()
        if norm_kw and norm_kw in haystack:
            return products[keyword], "product"

    if default_url:
        return default_url, "showcase"
    return "", ""


def make_hashtag(title: str) -> str:
    words = [
        w.capitalize()
        for w in re.findall(r"[A-Za-z0-9]+", title)
        if w.lower()
        not in {
            "coming", "soon", "bismillah", "bismillahirrahmanirrahim",
            "by", "no", "brand", "faniahijab", "naymahijab",
        }
    ]
    product_tag = ""
    lower_words = [w.lower() for w in words]
    for i, lw in enumerate(lower_words):
        if lw in CATEGORY_WORDS and i + 1 < len(words):
            product_tag = "#" + words[i] + words[i + 1]
            break
        if lw in CATEGORY_WORDS and i > 0:
            product_tag = "#" + words[i - 1] + words[i]
            break
    if not product_tag and words:
        product_tag = "#" + "".join(words[:2])
    store_tag = "#" + "".join(w.capitalize() for w in re.findall(r"[A-Za-z0-9]+", STORE_NAME))
    return " ".join(dict.fromkeys(t for t in (product_tag, store_tag) if t and t != "#"))


def build_shopee_affiliate_url(title: str, sub_prefix: str = "humairastore-rss") -> str:
    import urllib.parse

    aff_id = SHOPEE_AFFILIATE_ID.strip()
    if not aff_id:
        return ""
    clean = re.sub(r"[—–-]\s*(?:mulai\s+)?Rp[\s\d.,]+.*$", "", title or "", flags=re.IGNORECASE)
    clean = re.sub(r"[\U00010000-\U0010ffff\u2600-\u27bf\ufe0f]+", "", clean)
    noise = {"by", "no", "brand", "ready", "stok", "stock", "mulai", "rp", "bismillah", "tips", "alasan", "cara", "hal", "ide", "warna", "yang", "bikin", "untuk", "dan", "di"}
    words = [w.lower() for w in re.findall(r"[A-Za-z0-9]+", clean) if w.lower() not in noise and not w.isdigit()]
    kw = " ".join(words[:4]).strip()
    if not kw:
        return ""
    origin = "https://shopee.co.id/search?keyword=" + urllib.parse.quote(kw)
    sub_id = re.sub(r"[^A-Za-z0-9_-]+", "_", f"{sub_prefix}-{kw}")[:80].strip("_")
    return (
        f"https://s.shopee.co.id/an_redir?origin_link={urllib.parse.quote(origin, safe='')}"
        f"&affiliate_id={urllib.parse.quote(aff_id, safe='')}&sub_id={urllib.parse.quote(sub_id, safe='')}"
    )


def format_tiktok_section(tiktok_url: str, link_type: str) -> str:
    if not tiktok_url:
        return ""
    label = "🛒 Link TikTok Shop:" if link_type == "product" else "🛒 Cek Showcase TikTok:"
    return f"{label}\n{tiktok_url}"


def format_shopee_section(shopee_url: str) -> str:
    if not shopee_url:
        return ""
    return f"🛍️ Cek di Shopee:\n{shopee_url}"


def build_caption(bundle: dict, tiktok_url: str = "", link_type: str = "", shopee_url: str = "") -> tuple[str, str]:
    title = str(bundle.get("title") or "Koleksi Terbaru").strip()
    price = str(bundle.get("price") or "").strip()
    all_lines = []
    for block in bundle.get("texts") or []:
        for ln in str(block).splitlines():
            ln = ln.strip()
            if ln:
                all_lines.append(ln)

    stock_lines = []
    highlight_lines = []
    title_low = title.lower()
    seen_stock = set()
    seen_hl = set()

    for ln in all_lines:
        plain = re.sub(r"\s+", " ", strip_emojis(ln)).strip()
        low = plain.lower()
        if not plain:
            continue
        if STOCK_LINE_RE.search(ln):
            if low not in seen_stock:
                seen_stock.add(low)
                stock_lines.append(format_stock_line(ln))
            continue
        if title_low and title_low in low and (not price or price.lower() in low):
            continue
        if PRICE_RE.search(plain) and len(plain.split()) <= 6:
            continue
        if low.startswith("bismillah"):
            continue
        if low not in seen_hl:
            seen_hl.add(low)
            highlight_lines.append(ln)

    headline = (
        f"{title.upper()} — {format_headline_price(price)} 💗"
        if price
        else f"{title.upper()} 💗"
    )

    sections = [headline]
    if stock_lines:
        shown = stock_lines[:8]
        block = "Stok warna:\n" + "\n".join(f"• {s}" for s in shown)
        if len(stock_lines) > len(shown):
            block += f"\n• (+{len(stock_lines) - len(shown)} varian lainnya)"
        sections.append(block)
    elif highlight_lines:
        sections.append("\n".join(highlight_lines[:2]))

    if AFFILIATE_MODE == "shopee":
        sections.append(SHOPEE_CTA_LINE)
        sections.append(make_hashtag(title))
        sp_url = shopee_url or build_shopee_affiliate_url(title)
        sp_block = format_shopee_section(sp_url)
        if sp_block:
            sections.append(sp_block)
        if TELEGRAM_GROUP_LINK.strip():
            sections.append(
                f"💬 Gabung grup Telegram {STORE_NAME} untuk info produk & bantuan CS:\n"
                f"{TELEGRAM_GROUP_LINK.strip()}"
            )
    else:
        sections.append(TIKTOK_CTA_LINE)
        sections.append(make_hashtag(title))
        tiktok_block = format_tiktok_section(tiktok_url, link_type)
        if tiktok_block:
            sections.append(tiktok_block)

    if ADMIN_WA.strip():
        sections.append(f"📲 Info & order WA Admin: {ADMIN_WA.strip()}")

    return headline, "\n\n".join(sections).strip()


def refresh_item_caption_for_tiktok(item: dict, tiktok_config: tuple[str, dict[str, str]]) -> bool:
    old_desc = str(item.get("description") or "")
    old_shopee = str(item.get("shopee_url") or "")
    old_tiktok = str(item.get("tiktok_url") or "")
    old_type = str(item.get("tiktok_link_type") or "")

    paragraphs = [p.strip() for p in re.split(r"\n{2,}", old_desc.strip()) if p.strip()]
    cleaned: list[str] = []
    for p in paragraphs:
        pl = p.lower()
        if "shopee" in pl:
            continue
        if pl.startswith(("🛒 link tiktok shop:", "🛒 cek showcase tiktok:")):
            continue
        if "gabung grup telegram" in pl or "t.me/" in pl:
            continue
        if p in (OLD_CTA_LINE, TIKTOK_CTA_LINE, SHOPEE_CTA_LINE):
            cleaned.append(SHOPEE_CTA_LINE if AFFILIATE_MODE == "shopee" else TIKTOK_CTA_LINE)
            continue
        if "cek koleksi ready di showcase profil ya" in pl:
            cleaned.append(
                "Simpan & bagikan postingan ini biar nggak lupa! Cek koleksi ready di Shopee Humaira Store ya."
                if AFFILIATE_MODE == "shopee"
                else p
            )
            continue
        if pl.startswith(("📲 wa admin:", "📲 info & order wa admin:", "📲 tanya stok / konsul warna wa admin:")):
            continue
        cleaned.append(p)

    if AFFILIATE_MODE == "shopee":
        shopee_url = build_shopee_affiliate_url(item.get("title", ""))
        sp_block = format_shopee_section(shopee_url)
        if sp_block:
            cleaned.append(sp_block)
        if TELEGRAM_GROUP_LINK.strip():
            cleaned.append(
                f"💬 Gabung grup Telegram {STORE_NAME} untuk info produk & bantuan CS:\n"
                f"{TELEGRAM_GROUP_LINK.strip()}"
            )
        if ADMIN_WA.strip():
            cleaned.append(f"📲 Info & order WA Admin: {ADMIN_WA.strip()}")
        new_desc = "\n\n".join(cleaned).strip()
        changed = (
            new_desc != old_desc
            or shopee_url != old_shopee
            or bool(old_tiktok)
        )
        item["shopee_url"] = shopee_url
        item.pop("tiktok_url", None)
        item.pop("tiktok_link_type", None)
        item["description"] = new_desc
        return changed

    tiktok_url, link_type = resolve_tiktok_link(
        item.get("title", ""),
        item.get("id", ""),
        tiktok_config=tiktok_config,
    )
    tiktok_block = format_tiktok_section(tiktok_url, link_type)
    if tiktok_block:
        cleaned.append(tiktok_block)
    if ADMIN_WA.strip():
        cleaned.append(f"📲 Info & order WA Admin: {ADMIN_WA.strip()}")

    new_desc = "\n\n".join(cleaned).strip()
    changed = (
        bool(old_shopee)
        or new_desc != old_desc
        or tiktok_url != old_tiktok
        or link_type != old_type
    )

    item.pop("shopee_url", None)
    item["description"] = new_desc
    item["tiktok_url"] = tiktok_url
    item["tiktok_link_type"] = link_type
    return changed


def create_collage(images_bytes: list[bytes], gap: int = 12) -> bytes:
    pil_images: list[Image.Image] = []
    for raw in images_bytes:
        try:
            img = Image.open(io.BytesIO(raw))
            img = ImageOps.exif_transpose(img).convert("RGB")
            pil_images.append(img)
        except Exception:
            continue

    if not pil_images:
        raise ValueError("Tidak ada gambar valid untuk kolase.")

    out = io.BytesIO()
    count = len(pil_images)
    if count == 1:
        single = pil_images[0]
        single.thumbnail((1400, 1400), Image.Resampling.LANCZOS)
        single.save(out, format="JPEG", quality=90, optimize=True)
        return out.getvalue()

    ratios = [im.height / max(im.width, 1) for im in pil_images[:4]]
    avg_ratio = max(0.75, min(1.35, sum(ratios) / len(ratios)))
    bg = (248, 248, 250)

    def paste_contained(canvas: Image.Image, img: Image.Image, x: int, y: int, sw: int, sh: int) -> None:
        fitted = ImageOps.contain(img, (sw, sh), method=Image.Resampling.LANCZOS)
        canvas.paste(fitted, (x + (sw - fitted.width) // 2, y + (sh - fitted.height) // 2))

    w = 1200
    cell_w = (w - gap) // 2
    cell_h = int(cell_w * avg_ratio)
    if count == 2:
        h = cell_h
        slots = [(0, 0, cell_w, cell_h), (cell_w + gap, 0, w - cell_w - gap, cell_h)]
    elif count == 3:
        h = cell_h * 2 + gap
        right_w = w - cell_w - gap
        slots = [
            (0, 0, cell_w, h),
            (cell_w + gap, 0, right_w, cell_h),
            (cell_w + gap, cell_h + gap, right_w, h - cell_h - gap),
        ]
    else:
        h = cell_h * 2 + gap
        slots = [
            (0, 0, cell_w, cell_h),
            (cell_w + gap, 0, w - cell_w - gap, cell_h),
            (0, cell_h + gap, cell_w, h - cell_h - gap),
            (cell_w + gap, cell_h + gap, w - cell_w - gap, h - cell_h - gap),
        ]
        pil_images = pil_images[:4]

    canvas = Image.new("RGB", (w, h), bg)
    for img, (x, y, sw, sh) in zip(pil_images, slots):
        paste_contained(canvas, img, x, y, sw, sh)
    canvas.save(out, format="JPEG", quality=88, optimize=True)
    return out.getvalue()


def render_studio_assets(
    raw_image_path: Path,
    item_id: str,
    title: str,
    price: str,
    colors_list: list[str],
    out_img_path: Path,
    out_video_path: Path,
) -> tuple[int, int]:
    """
    Buat poster vertikal 9:16 + video promo MP4 (~8.6s) dari gambar kolase asli.
    Mengembalikan (image_bytes, video_bytes).
    """
    colors_summary = " • ".join(colors_list[:4])
    is_shopee = AFFILIATE_MODE == "shopee"
    poster_cta = "CEK SHOPEE / CHAT ADMIN" if is_shopee else "CEK KERANJANG KUNING / SHOWCASE"
    handle = "" if is_shopee else TIKTOK_AT
    checkout_bullet = "Checkout mudah via link Shopee" if is_shopee else "Checkout di keranjang kuning"
    cta_btn = "CEK SHOPEE & CHAT ADMIN" if is_shopee else "FOLLOW & CEK SHOWCASE"

    if STUDIO_POSTER_ENABLED:
        cs.generate_product_poster(
            product_image_path=raw_image_path,
            title=title,
            price=price,
            colors_summary=colors_summary,
            out_path=out_img_path,
            store_name=STORE_NAME.upper(),
            tiktok_handle=handle,
            admin_wa=ADMIN_WA,
            cta_text=poster_cta,
        )
    else:
        shutil.copy2(raw_image_path, out_img_path)

    video_bytes = 0
    if STUDIO_VIDEO_ENABLED and shutil.which("ffmpeg"):
        try:
            cs.generate_promo_video(
                poster_path=out_img_path,
                product_image_path=raw_image_path,
                title=title,
                price=price,
                colors_list=colors_list,
                out_mp4=out_video_path,
                store_name=STORE_NAME.upper(),
                tiktok_handle=handle,
                admin_wa=ADMIN_WA,
                checkout_bullet=checkout_bullet,
                cta_button_text=cta_btn,
            )
            video_bytes = out_video_path.stat().st_size if out_video_path.exists() else 0
        except Exception as exc:
            print(f"  [VIDEO WARNING] Gagal render video {item_id}: {exc}")
            out_video_path.unlink(missing_ok=True)
            video_bytes = 0
    return out_img_path.stat().st_size, video_bytes


def download_and_render_product(
    photo_urls: list[str],
    item_id: str,
    title: str,
    price: str,
    colors_list: list[str],
    max_photos: int = 4,
) -> tuple[int, int]:
    imgs: list[bytes] = []
    for url in photo_urls:
        if len(imgs) >= max_photos:
            break
        try:
            data = fetch_bytes(url, timeout=25)
            if len(data) > 2000:
                imgs.append(data)
        except Exception:
            continue
    if not imgs:
        return 0, 0
    jpeg = create_collage(imgs)
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    VIDEOS_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmpdir:
        raw_path = Path(tmpdir) / f"{item_id}_raw.jpg"
        raw_path.write_bytes(jpeg)
        return render_studio_assets(
            raw_image_path=raw_path,
            item_id=item_id,
            title=title,
            price=price,
            colors_list=colors_list,
            out_img_path=MEDIA_DIR / f"{item_id}.jpg",
            out_video_path=VIDEOS_DIR / f"{item_id}.mp4",
        )


def slug_id(raw: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "-", raw.lower()).strip("-")[:60] or "item"


def write_item_html(item: dict, site_base: str) -> None:
    ITEMS_DIR.mkdir(parents=True, exist_ok=True)
    title_esc = html.escape(item["title"])
    desc_short = html.escape(item["description"].replace("\n", " ")[:240])
    img_url = html.escape(item["image_url"])
    page_url = html.escape(item["link"])
    shopee_url = html.escape(item.get("shopee_url") or "")
    tiktok_url = html.escape(item.get("tiktok_url") or "")
    video_url = html.escape(item.get("video_url") or "")
    link_type = item.get("tiktok_link_type") or ""
    body_text = html.escape(item["description"]).replace("\n", "<br>\n")
    if AFFILIATE_MODE == "shopee" and shopee_url:
        cta_btn = f'<p><a class="btn-shopee" href="{shopee_url}" rel="nofollow sponsored">🛍️ Cek Produk di Shopee</a></p>'
    elif tiktok_url:
        btn_label = "🛒 Buka Produk di TikTok Shop" if link_type == "product" else "🛒 Cek Showcase TikTok"
        cta_btn = f'<p><a class="btn" href="{tiktok_url}" rel="nofollow sponsored">{btn_label}</a></p>'
    else:
        cta_btn = ""
    video_block = (
        f'<div class="vid-wrap">'
        f'<video controls playsinline preload="metadata" poster="{img_url}" src="{video_url}"></video>'
        f'<p><a class="btn-dl" href="{video_url}" download>⬇️ Unduh Video Promo MP4</a></p>'
        f'</div>'
        if video_url
        else ""
    )
    doc = f"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>{title_esc} — {html.escape(STORE_NAME)}</title>
  <meta property="og:type" content="article">
  <meta property="og:site_name" content="{html.escape(STORE_NAME)}">
  <meta property="og:title" content="{title_esc}">
  <meta property="og:description" content="{desc_short}">
  <meta property="og:image" content="{img_url}">
  <meta property="og:url" content="{page_url}">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{title_esc}">
  <meta name="twitter:description" content="{desc_short}">
  <meta name="twitter:image" content="{img_url}">
  <style>
    body{{font-family:-apple-system,BlinkMacSystemFont,Segoe UI,sans-serif;max-width:640px;margin:24px auto;padding:0 16px;color:#3b2427;background:#fff9f5}}
    .card{{background:#fff;border-radius:18px;padding:18px;box-shadow:0 4px 16px rgba(59,36,39,.08)}}
    img,video{{width:100%;border-radius:14px;display:block;margin-bottom:14px;background:#f7e9e6}}
    .btn{{display:inline-block;background:#111;color:#fff;padding:11px 18px;border-radius:10px;text-decoration:none;font-weight:600;border-left:4px solid #fe2c55}}
    .btn-shopee{{display:inline-block;background:#ee4d2d;color:#fff;padding:11px 18px;border-radius:10px;text-decoration:none;font-weight:600}}
    .btn-dl{{display:inline-block;background:#b55b6e;color:#fff;padding:10px 16px;border-radius:10px;text-decoration:none;font-weight:600;font-size:14px}}
    .vid-wrap{{margin:14px 0}}
    .back{{color:#76565a;font-size:14px}}
  </style>
</head>
<body>
  <div class="card">
    <img src="{img_url}" alt="{title_esc}">
    <h1>{title_esc}</h1>
    {cta_btn}
    {video_block}
    <p>{body_text}</p>
    <p class="back"><a href="{html.escape(site_base)}/">← Kembali ke Katalog</a> · <a href="{html.escape(site_base)}/feed.xml">RSS Feed</a></p>
  </div>
</body>
</html>
"""
    (ITEMS_DIR / f"{item['id']}.html").write_text(doc, encoding="utf-8")


def write_index_html(items: list[dict], site_base: str) -> None:
    cards = []
    for it in items[:16]:
        badges = []
        if it.get("kind") == "tip":
            badges.append('<span class="badge tip">💡 Tips</span>')
        if it.get("video_url"):
            badges.append('<span class="badge vid">🎥 Video</span>')
        badge_html = f'<div class="badges">{"".join(badges)}</div>' if badges else ""
        cards.append(
            f'<a class="card" href="{html.escape(it["link"])}">'
            f'{badge_html}'
            f'<img src="{html.escape(it["image_url"])}" alt="{html.escape(it["title"])}">'
            f'<h3>{html.escape(it["title"])}</h3></a>'
        )
    doc = f"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>Katalog & Studio Konten — {html.escape(STORE_NAME)}</title>
  <link rel="alternate" type="application/rss+xml" title="{html.escape(STORE_NAME)} TikTok Catalog Feed" href="{html.escape(site_base)}/feed.xml">
  <style>
    body{{font-family:-apple-system,BlinkMacSystemFont,Segoe UI,sans-serif;max-width:960px;margin:24px auto;padding:0 16px;background:#fff9f5;color:#3b2427}}
    .grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:16px}}
    .card{{position:relative;background:#fff;border-radius:16px;overflow:hidden;text-decoration:none;color:inherit;box-shadow:0 3px 12px rgba(59,36,39,.07)}}
    .card img{{width:100%;aspect-ratio:9/16;object-fit:cover;display:block;background:#f7e9e6}}
    .card h3{{font-size:13px;line-height:1.4;padding:10px 12px;margin:0}}
    .badges{{position:absolute;top:10px;left:10px;display:flex;gap:6px}}
    .badge{{font-size:11px;font-weight:700;padding:4px 8px;border-radius:999px;color:#fff;background:rgba(59,36,39,.82)}}
    .badge.vid{{background:#b55b6e}}
    .badge.tip{{background:#6e5b8c}}
    code{{background:#f3dce1;padding:3px 7px;border-radius:6px;font-size:12px}}
  </style>
</head>
<body>
  <h1>{html.escape(STORE_NAME)} — Studio Konten & RSS TikTok</h1>
  <p>RSS URL: <code>{html.escape(site_base)}/feed.xml</code></p>
  <div class="grid">{''.join(cards)}</div>
</body>
</html>
"""
    (ROOT_DIR / "index.html").write_text(doc, encoding="utf-8")


def write_rss_xml(items: list[dict], site_base: str) -> None:
    rss = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(rss, "channel")
    ET.SubElement(channel, "title").text = f"{STORE_NAME} — Katalog TikTok"
    ET.SubElement(channel, "link").text = site_base + "/"
    aff_label = "Shopee Affiliate" if AFFILIATE_MODE == "shopee" else "TikTok Affiliate"
    ET.SubElement(channel, "description").text = (
        f"Feed katalog & konten original {STORE_NAME} (poster 9:16, video promo MP4, kartu tips & link {aff_label})."
    )
    ET.SubElement(channel, "language").text = "id"
    ET.SubElement(channel, "lastBuildDate").text = format_datetime(datetime.now(timezone.utc))

    atom_link = ET.SubElement(channel, "{http://www.w3.org/2005/Atom}link")
    atom_link.set("href", f"{site_base}/feed.xml")
    atom_link.set("rel", "self")
    atom_link.set("type", "application/rss+xml")

    for it in items:
        entry = ET.SubElement(channel, "item")
        ET.SubElement(entry, "title").text = it["title"]
        ET.SubElement(entry, "link").text = it["link"]
        guid = ET.SubElement(entry, "guid")
        guid.set("isPermaLink", "false")
        guid.text = it["guid"]

        pub_dt = datetime.fromisoformat(it["published_at"].replace("Z", "+00:00"))
        ET.SubElement(entry, "pubDate").text = format_datetime(pub_dt)
        ET.SubElement(entry, "description").text = it["description"]

        enc = ET.SubElement(entry, "enclosure")
        enc.set("url", it["image_url"])
        enc.set("length", str(it["image_bytes"]))
        enc.set("type", "image/jpeg")

        mc = ET.SubElement(entry, "{http://search.yahoo.com/mrss/}content")
        mc.set("url", it["image_url"])
        mc.set("medium", "image")
        mc.set("type", "image/jpeg")

        if it.get("video_url"):
            mv = ET.SubElement(entry, "{http://search.yahoo.com/mrss/}content")
            mv.set("url", it["video_url"])
            mv.set("medium", "video")
            mv.set("type", "video/mp4")

        mt = ET.SubElement(entry, "{http://search.yahoo.com/mrss/}thumbnail")
        mt.set("url", it["image_url"])

    ET.indent(rss, space="  ")
    xml_bytes = ET.tostring(rss, encoding="utf-8", xml_declaration=True)
    FEED_FILE.write_bytes(xml_bytes)


def _build_cs_shopee_url(title: str) -> str:
    return build_shopee_affiliate_url(title, sub_prefix="humairastore-cs")


def write_catalog_json(items: list[dict], tiktok_config: tuple[str, dict[str, str]]) -> None:
    """
    Tulis catalog.json publik khusus bot CS Telegram (Make.com -> Admin HS)
    supaya bot bisa langsung mencari & mengirim FOTO + VIDEO + harga + stok + link Shopee Affiliate.
    """
    default_showcase, _ = tiktok_config
    is_shopee = AFFILIATE_MODE == "shopee"
    products: list[dict] = []
    for it in items:
        if it.get("kind") == "tip":
            continue
        title = str(it.get("title") or "").strip()
        clean_title = re.sub(r"[—–-]\s*(?:mulai\s+)?Rp[\s\d.,]+.*$", "", title, flags=re.IGNORECASE)
        clean_title = re.sub(r"[\U00010000-\U0010ffff\u2600-\u27bf\ufe0f]+", "", clean_title).strip()
        kw_tokens = list(dict.fromkeys(w.lower() for w in re.findall(r"[A-Za-z0-9]+", clean_title) if len(w) >= 2))
        colors = cs.extract_color_names(it.get("description", ""), limit=8)
        stock_lines = [
            ln.strip()
            for ln in str(it.get("description") or "").splitlines()
            if ln.strip().startswith("• ")
        ]
        sp_url = _build_cs_shopee_url(title)
        tt_url = "" if is_shopee else str(it.get("tiktok_url") or "")
        products.append(
            {
                "id": it["id"],
                "title": clean_title,
                "headline": title,
                "keywords": " ".join(kw_tokens),
                "price": extract_price_from_title(title),
                "colors": colors,
                "stock_summary": ", ".join(s.lstrip("• ").strip() for s in stock_lines[:8]),
                "image_url": it.get("image_url", ""),
                "video_url": it.get("video_url", ""),
                "page_url": it.get("link", ""),
                "shopee_url": sp_url,
                "tiktok_url": tt_url,
                "caption": (
                    f"{title}\n"
                    + (f"Warna/stok: {', '.join(s.lstrip('• ').strip() for s in stock_lines[:6])}\n" if stock_lines else "")
                    + (f"🛍️ Cek di Shopee: {sp_url}\n" if sp_url else "")
                    + (f"🎵 TikTok Shop: {tt_url}\n" if tt_url else "")
                    + (f"📲 WA Admin: {ADMIN_WA}" if ADMIN_WA.strip() else "")
                ).strip(),
                "published_at": it.get("published_at", ""),
            }
        )

    payload = {
        "store_name": STORE_NAME,
        "affiliate_mode": AFFILIATE_MODE,
        "shopee_affiliate_id": SHOPEE_AFFILIATE_ID,
        "admin_wa": ADMIN_WA,
        "tiktok_showcase_url": "" if is_shopee else default_showcase,
        "total_products": len(products),
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "products": products,
    }
    CATALOG_FILE.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def parse_active_hours(spec: str) -> tuple[int, int] | None:
    m = re.match(r"^\s*(\d{1,2})\s*-\s*(\d{1,2})\s*$", spec or "")
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


def in_active_window(state: dict, now_utc: datetime, force: bool) -> bool:
    if force:
        return True
    now_wib = now_utc.astimezone(WIB)
    hours = parse_active_hours(ACTIVE_HOURS_WIB)
    if hours:
        start_h, end_h = hours
        if not (start_h <= now_wib.hour < end_h):
            print(f"[TUNDA] Di luar jam aktif WIB ({now_wib:%H:%M}, aktif {start_h:02d}:00-{end_h:02d}:00).")
            return False
    today = now_wib.strftime("%Y-%m-%d")
    if state.get("daily_date") == today and int(state.get("daily_count") or 0) >= MAX_POSTS_PER_DAY:
        print(f"[TUNDA] Kuota harian RSS tercapai ({state['daily_count']}/{MAX_POSTS_PER_DAY}).")
        return False
    return True


def load_state() -> dict:
    if not STATE_FILE.exists():
        return {"seen_web_slugs": [], "items": [], "daily_date": "", "daily_count": 0, "last_tip_date": ""}
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"seen_web_slugs": [], "items": [], "daily_date": "", "daily_count": 0, "last_tip_date": ""}


def cleanup_old_assets(items: list[dict]) -> None:
    keep_ids = {it["id"] for it in items}
    if MEDIA_DIR.exists():
        for p in MEDIA_DIR.glob("*.jpg"):
            if p.stem not in keep_ids:
                p.unlink(missing_ok=True)
    if ITEMS_DIR.exists():
        for p in ITEMS_DIR.glob("*.html"):
            if p.stem not in keep_ids:
                p.unlink(missing_ok=True)
    # Simpan hanya MAX_VIDEOS video terbaru agar repo tetap ringan
    video_ids_keep = [it["id"] for it in items if it.get("video_url")][:MAX_VIDEOS]
    video_keep_set = set(video_ids_keep)
    for it in items:
        if it.get("video_url") and it["id"] not in video_keep_set:
            it["video_url"] = ""
            it["video_bytes"] = 0
    if VIDEOS_DIR.exists():
        for p in VIDEOS_DIR.glob("*.mp4"):
            if p.stem not in video_keep_set:
                p.unlink(missing_ok=True)


def maybe_add_daily_tip(
    state: dict,
    items: list[dict],
    now_utc: datetime,
    site_base: str,
    media_base: str,
    tiktok_config: tuple[str, dict[str, str]],
) -> bool:
    """Buat 1 kartu edukasi/tips (4:5) per hari (WITA) untuk mendongkrak save & visitor."""
    if not DAILY_TIP_ENABLED or not cs.TIPS_LIBRARY:
        return False
    today_wita = now_utc.astimezone(WITA).strftime("%Y-%m-%d")
    if str(state.get("last_tip_date") or "") == today_wita:
        return False

    day_num = now_utc.astimezone(WITA).timetuple().tm_yday
    tip_data = cs.TIPS_LIBRARY[day_num % len(cs.TIPS_LIBRARY)]
    item_id = f"tips-{today_wita}-{tip_data['slug']}"[:60]
    out_img = MEDIA_DIR / f"{item_id}.jpg"
    cs.generate_tip_card(
        category_tag=tip_data["tag"],
        headline=tip_data["headline"],
        tips=tip_data["tips"],
        out_path=out_img,
        store_name=STORE_NAME.upper(),
    )
    img_bytes = out_img.stat().st_size
    bullet_text = "\n".join(f"{i}. {h} — {d}" for i, (h, d) in enumerate(tip_data["tips"], start=1))
    if AFFILIATE_MODE == "shopee":
        shopee_url = build_shopee_affiliate_url(tip_data["headline"])
        sections = [
            f"💡 {tip_data['headline']}",
            bullet_text,
            "Simpan & bagikan postingan ini biar nggak lupa! Cek koleksi ready di Shopee Humaira Store ya.",
            f"#TipsMuslimah #TipsFashion #{re.sub(r'[^A-Za-z0-9]+', '', STORE_NAME)}",
        ]
        sb = format_shopee_section(shopee_url)
        if sb:
            sections.append(sb)
        if TELEGRAM_GROUP_LINK.strip():
            sections.append(
                f"💬 Gabung grup Telegram {STORE_NAME} untuk info produk & bantuan CS:\n"
                f"{TELEGRAM_GROUP_LINK.strip()}"
            )
        tiktok_url, link_type = "", ""
    else:
        shopee_url = ""
        tiktok_url, link_type = resolve_tiktok_link(tip_data["headline"], item_id, tiktok_config=tiktok_config)
        sections = [
            f"💡 {tip_data['headline']}",
            bullet_text,
            "Simpan & bagikan postingan ini biar nggak lupa! Cek koleksi ready di Showcase profil ya.",
            f"#TipsMuslimah #TipsFashion #{re.sub(r'[^A-Za-z0-9]+', '', STORE_NAME)}",
        ]
        tb = format_tiktok_section(tiktok_url, link_type)
        if tb:
            sections.append(tb)
    if ADMIN_WA.strip():
        sections.append(f"📲 Tanya stok / konsul warna WA Admin: {ADMIN_WA.strip()}")

    item = {
        "id": item_id,
        "guid": f"humaira-tip-{today_wita}",
        "kind": "tip",
        "studio_rendered": True,
        "title": f"💡 {tip_data['headline']}",
        "description": "\n\n".join(sections),
        "link": f"{site_base}/items/{item_id}.html",
        "image_url": f"{media_base}/media/{item_id}.jpg",
        "image_bytes": img_bytes,
        "video_url": "",
        "video_bytes": 0,
        "shopee_url": shopee_url,
        "published_at": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    if AFFILIATE_MODE != "shopee":
        item.pop("shopee_url", None)
        item["tiktok_url"] = tiktok_url
        item["tiktok_link_type"] = link_type
    items.insert(0, item)
    state["last_tip_date"] = today_wita
    print(f"  [TIP] Membuat kartu edukasi harian: {tip_data['headline']} ({img_bytes} bytes)")
    return True


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true", help="Lewati batas jam aktif/kuota harian")
    parser.add_argument("--refresh-only", action="store_true", help="Perbarui caption & HTML tanpa scrape baru")
    parser.add_argument("--upgrade-existing", type=int, default=0, help="Upgrade N produk terbaru lama ke poster 9:16 + video MP4")
    parser.add_argument("--add-slug", action="append", default=[], help="Tambahkan slug produk spesifik dari faniahijab.id ke katalog & feed")
    parser.add_argument("--use-raw", action="store_true", help="Gunakan raw.githubusercontent.com untuk media")
    args = parser.parse_args()

    site_base = DEFAULT_SITE_BASE_URL
    media_base = RAW_MEDIA_BASE_URL if args.use_raw else site_base
    tiktok_config = load_tiktok_links()

    state = load_state()
    seen_slugs = list(state.get("seen_web_slugs") or [])
    items = list(state.get("items") or [])
    now_utc = datetime.now(timezone.utc)
    is_initial = not items

    refreshed_count = 0
    for it in items:
        if refresh_item_caption_for_tiktok(it, tiktok_config):
            refreshed_count += 1
    if refreshed_count:
        print(f"[AFFILIATE] Memperbarui {refreshed_count} item ke mode {AFFILIATE_MODE}.")

    # Upgrade beberapa item lama (belum studio_rendered) menjadi Poster 9:16 + Video MP4
    upgraded_count = 0
    if args.upgrade_existing > 0:
        for it in items:
            if upgraded_count >= args.upgrade_existing:
                break
            if it.get("kind") == "tip" or it.get("studio_rendered"):
                continue
            existing_img = MEDIA_DIR / f"{it['id']}.jpg"
            if not existing_img.exists():
                continue
            price = extract_price_from_title(it.get("title", ""))
            colors = cs.extract_color_names(it.get("description", ""))
            with tempfile.TemporaryDirectory() as tmpdir:
                raw_copy = Path(tmpdir) / "raw.jpg"
                shutil.copy2(existing_img, raw_copy)
                img_bytes, vid_bytes = render_studio_assets(
                    raw_image_path=raw_copy,
                    item_id=it["id"],
                    title=it.get("title", ""),
                    price=price,
                    colors_list=colors,
                    out_img_path=existing_img,
                    out_video_path=VIDEOS_DIR / f"{it['id']}.mp4",
                )
            it["image_bytes"] = img_bytes
            it["studio_rendered"] = True
            if vid_bytes > 0:
                it["video_url"] = f"{media_base}/videos/{it['id']}.mp4"
                it["video_bytes"] = vid_bytes
            upgraded_count += 1
            print(f"  [STUDIO UPGRADE] {it['title']} | poster={img_bytes}B | video={vid_bytes}B")

    tip_added = False
    if not args.refresh_only and (is_initial or in_active_window(state, now_utc, args.force) or args.upgrade_existing > 0):
        tip_added = maybe_add_daily_tip(state, items, now_utc, site_base, media_base, tiktok_config)

    added = 0
    if not args.refresh_only and (is_initial or in_active_window(state, now_utc, args.force)):
        limit = INITIAL_SEED_COUNT if is_initial else MAX_NEW_PER_RUN
        print(f"[SCAN] Memeriksa {DEFAULT_WEB_BASE_URL} (mode={'initial' if is_initial else 'update'}, limit={limit})")
        slugs = fetch_latest_product_slugs(DEFAULT_WEB_BASE_URL)
        seen_set = set(seen_slugs)

        for slug in slugs:
            if slug in seen_set:
                continue
            if added >= limit:
                break
            try:
                bundle = fetch_product_bundle(slug, DEFAULT_WEB_BASE_URL)
            except Exception as exc:
                print(f"  [SKIP] {slug}: gagal baca ({exc})")
                continue

            seen_slugs.append(slug)
            seen_set.add(slug)

            if not bundle:
                print(f"  [SKIP] {slug}: stok kosong / tanpa foto")
                continue

            item_id = slug_id(slug)
            if AFFILIATE_MODE == "shopee":
                shopee_url = build_shopee_affiliate_url(bundle.get("title", ""))
                tiktok_url, link_type = "", ""
            else:
                shopee_url = ""
                tiktok_url, link_type = resolve_tiktok_link(bundle.get("title", ""), slug, tiktok_config=tiktok_config)
            headline, description = build_caption(bundle, tiktok_url, link_type, shopee_url=shopee_url)
            colors_list = cs.extract_color_names(description)
            size, vid_bytes = download_and_render_product(
                photo_urls=bundle["photos"],
                item_id=item_id,
                title=headline,
                price=str(bundle.get("price") or ""),
                colors_list=colors_list,
                max_photos=4,
            )
            if size <= 0:
                print(f"  [SKIP] {slug}: gagal unduh foto")
                continue

            pub_time = (now_utc - timedelta(seconds=added + (1 if tip_added else 0))).strftime("%Y-%m-%dT%H:%M:%SZ")
            item = {
                "id": item_id,
                "guid": f"humaira-web-{slug}",
                "kind": "product",
                "studio_rendered": True,
                "title": headline,
                "description": description,
                "link": f"{site_base}/items/{item_id}.html",
                "image_url": f"{media_base}/media/{item_id}.jpg",
                "image_bytes": size,
                "video_url": f"{media_base}/videos/{item_id}.mp4" if vid_bytes > 0 else "",
                "video_bytes": vid_bytes,
                "shopee_url": shopee_url,
                "published_at": pub_time,
            }
            if AFFILIATE_MODE != "shopee":
                item.pop("shopee_url", None)
                item["tiktok_url"] = tiktok_url
                item["tiktok_link_type"] = link_type
            items.insert(0, item)
            added += 1
            print(f"  [ADD] {headline} | poster={size}B | video={vid_bytes}B")

    if args.add_slug:
        seen_set = set(seen_slugs)
        for slug in args.add_slug:
            if slug in seen_set:
                print(f"  [SKIP] {slug}: sudah ada di katalog.")
                continue
            try:
                bundle = fetch_product_bundle(slug, DEFAULT_WEB_BASE_URL)
            except Exception as exc:
                print(f"  [SKIP] {slug}: gagal baca ({exc})")
                continue
            if not bundle:
                print(f"  [SKIP] {slug}: stok kosong / tanpa foto")
                continue
            seen_slugs.append(slug)
            seen_set.add(slug)
            item_id = slug_id(slug)
            if AFFILIATE_MODE == "shopee":
                shopee_url = build_shopee_affiliate_url(bundle.get("title", ""))
                tiktok_url, link_type = "", ""
            else:
                shopee_url = ""
                tiktok_url, link_type = resolve_tiktok_link(bundle.get("title", ""), slug, tiktok_config=tiktok_config)
            headline, description = build_caption(bundle, tiktok_url, link_type, shopee_url=shopee_url)
            colors_list = cs.extract_color_names(description)
            size, vid_bytes = download_and_render_product(
                photo_urls=bundle["photos"],
                item_id=item_id,
                title=headline,
                price=str(bundle.get("price") or ""),
                colors_list=colors_list,
                max_photos=4,
            )
            if size <= 0:
                continue
            pub_time = (now_utc - timedelta(seconds=added)).strftime("%Y-%m-%dT%H:%M:%SZ")
            item = {
                "id": item_id,
                "guid": f"humaira-web-{slug}",
                "kind": "product",
                "studio_rendered": True,
                "title": headline,
                "description": description,
                "link": f"{site_base}/items/{item_id}.html",
                "image_url": f"{media_base}/media/{item_id}.jpg",
                "image_bytes": size,
                "video_url": f"{media_base}/videos/{item_id}.mp4" if vid_bytes > 0 else "",
                "video_bytes": vid_bytes,
                "shopee_url": shopee_url,
                "published_at": pub_time,
            }
            if AFFILIATE_MODE != "shopee":
                item.pop("shopee_url", None)
                item["tiktok_url"] = tiktok_url
                item["tiktok_link_type"] = link_type
            items.insert(0, item)
            added += 1
            print(f"  [ADD SLUG] {headline} | poster={size}B | video={vid_bytes}B")

    items.sort(key=lambda x: x["published_at"], reverse=True)
    items = items[:MAX_FEED_ITEMS]
    seen_slugs = seen_slugs[-500:]

    if added > 0 or tip_added or upgraded_count > 0 or refreshed_count > 0 or not FEED_FILE.exists() or not CATALOG_FILE.exists():
        cleanup_old_assets(items)
        for it in items:
            it["link"] = f"{site_base}/items/{it['id']}.html"
            it["image_url"] = f"{media_base}/media/{it['id']}.jpg"
            if it.get("video_url"):
                it["video_url"] = f"{media_base}/videos/{it['id']}.mp4"
            write_item_html(it, site_base)
        write_index_html(items, site_base)
        write_rss_xml(items, site_base)
        write_catalog_json(items, tiktok_config)

        if added > 0:
            today_wib = now_utc.astimezone(WIB).strftime("%Y-%m-%d")
            if not is_initial:
                if state.get("daily_date") != today_wib:
                    state["daily_date"] = today_wib
                    state["daily_count"] = 0
                state["daily_count"] = int(state.get("daily_count") or 0) + added
            else:
                state["daily_date"] = today_wib
                state["daily_count"] = added

        state["seen_web_slugs"] = seen_slugs
        state["items"] = items
        state["updated_at"] = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
        STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(
            f"[OK] Feed diperbarui: +{added} produk, +{int(tip_added)} tips, "
            f"{upgraded_count} upgrade studio, {refreshed_count} sinkron (total {len(items)} item)."
        )
    else:
        print("[OK] Belum ada produk baru.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
