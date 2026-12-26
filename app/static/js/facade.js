/* Bugün ekranı: pencereye basınca o gecenin fiyatı ve hesabı, oda seçince bütün cephe değişir. */
(function () {
  "use strict";
  var data = document.getElementById("cephe-veri"), row = document.querySelector(".wall-row");
  if (!data || !row) return;
  var rooms = JSON.parse(data.textContent), room = 0, at = 0;
  var calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  var one = function (sel) { return document.querySelector(sel); };
  var put = function (key, text) { var el = one('[data-f="' + key + '"]'); if (el) el.textContent = text; };
  var wins = function () { return Array.prototype.slice.call(row.querySelectorAll(".win")); };

  function answer() {
    var n = rooms[room].nights[at];
    put("price", n.p); put("now", n.n); put("head", n.h); put("why", n.y ? n.y + "." : "");
    put("conf", n.g); put("outcome", n.o); put("room", rooms[room].name);
    one("[data-f=link]").href = "/panel/oneriler/" + n.i;
    var body = one("[data-f=sum]");
    body.replaceChildren.apply(body, n.m.map(function (r) {
      var tr = document.createElement("tr");
      r.forEach(function (x) { tr.appendChild(document.createElement("td")).textContent = x; });
      return tr;
    }));
    if (!calm) one("[data-f=price]").animate([{ opacity: .2, transform: "translateY(8px)" }, { opacity: 1, transform: "none" }], { duration: 260, easing: "cubic-bezier(.22,1,.36,1)" });
  }

  function mark(focus) {
    wins().forEach(function (b, i) {
      b.setAttribute("aria-pressed", i === at ? "true" : "false");
      b.tabIndex = i === at ? 0 : -1;
      if (i === at && focus) { b.focus({ preventScroll: true }); b.scrollIntoView({ block: "nearest", inline: "nearest", behavior: calm ? "auto" : "smooth" }); }
    });
  }

  function pick(i, focus) {
    i = Math.max(0, Math.min(rooms[room].nights.length - 1, i));
    if (i === at && !focus) return;
    at = i; mark(focus); answer();
  }

  function openRoom(r) {
    room = r;
    var nights = rooms[r].nights, first = row.firstElementChild;
    while (row.children.length > nights.length) row.lastElementChild.remove();
    while (row.children.length < nights.length) row.appendChild(first.cloneNode(true));
    wins().forEach(function (b, i) {
      var n = nights[i];
      b.className = "win " + n.c;
      b.style.setProperty("--n", i);
      b.dataset.night = i;
      b.setAttribute("aria-label", n.l);
      b.querySelector("span").textContent = n.d;
      b.querySelector("b").textContent = n.p;
      b.querySelector("use").setAttribute("href", n.c === "shut" ? "#pencere-kapali" : "#pencere");
    });
    at = Math.min(at, nights.length - 1);
    document.querySelectorAll("[data-room]").forEach(function (b) { b.setAttribute("aria-pressed", +b.dataset.room === r ? "true" : "false"); });
    put("title", rooms[r].title);
    mark(); answer();
  }

  row.addEventListener("click", function (e) { var b = e.target.closest(".win"); if (b) pick(+b.dataset.night, true); });
  row.addEventListener("keydown", function (e) {
    var to = { ArrowRight: at + 1, ArrowLeft: at - 1, Home: 0, End: rooms[room].nights.length - 1 }[e.key];
    if (to !== undefined) { e.preventDefault(); pick(to, true); }
  });
  document.addEventListener("click", function (e) {
    var r = e.target.closest("[data-room]"), go = e.target.closest("[data-wall]");
    if (r) openRoom(+r.dataset.room);
    if (go) row.scrollBy({ left: +go.dataset.wall * row.clientWidth * .82, behavior: calm ? "auto" : "smooth" });
  });
  var ends = function () {
    one('[data-wall="-1"]').disabled = row.scrollLeft < 4;
    one('[data-wall="1"]').disabled = row.scrollLeft > row.scrollWidth - row.clientWidth - 4;
  };
  row.addEventListener("scroll", ends, { passive: true });
  addEventListener("resize", ends);
  mark(); ends();
})();
