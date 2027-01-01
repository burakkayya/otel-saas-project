# Yapılanlar

Tarih: 1 Kasım 2026 · Kaynak: `otel-fiyatlandirma-proje-dokumani.md` (v1.0)

Bu belge, proje dokümanındaki MVP kapsamının nasıl hayata geçirildiğini ve dokümana göre bilinçli olarak
yapılan farklılıkları listeler. Açık kalan konular için: [`ACIK_KONULAR.md`](ACIK_KONULAR.md).

## 1. Teknoloji yığını (doküman 4.1)

| Katman | Dokümandaki öneri | Uygulanan |
|---|---|---|
| Dil | Python 3.12 | Python 3.12 (Docker); 3.13 ile de test edildi |
| Web/API | FastAPI | FastAPI + Jinja şablonları (ayrı frontend yok) |
| Veritabanı | PostgreSQL | PostgreSQL 16 (Docker). Geliştirme/test için SQLite da desteklenir |
| Veri işleme | pandas | **Kullanılmadı.** Ortalama/yüzdelik hesapları standart kütüphaneyle yapıldı; bağımlılık ve imaj boyutu küçüldü. Gelişmiş modellerde eklenebilir |
| Zamanlama | APScheduler veya cron | APScheduler, Docker'da ayrı `worker` servisi |
| Oda eşleme | Kural + LLM | Kural sözlüğü (TR/EN) + yalnızca belirsiz kayıtlar için LLM (anahtar varsa) |
| Arayüz | Basit şablonlar | Kendi tasarım sistemi, açık/koyu tema, mobil uyum, Chart.js grafikleri |

## 2. Veri modeli (doküman 7)

Dokümandaki 8 tablonun tamamı aynı alanlarla oluşturuldu: `hotels`, `room_types`, `rate_snapshots`,
`competitor_sets`, `price_suggestions`, `applied_observations`, `inventory_events`, `roi_estimates`.
Dokümana eklenen alanlar: `hotels.address/hotel_type/place_id/is_active`, `room_types.reviewed`,
`competitor_sets.distance_km/components/feedback`, `price_suggestions.user_action`, `roi_estimates.details`.

Uygulamanın çalışması için eklenen tablolar: `users`, `plans`, `subscriptions`, `invoices`, `hotel_settings`,
`notifications`, `compset_feedback` (compset isabeti), `demand_signals`, `events`, `fx_rates`, `job_runs`,
`api_usage`, `provider_costs`, `app_settings`, `compliance_items`, `audit_logs`.

## 3. Algoritmalar (doküman 5)

- **Compset (5.1):** puan = %40 mesafe + %25 yıldız + %15 oda tipi benzerliği + %20 fiyat bandı. 5 rakip;
  izole otelde yarıçap 5 → 12 → 30 → 80 km genişler. Elle eklenen rakipler korunur (`is_manual`), otelin
  "rakibimiz değil" dediği oteller bir daha önerilmez. Onay oranı "compset isabeti" olarak raporlanır.
- **Oda tipi eşleme (5.2):** Türkçe karakter normalizasyonlu kural sözlüğü; belirsiz adlar için LLM;
  `mapped_by` + `confidence` saklanır; güveni 0,75 altı kayıtlar yönetim inceleme kuyruğuna düşer;
  kıyaslama yalnızca aynı kategori içinde yapılır.
- **Mevsim katsayısı (5.3):** gözlenen aylık ortalama / genel ortalama; veri az olan aylarda bölgesel ön bilgi
  (Bodrum yaz yoğun, Antalya uzun sezon, Kapadokya dönemsel) ile harmanlanır.
- **Fiyat önerisi (5.4):** rakip medyanı ve dağılımı, kalan oda sinyali, talep skoru, mevsim katsayısı; taban ve
  tavan zorunlu; "maksimum kâr" P90 tabanlı ödeme istekliliği tahmini olarak uygulanır ve panelde dönüşüm
  verisi olmadığı açıkça yazılır; her öneri `model_version` ile kaydedilir.
  **Dokümana ek:** "konumlama endeksi" (otelin tarihsel fiyatı / rakip medyanı). Bu olmadan bir pansiyona
  resort fiyatı önerilebiliyordu (ilk denemede +%117 öneri görüldü).
- **Talep skoru:** %45 uçuş arama endeksi + %35 etkinlik etkisi + %20 tatil takvimi (resmi tatiller, bayramlar,
  köprü günleri, okul tatili, hafta sonu).

## 4. ROI ve başarı ölçümü (doküman 6, revize)

- Kalan oda düşüşü hiçbir yerde **satış** olarak sayılmıyor; arayüzde "satış ilerlemesi vekili" olarak ve
  uyarıyla gösteriliyor.
- **Öneriye uyum (6.1a):** gözlenen fiyat, gözlemden en az 1 saat önce üretilmiş son önerinin ±%tolerans
  bandında mı? `applied_observations` tablosu. Gelir iddiası değil, davranış ölçüsü olarak etiketli.
- **Kontrol grubu (6.1b):** fark-içinde-fark; abonelik öncesi 8 hafta ve sonrası; aynı ilde ±1 yıldız
  abone olmayan oteller; standart hata ile anlamlılık testi; 10'dan az kontrol oteli veya anlamsız sonuçta
  güven "düşük".
- **Etiketleme (6.1c):** tüm `roi_estimates` kayıtları `is_estimate = TRUE`; arayüzde "tahmini etki"; "ek kâr"
  veya "kurtarılan gelir" ifadesi hiçbir yerde yok (testle doğrulanıyor).
- **Backtest (6.2):** as_of = konaklama − öncül gün; yalnızca o gün bilinen veriyle öneri; gerçekleşen
  (konumlamaya göre ölçeklenmiş) piyasa medyanıyla MAPE, "bugünkü medyanı kopyala" kıyas yöntemi, yön isabeti,
  bant isabeti, talep–satış korelasyonu. Demo veride öneri bazı otellerde kıyası geçemiyor; bu dürüstçe
  gösteriliyor ve yönetim panelindeki deneme backtest ile ağırlıklar ayarlanabiliyor.

## 5. Ekranlar

**Herkese açık (8):** tanıtım, paketler, giriş, kayıt (2 adım: bilgiler → OTA kaydıyla eşleştirme), parola
sıfırlama talebi, KVKK, gizlilik, kullanım koşulları, hata sayfaları.

**Otel paneli (16):** panel, ilk kurulum, fiyat önerileri (liste/takvim), öneri ayrıntısı (şelale grafiği),
pazar fiyatları (fiyat/kalan oda ızgarası), rakip seti (harita, ekle/çıkar/onayla), talep ve sezon, oda tipleri,
uyum ve etki, backtest, raporlar (3 CSV), bildirimler, fiyat kuralları, abonelik, hesabım.

**Yönetim paneli (16):** özet, oteller, otel ayrıntısı (+ otel paneline yönetici olarak bakma), abonelikler,
paketler, faturalar, kullanıcılar (geçici parola), veri hattı, API ve maliyet (birim ekonomisi hesaplayıcı),
oda eşleme kuyruğu (toplu onay), öneri modeli (deneme backtest), etki ölçümü, talep ve etkinlikler, yasal
kontrol listesi (kanıt notu zorunlu), denetim kaydı, sistem ayarları (tarama kapsamı, ufuk).

**JSON API:** `/api/v1/me`, `/suggestions`, `/market`, `/demand`, `/admin/overview`; belgeler `/api/docs`.

## 5b. Görsel tasarım katmanı (2. tur)

- **Rakip radarı:** oteliniz merkezde; rakipler gerçek kerteriz ve mesafelerine göre (karekök ölçek) yerleşir,
  nokta büyüklüğü benzerlik puanı, sarı noktalar elle eklenen rakipler. Panelde, rakip setinde, tanıtım ve giriş
  sayfalarında kullanılır.
- **Fiyat bandı göstergesi:** taban–tavan bandı, öneri, mevcut fiyat ve rakip medyanı tek çizgide; panel
  kahraman alanında, haftalık tabloda, öneri listesinde ve öneri ayrıntısında.
- **KPI kutuları:** renkli ikon çipleri ve küçük eğilim grafikleri (sparkline).
- **Halka göstergeler:** öneriye uyum ve compset isabeti.
- **Isı haritaları:** pazar ızgarasında rakip fiyatının sizinkine göre farkı (ıraksak mavi/kırmızı), talep
  sayfasında 3 aylık talep takvimi (sıralı mavi, etkinlik günleri işaretli).
- **Grafikler:** öneri çizgisinin altında renk geçişi, fareyle dikey kılavuz çizgi, talep grafiğinde "Bugün"
  işareti.
- **Diğer:** otel adlarından otomatik renkli avatarlar, kayan bildirim kutuları (kendiliğinden kapanır),
  etkin menü vurgusu, tek seferlik sayfa açılış animasyonu ve öneri fiyatı sayacı (hareket azaltma tercihine
  uyar), yönetim panelinde 14 günlük veri hattı sağlık şeridi, tanıtım sayfasında ürün önizlemesi.
- Açık/koyu tema ve 390 px mobil genişlikte tüm ekranlar ekran görüntüsüyle kontrol edildi.

## 6. Veri sağlayıcıları

- **Demo sağlayıcı:** 72 kurgusal otel (Muğla 34, Antalya 38), deterministik fiyat/kalan oda/talep/kur üretimi,
  ara sıra oda kapatma (stop-sell) simülasyonu. Arayüzde her sayfada "Demo veri modu" uyarısı var.
- **Canlı istemciler:** RapidAPI (Makcorps/Caviar), Amadeus, PredictHQ, Google Places (New), Fixer, ECB.
  Yeniden deneme, hata kaydı, istek sayacı. Canlı modda eksik anahtar için sahte veriye düşülmez.
- **İstek sayacı:** demo modda bile "gerçek API kullanılsaydı yapılacak istek" sayılır; birim ekonomisi bu
  sayılarla ölçülür.

## 7. Güvenlik

PBKDF2-SHA256 parola özeti, oturum çerezi (HttpOnly, SameSite=Lax, üretimde Secure), tüm POST'larda CSRF,
giriş denemesi sınırı (5 deneme / 5 dk), açık yönlendirme koruması, rol ayrımı (otel / yönetici), başka otelin
verisine erişim engeli, güvenlik başlıkları, denetim kaydı, parola sıfırlamada hesap varlığı sızdırmama.

## 8. Testler (hepsi geçiyor)

| Takım | Sayı | Kapsam |
|---|---|---|
| Birim | 60 | oda eşleme, fiyat motoru, takvim, sezon, güvenlik, biçimlendirme, maliyet, demo ve canlı API istemcileri (sahte HTTP ile) |
| Entegrasyon | 118 | tüm servisler, tüm sayfalar (otel 19, yönetim 26), tüm form işlemleri, yetki, CSRF, kayıt akışı, CSV, JSON API, CLI, veri hattı işleri |
| Tarayıcı (E2E) | 7 | gerçek Chromium: tüm menü sayfaları, grafiklerin çizildiği, JS hatası olmadığı, tema, mobil menü, kayıt, yönetim akışları |

- SQLite **ve PostgreSQL 16** üzerinde 178/178 geçti; kod kapsamı ~%94.
- Tam ölçekli demo (72 otel, ~187.000 gözlem) PostgreSQL'de ~70 sn'de kuruluyor; günlük veri hattı ~4 sn;
  sayfalar 0,1 sn altında, backtest ekranı ~2,5 sn.
- Mobil (390 px) genişlikte tüm otel ve yönetim sayfalarında yatay taşma olmadığı otomatik kontrol edildi.

## 9. Geliştirme ortamı

- `docker-compose.yml`: `db` (PostgreSQL 16), `web` (ilk açılışta demo veri), `worker` (zamanlayıcı),
  isteğe bağlı `adminer`. `scripts/start.sh` yerel PostgreSQL'e karşı denendi.
- `.vscode/`: hata ayıklama yapılandırmaları, görevler (Docker, testler, demo veri, lint), önerilen eklentiler.
- `ruff` ile lint temiz.

## 10. Impeccable iyileştirme turu (2 Kasım 2026)

Dal `feat/impeccable-ui`. Süreç:
- `/impeccable init` → `PRODUCT.md`
- `/impeccable document` → `DESIGN.md` + `.impeccable/design.json`
- 45 ekran için çift ajanlı critique + audit → `docs/UI_AUDIT.md`
- plan → `docs/superpowers/plans/2026-11-02-impeccable-ui.md`

Mevcut kimlik korundu: kireç beyazı, liman laciverti, Ege mavisi, begonvil, Bricolage + Instrument Sans, rakip radarı.

**Tasarım sistemi (colorize, harden):**
- Zemin sıcak kireç badanasına çekildi.
- `--muted` WCAG AA'ya getirildi (3,78 → ≥4,6:1).
- Koyu temada birincil düğme dolgusu, begonvil üstü metin ve bilgi rengi düzeltildi; liman laciverti yüzeyler zeminden ayrışıyor.
- Yeni belirteçler: `--focus`, `--brand-fill`, `--on-bougain`, `--cal-up/--cal-down`.
- Görünür odak halkası (lacivert yüzeylerde açık renk). `::selection`, `caret-color` ve `accent-color` temaya bağlandı.

**Renk anlamları:**
- Önerilen fiyat düşüşü alarm kırmızısıyla değil, nötr rozet ve okla gösteriliyor.
- Begonvil yalnızca fiyat artırma fırsatı için kullanılıyor.
- Öneri takvimi begonvil ↔ gri-mavi ölçeğe geçti; ısı hücrelerinin metni her tonda AA.

**Dürüstlük (doküman 6):**
- Demo veri uyarısı artık **her ekranda**: tanıtım, giriş, kayıt ve hata sayfaları dahil.
- Tanıtımda demo modda "72 örnek (kurgusal) tesis" yazıyor.
- Backtest'te kalan oda düşüşü artık "satış" diye adlandırılmıyor.
- Etki kartı "anlamlı fark var/yok" ile başlıyor. Yönetimde ±2 SH aralığı, dönem ve nötr tonlu anlamlılık gösteriliyor.
- Paket maddeleri sınırlarla tutarlı ("Sınırsız" yerine 8 oda kategorisi). E-posta maddeleri "yakında" olarak işaretli.
  Eski varsayılan maddeler açılışta otomatik taşınıyor.

**Ana iş: "bu gecenin fiyatı ne olmalı ve neden":**
- Panel kahraman alanında 7 cümlecikli paragrafın yerini "Neden bu fiyat?" başlığı altında en etkili 3 etken aldı
  (`rationale_drivers`, sade Türkçe).
- Güven rozeti fiyatın yanında. Öneri listesinde de aynı sade etkenler var.

**Formlar ve erişilebilirlik:**
- 56 etiketsiz yönetim alanı etiketlendi.
- `type` niteliği olmayan inputlar artık stil alıyor.
- Hata ve uyarı bildirimleri kendiliğinden kapanmıyor.
- Kayıt eşleştirmede zayıf veya başka ilçedeki aday önceden seçilmiyor.
- KVKK onay metni "bilgilendirildim" oldu. Segment sekmelerinde `aria-current` var.
- Mobil menüde `aria-expanded`, Esc ile kapanma ve odak yönetimi var. "İçeriğe geç" bağlantısı eklendi.
- Atlanan başlık seviyeleri düzeltildi.

**Duyarlı düzen (adapt):**
- Herkese açık sayfalardaki 111 px mobil taşma giderildi.
- Öneri listesi, "Bu hafta" ve oda tipleri 560 px altında etiketli kartlara dönüşüyor.
- Yatay kayan tablolarda kenar ipucu var.
- Giriş ekranının mobil üst bilgisi düzenlendi.
- Mobilde üst çubuk yapışkan değil, bildirimler üstte.
- Rakip tablosunun aksiyonları artık kesilmiyor.

**Grafikler ve hareket (animate, quieter):**
- Chart.js `prefers-reduced-motion` tercihine uyuyor.
- Orkestralı sayfa animasyonu ve kahraman kart şeridi kaldırıldı. Radar tek tur tarıyor.
- 6 kritik grafiğe "Tablo olarak göster" eklendi (`ui.chart(..., table=True)`).
- Otel ayrıntısında kategori renkleri sabit sırada.
- Grafik ipuçlarında da gerçek eksi işareti (−) kullanılıyor.
- Radar lejantı eklendi. Uzak rakipler ölçeği bozmuyor.

**Yönetim (harden, onboard):**
- Abonelik, fatura, kullanıcı ve toplu eşleme işlemleri sonucu açıklayan onay istiyor. Yönetici kendini devre dışı bırakamıyor.
- Veri hattında tek birincil aksiyon var; iş adları Türkçe.
- Boş durumlar sonraki adımı öneriyor. Fiyatlar virgüllü ondalıkla düzenleniyor.

**Performans ve altyapı (optimize):**
- Yazı tipleri önden yükleniyor, Chart.js `defer` ile geliyor.
- Docker'da web sağlık denetimi tohumlama süresini (240 sn) bekliyor. Worker'daki anlamsız HTTP denetimi kapatıldı;
  ilk `docker compose up --build` bu makinede doğrulandı (ACIK_KONULAR 4.2).

**Doğrulama:**
- `scripts/ui_snapshots.py` 45 ekranı açık/koyu tema ve 1440/390 px'te gezdi. Görüntüler `docs/screenshots/before` ve `after` altında.
- Sonra: 180 görünümde 0 konsol hatası, 0 yatay taşma, 0 kontrast ihlali, 0 etiketsiz alan. Saklı tercih olmadan
  sistem koyu temasında (90 görünüm) da 0.
- Testler: **287 birim/entegrasyon** (178 mevcut + 109 yeni, `tests/integration/test_ui_quality.py`) ve **9 E2E**
  (7 mevcut + mobil menü klavyesi, 390 px sığma). `ruff` temiz.

## 11. Profesyonel arayüz turu (11 Kasım 2026)

Dal `feat/pro-redesign`. Kimlik aynı kaldı (kireç beyazı, liman laciverti, Ege mavisi, begonvil yalnızca fırsat, Bricolage +
Instrument Sans, rakip radarı); tanıtım yüzeyleri ve panelin ana anları güçlendirildi.

**Marka:**
- Yeni logo işareti: radar halkası (Otel'in O'su), tarama dilimi ve dilimin bulduğu otel noktası. Favicon aynı çizimden.
- Deniz haritası eş derinlik çizgileri: lacivert yüzeylerin zemin deseni.
- İkisi de `scripts/make_brand_assets.py` ile üretiliyor.

**Tanıtım ve paketler (`app/static/css/site.css`):**
- Açılış: "Bu gecenin fiyatını tahmin etmeyin. Bilin." başlığı, otel adı kutusu (`/kayit?otel=` ile kayıt formunu dolduruyor)
  ve odak anı: radar bir tur tarar, ışın rakibe ulaştıkça fiyatı belirir, ardından öneri kartı oluşur.
- Dört soru bölümü (ne fiyat, rakipler, talep, neden), panel görüntüsü, kurulum adımları, "Sonuç iddia edilmez. Ölçülür."
  bölümü, paketler ve kapanış çağrısı.
- Ürün görüntüleri çalışan uygulamadan `scripts/make_product_shots.py` ile üretiliyor (`app/static/img/shots`).
- Paketler sayfası: öne çıkan paket, simgeli karşılaştırma tablosu, açılır SSS.
- Metin iddialı ama doğru: uydurma müşteri sayısı, referans ya da kesin gelir vaadi yok (testle korunuyor).

**Panel:**
- Kahraman alan önce ne yapılacağını söylüyor ("fiyatınızı €79 düzeyinden €71 düzeyine indirin"), sonra nedenini;
  "Uyguladım" düğmesi orada (§13'te kaldırıldı; uygulama otomatik tespit ediliyor).
- "Sade / Ayrıntılı" görünüm seçimi: sade görünüm öneri, hafta ve radarı gösterir; tercih tarayıcıda saklanır.
- Öneri ayrıntısında da sade etkenler ve güven rozeti var.

**Grafikler:**
- Fiyat grafiğinde fırsat günleri (öneri %8+ yukarıda) begonvil noktayla işaretli.
- Cuma ve cumartesi geceleri gölgeli; talep grafiklerinde "yüksek talep" eşiği çizgiyle gösteriliyor.
- İpucunda öneri ile mevcut fiyatın farkı yazıyor.

**Hareket (hepsi `prefers-reduced-motion` tercihinde kapalı):**
- Sayfalar arası geçiş (View Transitions): içerik yumuşakça değişir, menü yerinde kalır, etkin menü öğesi yeni yerine kayar.
- Çizgi grafikler soldan sağa açılır, çubuklar sırayla yükselir, şelale adımları sırayla uzar.
- Fiyat bandı işaretleri yerine kayar; KPI eğilim çizgileri bir kez çizilir.

**Doğrulama:**
- 297 birim/entegrasyon (yeni: `tests/integration/test_pro_redesign.py`) ve 11 E2E testi yeşil; `ruff` temiz.
- 180 görünümde 0 konsol hatası, 0 taşma, 0 kontrast ihlali, 0 etiketsiz alan (`docs/screenshots/after`, güncel durum).
- `scripts/record_tour.py` 45 ekranı gezip sınayarak tur videosu kaydediyor.

## 12. Açık arayüz konuları (11 Kasım 2026)

`docs/ACIK_KONULAR.md` §4b'deki maddelerden 5'i kapandı, 2'si kısmen:
- Fiyat kuralları ve hesap formunda alan bazlı hatalar (`aria-invalid`, alan altı Türkçe mesaj, girilen değerin korunması).
- Veri hattı sayfası tam yenileme yerine canlı bölgeyi yokluyor.
- Denetim kaydı ve etkinlik kategorileri Türkçe.
- İlk kurulum adımları gerçek işaretlere bağlı, ilerleme çubuğuyla.
- Panelde "Bu gece, tüm oda tipleri" şeridi.
- "Backtest" yerine "Geçmiş test", MAPE yerine "Ortalama sapma"; pazar ızgarasında satır başlıkları ve tablo başlığı.

Testler: 304 birim/entegrasyon (yeni `tests/integration/test_open_items.py`), 11 E2E; 180 görünümde 0 sorun.

## 13. Doluluk motoru ve otomatik uygulama tespiti (11 Kasım 2026)

Tasarım: `docs/superpowers/plans/2026-11-11-doluluk-motoru.md`.
- **Tahmini doluluk** (`app/services/occupancy.py`): abone otel ve her rakip için satış kanalındaki açık oda
  sayısından; kanal kotası uzak tarihlerdeki en yüksek açık oda toplamının %90'lık dilimi. Aralık ve güven
  düzeyiyle verilir; tüm oda tipleri kapalıysa "satışa kapalı" işaretlenir.
- **Motor:** göreli doluluk (abone − rakip medyanı) ve pazar sıkışması iki yeni ağırlık olarak eklendi
  (`occupancy` 0,08, `compression` 0,05). Gerekçe metni ve şelale grafiği doluluğu gösteriyor.
- **"Uyguladım" kaldırıldı.** Uygulama satış kanalında gözlenen fiyattan otomatik tespit ediliyor
  (`stay_outcomes`: uygulandı / kısmen / uygulanmadı / gözlenmedi).
- **Kârlılık:** her karar biriminde RevPAR endeksi (abone ÷ rakip medyanı); uygulanan ve uygulanmayan günler
  karşılaştırılıyor (Uyum ve etki ekranı).
- **Geri besleme:** haftalık `weights_tune` işi, uygulanan artışlar pay kaybettiriyorsa artış ağırlıklarını
  %10 kısıyor, kaybettirmiyorsa ve pazar doluysa açıyor; sınır varsayılanın 0,5–1,5 katı; denetim kaydına yazılıyor.

Testler: 316 birim/entegrasyon, 11 E2E; değişen 8 ekranın 32 görünümünde 0 sorun.

## 14. Netlik ve isabet turu (11 Kasım 2026)

Ayrıntı: `docs/superpowers/plans/2026-11-11-netlik-ve-isabet.md`.
- Motor: rezervasyon hızı (kalan güne göre beklenen doluluk), benzerlik ağırlıklı rakip dağılımı, tek fiil (Yükselt / İndir / Koru, ±%3 bandı), fiille aynı yönde ana neden başlığı, otelin kendi sınırı öneriyi tutuyorsa bildirme. Model `v1.2-pace`.
- Ekranlar: panelde "Önce bunlara bakın" listesi, öneri listesinde 9 yerine 7 sütun ("Ne yapmalı", "Neden"), öneri ayrıntısında fiil ve beklenen doluluk.

Testler: 328 birim/entegrasyon, 11 E2E; 180 görünümde 0 sorun.

## 15. İlk canlı veri testi (24–25 Kasım 2026)

Ayrıntı: `docs/CANLI_TEST_2026-11-24.md`.
- **LiteAPI (Nuitee) rakip fiyat istemcisi** (`LiteApiHotelClient`): bir konaklama tarihi için 40 oteli tek istekte
  sorgular; oda adından pansiyon ve iade koşulu ayıklanır; oda adı başına en ucuz, vergiler dahil gecelik fiyat.
  `LITEAPI_KEY` varsa RapidAPI yerine kullanılır. Kalan oda bilgisi vermez.
- Bodrum'da 25 otel, 21 günlük ufukla uçtan uca çalıştı: kayıt, eşleştirme, rakip seti, öneri, panel.
- Testte bulunup düzeltilenler: veri yokken sabit €80 tabanlı öneri; rakip fiyatı yokken "Rakip medyanı €X" yazılması;
  fiyatı hiç gözlenmemiş otellerin rakip setinde öne geçmesi; PredictHQ'nun Rodos (Yunanistan) etkinliklerini ve küçük
  yerel maçları yüksek etkiyle getirmesi; ±%3 sınırında fiil ile gösterilen yüzdenin çelişmesi.
- Testler artık yerel `.env`'deki gerçek anahtarları görmüyor.

Testler: 338 birim/entegrasyon, 11 E2E.

## 16. Butik otelle canlı test, kalan oda ve yeni veri kaynakları (25 Kasım 2026)

Ayrıntı: `docs/CANLI_TEST_2026-11-24.md` (2. bölüm).
- **Kalan oda (alt sınır):** LiteAPI'de aynı oda tipinden 2, 3, 5, 8 oda istenir; teklifin kesildiği yer o tipte açık oda
  sayısının alt sınırıdır. Tarih başına birden çok otel tek istekte sorulur; merdivende yalnızca hâlâ oda veren oteller
  kalır. Tahmini doluluk, rezervasyon hızı ve pazar sıkışması sinyalleri canlı veride artık çalışıyor.
- **DataForSEO (Google Hotels):** LiteAPI'de teklifi olmayan otellere Google'ın en düşük fiyatı, kanal farkı
  düzeltilerek eklenir (yeterli eşleşme yoksa kullanılmaz). Google otel kimlikleri `data/cache/` altında saklanır.
- **Travelpayouts:** uçuş bileşeni artık sabit 50 değil; kaynak pazarlardan bölge havalimanlarına günlük bilet fiyatı
  endeksi.
- **Kaldırılanlar:** Amadeus, Makcorps/Caviar (RapidAPI), Fixer. Kur ECB'den (anahtarsız).
- **Motor düzeltmeleri:** tek rakip piyasa sayılmıyor (en az 2); kategoride konumlama hesaplanamıyorsa standart odadaki
  konumlama kullanılıyor; aynı kategorideki oda tipleri kendi primini koruyor; geçmişi olan rakipler önce seçiliyor;
  "benzer oteller €X" yerine "konumunuza göre piyasa düzeyi €X".
- Arayüz etiketleri: "Uçuş arama" yerine "Uçuş talebi".

Testler: 343 birim/entegrasyon, 11 E2E.

## 17. Sade arayüz (22 Aralık 2026)

Amaç: her ekranda önce cevap, ayrıntı isteyene. Kurallar `DESIGN.md` içinde ("Sadelik kuralı", `ui.more`, `ui.menu`, `ui.facts`).
- **Menü:** otelde 5, yönetimde 6 öğe; diğer ekranlar bölüm içi sekmelerde, bildirimler üstteki zilde.
- **Bugün:** öneri, diğer oda tipleri, "Önce bunlara bakın" listesi. Doluluk ve 60 günlük fiyat grafiği kapalı bölümde.
  "Sade / Ayrıntılı" seçimi kaldırıldı; tek görünüm var.
- **Diğer ekranlar:** grafik, puan, yöntem, geçmiş, gelişmiş ayar ve ekleme formları kapalı bölümlerde. Tekrarlanan rakip
  tablosu, rakam kartları, eğilim çizgileri ve fiyat bandı göstergesi kaldırıldı.
- **Tanıtım:** kısaltıldı; ürün görüntüleri yeni arayüzden üretildi.
- **Dil:** P25/P90, MAPE, DiD, RevPAR vekili gibi terimler yerine gündelik karşılıklar.

## 18. "Ufuk" arayüzü (22 Aralık 2026)

Bütün ekranların görünümü yenilendi; kurallar `DESIGN.md` içinde.
- **Kabuk:** kenar menü kalktı. Menü gökyüzünün üstünde, telefonda altta; hesap, tema ve çıkış sağ üst menüde.
- **Bugün:** 60 gecelik etkileşimli ufuk (`app/static/js/horizon.js`); fare, dokunma ve klavyeyle gezilir.
- **Yeni görseller:** geceler şeridi, fiyat aralığı, bu gecenin fiyat sıralaması, uygulanan/uygulanmayan gün karşılaştırması,
  strateji eğrileri, yönetimde gelir kuleleri.
- **Tanıtım, giriş, kayıt:** açılıştaki radarın yerini örnek veriyle çalışan ufuk aldı.
- **Hareket:** sayfa geçişi, bölüm açılışı ve çubuklar; azaltılmış hareket tercihinde kapalı.

## 19. "Harita ve cephe" arayüzü ve Türkiye geneli (26 Aralık 2026)

- **Kapsam:** iki ile bağlı yerler açıldı. 81 ilin konumu, ilçeleri, mevsim ve havalimanı bilgisi `app/services/regions.py`
  içinde; kayıt formu bütün illeri kabul eder, taranan iller abonelerden ve `SCAN_PROVINCES` ayarından gelir.
- **Harita verisi:** `app/geo/` (kıyı, göl, akarsu, yol, il sınırı, 35.940 yerleşim, yükselti). `scripts/build_map.py`
  üretir, kaynak ve lisanslar `app/geo/README.md` içinde. Uygulama haritayı internetsiz çizer.
- **Tanıtım:** gerçek harita üzerinde örnek otel ve rakipleri; Bodrum, İstanbul, Kapadokya ve Uludağ arasında geçilir, 14
  geceden biri seçilir, altında fiyatın nasıl oluştuğu yazar (`app/services/samples.py`, `scene.js`).
- **Bugün:** otel cephesi; her pencere bir gece (`app/services/facade.py`, `facade.js`). Altında fiyat, neden ve toplama tablosu.
- **Diğer ekranlar:** başlıkta otelin kendi çevresi, Rakiplerim'de gerçek harita, yönetim özetinde ülke haritası. Gökyüzü
  geçişleri, gölgeler ve büyük yuvarlak köşeler kaldırıldı.
- **Demo veri:** 98 otel, 11 abone; İstanbul, Kapadokya ve Uludağ eklendi.

## 20. Kusur düzeltmeleri (26 Aralık 2026)

- **Beklenen doluluk:** kova medyanı yerine son gecelere ağırlık veren (yarı ömür 21 gün) kırpılmış ortalama. Az odalı otelde
  eğri düz çıkmıyor, sezon biterken beklenti gerçeğe daha çabuk iniyor. 11 demo otelde ortalama hata 10,0 puandan 7,2 puana,
  sapma 6,3 puandan 2,9 puana düştü. Model `v1.3-pace`; yönetimden kaydedilmiş sürüm etiketi kendiliğinden değişmez.
- **Geçmiş test:** fiyat gözlemleri bir kez okunup bellekten kullanılıyor (`market.preloaded_rates`); 45 günlük ekran 16–20
  saniye yerine yaklaşık 5 saniyede açılıyor. Sonuç, her gün veritabanına giden hesapla birebir aynı (test: `test_services.py`).
- **Ekranlar:** masaüstü ve telefonda hizalar, bölünen tarihler, kesilen otel adları, yarım görünen sekmeler, küçük dokunma
  alanları, üst üste binen etiketler. Sayılar her yerde Türkçe yazılıyor (0,05); sıfıra yuvarlanan değişim işaretsiz ("aynı").

Testler: 378 birim/entegrasyon ve 13 tarayıcı senaryosu geçti; 42 ekran masaüstü ve telefonda yeniden tarandı.

## 21. Veri kaynakları yenilendi (27 Aralık 2026)

LiteAPI ve Travelpayouts kaldırıldı.

| Kaynak | Ne için | Durum |
|---|---|---|
| DataForSEO Google Hotels | Rakip fiyatı (gecelik en düşük) ve pazar sıkışıklığı | 28 Aralık: liste ve takvim canlı çalıştı |
| DataForSEO Google Trends | Kaynak pazarlardan arama ilgisi, haftalık | 28 Aralık: canlı çalıştı (TR, DE) |
| SerpApi Google Flights | Uçuş fiyat baskısı, haftalık, ayda en çok 240 istek | 28 Aralık: canlı çalıştı |
| Google Places / ECB | Konum / kur | Çalışıyor |
| SerpApi | Etkinlik | İl başına haftada 3 sorgu (§34); PredictHQ çıkarıldı |
| Otelin iCal takvimi | Kendi doluluğu, takvimdeki karşılık (tahmini), saatlik | Anahtar gerekmez |
| SMTP | Parola sıfırlama e-postası | SMTP hesabı girilmeli |

Bilinen sınırlar:
- Canlı modda rakiplerin kalan oda sayısı ve doluluk tahmini yoktur; yerine "fiyatı görünmeyen rakip payı" kullanılır.
  Demo verisi hâlâ oda sayısı ürettiği için demo ekranlarında rakip doluluğu görünür.
- Google tek fiyat verir: canlıda yalnız standart oda kıyaslanır.


## 22. Öneri motoru v2 (28 Aralık 2026)

Model `v2.0-market`. Gerçek Bodrum fiyatlarıyla (Google Hotels, 13 otel, 61 gece) ölçülünce eski motorun gecelerin
%88'inde "indir" dediği görüldü. Nedenleri ve düzeltmeleri:

| Kusur | Düzeltme |
|---|---|
| Rakip ortancası, o gece kimin fiyatı göründüğüne göre zıplıyordu | `market_level.py`: her rakip kendi alışılmış fiyatıyla kıyaslanır |
| Mevsim iki kez sayılıyordu (rakip fiyatı + ayrıca indirim) | Mevsim ayarı ve ölü sezonda tabana çekme kaldırıldı |
| Etkinlik ve tatil yokken talep "çok düşük" çıkıyordu | 50 = normal; etkinlik ve tatil yalnız ekler |
| Arama ilgisi mevsimle düşüyordu | Önceki iki yılın aynı haftalarıyla kıyas |
| Yılbaşı gecesi tatil sayılmıyordu, bayramın son akşamı sayılıyordu | Tatil puanı gece bazında |
| Kışın kapanan otel "dolu" sayılıyordu | Üst üste 10 gece fiyatsız otel hesaptan çıkar |
| Rakipler boş diye her yakın geceye indirim | Kaldırıldı |
| Küçük farklar da öneri oluyordu | Fark olağan oynamadan küçükse mevcut fiyat korunur |

**Korumalar:** dolu otele (%85+) ve özel geceye indirim yok; son 3 günde doluluğu %60 altındaki otele zam yok; uzak gecede indirimin bir bölümü
ertelenir; tek öneride en çok %25 artış, %15 indirim.

**Ölçüm** (aynı veri, eski → yeni):

| | Eski | Yeni |
|---|---|---|
| Gerçek fiyatlar: "indir" denen gece | %88 | %5 |
| Gerçek fiyatlar: %15 ucuza konan gecede "artır" | 45 / 82 | 76 / 82 |
| Gerçek fiyatlar: aynı gecelerde ters yön ("indir") | 18 / 82 | 0 / 82 |
| Gerçek fiyatlar: %15 pahalı gecede "indir" | 86 / 91 | 71 / 91 |
| Demo, 7 gün kala: doğru fiyata dokunmama | %15 | %70 |
| Demo, 7 gün kala: %15'lik yanlıştan geriye kalan | %9,6 | %3,4 |

Pahalı gecelerde yeni motorun daha az "indir" demesi bilinçlidir: yılbaşı gibi özel geceler ve uzak geceler korunur.
Bu ölçüm motorun yanlış fiyatı bulduğunu gösterir; geliri artırdığını göstermez (bkz. ACIK_KONULAR 2.4).

**Diğer:**
- Tarama varsayılanı yalnız aboneler ve rakipleri. Yeni abonenin rakipleri taramadan önce kurulur; ilk gün öneri çıkar.
- Rakip sayısı 5 yerine en çok 8 (paketin sınırı içinde). Fiyat bandı rakip seçiminde daha ağır; liste aramasıyla gelen tek
  gecelik fiyat da kullanılır. Otel listesi haftada bir çekilir.
- DataForSEO isteklerinde 90 saniyelik süre gerçekten uygulanıyor.
- Gerçek veriyle uçtan uca deneme: bir otel, 8 rakip, 61 öneri; geçici veritabanında, yaklaşık 0,02 $ ve 4 SerpApi isteği.
- Gerileme testi: `tests/unit/test_market_decisions.py`, adları çıkarılmış gerçek fiyatlarla.


## 23. Öneri motoru v5: kendi satışından öğrenme ve etki ölçümü (29 Aralık 2026)

Model `v5.0-talep`. Oda takvimleri (iCal) bağlı otelde motor otelin kendi satışından öğrenir; takvim yoksa v2 kuralları geçerlidir.
Hiç yayınlanmayan v3 ve v4 sürümlerinin yerini aldı. Öncelik sırası: önce kâr, sonra doluluk; önerileri uygulayan otel zarar etmesin.

- **Gecenin talebi.** Kaç oda isteneceği mevsim, hafta sonu ve rakiplerin o geceki fiyatından tahmin edilir; gecenin kendi
  rezervasyonları geldikçe düzelir. Otelin ya da komşu gecenin dolu geçtiği günler "talep yok" sayılmaz.
- **Pazarın düzeyi.** Az rakip fiyatı okunan gecede tek rakibin oynaması pazar hareketi sayılmaz; gecenin düzeyi yakın gecelere çekilir.
- **İptaller.** Yeniden açılan oda `ical_releases` tablosuna yazılır; iptal edilip yeniden satılan oda "geç dolmuş" sayılmaz.
- **Fiyat duyarlılığı (v5).** Her fiyat değişikliğinden öğrenilir: aynı gecenin rezervasyonu yeni fiyatla hızlandı mı, yavaşladı mı?
  Gece kendisiyle kıyaslandığı için yoğun gecenin hem pahalı hem dolu olması yanıltmaz. v4 yalnız kurayla verilen fiyat
  farklarından öğreniyordu. Bir günde olağanın çok üstünde gelen toplu satış tek karar sayılır. Altıncı ayda duyarlılık hatası 0,35'ten 0,17'ye, ikinci ayda 0,32'den 0,19'a indi (log ölçeği; ayar için kullanılan oteller).
- **Fiyat.** Kalan odadan beklenen kazancı (gelir − oda gideri) en yüksek yapan fiyat doğrudan önerilir. Otelin kendi fiyatından az
  kazandırma ihtimali, kazançtan dört kat fazla sayılır; az bilinirken otelin fiyatından uzaklaşılmaz. Denenmiş aralığın en çok %40
  dışına, toplamda otelin kendi düzeyinin 0,55–2 katı içinde. Tek öneride en çok %35 artış, %22 indirim (takvimsiz otelde %25 ve %15).
- **Oda gideri (v5).** Otel, dolu bir odanın gecelik giderini Ayarlar'da girebilir (`app_settings`, `room_cost:{otel}`); %15 komisyon
  varsayımıyla büyütülür. Girilmezse alışılmış fiyatın %20'si sayılır.
- **Karşılaştırma geceleri.** İlk iki ay sekiz haftada bir, sonra on altı haftada bir; hafta içi ve hafta sonu ayrı kura.
  O gecelerde değişiklik önerilmez. Artık yalnız etkiyi ölçmeye yaradıkları için v4'tekinin yaklaşık yarısı kadar.
- **Deneme geceleri.** Diğer gecelerde öneri kurayla en çok %8 yukarıda ya da aşağıda tutulur; öğrendikçe pay küçülür. Öneride
  açıkça yazar. Bayram, yılbaşı ve büyük etkinlik geceleri kuraya girmez. Otel ikisini birlikte Ayarlar'dan kapatabilir.
- **Etki ölçümü.** Öneri verilen gecelerin oda başına geliri ve doluluğu karşılaştırma geceleriyle kıyaslanır; başka otel taramak
  gerekmez. Hata payı kuranın yeniden çekilmesiyle bulunur. En az 7 karşılaştırma gecesi gerekir (yaklaşık iki ay).

### Benzetim sonuçları

Gerçek otel verisi yok. Ölçüm `tests/sim/otel_sim.py` ile yapıldı: misafirler tek tek üretilir, otel önerileri uygular,
takvim iCal'daki gibi yalnız kapanan geceleri gösterir. **Bunlar benzetim sonuçlarıdır, gerçek gelir değildir.**
Ölçü: 182 günde katkının (gelir − oda başı gider) ve doluluğun, aynı misafirlerle otelin kendi fiyatlarına göre değişimi. Öneriler altı
günde bir uygulanır. Motor her misafir akışında baştan çalıştırılır; v4 raporundaki yöntem bulunan fiyatları başka akışta tekrar
oynattığı için kazancı olduğundan düşük gösteriyordu, o yüzden aşağıdaki v4.1 rakamları eski tablolarla aynı değildir.

Motor kesinleştikten sonra seçilen, ayar için kullanılmamış 96 otel (tohum 3000–3095, ikişer misafir akışı; zarar: %1'den fazla kayıp):

| Otelin başlangıçtaki hatası | Kâr v4.1 | Kâr v5 | Doluluk v4.1 | Doluluk v5 | Zarar eden v5 |
|---|---|---|---|---|---|
| %25 ucuz | +%9,9 | +%13,3 | −0,5 puan | −1,0 puan | 0 / 20 |
| %15 ucuz | +%8,0 | +%9,9 | +2,1 puan | +2,0 puan | 0 / 19 |
| Doğru | +%3,8 | +%4,9 | +7,4 puan | +8,0 puan | 0 / 19 |
| %15 pahalı | +%12,1 | +%14,2 | +15,6 puan | +18,3 puan | 0 / 19 |
| %25 pahalı | +%12,9 | +%13,9 | +15,9 puan | +17,2 puan | 1 / 19 |
| **Hepsi** | **+%9,3** | **+%11,3** | **+8,0 puan** | **+8,8 puan** | **1 / 96** (v4.1: 2) |

| Otelin büyüklüğü | Kâr v4.1 | Kâr v5 | Doluluk v5 | Zarar eden v5 |
|---|---|---|---|---|
| 8 oda ve altı | +%7,4 | +%9,4 | +8,2 puan | 0 / 15 |
| 9–16 oda | +%7,4 | +%8,9 | +6,7 puan | 0 / 24 |
| 17–30 oda | +%9,6 | +%11,7 | +7,4 puan | 1 / 41 (−%1,2) |
| 31 oda ve üstü | +%13,3 | +%15,4 | +16,1 puan | 0 / 16 |

v5'in v4.1'e göre farkı: kâr +1,9 ± 0,3 puan, doluluk +0,8 ± 0,5 puan. 192 otel-sezonun 3'ü ekside kapandı (v4.1'de 11), en kötüsü −%2,4.
Doluluğu 2 puandan fazla düşen 6 otelin hepsi olması gerekenden ucuzdu ve %78'den fazla doluydu; daha az odayla %8–17 daha çok kazandılar.

Zorlu koşullar (her biri ayar için kullanılmamış 20 otel, tohum 3120–3139, tek misafir akışı):

| Koşul | Kâr | Doluluk (puan) | Zarar eden | En kötü otel |
|---|---|---|---|---|
| Olağan | +%11,3 | +10,8 | 0 | +%0,1 |
| Talep sezon ortasında %40 düşer | +%12,8 | +12,2 | 2 | −%2,1 |
| Talep sezon ortasında %60 artar | +%11,3 | +7,4 | 0 | −%0,5 |
| Rakipler fiyat kırar | +%17,3 | +15,3 | 0 | +%0,6 |
| Haftada bir toplu grup satışı | +%8,3 | +7,2 | 0 | −%0,3 |
| Rakip fiyatlarının yarısı okunamaz | +%9,8 | +7,2 | 0 | −%0,1 |
| Odaların bir bölümü bakımda | +%11,3 | +9,5 | 0 | +%1,0 |
| Misafir bir fiyattan sonra birden vazgeçer | +%20,7 | +15,1 | 0 | +%0,5 |
| 5 odalı otel | +%8,1 | +7,6 | 1 | −%1,3 |
| 8 odalı otel | +%9,0 | +7,8 | 0 | −%0,6 |
| 120 odalı otel | +%14,7 | +9,7 | 0 | −%0,7 |
| Fiyata neredeyse duyarsız misafir | +%3,5 | +3,0 | 1 | −%1,9 |
| Fiyata çok duyarlı misafir | +%26,0 | +15,7 | 0 | +%5,3 |
| Takvim yeni bağlandı, geçmiş yok | +%10,0 | +10,5 | 1 | −%3,8 |
| Önerilerin %60'ı uygulanır | +%7,0 | +6,2 | 1 | −%1,3 |
| Oda gideri %35, otel girmemiş | +%10,9 | +13,2 | 1 | −%2,3 |
| Oda gideri %35, otel girmiş | +%11,3 | +12,0 | 0 | +%0,1 |
| Takvim bağlı değil (yalnız pazar) | +%0,6 | −0,1 | 2 | −%1,3 |

360 denemenin 9'unda %1'den fazla zarar var, en kötüsü −%3,8. İlk sınavda (tohum 3100–3119) bu sayı 13, en kötüsü −%6,5 idi ve toplu grup satışları öne
çıkıyordu: on odayı birden kapatan grup, on misafirin fiyatı uygun bulması gibi okunuyordu. Artık tek karar sayılıyor (ayar otellerinde o koşulda
kâr +2,2 ± 0,6 puan, zarar eden 3'ten 1'e). Düzeltmeden sonra yukarıdaki iki tablo son sürümle yeniden ölçüldü.

**Neden sıfır zarar sözü verilemez?** Ayar için kullanılan 60 otelde birkaç misafir akışında üst üste zarar eden tek otel, 8 odalı ve gecede üç oda satan bir
oteldi (−%2 ile −%5). Bu kadar az satışla altı ayda fiyatın doğru olup olmadığı anlaşılamıyor. Kaybı sıfıra
indirmenin tek yolu fiyatı hiç değiştirmemektir. Gerçek hayatta benzetimde olmayan şeyler de vardır.

**Kalan kazanç nerede?** Her gecenin talebini ve misafirin duyarlılığını baştan bilen, fiyatı her gün değiştiren motor aynı ölçüyle
yaklaşık +%18–19 kazanıyor (ayar için kullanılan 30 otel). Hiçbir motor bunları baştan bilemez; duyarlılık baştan bilinse kazanç en çok 0,7 puan artıyor.
Kalanı gecenin talebini önceden bilememekten geliyor.

Denenip alınanlar (ayar için kullanılan otellerde, kâr puanı): en iyi fiyatı doğrudan önermek (+0,6), her fiyat değişikliğinden öğrenmek
(yaklaşık +0,6), karşılaştırma gecelerini seyreltmek (+0,5), adım sınırını genişletmek (+0,5 ± 0,2), temkini doluluktan bağımsız yapmak (kâr −0,4;
en büyük zarar −%4,9'dan −%1,4'e). Gider varsayımını %15'ten %20'ye çıkarmak kârı değiştirmedi, en büyük zararı küçülttü.

Denenip alınmayanlar: eşit kazançta ucuz fiyatı seçmek (doluluk +0,5 ile +1,5 puan, kâr −0,2 ile −0,3), temkini iki katına çıkarmak
(kâr −0,8, zarar azalmadı), ani talep değişimini daha gevşek izlemek (kâr −0,1 ile −0,8), denemeleri kaldırmak (+0,2 ± 0,2, en büyük zarar arttı), deneme payını büyütmek (fark yok).

Etki ölçümünün kendisi: 60 otelin kendi satışına bilinen bir etki eklendi, her otelde altı ayrı kura denendi. Bir aydan altı aya kadar
gelir aralığı %90–92, doluluk aralığı %86–92 oranında gerçeği kapsadı; hiç etki yokken yanlış alarm %8–12. %8'lik gerçek gelir etkisi altı ay sonunda tek
otelde beşte birinde tesadüften ayırt edilebildi; gerisinde ekran "ayırt edilemiyor" der. Motorun uygulandığı otellerde ölçüm gerçek etkinin altında
kalır: çok gecelik konaklamalar kazancın bir bölümünü karşılaştırma gecelerine de taşır (v4.0 ile 40 otelde ölçülen +%7,2, gerçek +%10,8).

### Sınırlar

- En az 4 oda ve odaların yarısı, oda başına ayrı takvimle bağlı olmalı.
- Az satan otel yavaş öğrenir ve yanlış öğrenebilir. Düzey az veriyle öğrenildiyse öneri "orta güven" ile gösterilir.
- Gideri fiyatının %20'sinden çok yüksek olan otel bunu Ayarlar'a girmeli; girmezse motor fazla indirim önerebilir (yukarıdaki tablo).
- iCal'da kapatılan oda ile satılan oda ayrılmaz; uzun kapanışlar elenir, kısa olanlar satış sayılır.
- Gelir, gecenin takvimde kapandığı günkü fiyattan tahmin edilir; gerçek satış fiyatı ve indirimler görünmez.
- Takvimsiz otelde gerçek Bodrum fiyatlarıyla sonuç v2 ile birebir aynıdır (698 gece).

## 24. Paketler, deneme süresi ve otel başı maliyet (29 Aralık 2026)

Her pakette aynı motor: 60 gece, 8 otomatik rakip (12'ye kadar), bütün özellikler. Fiyatı yalnız oda sayısı belirler.
Yeni otel 60 gün ücretsiz dener. Yönetim → Abonelikler'de "Pilot" seçilen otel, abonelik başlangıcından sayılan 6 ay ücretsiz kullanır.
Yönetici fiyatını ya da maddelerini değiştirmediyse eski paketler `init-db` ile yenilerine taşınır.

Aylık gider, en pahalı durum: 12 rakip, hiçbir rakip ortak değil, ilde tek otel. Oda sayısı veri giderini değiştirmez;
otel başına günde bir fiyat takvimi çekilir (13 otel × 30 gün × 0,0074 €, artı ilin haftalık aramaları 0,41 €).

| Paket | Fiyat | Veri | Kart komisyonu (%4 varsayım, KDV'li tutardan) | Kalan |
|---|---|---|---|---|
| Küçük | 29 € | 3,30 € | 1,39 € | 24,31 € |
| Orta | 59 € | 3,30 € | 2,83 € | 52,87 € |
| Büyük | 119 € | 3,30 € | 5,71 € | 109,99 € |
| Resort ve Zincir | 249 € | 3,30 € | 11,95 € | 233,75 € |

Olağan durumda (8 rakip) veri 2,41 €; aynı ilde 5 otel ve %30 ortak rakiple 1,55 €. Deneme otel başına en çok 6,60 €, pilot 19,80 €.
Tabloda olmayanlar: sunucu (ortak gider), muhasebe, vergi, satış ve destek için harcanan zaman.

## 25. Oda sayısı doğrulaması ve kendiliğinden yenileme (29 Aralık 2026)

`app/services/billing.py`; her gün 09:00'da çalışan "Abonelik yenileme ve hatırlatmalar" işi.

- **Paket oda sayısından belirlenir.** Kayıtta paket seçilmez, oda sayısı yazılır. Bağlı takvimler daha çok oda gösterirse sayı ve paket
  yükselir, otele haber gider, yeni ücret bir sonraki faturada geçerli olur. İki kanaldan bağlanan aynı oda (dolu geceleri birebir aynı) bir kez sayılır.
- **Küçültme.** Otel, takvimlerinin gösterdiğinden az oda yazamaz ve kendini küçük pakete geçiremez; yönetici oda sayısını değiştirir.
  Yöneticinin yazdığı sayı, takvimler artmadıkça kendiliğinden değişmez.
- **Yenileme.** Ücretsiz dönem bitmeden 14 ve 3 gün önce panelden (SMTP ayarlıysa e-postayla da) haber verilir, bitince abonelik aktif olur ve
  aylık fatura kaydı açılır. En az 3 gün önce haber gitmediyse ücret başlamaz, süre 14 gün uzar. Dönem bitmeden iptal eden otele fatura çıkmaz.
- **Gecikme.** 14 günde ödenmeyen faturada durum "Ödeme gecikti" olur, yeni fatura açılmaz, öneriler sürer. Fatura ödendi yapılınca abonelik yeniden aktif olur.
- Sistem uzun süre kapalı kalırsa geçmiş aylar topluca faturalanmaz.

## 26. Ücretsiz fiyat raporu (29 Aralık 2026)

`/rapor`; `app/services/report.py`, `app/routers/report.py`. Otelci üye olmadan otelini seçer, önümüzdeki 30 gecede çevresindeki
en çok 8 rakibe göre yerini görür, sayfayı yazdırır ya da bağlantısını paylaşır. Rapor durumu gösterir, fiyat önermez.

- **Her otele bir kez** (kullanıcı kararı). Aynı otel yeniden istenirse var olan rapor açılır; 30 gün sonra rapor silinir, hak kullanılmış kalır.
  Hazırlanamayan ya da rakip fiyatı yetmediği için boş çıkan rapor haktan düşmez. Yönetici bu sınıra takılmaz, üç günden eski raporu yeniler.
- **Karşılaştırma.** O gece fiyat veren rakiplerin medyanı; en az 3 rakip gerekir, %5'ten küçük fark aynı düzey sayılır.
- **Gider (canlı mod).** Rapor başına en çok 11 istek: ad araması, haftalık önbellekli ilçe listesi, 9 fiyat takvimi; yaklaşık 0,08 €.
  Günde en çok 20 yeni rapor (`REPORT_DAILY_LIMIT`), yani en çok 1,63 €; ad araması günde en çok 60 (0,44 €). Bir adresten saatte 10 arama.
- **Gizlilik.** E-posta, telefon, ad istenmez. Rapor sayfaları arama motorlarına kapalıdır (`noindex`).
- Alışılmış farkı %30'u aşan otel başka bir fiyat sınıfında sayılır: rapor bunu hata diye göstermez, farkın saptığı geceleri gösterir.
- Son istenen raporlar Yönetim → Oteller ekranında listelenir.

## 27. Otel tipi tespiti (29 Aralık 2026)

`app/services/hotel_type.py`. Önceden canlı veride tip hiç bilinmiyordu, elle kaydolan her otele "butik" yazılıyordu ve rakip seçimi tipe bakmıyordu.

- **Tespit.** Pansiyon, butik, apart, tatil oteli, zincir, termal, hostel, bungalov/kamp addan okunur; ad söylemiyorsa otel "standart" sayılır ve
  belirsiz olduğu bilinir (puanı ortaya çekilir, ekranda tip yazılmaz). Otelci Ayarlar'dan, yönetici otel sayfasından düzeltir.
- **Rakip seçimi.** Benzerlik puanı: mesafe 0,30, fiyat düzeyi 0,30, otel tipi 0,20, yıldız 0,15, oda tipleri 0,05. Biri her şey dahil, öbürü değilse tip puanı yarıya iner.
- **Ölçüm.** Gerçek Bodrum listesinde (300 otel; hakem, LiteAPI'nin tip etiketi) tatil otellerinin rakiplerinde tatil oteli payı %16'dan %51'e,
  apartlarda apart payı %10'dan %27'ye, her şey dahil otellerde her şey dahil payı %10'dan %67'ye çıktı; pansiyon ve apartlara tatil oteli gelmesi
  %9'dan %1'e indi. Ortanca uzaklık 0,4 km'den 0,5 km'ye çıktı. Otellerin %39'unun tipi addan kesin anlaşılıyor.
- **Denenip alınmayan.** Her şey dahil otelde oda giderini %20 yerine %40 saymak benzetimde kârı artırmadı (+%11,6'ya karşı +%13,0; 6 koşu).
  Fiyat duyarlılığı da tipe göre varsayılmaz; otelin kendi satışından öğrenilir.

## 28. Fiyatın kapsamı: oda ve kahvaltı (29 Aralık 2026)

`app/services/offers.py`, `SerpApiHotelsClient`. Google fiyat takvimi gecede tek fiyat verir, neyin fiyatı olduğunu söylemez. Kahvaltılı
fiyat, rakibin kahvaltısız fiyatıyla kıyaslanabiliyordu.

- **Okuma.** Abone ve rakipleri için haftada bir, satışta olduğu bilinen tek gecenin Google otel sayfası (SerpApi, otel başına bir istek):
  oda adı, iki kişilik fiyat, kahvaltının dahil olup olmadığı. Satışta olmayan otele istek harcanmaz. Bilgi çıkmazsa öncekisi 60 gün geçerli.
- **Deneme (9 ücretsiz istek, gerçek Bodrum otelleri).** 13 Ocak gecesi 7 otel soruldu, 5'inin fiyatı vardı; 4'ünde oda ve kahvaltı bilgisi geldi (3 kahvaltısız,
  1 kahvaltılı), 1'inde otelin kahvaltı vermediği yazıyordu. Mayıs için sorulan 2 otelin fiyatı yoktu. Sayfadaki "ücretsiz kahvaltı" etiketi üç otelde
  satış sitelerinin kahvaltısız fiyatıyla çelişti; bu yüzden etikete değil fiyatın koşuluna bakılır.
- **Çevirme.** Rakibin fiyatı otelin kapsamına çevrilir (yalnız oda ↔ kahvaltı dahil): öneri, rakip seçimi, geçmiş test, Rakiplerim, öneri ayrıntısı, ücretsiz rapor.
  Aynı odayı iki türlü satan otelde kahvaltının payı doğrudan ölçülür; ölçülemeyende %25 varsayılır, varsayım ölçülen otel sayısı arttıkça silinir.
- **Çevrilmeyenler.** Yarım pansiyon ve her şey dahilin payı ölçülemiyor: fiyat çevrilmez (her şey dahil için §29). Bilinmeyen kapsam tahmin edilmez.
  Tatil otelinde kahvaltı yazmaması "yalnız oda" sayılmaz.
- **Önerinin kendisi.** Motor otelin her rakibe göre alışılmış farkını izlediği için sabit bir kahvaltı farkı öneriyi zaten az etkiliyordu; çevirme fiyat
  aralığını, yeni otelin konumunu, rakip seçimini ve ekrandaki kıyası düzeltir.
- **Otelci.** Ayarlar → Otel bilgileri'nde kapsam tespit edilir ya da seçilir; seçim tespitten önce gelir. Rakiplerim'de oda tipine göre fiyat tablosu vardır.
- **Kota.** Uçuş ve otel sorguları aynı aylık sayacı kullanır; 40 sorgu uçuşlara ayrılır, yenilemeler aya yayılır, ücretsiz rapor abonelere en az 100 sorgu bırakır.

## 29. Oda basamakları ve her şey dahil (29 Aralık 2026)

**Oda adı eşleştirilmez (kullanıcı kararı).** Kayıtlı 9 gerçek otelde "Deluxe" en ucuz odayla aynı fiyattan %61 pahalıya, "Suite" %52'den %124 pahalıya kadar değişiyordu.

- **Öneri otelin kendi odalarından çıkar.** Rakiplerle yalnız en ucuz oda kıyaslanır; diğer odaların önerisi, en ucuz odanın önerisi × otelin kendi oda farkıdır
  (`offers.room_ratios`, `pricing.generate_for_hotel`). Fark önce kendi fiyatlarından, tek tek izlenmiyorsa haftalık okumadan gelir. Farkı bilinmeyen odaya öneri verilmez.
- **Canlıda oda listesi.** Haftalık okumada görülen odalar (en çok 6) otelin oda tiplerine eklenir (`offers.sync_rooms`).
- **Basamak.** İki kişilik odalar: en ucuzdan en çok %15 pahalı temel, %50'ye kadar üst, daha pahalısı en üst oda; üç ve daha çok kişilik odalar ayrı. Otelci Oda Tipleri'nden
  değiştirir. Basamak yalnız Rakiplerim'deki tabloyu etkiler; tablo gerçek oda adını yazar ve bilgi içindir. `RoomType.category` artık basamağı tutar.
- **Sınır.** Google metrekare vermiyor; basamak odanın kalitesini değil, otelin ona biçtiği farkı gösterir. %15 ve %50 ilk seçimdir.
- **Her şey dahil.** Google otel sayfasındaki "All inclusive available" etiketi okunur. 6 ücretsiz sorguda yaklaşık 65 otele bakıldı: tanıtım metninde "all-inclusive" yazan
  9 otelin 9'unda etiket var; adında yazmayan Rixos ve Titanic'te de var. Siteler bu otellerin fiyatını "kahvaltı dahil" diye yazdığı için etiket önce gelir; en ucuz fiyatı
  kahvaltısızsa kapsam "bilinmiyor" kalır. Etiket "bu seçenek var" demektir, iki türlü satan otelde yanılabilir; otelci Ayarlar'dan düzeltir.
- **Kıyas.** Her şey dahil otel ile olmayan otel birbirinin kıyasına girmez (geriye en az 3 rakip kalıyorsa; otelcinin onayladığı rakip kalır) ve rakip seçiminde sona düşer.

## 30. Uçtan uca canlı deneme (29 Aralık 2026)

Ayrı ve boş bir veritabanında, Beyoğlu'nda gerçek bir otelle: kayıt → ilçe listesi → kendi fiyatı → rakipler → fiyat takvimleri → oda ve kahvaltı bilgisi →
talep → öneri → ekranlar; ardından gece taraması iki kez (aynı gün ve ertesi gün benzetimi, ikincisi kayıtlı fiyatlarla). İlk tarama 33 saniye sürdü:
9 otel, 523 fiyat gözlemi, 180 öneri; aynı gün ikinci çalıştırma kayıtları çoğaltmadı.

Bulunan ve düzeltilen kusurlar:

- **Ana ekran canlıda boş kalıyordu:** fiyat takvimi yarından başlıyordu. Google bugünü kabul ediyor; takvim artık bu geceden başlar. Bu gecenin satışı kapanmışsa ilk açık gece gösterilir.
- **Başka ilin otelleri geliyordu:** "hotels in Beyoğlu" Maraş'taki otelleri getirdi. Aramaya il adı eklenir, il merkezinden 200 km'den uzak sonuç atılır.
- **Yeni ilde kaydolan otel tanınmıyordu:** ili taranmamış otel "elle kayıt" oluyor, kendi fiyatı hiç gelmiyordu. Kayıtta ilçenin listesi alınır, yoksa adla aranır.
- **İlk öneri geceyi bekliyordu:** kayıttan hemen sonra otelin ilk taraması arka planda yapılır (`onboarding.first_scan`, `job_daily(only=...)`).
- **Rakipler fiyat düzeyine bakılmadan seçiliyordu:** önbellekten okunan listenin fiyatı atılıyordu. Düzeltmeden sonra rakiplerin ortalaması 40-81 €, otelin 55 €.
- **Ölçülen kahvaltı farkına üst sınır:** bir otel 38 €'luk odaya 39 € kahvaltı ekliyor; fark en çok %60 yansıtılır. Ölçülen diğer farklar %10-24.
- **Yanıltıcı yazı ve güven:** fiyatı görünmeyen gece "Fiyat gözlenmedi" yerine "Satışta görünmüyor" der (dolu, kapalı ya da en az kalış şartı olabilir);
  üçten az rakibin durumu bilinen gecede öneri "düşük güven" sayılır (dolan rakip bilinen sayılır, §31).
- Konumu bulunamayan otele ilçenin ortası verilir ve bildirilir. Şehirdeki Rixos tatil oteli sayılmaz. Oda adı ekranda "En ucuz oda" diye görünür.

**Gerçek gider:** ilçe listesi 0,012 $ (haftada bir; 0,004 $ sanılıyordu), otel başına takvim 0,008 $, il başına Trends 0,055 $ (haftada bir).
Bir abone ve 8 rakibi günde 0,072 $, ayda yaklaşık 2,2 $.

## 31. Ani yoğunluk: sınırlar pazara göre açılır (29 Aralık 2026)

**Sorun (gerçek veri).** 30 Aralık için motor 115 € hesapladı, "tek adımda en çok %25" sınırı öneriyi 82 €'da bıraktı; geceye bir gün kaldığı için kalan zammı
yapacak gün yoktu. Yılbaşı gecesi rakiplerin çoğu dolunca öneri "düşük güven" sayıldı, kıyaslanacak fiyat azaldığı için zam küçüldü.

**Kural** (`pricing.compute`, `market_level`). Hangi gün olduğuna, takvimde etkinlik bulunup bulunmadığına bakılmaz; yalnız rakiplerin davranışına bakılır.

- En az üç rakip pazarın oynadığını gösteriyorsa zam sınırı pazarın hareketi kadar (en çok %150), indirim sınırı hareketin yarısı kadar (en çok %50) açılır.
  Pazar oynamadıysa eski sınırlar (+%25 / −%15) durur: otel yalnız ucuz kalmışsa fiyat adım adım taşınır.
- Dolan rakip veri eksiği değil, zam yönünde kanıttır. Üst üste 10 gece kapalı olan (mevsimlik) otel sayılmaz. İndirimi doğrulamaz.
- Rakiplerin hepsi dolduysa alışılmış fiyatın %35 üstü önerilir (eskiden neredeyse aynı fiyat kalıyordu).
- Son üç günde yarı boş otele konan zam yasağı yoğun gecede uygulanmaz.
- **"Bu para verilir mi" sınırı.** Yoğun gecede fiyat, misafirin elinde kalan seçeneklerin en uygununa göre tutulur: kalan her rakibin fiyatı × otelin o rakibe göre
  alışılmış farkı, alttan %10. Gerçek 31 Aralık'ta bu sınır olmadan 306 €'luk tek otel 270 € dedirtiyordu; oysa yanda 5 yıldızlı otel 180 €'ydu.
- Ekranda güven etiketi yerine **"Yoğun gece"** ve nedeni yazar: "7 rakibin 5 tanesi satışta görünmüyor, piyasa sizin gibi bir otel için alışılmışın yaklaşık %162 üzerinde".

**Benzetim** (olaydan 1-6 gün önce hiçbir iz yok, sonra rakip fiyatları sıçrar; 80 gün). Takvimsiz satırlar, kural seçilirken hiç bakılmamış 10 otelin üç fiyat düzeyidir:

| Motor | | Eski | Yeni |
|---|---|---|---|
| Takvim bağlı değil (30 deneme) | toplam kâr artışı | %1,7 | %2,1 |
| | yoğun gecelerde | %7,4 | %9,8 |
| | %1'den çok kaybeden, en kötüsü | 2, %2,9 | 1, %1,2 |
| Takvim bağlı (12 deneme) | toplam kâr artışı | %10,0 | %9,9 |
| | yoğun gecelerde | %11,8 | %13,9 |
| | %1'den çok kaybeden otel | 0 | 0 |

"Bu para verilir mi" sınırı (alttan %10) başka 7 otelde seçildi: sınırsız hâlde ortalama kâr aynıydı, en kötü otelin kaybı %5,2 çıkıyordu.
Yoğun gecede doluluk 2 puan kadar düşer: daha az oda daha yüksek fiyata satılır. Olaysız günlerde sonuç değişmedi (%1,55 → %1,53).
Kaybeden otel, zaten değerinin %15 üstünde fiyatlanmış oteldir: takvim bağlı değilse motor bunu göremez.

Gerçek yılbaşı verisinde (Beyoğlu, 8 rakip) 30 Aralık önerisi 82 €'dan 97 €'ya çıktı (kalan rakipler 78-180 €), 31 Aralık 195 €'dan 156 €'ya indi (kalanlar 180 ve 306 €);
olağan 56 gecenin önerisi değişmedi.

**Sınır.** Fiyatlar günde bir okunur; gün içinde başlayan yoğunluk ertesi sabah görülür. Rakip fiyatı yanlışlıkla yükseltilirse tek otel yetmez, en az üç rakip gerekir.

## 32. Senaryo denetimi (29 Aralık 2026)

Yanlış önerileri kullanıcıdan önce yakalamak için dört ayrı sınama kuruldu: doğru cevabı baştan yazılı 105 senaryo, önerinin her gün uygulandığı ardışık günler,
rastgele girdilerle kural sınaması, gerçek Beyoğlu ve Bodrum fiyatlarının bozulması. İlk üçü kalıcı testtir (`tests/sim/senaryolar.py`, `tests/integration/test_scenarios.py`);
bütün senaryolar ve hâlâ zayıf olduğumuz yerler: `docs/SENARYOLAR.md`. **Yeni bir yanlış öneri görülünce önce senaryosu eklenir, sonra motor düzeltilir.**

Önceki motorda 105 durumun 15'i yanlıştı, şimdi hiçbiri değil (4'ü yavaş). Bulunan ve düzeltilenler:

- **Pazarın topluca kayması görülmüyordu** (sezon, fuar, kur): kıyas yalnız komşu gecelerle yapıldığından herkes birden %30 pahalanınca "fiyatınız yerinde" deniyordu. Otel o dönemin
  fiyatını hiç değiştirmediyse kıyas, 7-56 gün önce *geceye benzer süre kala* görülen fiyatlardan kurulur (son dakika indirimi kayma sanılmaz). Fiyatını bilerek değiştirmiş otelin farkına dokunulmaz.
- **Rakiplerinden zaten pahalı otel** pazarla aynı oranda pahalanmaz: kaymanın %25-100'ü, tek gecede %50-100'ü izlenir.
- **Yanlış girilmiş fiyat** (10 € ya da 1000 €): adım adım değil, bir kerede ve adı konarak düzeltilir. Otelin kendi alışılmış fiyatına dönüş de adıma bölünmez (son 3 gün hariç).
- **Zaten doğru fiyattaki otele indirim** deniyordu: fiyat, temkinli hesap ile tam hesabın arasındaysa korunur.
- **Ucuz odası dolan otelin** Google'da görünen üst oda fiyatı "pahalısınız" sayılıyordu; oranı bilinen oda tanınır.
- **En az kalış şartı:** her cumartesi fiyat vermeyen rakip dolmuş sayılmaz (`unusual_gone`). Dolan rakiplerin etkisi basamaklı değil sürekli; tek kalan rakibin aşırı fiyatı en çok %60 zam söyler.
- **Hafta sonunu bilerek ayrı fiyatlayan otel** her hafta sonu indirim önerisi almaz.
- **Üst fiyat sınırı** bazı girdilerde aşılıyordu; otelin sınırı artık her hesaptan önce gelir. "Agresif" stratejisi artık gerçekten fark ediyor. 34 €'nun altında öneri yarım avroluk.

**Benzetim** (kurallar seçilirken hiç bakılmamış oteller; takvimsiz 72, takvimli 30 deneme, 84 gün):

| Takvimsiz otel, kâr artışı | Eski | Yeni |
|---|---|---|
| Olağan sezon | %0,0 | %0,0 |
| Otel bütün sezon tek fiyat | %0,4 | %2,7 |
| Pazar topluca pahalandı | %0,3 | %1,4 |
| Pazar topluca ucuzladı | %0,4 | %2,7 |
| Rakipler son dakikada kırıyor | −%0,1 | %0,0 |
| Ani yoğunluk | %0,5 | %0,4 |
| **Hepsi** | **%0,2** | **%1,2** |
| %1'den çok kaybeden, en kötüsü | 3, %2,1 | 5, %2,4 |

Takvimi bağlı otelde %8,7 → %8,9; %1'den çok kaybeden 0 → 1 (%1,1). §31'deki takvimsiz sayılar doluluğu biliyormuş gibi hesaplanmıştı; burada motor canlıdaki gibi doluluğu görmez, bu yüzden düşüktür.

**Denenip bırakılanlar:** belirsizliği hesabın kendi hatasından ölçmek (kâr aynı, gereksiz değişiklik arttı); yoğun gecede kısmayı bütün pahalı otellere uygulamak (gerçek Bodrum verisinde zam geride kaldı).

## 33. Dört zayıf nokta (29 Aralık 2026, motor v5.3)

§32'nin sonunda açık kalan dört durum ele alındı.

**1. Takvimsiz ve pahalı otel** (`blind_level.py`, `guest_scores.py`). Üç dolaylı işaret, ek istek gerektirmez:
- Otel Google'da ne sıklıkta satışta görünmüyor. Son 35 gecenin beşte birinden çoğunda doluysa fiyat düzeyi en çok %15 yükselir. Üst üste on gece kapalı dönem ve her hafta kapalı gün sayılmaz.
- Neredeyse hiç dolmuyor **ve** aynı ilçede yıldızı, misafir puanı, yorum sayısı benzeyen otellerden belirgin pahalıysa düzey en çok %25 iner. Puan haftalık listeyle zaten geliyordu, atılıyordu.
  Kaba bir ölçüdür (gerçek veride log hata: Beyoğlu 0,33, Antalya 0,40, Bodrum 0,66), bu yüzden tek başına fiyat değiştirmez. En az 12 puanlı otel gerekir.
- Otelci isterse tek sayı yazar: "Son 30 gecede ortalama kaç odanız doluydu?" (45 gün geçerli). %55'in altındaysa zammın yarısı istenir ve indirim daha erken gelir.

| Takvimsiz otel, kâr artışı | Önceki | Şimdi | Ortalama yazılırsa |
|---|---|---|---|
| Olağan sezon | %0,4 | %3,1 | %3,3 |
| Bütün sezon tek fiyat | %0,9 | %2,7 | %3,4 |
| Pazar topluca pahalandı | %2,7 | %3,7 | %3,7 |
| Pazar topluca ucuzladı | %5,6 | %9,2 | %11,1 |
| **Hepsi** | **%2,4** | **%4,7** | **%5,4** |
| Değerinin %30 üstündeki otel | %1,4 | %7,5 | %9,1 |
| %1'den çok kaybeden, en kötüsü | 6, %3,4 | 7, %7,0 | 3, %3,1 |

64'er deneme, 84 gün, ayar yapılırken hiç bakılmamış oteller (tohum 2400-2403; değerinin %20 altı, doğrusu, %15 ve %30 üstü). §32'deki tabloyla doğrudan kıyaslanmaz: orada %30 pahalı otel yoktu.
Misafir puanının hatası benzetimde Beyoğlu'ndaki gibi alındı; puanın fiyatı daha kötü açıkladığı yerde (Bodrum) kazanç daha az olur.

**2. Oynak şehir** (`market_level.AGREE`). Tek rakibin ±%20'si Beyoğlu'nda olağandır ama en az %90'ı aynı yöne kaymışsa bu rastlantı değildir; o zaman otele özgü oynama belirsizliğe katılmaz.
Gerçek Beyoğlu fiyatları: rakipler %50 pahalanınca "koruyun" denen gece %14 → %6, %30 ucuzlayınca %25 → %9. Bozulmamış gecelerde öneri değişmedi. Açık kalan: beş rakip dolmuş, kalanlar %50 pahalıysa hâlâ %21.

**3. İlk hafta** (`EARLY_LOOKS`, `SETTLED`). Pazarın topluca ucuzladığı artık bir haftalık geçmiş beklenmeden görülür: o durumda ilk 28 günün kârı %0,0 → %3,5 (24 deneme, tohum 2000-2007).
Zam bilerek bir hafta bekletilir: 30 yeni otelde hemen istemek ortalamaya yalnız %0,2 ekledi ama %1'den çok kaybeden oteli 2'den 6'ya çıkardı.

**4. Gün içi yoğunluk.** Takvimi bağlı otelde saatlik eşitlemede bir gecenin doluluğu %15 birden artarsa öneri hemen yenilenir ve haber verilir (ücretsiz). Rakipler için 14:30'da ilçe başına tek istekle bu geceye
bir daha bakılır (`second_look`); yönetim panelinde açılır, **varsayılan kapalıdır**. Yaklaşık 0,36 $/ay/ilçe, aynı ilçedeki aboneler paylaşır. Canlı veriyle henüz denenmedi.

Ayrıca bu gecesi dolan otel eskiden "veri yok" sayılıyordu; artık dolu diye kaydedilir (fiyat takvimi en çok 3 gün geç başlıyorsa).

**Denenip bırakılan:** otelcinin haftada yedi sayı girmesi ve bunlardan takvimdeki gibi talep modeli kurulması. İlk 60 denemede %6,6 kazandırıyor görünüyordu; yeni otellerde %0,9'a düştü,
üç otelden birine kaybettirdi (en kötü −%19). Gelecek gecelerin satışı görülmeden fiyat duyarlılığı öğrenilemiyor. Sınırlandırma denemeleri (konum, gece payı, zam tavanı) sonucu değiştirmedi.

## 34. Şehrin etkinlikleri ve kalan kayıplar (30 Aralık 2026, motor v5.4)

**Etkinlikler** (`providers/google_events.py`, `demand.refresh_events`). PredictHQ çıkarıldı. İstenen iki uç nokta canlı denendi, ikisi de kapalı: DataForSEO `google/events` 50304 "temporarily unavailable"
(15 Eylül 2026'da kaldırıldığını duyurdu), SerpApi `google_events` boş dönüyor (Ağustos 2026'da kaldırdı). İkisinin de nedeni Google'ın etkinlik sayfasını kapatması. Etkinlikler artık aynı SerpApi anahtarıyla olağan aramadan okunuyor:
- İl başına haftada 3 sorgu: bu ay ve gelecek ay için etkinlik kutusu, bir de fuar/festival/kongre takvimi sayfalarının özetleri. Ayda il başına yaklaşık 13 istek, var olan ücretsiz kotadan. Ayın son 20 isteğine dokunulmaz.
- Liste `events` tablosunda durur, `events_read:{il}` bir hafta yeniden sorulmasını önler; ildeki bütün oteller aynı kaydı kullanır. Kaynak düşerse eski liste kalır, ertesi gün yeniden denenir. Elle eklenen etkinliğe dokunulmaz.
- Tarih gecelerle eşleşir; büyük etkinliğin adı gerekçede geçer: "…; bu tarihte şehirde ANFAŞ Food Product ve Hotel Equipment fuarları var". Başka ilçedeyse ilçesi yazılır. "İndir" diyen önerinin başlığına eklenmez, ayrıntı metninde kalır.
- Büyük sayılan: birden çok gün süren fuar, festival, kongre, spor organizasyonu; büyükşehir dışında arena, stat ve antik tiyatro konseri. Tek konser küçük etkidir, lig maçı ve kurs büyük sayılmaz.
- Webden okunan bilgi kesin değildir: etkisi 45'i geçmez, aynı geceye düşenler toplanmaz. "Özel gece" eşiği 50 olduğu için tek başına indirimi durduramaz.

**Takvimsiz otelde sakinlik** (`blind_level.QUIET_RISE`). Son 35 gecede hiç "dolu" görünmeyen otelde sıradan gecenin zammının dörtte biri istenir; pay, gecelerinin %12'si dolan otelde tama çıkar. Bölgenin yoğun gecesinde
(pazar o geceye özgü %30 yukarıda ya da olağandan üç fazla rakip dolmuş) zam kısılmaz.

| Takvimsiz otel, hiç bakılmamış 128 deneme (tohum 2700-2707) | v5.3 | v5.4 |
|---|---|---|
| Kâr artışı | %7,9 | %7,8 |
| %1'den çok kaybeden | 9 | 6 |
| En kötü sonuç | −%7,0 | −%3,8 |

Ayar yapılan 64 denemede (2600-2603) kaybeden 10 → 5, en kötüsü −%13,4 → −%7,0. Takvimli otelde sonuç değişmedi (32 deneme, %13,8).
Denenip bırakılan: otelci ortalama doluluğunu yazdığında da aynı kısmayı uygulamak (yeni 64 denemede kaybeden 1 → 2, kâr %4,9 → %4,6); ucuz otelin pazar ucuzlayınca daha az inmesi (kaybeden 1 → 3).

**Oynak şehirde dolan rakipler** (`market_level`). Dolan rakip artık "pahalanıyor" diyen bir oy sayılır. Gerçek Beyoğlu fiyatları, beş rakip dolu ve kalanlar %50 pahalı: "koruyun" %21 → %8, %25'ten çok sapan öneri %26 → %14. Diğer on durum değişmedi.

## 35. iOS ve Android uygulaması (30 Aralık 2026)

`mobile/`: iki telefon için gerçek uygulama (React Native 0.88, Expo 58, TypeScript). Ekranlar telefonun kendi bileşenleriyle çizilir, veriler sunucudan JSON olarak gelir; **uygulama siteyi hiçbir yerde açmaz**, içinde web görünümü yoktur. Komutlar `mobile/README.md` içinde.
İlk sürüm siteyi gösteren bir kabuktu (Capacitor). Mağaza kuralına (Apple 4.2) takılabileceği ve istenen bu olmadığı için bütünüyle kaldırıldı.

- **Sunucu:** `/api/app/v1` (`routers/app_api.py`). Panelin mantığı `services/panel.py`'ye taşındı, site ve uygulama aynı işlevleri kullanır; ekran metinleri `app_view.py`'de.
  Oturum telefonda güvenli alanda duran bir anahtardır, sunucuda yalnız özeti saklanır; 30 gün açılmazsa, parola değişince ya da çıkış yapılınca geçersiz olur. Yalnız otel hesabı girebilir.
- **Ekranlar:** Bugün (otelin cephesi), Öneriler (liste ve takvim), Pazar, Sonuçlar, Ayarlar sekmeleri; gerekçe, rakipler ve harita, talep takvimi, geçmiş testi, raporlar, fiyat kuralları, takvimler, oda tipleri, abonelik, hesap, kurulum, bildirimler.
- **Telefona özel:** günlük hatırlatma, raporun paylaşım penceresiyle açılması, internet yokken son görülen veri (tarihiyle), koyu tema, büyük yazı, yatay ekran.
- **Mağaza kuralları:** kayıt, fiyat ve satın alma yolu yok; hesap uygulamadan silinir (Hesabım, "Hesabı sil"); yasal metinler girişten önce okunur; yalnız bildirim izni istenir.
  Hesap silinince ad, e-posta ve oturumlar hemen gider; otelin başka kullanıcısı yoksa takvimler, kurallar, öneriler ve bildirimler de silinir, faturalar kalır.
- **Güvenlik (site için de geçerli):** oturum parolanın özetine bağlıdır; çıkış yapılan oturum sunucuda da kapanır (`ended_sessions`).
- **Test:** `tests/integration/test_app_api.py` sunucuyu, `mobile/test/android.mjs` öykünücüyü, `mobile/test/ios/OtelRadarTest.swift` GitHub Actions'taki iPhone benzeticisini baştan sona dener.

## 36. iCal'e göre üç yol: normal fiyat tabanı ve oda tipi takvimi (31 Aralık 2026, motor v6-normal)

| Otel | Kural |
|---|---|
| iCal paylaşmıyor | Otelci oda tipine göre **normal fiyat** girer. Öneri bunun altına inmez; yalnız rakipler o geceye özgü pahalanır ya da dolarsa zam istenir, sonra normal fiyata dönülür (`normal_price`). Odalarının ortalama yarısından azı dolu yazıldıysa zam istenmez. |
| Takvimi var, satışı sayılamıyor (oda tipi bağlantısı ya da henüz öğrenilmedi) | Taban yok. İndirim iki kanıt ister: benzer geceler dolmuyor ve pazar ucuzladı ya da otel puanı benzeyenlerden pahalı. Sık dolan tipe zam (`calendar_price`). |
| Oda oda bağlı | Kendi satışından öğrenen motor, değişmedi. |

7 gündür okunamayan takvim sayılmaz. Odaların yarısından azını gösteren takvimle indirim önerilmez.

**Oda tipi bağlantısı.** Kurulum ayarlarında tip seç, tek bağlantı yapıştır, oda sayısını yaz. Takvim yalnız "tip doldu ya da kapalı" der; satılan oda sayısı okunmaz. Kaynaklar (Booking.com sayfası 403 verdi, arama özetinden):
[Booking.com](https://partner.booking.com/en-us/help/rates-availability/extranet-calendar/syncing-your-bookingcom-calendar-third-party-calendars) (tip başına tek oda, kanal yöneticisiyle yok),
[AirHost](https://support.airhost.co/en/articles/9398580-channel-manager-how-to-use-icalendar-ical) (tip başına "dolu / boş"),
[HotelRunner/Wix](https://support.wix.com/en/article/wix-hotels-by-hotelrunner-connecting-hotelrunner-ical-to-your-site),
[Sirvoy](https://help.sirvoy.com/connecting-to-ical-channels-vrbo-flipkey-etc), [Airbnb](https://www.airbnb.com/help/article/99). Elektra için kamuya açık bilgi bulunamadı.

**Ölçüm (benzetim, hiç kullanılmamış tohum 6000-6007, 192 otel, 84 gün).** "Kaybeden": %1'den çok. "Önce": takvimsiz eski motor.

| Grup | Kâr artışı | Kaybeden | En kötü | Doluluk |
|---|---|---|---|---|
| Önce (iCal yok ve oda tipi) | %5,7 | 13 | −%13,6 | +2,6 |
| iCal yok, normal fiyat yazdı | −%0,1 | 9 | −%4,4 | −0,2 |
| iCal yok, yazmadı | %0,0 | 0 | −%0,8 | 0,0 |
| Oda tipi iCal'i | %6,3 | 4 | −%4,0 | +3,0 |
| Oda oda iCal (önce = sonra) | %17,3 | 4 | −%9,9 | +10,0 |

- **Takvimsiz otel artık kazanmıyor.** Tabanın bedeli budur: kâr %5,7'den sıfıra indi, kaybeden azaldı. Kazanç için iCal gerekir.
- Yazılan normal fiyatla kalan 9 kayıbın hepsi "sezon sonu": yoğun dönemde yazılan normal fiyat kışta yüksek kalıyor ve altına inilmiyor. Otelci normal fiyatı sakin döneme göre güncellemeli.
- "Zarar yok" denemez; bunlar benzetim sonuçlarıdır. Oda oda takvimde kalan kayıplar için ayar tohumlarında denenen ihtiyat ayarları (CARE, PROBE, benzer otellere göre sınır) net iyileşme vermedi, motor değiştirilmedi.
- Yeni bağlanan oda oda takvimi (ilk haftalar) bu tabloda ölçülmedi.
- Tarayıcı (E2E) testleri bu geliştirme makinesinde çalıştırılamadı (test imajında tarayıcı yok).

## 37. Normal fiyat ayda bir sorulur (1 Ocak 2027)

Sezon sonunda eskiyen normal fiyat kayıp yaratıyordu. İki değişiklik:

- Yazılan fiyat 30 gündür onaylanmamışsa **ve görülen fiyatlar daha düşükse** Bugün ekranı yeniden sorar. Taban kuralı aynıdır.
- Kusur düzeltildi: "normale dönün" önerisine uyulan geceler, normal fiyat sonradan indirilse de eski yüksek fiyatta kalıyordu. Artık iner (otelin eski fiyatının altına inmez).

Benzetim, takvimsiz ve normal fiyat yazan 192 otel; "kaybeden" %1'den çok. Otelcinin sorulunca yalnız indirdiği varsayıldı.

| Tohum | Sormadan: kaybeden / en kötü | Sorarak: kaybeden / en kötü |
|---|---|---|
| 6000-6007 | 10 / −%4,4 | 4 / −%1,5 |
| 7000-7007 | 8 / −%1,8 | 6 / −%1,9 |
| 8000-8007 (kural seçildikten sonra ilk kez) | 6 / −%3,6 | 0 / −%0,9 |

- Ortalama kâr iki durumda da yaklaşık sıfır.
- Yeniden sorulunca yukarı da yazılabilirse sonuç kötüleşiyor (7000-7007: kaybeden 8'den 16'ya); bu yüzden yalnız düşükse sorulur.
- Otelci soruyu yanıtlamazsa kazanım olmaz. Uygulamada bu soru henüz yok.

## 38. Normal fiyat kuralı kaldırıldı; takvimsiz otel ortalama doluluğa göre (1 Ocak 2027, motor v7-kanit)

§36-37'deki "normal fiyatın altına inme" kuralı takvimsiz oteli zararsıza yakın ama kazançsız bırakıyordu. Kaldırıldı (ekranları ve
`room_normals` modeliyle birlikte; veritabanında kalan tablo kullanılmaz). Yerine oda tipi takvimli otelin kuralı (`calendar_price`):
gecelerin ne sıklıkla dolduğu, otelcinin ayda bir yazdığı ortalama dolu oda sayısından tahmin edilir; puanı benzeyen oteller ve
pazarın hareketiyle birlikte indirim ya da zam istenir.

Benzetim, takvimsiz otel, 84 gün, 192'şer otel; cevap 10 puan hatalı. "Kazanan / kaybeden": %1'den çok.

| Tohum | Ortalama kâr | Kazanan | Kaybeden | En kötü | Doluluk |
|---|---|---|---|---|---|
| 9000-9007 | +%5,5 | 86 | 11 | −%4,0 | +4,5 puan |
| 11000-11007 | +%3,8 | 70 | 9 | −%3,2 | +3,6 puan |

Kural 6000-6007'de seçildi; yukarıdakiler sonradan, ilk kez koşulan otellerdir.

- Kazanç iki şeye bağlı: ayda bir doluluk cevabı (yoksa indirim önerilmez) ve otelin Google puanı (puan bilinmiyorsa kazanç yaklaşık sıfır).
- Kazancın çoğu fiyatı yüksek olan otelde: %30 pahalı otelde +%13, %20 ucuz otelde +%1.
- Sıfır zarar yoktur. Gerçek otellerde henüz sınanmadı.
- Uygulamada doluluk sorusu zaten var.

