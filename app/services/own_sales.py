"""Otelin takvimi ile motor arasındaki köprü: satıştan öğrenilen fiyat düzeyi ve otelin kendi içindeki etki ölçümü.

demand_model ve impact saf hesaptır; veritabanından okuma ve saklama buradadır."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AppSetting, DemandSignal, Hotel, RoiEstimate, RoomType, utcnow
from app.services import demand_model, ical, impact
from app.services.demand import demand_map
from app.services.market import all_observations, category_price_by_hotel, compset_ids

SPECIAL_HOLIDAY, SPECIAL_EVENT = 40, 50  # tatil/etkinlik puanı bunun üstündeyse özel gece: indirim önerilmez
LEARN_DAYS = 365      # duyarlılık son bir yılın gecelerinden öğrenilir (yakın geceler talep düzeyinde ağır basar)
MEASURE_DAYS = 180    # etki en çok son altı ayın gecelerinden ölçülür
METHOD = "comparison_nights"
AVERAGE_DAYS = 45  # yazılan ortalama bu kadar gün geçerlidir, sonra yeniden sorulur
COMMISSION = 0.15      # kanalın aldığı pay: 100 €'luk satıştan otele 85 € kalır, oda gideri buna göre büyür


def is_special(signal: DemandSignal | None) -> bool:
    return bool(signal and (float(signal.holiday_score or 0) >= SPECIAL_HOLIDAY or float(signal.event_score or 0) >= SPECIAL_EVENT))


def _off_key(hotel_id: int) -> str:
    return f"measure_off:{hotel_id}"


def measuring(db: Session, hotel_id: int) -> bool:
    """Otel karşılaştırma gecelerini kapatmadıysa açık."""
    row = db.get(AppSetting, _off_key(hotel_id))
    return not (row and row.value)


def set_measuring(db: Session, hotel_id: int, on: bool) -> None:
    row = db.get(AppSetting, _off_key(hotel_id))
    if row is None:
        db.add(AppSetting(key=_off_key(hotel_id), value=not on))
    else:
        row.value, row.updated_at = not on, utcnow()
    db.flush()


def room_cost(db: Session, hotel_id: int) -> float | None:
    """Otelin girdiği oda gideri (€, komisyon hariç); girilmediyse motor alışılmış fiyatın beşte birini varsayar."""
    row = db.get(AppSetting, f"room_cost:{hotel_id}")
    return float(row.value) if row and row.value else None


def average_full(db: Session, hotel: Hotel, today: date) -> float | None:
    """Takvimi olmayan otelcinin yazdığı ortalama doluluk (0..1): son 30 gecede ortalama kaç oda doluydu. Eskidiyse None."""
    row = db.get(AppSetting, f"average_rooms:{hotel.id}")
    if row is None or not row.value or not hotel.room_count or not 0 <= (today - date.fromisoformat(row.value["on"])).days <= AVERAGE_DAYS:
        return None
    return min(1.0, row.value["rooms"] / hotel.room_count)


def set_average_full(db: Session, hotel_id: int, rooms: int, today: date) -> None:
    row, value = db.get(AppSetting, f"average_rooms:{hotel_id}"), {"rooms": rooms, "on": today.isoformat()}
    if row is None:
        db.add(AppSetting(key=f"average_rooms:{hotel_id}", value=value))
    else:
        row.value, row.updated_at = value, utcnow()
    db.flush()


def set_room_cost(db: Session, hotel_id: int, value: float | None) -> None:
    row = db.get(AppSetting, f"room_cost:{hotel_id}")
    if row is None:
        if value:
            db.add(AppSetting(key=f"room_cost:{hotel_id}", value=value))
    elif row.value != value:
        row.value, row.updated_at = value, utcnow()
    db.flush()


def main_rooms(db: Session, hotel: Hotel) -> tuple[str, list[int]]:
    """Düzeyin ölçüldüğü odalar: standart oda varsa o, yoksa ilk kategori."""
    by_cat: dict[str, list[int]] = defaultdict(list)
    for rid, cat in db.execute(select(RoomType.id, RoomType.category).where(RoomType.hotel_id == hotel.id).order_by(RoomType.id)):
        by_cat[cat or "other"].append(rid)
    if not by_cat:
        return "standard", []
    cat = "standard" if "standard" in by_cat else next(iter(by_cat))
    return cat, by_cat[cat]


def _prices_seen(db: Session, room_ids: list[int], start: date, end: date, as_of: date) -> dict[date, list[tuple[int, float]]]:
    """Gece → [(kalan gün, o gün görülen en ucuz kendi fiyatı)], eskiden yeniye."""
    daily: dict[date, dict[int, float]] = defaultdict(dict)
    for (_, stay), obs in all_observations(db, room_ids, start, end, as_of).items():
        for o in obs:
            lead = (stay - o.observed_at.date()).days
            if o.price_eur and lead >= 0:
                daily[stay][lead] = min(o.price_eur, daily[stay].get(lead, o.price_eur))
    return {d: sorted(v.items(), reverse=True) for d, v in daily.items()}


def night_arms(hotel_id: int, nights: list[date], signals: dict[date, DemandSignal], since: date) -> dict[date, int | None]:
    """Gecelerin kurası (demand_model.arm): 0 karşılaştırma gecesi, +1 / −1 fiyat denemesi, None özel gece."""
    return {d: demand_model.arm(str(hotel_id), d, is_special(signals.get(d)), since) for d in nights}


def held_nights(hotel_id: int, nights: list[date], signals: dict[date, DemandSignal], since: date) -> set[date]:
    return {d for d, a in night_arms(hotel_id, nights, signals, since).items() if a == 0}


@dataclass
class HotelPlan:
    fit: demand_model.DemandFit | None = None
    nights: dict[date, demand_model.LevelPlan] = field(default_factory=dict)
    held: set[date] = field(default_factory=set)  # karşılaştırma geceleri
    rooms: int = 0


def plan_hotel(db: Session, hotel: Hotel, as_of: date, start: date, end: date,
               weights: dict[int, float] | None = None) -> HotelPlan:
    """Takvim oda oda bağlı değilse boş plan döner; motor yalnız pazara bakar."""
    cal = ical.sales_calendar(db, hotel, as_of)
    if cal is None:
        return HotelPlan()
    first = max(as_of - timedelta(days=LEARN_DAYS), cal.connected - timedelta(days=30))
    last = max(end, as_of + timedelta(days=demand_model.LEVEL_NIGHTS))
    window = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    signals = demand_map(db, hotel.province, first, last)
    arms = night_arms(hotel.id, window, signals, cal.connected) if measuring(db, hotel.id) else {}
    cat, room_ids = main_rooms(db, hotel)
    comp_ids = compset_ids(db, hotel.id)
    seen = category_price_by_hotel(db, [hotel.id, *comp_ids], cat, first, last, as_of)
    prices = {h: {d: o.price_eur for d, o in v.items() if o.price_eur} for h, v in seen.items()}
    nights = [d for d in window if start <= d <= end]
    spent = room_cost(db, hotel.id)
    fit, plans = demand_model.plan(
        prices.get(hotel.id, {}), {c: prices[c] for c in comp_ids if c in prices},
        {d: b for d in window if (b := cal.bookings(d, as_of))}, _prices_seen(db, room_ids, first, last, as_of),
        cal.rooms, as_of, nights, weights, arms, cal.stays(as_of), cal.arrivals(as_of), spent / (1 - COMMISSION) if spent else None)
    return HotelPlan(fit, plans, {d for d, a in arms.items() if a == 0 and start <= d <= end}, cal.rooms)


def held_between(db: Session, hotel: Hotel, start: date, end: date, today: date) -> set[date]:
    """Otelin karşılaştırma geceleri; takvim oda oda bağlı değilse ya da ölçüm kapalıysa boş."""
    cal = ical.sales_calendar(db, hotel, today)
    if cal is None or not measuring(db, hotel.id):
        return set()
    first = max(start, cal.connected)
    nights = [first + timedelta(days=i) for i in range((end - first).days + 1)]
    return held_nights(hotel.id, nights, demand_map(db, hotel.province, first, end), cal.connected)


def readiness(db: Session, hotel: Hotel, today: date | None = None) -> dict:
    """Ekranlar için: satıştan öğrenmeye yetecek takvim var mı (on), hiç takvim okunuyor mu (shares: normal fiyat kuralı uygulanmaz), eksik ne."""
    fine = sum(f.units for f in ical.feeds_for(db, hotel.id) if f.synced_at and ical.countable(f))
    need = max(ical.MIN_ROOMS, -(-(hotel.room_count or 0) // 2))
    today = today or date.today()
    told = db.get(AppSetting, f"average_rooms:{hotel.id}")
    return {"on": ical.sales_calendar(db, hotel, today) is not None, "shares": ical.hotel_calendar(db, hotel, today) is not None, "rooms": fine, "need": need,
            "measuring": measuring(db, hotel.id), "average": told.value if told else None, "average_fresh": average_full(db, hotel, today) is not None}


# ------------------------------------------------------------------------------------------------ etki ölçümü
def night_results(db: Session, hotel: Hotel, today: date) -> list[impact.NightResult] | None:
    """Sonuçlanan geceler: takvimde kapanan odaların kapandığı günkü fiyatı ÷ oda sayısı ÷ pazar endeksi."""
    cal = ical.sales_calendar(db, hotel, today)
    if cal is None or not measuring(db, hotel.id):
        return None
    first, last = max(cal.connected, today - timedelta(days=MEASURE_DAYS)), today - timedelta(days=1)
    if last < first:
        return []
    window = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    signals = demand_map(db, hotel.province, first, last)
    held = held_nights(hotel.id, window, signals, cal.connected)
    cat, room_ids = main_rooms(db, hotel)
    rivals = {h: {d: o.price_eur for d, o in v.items() if o.price_eur}
              for h, v in category_price_by_hotel(db, compset_ids(db, hotel.id), cat, first, last, last).items()}
    index = demand_model.market_index(rivals)
    seen = _prices_seen(db, room_ids, first, last, today)
    out = []
    for d in window:
        if is_special(signals.get(d)) or d not in index or not seen.get(d):
            continue
        income, filled = 0.0, 0
        for closed, units in cal.closings.get(d, []):
            lead = (d - max(closed or cal.connected, cal.connected)).days
            # kapandığı gün geçerli olan fiyat: o güne kadar görülen son fiyat, yoksa ilk görülen
            filled += units
            income += units * next((p for k, p in reversed(seen[d]) if k >= lead), seen[d][0][1])
        out.append(impact.NightResult(d, d in held, income / cal.rooms / index[d], min(1.0, filled / cal.rooms)))
    return out


def measure(db: Session, hotel: Hotel, today: date | None = None) -> dict:
    """Ölçer ve sonucu saklar. Takvim yoksa ya da ölçüm kapalıysa {'status': 'off'}."""
    today = today or date.today()
    nights = night_results(db, hotel, today)
    if nights is None:
        return {"status": "off"}
    cal = ical.sales_calendar(db, hotel, today)
    res = impact.measure(nights, seed=hotel.id, since=cal.connected if cal else None)
    if not nights:
        return res
    db.add(RoiEstimate(
        hotel_id=hotel.id, period_start=nights[0].night, period_end=nights[-1].night, method=METHOD,
        control_group_size=res["n_control"], details=res,
        confidence=("high" if res["n_control"] >= 40 else "medium") if res.get("significant") else "low"))
    db.flush()
    return res


def latest(db: Session, hotel_id: int) -> RoiEstimate | None:
    return db.execute(select(RoiEstimate).where(RoiEstimate.hotel_id == hotel_id, RoiEstimate.method == METHOD)
                      .order_by(RoiEstimate.created_at.desc(), RoiEstimate.id.desc())).scalars().first()
