#!/usr/bin/env python3
"""
Scraper produk publik https://www.faniahijab.id/ untuk generator RSS Feed publik Humaira Store (tanpa secret/token).
"""

import html
import json
import re
import urllib.request

DEFAULT_WEB_BASE_URL = "https://www.faniahijab.id"
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"


def fetch_html(url: str, timeout: int = 25) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def format_rupiah(amount: int) -> str:
    return "Rp " + f"{int(amount):,}".replace(",", ".")


def format_price_range(prices: list[int]) -> str:
    uniq = sorted({int(p) for p in prices if p and int(p) > 0})
    if not uniq:
        return ""
    if len(uniq) == 1:
        return format_rupiah(uniq[0])
    return f"mulai {format_rupiah(uniq[0])}"


def fetch_latest_product_slugs(base_url: str = DEFAULT_WEB_BASE_URL) -> list[str]:
    """Ambil daftar slug produk terbaru dari halaman utama (terurut dari terbaru)."""
    page = fetch_html(base_url.rstrip("/") + "/")
    # Fokus pada bagian sebelum footer
    pattern = r'href="https?://(?:www\.)?faniahijab\.id/produk/([a-zA-Z0-9-]+)"'
    slugs = list(dict.fromkeys(re.findall(pattern, page)))
    return slugs


def _parse_product_page_json(main_section: str) -> dict:
    marker = "productPage(JSON.parse('"
    idx = main_section.find(marker)
    if idx < 0:
        return {}
    raw = html.unescape(main_section[idx + len(marker) : idx + 60000])
    decoded = (
        raw.replace(r"\u0022", '"')
        .replace(r"\u0027", "'")
        .replace(r"\u0026", "&")
        .replace(r"\\/", "/")
        .replace(r"\/", "/")
    )
    try:
        data, _ = json.JSONDecoder().raw_decode(decoded)
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return {}


def _extract_category(main_section: str) -> str:
    after_h1 = main_section.split("<h1")[-1] if "<h1" in main_section else main_section
    m2 = re.search(
        r'href="[^"]*/kategori/[^"]*"[^>]*>(.*?)</a>',
        after_h1,
        re.S,
    )
    if m2:
        txt = re.sub(r"<[^>]+>", "", m2.group(1))
        return html.unescape(txt).strip()
    return ""


def fetch_product_bundle(slug: str, base_url: str = DEFAULT_WEB_BASE_URL) -> dict | None:
    """
    Ambil detail 1 produk dari faniahijab.id dan kembalikan dalam format bundle
    yang kompatibel langsung dengan sync.py (create_collage + build_copywriting).
    Mengembalikan None jika stok kosong (0) atau halaman tidak valid.
    """
    url = f"{base_url.rstrip('/')}/produk/{slug}"
    page = fetch_html(url)
    main_section = page.split("Produk sejenis")[0]

    m_title = re.search(r"<h1[^>]*>(.*?)</h1>", main_section, re.S)
    title_raw = re.sub(r"<[^>]+>", "", m_title.group(1)).strip() if m_title else ""
    title = html.unescape(re.sub(r"\s+", " ", title_raw)).strip()
    if not title:
        return None

    data = _parse_product_page_json(main_section)
    total_stock = int(data.get("total_stock") or 0)
    variants = data.get("variants") or []
    colors = data.get("colors") or []

    if total_stock <= 0:
        # Hitung ulang dari variants/colors bila field total_stock kosong
        total_stock = sum(int(v.get("stock") or 0) for v in variants) or sum(
            int(c.get("stock") or 0) for c in colors
        )
    if total_stock <= 0:
        return None

    category = _extract_category(main_section)

    # Harga asli dari varian yang masih ready
    prices = [
        int(v["price"])
        for v in variants
        if int(v.get("stock") or 0) > 0 and v.get("price")
    ]
    if not prices:
        prices = [int(v["price"]) for v in variants if v.get("price")]
    price_text = format_price_range(prices)

    # Kumpulkan foto produk (primary_image dulu, lalu foto galeri utama tanpa related products)
    photos: list[str] = []
    primary = data.get("primary_image")
    if isinstance(primary, str) and primary.startswith("http"):
        photos.append(primary)
    for c in colors:
        img = c.get("image")
        if isinstance(img, str) and img.startswith("http") and img not in photos:
            photos.append(img)
    for u in re.findall(
        r'https://(?:www\.)?faniahijab\.id/(?:storage/products|legacy-uploads)/[^"\'\s\)]+',
        main_section,
    ):
        u_clean = html.unescape(u)
        if u_clean not in photos:
            photos.append(u_clean)

    # Skip bila tidak ada foto sama sekali
    if not photos:
        return None

    # Rangkai baris stok warna yang masih ready (stock > 0)
    stock_lines: list[str] = []
    for c in colors:
        cname = str(c.get("name") or "").strip().title()
        cstock = int(c.get("stock") or 0)
        if cname and cstock > 0:
            stock_lines.append(f"{cname}: {cstock} pcs")

    if not stock_lines and variants:
        by_color: dict[str, int] = {}
        for v in variants:
            cname = str(v.get("color") or "").strip().title()
            st = int(v.get("stock") or 0)
            if cname and st > 0:
                by_color[cname] = by_color.get(cname, 0) + st
        stock_lines = [f"{k}: {v} pcs" for k, v in by_color.items()]

    # Bentuk teks kompatibel build_copywriting (tanpa URL/kontak supplier)
    text_lines = [f"{title} {price_text}".strip()]
    text_lines.extend(stock_lines)

    # Numeric hash stabil untuk penamaan file kolase sementara
    stable_id = abs(hash(slug)) % 900_000 + 100_000

    return {
        "source": "web",
        "slug": slug,
        "id": stable_id,
        "last_id": stable_id,
        "date": "",
        "title": f"{title}" + (f" ({category})" if category and False else ""),
        "category": category,
        "key": re.sub(r"[^a-z0-9]+", " ", slug.lower()).strip()[:30],
        "price": price_text,
        "total_stock": total_stock,
        "texts": ["\n".join(text_lines)],
        "photos": photos,
        "videos": [],
        "post_ids": [],
        "url": "",  # Sengaja dikosongkan agar link supplier tidak ikut ke caption pembeli
    }
