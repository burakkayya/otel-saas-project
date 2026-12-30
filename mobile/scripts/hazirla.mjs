// ekran/ içindeki sayfalara sitenin adresini yazıp www/ klasörünü kurar; cap sync'ten önce çalışır.
// Adres ayrı dosyada olamaz: Android çevrimdışı ekranı açıkken uygulamadaki öbür dosyaları vermiyor.
import { mkdirSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
const { url } = createRequire(import.meta.url)("../capacitor.config.js").server;
const dir = (name) => new URL(`../${name}/`, import.meta.url);
mkdirSync(dir("www"), { recursive: true });
for (const f of readdirSync(dir("ekran")))
  writeFileSync(new URL(f, dir("www")), readFileSync(new URL(f, dir("ekran")), "utf8").replaceAll("__ADRES__", url));
console.log("Adres:", url);
