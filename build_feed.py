#!/usr/bin/env python3
"""
Generator RSS 2.0 + MRSS publik khusus TikTok untuk Humaira Store (Publer Professional).

Sumber publik saja (TANPA token/secret/webhook):
- https://www.faniahijab.id/ (harga asli & stok live, skip stok 0)

Affiliate khusus TikTok (TANPA link Shopee):
- Membaca tiktok_affiliate_links.json:
  * "products": pencocokan kata kunci nama produk -> link produk Affiliate TikTok Shop
  * "default_showcase_url": link Showcase TikTok HUMAIRA STORE06 (dipakai jika produk spesifik belum diisi)

Output:
- feed.xml          -> URL RSS 2.0 untuk Publer (dengan <enclosure>, <media:content>, <media:thumbnail>)
- media/*.jpg       -> Gambar kolase produk uncropped (maks 4 foto -> 1 gambar)
- items/*.html      -> Kartu produk Open Graph (og:image, og:title, tombol TikTok Shop jika tersedia)
- feed_state.json   -> Riwayat item agar tidak duplikat (maks 25 item terbaru)
"""

import argparse
import html
import io
import json
import os
import re
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from xml.etree import ElementTree as ET

from PIL import Image, ImageOps

from web_scraper import (
    DEFAULT_WEB_BASE_URL,
    fetch_latest_product_slugs,
    fetch_product_bundle,
)

USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"
WIB = timezone(timedelta(hours=7))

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
ADMIN_WA = os.environ.get("ADMIN_WA", "081342625488")
MAX_FEED_ITEMS = int(os.environ.get("MAX_FEED_ITEMS", "25"))
INITIAL_SEED_COUNT = int(os.environ.get("INITIAL_SEED_COUNT", "5"))
MAX_NEW_PER_RUN = int(os.environ.get("MAX_NEW_PER_RUN", "1"))
MAX_POSTS_PER_DAY = int(os.environ.get("MAX_POSTS_PER_DAY", "8"))
ACTIVE_HOURS_WIB = os.environ.get("ACTIVE_HOURS_WIB", "7-22")

ROOT_DIR = Path(__file__).resolve().parent
MEDIA_DIR = ROOT_DIR / "media"
ITEMS_DIR = ROOT_DIR / "items"
FEED_FILE = ROOT_DIR / "feed.xml"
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


def load_tiktok_links(path: Path = TIKTOK_MAP_FILE) -> tuple[str, dict[str, str]]:
    """Baca default_showcase_url dan mapping keyword -> URL Affiliate TikTok Shop."""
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
    """
    Cocokkan link TikTok Affiliate sesuai isi produk:
    1) Keyword terpanjang di "products" yang cocok dengan judul/slug -> (url, "product")
    2) Jika belum ada -> (default_showcase_url, "showcase")
    3) Jika kosong -> ("", "")
    """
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


def format_tiktok_section(tiktok_url: str, link_type: str) -> str:
    if not tiktok_url:
        return ""
    label = "🛒 Link TikTok Shop:" if link_type == "product" else "🛒 Cek Showcase TikTok:"
    return f"{label}\n{tiktok_url}"


def build_caption(bundle: dict, tiktok_url: str, link_type: str) -> tuple[str, str]:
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

    sections.append(TIKTOK_CTA_LINE)
    sections.append(make_hashtag(title))

    tiktok_block = format_tiktok_section(tiktok_url, link_type)
    if tiktok_block:
        sections.append(tiktok_block)

    if ADMIN_WA.strip():
        sections.append(f"📲 Info & order WA Admin: {ADMIN_WA.strip()}")

    return headline, "\n\n".join(sections).strip()


def refresh_item_caption_for_tiktok(item: dict, tiktok_config: tuple[str, dict[str, str]]) -> bool:
    """
    Bersihkan link Shopee & tautan Telegram dari item lama, lalu pasang link TikTok Affiliate
    sesuai judul/slug produk dari tiktok_affiliate_links.json.
    Mengembalikan True jika isi item berubah.
    """
    old_desc = str(item.get("description") or "")
    old_url = str(item.get("tiktok_url") or "")
    old_type = str(item.get("tiktok_link_type") or "")
    had_shopee = "shopee_url" in item or "shopee" in old_desc.lower()

    paragraphs = [p.strip() for p in re.split(r"\n{2,}", old_desc.strip()) if p.strip()]
    cleaned: list[str] = []
    for p in paragraphs:
        pl = p.lower()
        # Buang blok Shopee, blok TikTok lama (akan dipasang ulang), dan blok grup/wa link eksternal
        if "shopee" in pl:
            continue
        if pl.startswith(("🛒 link tiktok shop:", "🛒 cek showcase tiktok:")):
            continue
        if "gabung grup telegram" in pl or "t.me/" in pl:
            continue
        if p == OLD_CTA_LINE:
            cleaned.append(TIKTOK_CTA_LINE)
            continue
        if pl.startswith("📲 wa admin:") or pl.startswith("📲 info & order wa admin:"):
            # Simpan nomor WA saja agar rapi di caption TikTok
            continue
        cleaned.append(p)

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
    changed = had_shopee or new_desc != old_desc or tiktok_url != old_url or link_type != old_type

    item.pop("shopee_url", None)
    item["description"] = new_desc
    item["tiktok_url"] = tiktok_url
    item["tiktok_link_type"] = link_type
    return changed


def create_collage(images_bytes: list[bytes], gap: int = 12) -> bytes:
    """Gabungkan 1-4 foto tanpa terpotong (ImageOps.contain di atas kanvas terang)."""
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


def download_collage(photo_urls: list[str], out_path: Path, max_photos: int = 4) -> int:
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
        return 0
    jpeg = create_collage(imgs)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(jpeg)
    return len(jpeg)


def slug_id(raw: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "-", raw.lower()).strip("-")[:60] or "item"


def write_item_html(item: dict, site_base: str) -> None:
    ITEMS_DIR.mkdir(parents=True, exist_ok=True)
    title_esc = html.escape(item["title"])
    desc_short = html.escape(item["description"].replace("\n", " ")[:240])
    img_url = html.escape(item["image_url"])
    page_url = html.escape(item["link"])
    tiktok_url = html.escape(item.get("tiktok_url") or "")
    link_type = item.get("tiktok_link_type") or ""
    body_text = html.escape(item["description"]).replace("\n", "<br>\n")
    btn_label = "🛒 Buka Produk di TikTok Shop" if link_type == "product" else "🛒 Cek Showcase TikTok"
    tiktok_btn = (
        f'<p><a class="btn" href="{tiktok_url}" rel="nofollow sponsored">{btn_label}</a></p>'
        if tiktok_url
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
    body{{font-family:-apple-system,BlinkMacSystemFont,Segoe UI,sans-serif;max-width:640px;margin:24px auto;padding:0 16px;color:#222;background:#fafafa}}
    .card{{background:#fff;border-radius:16px;padding:18px;box-shadow:0 2px 10px rgba(0,0,0,.06)}}
    img{{width:100%;border-radius:12px;display:block;margin-bottom:14px}}
    .btn{{display:inline-block;background:#111;color:#fff;padding:10px 16px;border-radius:10px;text-decoration:none;font-weight:600;border-left:4px solid #fe2c55}}
    .back{{color:#666;font-size:14px}}
  </style>
</head>
<body>
  <div class="card">
    <img src="{img_url}" alt="{title_esc}">
    <h1>{title_esc}</h1>
    {tiktok_btn}
    <p>{body_text}</p>
    <p class="back"><a href="{html.escape(site_base)}/feed.xml">RSS Feed {html.escape(STORE_NAME)}</a></p>
  </div>
</body>
</html>
"""
    (ITEMS_DIR / f"{item['id']}.html").write_text(doc, encoding="utf-8")


def write_index_html(items: list[dict], site_base: str) -> None:
    cards = []
    for it in items[:12]:
        cards.append(
            f'<a class="card" href="{html.escape(it["link"])}">'
            f'<img src="{html.escape(it["image_url"])}" alt="{html.escape(it["title"])}">'
            f'<h3>{html.escape(it["title"])}</h3></a>'
        )
    doc = f"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>Katalog TikTok & RSS Feed — {html.escape(STORE_NAME)}</title>
  <link rel="alternate" type="application/rss+xml" title="{html.escape(STORE_NAME)} TikTok Catalog Feed" href="{html.escape(site_base)}/feed.xml">
  <style>
    body{{font-family:-apple-system,BlinkMacSystemFont,Segoe UI,sans-serif;max-width:900px;margin:24px auto;padding:0 16px;background:#fafafa;color:#222}}
    .grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:14px}}
    .card{{background:#fff;border-radius:14px;overflow:hidden;text-decoration:none;color:inherit;box-shadow:0 2px 8px rgba(0,0,0,.05)}}
    .card img{{width:100%;aspect-ratio:1/1;object-fit:cover;display:block}}
    .card h3{{font-size:14px;padding:10px;margin:0}}
    code{{background:#eee;padding:2px 6px;border-radius:6px}}
  </style>
</head>
<body>
  <h1>{html.escape(STORE_NAME)} — TikTok Catalog RSS Feed</h1>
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
    ET.SubElement(channel, "description").text = (
        f"Feed katalog produk terbaru {STORE_NAME} khusus TikTok lengkap dengan gambar kolase & link TikTok Affiliate."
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

        mt = ET.SubElement(entry, "{http://search.yahoo.com/mrss/}thumbnail")
        mt.set("url", it["image_url"])

    ET.indent(rss, space="  ")
    xml_bytes = ET.tostring(rss, encoding="utf-8", xml_declaration=True)
    FEED_FILE.write_bytes(xml_bytes)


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
        return {"seen_web_slugs": [], "items": [], "daily_date": "", "daily_count": 0}
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"seen_web_slugs": [], "items": [], "daily_date": "", "daily_count": 0}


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


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true", help="Lewati batas jam aktif/kuota harian")
    parser.add_argument("--refresh-only", action="store_true", help="Perbarui caption & link TikTok pada item yang sudah ada tanpa scrape baru")
    parser.add_argument("--use-raw", action="store_true", help="Gunakan raw.githubusercontent.com untuk gambar")
    args = parser.parse_args()

    site_base = DEFAULT_SITE_BASE_URL
    media_base = RAW_MEDIA_BASE_URL if args.use_raw else site_base
    tiktok_config = load_tiktok_links()

    state = load_state()
    seen_slugs = list(state.get("seen_web_slugs") or [])
    items = list(state.get("items") or [])
    now_utc = datetime.now(timezone.utc)
    is_initial = not items

    # Selalu sinkronkan item lama saat tiktok_affiliate_links.json berubah atau masih ada link Shopee
    refreshed_count = 0
    for it in items:
        if refresh_item_caption_for_tiktok(it, tiktok_config):
            refreshed_count += 1
    if refreshed_count:
        print(f"[TIKTOK] Memperbarui {refreshed_count} item sesuai tiktok_affiliate_links.json (bebas Shopee).")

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
            img_path = MEDIA_DIR / f"{item_id}.jpg"
            size = download_collage(bundle["photos"], img_path, max_photos=4)
            if size <= 0:
                print(f"  [SKIP] {slug}: gagal unduh foto")
                continue

            tiktok_url, link_type = resolve_tiktok_link(
                bundle.get("title", ""),
                slug,
                tiktok_config=tiktok_config,
            )
            headline, description = build_caption(bundle, tiktok_url, link_type)
            pub_time = (now_utc - timedelta(seconds=added)).strftime("%Y-%m-%dT%H:%M:%SZ")
            item = {
                "id": item_id,
                "guid": f"humaira-web-{slug}",
                "title": headline,
                "description": description,
                "link": f"{site_base}/items/{item_id}.html",
                "image_url": f"{media_base}/media/{item_id}.jpg",
                "image_bytes": size,
                "tiktok_url": tiktok_url,
                "tiktok_link_type": link_type,
                "published_at": pub_time,
            }
            items.insert(0, item)
            added += 1
            tag = link_type or "no-link"
            print(f"  [ADD] {headline} | tiktok={tag} | kolase={size} bytes")

    items.sort(key=lambda x: x["published_at"], reverse=True)
    items = items[:MAX_FEED_ITEMS]
    seen_slugs = seen_slugs[-500:]

    if added > 0 or refreshed_count > 0 or not FEED_FILE.exists():
        for it in items:
            it["link"] = f"{site_base}/items/{it['id']}.html"
            it["image_url"] = f"{media_base}/media/{it['id']}.jpg"
            write_item_html(it, site_base)
        cleanup_old_assets(items)
        write_index_html(items, site_base)
        write_rss_xml(items, site_base)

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
        print(f"[OK] Feed diperbarui: +{added} item baru, {refreshed_count} item disinkronkan (total {len(items)} item).")
    else:
        print("[OK] Belum ada produk baru.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
