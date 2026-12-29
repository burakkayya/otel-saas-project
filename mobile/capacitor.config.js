// Uygulama, OtelRadar sitesini açar. Adres derleme sırasında OTELRADAR_URL ile verilir (bkz. README.md).
const url = (process.env.OTELRADAR_URL || "").replace(/\/+$/, "");
const local = /^http:\/\/(10\.0\.2\.2|localhost|127\.0\.0\.1)(:\d+)?$/.test(url);
if (!local && !/^https:\/\/[^/]+$/.test(url)) {
  throw new Error("OTELRADAR_URL gerekli: https://… (yalnız denemede http://10.0.2.2:8020 ya da http://localhost:8020)");
}

module.exports = {
  appId: "com.otelradar.app",
  appName: "OtelRadar",
  webDir: "www",
  appendUserAgent: "OtelRadarApp/1.0",
  backgroundColor: "#0a1848",
  server: { url, errorPath: "offline.html", androidScheme: local ? "http" : "https" },
  android: { path: "android" },
  ios: { path: "ios", contentInset: "never" },
  plugins: {
    App: { disableBackButtonHandler: true }, // geri tuşu MainActivity'de
    SystemBars: { style: "DARK", initialViewportFitValueHint: "cover" },
    SplashScreen: { launchShowDuration: 4000, launchAutoHide: true, backgroundColor: "#0a1848", showSpinner: false },
    LocalNotifications: { smallIcon: "ic_stat_radar", iconColor: "#FF6F4E" },
  },
};
