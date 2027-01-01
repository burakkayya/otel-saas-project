"""Otel panelinin verisi ve işlemleri. Site (routers/hotel) ve telefon uygulaması (routers/app_api) aynı işlevleri çağırır;
ikisinde aynı gece aynı fiyat ve aynı hata metniyle görünür."""
from __future__ import annotations

import csv
import io
import secrets
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import date, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    CATEGORIES,
    CATEGORY_LABELS,
    AppliedObservation,
    AppSession,
    AppSetting,
    AuditLog,
    CompetitorSet,
    CompsetFeedback,
    Event,
    Hotel,
    HotelSettings,
    IcalFeed,
    JobRun,
    Notification,
    PriceSuggestion,
    RoiEstimate,
    RoomCalendar,
    RoomType,
    StayOutcome,
    User,
)
from app.security import hash_password, password_problems, verify_password
from app.services import analytics, billing, facade, ical, impact, normal_price, offers, own_sales
from app.services import hotel_type as hotel_types
from app.services.calendar_tr import holidays_between
from app.services.compset import add_manual_competitor, build_compset, compset_accuracy, rank_candidates
from app.services.demand import demand_map
from app.services.market import category_price_by_hotel, compset_ids, latest_observations
from app.services.occupancy import compset_occupancy
from app.services.onboarding import FIRST_SCAN_TITLES
from app.services.outcomes import outcome_summary, status_map
from app.services.pipeline import ensure_hotel_settings, get_setting, set_setting
from app.services.pricing import STRATEGY_LABEL, generate_for_hotel
from app.services.room_mapping import map_room
from app.services.seasonality import monthly_coefficients
from app.services.uptake import uptake_stats


class Refused(ValueError):
    """İstek yerine getirilmedi; metin kullanıcıya gösterilir. fields: alan → hata."""

    def __init__(self, message: str, level: str = "error", fields: dict[str, str] | None = None):
        super().__init__(message)
        self.level, self.fields = level, fields or {}


def last_scan(db: Session):
    """Son başarılı fiyat taramasının bitiş zamanı."""
    return db.execute(select(func.max(JobRun.finished_at)).where(
        JobRun.status == "success", JobRun.job_name.in_(("daily_pipeline", "seed_demo")))).scalar()


def categories(hotel: Hotel) -> list[str]:
    return sorted({r.category for r in hotel.room_types if r.category}, key=CATEGORIES.index)


def tolerance(hotel: Hotel) -> float:
    return float(hotel.settings.tolerance_pct) if hotel.settings else 5.0


def occupancy_days(db: Session, hotel: Hotel, comp_ids: list[int], start: date, end: date) -> dict[date, dict]:
    """Doluluk, motorun gördüğü kaynaktan: oda takvimleri bağlıysa otelin kendi doluluğu oradan okunur, tahmin edilmez."""
    out = compset_occupancy(db, hotel.id, comp_ids, start, end)
    for d, v in ical.own_occupancy(db, hotel, start, end).items():
        out[d].update(own=v, own_est=None, calendar=True)
    return out


# --------------------------------------------------------------------------- bugün
def dashboard(db: Session, hotel: Hotel) -> dict:
    data = analytics.hotel_dashboard(db, hotel)
    today = date.today()
    rooms = facade.build(analytics.suggestion_rows(db, hotel, today, today + timedelta(days=59)), data["today_row"], today)
    occ_days = occupancy_days(db, hotel, compset_ids(db, hotel.id), today, today + timedelta(days=29))
    occ = {
        "tonight": occ_days.get(today) or {},
        "labels": [d.isoformat() for d in occ_days],
        "own": [round(v["own"] * 100) if v["own"] is not None else None for v in occ_days.values()],
        "comp": [round(v["comp"] * 100) if v["comp"] is not None else None for v in occ_days.values()],
        "expected": data["expected_occ"][:30],
    }
    ready = own_sales.readiness(db, hotel)
    return {"data": data, "rooms": rooms, "occ": occ, "ready": ready, "ask_normal": [] if ready["shares"] else to_ask(db, normal_prices(db, hotel)),
            "ask_average": asks_average(hotel, ready, occ["tonight"])}


def asks_average(hotel: Hotel, ready: dict, tonight: dict) -> bool:
    """iCal paylaşmayan otele ortalama doluluğu sorulsun mu? Yarısından azı doluysa zam önerilmez (normal_price)."""
    return bool(not ready["shares"] and hotel.room_count and not ready["average_fresh"] and tonight.get("own") is None)


# --------------------------------------------------------------------------- normal fiyat
def normal_prices(db: Session, hotel: Hotel) -> list[dict]:
    """Oda tipi başına normal fiyat: yazılan (price) ve yazılmadıysa önerilen başlangıç değeri (start). Yalnız iCal paylaşmayan otelde taban olur."""
    today = date.today()
    found = rooms_with_ratio(db, hotel)
    ids = [r.id for r in found["rts"]]
    typed, seen = normal_price.typed_prices(db, ids), {}
    notes = normal_price.last_notes(db, ids, today, today + timedelta(days=normal_price.START_DAYS), today)
    for (rid, d), o in latest_observations(db, ids, today, today + timedelta(days=normal_price.START_DAYS)).items():
        if o.price_eur:
            seen.setdefault(rid, []).append(normal_price.unraised(o.price_eur, notes.get((rid, d)))[0])
    start = {rid: normal_price.starting_price(v) for rid, v in seen.items()}
    base = found["base"]
    main = (typed.get(base.id) or start.get(base.id)) if base else None
    return [{"id": r.id, "name": r.raw_name, "price": typed.get(r.id),
             "start": start.get(r.id) or (round(main * found["ratios"][r.id]) if main and r.id in found["ratios"] else None)} for r in found["rts"]]


def unasked(rows: list[dict]) -> list[dict]:
    """Bugün ekranında sorulacak odalar: hiç yazılmadıysa, fiyatı görülenler (hiçbirininki görülmediyse hepsi)."""
    return [] if any(r["price"] for r in rows) else [r for r in rows if r["start"]] or rows


def to_ask(db: Session, rows: list[dict]) -> list[dict]:
    """Hiç yazılmadıysa sorulur. Yazıldıysa ayda bir, yalnız görülen fiyatlar artık daha düşükse yeniden (sezon sonunda eskiyen fiyat zarar ettirir;
    yukarı doğru sormanın ölçümde zararı arttı)."""
    old = normal_price.old(db, [r["id"] for r in rows])
    return unasked(rows) or [r for r in rows if r["id"] in old and r["start"] and r["start"] < r["price"]]


def save_normal_prices(db: Session, hotel: Hotel, values: dict[int, str]) -> str:
    """Oda tipi → yazılan fiyat (boş = silinir). Hatalıysa Refused(fields={"normal_<oda>": metin}); kaydedince öneriler yenilenir."""
    own, fe, out = {r.id: r for r in hotel.room_types}, {}, {}
    top = ensure_hotel_settings(db, hotel).max_price_eur
    if unknown := set(values) - own.keys():
        raise LookupError(f"Bu otelin odası değil: {sorted(unknown)}")
    for rid, text in values.items():
        try:
            price = _opt_float(text)
        except ValueError:
            price = -1.0
        if price is not None and not 1 <= price <= 100_000:
            fe[f"normal_{rid}"] = "Fiyatı rakamla yazın (örn. 120)."
        elif price is not None and top and price > float(top):
            fe[f"normal_{rid}"] = f"En yüksek fiyat sınırınızdan ({facade.eur(float(top))}) büyük olamaz."
        out[rid] = price
    if fe:
        raise Refused(next(iter(fe.values())), fields=fe)
    for rid, price in out.items():
        normal_price.save(db, rid, price)
    regenerate(db, hotel)
    if own_sales.readiness(db, hotel)["shares"]:
        return "Kaydedildi. Takviminiz bağlı olduğu için bu fiyat şu an kullanılmıyor; öneriler takviminizden hesaplanıyor."
    today = date.today()
    seen = [(o.price_eur, out[rid]) for (rid, _), o in latest_observations(db, [r for r, p in out.items() if p], today, today + timedelta(days=normal_price.START_DAYS)).items() if o.price_eur]
    under = sum(own * normal_price.KEEP < price for own, price in seen)
    if under > len(seen) * 0.25:
        return (f"Normal fiyatlarınız kaydedildi. Görülen {len(seen)} gecelik fiyatınızın {under} tanesi bunun altında: o gecelerde yükseltmeniz önerilecek. "
                "İstediğiniz bu değilse daha düşük bir normal fiyat yazın.")
    return "Normal fiyatlarınız kaydedildi. Öneriler bunların altına inmez."


def onboarding(db: Session, hotel: Hotel) -> dict:
    comps = competitor_rows(db, hotel)
    hs = ensure_hotel_settings(db, hotel)
    ready = own_sales.readiness(db, hotel)
    told = db.execute(select(Notification.id).where(Notification.hotel_id == hotel.id, Notification.title.in_(FIRST_SCAN_TITLES))).first()
    preparing = not settings.is_demo and not told and hotel.active_subscription and hotel.active_subscription.started_at == date.today()
    # Adımlar kullanıcının gerçek işaretlerine bağlıdır (rakip onayı/elle ekleme, oda tipi düzeltme, fiyat sınırı)
    steps = {
        "profile": True,
        "competitors": any(c.feedback == "confirmed" or c.is_manual for c in comps),
        "room_types": any(rt.reviewed or rt.mapped_by == "manual" for rt in hotel.room_types),
        "limits": hs.min_price_eur is not None or hs.max_price_eur is not None,
        "normal": ready["shares"] or bool(normal_price.typed_prices(db, [r.id for r in hotel.room_types])),  # takvimini bağlayana normal fiyat gerekmez
        "calendars": ready["shares"],
    }
    return {"comps": comps, "steps": steps, "ready": ready, "preparing": bool(preparing)}


# --------------------------------------------------------------------------- öneriler
def regenerate(db: Session, hotel: Hotel) -> int:
    today = date.today()
    plan_h = hotel.active_subscription.plan.horizon_days if hotel.active_subscription else 30
    horizon = min(int(get_setting(db, "horizon_days", settings.horizon_days)), plan_h)
    return len(generate_for_hotel(db, hotel, today, today + timedelta(days=horizon), as_of=today))


def set_average_rooms(db: Session, hotel: Hotel, rooms: str) -> int:
    """iCal paylaşmayan otelin son 30 gecedeki ortalama dolu oda sayısı."""
    total = hotel.room_count or 0
    if not rooms.strip().isdigit() or int(rooms) > total:
        raise Refused(f"Dolu oda sayısını 0 ile {total} arasında bir rakamla yazın.")
    own_sales.set_average_full(db, hotel.id, int(rooms), date.today())
    regenerate(db, hotel)
    return int(rooms)


def suggestion(db: Session, hotel: Hotel, s: PriceSuggestion) -> dict:
    """Bir önerinin bütün ayrıntısı."""
    comp_ids = [c.competitor_hotel_id for c in competitor_rows(db, hotel)]
    prices = category_price_by_hotel(db, comp_ids, "standard", s.stay_date, s.stay_date)
    hotels = {h.id: h for h in db.execute(select(Hotel).where(Hotel.id.in_(comp_ids or [0]))).scalars()}
    same = offers.match(db, hotel, list(hotels.values()))
    comp_prices = []
    for c in comp_ids:
        o = prices.get(c, {}).get(s.stay_date)
        comp_prices.append({"name": hotels[c].name, "price": round(o.price_eur * same.factor.get(c, 1.0), 2) if o and o.price_eur else None,
                            "raw": o.price_eur if o and c in same.factor else None, "board": same.boards.get(c), "available": o.available if o else None, "closed": bool(o and o.price_eur is None),
                            "missing": o is None})
    own = latest_observations(db, [s.room_type_id], s.stay_date, s.stay_date).get((s.room_type_id, s.stay_date))
    history = list(db.execute(select(PriceSuggestion).where(
        PriceSuggestion.room_type_id == s.room_type_id, PriceSuggestion.stay_date == s.stay_date)
        .order_by(PriceSuggestion.created_at)).scalars())
    outcome = status_map(db, [s.room_type_id], s.stay_date, s.stay_date).get((s.room_type_id, s.stay_date))
    occ = occupancy_days(db, hotel, comp_ids, s.stay_date, s.stay_date).get(s.stay_date) or {}
    own_price = own.price_eur if own else (s.rationale or {}).get("own_price") if ((s.rationale or {}).get("room") or {}).get("read") else None
    price = float(s.suggested_price)
    action = analytics.row_action(price, own_price)
    return {"s": s, "r": s.rationale or {}, "comp_prices": comp_prices, "same": same, "own": own, "own_price": own_price, "history": history,
            "steps": waterfall_steps(s), "outcome": outcome, "occ": occ, "action": action,
            "change": round((price / own_price - 1) * 100, 1) if own_price else None, "sums": facade.price_sum(s.rationale, price),
            "now": facade.now_text(own_price, price, action), "heading": facade.heading(s.stay_date, date.today(), action, own_price is not None)}


def waterfall_steps(s: PriceSuggestion) -> list[dict]:
    """Rakip medyanından önerilen fiyata adım adım geçiş (şelale grafiği)."""
    r = s.rationale or {}
    if facade.by_rule(r):
        steps, cur = [], 0
        for i, (label, v) in enumerate(facade.rule_steps(r, float(s.suggested_price))):
            steps.append({"label": label, "start": cur, "end": cur + v, "kind": "delta" if i else "base"})
            cur += v
        return _drawn([*steps, {"label": "Önerilen fiyat", "start": 0, "end": float(s.suggested_price), "kind": "total"}])
    median = float(r.get("comp_median") or s.suggested_price)
    anchor = float(r.get("anchor_price") or median)
    adj = r.get("adjustments_pct") or {}
    steps = [{"label": "Rakip medyanı", "start": 0, "end": median, "kind": "base"}]
    cur = median
    if abs(anchor - median) >= 0.5:
        steps.append({"label": "Konumlama endeksi", "start": cur, "end": anchor, "kind": "delta"})
        cur = anchor
    for key, label in (("pace", "Rezervasyon hızı"), ("occupancy", "Doluluk farkı"), ("compression", "Pazar sıkışması"), ("demand", "Talep etkisi"),
                       ("inventory", "Kalan oda hızı"), ("season", "Sezon etkisi")):
        delta = anchor * float(adj.get(key) or 0) / 100
        if abs(delta) >= 0.5:
            if round(cur + delta) != round(cur):
                steps.append({"label": label, "start": cur, "end": cur + delta, "kind": "delta"})
            cur += delta
    final = float(s.suggested_price)
    target = r.get("target_price")
    for label, value in (("Fiyat aralığı", r.get("market_target", target)), (facade.OWN_SALES, target)):
        if value is not None and round(float(value)) != round(cur):
            steps.append({"label": label, "start": cur, "end": float(value), "kind": "delta"})
            cur = float(value)
    if abs(final - cur) >= 0.5:
        steps.append({"label": facade.settle_label(r), "start": cur, "end": final, "kind": "delta"})
    return _drawn([*steps, {"label": "Önerilen fiyat", "start": 0, "end": final, "kind": "total"}])


def _drawn(steps: list[dict]) -> list[dict]:
    top = max(max(st["start"], st["end"]) for st in steps) * 1.08 or 1
    for st in steps:
        lo, hi = sorted((st["start"], st["end"]))
        st["left"], st["width"] = lo / top * 100, max(0.8, (hi - lo) / top * 100)
        st["delta"] = round(st["end"]) - round(st["start"])  # üstteki toplama tablosuyla aynı yuvarlama; satırlar tam tutar
    return steps


# --------------------------------------------------------------------------- rakipler
def competitor_rows(db: Session, hotel: Hotel) -> list[CompetitorSet]:
    return list(db.execute(select(CompetitorSet).where(CompetitorSet.hotel_id == hotel.id).order_by(CompetitorSet.rank)).scalars())


def max_competitors(hotel: Hotel) -> int:
    return hotel.active_subscription.plan.max_competitors if hotel.active_subscription else 5


def rivals(db: Session, hotel: Hotel) -> dict:
    comps = competitor_rows(db, hotel)
    cands, radius = rank_candidates(db, hotel, limit=25)
    taken = {c.competitor_hotel_id for c in comps}
    today = date.today()
    prices = category_price_by_hotel(db, [hotel.id, *taken], "standard", today, today + timedelta(days=13))
    avg = {hid: (sum(o.price_eur for o in v.values() if o.price_eur) / max(1, sum(1 for o in v.values() if o.price_eur)))
           for hid, v in prices.items()}
    others = [c.competitor for c in comps]
    return {"comps": comps, "same": offers.match(db, hotel, others), "room_prices": offers.room_table(db, hotel, others, today, today + timedelta(days=13)),
            "candidates": [c for c in cands if c.hotel.id not in taken], "radius": radius, "avg": avg, "area": analytics.rival_map(hotel, comps),
            "accuracy": compset_accuracy(db, hotel.id), "max_comp": max_competitors(hotel)}


def add_rival(db: Session, hotel: Hotel, comp: Hotel | None) -> None:
    if comp is None or comp.id == hotel.id or comp.province != hotel.province:
        raise LookupError("Geçersiz rakip")
    limit = max_competitors(hotel)
    if len(competitor_rows(db, hotel)) >= limit:
        raise Refused(f"Paketiniz en fazla {limit} rakibe izin veriyor. Önce bir rakibi çıkarın.", "warning")
    add_manual_competitor(db, hotel, comp)


# --------------------------------------------------------------------------- talep
def demand(db: Session, hotel: Hotel) -> dict:
    today = date.today()
    start, end = today - timedelta(days=30), today + timedelta(days=60)
    dm = demand_map(db, hotel.province, start, end)
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    events = list(db.execute(select(Event).where(Event.province == hotel.province, Event.end_date >= today,
                                                  Event.start_date <= today + timedelta(days=120))
                             .order_by(Event.start_date)).scalars())
    # yalnız normal ve üstü talep "hareketli" sayılır; düşük sezonda liste boş kalabilir
    upcoming = [(d, dm[d]) for d in days if d >= today and d in dm and float(dm[d].demand_score) >= 55]
    peaks = sorted(upcoming, key=lambda x: float(x[1].demand_score), reverse=True)[:6]
    return {"days": days, "dm": dm, "events": events, "holidays": holidays_between(today, today + timedelta(days=180)),
            "season": monthly_coefficients(db, hotel.province, hotel.district), "peaks": sorted(peaks, key=lambda x: x[0])}


# --------------------------------------------------------------------------- oda tipleri
def rooms_with_ratio(db: Session, hotel: Hotel) -> dict:
    today = date.today()
    base, ratios, _ = offers.room_ratios(db, hotel, today, today + timedelta(days=30))
    return {"rts": sorted(hotel.room_types, key=lambda r: (ratios.get(r.id, 99), r.id)), "base": base, "ratios": ratios}


def set_room_category(rt: RoomType, category: str) -> str | None:
    """Otelcinin seçtiği basamak; önceki basamağı döndürür."""
    if category not in CATEGORY_LABELS:
        raise LookupError("Geçersiz basamak")
    old = rt.category
    rt.category, rt.mapped_by, rt.confidence, rt.reviewed = category, "manual", 1, True
    return old


# --------------------------------------------------------------------------- sonuçlar
def performance(db: Session, hotel: Hotel) -> dict:
    rt_ids = [r.id for r in hotel.room_types]
    recent = db.execute(select(AppliedObservation, RoomType.raw_name).join(RoomType, RoomType.id == AppliedObservation.room_type_id)
                        .where(AppliedObservation.room_type_id.in_(rt_ids or [0]))
                        .order_by(AppliedObservation.observed_at.desc()).limit(25)).all()
    sugg_prices = {s.id: float(s.suggested_price) for s in db.execute(select(PriceSuggestion).where(
        PriceSuggestion.id.in_([a.suggestion_id for a, _ in recent if a.suggestion_id] or [0]))).scalars()}
    roi = db.execute(select(RoiEstimate).where(RoiEstimate.hotel_id == hotel.id, RoiEstimate.method == "control_group_did")
                     .order_by(RoiEstimate.created_at.desc())).scalars().first()
    return {"uptake": uptake_stats(db, hotel.id, days=90), "recent": recent, "sugg_prices": sugg_prices, "roi": roi, "outcome": outcome_summary(db, hotel.id),
            "calendar_impact": ical.impact(db, hotel.id), "measured": own_sales.latest(db, hotel.id), "need_nights": impact.MIN_CONTROL_NIGHTS,
            "ready": own_sales.readiness(db, hotel), "tolerance": tolerance(hotel)}


# --------------------------------------------------------------------------- raporlar
def _csv(header: list[str], rows: list[list]) -> str:
    buf = io.StringIO()
    buf.write("\ufeff")  # Excel'de Türkçe karakterler için BOM
    w = csv.writer(buf, delimiter=";")
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()


def suggestions_csv(db: Session, hotel: Hotel, days: int) -> str:
    today = date.today()
    rows = analytics.suggestion_rows(db, hotel, today, today + timedelta(days=days - 1))
    return _csv(["tarih", "oda_tipi", "kategori", "mevcut_fiyat_eur", "rakip_medyan_eur", "oneri_eur",
                 "taban_eur", "tavan_eur", "degisim_yuzde", "talep_skoru", "gerekce"],
                [[r["date"].isoformat(), r["room_type"].raw_name, r["room_type"].category, r["own"], r["median"],
                  r["suggested"], r["floor"], r["ceiling"], r["change"], r["demand"], r["text"]] for r in rows])


def market_csv(db: Session, hotel: Hotel, category: str, days: int) -> str:
    today = date.today()
    grid = analytics.market_grid(db, hotel, category, today, today + timedelta(days=days - 1), raw=True)
    return _csv(["otel"] + [d.isoformat() for d in grid["dates"]],
                [[r["hotel"].name if r["hotel"] else "?"] + [c["price"] if c["price"] else ("KAPALI" if c["closed"] else "") for c in r["cells"]]
                 for r in grid["rows"]])


def uptake_csv(db: Session, hotel: Hotel) -> str:
    rows = db.execute(select(AppliedObservation, RoomType.raw_name).join(RoomType, RoomType.id == AppliedObservation.room_type_id)
                      .where(AppliedObservation.room_type_id.in_([r.id for r in hotel.room_types] or [0])).order_by(AppliedObservation.observed_at)).all()
    return _csv(["gozlem_zamani", "oda_tipi", "konaklama", "gozlenen_fiyat_eur", "oneri_id", "tolerans_icinde"],
                [[a.observed_at.isoformat(), n, a.stay_date.isoformat(), a.observed_price, a.suggestion_id,
                  "evet" if a.within_tolerance else "hayır"] for a, n in rows])


# --------------------------------------------------------------------------- ayarlar
def board_state(db: Session, hotel: Hotel) -> dict:
    """Fiyatın kapsamı: otelcinin seçimi ve (seçmediyse) tespit."""
    found = (offers.profiles(db, [hotel.id]).get(hotel.id) or {}).get("board")
    return {"board": offers.chosen(db, hotel.id), "board_found": found, "board_used": offers.boards(db, [hotel]).get(hotel.id)}


def settings_state(db: Session, hotel: Hotel) -> dict:
    return {"hs": ensure_hotel_settings(db, hotel), "strategies": STRATEGY_LABEL, "feeds": ical.feeds_for(db, hotel.id),
            "ready": own_sales.readiness(db, hotel), "room_cost": own_sales.room_cost(db, hotel.id), "normals": normal_prices(db, hotel), **board_state(db, hotel)}


def add_type_calendar(db: Session, hotel: Hotel, room_type_id: int | None, new_name: str, url: str, rooms: int) -> tuple[int, str, str, list[str]]:
    """Oda tipinin tek bağlantısı (kanal yöneticileri verir). Tip listede yoksa adıyla eklenir. Dönen değer add_calendars ile aynıdır."""
    urls = [x.strip() for x in url.splitlines() if x.strip()]
    if len(urls) != 1:
        raise Refused("Oda tipinin tek takvim bağlantısını girin.")
    if not 1 <= rooms <= 500:
        raise Refused("Bu tipte kaç odanız olduğunu yazın (1 ile 500 arasında).")
    name = " ".join(new_name.split())[:200]
    rt = next((r for r in hotel.room_types if r.id == room_type_id or room_type_id is None and name and r.raw_name.casefold() == name.casefold()), None)
    if rt is None:
        if room_type_id is not None:
            raise LookupError("Oda tipi bulunamadı")
        if len(name) < 3:
            raise Refused("Listeden oda tipinizi seçin ya da yeni oda tipinin adını yazın.")
        rt = RoomType(hotel_id=hotel.id, raw_name=name, category=map_room(name, use_llm=False).category, mapped_by="manual", confidence=1, reviewed=True)
    return add_calendars(db, hotel, rt.raw_name, urls[0], rooms, rt)


READ_SECONDS = 18  # telefon yanıtı 25 saniye bekler


def _read(feeds: list[IcalFeed]) -> tuple[list[IcalFeed], dict[str, str]]:
    """Takvimleri aynı anda okur: (okunanlar, okunamayan adres → neden). Süresi içinde yanıt vermeyen adres beklenmez."""
    pool = ThreadPoolExecutor(max_workers=12)
    jobs = [(pool.submit(ical.sync_safely, f), f) for f in feeds]
    done, _ = wait([j for j, _ in jobs], timeout=READ_SECONDS)
    pool.shutdown(wait=False, cancel_futures=True)
    ok, errors = [], {}
    for job, feed in jobs:
        if job not in done:
            errors[feed.url] = ical.LATE
        elif job.result():
            ok.append(feed)
        else:
            errors[feed.url] = feed.error
    return ok, errors


def add_calendars(db: Session, hotel: Hotel, label: str, url: str, units: int, whole: RoomType | None = None) -> tuple[int, str, str, list[str]]:
    """Her satır bir takvim: oda oda bağlayan otel bağlantıları tek seferde yapıştırır. (eklenen sayısı, sonuç metni, düzeyi, okunamayan adresler)
    whole: bağlantı bu oda tipinin bütün odalarını birlikte gösteriyor."""
    known = {f.url for f in ical.feeds_for(db, hotel.id)}
    urls = [u for u in dict.fromkeys(x.strip()[:1000] for x in url.splitlines()) if u and u not in known]
    if not urls:
        raise Refused("Eklenmemiş bir takvim bağlantısı girin.")
    if len(known) + len(urls) > ical.MAX_FEEDS:
        raise Refused(f"En fazla {ical.MAX_FEEDS} takvim eklenebilir.")
    name = label.strip()[:50]
    feeds, errors = _read([
        IcalFeed(hotel_id=hotel.id, label=(f"{name} {i}" if len(urls) > 1 else name) if name else f"Oda {i}" if units == 1 else f"Takvim {i}", url=u, units=units)
        for i, u in enumerate(urls, start=len(known) + 1)])
    # Aynı istek iki kez gelmiş olabilir: otel satırı kilitlenir, bu arada eklenen bağlantı ikinci kez yazılmaz.
    # Okuma sürerken değişmiş olabilecek oda sayısı da yeniden alınır
    db.refresh(hotel, with_for_update={"key_share": True})
    known = {f.url for f in ical.feeds_for(db, hotel.id)}
    fresh = [f for f in feeds if f.url not in known][:max(ical.MAX_FEEDS - len(known), 0)]
    if feeds and not fresh:
        raise Refused("Bu takvimler zaten bağlı.")
    if whole is not None and fresh:
        if whole.id is None:
            hotel.room_types.append(whole)
        db.flush()
        for f in fresh:
            f.room = RoomCalendar(room_type_id=whole.id, whole=True)
    db.add_all(fresh)
    added, nights = len(fresh), sum(len(f.busy) for f in fresh)
    if added:
        db.flush()
        billing.check_rooms(db, hotel)
    if errors:
        return added, (f"{added} takvim eklendi, {len(errors)} bağlantı okunamadı: " if added else "") + next(iter(errors.values())), "warning" if added else "error", list(errors)
    if whole is not None:
        return added, f"{whole.raw_name} takvimi bağlandı: önümüzdeki dönemde {sum(k >= date.today().isoformat() for k in fresh[0].busy)} gece dolu ya da satışa kapalı.", "success", []
    return added, f"Takvim eklendi: {nights} dolu gece okundu." if added == 1 else f"{added} takvim eklendi: {nights} dolu gece okundu.", "success", []


def set_measuring(db: Session, hotel: Hotel, on: bool) -> str:
    own_sales.set_measuring(db, hotel.id, on)
    return "Karşılaştırma ve deneme geceleri açıldı." if on else \
        "Karşılaştırma ve deneme geceleri kapatıldı. Bundan sonra etki ölçülmez, fiyat duyarlılığınız yeni gecelerden öğrenilmez."


def _opt_float(v: str) -> float | None:
    v = (v or "").strip().replace(",", ".")
    return float(v) if v else None


SETTINGS_FIELDS = {"strategy": "balanced", "tolerance_pct": "5", "min_price_eur": "", "max_price_eur": "", "room_cost_eur": "", "floor_below_p25_pct": "10",
                   "ceiling_margin_pct": "5", "room_count": "", "star_rating": "", "hotel_type": "", "board": ""}


def save_settings(db: Session, hotel: Hotel, form: dict[str, str], notify_email: bool | None = None) -> str:
    """Fiyat kurallarını denetler ve kaydeder; sonuç metnini döndürür. Alan hatası varsa Refused(fields=…).

    notify_email None ise bildirim tercihine dokunulmaz (uygulamada bu seçenek yok)."""
    f = {**SETTINGS_FIELDS, **form}
    hs = ensure_hotel_settings(db, hotel)
    fe: dict[str, str] = {}  # alan → Türkçe hata

    def num(name: str) -> float | None:
        try:
            return _opt_float(f[name])
        except ValueError:
            fe[name] = "Sayı girin (örn. 120)."
            return None

    tol, mn, mx = num("tolerance_pct"), num("min_price_eur"), num("max_price_eur")
    fl, cm = num("floor_below_p25_pct"), num("ceiling_margin_pct")
    spent = num("room_cost_eur")
    if "room_cost_eur" not in fe and spent is not None and (spent <= 0 or mx is not None and spent >= mx):
        fe["room_cost_eur"] = "Sıfırdan büyük, en yüksek fiyatınızdan küçük bir tutar girin; bilmiyorsanız boş bırakın."
    if f["strategy"] not in STRATEGY_LABEL:
        fe["strategy"] = "Listeden bir strateji seçin."
    if "tolerance_pct" not in fe and (tol is None or not 1 <= tol <= 25):
        fe["tolerance_pct"] = "Uyum toleransı %1 ile %25 arasında olmalı."
    for name, v in (("min_price_eur", mn), ("max_price_eur", mx)):
        if name not in fe and v is not None and v <= 0:
            fe[name] = "Fiyat sınırı sıfırdan büyük olmalı."
    if "min_price_eur" not in fe and "max_price_eur" not in fe and mn is not None and mx is not None and mn >= mx:
        fe["min_price_eur"] = "Minimum fiyat, maksimum fiyattan küçük olmalı."
        fe["max_price_eur"] = "Maksimum fiyat, minimum fiyattan büyük olmalı."
    for name, v in (("floor_below_p25_pct", fl), ("ceiling_margin_pct", cm)):
        if name not in fe and (v is None or not 0 <= v <= 50):
            fe[name] = "0 ile 50 arasında bir yüzde girin."
    rc = int(f["room_count"]) if f["room_count"].strip().isdigit() else None
    shown = billing.calendar_rooms(db, hotel.id)
    if rc is not None and rc != hotel.room_count:
        if not 1 <= rc <= 5000:
            fe["room_count"] = "Oda sayısı 1 ile 5000 arasında olmalı."
        elif rc < shown:
            fe["room_count"] = f"Bağlı takvimleriniz {shown} oda gösteriyor; oda sayısı bundan az olamaz."
        elif hotel.room_count and rc < hotel.room_count and billing.plan_for_rooms(rc) != billing.plan_for_rooms(hotel.room_count):
            fe["room_count"] = "Daha küçük pakete geçiren oda sayısını biz kontrol edip değiştiririz; bize yazın."
    if fe:
        raise Refused(next(iter(fe.values())), fields=fe)
    star = f["star_rating"].strip()
    hs.strategy, hs.tolerance_pct, hs.min_price_eur, hs.max_price_eur = f["strategy"], tol, mn, mx
    hs.floor_below_p25_pct, hs.ceiling_margin_pct = fl, cm
    if notify_email is not None:
        hs.notify_email = notify_email
    own_sales.set_room_cost(db, hotel.id, spent)
    moved = bool(rc) and rc != hotel.room_count and billing.set_rooms(db, hotel, rc)

    def identity() -> tuple:
        return hotel.star_rating, hotel_types.type_of(hotel), offers.boards(db, [hotel])

    before = identity()
    offers.choose(db, hotel.id, f["board"])
    if star in ("0", "1", "2", "3", "4", "5") and star != str(hotel.star_rating or ""):  # 0: yıldızı yok; boş: dokunulmaz
        hotel.star_rating = int(star) or None
        set_setting(db, f"star:{hotel.id}", star)  # tarama, otelcinin seçimini kaynaktaki yıldızla değiştirmez
    hotel.hotel_type = hotel_types.chosen(hotel, f["hotel_type"])
    changed = identity() != before
    if changed:
        db.flush()
        build_compset(db, hotel)
    return ("Ayarlar kaydedildi. Yeni öneriler bir sonraki hesaplamada bu kuralları kullanır."
            + (" Rakip listeniz yeni otel bilgilerinize göre yenilendi." if changed else "")
            + (f" Oda sayınıza göre paketiniz {hotel.active_subscription.plan.name} oldu." if moved else ""))


# --------------------------------------------------------------------------- hesap
def cancel_subscription(hotel: Hotel) -> int:
    """Aboneliği bitirir, kaydının numarasını döndürür."""
    sub = hotel.active_subscription
    if sub is None:
        raise LookupError("Aktif abonelik yok")
    sub.status, sub.canceled_at = "canceled", date.today()
    hotel.is_subscriber = False
    return sub.id


def save_account(user: User, full_name: str, current_password: str, new_password: str) -> bool:
    """Ad soyad ve istenirse parola. Parola değiştiyse True."""
    fe: dict[str, str] = {}
    if len(full_name.strip()) < 3:
        fe["full_name"] = "Ad soyad en az 3 karakter olmalı."
    if new_password:
        if not verify_password(current_password, user.password_hash):
            fe["current_password"] = "Mevcut parola hatalı."
        if problems := password_problems(new_password):
            fe["new_password"] = " ".join(problems)
    if fe:
        raise Refused(next(iter(fe.values())), fields=fe)
    user.full_name = full_name.strip()
    if new_password:
        user.password_hash = hash_password(new_password)
    return bool(new_password)


def delete_account(db: Session, user: User, hotel: Hotel) -> None:
    """Kişisel bilgileri hemen siler. Otelin başka yetkilisi kalmıyorsa abonelik biter, otelin girdiği ve onun için üretilen her şey de silinir.

    Kalanlar: faturalar (yasal saklama) ve herkese açık bilgiler (otelin adı, yeri, gözlenen fiyatları)."""
    others = db.execute(select(func.count()).select_from(User).where(User.hotel_id == hotel.id, User.id != user.id, User.is_active.is_(True))).scalar()
    if not others:
        if hotel.active_subscription:
            cancel_subscription(hotel)
        for feed in ical.feeds_for(db, hotel.id):
            db.delete(feed)
        rooms = select(RoomType.id).where(RoomType.hotel_id == hotel.id)
        for table in (StayOutcome, RoiEstimate, Notification, CompetitorSet, CompsetFeedback, HotelSettings):
            db.execute(delete(table).where(table.hotel_id == hotel.id))
        for table in (AppliedObservation, PriceSuggestion):
            db.execute(delete(table).where(table.room_type_id.in_(rooms)))
        db.execute(delete(AppSetting).where(AppSetting.key.in_([f"{k}:{hotel.id}" for k in ("room_cost", "average_rooms", "board", "measure_off", "backtest", "star")])))
    db.execute(delete(AppSession).where(AppSession.user_id == user.id))
    db.execute(update(AuditLog).where(AuditLog.user_id == user.id).values(ip=None))
    db.execute(update(AuditLog).where(AuditLog.entity == "user", AuditLog.entity_id == user.email).values(entity_id=str(user.id)))  # eski kayıtlar e-postayla yazılmıştı
    user.email, user.full_name = f"silindi-{user.id}@silindi.invalid", "Silinen hesap"
    user.password_hash, user.is_active = hash_password(secrets.token_urlsafe(32)), False
