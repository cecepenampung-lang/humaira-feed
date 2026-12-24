# Humaira Store — Public TikTok RSS Feed

Repo publik khusus untuk menampung **RSS 2.0 Feed**, **gambar kolase produk**, dan **halaman Open Graph** bagi otomasi **Publer → TikTok (`HUMAIRA STORE06`)**.

> **Keamanan:** Repo ini **tidak berisi token, `.env`, webhook, atau ID grup privat**. Seluruh pipeline Telegram/Make.com + Shopee Affiliate tetap berjalan terpisah di repo privat `katalog-sync`.

## URL RSS (Publer)
- GitHub Pages (disarankan, MIME `application/xml` + `og:image`): `https://cecepenampung-lang.github.io/humaira-feed/feed.xml`
- Raw GitHub (alternatif): `https://raw.githubusercontent.com/cecepenampung-lang/humaira-feed/main/feed.xml`

## Mengatur Link Affiliate TikTok (`tiktok_affiliate_links.json`)
Edit file `tiktok_affiliate_links.json` langsung dari GitHub:
```json
{
  "default_showcase_url": "https://vt.tiktok.com/...",
  "products": {
    "alunaya mukena": "https://vt.tiktok.com/...",
    "fareeha mukena": "https://vt.tiktok.com/..."
  }
}
```
- Jika nama produk cocok dengan kata kunci di `products`, link produk Affiliate TikTok tersebut otomatis dipakai di caption & halaman produk.
- Jika belum ada link produk spesifik, sistem otomatis memakai `default_showcase_url`.
- **Tidak ada link Shopee** di feed ini agar jangkauan TikTok FYP tetap aman.
