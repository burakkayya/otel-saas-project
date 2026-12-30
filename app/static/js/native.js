/* Yalnız telefon uygulamasında yüklenir (mobile/). Web görünümünün yapamadıklarını telefona yaptırır:
   dosya paylaşma, günlük hatırlatma, uzun aradan sonra yenileme. */
(function () {
  "use strict";
  var cap = window.Capacitor;
  if (!cap || !cap.isNativePlatform || !cap.isNativePlatform()) return;
  function call(plugin, method, options) { return cap.nativePromise(plugin, method, options || {}); }
  function quiet() { /* özellik yoksa sayfa olduğu gibi çalışır */ }

  call("SplashScreen", "hide").catch(quiet);

  // Uygulama arka planda uzun kaldıysa ekrandaki fiyatlar eskidir; yarım kalmış form varsa dokunma
  var loaded = Date.now(), dirty = false;
  document.addEventListener("input", function (e) { if (e.target.closest("form")) dirty = true; });
  document.addEventListener("visibilitychange", function () {
    if (!document.hidden && !dirty && Date.now() - loaded > 30 * 60 * 1000) location.reload();
  });

  // CSV: web görünümü dosya indiremez; dosya hazırlanıp telefonun paylaşım penceresi açılır
  function toBase64(blob) {
    return new Promise(function (ok, fail) {
      var r = new FileReader();
      r.onload = function () { ok(String(r.result).split(",")[1] || ""); };
      r.onerror = fail;
      r.readAsDataURL(blob);
    });
  }
  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest('a[href*=".csv"]');
    if (!a || a.origin !== location.origin) return;
    e.preventDefault();
    if (a.dataset.busy) return;
    a.dataset.busy = "1";
    fetch(a.href, { credentials: "same-origin" }).then(function (r) {
      if (r.redirected) { location.href = "/giris?next=" + encodeURIComponent(location.pathname); return null; } // oturum kapanmış: girişten sonra bu sayfaya döner
      if (!r.ok) throw new Error(String(r.status));
      var name = /filename="([^"]+)"/.exec(r.headers.get("Content-Disposition") || "");
      return r.blob().then(toBase64).then(function (data) {
        return call("Filesystem", "writeFile", { path: name ? name[1] : "otelradar.csv", data: data, directory: "CACHE" });
      });
    }).then(function (file) {
      return file && call("Share", "share", { files: [file.uri] }).catch(quiet); // pencereyi kapatmak hata değildir
    }).catch(function () { window.alert("Dosya hazırlanamadı. Bağlantınızı kontrol edip yeniden deneyin."); })
      .then(function () { delete a.dataset.busy; });
  });

  // Günlük hatırlatma: telefonun kendi zamanlayıcısı, sunucuya bir şey gönderilmez
  var ID = 1, box = document.querySelector("[data-reminder]");
  if (!box) return;
  var on = box.querySelector("[data-reminder-on]"), row = box.querySelector("[data-reminder-time]");
  var time = row.querySelector("input"), note = box.querySelector("[data-reminder-note]");
  function pending() {
    return call("LocalNotifications", "getPending").then(function (r) {
      return (r.notifications || []).filter(function (n) { return Number(n.id) === ID; })[0];
    });
  }
  function show(active, text) { on.checked = active; row.hidden = !active; note.textContent = text || ""; }
  function cancel() { return call("LocalNotifications", "cancel", { notifications: [{ id: ID }] }); }
  function save() {
    if (!time.value) time.value = "09:00";
    var t = time.value.split(":");
    return call("LocalNotifications", "requestPermissions").then(function (p) {
      if (p.display !== "granted") {
        show(false, "Bildirim izni kapalı. Telefonunuzun ayarlarından OtelRadar için bildirimleri açın.");
        return;
      }
      return cancel().catch(quiet).then(function () {
        return call("LocalNotifications", "schedule", { notifications: [{
          id: ID, title: "OtelRadar", body: "Bugünün fiyat önerilerine bakın.",
          isExactNotification: false, // dakikası dakikasına gerekmez; Android ayrıca "Alarmlar" izni istemesin
          schedule: { on: { hour: Number(t[0]), minute: Number(t[1]) }, allowWhileIdle: true }
        }] });
      }).then(function () {
        try { localStorage.setItem("or-reminder", time.value); } catch (e) { quiet(); }
        show(true, "Her gün saat " + time.value + " için kuruldu.");
      });
    }).catch(function () { show(false, "Hatırlatma kurulamadı. Yeniden deneyin."); });
  }
  try { time.value = localStorage.getItem("or-reminder") || time.value; } catch (e) { quiet(); }
  pending().then(function (n) { show(!!n); box.hidden = false; }).catch(quiet);
  on.addEventListener("change", function () {
    if (on.checked) save(); else cancel().then(function () { show(false, "Hatırlatma kapatıldı."); }).catch(quiet);
  });
  time.addEventListener("change", save);
})();
