"""Telefon uygulamasının ekran verisi: sitedeki ekranların aynı cümleleri, uygulamanın kendi bileşenleriyle çizeceği biçimde.

Ana içerik ekrana özel alanlarda gider. Ayrıntı bölümleri birkaç hazır parçadan (yazı, rakam, satır, tablo, grafik…) kurulur;
uygulama her parçayı telefonun bileşenleriyle çizer. `to` alanları sitedeki adreslerdir, uygulama kendi ekranına çevirir."""
from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import CATEGORY_LABELS, Hotel, Notification, PriceSuggestion, Subscription
from app.services import analytics, legal, offers, panel, turkey_map
from app.services import hotel_type as hotel_types
from app.services.backtest import run_backtest
from app.services.demand import demand_level
from app.services.demand import parts as score_parts
from app.services.offers import BOARDS
from app.services.pricing import STRATEGY_LABEL
from app.services.seasonality import MONTHS_TR
from app.web import ago, fmt_date, fmt_eur, fmt_number, fmt_pct, rationale_drivers, unread_count

MAP_HALF, MAP_SIZE = (160, 135), (400, 340)  # telefondaki rakip haritası; ekrana genişliğince büyütülür


# --------------------------------------------------------------------------- parçalar
def text(s: str, kind: str = "p") -> dict:
    """kind: p (yazı), strong (vurgulu), note (küçük açıklama)."""
    return {"t": "text", "text": s, "kind": kind}


def facts(items: Iterable[tuple[str, str, str | None]]) -> dict:
    return {"t": "facts", "items": [{"label": a, "value": b, "foot": c} for a, b, c in items]}


def row(title: str, sub: str | None = None, value: str | None = None, note: str | None = None, badge: dict | None = None,
        to: str | None = None, strong: bool = False) -> dict:
    return {"title": title, "sub": sub, "value": value, "note": note, "badge": badge, "to": to, "strong": strong}


def rows(items: list[dict], empty: str | None = None) -> dict:
    return {"t": "rows", "items": items} if items or not empty else text(empty)


def table(head: list[str], body: list[list[str]]) -> dict:
    """İlk sütun ad, kalanı rakam; dar ekranda yana kayar."""
    return {"t": "table", "head": head, "rows": body}


def series(label: str, data: list, color: str, **extra) -> dict:
    return {"label": label, "data": data, "color": color, **extra}


def chart(kind: str, labels: list[str], unit: str, items: list[dict], alt: str, **extra) -> dict:
    """kind: line ya da bar. unit: eur, pct, score ya da boş."""
    return {"t": "chart", "kind": kind, "labels": labels, "unit": unit, "series": items, "alt": alt, **extra}


def link(label: str, to: str) -> dict:
    return {"t": "link", "label": label, "to": to}


def band(low: float, high: float, marks: list[dict], alt: str) -> dict:
    """Bir aralık ve üstündeki işaretler. marks: {at, label, main}."""
    return {"t": "band", "low": low, "high": high, "marks": marks, "alt": alt}


def section(key: str, title: str, hint: str | None, *blocks: dict | None) -> dict:
    return {"id": key, "title": title, "hint": hint, "blocks": [b for b in blocks if b]}


def badge(tone: str, icon: str, label: str) -> dict:
    """tone: good, info, warn, bad, hot, down ya da boş."""
    return {"tone": tone, "icon": icon, "text": label}


# --------------------------------------------------------------------------- rozetler (partials/ui.html ile aynı)
def confidence_badge(level: str | None, busy: Any = None) -> dict:
    if busy:
        return badge("hot", "up", "Yoğun gece")
    return {"high": badge("info", "check", "Yüksek güven"), "medium": badge("", "info", "Orta güven")}.get(level or "", badge("warn", "alert", "Düşük güven"))


OUTCOMES = {"applied": ("good", "check", "Uygulandı"), "partial": ("info", "activity", "Kısmen uygulandı"),
            "not_applied": ("warn", "alert", "Uygulanmadı"), "unobserved": ("", "info", "Henüz gözlenmedi")}


def outcome_badge(o, long: bool = False) -> dict:
    status = o.status if o else "unobserved"
    b = badge(*OUTCOMES[status])
    if long and o and status == "applied" and o.applied_at:
        b["text"] += f" · {fmt_date(o.applied_at, 'day')}"
    elif long and o and o.observed_price and status in ("partial", "not_applied"):
        b["text"] += f" · gözlenen {fmt_eur(o.observed_price)}"
    return b


def demand_badge(score: float | None) -> dict:
    if score is None:
        return badge("", "info", "—")
    return badge("hot" if score >= 70 else "info" if score >= 55 else "" if score >= 40 else "warn", "activity", f"{demand_level(score)} {fmt_number(score)}")


SUBSCRIPTION = {"active": ("good", "check", "Aktif"), "trial": ("info", "info", "Deneme"), "past_due": ("warn", "alert", "Ödeme gecikti"), "canceled": ("", "info", "İptal")}


def occ(v: float | None) -> str:
    return "—" if v is None else f"%{round(v * 100)}"


def action_sentence(counts: dict[str, int], hold: str, unseen: str) -> str:
    """'4 gün yükseltin, 2 gün indirin' ya da değişecek gün yoksa hazır cümle."""
    parts = [f"{counts[k]} gün {word}" for k, word in (("raise", "yükseltin"), ("lower", "indirin")) if counts[k]]
    return ", ".join(parts) or (hold if counts["hold"] else unseen)


# --------------------------------------------------------------------------- genel durum
def state(db: Session, user, hotel: Hotel) -> dict:
    scan = panel.last_scan(db)
    return {
        "user": {"name": user.full_name, "email": user.email},
        "hotel": {"name": hotel.name, "place": f"{hotel.district}, {hotel.province}" if hotel.district else hotel.province, "rooms": hotel.room_count},
        "demo": settings.is_demo, "unread": unread_count(db, hotel.id), "scan": fmt_date(scan, "clock") if scan else None,
        "support": settings.support_email or None,
    }


# --------------------------------------------------------------------------- bugün
def today(db: Session, hotel: Hotel) -> dict:
    v = panel.dashboard(db, hotel)
    data, tonight = v["data"], v["occ"]["tonight"]
    counts, k, c = data["action_counts"], data["kpi"], data["chart"]
    priced = counts["raise"] + counts["lower"] + counts["hold"]
    est, expected = tonight.get("own_est"), (data["today_row"] or {}).get("expected_occ")
    own_foot = None
    if est:
        own_foot = f"%{round(est.low * 100)} ile %{round(est.high * 100)} arası" + (", satışa kapalı" if est.closed else "")
    elif tonight.get("calendar"):
        own_foot = "oda takvimlerinizden"
    return {
        "rooms": [{"name": r["name"], "title": r["title"], "nights": [
            {"id": n["i"], "look": n["c"], "day": n["d"], "price": n["p"], "now": n["n"], "head": n["h"], "why": n["y"], "confidence": n["g"],
             "outcome": n["o"], "label": n["l"], "sum": n["m"]} for n in r["nights"]]} for r in v["rooms"]],
        "setup": bool(hotel.settings and not hotel.settings.onboarding_done),
        "ask_rooms": {"total": hotel.room_count} if v["ask_average"] else None,
        "focus": {
            "text": f"Önümüzdeki 30 günde {action_sentence(counts, '', '')}." if counts["raise"] or counts["lower"]
            else "Önümüzdeki 30 gün fiyatlarınız yerinde." if priced else "Şu anki fiyatınız henüz gözlenmedi.",
            "rows": [night_row(r) for r in data["focus"]],
            "empty": None if data["focus"] else {"title": "Fiyatlarınız yerinde", "text": "Önümüzdeki 3 haftada değişiklik gerektiren bir gün görünmüyor."} if priced
            else {"title": "Karşılaştırma için fiyatınız bekleniyor", "text": "Fiyatınız satış kanalında görüldüğünde hangi günleri değiştirmeniz gerektiği burada listelenir."},
        },
        "sections": [
            section("doluluk", "Doluluk: siz ve rakipleriniz", f"Bu gece siz {occ(tonight.get('own'))}, rakipler {occ(tonight.get('comp'))}",
                    facts([("Siz, bu gece", occ(tonight.get("own")), own_foot),
                           ("Rakipler, bu gece", occ(tonight.get("comp")), f"{tonight['comp_n']} rakibin ortası" if tonight.get("comp_n") else None),
                           ("Normalde beklenen", occ(expected), "geçmişinize göre" if expected is not None else "geçmişiniz biriktikçe hesaplanır")]),
                    chart("line", v["occ"]["labels"], "pct", [
                        series("Siz", v["occ"]["own"], "series-1"), series("Rakipler", v["occ"]["comp"], "series-3"),
                        series("Normalde beklenen", v["occ"]["expected"], "series-2", dash=True)], "Tahmini doluluk, siz ve rakipler", max=100),
                    text("Sizinki oda takvimlerinizden okunur; rakiplerinki satış kanalındaki açık oda sayısından tahmin edilir." if tonight.get("calendar")
                         else "Satış kanalındaki açık oda sayısından tahmin edilir; kesin değer değildir.", "note")),
            section("fiyatlar", "Önümüzdeki 60 günün fiyatları", f"Ortalama öneri {fmt_eur(k['sug_avg'])}, rakipler {fmt_eur(k['median_avg'])}",
                    chart("line", c["labels"], "eur", [
                        series("Önerilen", c["suggested"], "series-1", width=2.5), series("Şu anki fiyatınız", c["own"], "series-2", dash=True),
                        series("Rakiplerin ortası", c["median"], "series-3")], "Önerilen fiyat, mevcut fiyat ve rakip fiyatları",
                        band={"label": "Rakiplerin orta yarısı", "low": c["p25"], "high": c["p75"], "color": "series-3"})),
        ],
    }


def amount(value) -> str:
    """Forma yazılan sayı: virgüllü, boşsa boş."""
    return "" if value is None else f"{float(value):g}".replace(".", ",")


def night_row(r: dict) -> dict:
    """Listedeki bir gece: ne yapılacak, şu anki fiyat, öneri ve tek cümlelik neden."""
    known = r["own"] is not None
    why = r["headline"] or next((d["text"] for d in rationale_drivers(r["rationale"], 1, True)), None) or r["text"]
    status = r["outcome"].status if r["outcome"] else None
    return {"id": r["id"], "date": r["date"].isoformat(), "action": r["action"] if known else "none", "own": r["own"], "price": r["suggested"],
            "change": r["change"], "why": why, "outcome": outcome_badge(r["outcome"]) if known and status in ("applied", "partial") else None}


# --------------------------------------------------------------------------- öneriler
def suggestions(db: Session, hotel: Hotel, category: str | None, days: int, only_changes: bool) -> dict:
    cats = panel.categories(hotel)
    cat = category if category in cats else (cats[0] if cats else None)
    start = date.today()
    found = analytics.suggestion_rows(db, hotel, start, start + timedelta(days=days - 1), category=cat)
    counts = {a: sum(1 for r in found if r["action"] == a) for a in ("raise", "lower", "hold")}
    shown = [r for r in found if r["action"] in ("raise", "lower")] if only_changes else found
    return {
        "categories": [{"id": c, "name": CATEGORY_LABELS[c]} for c in cats], "category": cat, "days": days,
        "title": action_sentence(counts, "Fiyatlarınız yerinde", "Önerilen fiyatlar"),
        "sub": f"{counts['hold']} gün fiyatınız yerinde." if counts["hold"] and (counts["raise"] or counts["lower"]) else None,
        "rows": [night_row(r) for r in shown],
        "help": f"Fiyatınızı kendi sisteminizde değiştirmeniz yeterli. Her taramada satış kanalındaki fiyatınız öneriyle karşılaştırılır; "
                f"fark ±%{fmt_number(panel.tolerance(hotel))} içindeyse gün “Uygulandı” sayılır.",
    }


STEP_LABELS = {"Rakip medyanı": "Rakiplerin ortası", "Konumlama endeksi": "Fiyat konumunuz"}


def suggestion(db: Session, hotel: Hotel, s: PriceSuggestion) -> dict:
    v = panel.suggestion(db, hotel, s)
    r, own, occupancy, price, hold = v["r"], v["own_price"], v["occ"], float(s.suggested_price), v["action"] == "hold"
    floor, ceiling = float(s.price_floor or price), float(s.price_ceiling or price)
    named = sorted((c for c in v["comp_prices"] if c["price"]), key=lambda c: -c["price"])
    marks = ([{"at": float(own), "label": f"şu an {fmt_eur(own)}", "main": False}] if own and not hold else []) + [{"at": price, "label": f"öneri {fmt_eur(price)}", "main": True}]
    return {
        "id": s.id, "date": fmt_date(s.stay_date, "day"), "room": s.room_type.raw_name, "price": fmt_eur(own if own and hold else price), "now": v["now"],
        "head": v["heading"], "why": r.get("headline"), "drivers": rationale_drivers(r, 3, bool(r.get("headline"))),
        "badges": ([confidence_badge(r["confidence"], r.get("busy"))] if r.get("confidence") else []) + [outcome_badge(v["outcome"], True)],
        "sum": v["sums"],
        "range": {"title": f"Önerilebilecek aralık: {fmt_eur(floor)} – {fmt_eur(ceiling)}",
                  "band": band(floor, ceiling, marks, f"Öneri {fmt_eur(price)}, izin verilen aralık {fmt_eur(floor)} ile {fmt_eur(ceiling)} arası")},
        "facts": facts([("Doluluğunuz" if occupancy.get("calendar") else "Tahmini doluluğunuz", occ(occupancy.get("own")), "oda takvimlerinizden" if occupancy.get("calendar") else None)]
                       + ([("Bu tarihte beklenen", occ(r["expected_occ"]), None)] if r.get("expected_occ") is not None else [])
                       + [("Rakiplerin doluluğu", occ(occupancy.get("comp")), None)]),
        "sections": [
            section("fiyat", "Fiyat nasıl oluştu?", _price_from(r, price),
                    {"t": "steps", "items": [{"label": STEP_LABELS.get(st["label"], st["label"]), "kind": st["kind"], "left": st["left"], "width": st["width"], "up": st["delta"] > 0,
                                              "value": (("+" if st["delta"] > 0 else "") + fmt_eur(st["delta"])) if st["kind"] == "delta" else fmt_eur(st["end"])} for st in v["steps"]]},
                    text(f"Öneri {fmt_eur(floor)} ile {fmt_eur(ceiling)} sınırları içinde tutuldu. Strateji: {STRATEGY_LABEL.get(r.get('strategy'), r.get('strategy') or '—')}.", "note")),
            section("rakipler", "Bu tarihte rakip fiyatları", f"{len(named)} rakip, ortası {fmt_eur(r.get('comp_median'))}" if named else "Fiyat gözlenmedi",
                    rows([row(c["name"], _rival_note(c), fmt_eur(c["price"])) for c in named]
                         + [row("Önerilen fiyatınız", None, fmt_eur(price), strong=True)]
                         + [row(c["name"], None, "Kapalı" if c["closed"] else "Bu tipte oda yok") for c in v["comp_prices"] if not c["price"]])),
            section("veriler", "Hesaplamada kullanılan veriler", r.get("season_label"), text(r["text"]) if r.get("text") else None, rows(_inputs(s, r, v))),
            *([section("gecmis", "Önerinin geçmişi", f"{len(v['history'])} hesaplama",
                       chart("line", [h.created_at.date().isoformat() for h in v["history"]], "eur", [series("Öneri", [float(h.suggested_price) for h in v["history"]], "series-1", points=True)], "Önerinin geçmişi"),
                       table(["Hesaplama", "Öneri", "En düşük", "En yüksek"],
                             [[fmt_date(h.created_at, "datetime"), fmt_eur(h.suggested_price), fmt_eur(h.price_floor), fmt_eur(h.price_ceiling)] for h in reversed(v["history"])]))] if len(v["history"]) > 1 else []),
        ],
    }


def _price_from(r: dict, price: float) -> str:
    """Önerinin başladığı fiyat: otelin kendi fiyatından başlayan kuralda o, değilse rakipler."""
    base, what = (r["calendar"]["base"], "kendi fiyatınızdan") if r.get("calendar") else (r.get("comp_median"), "rakip fiyatından")
    return f"{fmt_eur(base)} {what} {fmt_eur(price)} öneriye"


def _rival_note(c: dict) -> str | None:
    bits = [f"{BOARDS[c['board']]} {fmt_eur(c['raw'])}" if c["raw"] else BOARDS[c["board"]]] if c["board"] else []
    if c["available"] is not None:
        bits.append(f"kalan {c['available']} oda")
    return ", ".join(bits) or None


def _inputs(s: PriceSuggestion, r: dict, v: dict) -> list[dict]:
    """Öneri ayrıntısındaki "Hesaplamada kullanılan veriler" satırları."""
    b, room, comp, o = r.get("board"), r.get("room"), r.get("demand_components") or {}, v["outcome"]
    out = [row("Rakip sayısı", f"{r['comp_closed']} rakipte oda kapalı" if r.get("comp_closed") else None, fmt_number(r.get("comp_count")))]
    if b:
        said = [f"Sizinki {BOARDS[b['own']]}. {b.get('same', 0)} rakip aynı"]
        said += [f"{b['converted']} rakibin fiyatı buna çevrildi"] if b.get("converted") else []
        said += [f"{b['different']} rakip farklı"] if b.get("different") else []
        said += [f"{b['unknown']} rakibinki bilinmiyor"] if b.get("unknown") else []
        said += [f"{b['left_out']} rakip {'her şey dahil satmadığı' if b['own'] == 'all' else 'her şey dahil sattığı'} için kıyasa alınmadı"] if b.get("left_out") else []
        out.append(row("Fiyatın kapsamı", ", ".join(said) + "."))
    if room:
        base = f" ({room['base']})" if room.get("base") and room["base"] != "En ucuz oda" else ""
        out.append(row("Oda farkı", f"En ucuz odanızdan{base} %{round((room['ratio'] - 1) * 100)} pahalı. Öneri, en ucuz oda için hesaplanıp bu farkla çarpılır"
                       + ("; bu odanın fiyatı her gece ayrıca izlenmiyor." if room.get("read") else ".")))
    out += [
        row("Rakip fiyatlarının dağılımı", f"En ucuz çeyrek {fmt_eur(r.get('comp_p25'))}, orta {fmt_eur(r.get('comp_median'))}, en pahalı çeyrek {fmt_eur(r.get('comp_p75'))}, en pahalı onda bir {fmt_eur(r.get('comp_p90'))}"),
        row("Rakip fiyatı, son 7 gün", None, fmt_pct(r.get("comp_median_change_7d_pct"), 1, True)),
        row("Fiyat konumunuz", "1,00 rakiplerle aynı", fmt_number(r.get("position_index") or 1, 2)),
        row("Talep", None, demand_badge(r.get("demand_score"))["text"]),
        row("Sezon katsayısı", None, fmt_number(r.get("season_coef"), 2)),
        row("Rakiplerde kalan oda sinyali", "−1 ile +1 arası", fmt_number(r.get("inventory_pressure"), 2)),
        row("Rakiplerin tahmini doluluğu", None, occ(v["occ"].get("comp"))),
    ]
    if comp.get("events"):
        out.append(row("Etkinlikler", ", ".join(comp["events"])))
    if comp.get("holiday"):
        out.append(row("Tatil", comp["holiday"]))
    if r.get("demand_rooms"):
        out.append(row("Beklenen talep", "Satılanlar dahil, bugünkü fiyat düzeyinizde" + (f"; takvimde {r.get('rooms')} oda bağlı" if v["occ"].get("calendar") else ""), f"{fmt_number(r['demand_rooms'])} oda"))
    if r.get("level_factor"):
        out.append(row("Satışınızdan öğrenilen düzey", "1,00 düzeyiniz doğru", fmt_number(r["level_factor"], 2)))
    if r.get("trial_pct"):
        out.append(row("Fiyat denemesi", "Kurayla; misafirin tepkisi ölçülüyor", fmt_pct(r["trial_pct"], 1, True)))
    if n := r.get("calendar"):
        near = f"; puanı benzeyen otellere göre {fmt_pct(n['gap_pct'], 0, True)}" if n.get("gap_pct") is not None else ""
        if n.get("calendar", True):
            full, seen = n["all"]
            out.append(row("Takviminiz", f"Son {seen} gecenin {full} tanesinde {'bu oda tipi' if n['by_type'] else 'bağlı odalarınızın hepsi'} doldu{near}"))
        else:
            out.append(row("Ortalama doluluğunuz", (f"%{n['average']}" if n.get("average") is not None else "Girilmedi") + near))
    out += [row("Toplam ayarlama", None, fmt_pct((r.get("adjustments_pct") or {}).get("total"), 1, True)),
            row("Tahmini üst sınır", r.get("wtp_note"), fmt_eur(r.get("wtp_upper_estimate")))]
    if o and o.revpar_index is not None:
        out.append(row("Rakiplere göre gelir (RevPAR endeksi)", None, fmt_number(o.revpar_index, 2)))
    return [*out, row("Hesaplandığı gün", f"Konaklamaya {r.get('lead_days')} gün kala (model {s.model_version})", fmt_date(r.get("as_of")))]


# --------------------------------------------------------------------------- pazar
def market(db: Session, hotel: Hotel, days: int) -> dict:
    """Gece gece rakip fiyatları: her gece ucuzdan pahalıya sıralı liste, otel de listede."""
    start = date.today()
    grid = analytics.market_grid(db, hotel, "standard", start, start + timedelta(days=days - 1))
    me, others = next((r for r in grid["rows"] if r["is_self"]), None), [r for r in grid["rows"] if not r["is_self"]]
    nights = []
    for i, d in enumerate(grid["dates"]):
        own = me["cells"][i]["price"] if me else None
        cells = [(r, r["cells"][i]) for r in others]
        priced = [c["price"] for _, c in cells if c["price"]]
        nights.append({
            "date": d.isoformat(), "head": _lineup(d, start, own, priced), "own": own, "median": grid["median"][i],
            "rivals": sorted(({"name": r["hotel"].name, "price": c["price"], "available": c["available"], "closed": c["closed"], "converted": r["converted"],
                               "week": c["change"] if c["change"] is not None and abs(c["change"]) >= 1 else None,
                               "diff": round((c["price"] / own - 1) * 100) if c["price"] and own else None} for r, c in cells), key=lambda x: (x["price"] is None, x["price"] or 0)),
        })
    note = None
    if grid["converted"]:
        note = "Kahvaltısız satıyor; kahvaltı farkı eklendi." if grid["board"] == "breakfast" else "Kahvaltı dahil satıyor; kahvaltı farkı düşüldü."
    return {"days": days, "nights": nights, "converted_note": note,
            "available_note": "Kalan oda azalması satış kanıtı değildir; oda kapatılmış ya da başka kanaldan satılmış olabilir.",
            "sections": [section("grafik", "Grafikte görün", "Sizin fiyatınız ve rakiplerin ortası",
                                 chart("line", [d.isoformat() for d in grid["dates"]], "eur", [series("Rakiplerin ortası", grid["median"], "series-3"), series("Şu anki fiyatınız", grid["own"], "series-2", dash=True)],
                                       "Fiyatınız ve rakiplerin ortası", band={"label": "Rakiplerin orta yarısı", "low": grid["p25"], "high": grid["p75"], "color": "series-3"}),
                                 text("Fiyatlar satış kanalında bugün görünen fiyatlardır ve avroya çevrilmiştir.", "note"))]}


def _lineup(d: date, start: date, own: float | None, prices: list[float]) -> str:
    when = "Bu gece" if d == start else f"{fmt_date(d, 'day')} gecesi"
    if not prices:
        return f"{when} rakiplerin fiyatı görülmedi"
    if own is None:
        return f"{when} rakipler {fmt_eur(min(prices))} ile {fmt_eur(max(prices))} arasında"
    over, under = sum(p > own for p in prices), sum(p < own for p in prices)
    if not over and not under:
        return f"{when} rakiplerle aynı fiyattasınız"
    if not under:
        return f"{when} en ucuz sizsiniz"
    if not over:
        return f"{when} en pahalı sizsiniz"
    return f"{when} {over} rakip sizden pahalı, {under} rakip sizden ucuz"


def rivals(db: Session, hotel: Hotel) -> dict:
    v = panel.rivals(db, hotel)
    same, avg, comps, accuracy = v["same"], v["avg"], v["comps"], v["accuracy"]

    def about(c) -> str:
        h, bits = c.competitor, [f"{fmt_number(c.distance_km, 1)} km"]
        bits += [hotel_types.label(h).lower()] if hotel_types.type_of(h)[1] else []
        bits += [f"{h.star_rating} yıldız"] if h.star_rating else []
        return ", ".join(bits + ([BOARDS[same.boards[h.id]]] if h.id in same.boards else []))

    def score(c, key: str) -> str:
        p = c.components if c.components and "distance" in c.components else {}
        return fmt_number(p[key] * 100) if key in p else "—"

    note = f"Fiyat, önümüzdeki 14 günün standart oda ortalamasıdır. Sizinki {fmt_eur(avg.get(hotel.id))}" + (f", {BOARDS[same.own]}." if same.own else ".")
    note += f" {len(same.factor)} rakibin fiyatı aynı koşula çevrildi." if same.factor else ""
    prices, area = v["room_prices"], analytics.rival_map(hotel, comps, MAP_HALF, MAP_SIZE)
    out = {
        "title": f"{len(comps)} rakip",
        "rivals": [{"id": c.competitor_hotel_id, "rank": c.rank, "name": c.competitor.name, "about": about(c), "manual": c.is_manual,
                    "price": avg[c.competitor_hotel_id] * same.factor.get(c.competitor_hotel_id, 1) if avg.get(c.competitor_hotel_id) else None,
                    "raw": f"{BOARDS[same.boards[c.competitor_hotel_id]]} {fmt_eur(avg[c.competitor_hotel_id])}" if c.competitor_hotel_id in same.factor and avg.get(c.competitor_hotel_id) else None,
                    "state": "Onaylı" if c.feedback == "confirmed" else "Siz eklediniz" if c.is_manual else None} for c in comps],
        "note": note, "needs_board": not same.own and not same.factor, "used": len(comps), "max": v["max_comp"], "radius": round(v["radius"]),
        "candidates": [{"id": c.hotel.id, "name": c.hotel.name, "km": round(c.distance_km, 1)} for c in v["candidates"]],
        "map": {k: area[k] for k in ("points", "labels", "rings", "w", "h", "scale")} if area else None,
        "sections": [],
    }
    if prices:
        def cells(items) -> list[str]:
            return [fmt_eur(c["price"]) if c else "—" for c in items]

        out["sections"].append(section(
            "odalar", "Oda tipine göre fiyatlar", f"{BOARDS[same.own]} karşılığı" if same.own else "Önümüzdeki 14 gün",
            table(["Otel", *prices["cats"]], [["Siz", *cells(prices["own"])], ["Rakiplerin ortası", *[fmt_eur(m) for m in prices["mid"]]], *[[r["hotel"].name, *cells(r["cells"])] for r in prices["rows"]]]),
            text("Odalar adına göre değil, kişi sayısına ve otelin kendi en ucuz odasına göre fiyatına bakılarak eşleşir. Bu tablo bilgi içindir, önerileri değiştirmez.", "note")))
    rated = f": değerlendirdiğiniz {accuracy['rated']} rakipten {accuracy['confirmed']} tanesini onayladınız" if accuracy["rated"] else ""
    out["sections"].append(section(
        "neden", "Bu oteller neden seçildi?", "Benzerlik puanları",
        text(f"Puan; mesafe, otel tipi, yıldız, oda tipleri ve fiyat düzeyine göre 100 üzerinden hesaplanır. Onay ve çıkarma kararlarınız bir sonraki hesaplamada kullanılır{rated}."),
        table(["Otel", "Benzerlik", "Mesafe", "Otel tipi", "Yıldız", "Oda", "Fiyat"],
              [[c.competitor.name, fmt_number(float(c.similarity_score) * 100) if c.similarity_score is not None else "—", *(score(c, k) for k in ("distance", "type", "star", "room_types", "price_band"))] for c in comps])))
    return out


def rival_map_svg(db: Session, hotel: Hotel) -> bytes | None:
    """Rakip haritasının zemini (gzip'li SVG); işaretleri ve yazıları uygulama çizer."""
    area = analytics.rival_map(hotel, panel.competitor_rows(db, hotel), MAP_HALF, MAP_SIZE)
    return turkey_map.picture(float(hotel.lat), float(hotel.lng), area["scale"], *MAP_SIZE, "gun") if area else None


def demand(db: Session, hotel: Hotel) -> dict:
    v = panel.demand(db, hotel)
    today_, dm, season = date.today(), v["dm"], v["season"]
    split = [score_parts(s.flight_score, s.event_score, s.holiday_score) if (s := dm.get(d)) else (None, None, None) for d in v["days"]]

    def column(i: int) -> list:
        return [None if p[i] is None else round(p[i], 1) for p in split]

    def day(d: date) -> dict:
        s = dm.get(d)
        extra = (s.components or {}) if s else {}
        return {"date": d.isoformat(), "score": round(float(s.demand_score)) if s else None, "events": extra.get("events") or [], "holiday": extra.get("holiday")}

    return {
        "place": hotel.province, "days": [day(d) for d in v["days"] if d >= today_],
        "peaks": [{"date": d.isoformat(), "why": ", ".join((s.components or {}).get("events") or []) or (s.components or {}).get("holiday") or "Uçuş ve arama ilgisi",
                   "badge": demand_badge(float(s.demand_score))} for d, s in v["peaks"]],
        "sections": [
            section("etkinlikler", "Etkinlikler", f"{len(v['events'])} etkinlik, önümüzdeki 4 ay" if v["events"] else "Yaklaşan etkinlik yok",
                    rows([row(e.name, fmt_date(e.start_date) + (f" – {fmt_date(e.end_date)}" if e.end_date != e.start_date else "") + (f", {e.district}" if e.district else ""),
                              badge=badge("hot" if e.impact >= 60 else "", "calendar", "Etkisi yüksek" if e.impact >= 60 else "Etkisi orta" if e.impact >= 30 else "Etkisi düşük")) for e in v["events"]], "Yaklaşan etkinlik yok.")),
            section("tatiller", "Resmi tatiller", f"{len(v['holidays'])} gün, önümüzdeki 6 ay" if v["holidays"] else "Tatil yok",
                    rows([row(n, fmt_date(d, "day")) for d, n in v["holidays"]], "Tatil yok."), text("Dini bayram tarihleri yaklaşık olarak işlenmiştir.", "note")),
            section("hesap", "Talep neye göre hesaplanıyor?", "Uçuş, etkinlik ve tatil",
                    text("50, yılın bu zamanı için normal taleptir. Uçuş bileti fiyatları ve internette arama ilgisi temel puanı verir; etkinlik ve tatil geceleri üstüne ekler. 55 ve üzeri yüksek taleptir."),
                    chart("bar", [d.isoformat() for d in v["days"]], "score", [series("Uçuş ve arama", column(0), "series-1"), series("Etkinlik", column(1), "series-2"), series("Tatil", column(2), "series-3")],
                          "Talep puanının bileşenleri", max=100, threshold={"value": 55, "label": "Yüksek talep (55)"})),
            section("sezon", "Aylara göre sezon", "Yılın hangi ayları güçlü?", text("1,00 yıllık ortalamadır. Veri biriktikçe kendi gözlemlerimizin ağırlığı artar."),
                    chart("line", list(MONTHS_TR), "", [series("Kullanılan katsayı", season["coef"], "series-1", points=True), series("Bölgenin bilinen sezonu", season["prior"], "series-3", dash=True)], "Sezon katsayısı")),
        ],
    }


# --------------------------------------------------------------------------- sonuçlar
def performance(db: Session, hotel: Hotel) -> dict:
    v = panel.performance(db, hotel)
    out, roi, up, tol = v["outcome"], v["roi"], v["uptake"], fmt_number(v["tolerance"])
    answer = _effect(v)
    sections = []
    ia, io = out["index_applied"], out["index_other"]
    if ia is not None or io is not None:
        sections.append(section(
            "kiyas", "Uyguladığınız günler, uygulamadığınız günler", f"{fmt_number(out['n_applied'])} gün uygulandı, {fmt_number(out['n_other'])} gün uygulanmadı",
            facts([("Uyguladığınız", fmt_number(ia, 2), f"{fmt_number(out['n_applied'])} gün, rakiplere göre gelir"), ("Uygulamadığınız", fmt_number(io, 2), f"{fmt_number(out['n_other'])} gün, rakiplere göre gelir"),
                   ("Uygulanan öneri", fmt_pct(out["applied_rate"], 0), f"{fmt_number(out['observed'])} günde fiyatınız gözlendi")]),
            text("1,00 rakiplerle aynı; üzeri rakiplerden iyi demektir (oda başına gelir).", "note"),
            text("Bu kıyas etki ölçümü değildir: hangi günlerde uyguladığınızı siz seçersiniz, o günlerin talebi de farklı olabilir.", "note")))
    if c := v["calendar_impact"]:
        sections.append(section("takvim", "Takvimdeki karşılığı", f"{fmt_number(c['raise_nights'] + c['lowered_nights'])} gece kapandı",
                                facts([("Zam önerisiyle kapanan geceler", fmt_number(c["raise_nights"]), f"uygulanan fiyat farkı (tahmini): {fmt_eur(c['raise_diff_eur'])}"), ("İndirim sonrası kapanan geceler", fmt_number(c["lowered_nights"]), None)]),
                                text("iCal takvimine göre, öneriyi uyguladıktan sonra kapanan geceler. Kapanma satış kanıtı değildir; fark öneriden kaynaklandığını göstermez.", "note")))
    d = (roi.details or {}).get("did") if roi else None
    if d:
        def line(label: str, key: str, money: bool) -> list[str]:
            x = d[key]
            return [label, *(fmt_eur(x[k], 1) if money else fmt_pct(x[k] * 100, 1, True) for k in ("subscriber_change", "control_change", "did"))]

        weeks, significant = roi.details["series"], roi.details["significant"]
        sections.append(section(
            "benzer", "Benzer otellerle karşılaştırma", "Fark anlamlı" if significant else "Henüz anlamlı bir fark yok",
            text(f"Abonelik öncesi ve sonrası değişiminiz, abone olmayan {roi.control_group_size} benzer otelin değişimiyle karşılaştırılır." + ("" if significant else " Şu anki fark, otellerin doğal oynaklığından ayırt edilemiyor.")),
            chart("line", [w["week"] for w in weeks], "eur", [series("Oteliniz", [w["subscriber"] for w in weeks], "series-1", points=True), series("Benzer oteller", [w["control"] for w in weeks], "series-3", dash=True)], "Oda başına tahmini gelir"),
            table(["Ölçüt (tahmini)", "Sizde", "Benzer otellerde", "Fark"], [line("Ortalama fiyat", "adr", True), line("Doluluk", "occ", False), line("Oda başına gelir", "revpar", True)]),
            text(f"Öncesi {fmt_date(roi.details['pre'][0])} – {fmt_date(roi.details['pre'][1])}, sonrası {fmt_date(roi.period_start)} – {fmt_date(roi.period_end)}. "
                 f"Tahmini toplam fark {fmt_eur(roi.estimated_revenue_delta)} ({hotel.room_count or 20} oda ve {roi.details['post_days']} gün varsayımıyla).", "note")))
    else:
        sections.append(section("benzer", "Benzer otellerle karşılaştırma", "Henüz tahmin yok", text("Abonelik sonrası en az 7 günlük veri ve bölgede benzer oteller gerekiyor.")))
    sections.append(section(
        "yakinlik", "Fiyatınız önerilere ne kadar yakın?", f"Son 90 günde gözlemlerin {fmt_pct(up['rate'], 0)} kadarı yakın" if up["rate"] is not None else "Henüz veri yok",
        text(f"Satış kanalında gözlenen {fmt_number(up['total'])} fiyatınızdan {fmt_number(up['within'])} tanesi önerinin ±%{tol} yakınındaydı. "
             f"Günlerde: {fmt_number(out['counts']['applied'])} uygulandı, {fmt_number(out['counts']['partial'])} kısmen, {fmt_number(out['counts']['not_applied'])} uygulanmadı."),
        chart("bar", [w["week"] for w in up["weekly"]], "pct", [series("Öneriye yakın", [w["rate"] for w in up["weekly"]], "series-1")], "Haftalık uyum oranı", max=100) if up["weekly"] else None))
    sections.append(section(
        "gozlemler", "Son gözlemler", f"{len(v['recent'])} kayıt",
        rows([row(fmt_date(a.stay_date, "day"), f"{name}, {fmt_date(a.observed_at, 'datetime')}", fmt_eur(a.observed_price), f"öneri {fmt_eur(v['sugg_prices'].get(a.suggestion_id))}",
                  badge("good", "check", "Yakın") if a.within_tolerance else badge("", "info", "Uzak")) for a, name in v["recent"]], "Henüz gözlem yok.")))
    sections.append(section(
        "nasil", "Bu rakamlar nasıl hesaplanıyor?", None,
        text("İlk iki ay sekiz haftada bir, sonra on altı haftada bir, hafta içi ve hafta sonu için ayrı ayrı kurayla seçilen karşılaştırma gecelerinde kendi fiyatınızda kalırsınız. Öneri verilen gecelerin oda başına geliri bunlarla kıyaslanır. "
             "Geceleri kura seçtiği için aradaki fark talepten değil öneriden gelir; tesadüfün payı da aralıkla gösterilir. Uygulamadığınız öneriler de hesaba katılır."),
        text("Sistem, satış kanalındaki fiyatınızı her taramada öneriyle karşılaştırır; bir işaretleme yapmanız gerekmez. Eşleşme tesadüf de olabilir."),
        text("Oda başına gelir, gözlenen fiyatınız ile kalan odadan tahmin edilen doluluğun çarpımıdır; sizin değeriniz rakiplerinkine bölünür."),
        text("Sistem bu sonuçlara bakarak öneri ağırlıklarını haftalık olarak ayarlar.")))
    return {**answer, "note": "Buradaki rakamlar tahminidir; kesin gelir iddiası değildir.", "sections": sections}


def _effect(v: dict) -> dict:
    """Etki ekranının cevabı: ölçülmüş etki, süren ölçüm ya da ölçüm için gereken."""
    ready, measured = v["ready"], v["measured"]
    m = measured.details if measured and ready["on"] and ready["measuring"] else None
    if m and m.get("status") == "ok":
        effect = m["effect_pct"]
        answer = ("Önerilerin etkisi henüz tesadüften ayırt edilemiyor" if not m["significant"]
                  else f"Öneri verilen gecelerde oda başına geliriniz tahmini {fmt_pct(abs(effect), 0)} daha {'yüksek' if effect > 0 else 'düşük'}")
        o = m.get("occ")
        return {"answer": answer, "badge": confidence_badge(measured.confidence) if m["significant"] else None, "blocks": [
            band(m["low_pct"], m["high_pct"], [{"at": 0, "label": "fark yok", "main": False}, {"at": effect, "label": f"tahmini {fmt_pct(effect, 1, True)}", "main": True}],
                 f"Tahmini etki {fmt_pct(effect, 1, True)}, gerçek etki büyük olasılıkla {fmt_pct(m['low_pct'], 1, True)} ile {fmt_pct(m['high_pct'], 1, True)} arasında"),
            facts(([("Doluluk", fmt_pct(o["suggested_pct"], 0), f"karşılaştırma gecelerinde {fmt_pct(o['control_pct'], 0)}" + ("" if o["significant"] else "; fark henüz tesadüften ayırt edilemiyor"))] if o else [])
                  + [("Olası aralık", f"{fmt_pct(m['low_pct'], 0, True)} ile {fmt_pct(m['high_pct'], 0, True)}", "on ölçümün dokuzunda gerçek etki bu aralıktadır"),
                     ("Öneri verilen", f"{fmt_number(m['n_suggested'])} gece", None), ("Karşılaştırma", f"{fmt_number(m['n_control'])} gece", "kendi fiyatınızda kaldınız")]),
            text(f"Kurayla seçilen karşılaştırma gecelerinde değişiklik önerilmez; öneri verilen geceler onlarla kıyaslanır. Gelir, takvimde kapanan gecenin o günkü fiyatından tahmin edilir. "
                 f"{fmt_date(measured.period_start)} – {fmt_date(measured.period_end)}.", "note")]}
    if ready["on"] and ready["measuring"]:
        done, need = (m["n_control"], m["need"]) if m else (0, v["need_nights"])
        return {"badge": None, "answer": f"Ölçüm sürüyor: {need} karşılaştırma gecesinden {done} tanesi tamam" if done < need else "Ölçüm sürüyor: sıradaki karşılaştırma geceleri bekleniyor",
                "blocks": [text("Kurayla seçilen gecelerde kendi fiyatınızda kalırsınız. Bu geceler yeterince birikince önerilerin oda başına gelirinize etkisi burada görünür; genellikle iki ay sürer.")]}
    if ready["on"]:
        return {"badge": None, "answer": "Etki ölçülmüyor: karşılaştırma geceleri kapalı", "blocks": [
            text("Açtığınızda bazı gecelerde kendi fiyatınızda kalırsınız ve önerilerin etkisi bu gecelerle kıyaslanarak ölçülür."), link("Ayarlardan açın", "/panel/ayarlar#takvimler")]}
    return {"badge": None, "answer": "Etkiyi ölçmek için oda takvimlerinizi bağlayın", "blocks": [
        text(f"Satışınızı görmeden önerilerin işe yarayıp yaramadığı ölçülemez. Her odanın iCal bağlantısını eklediğinizde hem etki ölçülür hem öneriler kendi satışınızdan öğrenir. En az {ready['need']} oda gerekiyor."),
        link("Takvimleri bağlayın", "/panel/ayarlar#takvimler")]}


def backtest(db: Session, hotel: Hotel, days: int, lead: int) -> dict:
    cats = panel.categories(hotel)
    res = run_backtest(db, hotel, days=days, lead=lead, category="standard" if "standard" in cats or not cats else cats[0])
    sm, found = res["summary"], res["rows"]
    out = {"days": days, "lead": lead, "note": "Önerileri geçmiş günlerde, yalnızca o gün bilinen veriyle sınar."}
    if not sm:
        return {**out, "answer": "Test için yeterli veri yok", "blocks": [text("Seçilen dönemde rakip ve kendi fiyat gözlemleri bulunamadı.")], "sections": []}
    gain = sm.get("improvement_vs_naive_pct")
    hint = None if gain is None else "Rakipleri kopyalamakla aynı" if abs(gain) < .05 else f"Rakipleri kopyalamaktan {fmt_number(abs(gain), 1)} puan {'daha iyi' if gain > 0 else 'daha kötü'}"
    return {**out, "answer": f"{lead} gün önceki öneri, gerçekleşen piyasa fiyatından ortalama {fmt_pct(sm['mape_suggestion'])} saptı",
            "blocks": [chart("line", [str(r["stay_date"]) for r in found], "eur", [series("Öneri", [r["suggested"] for r in found], "series-1", width=2.5), series("Gerçekleşen piyasa", [r["market_final"] for r in found], "series-3"),
                                                                                  series("Sizin fiyatınız", [r["own_final"] for r in found], "series-2", dash=True)], "Öneri ve gerçekleşen piyasa")],
            "sections": [
                section("isabet", "Öneri ne kadar isabetliydi?", hint, facts([
                    ("Önerinin sapması", fmt_pct(sm["mape_suggestion"]), "ne kadar düşükse o kadar iyi"), ("Rakiplerin ortasını kopyalasaydınız", fmt_pct(sm["mape_naive"]), "kıyas yöntemi"),
                    ("Yönü bildi", fmt_pct(sm["direction_hit_rate"], 0), f"piyasanın hareket ettiği {sm['direction_n']} günde"), ("Sınırlar içinde kaldı", fmt_pct(sm["band_hit_rate"], 0), "en düşük ile en yüksek öneri arası")]),
                    text(f"{res['room_type']}, {fmt_date(res['period'][0])} – {fmt_date(res['period'][1])}. Gerçekleşen piyasa: konaklamadan bir gün önceki rakip ortası, sizin fiyat konumunuza göre ölçeklenmiş.", "note")),
                section("gunler", "Gün gün sonuçlar", f"{len(found)} gün", table(["Konaklama", "O gün piyasa", "Öneri", "Gerçekleşen", "Sapma"], [
                    [fmt_date(r["stay_date"], "day"), fmt_eur(r["market_asof"]), fmt_eur(r["suggested"]), fmt_eur(r["market_final"]), fmt_pct((r["suggested"] - r["market_final"]) / r["market_final"] * 100, 1, True)] for r in found]))]}


REPORTS = [
    {"title": "Fiyat önerileri", "text": "Her gün ve oda için şu anki fiyat, öneri ve nedeni", "files": [{"label": f"{n} gün", "name": f"oneriler-{n}-gun.csv"} for n in (30, 60, 90)]},
    {"title": "Rakip fiyatları", "text": "Rakiplerinizin önümüzdeki 30 günü", "files": [{"label": "30 gün", "name": "rakip-fiyatlari.csv"}]},
    {"title": "Öneriye uyum", "text": "Gözlenen her fiyatınız ve o andaki öneri", "files": [{"label": "Tümü", "name": "oneriye-uyum.csv"}]},
]


def report(db: Session, hotel: Hotel, name: str) -> str | None:
    if name == "rakip-fiyatlari.csv":
        return panel.market_csv(db, hotel, "standard", 30)
    if name == "oneriye-uyum.csv":
        return panel.uptake_csv(db, hotel)
    return next((panel.suggestions_csv(db, hotel, n) for n in (30, 60, 90) if name == f"oneriler-{n}-gun.csv"), None)


# --------------------------------------------------------------------------- ayarlar
def options(labels: dict[str, str], capitalize: bool = False) -> list[dict]:
    return [{"id": k, "name": v[:1].upper() + v[1:] if capitalize else v} for k, v in labels.items()]


def settings_form(db: Session, hotel: Hotel) -> dict:
    v = panel.settings_state(db, hotel)
    hs, ready = v["hs"], v["ready"]

    found = BOARDS[v["board_found"]] if v["board_found"] else "henüz bilinmiyor"
    avg = ready["average"]
    if ready["on"]:
        learning = ("Öneriler kendi satışınızdan öğreniyor.", f"Takvimlerden {ready['rooms']} odanızın satışı izleniyor.")
    elif ready["shares"]:
        learning = ("Öneriler dolan gecelerinize bakıyor.", "İndirim ancak benzer geceleriniz dolmuyorsa ve rakipler de ucuzladıysa ya da siz benzer otellerden pahalıysanız önerilir. "
                    f"Kendi satışınızdan öğrenmesi için en az {ready['need']} odanın takvimi tek tek bağlanmalı, şu an {ready['rooms']} oda bağlı.")
    else:
        learning = ("Takvim bağlarsanız öneriler dolan gecelerinizi de görür.", "Bağlı değilken öneriler yazdığınız ortalama doluluğa dayanır.")
    return {
        "values": {"strategy": hs.strategy, "min_price_eur": amount(hs.min_price_eur), "max_price_eur": amount(hs.max_price_eur), "room_cost_eur": amount(v["room_cost"]),
                   "floor_below_p25_pct": amount(hs.floor_below_p25_pct), "ceiling_margin_pct": amount(hs.ceiling_margin_pct), "tolerance_pct": amount(hs.tolerance_pct),
                   "room_count": str(hotel.room_count or ""), "star_rating": str(hotel.star_rating or ""), "hotel_type": hotel.hotel_type or "auto", "board": v["board"] or "auto"},
        "strategies": [{"id": k, "name": name, "text": {"conservative": "Küçük değişiklikler; rakiplere yakın kalır.", "balanced": "Talebe ölçülü tepki verir. Çoğu otel için uygun.",
                                                        "aggressive": "Talep değiştiğinde daha büyük adımlar atar."}[k]} for k, name in STRATEGY_LABEL.items()],
        "hotel_types": [{"id": "auto", "name": f"Otomatik ({hotel_types.LABELS[hotel_types.guess(hotel)[0]].lower()})"}, *options(hotel_types.LABELS)],
        "boards": [{"id": "auto", "name": f"Otomatik ({found})"}, *options(BOARDS, True)],
        "room_types": [{"id": str(r.id), "name": r.raw_name} for r in v["room_list"]],
        "calendars": [{"id": f.id, "label": f.label + (" (oda tipi)" if f.room and f.room.whole else ""), "units": f.units, "error": f.error, "text": f.error or f"{len(f.busy or {})} dolu gece, {fmt_date(f.synced_at, 'datetime')}"} for f in v["feeds"]],
        "learning": {"title": learning[0], "text": learning[1]}, "measuring": ready["measuring"] if ready["on"] else None,
        "average": None if ready["shares"] else {"rooms": avg["rooms"] if avg and ready["average_fresh"] else None, "total": hotel.room_count,
                                              "text": (f"Yaklaşık {avg['rooms']} oda" if ready["average_fresh"] else "Yenilenmeli") if avg else "Girilmedi"},
    }


def room_types(db: Session, hotel: Hotel) -> dict:
    v = panel.rooms_with_ratio(db, hotel)
    base, ratios = v["base"], v["ratios"]
    return {
        "options": options(CATEGORY_LABELS),
        "rooms": [{"id": r.id, "name": r.raw_name, "category": r.category, "check": float(r.confidence or 0) < .75 and not r.reviewed,
                   "diff": "En ucuz odanız" if base and r.id == base.id else f"En ucuz odanıza göre {fmt_pct((ratios[r.id] - 1) * 100, 0, True)}" if r.id in ratios else "Fiyatı görülmedi"} for r in v["rts"]],
        "help": [f"“Deluxe” ya da “Süit” her otelde başka oda demek olduğu için odanın adına değil fiyatına bakılır. En ucuz iki kişilik odanızdan en çok %{round((offers.UPPER - 1) * 100)} pahalı oda temel, "
                 f"%{round((offers.TOP - 1) * 100)}'ye kadar pahalı oda üst, daha pahalısı en üst oda sayılır; üç ve daha çok kişilik odalar ayrı tutulur. Sizin seçiminiz her zaman önceliklidir.",
                 "Basamak yalnız rakiplerle karşılaştırma tablosunda kullanılır; önerilen fiyatı değiştirmez."],
    }


def subscription(db: Session, hotel: Hotel) -> dict:
    """Paketin adı, durumu ve tarihi. Mağaza kuralı gereği fiyat, paket listesi ve satın almaya giden yol yok."""
    sub = hotel.active_subscription or db.execute(select(Subscription).where(Subscription.hotel_id == hotel.id).order_by(Subscription.started_at.desc())).scalars().first()
    if sub is None or sub.status == "canceled":
        ended = f" Aboneliğiniz {fmt_date(sub.canceled_at, 'long')} günü iptal edildi." if sub and sub.canceled_at else ""
        return {"name": "Etkin paket yok", "badge": badge(*SUBSCRIPTION["canceled"]) if sub else None, "lines": [f"Hesabınızda etkin bir paket görünmüyor.{ended}"], "can_cancel": False}
    lines = [f"{'Ücretsiz dönemin sonu' if sub.status == 'trial' else 'Yenileme'}: {fmt_date(sub.renews_at, 'long')}."]
    lines += [f"{hotel.room_count} oda."] if hotel.room_count else []
    lines += ["Ücretsiz dönem bitince paketiniz kendiliğinden devam eder. İstemezseniz önce iptal edin; ücret çıkmaz."] if sub.status == "trial" else []
    lines += ["Ödemeniz gecikti. Önerileriniz sürüyor."] if sub.status == "past_due" else []
    return {"name": sub.plan.name, "badge": badge(*SUBSCRIPTION[sub.status]), "lines": lines, "can_cancel": True}


def onboarding(db: Session, hotel: Hotel) -> dict:
    v = panel.onboarding(db, hotel)
    done, preparing = v["steps"], v["preparing"]
    place = (f"{hotel.district}, " if hotel.district else "") + hotel.province + (f", {hotel.star_rating} yıldız" if hotel.star_rating else "")
    calendars = ("Öneriler kendi satışınızdan da öğreniyor." if v["ready"]["on"] else "Öneriler dolan gecelerinize bakıyor." if done["calendars"]
                 else "Oda tipi başına tek bağlantı yeter. Oda oda bağlarsanız öneriler kendi satışınızdan öğrenir.")
    return {
        "hotel": hotel.name, "preparing": preparing, "text": "Rakipleriniz ve ilk önerileriniz hazırlanıyor." if preparing else "İlk önerileriniz hazır.",
        "steps": [{"title": t, "text": x, "done": done[k], "to": to} for k, t, x, to in (
            ("profile", "Otelinizi bulduk", place, "/panel/ayarlar"),
            ("competitors", "Rakip setinizi onaylayın", "Çevrenizdeki otellerin fiyatı toplanıyor, birkaç dakika sürebilir." if preparing else f"Size {len(v['comps'])} rakip önerdik.", "/panel/rakipler"),
            ("calendars", "Oda takvimlerinizi bağlayın", calendars, "/panel/ayarlar#takvimler"),
            ("room_types", "Oda tiplerinizi kontrol edin", f"{len(hotel.room_types)} oda tipi bulundu.", "/panel/oda-tipleri"),
            ("limits", "Fiyat sınırınızı girin", "İsteğe bağlı. Öneriler bu aralığın dışına çıkmaz.", "/panel/ayarlar"))],
    }


BILLING_NOTES = {"Ücretsiz döneminiz": "Paketiniz kendiliğinden devam eder. İstemezseniz bu tarihten önce Abonelik ekranından iptal edin.",
                 "Yeni dönem başladı": "Paketiniz yeni dönemde de sürüyor.", "Ödemeniz gecikti": "Önerileriniz sürüyor."}


def _note(n: Notification) -> str:
    """Abonelik bildirimleri site ve e-posta için fiyat ve ödeme bilgisi taşır; uygulamada bunlar yer almaz (mağaza kuralı)."""
    if n.link != "/panel/abonelik":
        return n.body
    if n.title == "Oda sayınız güncellendi":
        return n.body.split(" Paketiniz ")[0].removesuffix(" Yanlışsa bize yazın.") + " Yanlışsa bize yazın."
    return next((text for start, text in BILLING_NOTES.items() if n.title.startswith(start)), "Ayrıntı Abonelik ekranında.")


def notifications(db: Session, hotel: Hotel) -> list[dict]:
    found = db.execute(select(Notification).where(Notification.hotel_id == hotel.id).order_by(Notification.created_at.desc()).limit(100)).scalars()
    return [{"id": n.id, "title": n.title, "body": _note(n), "level": n.level, "read": n.is_read, "when": ago(n.created_at), "to": n.link} for n in found]


def legal_texts() -> dict:
    return {"draft": legal.DRAFT_NOTE if legal.DRAFT else None,
            "pages": [{"slug": k, "title": t, "parts": [{"title": a, "text": b} for a, b in legal.parts(k, settings.app_name, settings.support_email)]} for k, t in legal.TITLES.items()]}
