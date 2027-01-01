const { withAppBuildGradle } = require("expo/config-plugins");

// Bu dosya hem prebuild sırasında hem de Gradle ve Xcode derlerken okunur: adres ikisinde de verilmeli.
// Unutulursa derleme durur; deneme adresli paket mağazaya gitmesin.
if (!process.env.OTELRADAR_SUNUCU) throw new Error("OTELRADAR_SUNUCU verilmedi. Mağaza: https://alan-adiniz, öykünücüde deneme: http://10.0.2.2:8020");
const sunucu = process.env.OTELRADAR_SUNUCU.replace(/\/$/, "");
const deneme = sunucu.startsWith("http://"); // şifresiz bağlantı yalnız bu bilgisayardaki deneme sunucusu için açılır

// Windows 260 karakterden uzun dosya yolunu açamaz: C++ ara dosyalarının adı kısaltılır
const kisaYollar = (config) => withAppBuildGradle(config, (c) => {
  const satir = '        externalNativeBuild { cmake { arguments "-DCMAKE_OBJECT_PATH_MAX=240" } }';
  if (process.platform === "win32" && !c.modResults.contents.includes(satir)) c.modResults.contents = c.modResults.contents.replace(/defaultConfig \{\r?\n/, (m) => `${m}${satir}\n`);
  return c;
});

module.exports = {
  expo: {
    name: "OtelRadar",
    slug: "otelradar",
    scheme: "otelradar",
    version: "1.0.0",
    orientation: "default",
    userInterfaceStyle: "automatic",
    icon: "./assets/simge.png",
    extra: { sunucu },
    ios: {
      bundleIdentifier: "com.otelradar.app",
      buildNumber: "1",
      supportsTablet: true,
      config: { usesNonExemptEncryption: false },
      infoPlist: {
        CFBundleDevelopmentRegion: "tr",
        CFBundleLocalizations: ["tr"],
        UIViewControllerBasedStatusBarAppearance: true, // iOS 27: saat ve pil simgelerinin rengi ancak böyle değişir
        NSAppTransportSecurity: { NSAllowsArbitraryLoads: false, NSAllowsLocalNetworking: deneme },
      },
      privacyManifests: {
        NSPrivacyTracking: false,
        NSPrivacyTrackingDomains: [],
        NSPrivacyCollectedDataTypes: ["Name", "EmailAddress", "UserID", "ProductInteraction", "OtherDataTypes"].map((tur) => ({
          NSPrivacyCollectedDataType: `NSPrivacyCollectedDataType${tur}`,
          NSPrivacyCollectedDataTypeLinked: true,
          NSPrivacyCollectedDataTypeTracking: false,
          NSPrivacyCollectedDataTypePurposes: ["NSPrivacyCollectedDataTypePurposeAppFunctionality"],
        })),
      },
    },
    android: {
      package: "com.otelradar.app",
      versionCode: 1,
      allowBackup: false,
      predictiveBackGestureEnabled: false, // açıkken Android 13-15 geri tuşunu uygulamaya iletmez, uygulama kapanır
      adaptiveIcon: { backgroundColor: "#0a1848", foregroundImage: "./assets/simge-on.png", monochromeImage: "./assets/simge-tek.png" },
      blockedPermissions: ["android.permission.READ_EXTERNAL_STORAGE", "android.permission.WRITE_EXTERNAL_STORAGE", "android.permission.SYSTEM_ALERT_WINDOW",
        "android.permission.SCHEDULE_EXACT_ALARM", "com.google.android.c2dm.permission.RECEIVE"],
    },
    plugins: [
      "expo-router",
      ["expo-font", { fonts: ["BricolageGrotesque-Bold", "InstrumentSans-Regular", "InstrumentSans-SemiBold", "InstrumentSans-Bold"].map((f) => `./assets/yazi/${f}.ttf`) }],
      ["expo-splash-screen", { backgroundColor: "#0a1848", image: "./assets/acilis.png", imageWidth: 120 }],
      ["expo-notifications", { icon: "./assets/bildirim.png", color: "#ff6f4e", enableRemoteNotifications: false }],
      ["expo-secure-store", { configureAndroidBackup: false, faceIDPermission: false }],
      ["expo-build-properties", { android: { usesCleartextTraffic: deneme, enableMinifyInReleaseBuilds: true, enableShrinkResourcesInReleaseBuilds: true } }],
      kisaYollar,
    ],
    experiments: { typedRoutes: false, reactCompiler: false },
  },
};
