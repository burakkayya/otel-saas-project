/* Ufuk: 60 gecenin fiyatı bir ufuk çizgisi olarak çizilir, imleç gezdikçe o gecenin önerisi görünür.
   Ön sırt önerilen fiyat, arka sırt rakiplerin ortası, noktalı çizgi şu anki fiyat, güneşin yüksekliği taleptir.
   Kullanım: <section class="hero-rec" data-horizon="json-kimliği"> … <div class="hz-stage"></div></section>
   Sunucu bu gecenin önerisini metin olarak zaten yazar; betik çalışmazsa bilgi kaybolmaz. */
(function () {
  "use strict";
  var NS = "http://www.w3.org/2000/svg";
  var nf = new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 0 });
  var reduceQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
  var CONF = { high: "Yüksek güven", medium: "Orta güven", low: "Düşük güven" };
  var OUTCOME = { applied: "Uygulandı", partial: "Kısmen uygulandı", not_applied: "Uygulanmadı" };
  var VERB = { raise: "fiyatınızı yükseltin", lower: "fiyatınızı indirin", hold: "fiyatınızı koruyun" };
  var ARROW = { up: "M12 19V5M5 12l7-7 7 7", down: "M12 5v14M19 12l-7 7-7-7", flat: "M3 12h4l3-8 4 16 3-8h4" };

  function eur(v) { return v === null || v === undefined ? "—" : "€" + nf.format(Math.round(v)); }
  function el(name, attrs, parent) {
    var n = document.createElementNS(NS, name);
    for (var k in attrs) n.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(n);
    return n;
  }
  // boş günler komşu değerle doldurulur; yalnız sırtların şekli içindir, rakam olarak gösterilmez
  function filled(list) {
    var last = list.find(function (v) { return v !== null && v !== undefined; });
    return list.map(function (v) { if (v !== null && v !== undefined) last = v; return last || 0; });
  }

  function init(root) {
    var src = document.getElementById(root.getAttribute("data-horizon"));
    var stage = root.querySelector(".hz-stage");
    if (!src || !stage) return;
    var data = JSON.parse(src.textContent), rooms = data.rooms, compact = root.hasAttribute("data-compact");
    if (!rooms || !rooms.length || !rooms[0].days.length) return;
    var reduce = reduceQuery.matches;
    var room = 0, sel = 0, pos = 0, target = 0, grow = 1, frame = 0, W = 0, H = 0, padL = 0, padR = 0, step = 0;
    var q = function (name) { return root.querySelector('[data-hz="' + name + '"]'); };

    var svg = el("svg", { "aria-hidden": "true" }, stage);
    svg.innerHTML = '<defs><radialGradient id="hz-glow"><stop offset="0" stop-color="#ffb070" stop-opacity=".75"/><stop offset="1" stop-color="#ffb070" stop-opacity="0"/></radialGradient><linearGradient id="hz-b" x2="0" y2="1"><stop stop-color="#4c66ba"/><stop offset="1" stop-color="#16276a"/></linearGradient><linearGradient id="hz-f" x2="0" y2="1"><stop stop-color="#0c1c55"/><stop offset="1" stop-color="#050d2e"/></linearGradient></defs>';
    var halo = el("circle", { "class": "hz-halo", r: 150 }, svg), sun = el("circle", { "class": "hz-sun", r: compact ? 40 : 46 }, svg);
    var back = el("path", { "class": "hz-back" }, svg), front = el("path", { "class": "hz-front" }, svg);
    var own = el("path", { "class": "hz-own" }, svg), line = el("path", { "class": "hz-line" }, svg);
    var marks = el("g", {}, svg), ticks = el("g", {}, svg);
    var pin = el("line", { "class": "hz-pin" }, svg), dot = el("circle", { "class": "hz-dot", r: 9 }, svg);
    var range = document.createElement("input");
    range.type = "range"; range.className = "hz-range"; range.min = 0; range.max = rooms[0].days.length - 1; range.value = 0;
    range.setAttribute("aria-label", "Geceyi seçin");
    stage.appendChild(range);
    var tag = document.createElement("div");
    tag.className = "hz-tag"; tag.setAttribute("aria-hidden", "true"); stage.appendChild(tag);

    function series(r) {
      var d = rooms[r].days;
      return { s: filled(d.map(function (x) { return x.s; })), m: filled(d.map(function (x) { return x.m; })), o: d.map(function (x) { return x.o; }), q: d.map(function (x) { return x.q || 0; }) };
    }
    var floor = 128;
    var now = series(0), from = null, morph = 1;
    function mix(key, i) {
      var b = now[key][i];
      if (!from || morph >= 1 || b === null || b === undefined) return b;
      var a = from[key][i];
      return a === null || a === undefined ? b : a + (b - a) * morph;
    }
    function bounds(set) {
      var all = set.s.concat(set.m, set.o.filter(function (v) { return v; }));
      return [Math.min.apply(null, all), Math.max.apply(null, all)];
    }
    var lim = bounds(now), limFrom = lim;
    function y(v) {
      var lo = limFrom[0] + (lim[0] - limFrom[0]) * morph, hi = limFrom[1] + (lim[1] - limFrom[1]) * morph;
      var k = (v - lo) / Math.max(1, hi - lo);
      return H - floor - (14 + k * (H - floor - (compact ? 90 : 72))) * grow;
    }
    function x(i) { return padL + i * step; }
    function curve(key) {
      var n = now[key].length, d = "", prev = null;
      for (var i = 0; i < n; i++) {
        var v = mix(key, i);
        if (v === null || v === undefined) { prev = null; continue; }
        var px = x(i), py = y(v);
        if (!prev) d += "M" + px.toFixed(1) + "," + py.toFixed(1);
        else { var mx = (prev[0] + px) / 2; d += "C" + mx.toFixed(1) + "," + prev[1].toFixed(1) + " " + mx.toFixed(1) + "," + py.toFixed(1) + " " + px.toFixed(1) + "," + py.toFixed(1); }
        prev = [px, py];
      }
      return d;
    }
    function ridge(key) {
      // sırt ekranın iki kenarına kadar sürer: veri dışında kalan pay ilk ve son gecelerin yansımasıdır
      var n = now[key].length - 1, more = Math.ceil(padL / step) + 1, d = "", prev = null;
      for (var i = -more; i <= n + more; i++) {
        var j = Math.min(n, Math.abs(i > n ? 2 * n - i : i)), px = x(i), py = y(mix(key, j));
        if (!prev) d = "M" + px.toFixed(1) + "," + (H + 2) + "L" + px.toFixed(1) + "," + py.toFixed(1);
        else { var mx = ((prev[0] + px) / 2).toFixed(1); d += "C" + mx + "," + prev[1].toFixed(1) + " " + mx + "," + py.toFixed(1) + " " + px.toFixed(1) + "," + py.toFixed(1); }
        prev = [px, py];
      }
      return d + "L" + prev[0].toFixed(1) + "," + (H + 2) + "Z";
    }
    function at(key, p) { // eğri üstündeki ara değer: çizimle aynı yumuşatma
      var i = Math.floor(p), t = p - i, a = mix(key, i), b = mix(key, Math.min(i + 1, now[key].length - 1));
      return a + (b - a) * (t * t * (3 - 2 * t));
    }
    function layers() {
      if (!W) return; // sahne gizliyken ölçü yok
      back.setAttribute("d", ridge("m")); front.setAttribute("d", ridge("s"));
      line.setAttribute("d", curve("s")); own.setAttribute("d", curve("o"));
      var days = rooms[room].days, k = 0;
      days.forEach(function (d, i) {
        if (!d.o || d.s / d.o < 1.08) return; // fırsat geceleri: öneri, şu anki fiyatın en az %8 üstünde
        var c = marks.childNodes[k++] || el("circle", { "class": "hz-up", r: 4.5 }, marks);
        c.setAttribute("cx", x(i)); c.setAttribute("cy", y(mix("s", i)));
      });
      while (marks.childNodes.length > k) marks.lastChild.remove();
    }
    function marker() {
      if (!W) return;
      var px = padL + pos * step, py = y(at("s", pos)), heat = at("q", pos) / 100;
      pin.setAttribute("x1", px); pin.setAttribute("x2", px); pin.setAttribute("y1", py); pin.setAttribute("y2", H - floor + 6);
      dot.setAttribute("cx", px); dot.setAttribute("cy", py);
      var horizon = y(at("m", pos)), sy = horizon + 34 - heat * Math.max(70, horizon - 20) * grow + (1 - grow) * 120;
      var sx = Math.min(W - 60, px + (compact ? 90 : 130));
      if (sx - px < 60) sx = px - 130;
      [sun, halo].forEach(function (c) { c.setAttribute("cx", sx); c.setAttribute("cy", sy); });
      root.style.setProperty("--heat", heat.toFixed(3)); root.style.setProperty("--sx", (sx / W * 100).toFixed(1) + "%");
      var tw = tag.offsetWidth, tx = Math.max(8, Math.min(W - tw - 8, px - tw / 2));
      tag.style.transform = "translate(" + tx.toFixed(1) + "px," + Math.max(4, py - 50).toFixed(1) + "px)";
    }
    function axis() {
      ticks.textContent = "";
      if (compact) return;
      var every = Math.max(1, Math.ceil(96 / step));
      rooms[room].days.forEach(function (d, i) {
        if (i % every || x(i) > W - padR - 10) return;
        el("text", { "class": "hz-tick", x: x(i), y: H - floor + 22, "text-anchor": i ? "middle" : "start" }, ticks).textContent = d.l.split(" ").slice(0, 2).join(" ");
      });
    }
    function size() {
      if (!stage.clientWidth) return; // gizli sahne (telefonda giriş ekranı) çizilmez
      W = stage.clientWidth; H = stage.clientHeight; floor = compact ? 46 : W < 700 ? 150 : 128;
      padL = padR = compact ? 30 : Math.max(18, (W - 1120) / 2);
      step = (W - padL - padR) / (rooms[room].days.length - 1);
      svg.setAttribute("viewBox", "0 0 " + W + " " + H);
      layers(); axis(); marker();
    }

    function text(name, value) { var n = q(name); if (n && n.textContent !== value) n.textContent = value; }
    function badge(name, value) { var n = q(name); if (n) { n.hidden = !value; text(name + "-text", value || ""); } }
    function describe(i) {
      var d = rooms[room].days[i], tonight = i === 0 && data.tonight;
      tag.innerHTML = ""; tag.append(d.l); var s = document.createElement("small"); s.textContent = "talep " + Math.round(d.q || 0); tag.append(s);
      var when = tonight ? "Bu gece" : d.l;
      text("do", d.o && VERB[d.a] ? when + " " + VERB[d.a] : when + " için önerilen fiyat");
      var shown = d.o && d.a === "hold" ? d.o : d.s;
      text("price", eur(shown));
      var ow = q("own"); if (ow) { ow.hidden = !(d.o && d.a !== "hold"); text("own-text", eur(d.o)); }
      text("room", rooms[room].name); text("headline", d.h || "");
      badge("conf", CONF[d.c]); badge("outcome", OUTCOME[d.u] || (tonight ? "Henüz gözlenmedi" : ""));
      text("median", eur(d.m)); text("limits", eur(d.f) + " – " + eur(d.x));
      var link = q("link"); if (link && d.id) link.href = "/panel/oneriler/" + d.id;
      var back = q("back"); if (back) back.hidden = i === 0;
      var ul = q("drivers");
      if (ul && d.w) {
        ul.textContent = "";
        d.w.forEach(function (w) {
          var li = document.createElement("li"); li.className = w[1];
          li.innerHTML = '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="' + (ARROW[w[1]] || ARROW.flat) + '"/></svg><span></span>';
          li.lastChild.textContent = w[0]; ul.append(li);
        });
      }
      range.setAttribute("aria-valuetext", d.l + ", öneri " + eur(shown) + (d.o ? ", şu an " + eur(d.o) : "") + ", talep " + Math.round(d.q || 0));
    }
    function tick() {
      frame = 0;
      var gap = target - pos;
      pos = Math.abs(gap) < 0.01 || reduce ? target : pos + gap * 0.2;
      marker();
      if (pos !== target) frame = requestAnimationFrame(tick);
    }
    var shownDay = 0;
    function go(i, pinned) {
      i = Math.max(0, Math.min(rooms[room].days.length - 1, i));
      if (pinned) { sel = i; range.value = i; }
      if (i !== shownDay) { shownDay = i; describe(i); }
      target = i;
      if (!frame) frame = requestAnimationFrame(tick);
    }
    function tween(ms, fn, done) {
      if (reduce) { fn(1); if (done) done(); return; }
      var t0 = performance.now();
      requestAnimationFrame(function run(t) {
        var k = Math.max(0, Math.min(1, (t - t0) / ms));
        fn(1 - Math.pow(1 - k, 4));
        if (k < 1) requestAnimationFrame(run); else if (done) done();
      });
    }

    function indexAt(e) { return Math.round((e.clientX - stage.getBoundingClientRect().left - padL) / step); }
    var down = false, touched = false;
    stage.addEventListener("pointermove", function (e) { touched = true; if (e.pointerType === "mouse" || down) go(indexAt(e), down); });
    stage.addEventListener("pointerdown", function (e) { down = touched = true; go(indexAt(e), true); });
    window.addEventListener("pointerup", function () { down = false; });
    stage.addEventListener("pointercancel", function () { down = false; });
    stage.addEventListener("pointerleave", function () { if (!down) go(sel, false); });
    range.addEventListener("input", function () { touched = true; go(+range.value, true); });
    if (q("back")) q("back").addEventListener("click", function () { go(0, true); range.focus({ preventScroll: true }); });

    // oda değişince ufuk yeni odanın fiyatlarına dönüşür
    root.querySelectorAll("[data-hz-room]").forEach(function (b) {
      b.addEventListener("click", function () {
        var r = +b.getAttribute("data-hz-room");
        if (r === room) return;
        root.querySelectorAll("[data-hz-room]").forEach(function (o) { o.setAttribute("aria-pressed", o === b ? "true" : "false"); });
        from = now; limFrom = lim; room = r; now = series(r); lim = bounds(now); morph = 0;
        describe(shownDay);
        tween(620, function (k) { morph = k; layers(); marker(); });
      });
    });
    // listedeki güne gelince ufukta o gece işaretlenir
    document.querySelectorAll("[data-hz-day]").forEach(function (a) {
      var i = rooms[0].days.findIndex(function (d) { return d.d === a.getAttribute("data-hz-day"); });
      if (i < 0) return;
      a.addEventListener("mouseenter", function () { if (room === 0) go(i, false); });
      a.addEventListener("mouseleave", function () { go(sel, false); });
    });

    describe(0);
    size();
    new ResizeObserver(function () { if (stage.clientWidth !== W || stage.clientHeight !== H) size(); }).observe(stage);

    // giriş: sırtlar yükselir. Panelde oturum başına bir kez; tanıtımda ardından talebin en yüksek olduğu geceye gider.
    var seen = false;
    try { seen = !compact && !data.focus && sessionStorage.getItem("or-ufuk") === "1"; sessionStorage.setItem("or-ufuk", "1"); } catch (e) { /* depolama kapalı */ }
    function settle() { if (data.focus && !touched) go(data.focus, true); }
    if (!reduce && !seen) {
      grow = 0;
      tween(1100, function (k) { grow = k; layers(); marker(); }, function () { setTimeout(settle, 350); });
    } else settle();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
  function start() { document.querySelectorAll("[data-horizon]").forEach(init); }
})();
