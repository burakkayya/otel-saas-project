---
name: OtelRadar
description: Halka açık veriyle her sabah gerekçeli oda fiyatı önerisi; gökyüzü altında, tek bakışta okunan bir panel.
colors:
  night: "#0a1848"
  deep-blue: "#1b3a94"
  sky: "#3f63c6"
  dusk: "#ef9a78"
  sand: "#ffcf98"
  mist: "#edf1f9"
  surface: "#ffffff"
  surface-2: "#f5f8fd"
  surface-3: "#e6ecf8"
  ink: "#0b1b3a"
  ink-2: "#3e4d72"
  muted: "#56648a"
  line: "#d8e0f0"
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
    fontSize: "clamp(5.4rem, 12vw, 9.4rem)"
    fontWeight: 780
    lineHeight: 0.98
    letterSpacing: "-0.04em"
  headline:
    fontFamily: "Bricolage Grotesque, Instrument Sans, system-ui, sans-serif"
    fontSize: "clamp(1.9rem, 3.4vw, 2.9rem)"
    fontWeight: 720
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
  s: "8px"
  m: "12px"
  l: "22px"
  pill: "999px"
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
    rounded: "11px"
    padding: "11px 13px"
  panel:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.l}"
    padding: "20px 28px 28px"
  nav-item-active:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
---

# Design System: OtelRadar

> Kaynak: `app/static/css/app.css`, `app/static/css/site.css`, `app/static/js/horizon.js`, `app/templates/partials/ui.html`.
> Ön madde açık temadır; koyu tema karşılıkları `app.css` içindeki `[data-theme="dark"]` bloğundadır. "Sabah İskelesi"
> görünümünün yerini aldı (22 Aralık 2026).

## Overview

**Creative North Star: "Ufuk"**

Önümüzdeki geceler bir ufuk çizgisidir. Her ekranın üstünde bir gökyüzü durur; soru ve cevap göğün içindedir, çalışma
yüzeyleri göğün altından yükselir. Fiyatlar tepe, talep güneştir: talep arttıkça güneş yükselir ve gök ısınır.

**Sadelik kuralı:** ilk bakışta yalnızca cevap ve yapılacak iş görünür. Grafik, puan, yöntem, geçmiş ve gelişmiş ayar kapalı
bir ayrıntı bölümünde durur; başlığın yanındaki ipucu, açmadan özetini söyler.

## Colors

- **Gökyüzü** (`--k1`…`--k5`): bölüm başına bir saat. Bugün gün batımı (`sky-dusk`), Öneriler mavi saat (`sky-blue`), Pazar
  gündüz (`sky-noon`), Sonuçlar şafak (`sky-dawn`), Ayarlar gece (`sky-night`). Beyaz metin yalnızca ilk üç durağın üstünde durur.
- **Mercan** (`--cta`): birincil düğme ve "yükselt". Üzerindeki metin koyudur (`--on-cta`). Süsleme için kullanılmaz.
- **Yön**: yükselt mercan, indir mavi (`--down`), koru yeşil (`--good`). Her zaman ikon ve yazıyla birlikte.
- **Grafik serileri**: 1 öneri (mavi), 2 şu anki fiyatınız (kiremit), 3 rakiplerin ortası (turkuaz), 4 elle eklenen rakip.
  Sıra hiçbir ekranda değişmez. Talep takvimi `--seq-1…6` ile soğuktan sıcağa gider.
- **Zemin**: açık mavi-gri (`--bg`), beyaz yüzey. Koyu temada gece laciverti; mercan aynı kalır.

## Typography

Bricolage Grotesque başlık ve rakamda, Instrument Sans metin ve tabloda; ikisi de yerel sunulur (SIL OFL). Ekranın cevabı
olan rakam çok iri yazılır, ondan sonraki kademe belirgin biçimde küçüktür. Fiyat, yüzde ve sayılar `tabular-nums` kullanır.

## Layout

- Kenar menü yoktur. Ana menü göğün üstünde yatay kapsüllerdir (otelde 5, yönetimde 6 öğe); 900 px altında ekranın altına
  sabitlenir. Hesap, abonelik, tema ve çıkış sağ üstteki hesap menüsündedir.
- Bölümün diğer ekranları başlığın altındaki sekmelerdedir (`.subnav`).
- İçerik göğe 62 px biner. Genişlik: 1184 px; form ekranları `narrow` 824 px, geniş tablolar `wide` 1504 px.
- Geniş tablolar `.table-wrap` içinde kayar; sayfa yatay kaymaz.

## Elevation & Depth

Yüzeyler kenarlıksızdır ve tek bir yumuşak gölgeyle (`--shadow`) zeminden ayrılır. Göğün içindeki kutular yarı saydam koyu
lacivert dolgudur; bulanıklık (cam) etkisi kullanılmaz.

## Components

### Ufuk sahnesi (Signature, `horizon.js`)
60 gece. Ön sırt önerilen fiyat, arka sırt rakiplerin ortası, noktalı çizgi şu anki fiyat, mercan noktalar en az %8 yükseltme
fırsatı. Fare, dokunma ya da ok tuşlarıyla gezilir; fiyat, neden, güven ve "Gerekçeyi incele" bağlantısı o geceye geçer. Oda
tipi seçilince sırtlar yeni odaya dönüşür. "Önce bunlara bakın" satırına gelince ufukta o gece işaretlenir. Bu gecenin
cevabını sunucu yazar; betik çalışmasa da görünür. Tanıtım ve giriş ekranları aynı sahneyi örnek veriyle kullanır.

### Diğer parçalar
- **Fiyat hareketi** (`ui.move`): boş uç şu anki fiyat, dolu uç öneri; listede ortak ölçek.
- **Geceler şeridi** (`.nights`): öneri çubuğu, üstündeki çizgi şu anki fiyat; her çubuk bağlantıdır.
- **Fiyat aralığı** (`.pband`): öneri ayrıntısında izin verilen aralık, öneri ve şu anki fiyat.
- **Fiyat sıralaması** (`.lineup`): bu gece siz ve rakipler tek çizgide.
- **Karşılaştırma** (`.versus`): iki çubuk ve 1,00 referans çizgisi.
- **Gelir kuleleri** (`.towers`): yönetim özetinde aylar.
- **Rakip radarı** (`ui.radar`): her temada gece göğü; merkezde oteliniz (mercan elmas).
- **Ayrıntı bölümü** (`ui.more`), **işlem menüsü** (`ui.menu`), **rakam satırı** (`ui.facts`, en çok dört rakam).
- **Logo "Kartlı kilit"**: otel odasının kapı kilidi; kart okuyucunun yerinde radar ekranı, mercan kapı kolu. 40 piksel ve
  altında tek halkalı sade çizim. Dosyalar `docs/logo/` içinde, `scripts/make_brand_assets.py` üretir.

## Motion

- Gösterişli hareket iki yerdedir: Bugün ufku (oturumda bir kez yükselir) ve tanıtım açılışı.
- Diğer ekranlarda kısa ve anlamlı: sayfa geçişinde gök renk değiştirir, etkin menü kapsülü kayar, içerik alttan yükselir;
  çubuklar ve fiyat hareketleri bir kez dolar; ayrıntı bölümleri yumuşak açılır.
- Eğri `--ease` (üstel yavaşlama); zıplama yok. `prefers-reduced-motion` tercihinde hepsi kapalıdır.

## Do's and Don'ts

- **Do** her ekranı tek cevapla aç; gerisini `ui.more` içine koy ve ipucuna özetini yaz.
- **Do** gündelik söz kullan: "rakiplerin ortası", "sapma"; P25, MAPE, DiD gibi terimleri ekrana yazma.
- **Do** Türkçe biçim kullan (€1.234, %12, 1 Kas Paz); eksi için "−".
- **Do** her etki rakamını "tahmini" etiketi ve güven rozetiyle göster; demo veri şeridini her ekranda tut.
- **Don't** bir uyarıyı ya da hatayı kapalı bölümde saklama.
- **Don't** mercanı süsleme, hata ya da uyarı için kullanma.
- **Don't** göğün alt iki rengi üzerine beyaz metin koyma; gerekirse koyu dolgu ver.
- **Don't** kalan oda düşüşünü satış olarak gösterme; "ek kâr", "kurtarılan gelir" gibi ifadeler kullanma.
- **Don't** harici CDN'den yazı tipi, ikon veya betik yükleme; çift y eksenli grafik çizme.
