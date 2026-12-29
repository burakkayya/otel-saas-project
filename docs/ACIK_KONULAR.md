# Açık Konular, Riskler ve Sonraki Adımlar

Tarih: 1 Kasım 2026. Öncelik: **K** = canlıya geçmeden önce kritik, **Y** = yüksek, **O** = orta.
Yapılanlar için: [`YAPILANLAR.md`](YAPILANLAR.md).

## 1. Veri kaynakları ve hukuk

| # | Konu | Öncelik | Durum / ne yapılmalı |
|---|---|---|---|
| 1.1 | **Amadeus Self-Service kapandı** (17 Temmuz 2026). | — | **Kapandı.** Uçuş sinyali SerpApi Google Flights'tan alınıyor (bkz. 1.2d). |
| 1.2 | Makcorps / Caviar (RapidAPI), LiteAPI, Travelpayouts. | — | **Kaldırıldı.** Rakip fiyatı DataForSEO Google Hotels'tan alınıyor. |
| 1.2b | **Canlıda kalan oda verisi yok.** | K | Google oda sayısı vermiyor. Rakip doluluğu yerine "fiyatı görünmeyen rakip payı" (pazar sıkışıklığı) kullanılıyor; bu satış kanıtı değildir. **Bright Data sonraya bırakıldı** (kodu yok): belgelerinde kalan oda alanı görünmüyor; bağlanırsa `HotelRateProvider` sözleşmesine uyan bir istemci yazmak yeterli. |
| 1.2d | **SerpApi (uçuş) ve DataForSEO Google Trends bağlı, canlı denendi (28 Aralık).** | Y | Yazlık illerde SerpApi ilk rota iç hat (İstanbul). SerpApi ücretsiz plan ayda 250 istek (yaklaşık 14 il); ticari kullanım koşulları hukukçuyla teyit edilmeli. |
| 1.2c | **DataForSEO (Google Hotels) tek fiyat kaynağı.** | Y | Otel başına günde bir takvim isteği (~0,008 $). Tek "Standart oda" fiyatı; oda tipi ayrımı yok. Kanal farkı düzeltmesi kaldırıldı (artık Google ile Google kıyaslanıyor). |
| 1.3 | Veri kaynaklarının yasal durumu ve ticari kullanım koşulları (doküman 9.1, 11). | K | Yönetim paneli → **Yasal kontrol listesi** 7 madde, hiçbiri tamamlanmadı. Her madde için yazılı kanıt notu zorunlu tutuldu. |
| 1.4 | Etkinlik kaynağı | — | **Kapandı (30.12.2026).** PredictHQ çıkarıldı; etkinlikler SerpApi Google aramasından il başına haftada bir okunuyor (YAPILANLAR §34). |
| 1.5 | Google Places önbellekleme/saklama kısıtları (konum bir kez çekilip saklanıyor). | Y | Google kullanım koşullarına göre `lat/lng` saklama süresi ve `place_id` dışı alanların saklanması kontrol edilmeli. |
| 1.6 | KVKK: aydınlatma metni, gizlilik politikası, kullanım koşulları **taslak**. | K | Hukukçu onayı; VERBİS kaydı gerekip gerekmediği; veri işleme sözleşmesi (LLM ve barındırma sağlayıcıları için). |
| 1.7 | LLM ile oda eşleme hangi servisle yapılacak (doküman açık soru #6). | O | Kod Anthropic Messages API'si için yazıldı (`LLM_API_KEY`, `LLM_MODEL`); yalnızca oda adı gönderiliyor. Maliyet ve gizlilik değerlendirmesi yapılmalı. Anahtar yoksa belirsiz adlar "Diğer" + inceleme kuyruğu. |
| 1.8 | Booking.com ve aggregator verisinin ticari kullanımı. | K | Kaynak API'nin hangi OTA'lardan veri sağladığı ve yeniden kullanım hakkı yazılı olarak teyit edilmeli. |
| 1.9 | Google Trends resmi API (alfa). | O | DataForSEO üzerinden bağlandı (1.2d); resmi API onayı alınırsa geçilebilir. Üçüncü taraf kullanımı için hukuk teyidi gerekir. |

## 2. Ürün ve iş modeli

| # | Konu | Öncelik | Durum |
|---|---|---|---|
| 2.1 | Paketler: €29 / €59 / €119 / €249’dan, oda sayısına göre; deneme 60 gün, pilot 6 ay. | Y | Karar verildi, sitede (YAPILANLAR §24–25). Açık kalan: Türkiye’deki otele döviz fiyatı yazılabilir mi, yoksa TL mi gerekir; ücretsiz dönemden kendiliğinden ücretliye geçiş için gereken onay metni (mali müşavir, hukukçu). |
| 2.2 | Tarama kapsamı: yalnız aboneler ve rakipleri. | — | Varsayılan `compset`; maliyet abone sayısıyla büyür. Etki bu kapsamda da ölçülür: otelin kendi karşılaştırma geceleriyle (YAPILANLAR §23). Kontrol otelleriyle (DiD) ikinci bir ölçüm istenirse Sistem ekranından bütün il açılır. |
| 2.3 | Pilot otellerin bulunması (açık soru #4) ve kontrol grubu seçimi (#5). | Y | Kod tarafı hazır (±1 yıldız, aynı il). Bölge başına 10-15 kontrol oteli şartı arayüzde gösteriliyor; seçim kriterleri pilotla birlikte netleşmeli. |
| 2.4 | Öneri motorunun gerçek sonuçla kalibrasyonu. | Y | v5 motoru gerçek Bodrum kış fiyatlarıyla ve benzetimle sınandı (YAPILANLAR §22–23). Zarar etme ihtimali küçüldü ama sıfır değil. Benzetim gerçek gelir değildir; ilk pilot otellerin karşılaştırma geceleriyle doğrulanmalı. |
| 2.5 | Ödeme altyapısı yok. | Y | Abonelik kendiliğinden yenilenir ve fatura kaydı açılır, ama para kendiliğinden çekilmez: tahsilatı yönetici işler. iyzico / Stripe vb. entegrasyonu ve e-fatura/e-arşiv gerekli. |
| 2.6 | E-posta. | O | Parola sıfırlama bağlantısı SMTP ile gönderiliyor (`SMTP_*`, `PUBLIC_URL`); SMTP hesabı girilmeli. "Önemli öneri" ve haftalık özet e-postaları henüz yok. |
| 2.7 | Oda sayısı yalnız takvimle doğrulanır. | O | Takvim bağlamayan otelin sayısı beyandır; Yönetim → Abonelikler’de "Yalnız beyan" yazar. Oteli az bildirip odalarının bir bölümünü bağlayan da fark edilmez. |
| 2.8 | Ürün adı. | O | "OtelRadar" çalışma adıdır; marka tescil kontrolü yapılmadı. `APP_NAME` ile değişir. |

## 3. Algoritma ve veri

| # | Konu | Öncelik | Durum |
|---|---|---|---|
| 3.1 | Dini bayram ve okul tatili tarihleri yaklaşık. | Y | `app/services/calendar_tr.py` içinde 2025-2027 elle girildi. Diyanet ve MEB takvimiyle doğrulanmalı . |
| 3.2 | Vergi kapsamı normalizasyonu (KDV, konaklama vergisi) (doküman 9.1). | Y | **Yapılmadı.** Kaynağın fiyatları vergili mi vergisiz mi döndürdüğü netleşmeden normalize edilemez. Gelen fiyat olduğu gibi EUR'a çevriliyor. |
| 3.3 | Enflasyon kaynaklı kaymaların ayrıca izlenmesi. | O | Tüm fiyatlar EUR'a çevriliyor; TL bazlı ayrı enflasyon takibi yapılmıyor. |
| 3.4 | Oda tipi başına tek fiyat. | O | Kahvaltı farkı düzeltiliyor (YAPILANLAR §28). Kalan: iptal koşulu ayrılmıyor; yarım pansiyon fiyatı çevrilmiyor. Her şey dahil otel yalnız kendi gibilerle kıyaslanıyor (§29). |
| 3.5 | Gelişmiş zaman serisi modelleri. | O | Bilinçli olarak kapsam dışı (doküman 2.3); veri biriktikçe değerlendirilecek. |
| 3.6 | Uçuş ve arama sinyalinin çözünürlüğü. | O | Uçuş: 2/4/6/8 hafta örnekleri, ±7 güne yayılır; daha uzak tarihler nötr. Arama ilgisi il başına tek değer: son dört hafta, önceki iki yılın aynı haftalarına göre. |
| 3.7 | Geçmiş veri. | O | Öneri ilk günden, rakiplerin önümüzdeki 60 gecelik fiyatından üretilir. "7 günde değişim" ikinci haftada, geçmiş test birkaç hafta sonra anlamlı olur. |
| 3.8 | Otelin sezon boyu yanlış olan genel fiyat düzeyi. | — | **Oda takvimleri bağlı otelde çözüldü** (YAPILANLAR §23). Takvim yoksa motor hâlâ otelin rakiplere göre alışılmış konumunu korur: satışı görmeden düzeyin yanlış olduğu bilinemez. |
| 3.9 | Canlıda otelin kendi satışı. | Y | Yalnız iCal takvimiyle bilinir. En az 4 oda ve odaların en az yarısı, oda başına ayrı takvimle bağlanmalı; kurulum adımlarına eklendi. Oda sayısı çok olan otelde tek tek takvim zahmetlidir: PMS ya da kanal yöneticisi bağlantısı gerekir. Kapatılan (satılmayan) oda ile satılan oda takvimde ayrılamaz; uzun kapanışlar elenir, kısa olanlar satış sayılır. |

## 4. Teknik

| # | Konu | Öncelik | Durum |
|---|---|---|---|
| 4.1 | Veritabanı göçleri (migration). | Y | Şimdilik `create_all` kullanılıyor. Canlıya geçmeden Alembic eklenmeli; şema değişiklikleri sürümlenmeli. |
| 4.2 | Docker imajı bu ortamda derlenemedi. | O | Geliştirme ortamında Docker Hub erişimi kapalı olduğu için `docker compose build` burada çalıştırılamadı; compose dosyası doğrulandı ve `scripts/start.sh` yerel PostgreSQL'e karşı başarıyla denendi. İlk `docker compose up --build` sizin makinenizde doğrulanmalı. |
| 4.3 | Harici sistemler için API kimlik doğrulaması. | O | JSON API şu an oturum çereziyle çalışıyor; PMS/kanal yöneticisi entegrasyonları (Faz 4) için API anahtarı / OAuth gerekir. |
| 4.4 | Giriş denemesi sınırlayıcısı bellek içi. | O | Tek süreçte doğru çalışır; birden çok sunucu kopyasında Redis vb. paylaşımlı depo gerekir. |
| 4.5 | Yedekleme, izleme, hata takibi. | O | PostgreSQL yedekleme planı, Sentry vb. hata takibi, uptime izleme kurulmalı. |
| 4.6 | Arka plan işleri web sürecinde. | O | Yönetim panelinden tetiklenen işler web sürecinde arka planda çalışıyor; uzun işler için kuyruk (RQ/Celery) düşünülebilir. Zamanlanmış işler ayrı `worker` servisinde. |
| 4.7 | Çoklu kullanıcı / otel zinciri. | O | Bir otele birden çok kullanıcı eklenebiliyor ama zincir (bir hesapta birden çok otel) yapısı yok. |
| 4.8 | Yazı tipleri ve Chart.js yerel. | — | İnternet bağlantısı olmadan da arayüz tam çalışır (Google Fonts bağımlılığı kaldırıldı). |
| 4.10 | Ücretsiz rapor canlı veriyle denenmedi. | O | Canlı yol sahte sağlayıcıyla sınandı. DataForSEO bakiyesi yüklenince bir otelle denenmeli (yaklaşık 0,08 €). |
| 4.11 | Ziyaretçi adresi vekil sunucu arkasında. | O | Uygulama bir vekil sunucunun (nginx vb.) arkasındaysa `FORWARDED_ALLOW_IPS` ayarlanmalı; yoksa saatlik arama sınırı bütün ziyaretçileri tek kişi sayar. |
| 4.12 | Otel tipi listede her otel için kesin değil. | D | Adı tipini söylemeyen oteller (gerçek listede %61) "standart" ve belirsiz sayılıyor. Oda sayısı veya olanak bilgisi bağlanırsa daraltılabilir. |
| 4.13 | SerpApi ücretsiz kotası. | O | Abone başına haftada yaklaşık 9 sorgu gerekir; ayda 250 ücretsiz sorgu 4–5 aboneye yeter. Sonrasında 25 $'lık plan ve `SERPAPI_MONTHLY_LIMIT=1000`. |
| 4.14 | Kahvaltının payı (%25) varsayım. | O | Test anahtarıyla iki otelde %33–38, canlıda dört otelde %10–24, bir otelde %91 ölçüldü. Canlı okuma biriktikçe kendiliğinden ölçüme döner; ilk 10 otelden sonra bakılmalı. |
| 4.15 | Oda basamağı sınırları (%15, %50). | D | 9 gerçek otele bakılarak seçildi; daha çok otel okununca gözden geçirilmeli. Öneriyi etkilemez, yalnız karşılaştırma tablosunu. |
| 4.16 | Gece taraması ardışık günlerde canlı izlenmedi. | O | Ertesi gün kayıtlı fiyatlarla benzetildi. Fiyat değişimi, uygulama tespiti ve ölçüm gerçek otelde en az bir hafta izlenmeli. |
| 4.17 | Google Places ve fiyat raporu canlı denenmedi. | O | Denemede Places kapalıydı (ücretli); rapor aynı arama ve takvim kodunu kullanır. |
| 4.18 | Gün içi ikinci bakış canlı denenmedi. | O | Kod hazır, yönetim panelinde kapalı duruyor. İlçe başına günde bir istek, yaklaşık 0,36 $/ay (YAPILANLAR §33). Açmadan önce bakiye yüklenmeli (0,21 $ kaldı). |
| 4.19 | Misafir puanı ekranda gösterilmiyor. | D | Fiyat düzeyini sınamakta kullanılıyor (YAPILANLAR §33); rakip listesinde gösterilmesi ayrı iş. |
| 4.20 | Takvimsiz otelde kayıp tümüyle bitmedi. | O | Hiç bakılmamış 128 denemede 6 otel %1'den çok kaybetti, en kötüsü %3,8 (önce 9 ve %7,0). Ayar yapılan grupta bir otel hâlâ %7,0 kaybediyor. Kesin çözüm iCal. |
| 4.21 | Oynak şehirde dolan rakipler. | D | Beyoğlu'nda beş rakip dolup kalanlar pahalanınca "koruyun" denen gece %21 → %8 (YAPILANLAR §34). |
| 4.22 | Etkinlik listesi eksik olabilir. | O | Google yalnız öne çıkanları veriyor; tarihi ya da adı belirsiz olan atlanıyor. Bu yüzden etkisi sınırlı, "özel gece" saydırmaz. Kaçan etkinlik yönetimden elle eklenir. |
| 4.9 | Python sürümü. | O | Geliştirme makinesinde sistem Python'u 3.10; proje 3.12 istediği için `.venv` uv ile kurulan 3.12.16'dan oluşturuldu. Docker imajı 3.12. |

**Güncelleme (2 Kasım 2026):** 4.2 kapandı. `docker compose up --build` bu makinede çalıştı. İlk açılışta web
servisi tohumlama bitmeden "unhealthy" oluyor ve worker başlamıyordu. Sağlık denetimine `start_period` eklendi ve worker'ın
denetimi kapatıldı.

## 4b. Arayüz (Impeccable turundan kalanlar, ayrıntı: `docs/UI_AUDIT.md`)

| # | Konu | Öncelik | Durum / ne yapılmalı |
|---|---|---|---|
| 4b.1 | Alan bazlı form hataları | O | **Kısmen açık.** Fiyat kuralları ve hesap formunda hatalı alan `aria-invalid` ve altında Türkçe mesaj taşıyor; 422'de girilen değerler korunuyor. Yönetim formları hâlâ özet kutusu + yönlendirme kullanıyor; alan bazlı hata onlara da eklenmeli. |
| 4b.2 | Veri hattı sayfası yenilemesi | — | **Kapandı.** Sayfa yenilenmiyor; çalışan iş varsa canlı bölge (`aria-live`) 4 sn'de bir yoklanıyor, odak ve kaydırma korunuyor. |
| 4b.3 | Ham kodlar | — | **Kapandı.** Denetim kaydı işlemleri ve etkinlik kategorileri Türkçe etiketle gösteriliyor (`AUDIT_LABELS`, `EVENT_CATEGORY_LABELS`). |
| 4b.4 | İlk kurulum adımları | — | **Kapandı.** Adımlar gerçek işaretlere bağlı (rakip onayı/elle ekleme, oda tipi düzeltme, fiyat sınırı); ilerleme çubuğu eklendi. |
| 4b.5 | "Bu gece, tüm oda tipleri" şeridi | — | **Kapandı.** Birden çok kategorili otellerde kahraman alanın altında kategori başına bu gecenin önerisi. |
| 4b.6 | Teknik terimler | O | Kısmen: menü ve başlıkta "Backtest" yerine "Geçmiş test", MAPE "Ortalama sapma". Fark-içinde-fark açıklamalı olarak duruyor. |
| 4b.7 | Tablo semantiği | O | Kısmen: pazar ızgarası ve paket karşılaştırmasında satır başlıkları `th scope`, ızgarada `caption` var. Diğer tablolarda yok. |
| 4b.8 | Giriş ekranındaki demo hesap kutusu | O | Yönetici e-postasını herkese gösteriyor. Yalnızca demo modda göründüğü için kabul edildi; canlıya geçişte kaldırılmalı. |

## 4c. Telefon uygulaması (ayrıntı: `mobile/README.md`)

- **Mağazaya çıkış:** https ile yayında bir alan adı, Google Play ve Apple Developer hesapları, imza anahtarları ve inceleme için deneme hesabı gerekiyor. Uygulama kimliği `com.otelradar.app`; ilk yüklemeden sonra değiştirilemez.
- **Anlık bildirim:** şimdilik telefonun kendi günlük hatırlatması var. Sunucudan bildirim için Firebase ve Apple anahtarları gerekir.
- **Apple incelemesi:** siteyi gösteren uygulamalar "yetersiz işlev" gerekçesiyle reddedilebilir (madde 4.2). Hatırlatma, paylaşım ve çevrimdışı ekranı bunun için var; anlık bildirim eklemek kabul olasılığını artırır.
- **Sürüm:** Capacitor 9, Node 24 ve Xcode 27 istiyor; Apple yeni Xcode'u zorunlu tuttuğunda geçilecek.

## 5. Doküman yol haritasına göre durum

- **Faz 1 (MVP):** veri katmanı, compset, oda eşleme, fiyat önerisi v1, panel, backtest raporu: **tamam** (demo veriyle).
  Talep verisi: Amadeus için kaynak kararı gerekli (madde 1.1).
  Birim ekonomisi hesabı: araç hazır, gerçek fiyatlar girilmeli.
- **Faz 2:** ölçüm paneli ve kontrol grubu: **kod hazır**; pilot oteller ve gerçek veri gerekiyor.
- **Faz 3-4:** Antalya pilotu (kod iki ili de destekliyor), Türkiye geneli, PMS entegrasyonu, kesin ROI: açık.

## 6. Hemen yapılacaklar (önerilen sıra)

1. Makcorps ve Caviar için birer örnek yanıt alın; kalan oda bilgisini ve vergi kapsamını kontrol edin (1.2, 3.2).
2. Uçuş talebi için Amadeus yerine kaynak kararı verin (1.1).
3. Yasal kontrol listesini kanıtlarıyla doldurun (1.3, 1.6, 1.8).
4. Sağlayıcı birim fiyatlarını girip paket fiyatlarını birim ekonomisine göre belirleyin (2.1).
5. Alembic'i ekleyin, ardından `DATA_PROVIDER=live` ile Muğla'da sınırlı bir canlı tarama başlatın.
