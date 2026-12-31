"""Bugün ekranının verisi: her pencere bir gece. Metinler burada hazırlanır; sunucu ilk geceyi, tarayıcı diğerlerini aynı metinle gösterir."""
from __future__ import annotations

from datetime import date

FIRST = 14  # başlıkta sayılan geceler
MUCH = 15   # yüzde: bundan büyük artış ayrı renkle gösterilir
MONTHS = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık")
DAYS = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")
SHORT = ("Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz")
CONFIDENCE = {"high": "Yüksek güven", "medium": "Orta güven"}
OUTCOME = {"applied": "Uygulandı", "partial": "Kısmen uygulandı", "not_applied": "Uygulanmadı"}
OWN_SALES = "Kendi satışınıza göre"
NORMAL, PLAIN, SQUEEZE = "Normal fiyatınız", "Zam öncesi fiyatınız", "Pazar bu gece sıkışık"
MINE = "Kendi koyduğunuz fiyat"
CALENDAR_PARTS = {"squeeze": SQUEEZE, "often": "Benzer geceler sık doluyor", "market_up": "Rakipler topluca pahalandı", "dip": "Rakipler bu gece daha ucuz",
                  "market_down": "Rakipler topluca ucuzladı", "dear": "Benzer otellerden pahalısınız"}
GUARDS = {"control": "Karşılaştırma gecesi", "full": "Doluluğunuz yüksek", "empty": "Odalarınız boş, gece yakın", "special": "Özel gece", "step": "Tek adım sınırı",
          "type_full": "Bu oda tipi dolu", "wrong": "Yanlış görünen fiyatın düzeltmesi", "upper_room": "Üst oda ana odadan ucuz olmaz", "cost": "Girdiğiniz oda gideri"}
DO = {"raise": "fiyatınızı yükseltin", "lower": "fiyatınızı indirin", "hold": "fiyatınızı koruyun"}


def eur(v: float) -> str:
    return f"{'−' if round(v) < 0 else ''}€{abs(round(v)):,}".replace(",", ".")


def signed(v: int) -> str:
    return f"{'+' if v > 0 else '−'}€{abs(v):,}".replace(",", ".")


def price_sum(rationale: dict | None, suggested: float) -> list[list[str]]:
    """Rakiplerin ortasından önerilen fiyata toplama tablosu. Her satır yuvarlanmış ara toplamların farkıdır; satırlar tam tutar."""
    r = rationale or {}
    total = ["Önerilen fiyat", eur(suggested)]
    if by_rule(r):
        rows = [[label, eur(v) if i == 0 else signed(v)] for i, (label, v) in enumerate(rule_steps(r, suggested))]
        return [*rows, total]
    if not r.get("comp_median"):
        return [total]
    median = float(r["comp_median"])
    anchor = float(r.get("anchor_price") or median)
    adj = r.get("adjustments_pct") or {}
    demand = anchor * sum(float(adj.get(k) or 0) for k in ("pace", "occupancy", "compression", "demand", "inventory")) / 100
    season = anchor * float(adj.get("season") or 0) / 100
    target = r.get("target_price")
    if target is None and float(r.get("season_coef") or 1) < .8 and not r.get("clamped"):  # v1 önerileri: ölü sezonda tabana yaklaşırdı
        season = float(suggested) - anchor - demand
    last = settle_label(r)
    ratio = float((r.get("room") or {}).get("ratio") or 1)
    steps = (("Sizin alışılmış fiyat düzeyiniz", anchor / ratio), ("Bu odanın farkı", anchor), ("Talep ve doluluk", anchor + demand),
             ("Mevsim", anchor + demand + season),
             ("Fiyat aralığı", float(next((v for v in (r.get("market_target"), target) if v is not None), anchor + demand + season))),
             (OWN_SALES, float(target if target is not None else anchor + demand + season)), (last, float(suggested)))
    rows, cur, carry = [["Rakiplerinizin ortası", eur(median)]], round(median), 0
    for label, value in steps:
        delta = round(value) - cur
        if abs(delta) == 1 and label != last:  # bir avroluk satır bilgi taşımaz; sonraki satıra eklenir
            carry = delta
            continue
        if delta:
            rows.append([label, signed(delta)])
        cur, carry = cur + delta, 0
    if carry and round(float(suggested)) != cur:
        rows.append([last, signed(round(float(suggested)) - cur)])
    return [*rows, total]


def by_rule(r: dict) -> dict | None:
    """Öneri otelin kendi fiyatından başlayan bir kuralla mı verildi: normal fiyat (iCal yok) ya da takvimin kanıtı (oda tipi takvimi)."""
    return r.get("normal") or r.get("calendar")


def rule_steps(r: dict, suggested: float) -> list[tuple[str, int]]:
    """by_rule önerisinin satırları: önce otelin fiyatı, sonra ekler. Yuvarlanmış satırlar öneriye tam toplanır."""
    if n := r.get("normal"):
        label, parts = NORMAL if n["typed"] and n["base"] <= n["typed"] * 1.005 else PLAIN, [["squeeze", n["rise_pct"]]]
    else:
        n = r["calendar"]
        label, parts = MINE, n["parts"]
    rows, cur, exact = [(label, round(n["base"]))], round(n["base"]), float(n["base"])
    for key, pct in parts:
        exact *= 1 + pct / 100
        rows.append((CALENDAR_PARTS[key], round(exact) - cur))
        cur = round(exact)
    rest = round(float(suggested)) - cur
    if abs(rest) == 1 and len(rows) > 1 and rows[-1][1]:  # yuvarlama farkı ayrı satır olmaz
        rows[-1], rest = (rows[-1][0], rows[-1][1] + rest), 0
    rows.append((settle_label(r), rest))
    return [x for i, x in enumerate(rows) if i == 0 or x[1]]


def settle_label(r: dict) -> str:
    """Hesaplanan fiyattan önerilen fiyata son adımın adı."""
    if r.get("limited_by"):
        return "En düşük fiyat sınırınız" if r["limited_by"] == "min_price" else "En yüksek fiyat sınırınız"
    if r.get("guard"):
        return GUARDS.get(r["guard"], "Sınırlar ve yuvarlama")
    if r.get("target_price") is not None and r.get("own_price"):
        return "Şu anki fiyatınıza yakınlık"
    return {"floor": "En düşük fiyat sınırınız", "ceiling": "En yüksek fiyat sınırınız"}.get(r.get("clamped"), "Sınırlar ve yuvarlama")


def heading(d: date, today: date, action: str, known: bool) -> str:
    """Ne yapılacağını söyleyen başlık; bugünkü fiyat bilinmiyorsa yalnız öneriyi duyurur."""
    if d == today:
        return f"Bu gece {DO[action]}" if known else "Bu gece için önerilen fiyat"
    return f"{long_date(d)}: {DO[action] if known else 'önerilen fiyat'}"


def now_text(own: float | None, suggested: float, action: str) -> str:
    """Büyük fiyatın altındaki satır. Fiyat korunuyorsa büyük yazılan şu anki fiyattır; öneri burada söylenir."""
    if own is None:  # dolu, kapalı ya da en az kalış şartı: hangisi olduğu bilinmez
        return "Satışta görünmüyor. Odanız varsa bu fiyat"
    if action != "hold":
        return f"Şu an {eur(own)}"
    return "Önerimiz de bu" if round(own) == round(suggested) else f"Önerimiz {eur(suggested)}, fark küçük"


def long_date(d: date) -> str:
    return f"{d.day} {MONTHS[d.month - 1]} {DAYS[d.weekday()]}"


def night(row: dict, today: date) -> dict:
    """Bir gecenin penceresi ve okunacak metinleri. c: pencerenin görünüşü (raise, hot, lower, shut ya da boş)."""
    d, own, act = row["date"], row["own"], row["action"]
    known = own is not None
    price = own if known and act == "hold" else row["suggested"]
    look = "shut" if not known else "hot" if act == "raise" and (row["change"] or 0) > MUCH else "" if act == "hold" else act
    when = long_date(d)
    now = now_text(own, row["suggested"], act)
    status = row["outcome"].status if row["outcome"] else ""
    return {
        "i": row["id"], "c": look, "d": f"{d.day} {SHORT[d.weekday()]}", "p": eur(price), "n": now,
        "h": heading(d, today, act, known),
        "y": row["headline"] or "", "g": "Yoğun gece" if (row["rationale"] or {}).get("busy") else CONFIDENCE.get(row["confidence"], "Düşük güven"), "o": "Karşılaştırma gecesi" if row.get("scenario") == "control" else OUTCOME.get(status, "Henüz gözlenmedi"),
        "l": f"{when}, {'önerilen ' if act != 'hold' or not known else ''}{eur(price)}. {now}",
        "m": price_sum(row["rationale"], row["suggested"]),
    }


def title(rows: list[dict]) -> str:
    seen = [r for r in rows[:FIRST] if r["own"] is not None]
    if not seen:
        return "Şu anki fiyatınız henüz gözlenmedi"
    change = sum(r["action"] in ("raise", "lower") for r in seen)
    n = min(FIRST, len(rows))
    if change == n > 1:
        return f"Önümüzdeki {n} gecenin hepsinde fiyat değişmeli"
    return f"{n} gecenin {change} tanesinde fiyat değişmeli" if change else f"Önümüzdeki {n} gecede fiyatınız uygun"


def build(rows: list[dict], today_row: dict | None, today: date | None = None) -> list[dict]:
    """Kategori başına ilk oda tipinin geceleri, ana oda önde. today_row: ilk pencere (bu gece satılmıyorsa sonraki ilk gece)."""
    if not today_row:
        return []
    rooms: dict[str, dict] = {}
    for r in rows:
        rt = r["room_type"]
        room = rooms.setdefault(rt.category, {"id": rt.id, "name": rt.raw_name, "rows": []})
        if room["id"] == rt.id:
            room["rows"].append(r)
    first = today_row["date"]
    today = today or first
    rows_of = {k: [x for x in r["rows"] if x["date"] >= first] for k, r in rooms.items()}
    # bu gece önerisi olmayan oda gösterilmez: ilk pencere her odada bugündür
    shown = sorted(({**r, "rows": rows_of[k]} for k, r in rooms.items() if rows_of[k] and rows_of[k][0]["date"] == first), key=lambda r: r["id"] != today_row["room_type"].id)
    return [{"name": r["name"], "title": title(r["rows"]), "nights": [night(x, today) for x in r["rows"]]} for r in shown]
