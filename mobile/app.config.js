// Sunucu adresi derlemede verilir: OTELRADAR_SUNUCU=https://… npx expo prebuild
const sunucu = (process.env.OTELRADAR_SUNUCU || "http://10.0.2.2:8020").replace(/\/$/, "");
const deneme = sunucu.startsWith("http://"); // şifresiz bağlantı yalnız bu bilgisayardaki deneme sunucusu için açılır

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
        ...(deneme ? { NSAppTransportSecurity: { NSAllowsLocalNetworking: true } } : {}),
      },
      privacyManifests: {
        NSPrivacyTracking: false,
        NSPrivacyTrackingDomains: [],
        NSPrivacyCollectedDataTypes: ["Name", "EmailAddress"].map((tur) => ({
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
      predictiveBackGestureEnabled: true,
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
    ],
    experiments: { typedRoutes: false, reactCompiler: false },
  },
};
