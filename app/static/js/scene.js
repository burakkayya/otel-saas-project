/* Tanıtım haritası: gece seçilince fiyatlar, yer seçilince harita değişir. JS yoksa bağlantılar aynı işi sayfa yenileyerek yapar. */
(function () {
  "use strict";
  var calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  var nights = [], cache = {};
  var all = function (sel, el) { return Array.prototype.slice.call((el || document).querySelectorAll(sel)); };
  function read() { nights = JSON.parse(document.getElementById("geceler").textContent); }

  function show(i) {
    var t = nights[i];
    all("[data-t]").forEach(function (el) { if (el.textContent !== t[el.dataset.t]) el.textContent = t[el.dataset.t]; });
    all("[data-night]").forEach(function (a) { if (+a.dataset.night === i) a.setAttribute("aria-current", "true"); else a.removeAttribute("aria-current"); });
    all("[data-bar]").forEach(function (b) { b.classList.toggle("on", +b.dataset.bar === i); });
  }

  function place(href) {
    var get = cache[href] || (cache[href] = fetch(href).then(function (r) { if (!r.ok) throw 0; return r.text(); }));
    get.then(function (html) {
      var doc = new DOMParser().parseFromString(html, "text/html");
      var pic = new Image();
      var swap = function () {
        var apply = function () {
          all("[data-swap]").forEach(function (el) {
            el.innerHTML = doc.querySelector('[data-swap="' + el.dataset.swap + '"]').innerHTML;
          });
          read();
          history.replaceState(null, "", href);
        };
        if (document.startViewTransition && !calm) document.startViewTransition(apply); else apply();
        var now = document.querySelector('[data-place][aria-current]');
        if (now) now.focus({ preventScroll: true });
      };
      pic.onload = pic.onerror = swap;  // harita hazır olmadan sahne değişmez
      pic.src = doc.querySelector("[data-day] > img").getAttribute("src");
    }).catch(function () { location.href = href; });
  }

  read();
  document.addEventListener("click", function (e) {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.button) return;
    var night = e.target.closest("[data-night]"), spot = e.target.closest("[data-place]");
    if (night) { e.preventDefault(); show(+night.dataset.night); }
    else if (spot) { e.preventDefault(); if (!spot.hasAttribute("aria-current")) place(spot.getAttribute("href")); }
  });
})();
