// Uygulamayı açık öykünücüde baştan sona dener: node test/android.mjs [apk]
// Demo sunucu bu bilgisayarda 8020'de çalışmalı. SUNUCU=<docker kabı> verilirse sunucu arızası, biten oturum ve hesap silme de denenir.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";

const APP = "com.otelradar.app";
const APK = process.argv[2] || "android/app/build/outputs/apk/release/app-release.apk";
const ADB = `${process.env.ANDROID_HOME}/platform-tools/adb`;
const OUT = "test/cikti";
const [, email, password] = /^HOTEL_EMAIL, HOTEL_PASSWORD = "([^"]+)", "([^"]+)"/m.exec(readFileSync("../tests/conftest.py", "utf8"));
const demo = (name) => ({ EMAIL: email, PASSWORD: password })[name];
mkdirSync(OUT, { recursive: true });

const adb = (...a) => execFileSync(ADB, a, { maxBuffer: 1 << 27, stdio: ["ignore", "pipe", "pipe"] });
const sh = (cmd) => adb("shell", cmd).toString();
const docker = (...a) => execFileSync("docker", a, { stdio: ["ignore", "pipe", "pipe"], env: { ...process.env, MSYS_NO_PATHCONV: "1" } }).toString();
const wait = (ms) => new Promise((ok) => setTimeout(ok, ms));
const shot = (name) => writeFileSync(`${OUT}/android-${name}.png`, adb("exec-out", "screencap", "-p"));
const top = () => /topResumedActivity=.*? ([\w.]+\/[\w.$]+)/.exec(sh("dumpsys activity activities"))?.[1] || "";
const launch = () => sh(`am start -W -n ${APP}/.MainActivity`);
const back = () => sh("input keyevent 4");

// Yavaş öykünücünün kendi "System UI yanıt vermiyor" penceresi ekranı örter; uygulamanınki sonda kütükten yakalanır
function calm() {
  const all = nodes(), stuck = all.find((n) => /^(Wait|Bekle)$/.test(n.text));
  if (!stuck || !all.some((n) => /System UI/.test(n.text))) return false;
  sh(`input tap ${stuck.x} ${stuck.y}`);
  return true;
}

async function until(what, fn, ms = 45000) {
  for (let end = Date.now() + ms; ; await wait(300)) {
    let v; try { v = await fn(); } catch { v = null; }
    if (v) return v;
    try { if (calm()) end += 15000; } catch { /* ekran okunamadı */ }
    if (Date.now() > end) { shot("HATA"); throw new Error(`Beklenen olmadı: ${what}\nEkranda: ${words().slice(0, 900)}`); }
  }
}

const plain = (s) => s.replace(/&#(\d+);/g, (_, c) => String.fromCodePoint(+c)).replace(/&quot;/g, '"').replace(/&apos;/g, "'").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&").replace(/\u2060/g, "");
function nodes() {
  sh("uiautomator dump /sdcard/o.xml");
  return (sh("cat /sdcard/o.xml").match(/<node [^>]*>/g) || []).map((n) => {
    const at = (k) => plain(new RegExp(`${k}="([^"]*)"`).exec(n)?.[1] ?? "");
    const b = at("bounds").match(/\d+/g).map(Number);
    return { text: at("text"), desc: at("content-desc"), id: at("resource-id"), cls: at("class"), checked: at("checked") === "true", on: at("enabled") === "true", x: (b[0] + b[2]) >> 1, y: (b[1] + b[3]) >> 1, w: b[2] - b[0], h: b[3] - b[1] };
  });
}
const words = () => { try { return nodes().map((n) => n.text || n.desc).filter(Boolean).join(" | "); } catch { return "(okunamadı)"; } };
const hit = (n, q) => typeof q === "string" ? n.id === q : q.test(n.text) || q.test(n.desc);
const find = (q) => nodes().find((n) => n.w > 0 && n.h > 0 && hit(n, q)); // metin: düzenli ifade, düz yazı: testID
const see = (q, ms) => until(String(q), () => find(q), ms);
const [W, H] = sh("wm size").match(/(\d+)x(\d+)/).slice(1).map(Number);
const DP = Number(/(\d+)\s*$/.exec(sh("wm density"))[1]) / 160;
const swipe = (from, to) => sh(`input swipe ${W >> 1} ${Math.round(H * from)} ${W >> 1} ${Math.round(H * to)} 350`);
async function reach(q, max = 12) { // görünene dek aşağı kaydırır
  await wait(300);
  for (let i = 0; i < max; i++) {
    const n = find(q);
    if (n && n.y < H * 0.84 && n.y > H * 0.12) return n;
    swipe(0.7, 0.4); await wait(500);
  }
  shot("HATA"); throw new Error(`Kaydırınca bulunamadı: ${q}\nEkranda: ${words().slice(0, 900)}`);
}
async function tap(q, how = see) { const n = await how(q); sh(`input tap ${n.x} ${n.y}`); await wait(500); return n; }
async function fill(q, value, how = see) {
  await tap(q, how); sh("input keyevent KEYCODE_MOVE_END"); sh(`input keyevent ${"67 ".repeat(40)}`);
  if (value) sh(`input text '${value}'`);
  await wait(200);
}
const hideKeyboard = async () => { if (/mInputShown=true/.test(sh("dumpsys input_method"))) { back(); await wait(500); } };
const done = []; const ok = (t) => { done.push(t); console.log("✓", t); };

assert(/\tdevice/.test(adb("devices").toString()), "açık öykünücü yok");
const online = (on) => sh(`cmd connectivity airplane-mode ${on ? "disable" : "enable"}`);
async function signIn(email, password) {
  await fill("eposta", email); await fill("parola", password); await hideKeyboard(); await tap("giris-yap");
}

try {
  if (sh(`pm list packages ${APP}`).trim()) adb("uninstall", APP);
  adb("install", APK);
  online(false); await wait(3000); online(true); sh("cmd uimode night no; settings put system accelerometer_rotation 0; settings put system user_rotation 0; settings put system font_scale 1.0; settings put global heads_up_notifications_enabled 0; settings put secure show_ime_with_hard_keyboard 1; settings put global hide_error_dialogs 1; settings put global window_animation_scale 0; settings put global transition_animation_scale 0"); // öykünücünün kendi uyarıları ekranı örtmesin; uygulamanınkiler sonda kütükten okunur
  const stuck = find(/^(Wait|Bekle)$/); if (stuck) { sh(`input tap ${stuck.x} ${stuck.y}`); await wait(1500); } // yeni açılan öykünücünün kendi "yanıt vermiyor" penceresi
  await until("telefon demo sunucuya ulaşır", () => sh("nc -w 3 10.0.2.2 8020 </dev/null; echo $?").trim() === "0", 90000);
  // Deneme verisinde ortalama doluluk yazılı olabilir: Bugün ekranındaki soru için silinir
  if (process.env.SUNUCU) docker("exec", process.env.SUNUCU, "python", "-c", "from app.db import SessionLocal as S\nfrom app.models import AppSetting\nfrom sqlalchemy import delete\ndb=S(); db.execute(delete(AppSetting).where(AppSetting.key.like('average_rooms:%'))); db.commit()");
  sh("logcat -c"); launch();

  await see("eposta", 60000); await wait(600); shot("01-giris");
  const first = nodes();
  assert(!first.some((n) => /WebView/.test(n.cls)), "ekranda web görünümü var");
  assert(!/ücretsiz dene|kayıt ol|paketler|€|₺/i.test(words()), "girişte satış metni var");
  await tap("giris-yap"); await see(/E-posta adresinizi ve parolanızı yazın/);
  ok("Uygulamanın kendi giriş ekranı açılır; web görünümü, kayıt ve fiyat yok");

  await tap(/^Gizlilik ve kullanım koşulları$/); await see(/^Gizlilik Politikası$/); await wait(900); shot("02-yasal"); back(); await see("eposta");
  ok("Yasal metinler girişten önce okunur");

  await signIn(demo("EMAIL"), "yanlis-parola"); await see(/hatalı/); shot("03-yanlis-parola");
  ok("Yanlış parolada nedeni yazar");
  await signIn(demo("EMAIL"), demo("PASSWORD")); await see("cephe"); await wait(1200); shot("04-bugun");
  ok("Doğru parolayla Bugün ekranı açılır");

  const price = (await see("fiyat")).desc, head = (await see("baslik")).text;
  await tap("pencere-2"); await until("seçilen gece değişir", () => find("baslik").text !== head || find("fiyat").desc !== price); shot("05-baska-gece");
  ok("Pencereye dokununca o gecenin fiyatı gelir");

  for (const [tab, id, name] of [["Öneriler", "oneriler", "06-oneriler"], ["Pazar", "pazar", "07-pazar"], ["Sonuçlar", "sonuclar", "08-sonuclar"], ["Ayarlar", "ayarlar", "09-ayarlar"], ["Bugün", "bugun", "10-bugun"]]) {
    await tap(new RegExp(`^${tab}$`)); await see(id); await until("yüklendi", () => !find(/^Yükleniyor$/)); await wait(700); shot(name);
    assert(!nodes().some((n) => /WebView/.test(n.cls)), `${tab}: web görünümü var`);
  }
  ok("Beş sekme telefonun kendi bileşenleriyle açılır");

  await tap("gerekce", reach); await see("oneri"); await see(/Gözlenen pazar aralığı|Rakiplerinizin/); await wait(900); shot("11-gerekce"); swipe(0.8, 0.2); await wait(700); shot("12-gerekce-alt");
  back(); await see("bugun");
  ok("Önerinin gerekçesi açılır, geri tuşu döndürür");

  await tap(/^Öneriler$/); await tap(/^Takvim$/); await wait(900); shot("13-oneri-takvimi"); await tap(/^Liste$/); await tap(/^14 gün$/); await see(/14 gün/);
  ok("Öneriler takvim olarak da görünür, dönem değişir");

  await tap(/^Pazar$/); await tap("rakiplere-git", reach); await see("rakipler"); await see("harita"); await see(/OpenStreetMap katkıcıları/); await wait(800); shot("14-rakipler"); // "harita": zemin gerçekten yüklendi
  swipe(0.8, 0.3); await wait(700); shot("15-rakip-listesi");
  const out = await reach(/çıkar$/); sh(`input tap ${out.x} ${out.y}`); await see(/Rakip çıkarılsın mı/); shot("16-onay"); await tap("android:id/button2");
  back(); await see("pazar"); await tap(/^Talep takvimi/, reach); await see("talep"); await wait(900); shot("17-talep"); back();
  ok("Harita, rakip listesi ve talep takvimi çalışır; silmeden önce sorulur");

  await tap(/^Ayarlar$/); await tap("fiyat-kurallari"); await fill("min_price_eur", "900"); await fill("max_price_eur", "100"); await hideKeyboard(); shot("18-kurallar");
  await tap("kaydet", reach);
  await see("min_price_eur-hata"); await wait(5500); // alttaki sonuç yazısı kaybolur; ekran hatalı alana kendisi kaymış olmalı
  const wrong = find("min_price_eur"), why = find("min_price_eur-hata"); shot("19-alan-hatasi");
  assert(wrong && why && find(/Minimum fiyat, maksimum fiyattan küçük olmalı/), "hatalı alan ekranda değil"); const gap = (why.y - why.h / 2) - (wrong.y + wrong.h / 2); assert(gap >= 0 && gap < 16 * DP, `hata alanın hemen altında yazmalı: ${gap} px`);
  await fill("min_price_eur", ""); await fill("max_price_eur", ""); await hideKeyboard(); await tap("kaydet", reach); await see(/Ayarlar kaydedildi/); back(); await see("ayarlar");
  ok("Fiyat kuralları kaydedilir; yanlış değerde hata alanın altında yazar");

  if (process.env.SUNUCU) {
  await tap(/^Bugün$/); await see("bugun"); // etiket de aynı adı taşır: yazı kutusuna dokunulur
  const box = async () => { await reach(/^Ortalama dolu oda/); return until("ortalama doluluk kutusu", () => nodes().find((n) => /EditText/.test(n.cls) && /Ortalama dolu oda/.test(n.desc))); };
  await fill(/^Ortalama dolu oda/, "3", box); await hideKeyboard(); shot("45-doluluk-sor"); await tap(/^Kaydet$/, reach);
  await until("soru kalkar", () => !find(/^Ortalama dolu oda/)); await wait(700); shot("46-doluluk-kaydedildi");
  ok("Ortalama doluluk Bugün ekranında sorulur; yazınca soru kalkar");
  }

  await tap(/^Ayarlar$/); await see("ayarlar");
  await tap(/^Doluluk takvimleri$/); await see("takvimler"); await tap("tip-ekle", reach); await see("tip-adresi-hata"); assert(find("tip-oda-hata") || (await reach("tip-oda-hata"))); shot("48-oda-tipi-hata");
  await fill("tip-oda", "4", reach); await hideKeyboard(); await fill("tip-adresi", "https://ornek.invalid/tip.ics", reach); await hideKeyboard(); // uyarı 4 saniye görünür: yavaş öykünücü kaçırırsa yeniden basılır
  await until("okunamayan bağlantı uyarısı", async () => { await tap("tip-ekle", reach); return see(/ulaşılamadı|okunamadı/, 6000).catch(() => null); }, 90000); await wait(500); shot("49-oda-tipi-okunamadi");
  back(); await see("ayarlar");
  ok("Oda tipi takvimi formu eksik alanı ve okunamayan bağlantıyı söyler");

  await tap(/^Sonuçlar$/); await tap("raporlara-git", reach); await see("raporlar"); shot("20-raporlar"); await tap(/dosyayı al/);
  await until("paylaşım penceresi", () => /chooser|resolver/i.test(top()), 40000); await wait(1000); shot("21-paylas"); back(); await until("uygulamaya dönüş", () => top().startsWith(APP)); back();
  ok("Rapor dosyası telefonun paylaşım penceresinde açılır");

  await tap(/^Ayarlar$/); await tap("hatirlatma"); await tap("hatirlatma-ac");
  await tap(/^(Don.t allow|İzin verme)$/i); await see(/bildirim izni kapalı/); shot("22-izin-yok"); assert(!find("hatirlatma-ac").checked, "izin yokken açık görünüyor");
  sh(`pm grant ${APP} android.permission.POST_NOTIFICATIONS`); launch(); await see("hatirlatma-ac"); await tap("hatirlatma-ac"); await until("hatırlatma açılır", () => find("hatirlatma-ac").checked);
  await tap(/^Saat: /); await see(/Hatırlatma saati/); shot("23-saat"); await tap(/^00:30$/); await until("saat 00:30", () => find(/^Saat: 00:30/) && find("hatirlatma-ac").checked); shot("24-hatirlatma");
  assert(new RegExp(APP).test(sh("dumpsys alarm")), "telefonda alarm yok");
  assert(!/SCHEDULE_EXACT_ALARM|USE_EXACT_ALARM/.test(sh(`dumpsys package ${APP}`)), "kesin alarm izni istenmemeli");
  back(); ok("Günlük hatırlatma: izin yoksa söyler, izinle kurulur, kesin alarm izni istemez");

  await tap(/^Bugün$/); await see("bugun"); back(); await until("arka plan", () => !top().startsWith(APP)); launch(); await see("bugun");
  sh(`am force-stop ${APP}`); launch(); await see("cephe", 60000);
  await tap(/^Ayarlar$/); await tap("hatirlatma"); await until("hatırlatma açık", () => find("hatirlatma-ac").checked); back();
  ok("Uygulama kapatılıp açılınca oturum ve hatırlatma sürer");

  online(false); await wait(2500); await tap(/^Pazar$/); await see("pazar"); swipe(0.3, 0.8); await see(/Gösterilen veri/, 8000).catch(() => { swipe(0.3, 0.8); return see(/Gösterilen veri/); }); // yavaş öykünücüde ilk çekme kaçabiliyor /* taze veri kendiliğinden yenilenmez: aşağı çekilir */ await wait(500); shot("25-cevrimdisi");
  await tap(/^Talep takvimi/, reach); await wait(1500); back();
  await tap(/^Sonuçlar$/); await tap(/^Geçmiş test/, reach); await see(/Veri alınamadı/); shot("26-veri-yok");
  online(true); await wait(6000); await tap(/^Yeniden dene$/); await see(/gün önceden/, 60000); shot("27-geri-geldi"); back();
  ok("İnternet yokken son veriler tarihiyle görünür; gelince yeniden yüklenir");

  if (process.env.SUNUCU) {
    docker("stop", process.env.SUNUCU);
    const broken = createServer((_, r) => { r.writeHead(503).end("<html>503</html>"); }).listen(8020, "127.0.0.1");
    try { await tap(/^Bugün$/); await see("bugun"); swipe(0.3, 0.8); await see(/Gösterilen veri/); shot("28-sunucu-ariza"); assert(!/503|html/i.test(words())); }
    finally { broken.closeAllConnections(); broken.close(); docker("start", process.env.SUNUCU); }
    await until("sunucu", async () => (await fetch("http://127.0.0.1:8020/health")).ok, 120000);
    swipe(0.3, 0.8); await until("uyarı kalkar", () => !find(/Gösterilen veri/), 60000);
    ok("Sunucu arızasında oturum kapanmaz, eski veri tarihiyle görünür");
  }

  sh("cmd uimode night yes"); await wait(1500); shot("29-koyu-bugun"); await tap(/^Öneriler$/); await wait(900); shot("30-koyu-oneriler"); await tap(/^Pazar$/); await wait(900); shot("31-koyu-pazar"); await tap(/^Ayarlar$/); await wait(700); shot("32-koyu-ayarlar"); await tap(/^Bugün$/);
  sh("cmd uimode night no; settings put system font_scale 1.3"); await wait(2500); shot("33-buyuk-yazi"); await tap(/^Öneriler$/); await wait(900); shot("34-buyuk-yazi-oneriler");
  sh("settings put system font_scale 2.0"); await wait(2500); shot("42-en-buyuk-oneriler"); await tap(/^Pazar$/); await wait(900); shot("43-en-buyuk-pazar"); await tap("rakiplere-git", reach); await see("rakipler"); swipe(0.8, 0.2); await wait(700); shot("44-en-buyuk-rakipler"); back(); await see("pazar"); sh("settings put system font_scale 1.0"); await wait(1500);
  await tap(/^Bugün$/); sh("settings put system user_rotation 1"); await wait(2500); shot("35-yatay"); sh("settings put system user_rotation 0"); await wait(2000); await see("bugun");
  ok("Koyu tema, büyük yazı ve yatay ekran açılır");

  if (process.env.SUNUCU) {
    const py = (code) => docker("exec", process.env.SUNUCU, "python", "-c", `from app.db import SessionLocal as S\nfrom app.models import *\nfrom sqlalchemy import select, delete\ndb=S()\n${code}\ndb.commit()`);
    py("db.execute(delete(AppSession))"); swipe(0.3, 0.8); await see(/Oturumunuz sona erdi/); shot("36-oturum-bitti");
    ok("Sunucuda biten oturum giriş ekranına döndürür ve nedenini yazar");
    const other = `silinecek${Date.now()}@ornek.test`;
    py(`from app.security import hash_password\nu=db.scalar(select(User).where(User.email=='${demo("EMAIL")}'))\ndb.add(User(email='${other}', full_name='Silinecek Hesap', role=u.role, hotel_id=u.hotel_id, password_hash=hash_password('Silinecek1'), is_active=True))`);
    await signIn(other, "Silinecek1"); await see("cephe"); await tap(/^Ayarlar$/); await tap("hesabim", reach); await see("hesap"); shot("37-hesap"); await tap("hesabi-sil", reach); await fill("silme-parolasi", "Silinecek1"); await hideKeyboard(); shot("38-hesap-sil");
    await tap("silmeyi-onayla"); await see(/Hesap silinsin mi/); await tap("android:id/button1"); await see(/Hesabınız silindi/); shot("39-silindi");
    await signIn(other, "Silinecek1"); await see(/hatalı/);
    ok("Hesap uygulamadan silinir ve bir daha girilemez");
    await signIn(demo("EMAIL"), demo("PASSWORD")); await see("cephe");
  }

  await tap(/^Ayarlar$/); await tap("cikis", reach); await see(/Çıkış yapılsın mı/); await tap("android:id/button1"); await see("eposta");
  assert(!sh("dumpsys alarm").split("\n").some((l) => /Alarm\{/.test(l) && l.includes(APP)), "çıkıştan sonra alarm kaldı");
  sh(`am force-stop ${APP}`); launch(); await see("eposta", 60000); assert(!find("cephe"));
  ok("Çıkışta oturum ve hatırlatma silinir; yeniden açılınca giriş istenir");

  sh("wm size 720x1280; wm density 320"); await wait(3000); sh(`am force-stop ${APP}`); launch(); await see("eposta", 60000); shot("40-kucuk-telefon"); // 360 × 640
  await tap("eposta"); await until("klavye", () => /mInputShown=true/.test(sh("dumpsys input_method"))); await wait(2500); sh("input tap 662 1130"); await wait(2500); shot("41-klavye"); /* klavyenin “ileri” tuşu (720 × 1280); donanım Enter tuşu klavyeyi kapatır */
  assert(/mInputShown=true/.test(sh("dumpsys input_method")), "sonraki alana geçince klavye kapandı");
  const keys = sh("dumpsys window InputMethod"), field = find("parola"), body = find("giris");
  const keyboard = Number((/mGivenContentInsets=\[\d+,(\d+)\]/.exec(keys) || [])[1]) + Number((/mFrame=\[-?\d+,(-?\d+)\]|frame=\[-?\d+,(-?\d+)\]/.exec(keys) || []).slice(1).find(Boolean) ?? 0);
  assert(keyboard > 300 && keyboard < 1200, `klavyenin yeri okunamadı: ${keyboard}`);
  assert(field.h >= 96, `yazılan alanın tamamı görünmüyor: ${field.h} px`); // 48 dp
  assert(field.y + field.h / 2 <= keyboard && body.y + body.h / 2 <= keyboard + 2, `yazılan alan klavyenin altında: alan ${field.y + field.h / 2}, klavye ${keyboard}`);
  ok("Küçük telefonda klavye yazılan alanı örtmez");

  const log = sh(`logcat -d -s AndroidRuntime:E ReactNativeJS:W ReactNativeJS:E ActivityManager:E`).split("\n").filter((l) => / ActivityManager: /.test(l) ? l.includes(`ANR in ${APP}`) : /FATAL|Error|Warn/i.test(l));
  assert.equal(log.length, 0, "Uygulama günlüğünde hata: " + log.slice(0, 5).join("\n"));
  console.log(`\n${done.length} adımın hepsi geçti`);
} catch (e) { console.error("✗", e.message); try { shot("HATA"); } catch { /* öykünücü kapandı */ } process.exitCode = 1; }
finally { try { online(true); sh("settings delete global hide_error_dialogs; settings put global window_animation_scale 1; settings put global transition_animation_scale 1; wm size reset; wm density reset; cmd uimode night no; settings put system user_rotation 0; settings put system font_scale 1.0"); } catch { /* öykünücü kapandı */ } }
