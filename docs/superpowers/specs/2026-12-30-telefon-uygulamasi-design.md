# Telefon uygulaması (iOS ve Android): tasarım

30 Aralık 2026. Siteyi açan kabuğun (`mobile/`, Capacitor) yerini alır.

## Niyet

Otelci telefonunda gerçek bir uygulama kullansın: ekranları telefonun kendi bileşenleri çizer, site hiç açılmaz, veri sunucudan
JSON olarak gelir. Uygulama App Store ve Google Play kurallarına göre yazılır; onay kararı mağazalarındır.

**Hedef değil:** kayıt, satın alma, fiyat ya da ödemeye yönlendirme, yönetici ekranları, sunucudan gönderilen (push) bildirim.
**Olmaması gereken:** uygulama içinde site sayfası (WebView) ya da siteye giden düğme.

## Yaklaşımlar

| Yol | Neden / neden değil |
|---|---|
| **React Native + Expo (seçildi)** | Tek kod; sekme çubuğu, başlık, geri hareketi, liste, anahtar, uyarı pencereleri iki telefonun kendi bileşenidir. Windows'ta Android, GitHub Actions'ta iPhone sürümü derlenir |
| Kotlin + Swift, iki ayrı uygulama | Her ekran iki kez yazılır ve bakımı ikiye katlanır; iPhone tarafı bu bilgisayarda hiç çalıştırılamaz |
| Flutter | Bileşenleri kendisi çizer, telefonunkileri kullanmaz |

`android/` ve `ios/` klasörleri `app.config.js` dosyasından üretilir (`npx expo prebuild`) ve depoya girmez.

## Veri servisi

`/api/app/v1`, `app/routers/app_api.py`. Site ile aynı servisleri kullanır (`app/services/panel.py`); aynı gecede iki yerde aynı cümle ve
aynı fiyat görünür. Ayrıntı bölümleri `app/app_view.py` içinde küçük bloklara çevrilir (metin, rakam, satır, grafik); uygulama
blokları kendi bileşenleriyle çizer. Kod değil veri gider.

- **Oturum:** girişte rastgele anahtar verilir; veritabanında yalnız özeti durur (`app_sessions`). 30 gün kullanılmazsa, parola değişince
  ya da çıkışta geçersizleşir. Telefonda Keychain / Android Keystore içinde saklanır. Yönetici hesabı uygulamaya giremez.
- **Hatalar:** `{"detail": "…"}`, alan hatalarında `{"errors": {alan: metin}}` (422). 401 gelince uygulama giriş ekranına döner.

## Ekranlar

| Sekme | İçerik |
|---|---|
| Bugün | Cephe (her pencere bir gece), seçili gecenin fiyatı ve nedeni, önce bakılacak geceler, doluluk, 60 gün |
| Öneriler | Liste ve takvim, oda ve dönem seçimi, yalnız değişecekler, yeniden hesaplama |
| Pazar | Rakip fiyatları (gece gece), Rakiplerim (harita ve liste), Talep takvimi |
| Sonuçlar | Etki, Geçmiş test, Raporlar (CSV, telefonun paylaşım penceresiyle) |
| Ayarlar | Fiyat kuralları, takvimler, oda tipleri, hatırlatma, görünüm, abonelik, hesap, yasal metinler, çıkış |

Sekmelerin üstüne açılanlar: öneri ayrıntısı, bildirimler, rakip ekleme, kurulum adımları.

Çevrimdışı: son başarılı yanıtlar telefonda tutulur ve saatiyle gösterilir; çıkışta silinir. Günlük hatırlatma telefonda kurulur.

## Görünüm

`DESIGN.md` renkleri ve iki yazı tipi. Yapı telefona ait: sekme çubuğu, başlık, geri hareketi, sistem uyarıları. Büyük rakam ve başlıkta
Bricolage Grotesque, metinde Instrument Sans. Yazı boyutu telefonun ayarına uyar; açık ve koyu tema telefonu izler ya da elle seçilir.

## Mağaza kuralları

| Kural | Karşılığı |
|---|---|
| App Store 4.2, sitenin kopyası olmama | Yerel ekranlar, çevrimdışı veri, hatırlatma, dosya paylaşımı |
| App Store 3.1.1 ve 3.1.3, Google Play ödemeler | Fiyat, paket listesi, satın alma ya da siteye yönlendirme yok |
| App Store 2.1 | İnceleme için demo hesap ve açık sunucu (yayın öncesi kullanıcı sağlar) |
| App Store 5.1.1, Google Play veri güvenliği | Gizlilik metni uygulamada; yalnız ad, e-posta ve oturum; izleme yok; `PrivacyInfo.xcprivacy` |
| Hesap silme | Uygulamada hesap açılmadığı için zorunlu değil; yine de Hesabım ekranından silinebilir |
| İzinler | Yalnız bildirim, otelci hatırlatmayı açınca sorulur |
| Google Play hedef sürüm | API 36 |
| App Store araçları | Xcode 26, iOS 26 SDK |

## Sınama

Sunucu: pytest. Uygulama mantığı: `node --test`. Baştan sona: Android öykünücüde adb ile, iPhone benzeticisinde XCUITest ile; ikisi de demo
sunucusuna karşı.
