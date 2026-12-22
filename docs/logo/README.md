# OtelRadar logosu: "Kartlı kilit"

Otel odasının kapı kilidi; kart okuyucunun yerinde bir radar ekranı var. Yazılar çizgiye dönüştürülmüştür; yazı tipi kurmak gerekmez.

| Ne için | Dosya |
|---|---|
| Web, belge, sunum | `svg/yatay-renkli.svg`, `png/yatay-renkli.png` |
| Koyu zemin | `*-koyu-zemin` |
| Dar ya da kare alan | `dikey-*` |
| Yalnız işaret | `isaret-*` |
| Tek renk baskı, kaşe | `*-siyah`, `*-beyaz` |
| Matbaa | `yatay-renkli.pdf`, `dikey-renkli.pdf` (RGB) |
| Uygulama simgesi | `png/simge-lacivert-*.png`; mağaza için köşesiz `png/simge-magaza-1024.png` |
| Sosyal medya profili, paylaşım | `png/simge-magaza-1024.png`, `png/paylasim-1200x630.png` |
| Tarayıcı sekmesi | `favicon.ico`, `png/favicon-*.png` (sade çizim) |

- Renkler: lacivert `#0a1848`, mercan `#ff6f4e`, beyaz `#ffffff`.
- 40 piksel ve altında `simge-kucuk` kullanılır. Logonun çevresinde en az kapı kolunun kalınlığı kadar boşluk bırakın.
- SVG'leri `python scripts/make_brand_assets.py` üretir; PNG ve PDF'ler onlardan alınmıştır.
