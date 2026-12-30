---
name: OtelRadar
description: Halka açık veriyle her sabah gerekçeli oda fiyatı önerisi; gerçek Türkiye haritası ve otel cephesi üzerinde, tek bakışta okunan bir panel.
colors:
  night: "#0a1848"
  sea: "#0c1c53"
  land: "#d4c5a8"
  shutter: "#2f57c6"
  lamp: "#ffd98a"
  lamp-high: "#ff9a5e"
  mist: "#eff3f9"
  surface: "#ffffff"
  surface-2: "#f5f7fb"
  surface-3: "#e6ebf5"
  ink: "#0d1a38"
  ink-2: "#414e6b"
  muted: "#55627f"
  line: "#d5dcea"
  coral: "#ff6f4e"
  on-coral: "#2b0a02"
  brand: "#1f49bd"
  lower: "#4b74dc"
  good: "#0b6b4f"
  warn: "#865000"
  bad: "#b3261e"
  series-1: "#2f5fe0"
  series-2: "#dc5230"
  series-3: "#0f8f9c"
  series-4: "#b97a00"
typography:
  figure-hero:
    fontFamily: "Bricolage Grotesque, Instrument Sans, system-ui, sans-serif"
    fontSize: "clamp(4rem, 7vw, 5.7rem)"
    fontWeight: 750
    lineHeight: 0.86
    letterSpacing: "-0.04em"
  headline:
    fontFamily: "Bricolage Grotesque, Instrument Sans, system-ui, sans-serif"
    fontSize: "clamp(1.75rem, 3vw, 2.45rem)"
    fontWeight: 700
    lineHeight: 1.05
    letterSpacing: "-0.035em"
  title:
    fontFamily: "Bricolage Grotesque, Instrument Sans, system-ui, sans-serif"
    fontSize: "1.32rem"
    fontWeight: 700
    lineHeight: 1.3
  body:
    fontFamily: "Instrument Sans, system-ui, -apple-system, Segoe UI, Roboto, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.55
  label:
    fontFamily: "Instrument Sans, system-ui, sans-serif"
    fontSize: "0.85rem"
    fontWeight: 600
    lineHeight: 1.3
rounded:
  s: "5px"
  m: "7px"
  l: "10px"
spacing:
  s: "8px"
  m: "12px"
  l: "20px"
  xl: "28px"
components:
  button-primary:
    backgroundColor: "{colors.coral}"
    textColor: "{colors.on-coral}"
    rounded: "{rounded.m}"
    padding: "10px 18px"
  button-secondary:
    backgroundColor: "{colors.surface-3}"
    textColor: "{colors.ink}"
    rounded: "{rounded.m}"
    padding: "10px 18px"
  input:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.m}"
    padding: "11px 13px"
  panel:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.l}"
    padding: "20px 28px 28px"
  nav-item-active:
    backgroundColor: "rgba(255, 255, 255, .14)"
    textColor: "{colors.surface}"
    rounded: "{rounded.m}"
---

# Design System: OtelRadar

> Kaynak: `app/static/css/app.css`, `app/static/css/site.css`, `app/static/js/scene.js`, `app/static/js/facade.js`,
> `app/templates/partials/ui.html`, `app/services/turkey_map.py`. Ön madde açık temadır; koyu tema karşılıkları `app.css`
> içindeki `[data-theme="dark"]` bloğundadır. "Ufuk" görünümünün yerini aldı (26 Aralık 2026).

## Overview

**Creative North Star: "Harita ve cephe"**

Ürünün iki gerçeği vardır: otelin çevresi ve otelin geceleri. Çevre, gerçek bir Türkiye haritasıdır; geceler, otel
cephesindeki pencerelerdir. Süs olarak konmuş hiçbir şekil yoktur: haritadaki kıyı, yol ve yükselti gerçektir, ışığı yanan
pencere fiyatı değişmesi gereken gecedir.

**Sadelik kuralı:** ilk bakışta yalnızca cevap ve yapılacak iş görünür. Grafik, puan, yöntem, geçmiş ve gelişmiş ayar kapalı
bir ayrıntı bölümünde durur; başlığın yanındaki ipucu, açmadan özetini söyler.

**Türkiye'nin tamamı:** tasarım kıyıya göre kurulmaz. Her yeni harita ya da örnek kıyıda (Bodrum), şehirde (İstanbul), iç
bölgede (Kapadokya) ve dağda (Uludağ) denenir. Metinlerde deniz, yaz ya da tatil varsayılmaz.

## Colors

- **Gece laciverti** (`#0a1848`): üst menü, sayfa başlığı, tanıtım açılışı. Üzerinde beyaz metin.
- **Harita**: deniz lacivert basamaklar, kara kum rengi, yükselti basamakları, beyaz yollar. Başlıklarda aynı haritanın sakin
  lacivert çizimi (`cizgi`) kullanılır.
- **Mercan** (`--cta`): birincil düğme, sizin oteliniz, seçili gece ve "yükselt". Üzerindeki metin koyudur (`--on-cta`).
- **Pencere ışığı**: sarı yükseltin, turuncu %15'ten çok yükseltin, mavi indirin, karanlık uygun, kapalı panjur fiyat
  gözlenmedi. Lejant cephenin hemen altındadır; aynı bilgi başlıkta ve düğmenin adında da yazar.
- **Yön**: yükselt mercan, indir mavi (`--down`), koru yeşil (`--good`). Her zaman ikon ve yazıyla birlikte.
- **Grafik serileri**: 1 öneri (mavi), 2 şu anki fiyatınız (kiremit), 3 rakiplerin ortası (turkuaz), 4 elle eklenen rakip.
  Sıra hiçbir ekranda değişmez. Talep takvimi `--seq-1…6` ile soğuktan sıcağa gider.
- **Zemin**: açık mavi-gri (`--bg`), beyaz yüzey. Koyu temada gece laciverti; mercan aynı kalır.

## Typography

Bricolage Grotesque başlık ve büyük rakamda, Instrument Sans metin ve tabloda; ikisi de yerel sunulur (SIL OFL). Ekranın
cevabı olan rakam iri yazılır, ondan sonraki kademe belirgin biçimde küçüktür. Fiyat, yüzde ve sayılar `tabular-nums` kullanır.

## Layout

- Kenar menü yoktur. Ana menü lacivert üst çubuktadır (otelde 5, yönetimde 6 öğe); 900 px altında ekranın altına sabitlenir.
  Son tarama saati, bildirimler ve hesap menüsü sağdadır.
- Sayfa başlığının arkasında otelin kendi çevresinin haritası durur; yönetimde ve konumu bilinmeyen otelde ülke haritası.
  Bugün ekranında başlık sadedir (`plain`), çünkü sahne cephedir.
- Bölümün diğer ekranları başlığın altındaki sekmelerdedir (`.subnav`).
- Genişlik: 1200 px; form ekranları `narrow`, geniş tablolar `wide`. Geniş tablolar `.table-wrap` içinde kayar; sayfa kaymaz.

## Elevation & Depth

Yüzeyler 1 px kenarlıkla ayrılır, gölge yoktur. Gölge yalnızca gerçekten üstte duran şeydedir: harita etiketi, açılan menü,
tanıtımdaki ana ürün görüntüsü. Cam ve bulanıklık kullanılmaz. Köşeler küçüktür (5, 7, 10 px).

## Components

### Harita (Signature, `turkey_map.py`, `ui.scene_map`)
OpenStreetMap ve açık yükselti verisinden, internetsiz çizilen SVG resmi: kıyı, göller, yükselti, ana yollar, 81 il ve
yerleşimler. Resim `<img>` olarak gelir; yer adları ve fiyat etiketleri sayfadaki yazıdır, otele göre piksel konumundadır.
`© OpenStreetMap katkıcıları` atfı haritanın olduğu her yerde durur (`ui.map_credit`). Tanıtımda gündüz haritası radarın
taradığı yayın içinde açılır, yazının altı her yerde lacivert kalır. Yer ve gece seçimi JS olmadan da bağlantıyla çalışır.

### Otel cephesi (Signature, `facade.py`, `facade.js`)
Her pencere bir gece: üstünde gün, içinde ışık, korkulukta fiyat. Tıklama ya da ok tuşlarıyla gezilir; altındaki cevap satırı
(`.answer-row`) o gecenin fiyatını, ne yapılacağını, nedenini ve toplama tablosunu gösterir. Oda tipi seçilince bütün cephe
değişir. İlk gecenin cevabını sunucu yazar.

### Toplama tablosu (`.sum`, `facade.price_sum`)
Rakiplerin ortasından önerilen fiyata birkaç satır. Yuvarlanmış satırlar her zaman tam tutar.

### Diğer parçalar
- **Rakip haritası** (`.comp-map`, `analytics.rival_map`): numaralar listedeki rakiplerdir; satırın üzerine gelince haritada
  işaretlenir. Çok uzak rakip kenarda kesik çizgili durur.
- **Ülke haritası** (`.overview`): yönetim özetinde illere göre izlenen oteller.
- **Fiyat hareketi** (`ui.move`): boş uç şu anki fiyat, dolu uç öneri; listede ortak ölçek.
- **Geceler şeridi** (`.nights`), **fiyat aralığı** (`.pband`), **fiyat sıralaması** (`.lineup`), **karşılaştırma** (`.versus`).
- **Ayrıntı bölümü** (`ui.more`), **işlem menüsü** (`ui.menu`), **rakam satırı** (`ui.facts`, en çok dört rakam).
- **Logo "Kartlı kilit"**: otel odasının kapı kilidi; kart okuyucunun yerinde radar ekranı, mercan kapı kolu. 40 piksel ve
  altında tek halkalı sade çizim. Dosyalar `docs/logo/` içinde, `scripts/make_brand_assets.py` üretir.

## Motion

- İki yerde: tanıtımda radarın taraması ve yer değişimi, Bugün'de pencerelerin sırayla yanması.
- Diğer ekranlarda kısa ve anlamlı: çubuklar ve fiyat hareketleri bir kez dolar; ayrıntı bölümleri yumuşak açılır.
- Eğri `--ease` (üstel yavaşlama); zıplama yok. `prefers-reduced-motion` tercihinde hepsi kapalıdır.

## Phone App

The iOS and Android app (`mobile/`) uses the same colours, type and hotel-front motif, drawn with native parts: system tab bar, navigation bar, alerts, switches and share sheet. Tokens live in `mobile/src/lib/theme.ts`. Targets are at least 44 pt / 48 dp, text follows the phone's size setting, and colour never carries meaning alone. The app shows no prices for our own plans and no way to buy or sign up.

## Do's and Don'ts

- **Do** her ekranı tek cevapla aç; gerisini `ui.more` içine koy ve ipucuna özetini yaz.
- **Do** gündelik söz kullan: "rakiplerin ortası", "sapma"; P25, MAPE, DiD gibi terimleri ekrana yazma.
- **Do** Türkçe biçim kullan (€1.234, %12, 1 Kas Paz); eksi için "−".
- **Do** her etki rakamını "tahmini" etiketi ve güven düzeyiyle göster; demo veri şeridini her ekranda tut.
- **Don't** bir uyarıyı ya da hatayı kapalı bölümde saklama.
- **Don't** mercanı süsleme, hata ya da uyarı için kullanma.
- **Don't** haritanın açık renkli karası üzerine beyaz metin koyma; etiket ya da lacivert zemin kullan.
- **Don't** gerçek olmayan süs çizimi, gökyüzü geçişi, parıltı ve cam etkisi ekleme.
- **Don't** kalan oda düşüşünü satış olarak gösterme; "ek kâr", "kurtarılan gelir" gibi ifadeler kullanma.
- **Don't** harici CDN'den yazı tipi, ikon, harita ya da betik yükleme; çift y eksenli grafik çizme.
