# OtelRadar telefon uygulaması

iOS ve Android için React Native (Expo 58, TypeScript). Ekranlar yereldir, veriler sunucunun `/api/app/v1` servisinden gelir. `android/` ve `ios/` klasörleri `app.config.js`'ten üretilir, elle düzenlenmez ve depoya girmez.

| Klasör | İçerik |
|---|---|
| `src/app` | Ekranlar; dosya adı adrestir |
| `src/ui` | Ortak bileşenler |
| `src/lib` | Sunucu bağlantısı, oturum, önbellek, hatırlatma, renkler |
| `test` | Birim testleri, Android ve iPhone denemeleri, demo sunucu |

## Derleme

Gerekenler: Node 22, JDK 17, Android SDK 36; iPhone için macOS ve Xcode 26.4.

```bash
cd mobile
npm ci
npm run typecheck
npm test
export OTELRADAR_SUNUCU=https://alan-adiniz      # öykünücüde deneme: http://10.0.2.2:8020
npx expo prebuild --platform android --no-install
cd android && ./gradlew assembleRelease          # deneme paketi
```

Böyle derlenen paket deneme anahtarıyla imzalanır, Google Play kabul etmez (GitHub'ın ürettiği `android-paket` de böyledir). Mağaza paketi kendi yükleme anahtarınızla, aynı klasörde:

```bash
./gradlew bundleRelease \
  -Pandroid.injected.signing.store.file=<anahtar dosyasının tam yolu> -Pandroid.injected.signing.store.password=<parola> \
  -Pandroid.injected.signing.key.alias=<ad> -Pandroid.injected.signing.key.password=<parola>
```

iPhone (macOS'ta, aynı terminalde; Xcode adresi derlerken de okur):

```bash
export OTELRADAR_SUNUCU=https://alan-adiniz
npx expo prebuild --platform ios --no-install && (cd ios && pod install)
xcodebuild -workspace ios/OtelRadar.xcworkspace -scheme OtelRadar -configuration Release -sdk iphoneos -archivePath build/OtelRadar.xcarchive archive DEVELOPMENT_TEAM=<takım kimliği> -allowProvisioningUpdates
open build/OtelRadar.xcarchive                   # Organizer: Distribute App
```

`http://` ile başlayan adres yalnız deneme içindir; `https://` verilince şifresiz bağlantı izni pakete girmez.

## Baştan sona deneme

- **Android:** 8020'de demo sunucu ve açık bir öykünücüyle `node test/android.mjs`. `SUNUCU=<docker kabı>` verilirse sunucu arızası, biten oturum ve hesap silme de denenir. Ekran görüntüleri `test/cikti/`.
- **iPhone:** `.github/workflows/mobil.yml` her PR'da benzeticide çalışır; görüntüler `ios-sonuc` ekindedir.

## Mağazaya çıkmadan önce

1. Sunucu https ile yayında olmalı, `OTELRADAR_SUNUCU` onu göstermeli.
2. Destek adresi (`SUPPORT_EMAIL`) ile barındırma ve e-posta sağlayıcılarının adı yazılmalı, yasal metinler onaylanmalı (`app/services/legal.py`, `DRAFT = False`) ve gizlilik metninin site adresi mağaza sayfasına yazılmalı.
3. Apple Developer ve Google Play hesapları, imza anahtarları (depoya konmaz; Android için yukarıdaki imzalı komut).
4. İnceleme için, verisi dolu bir otelin deneme hesabı ve şu not: "OtelRadar is a business service (guideline 3.1.3(c)) that we sell directly to hotels only, not to consumers. The app is for existing customers: it has no prices, purchases, sign-up or links to a purchase page."
5. Google Play veri güvenliği formu ve Apple gizlilik etiketi: ad, e-posta, kullanıcı kimliği, uygulama içi işlemler ve otelin girdiği bilgiler; yalnız uygulamanın çalışması için, izleme yok; hesap uygulamadan silinir.
6. Her yeni sürümde `app.config.js` içinde `version`, `buildNumber` ve `versionCode` artırılmalı.
