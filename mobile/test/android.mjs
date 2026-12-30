// Uygulamayı açık öykünücüde baştan sona dener: node test/android.mjs [apk]
// SUNUCU=<docker kabı> verilirse sunucunun 503 verdiği durum da denenir.
// Demo sunucu bilgisayarda 8020'de çalışmalı; apk OTELRADAR_URL=http://10.0.2.2:8020 ile derlenmeli.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { createServer } from "node:http";
import { mkdirSync, writeFileSync } from "node:fs";

const APP = "com.otelradar.app";
const APK = process.argv[2] || "android/app/build/outputs/apk/debug/app-debug.apk";
const ADB = `${process.env.ANDROID_HOME}/platform-tools/adb`;
const OUT = "test/cikti";
mkdirSync(OUT, { recursive: true });
const adb = (...a) => execFileSync(ADB, a, { maxBuffer: 1 << 27 });
const sh = (cmd) => adb("shell", cmd).toString();
const wait = (ms) => new Promise((ok) => setTimeout(ok, ms));
async function until(what, fn, ms = 30000) {
  for (const end = Date.now() + ms; ; await wait(400)) {
    let v; try { v = await fn(); } catch { v = null; }
    if (v) return v;
    if (Date.now() > end) { shot("HATA"); throw new Error("Beklenen olmadı: " + what); }
  }
}
const shot = (name) => writeFileSync(`${OUT}/android-${name}.png`, adb("exec-out", "screencap", "-p"));
const top = () => /topResumedActivity=.*? ([\w.]+\/[\w.$]+)/.exec(sh("dumpsys activity activities"))?.[1] || "";
const launch = () => sh(`am start -W -n ${APP}/.MainActivity`);
function tapText(re) {
  sh("uiautomator dump /sdcard/o.xml"); const xml = sh("cat /sdcard/o.xml");
  for (const n of xml.match(/<node [^>]*>/g) || []) {
    const t = /text="([^"]*)"/.exec(n)[1], b = /bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"/.exec(n);
    if (re.test(t)) { sh(`input tap ${(+b[1] + +b[3]) >> 1} ${(+b[2] + +b[4]) >> 1}`); return true; }
  }
  return false;
}
// Uygulamanın web görünümüne telefonun hata ayıklama kanalından bağlanır (yalnız deneme derlemesinde açık)
let ws, seq = 0;
const replies = new Map();
function cdp(method, params = {}) {
  return new Promise((ok, fail) => {
    const id = ++seq, t = setTimeout(() => { replies.delete(id); fail(new Error("yanıt yok: " + method)); }, 15000);
    replies.set(id, (m) => { clearTimeout(t); m.error ? fail(new Error(m.error.message)) : ok(m.result); });
    ws.send(JSON.stringify({ id, method, params }));
  });
}
async function attach() {
  ws?.close();
  await until("web görünümü", async () => {
    adb("forward", "tcp:9333", "localabstract:webview_devtools_remote_" + sh(`pidof ${APP}`).trim());
    const list = await (await fetch("http://127.0.0.1:9333/json", { signal: AbortSignal.timeout(5000) })).json();
    ws = new WebSocket(list.find((t) => t.type === "page").webSocketDebuggerUrl);
    ws.onmessage = (e) => { const m = JSON.parse(e.data); replies.get(m.id)?.(m); replies.delete(m.id); };
    return new Promise((ok, fail) => { ws.onopen = () => ok(true); ws.onerror = fail; });
  });
}
async function js(fn, ...args) {
  const r = await cdp("Runtime.evaluate", { expression: `(${fn})(...${JSON.stringify(args)})`, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
  return r.result.value;
}
const url = () => js(() => location.href);
const go = (path) => js((p) => { location.href = p; }, path);
const visible = (sel) => js((s) => { const e = document.querySelector(s); return !!e && !!e.offsetParent; }, sel);
const text = (sel) => js((s) => document.querySelector(s).textContent, sel);
async function tap(sel) { // öğeyi görünür yapıp gerçek parmak dokunuşu gönderir
  await until(sel, () => visible(sel));
  const p = await js(async (s) => {
    const e = document.querySelector(s); e.scrollIntoView({ block: "center", behavior: "instant" }); await new Promise(requestAnimationFrame);
    const b = e.getBoundingClientRect(); return { x: Math.round(b.x + b.width / 2), y: Math.round(b.y + b.height / 2) };
  }, sel);
  await cdp("Input.synthesizeTapGesture", { ...p, duration: 60 }).catch(() => {}); // sayfa değişirse yanıt gelmeyebilir
}
async function fill(sel, value) {
  await js((s, v) => { const e = document.querySelector(s); e.focus(); e.value = v; for (const n of ["input", "change"]) e.dispatchEvent(new Event(n, { bubbles: true })); }, sel, value);
}
const at = (path) => until(path, async () => await js((p) => location.pathname === p && document.readyState === "complete", path));
const done = []; const ok = (t) => { done.push(t); console.log("✓", t); };

assert(/\tdevice/.test(adb("devices").toString()), "açık öykünücü yok");
try {
  sh(`pm list packages ${APP}`).trim() && adb("uninstall", APP);
  adb("install", APK);
  sh("svc wifi enable; svc data enable; cmd uimode night no; settings put system accelerometer_rotation 0");
  launch(); await attach();

  await at("/giris"); await wait(1500); shot("01-giris");
  const first = await js(() => ({ cls: document.documentElement.className, top: getComputedStyle(document.body).paddingTop, signup: document.querySelectorAll('a[href^="/kayit"],a[href^="/fiyatlar"]').length, inset: innerHeight < screen.height - 30, cap: !!window.Capacitor?.isNativePlatform?.() }));
  assert(first.cls.includes("in-app") && first.cap && first.signup === 0 && (first.inset || parseFloat(first.top) > 10), JSON.stringify(first));
  ok("Giriş ekranıyla açılır; kayıt ve fiyat bağlantısı yok, durum çubuğuna payı var");

  await fill("#email", "otel@otelradar.local"); await fill("#password", "yanlis-parola"); await tap("button[type=submit]");
  await until("hata metni", () => visible(".alert.error"));
  assert.equal(new URL(await url()).pathname, "/giris"); shot("02-yanlis-parola");
  ok("Yanlış parolada sitenin kendi uyarısı görünür, çevrimdışı ekranı açılmaz");

  await fill("#email", "otel@otelradar.local"); await fill("#password", "Demo1234!"); await tap("button[type=submit]");
  await at("/panel"); await wait(1500); shot("03-bugun");
  ok("Doğru parolayla panel açılır");

  const tabs = [["/panel/oneriler", "04-oneriler"], ["/panel/pazar", "05-pazar"], ["/panel/performans", "06-sonuclar"], ["/panel/ayarlar", "07-ayarlar"], ["/panel", "08-bugun"]];
  for (const [path, name] of tabs) {
    await tap(`.nav a[href="${path}"]`); await at(path); await wait(900); shot(name);
    const m = await js(() => { const n = document.querySelector(".nav").getBoundingClientRect(); return { inset: innerHeight < screen.height - 30, over: document.documentElement.scrollWidth - innerWidth, gap: innerHeight - n.bottom, pad: parseFloat(getComputedStyle(document.querySelector(".nav")).paddingBottom) }; });
    assert(m.over <= 1 && Math.abs(m.gap) <= 1 && (m.inset || m.pad > 6), `${path} ${JSON.stringify(m)}`);
  }
  ok("Beş sekme açılır, yatay taşma yok, alt menü ekranın dibinde ve gezinme çubuğuna payı var");

  await tap('.nav a[href="/panel/oneriler"]'); await at("/panel/oneriler");
  const detail = await js(() => [...document.querySelectorAll('main a[href*="/panel/oneriler/"]')][0]?.getAttribute("href"));
  await tap(`main a[href="${detail}"]`);
  await until("öneri ayrıntısı", async () => (await url()).includes(detail.split("?")[0])); await wait(900); shot("09-oneri-ayrinti");
  sh("input keyevent 4"); await at("/panel/oneriler");
  ok("Geri tuşu ayrıntıdan listeye döner");

  await go("/panel/raporlar"); await at("/panel/raporlar"); await tap('a[href*="oneriler.csv"]');
  await until("paylaşım penceresi", () => /chooser|resolver/i.test(top())); await wait(1200); shot("10-csv-paylas");
  const csv = sh(`run-as ${APP} sh -c 'ls cache/*.csv && head -c 200 cache/*.csv'`);
  assert(/\.csv/.test(csv) && /;|,/.test(csv), csv); sh("input keyevent 4"); await until("uygulamaya dönüş", () => top().startsWith(APP));
  ok("CSV hazırlanır ve telefonun paylaşım penceresi açılır");

  await go("/panel/hesap"); await at("/panel/hesap");
  await until("hatırlatma kutusu", () => visible("[data-reminder]"));
  await tap("[data-reminder-on]");
  await until("bildirim izni", () => tapText(/^(Allow|İzin ver)$/i));
  await until("hatırlatma kuruldu", async () => /için kuruldu/.test(await text("[data-reminder-note]")));
  const [h, m] = sh("date +%H:%M").trim().split(":").map(Number), t = (h * 60 + m + 2) % 1440;
  const hhmm = `${String((t / 60) | 0).padStart(2, "0")}:${String(t % 60).padStart(2, "0")}`;
  await fill("#reminder_time", hhmm);
  await until("yeni saat", async () => (await text("[data-reminder-note]")).includes(hhmm)); shot("11-hatirlatma");
  await js(() => location.reload()); await until("kurulu görünür", () => js(() => document.querySelector("[data-reminder-on]").checked));
  ok("Günlük hatırlatma kurulur ve yeniden açılınca kurulu görünür");

  await tap('.nav a[href="/panel"]'); await at("/panel"); sh("input keyevent 4");
  await until("arka plan", () => !top().startsWith(APP)); launch(); await until("öne dönüş", () => top().startsWith(APP));
  ok("Ana ekranda geri tuşu uygulamayı arka plana alır");

  await wait(1500); sh(`am force-stop ${APP}`); launch(); await attach(); await at("/panel");
  ok("Uygulama kapatılıp açılınca oturum sürer");

  await js(() => { const a = document.createElement("a"); a.href = "https://www.openstreetmap.org/copyright"; document.body.append(a); a.click(); });
  await until("tarayıcı", () => { const x = top(); return x && !x.startsWith(APP); }); sh("input keyevent 4"); launch(); await at("/panel");
  ok("Dış bağlantı telefonun tarayıcısında açılır");

  sh("svc wifi disable; svc data disable"); sh("cmd connectivity airplane-mode enable"); await wait(2500);
  await js(() => { location.href = "/panel/pazar"; }).catch(() => {});
  await until("çevrimdışı ekranı", async () => (await url()).endsWith("/offline.html")); await wait(800); shot("12-cevrimdisi");
  sh("cmd connectivity airplane-mode disable"); sh("svc wifi enable; svc data enable"); await at("/panel");
  ok("Bağlantı kopunca çevrimdışı ekranı gelir, dönünce kendiliğinden panele geçer");

  if (process.env.SUNUCU) { // önündeki sunucu ayakta, site kapalı
    const docker = (cmd) => execFileSync("docker", [cmd, process.env.SUNUCU]);
    docker("stop"); let asked = 0;
    const broken = createServer((q, r) => { if (q.url === "/panel") asked++; r.writeHead(503).end(); }).listen(8020, "127.0.0.1");
    try {
      await js(() => { location.href = "/panel"; }).catch(() => {});
      await until("503'te çevrimdışı ekranı", async () => (await url()).endsWith("/offline.html")); await wait(12000);
      assert(asked <= 4, `503'te ${asked} deneme yapıldı`); assert((await url()).endsWith("/offline.html"));
    } finally { broken.closeAllConnections(); broken.close(); docker("start"); }
    await until("/panel", async () => js(() => location.pathname === "/panel" && document.readyState === "complete"), 90000);
    ok("Sunucu 503 verirken çevrimdışı ekranında bekler, düzelince panele geçer");
  }

  sh("cmd uimode night yes"); await js(() => location.reload()); await at("/panel"); await wait(1500); shot("13-koyu"); sh("cmd uimode night no");
  sh("settings put system user_rotation 1"); await wait(2500); shot("14-yatay");
  assert((await js(() => document.documentElement.scrollWidth - innerWidth)) <= 1); sh("settings put system user_rotation 0"); await wait(1500);
  ok("Koyu tema ve yatay ekran düzgün");

  await until("bildirim", () => sh("dumpsys notification --noredact").includes("Bugünün fiyat önerilerine bakın"), 240000);
  sh("cmd statusbar expand-notifications"); await wait(1800); shot("15-bildirim"); sh("cmd statusbar collapse");
  ok("Hatırlatma seçilen saatte bildirim olarak gelir");

  await go("/panel/hesap"); await at("/panel/hesap"); await until("kutu", () => visible("[data-reminder]")); await tap("[data-reminder-on]");
  await until("kapandı", async () => /kapatıldı/.test(await text("[data-reminder-note]")));
  await js(() => document.querySelector('form[action="/cikis"]').submit()); await at("/giris"); await wait(500);
  sh(`am force-stop ${APP}`); launch(); await attach(); await at("/giris");
  ok("Çıkış yapılınca yeniden açılışta giriş istenir");
  console.log(`\n${done.length} adımın hepsi geçti`);
} catch (e) { console.error("✗", e.message); shot("HATA"); process.exitCode = 1; }
finally { sh("cmd connectivity airplane-mode disable; cmd uimode night no; settings put system user_rotation 0"); process.exit(); }
