/* Genel arayüz davranışları: tema, onay pencereleri, otomatik gönderim */
(function () {
  "use strict";
  var root = document.documentElement;

  function storedTheme() {
    try { return localStorage.getItem("or-theme"); } catch (e) { return null; }
  }
  function applyTheme(t) {
    if (t === "light" || t === "dark") root.setAttribute("data-theme", t);
    else root.removeAttribute("data-theme");
  }
  applyTheme(storedTheme());

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var dark = root.getAttribute("data-theme") === "dark" ||
          (!root.getAttribute("data-theme") && window.matchMedia("(prefers-color-scheme: dark)").matches);
        var next = dark ? "light" : "dark";
        applyTheme(next);
        try { localStorage.setItem("or-theme", next); } catch (e) { /* depolama kapalı */ }
        document.dispatchEvent(new CustomEvent("themechange"));
      });
    });

    // Dar ekranda sekmeler kayar: etkin sekme kenarda yarım kalmasın
    document.querySelectorAll(".subnav [aria-current]").forEach(function (a) {
      var nav = a.parentNode;
      nav.scrollLeft = a.offsetLeft + a.offsetWidth / 2 - nav.clientWidth / 2;
    });

    document.querySelectorAll("form[data-confirm]").forEach(function (f) {
      f.addEventListener("submit", function (e) {
        if (!window.confirm(f.getAttribute("data-confirm"))) e.preventDefault();
      });
    });

    document.querySelectorAll("[data-autosubmit]").forEach(function (el) {
      el.addEventListener("change", function () { el.form && el.form.submit(); });
    });

    document.querySelectorAll("[data-check-all]").forEach(function (box) {
      box.addEventListener("change", function () {
        document.querySelectorAll(box.getAttribute("data-check-all")).forEach(function (c) { c.checked = box.checked; });
      });
    });

    // Kayıt formu: yazılan oda sayısına uyan paketin ücretini göster (liste oda sayısına göre sıralıdır)
    var rooms = document.querySelector("[data-rooms]");
    if (rooms) {
      var bands = document.querySelectorAll("[data-rooms-hint] [data-from]");
      var showBand = function () {
        var n = parseInt(rooms.value, 10), hit = null;
        bands.forEach(function (b) { if (n >= parseInt(b.dataset.from, 10)) hit = b; });
        bands.forEach(function (b) { b.hidden = !!hit && b !== hit; });
      };
      rooms.addEventListener("input", showBand);
      showBand();
    }

    // Uzun süren gönderimler: düğme ne yapıldığını söyler, ikinci tıklama yeni istek açmaz
    document.querySelectorAll("form[data-busy]").forEach(function (f) {
      f.addEventListener("submit", function () {
        var b = f.querySelector("button[type=submit]");
        setTimeout(function () { b.disabled = true; b.textContent = f.dataset.busy; });
      });
    });
    var printer = document.querySelector("[data-print]");
    if (printer) {
      printer.hidden = false;
      printer.addEventListener("click", function () { window.print(); });
    }

    // İl seçimine göre ilçe önerileri (kayıt formu): listede olmayan yer elle yazılır
    var prov = document.querySelector("[data-province]");
    var dist = document.querySelector("[data-district]");
    if (prov && dist) {
      var map = JSON.parse(document.getElementById("district-map").textContent);
      var fill = function () {
        dist.list.replaceChildren.apply(dist.list, (map[prov.value] || []).map(function (d) { return new Option(d, d); }));
      };
      prov.addEventListener("change", function () { dist.value = ""; fill(); });
      fill();
    }

    // Rakip listesi ile harita birbirini gösterir
    document.querySelectorAll("[data-rival]").forEach(function (li) {
      var pin = document.querySelector('[data-pin="' + li.dataset.rival + '"]');
      if (!pin) return;
      ["pointerenter", "focusin"].forEach(function (e) { li.addEventListener(e, function () { pin.classList.add("on"); }); });
      ["pointerleave", "focusout"].forEach(function (e) { li.addEventListener(e, function () { pin.classList.remove("on"); }); });
    });

    // Bildirim kutuları: kapatma düğmesi; yalnızca başarı/bilgi mesajları 7 sn sonra kendiliğinden kapanır.
    // Hata ve uyarılar kullanıcı kapatana kadar kalır (WCAG 2.2.1).
    document.querySelectorAll("[data-toast]").forEach(function (t) {
      function hide() { t.classList.add("hide"); setTimeout(function () { t.remove(); }, 260); }
      var btn = t.querySelector("[data-toast-close]");
      if (btn) btn.addEventListener("click", hide);
      var calm = t.matches(".alert.success, .alert.info");
      if (calm && t.closest(".content")) setTimeout(hide, 7000);
    });

    // Paneldeki öneri fiyatı için tek seferlik sayaç animasyonu
    var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    document.querySelectorAll("[data-count]").forEach(function (el) {
      var target = parseFloat(el.getAttribute("data-count"));
      if (isNaN(target) || reduce) return;
      var dur = 900, from = target * 0.82, delay = parseInt(el.getAttribute("data-count-delay") || "0", 10);
      var fmt = new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 0 });
      if (delay) el.textContent = "€" + fmt.format(from);  // gecikmeli sayaç görünmeden önce başlangıç değerinde beklesin
      setTimeout(function () {
        var start = performance.now();
        function step(now) {
          var k = Math.min(1, (now - start) / dur), e = 1 - Math.pow(2, -10 * k);
          el.textContent = "€" + fmt.format(k < 1 ? from + (target - from) * e : target);
          if (k < 1) requestAnimationFrame(step);
        }
        requestAnimationFrame(step);
      }, delay);
    });

    // Görünür olunca açılan öğeler (ürün görüntüleri). JS ya da IntersectionObserver yoksa içerik zaten görünür kalır.
    var reveals = document.querySelectorAll(".reveal");
    if (reveals.length && !reduce) {
      if ("IntersectionObserver" in window) {
        root.classList.add("reveal-ready");
        var io = new IntersectionObserver(function (entries) {
          entries.forEach(function (en) { if (en.isIntersecting) { en.target.classList.add("in"); io.unobserve(en.target); } });
        }, { rootMargin: "0px 0px -12% 0px", threshold: 0.12 });
        reveals.forEach(function (el) { io.observe(el); });
      } else {
        reveals.forEach(function (el) { el.classList.add("in"); });
      }
    }

    // İşlem menüsü: dışarı tıklayınca ve Esc ile kapanır, Esc odağı düğmeye geri verir
    document.addEventListener("click", function (e) {
      document.querySelectorAll("details.menu[open]").forEach(function (m) { if (!m.contains(e.target)) m.open = false; });
    });
    document.addEventListener("keydown", function (e) {
      if (e.key !== "Escape") return;
      document.querySelectorAll("details.menu[open]").forEach(function (m) { m.open = false; m.querySelector("summary").focus(); });
    });

    // Bağlantı bir ayrıntı bölümünü gösteriyorsa (#kimlik) bölüm açık gelir
    function openTarget() {
      var el = location.hash.length > 1 && document.getElementById(decodeURIComponent(location.hash.slice(1)));
      var box = el && el.closest("details");
      if (box && !box.open) { box.open = true; el.scrollIntoView(); }
    }
    openTarget();
    window.addEventListener("hashchange", openTarget);

    // Kapalı bölümdeki zorunlu alan boşsa bölüm açılır; yoksa tarayıcı hatayı gösteremez
    document.addEventListener("invalid", function (e) {
      for (var d = e.target.closest("details:not([open])"); d; d = d.parentElement.closest("details:not([open])")) d.open = true;
    }, true);

    // Onay kutusu ile bir öğeye sınıf ekleme (ör. pazar tablosunda 7 günlük değişim)
    document.querySelectorAll("[data-toggle-class]").forEach(function (box) {
      var target = document.querySelector(box.getAttribute("data-target"));
      var sync = function () { if (target) target.classList.toggle(box.getAttribute("data-toggle-class"), box.checked); };
      box.addEventListener("change", sync);
      sync();
    });

    // Çalışan iş varsa veri hattı bölgesini yokla: sayfa yenilenmez, odak ve kaydırma korunur
    (function poll() {
      var live = document.querySelector("[data-poll-while-running]");
      if (!live || !window.fetch || !window.DOMParser) return;
      setTimeout(function () {
        fetch(window.location.href, { headers: { "X-Requested-With": "fetch" }, credentials: "same-origin" })
          .then(function (r) { return r.ok ? r.text() : null; })
          .then(function (html) {
            if (!html) return;
            var fresh = new DOMParser().parseFromString(html, "text/html").getElementById(live.id);
            if (!fresh) return;
            live.querySelectorAll("details[id][open]").forEach(function (d) { // açık bölüm yenilemede kapanmasın
              var next = fresh.querySelector("#" + d.id);
              if (next) next.open = true;
            });
            live.innerHTML = fresh.innerHTML;
            if (fresh.hasAttribute("data-poll-while-running")) poll(); else live.removeAttribute("data-poll-while-running");
          })
          .catch(function () { /* ağ hatası: bir sonraki ziyarette güncellenir */ });
      }, 4000);
    })();
  });
})();

// Kapalı bölümdeki seçimi başlığının yanında güncel tutar (ör. kayıtta paket)
document.addEventListener("change", (e) => {
  const hint = e.target.dataset && e.target.dataset.hint;
  const el = hint && e.target.closest(".more")?.querySelector(".more-hint");
  if (el) el.textContent = hint;
});
