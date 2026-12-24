# Humaira Store — Public RSS Feed

Repo publik khusus untuk menampung **RSS 2.0 Feed**, **gambar kolase produk**, dan **halaman Open Graph** bagi otomasi Publer Professional.

> **Keamanan:** Repo ini **tidak berisi token, `.env`, webhook, atau ID grup privat**. Seluruh pipeline Telegram/Make.com tetap berjalan di repo privat terpisah.

## URL RSS (Publer)
- GitHub Pages (disarankan, MIME `application/xml` + `og:image`): `https://cecepenampung-lang.github.io/humaira-feed/feed.xml`
- Raw GitHub (alternatif): `https://raw.githubusercontent.com/cecepenampung-lang/humaira-feed/main/feed.xml`

## Cara Kerja
- GitHub Actions berjalan otomatis setiap **30 menit** (`update-feed.yml`).
- Mengambil produk terbaru dari `https://www.faniahijab.id/` (otomatis skip stok `0`), menjaga kuota aman (`1` produk baru/run, `07:00–22:00 WIB`, maks `8`/hari).
- Menggabungkan maks `4` foto menjadi `1` gambar kolase tanpa terpotong di `media/`.
- Menyusun caption **Humaira Store** + link dinamis **Shopee Affiliate** (`an_redir`) ke `feed.xml` dan `items/*.html`.
