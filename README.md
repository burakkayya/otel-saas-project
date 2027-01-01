# OtelRadar: Otel Dinamik Fiyatlandırma ve Rakip Analizi (MVP)

Otelin hiçbir iç sistemine (PMS, kanal yöneticisi) bağlanmadan, halka açık fiyat ve envanter verisiyle
rakip analizi yapıp her oda tipi ve konaklama tarihi için **fiyat önerisi, taban, tavan ve gerekçe** üreten SaaS.
Kapsam: **Türkiye'nin 81 ili** (kıyı, şehir, iç bölge, dağ). Kaynak doküman: `otel-fiyatlandirma-proje-dokumani.md` (v1.0).

> Çalışma adı "OtelRadar"dır; `APP_NAME` ile değiştirilebilir (marka tescili kontrol edilmedi).

- Yapılanların tam listesi: [`docs/YAPILANLAR.md`](docs/YAPILANLAR.md)
- Açık kalan konular ve riskler: [`docs/ACIK_KONULAR.md`](docs/ACIK_KONULAR.md)

---

## Hızlı başlangıç

### A) Docker ile (önerilen)

```bash
cp .env.example .env          # Windows: copy .env.example .env
docker compose up --build
```

- Uygulama: http://localhost:8000
- API belgeleri: http://localhost:8000/api/docs
- Veritabanı arayüzü (isteğe bağlı): `docker compose --profile tools up adminer` → http://localhost:8080

İlk açılışta demo veri otomatik kurulur (72 otel, ~190.000 fiyat gözlemi, 8 abone; yaklaşık 1-2 dakika).
Verileri sıfırlamak için: `docker compose down -v && docker compose up --build`.

### B) Docker olmadan (VS Code)

```bash
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
set DATABASE_URL=sqlite:///./data/app.db      # PowerShell: $env:DATABASE_URL="sqlite:///./data/app.db"
python -m app.cli seed
python -m uvicorn app.main:app --reload
```

VS Code'da: **Çalıştır ve Hata Ayıkla → "OtelRadar: sunucuyu çalıştır (SQLite, demo)"**, ya da
**Terminal → Görevi Çalıştır** menüsündeki hazır görevler (Docker, testler, demo veri, lint).

### Demo hesapları

| Rol | E-posta | Parola |
|---|---|---|
| Otel (abone) | `otel@otelradar.local` (ve `otel2…otel8@otelradar.local`) | `Demo1234!` |
| Yönetici | `admin@otelradar.local` | `.env` içindeki `ADMIN_PASSWORD` (varsayılan `Admin123!`) |

**Üretime çıkmadan önce** `SECRET_KEY` ve `ADMIN_PASSWORD` değiştirilmeli, `SECURE_COOKIES=true` yapılmalıdır.

---

## Ekranlar

**Herkese açık:** tanıtım sayfası, paketler, giriş, 2 adımlı kayıt (otel adı + adres → OTA kaydıyla eşleştirme),
parola sıfırlama talebi, KVKK / gizlilik / kullanım koşulları taslakları, hata sayfaları.

**Otel paneli (`/panel`):** panel (bu gecenin önerisi, 60 günlük öneri/piyasa grafiği, talep, tahmini etki,
bildirimler), fiyat önerileri (liste + takvim ısı haritası, "Uyguladım" işaretleme, CSV), öneri ayrıntısı
(şelale grafiğiyle fiyatın nasıl oluştuğu, girdiler, rakip fiyatları, öneri geçmişi), pazar fiyat ızgarası
(fiyat / kalan oda), rakip seti (benzerlik puanı, harita, ekle/çıkar/onayla), talep ve sezon (bileşenli talep
skoru, etkinlikler, tatiller, mevsim katsayısı), uyum ve etki (uyum oranı, kontrol grubu DiD), backtest,
raporlar (CSV), oda tipleri (eşleme düzeltme), bildirimler, fiyat kuralları, abonelik (paket değiştir, faturalar,
iptal), hesabım, ilk kurulum sihirbazı.

**Yönetim paneli (`/admin`):** özet (MRR, aboneler, veri hattı, API kullanımı), oteller (liste + ayrıntı +
"otel paneline bak"), abonelikler, paketler, faturalar, kullanıcılar, veri hattı (işleri çalıştır, geçmiş),
API ve maliyet (birim ekonomisi hesaplayıcı), oda eşleme inceleme kuyruğu, öneri modeli (ağırlıklar + deneme
backtest), etki ölçümü (DiD), talep ve etkinlikler, yasal kontrol listesi, denetim kaydı, sistem ayarları.

---

## Mimari

```
app/
  main.py            FastAPI uygulaması, oturum, güvenlik başlıkları, hata sayfaları
  config.py          .env ayarları
  models.py          SQLAlchemy modelleri (dokümandaki 8 tablo + uygulama tabloları)
  web.py             şablon motoru, Türkçe biçimlendirme, yetki, CSRF
  routers/           public, auth, hotel (/panel), admin (/admin), api (/api/v1)
  services/
    providers/       demo (sentetik) ve live (DataForSEO, SerpApi, Google Places, ECB) istemcileri
    room_mapping.py  kural sözlüğü + (yalnızca belirsizler için) LLM
    compset.py       mesafe/yıldız/oda tipi/fiyat bandı puanlaması, elle ekleme, geri bildirim
    seasonality.py   aylık katsayı (gözlem + bölgesel ön bilgi)
    demand.py        talep skoru: 50 = normal; uçuş ve arama ilgisi temel, etkinlik ve tatil ek
    market_level.py  pazarın o gece otele söylediği fiyat (rakip rakip olağan fark)
    normal_price.py  iCal paylaşmayan otelin kuralı: normal fiyatın altına inme, yalnız pazar sıkışınca zam iste
    calendar_price.py takvimi olan ama satışı sayılamayan otelin kuralı: dolan geceler ve pazar kanıtıyla in ya da çık
    guest_scores.py  Google puanı benzeyen otellere göre fiyat farkı
    ical.py          oda ve oda tipi takvimleri: hangi gece kaç oda satıldı, hangi tip doldu
    demand_model.py  otelin kendi satışından gecenin talebi, fiyat duyarlılığı ve en kazançlı fiyat (saf hesap)
    own_sales.py     takvim ve fiyat kayıtlarını demand_model ile impact'e bağlar; karşılaştırma geceleri
    impact.py        karşılaştırma geceleriyle etki ölçümü (saf hesap, her zaman "tahmini")
    pricing.py       öneri motoru (taban/tavan zorunlu, gerekçe JSON, model sürümü)
    backtest.py      o gün bilinen veriyle geriye dönük test
    uptake.py        öneriye uyum (davranış ölçümü)
    roi.py           kontrol otelleriyle fark-içinde-fark; yalnız bütün il taranıyorsa (her zaman "tahmini")
    costs.py         abone başına API maliyeti
    pipeline.py      zamanlanmış işler ve iş kaydı
  scheduler.py       APScheduler (Docker'da ayrı 'worker' servisi)
  seed.py, cli.py    demo veri ve komut satırı
  templates/, static/  arayüz (Jinja, kendi tasarım sistemi, Chart.js, yerel yazı tipleri)
tests/               birim, entegrasyon, tarayıcı (E2E) testleri
```

### Fiyat önerisi nasıl hesaplanır?

1. **Pazarın sözü.** Rakiplerin o geceki fiyatı, her rakibin otele göre olağan farkıyla düzeltilir; ortancası otelin
   o geceki pazar fiyatıdır.
2. **Normal fiyat** (yalnız iCal paylaşmayan otelde). Öneri, otelcinin yazdığı normal fiyatın altına inmez. Yalnız rakipler o
   geceye özgü pahalanır ya da dolarsa zam istenir; sıkışma geçince normal fiyata dönülür. Otelci odalarının yarısının boş
   olduğunu yazdıysa zam istenmez.
   **Takvimin kanıtı** (oda tipi takvimi bağlı ya da satışı henüz öğrenilmemiş otelde). Normal fiyat tabanı yoktur. İndirim iki
   kanıt ister: benzer geceler dolmuyor ve pazar ucuzladı ya da otel, puanı benzeyen otellerden pahalı.
3. **Otelin kendi satışı** (oda takvimleri bağlıysa). Gecenin beklenen talebi, misafirin fiyata duyarlılığı ve kalan oda
   birlikte hesaplanır; oda gideri düşüldükten sonra en çok kazandıran fiyat seçilir. Duyarlılık her fiyat değişikliğinden
   öğrenilir: aynı gecenin rezervasyonu yeni fiyatla hızlandı mı, yavaşladı mı? **Deneme gecelerinde** öneri kurayla en çok %8
   yukarıda ya da aşağıda tutulur; **karşılaştırma gecelerinde** (ilk iki ay sekiz, sonra on altı haftada bir) otel kendi
   fiyatında kalır ve önerilerin etkisi bunlarla ölçülür.
4. Fark olağan oynamadan küçükse mevcut fiyat korunur. Dolu otele ve özel geceye indirim, boş ve yakın geceye zam önerilmez.
5. **Taban** ve **tavan** ile otelin kendi en düşük ve en yüksek fiyatı her zaman geçerlidir.
6. Her öneri, gerekçesi ve tüm girdileriyle `price_suggestions.rationale` (JSONB) alanına `model_version` etiketiyle
   kaydedilir.

Etki aynı karşılaştırma geceleriyle ölçülür; başka otel taramak gerekmez. Ayrıntı: `docs/YAPILANLAR.md` §22–23.

Ağırlıklar yönetim panelinden değiştirilebilir; yayına almadan önce "deneme backtest" ile karşılaştırılır.

---

## Testler

```bash
pytest tests/unit tests/integration          # 520 test; dosyaları dört gruba bölüp koşunca ~7 dk (SQLite)
pytest --cov=app tests/unit tests/integration # kapsam ~%94
python -m playwright install chromium
pytest -m e2e tests/e2e                       # 13 gerçek tarayıcı testi
```

PostgreSQL üzerinde çalıştırmak için:

```bash
TEST_DATABASE_URL=postgresql+psycopg2://kullanici@localhost:5432/test_db pytest tests/unit tests/integration
```

## Telefon uygulaması

iOS ve Android uygulaması `mobile/` klasöründedir; derleme, test ve mağaza adımları [mobile/README.md](mobile/README.md) içinde.

## Yararlı komutlar

```bash
python -m app.cli init-db
python -m app.cli seed --scale 1.0 --history 120 --horizon 60
python -m app.cli reset-demo
python -m app.cli run-job daily_pipeline     # demand_refresh, suggestions, compset_rebuild, uptake, roi_did, backtest
python -m app.cli create-admin yeni@ornek.com Parola123 "Ad Soyad"
```

## Canlı veriye geçiş

Taranan iller: abonesi olan iller kendiliğinden taranır; `SCAN_PROVINCES="Muğla,İstanbul"` ile il eklenir.
Harita verisi `app/geo/` içindedir (`scripts/build_map.py` üretir); uygulama harita için internete çıkmaz.

`.env` içinde `DATA_PROVIDER=live` yapıp API anahtarlarını girin. Canlı modda anahtarı olmayan bileşen için
**sahte veri kullanılmaz**: fiyat kaynağı yoksa iş açık hatayla durur, uçuş/etkinlik yoksa nötr değer (50) ve
boş liste kullanılır, kur için anahtarsız ECB referans kurları kullanılır. Canlıya geçmeden önce
`docs/ACIK_KONULAR.md` ve yönetim panelindeki **Yasal kontrol listesi** tamamlanmalıdır.

Yazı tipleri (Bricolage Grotesque, Instrument Sans) SIL Open Font License ile `app/static/fonts` altında,
Chart.js MIT lisansıyla `app/static/vendor` altında yerel olarak sunulur.
