# OtelRadar telefon uygulaması

iOS ve Android uygulaması aynı kaynaktan çıkar ([Capacitor 8](https://capacitorjs.com)). Uygulama sitenin ekranlarını açar; ayrı bir arayüz ya da ayrı bir API yoktur, sitede yapılan değişiklik uygulamada da hemen görünür.

## Uygulamada farklı olanlar

| Konu | Nasıl |
|---|---|
| Tanıma | Tarayıcı adına `OtelRadarApp/1.0` eklenir; site `in_app` ile bilir (`app/web.py`). |
| Oturum | Son açılıştan sonra 30 gün sürer (sitede 12 saat). Parola değişince bütün cihazlarda kapanır. |
| Kayıt ve paketler | Gösterilmez. Mağazalar, uygulama dışı satın almaya yönlendiren uygulamayı kabul etmez. Otel hesabını sitede açar. |
| CSV | Dosya hazırlanır, telefonun paylaşım penceresi açılır (`app/static/js/native.js`). |
| Günlük hatırlatma | Hesabım ekranından kurulur. Telefonun kendi zamanlayıcısıdır, sunucuya bir şey gönderilmez. |
| Bağlantı yok | `ekran/offline.html`; bağlantı gelince kendiliğinden panele döner. |
| Geri | Android'de geri tuşu, iPhone'da kenardan kaydırma. |

## Derleme

Sitenin adresi derleme sırasında verilir. Node 22 ve Android için JDK 21 gerekir.

```sh
npm ci
OTELRADAR_URL=http://10.0.2.2:8020 npm run sync -- android   # öykünücü, bilgisayardaki demo
cd android && ./gradlew assembleDebug
```

iOS yalnız Mac'te derlenir; GitHub Actions bunu her PR'da yapar (`.github/workflows/mobil.yml`).

## Test

- **Android:** açık bir öykünücü ve 8020'de çalışan demo ile `node test/android.mjs`. Ekran görüntüleri `test/cikti/` klasörüne yazılır.
- **iOS:** GitHub Actions, iPhone 17 benzeticisinde `test/ios/OtelRadarTest.swift` dosyasını çalıştırır; görüntüler işin eklerindedir.

## Mağazaya çıkmadan önce

1. Site https ile yayında olmalı: `OTELRADAR_URL=https://… npm run sync`.
2. Uygulama kimliği `com.otelradar.app`. İlk yüklemeden sonra değiştirilemez.
3. Google Play: geliştirici hesabı (tek seferlik 25 $), imza anahtarı ve `./gradlew bundleRelease`.
4. App Store: Apple Developer hesabı (yılda 99 $), imza ve App Store Connect kaydı.
5. İnceleme ekibi için deneme hesabı ve gizlilik sayfası (`/yasal/gizlilik`).
6. Sunucudan anlık bildirim için Firebase ve Apple anahtarı gerekir; şimdilik günlük hatırlatma var.
