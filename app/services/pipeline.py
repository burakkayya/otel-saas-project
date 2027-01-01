"""Veri hattı: otel envanteri, fiyat/oda çekme, envanter olayları, kur, talep,
compset, öneri ve uyum hesapları. Zamanlayıcı ve yönetim paneli bu işleri çağırır."""
from __future__ import annotations

import logging
import statistics
import traceback
from collections.abc import Callable
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    AppSetting,
    FxRate,
    Hotel,
    HotelSettings,
    InventoryEvent,
    JobRun,
    Notification,
    PriceSuggestion,
    RateSnapshot,
    RoomType,
    utcnow,
)
from app.services import backtest as backtest_svc
from app.services import billing, guest_scores, hotel_type, ical, offers, own_sales
from app.services.compset import build_compset
from app.services.demand import refresh_demand
from app.services.market import compset_ids, latest_observations, subscriber_hotels
from app.services.outcomes import evaluate_outcomes, tune_weights
from app.services.pricing import generate_for_hotel
from app.services.providers import ProviderBundle, UsageTracker, get_providers
from app.services.providers.base import HotelInfo, ProviderError
from app.services.regions import active_provinces
from app.services.roi import estimate_did
from app.services.room_mapping import map_room
from app.services.uptake import record_uptake

log = logging.getLogger(__name__)


# --------------------------------------------------------------------------- yardımcılar
def get_setting(db: Session, key: str, default=None):
    row = db.get(AppSetting, key)
    return row.value if row is not None else default


def set_setting(db: Session, key: str, value) -> None:
    row = db.get(AppSetting, key)
    if row is None:
        db.add(AppSetting(key=key, value=value))
    else:
        row.value = value
        row.updated_at = utcnow()
    db.flush()


def fx_for(db: Session, providers: ProviderBundle, day: date) -> dict[str, float]:
    rows = list(db.execute(select(FxRate).where(FxRate.date == day)).scalars())
    if rows:
        return {r.currency: float(r.per_eur) for r in rows}
    rates = providers.fx.rates(day)
    for cur, val in rates.items():
        db.add(FxRate(date=day, currency=cur, per_eur=val, source=providers.mode))
    db.flush()
    return rates


def upsert_hotel(db: Session, info: HotelInfo, providers: ProviderBundle | None = None) -> Hotel:
    h = db.execute(select(Hotel).where(Hotel.source_id == info.source_id)).scalar_one_or_none()
    if h is None:
        h = Hotel(source_id=info.source_id, name=info.name, province=info.province)
        db.add(h)
    h.name = info.name
    h.province = info.province
    h.district = info.district or h.district
    h.address = info.address or h.address
    h.hotel_type = h.hotel_type or info.hotel_type  # elle seçilen tip korunur; kaynak vermiyorsa addan tespit edilir (hotel_type)
    if not get_setting(db, f"star:{h.id}"):  # otelcinin seçtiği yıldız korunur
        h.star_rating = info.star_rating or h.star_rating
    h.room_count = (h.room_count if h.is_subscriber else None) or info.room_count or h.room_count  # abonenin sayısı kaydından ve takvimlerinden gelir
    if info.lat is not None:
        h.lat, h.lng = info.lat, info.lng
    elif providers is not None and h.lat is None:
        place = providers.places.lookup(info.name, info.address, info.province, info.district)
        h.lat, h.lng, h.place_id = place.lat, place.lng, place.place_id
    db.flush()
    return h


def ensure_room_type(db: Session, hotel: Hotel, raw_name: str, cache: dict | None = None) -> RoomType:
    key = (hotel.id, raw_name)
    if cache is not None and key in cache:
        return cache[key]
    rt = db.execute(select(RoomType).where(RoomType.hotel_id == hotel.id, RoomType.raw_name == raw_name)).scalar_one_or_none()
    if rt is None:
        m = map_room(raw_name, hotel_context=f"{hotel.name} ({hotel.star_rating or '?'}*, {hotel_type.label(hotel)})")
        rt = RoomType(hotel_id=hotel.id, raw_name=raw_name, category=m.category, mapped_by=m.mapped_by,
                      confidence=m.confidence, reviewed=False)
        db.add(rt)
        db.flush()
    if cache is not None:
        cache[key] = rt
    return rt


def classify_inventory(prev: int | None, new: int | None) -> str | None:
    if prev is None or new is None:
        return None
    if new == prev:
        return "unchanged"
    if new == 0 and prev > 0:
        return "closed"
    if prev == 0 and new > 0:
        return "reopen"
    if new < prev:
        return "drop"
    return "reopen"


def ingest_rates(
    db: Session, providers: ProviderBundle, hotels: list[Hotel], stay_dates: list[date], observed_at: datetime,
    infos: dict[str, HotelInfo] | None = None, record_events: bool = True,
) -> int:
    """Fiyat ve kalan oda gözlemlerini toplu olarak yazar."""
    fx = fx_for(db, providers, observed_at.date())
    rt_cache: dict = {}
    hotel_rts = {h.id: [] for h in hotels}
    rows = []
    for h in hotels:
        target = (infos or {}).get(h.source_id) or h.source_id
        for stay in stay_dates:
            if stay < observed_at.date():
                continue
            for item in providers.rates.get_rates(target, stay, observed_at.date()):
                rt = ensure_room_type(db, h, item.raw_room_name, rt_cache)
                hotel_rts[h.id].append(rt.id)
                rate = fx.get(item.currency) or 1.0
                rows.append({
                    "room_type_id": rt.id, "stay_date": stay, "observed_at": observed_at,
                    "price_original": item.price, "currency": item.currency,
                    "price_eur": round(item.price / rate, 2) if item.price is not None else None,
                    "available_rooms": item.available_rooms, "source": providers.rates.name,
                })
    if record_events and rows:
        rt_ids = list({r["room_type_id"] for r in rows})
        prev = latest_observations(db, rt_ids, min(stay_dates), max(stay_dates), as_of=observed_at.date() - timedelta(days=1))
        events = []
        for r in rows:
            p = prev.get((r["room_type_id"], r["stay_date"]))
            et = classify_inventory(p.available if p else None, r["available_rooms"])
            if et and et != "unchanged":
                events.append({"room_type_id": r["room_type_id"], "stay_date": r["stay_date"], "observed_at": observed_at,
                               "prev_count": p.available, "new_count": r["available_rooms"], "event_type": et})
        if events:
            db.execute(insert(InventoryEvent), events)
    if rows:
        for i in range(0, len(rows), 5000):
            db.execute(insert(RateSnapshot), rows[i:i + 5000])
    db.flush()
    return len(rows)


DEFAULT_SCAN_SCOPE = "compset"


def scan_scope_hotels(db: Session, only: int | None = None) -> list[Hotel]:
    """Taranacak oteller. 'compset' (varsayılan): yalnızca aboneler ve rakipleri; 'all': taranan illerdeki tüm
    oteller (kontrol grubu ölçümü için gerekli, maliyeti otel sayısıyla büyür)."""
    scope = get_setting(db, "scan_scope", DEFAULT_SCAN_SCOPE)
    if scope == "compset" or only is not None:
        ids: set[int] = set()
        for hid in [h.id for h in subscriber_hotels(db)] if only is None else [only]:
            ids.add(hid)
            ids.update(compset_ids(db, hid))
        if not ids:
            return []
        return list(db.execute(select(Hotel).where(Hotel.id.in_(ids))).scalars())
    return list(db.execute(select(Hotel).where(Hotel.is_active.is_(True), Hotel.province.in_(active_provinces(db)))).scalars())


def notify_big_moves(db: Session, hotel: Hotel, suggestions: list[PriceSuggestion], threshold: float = 12.0) -> int:
    moves = [s for s in suggestions
             if s.rationale and s.rationale.get("change_vs_own_pct") is not None
             and abs(s.rationale["change_vs_own_pct"]) >= threshold and (s.stay_date - date.today()).days <= 21]
    if not moves:
        return 0
    up = sum(1 for s in moves if s.rationale["change_vs_own_pct"] > 0)
    down = len(moves) - up
    body = f"Önümüzdeki 3 haftada {len(moves)} gün için mevcut fiyatınızdan %{threshold:.0f}+ sapan öneri var"
    body += f" ({up} artış, {down} düşüş)."
    db.add(Notification(hotel_id=hotel.id, title="Dikkat gerektiren fiyat önerileri", body=body,
                        level="warning", link="/panel/oneriler?sadece=onemli"))
    return 1


def store_listing_prices(db: Session, infos: dict[str, HotelInfo], observed: datetime, source: str) -> int:
    """Otel listesiyle birlikte gelen tek gecelik fiyatı saklar. Ek istek gerektirmez; takvimi çekilmeyen otelin
    fiyat bandı bilinir, böylece 30 €'luk pansiyon 120 €'luk otele rakip seçilmez."""
    from app.services.providers.live import GOOGLE_ROOM_NAME

    hints = {sid: i for sid, i in infos.items() if i.hint_price and i.hint_date}
    if not hints:
        return 0
    hotels = list(db.execute(select(Hotel).where(Hotel.source_id.in_(hints))).scalars())
    rows = []
    for h in hotels:
        info = hints[h.source_id]
        rt = ensure_room_type(db, h, GOOGLE_ROOM_NAME)
        rows.append({"room_type_id": rt.id, "stay_date": info.hint_date, "observed_at": observed, "price_original": info.hint_price,
                     "currency": "EUR", "price_eur": info.hint_price, "available_rooms": None, "source": source})
    db.execute(delete(RateSnapshot).where(RateSnapshot.observed_at == observed,
                                          RateSnapshot.room_type_id.in_([r["room_type_id"] for r in rows])))
    db.execute(insert(RateSnapshot), rows)
    db.flush()
    return len(rows)


# --------------------------------------------------------------------------- işler
def job_daily(db: Session, today: date | None = None, tracker: UsageTracker | None = None, only: int | None = None) -> tuple[int, str]:
    """only: yalnız bu abone ve rakipleri (yeni kaydın ilk taraması); çevresinden yalnız kendi ilçesi listelenir."""
    today = today or date.today()
    tracker = tracker or UsageTracker()
    providers = get_providers(tracker)
    infos: dict[str, HotelInfo] = {}
    subs = subscriber_hotels(db) if only is None else [db.get(Hotel, only)]
    provinces = active_provinces(db) if only is None else [subs[0].province]
    if hasattr(providers.rates, "add_city"):  # abonenin ilçesi varsayılan listede yoksa çevresi de taransın
        for h in subs:
            providers.rates.add_city(h.province, h.district)
    for prov in provinces:
        near = subs[0].district if only is not None and hasattr(providers.rates, "list_city") else None
        for info in providers.rates.list_city(prov, near) if near else providers.rates.list_hotels(prov):
            infos[info.source_id] = info
            upsert_hotel(db, info, providers)
        db.commit()  # otel satırları ağ istekleri boyunca kilitli kalmasın: otelci bu sırada ayar değiştirebilir
    observed = datetime.combine(today, time(6, 0), tzinfo=timezone.utc)
    store_listing_prices(db, infos, observed, providers.rates.name)
    guest_scores.store(db, infos, today)
    horizon = int(get_setting(db, "horizon_days", settings.horizon_days))
    stays = [today + timedelta(days=i) for i in range(horizon + 1)]
    # Yeni abonenin rakipleri taramadan ÖNCE belirlenir; yoksa ilk gün fiyatları çekilmez ve öneri çıkmaz.
    # Önce kendi fiyatı okunur ki rakipler benzer fiyat düzeyinden seçilsin (takvim bellekte kalır, ikinci istek gitmez)
    fresh = [h for h in subs if not compset_ids(db, h.id)]
    own = [h for h in fresh if h.source_id and only is not None]
    if own:
        ingest_rates(db, providers, own, stays, observed, infos, record_events=False)
    for h in fresh:
        db.flush()
        db.refresh(h)  # otelci bu sırada yıldızını ya da tipini düzeltmiş olabilir
        near = [(i.lat, i.lng) for i in infos.values() if i.district == h.district and i.lat is not None]
        if h.lat is None and near:  # adresten konum bulunamadı: ilçedeki otellerin ortası alınır ki rakip seçilebilsin
            h.lat, h.lng = (statistics.median(p[k] for p in near) for k in (0, 1))
            db.add(Notification(hotel_id=h.id, title="Konumunuz yaklaşık", level="warning", link="/panel/rakipler",
                                body="Adresinizin yerini bulamadık; ilçenizin ortasını kullanıyoruz. Rakiplerinizi kontrol edin."))
        build_compset(db, h, today=today)
        db.commit()  # rakip satırları uzun tarama boyunca kilitli kalmasın
    hotels = [h for h in scan_scope_hotels(db, only) if h.source_id]  # elle kaydolan otelin kaynakta karşılığı yoktur
    # Aynı gün ikinci kez çalıştırılırsa önceki gözlemlerin yerine yazar (idempotent)
    rt_ids = select(RoomType.id).where(RoomType.hotel_id.in_([h.id for h in hotels]))
    db.execute(delete(RateSnapshot).where(RateSnapshot.observed_at == observed, RateSnapshot.room_type_id.in_(rt_ids)))
    db.execute(delete(InventoryEvent).where(InventoryEvent.observed_at == observed, InventoryEvent.room_type_id.in_(rt_ids)))
    if hasattr(providers.rates, "prefetch"):
        providers.rates.prefetch([infos.get(h.source_id) or h.source_id for h in hotels], today)
    n = ingest_rates(db, providers, hotels, stays, observed, infos)
    refresh_offers(db, providers, today, subs)
    for prov in provinces:
        refresh_demand(db, providers.demand, prov, today - timedelta(days=7), today + timedelta(days=horizon), providers.mode)
    sugg = 0
    for h in subs:
        created = generate_for_hotel(db, h, today, today + timedelta(days=horizon), as_of=today)
        sugg += len(created)
        notify_big_moves(db, h, created)
        record_uptake(db, h, since=observed - timedelta(hours=1))
        evaluate_outcomes(db, h, today=today)
    if today.weekday() == 0 and only is None:  # haftalık: sonuçlardan motor ağırlık ayarı
        tune_weights(db, today=today)
    tracker.flush(db, today)
    return n + sugg, f"{len(hotels)} otel tarandı, {n} fiyat gözlemi, {sugg} öneri üretildi ({providers.mode} modu)."


def refresh_offers(db: Session, providers: ProviderBundle, today: date, subs: list[Hotel]) -> int:
    """Abonelerin ve rakiplerinin fiyat kapsamı (oda, kahvaltı): otel başına haftada bir istek, önce aboneler."""
    ids = {c for h in subs for c in compset_ids(db, h.id)} - {h.id for h in subs}
    rivals = {h.id: h for h in db.execute(select(Hotel).where(Hotel.id.in_(ids | {h.id for h in subs})).order_by(Hotel.id)).scalars()}
    n = offers.refresh(db, providers.offers, subs + [h for i, h in rivals.items() if i in ids], today)
    for h in subs:
        offers.sync_rooms(db, h, today)
        db.flush()
        db.refresh(h)
        mine = compset_ids(db, h.id)
        if n and offers.match(db, h, [rivals[c] for c in mine if c in rivals]).apart:
            build_compset(db, h, today=today)  # yeni okuma rakibin farklı kapsam sattığını gösterdi: yerine benzeri aranır
            db.commit()
    return n


SECOND_LOOK_MOVE = 0.08   # gün içi bakışta öneri bu kadar değiştiyse otelciye haber verilir
SAME_PRICE = 0.03         # iki kaynak arasındaki küçük fark değişiklik sayılmaz
PICKUP = 0.15             # son bir saatte doluluğu bu kadar artan gece için öneri hemen yenilenir
PICKUP_DAYS = 14


def job_second_look(db: Session, today: date | None = None, tracker: UsageTracker | None = None) -> tuple[int, str]:
    """Bu gecenin fiyatlarına öğleden sonra bir daha bakar: ilçe başına TEK istek, aynı ilçedeki aboneler paylaşır.
    Sabahtan beri fiyatı değişen ya da satıştan düşen rakip varsa bu gecenin önerisi yenilenir."""
    if not get_setting(db, "second_look", False):
        return 0, "Gün içi ikinci bakış kapalı."
    today = today or date.today()
    tracker = tracker or UsageTracker()
    providers = get_providers(tracker)
    if not hasattr(providers.rates, "night_prices"):
        return 0, "Bu veri kaynağında gün içi bakış yok."
    from app.services.providers.live import GOOGLE_ROOM_NAME

    places: dict[tuple[str, str], list[Hotel]] = {}
    for h in subscriber_hotels(db):
        if h.district:
            places.setdefault((h.province, h.district), []).append(h)
    observed, rows, moved = utcnow(), 0, 0
    for (province, district), subs in places.items():
        try:
            now = providers.rates.night_prices(province, district, today)
        except ProviderError as exc:
            log.warning("Gün içi bakış yapılamadı (%s): %s", district, exc)
            continue
        if sum(p is not None for p in now.values()) < 0.3 * len(now):  # fiyatlar gelmemiş: herkes dolu sanılmasın
            log.warning("Gün içi bakışta fiyat yok denecek kadar az (%s)", district)
            continue
        ids = {c for h in subs for c in compset_ids(db, h.id)} | {h.id for h in subs}
        rooms = {h.id: ensure_room_type(db, h, GOOGLE_ROOM_NAME) for h in db.execute(
            select(Hotel).where(Hotel.id.in_(ids), Hotel.source_id.in_(now))).scalars()}
        last = latest_observations(db, [r.id for r in rooms.values()], today, today, as_of=today)
        changed = set()
        for hid, rt in rooms.items():
            before, price = last.get((rt.id, today)), now[rt.hotel.source_id]
            if before is None or not before.price_eur and not price or before.price_eur and price and abs(price / before.price_eur - 1) < SAME_PRICE:
                continue
            db.add(RateSnapshot(room_type_id=rt.id, stay_date=today, observed_at=observed, price_original=price, currency="EUR",
                                price_eur=price, available_rooms=None, source=providers.rates.name))
            changed.add(hid)
        rows += len(changed)
        db.flush()
        for h in subs:
            if changed & {h.id, *compset_ids(db, h.id)}:
                moved += refresh_night(db, h, today, today, today, "Bu gece gün içinde hareketlendi")
    tracker.flush(db, today)
    return rows, f"{len(places)} ilçeye bakıldı, {rows} otelin bu geceki fiyatı değişmiş, {moved} otele haber verildi."


def refresh_night(db: Session, hotel: Hotel, start: date, end: date, today: date, title: str) -> int:
    """Gecelerin önerisini yeniler; belirgin değişen varsa tek bildirim yazar."""
    def current() -> dict[tuple[int, date], float]:
        q = (select(PriceSuggestion).join(RoomType, RoomType.id == PriceSuggestion.room_type_id)
             .where(RoomType.hotel_id == hotel.id, PriceSuggestion.stay_date.between(start, end)).order_by(PriceSuggestion.created_at, PriceSuggestion.id))
        return {(s.room_type_id, s.stay_date): float(s.suggested_price) for s in db.execute(q).scalars()}

    old = current()
    new = generate_for_hotel(db, hotel, start, end, as_of=today)
    big = [s for s in new if (o := old.get((s.room_type_id, s.stay_date))) and abs(float(s.suggested_price) / o - 1) >= SECOND_LOOK_MOVE
           and s.rationale.get("action") != "hold"]
    if not big:
        return 0
    s = max(big, key=lambda s: abs(float(s.suggested_price) / old[(s.room_type_id, s.stay_date)] - 1))
    db.add(Notification(hotel_id=hotel.id, title=title, level="warning", link="/panel",
                        body=f"{s.stay_date:%d.%m.%Y} için yeni öneri €{float(s.suggested_price):.0f} (önceki €{old[(s.room_type_id, s.stay_date)]:.0f}). {s.rationale['headline']}."))
    return 1


def job_ical(db: Session, today: date | None = None, **_) -> tuple[int, str]:
    today = today or date.today()
    ahead = today + timedelta(days=PICKUP_DAYS)
    before = {h.id: ical.own_occupancy(db, h, today, ahead) for h in subscriber_hotels(db)}
    shut = {h.id: ical.type_calendars(db, h, today) for h in subscriber_hotels(db)}
    ok, failed = ical.sync_all(db)
    db.flush()
    for h in subscriber_hotels(db):
        jumped = [d for d, v in ical.own_occupancy(db, h, today, ahead).items() if d in before[h.id] and v - before[h.id][d] >= PICKUP]
        if jumped:
            refresh_night(db, h, min(jumped), max(jumped), today, "Odalarınız hızla doluyor")
        # Oda tipinin tek bağlantısı: tip yeni kapandıysa ya da açıldıysa o gecelerin önerisi beklemeden yenilenir
        turned = [d for rid, c in ical.type_calendars(db, h, today).items() if rid in shut[h.id] for d in c.closed ^ shut[h.id][rid].closed if today <= d <= ahead]
        if turned:
            refresh_night(db, h, min(turned), max(turned), today, "Oda tipiniz doldu ya da yeniden açıldı")
    raised = sum(billing.check_rooms(db, h) for h in subscriber_hotels(db))
    return ok, f"{ok} takvim eşitlendi, {failed} takvim okunamadı." + (f" {raised} otelin oda sayısı takvime göre yükseltildi." if raised else "")


def job_billing(db: Session, today: date | None = None, **_) -> tuple[int, str]:
    n = billing.run(db, today or date.today())
    return sum(n.values()), (f"{n['reminded']} hatırlatma, {n['started']} otel ücretli döneme geçti, {n['renewed']} abonelik yenilendi, "
                             f"{n['late']} ödeme gecikti.")


def job_demand(db: Session, today: date | None = None, tracker: UsageTracker | None = None) -> tuple[int, str]:
    today = today or date.today()
    tracker = tracker or UsageTracker()
    providers = get_providers(tracker)
    horizon = int(get_setting(db, "horizon_days", settings.horizon_days))
    n = 0
    for prov in active_provinces(db):
        n += refresh_demand(db, providers.demand, prov, today - timedelta(days=7), today + timedelta(days=horizon), providers.mode)
    tracker.flush(db, today)
    return n, f"{n} gün için talep skoru güncellendi."


def job_suggestions(db: Session, today: date | None = None, **_) -> tuple[int, str]:
    today = today or date.today()
    horizon = int(get_setting(db, "horizon_days", settings.horizon_days))
    n = 0
    for h in subscriber_hotels(db):
        n += len(generate_for_hotel(db, h, today, today + timedelta(days=horizon), as_of=today))
    return n, f"{n} öneri üretildi."


def job_compsets(db: Session, today: date | None = None, **_) -> tuple[int, str]:
    hs = subscriber_hotels(db)
    for h in hs:
        build_compset(db, h, today=today)
    return len(hs), f"{len(hs)} abone için rakip seti yeniden hesaplandı (elle eklenenler korundu)."


def job_uptake(db: Session, **_) -> tuple[int, str]:
    n = sum(record_uptake(db, h) for h in subscriber_hotels(db))
    return n, f"{n} yeni uyum gözlemi kaydedildi."


def job_outcomes(db: Session, today: date | None = None, **_) -> tuple[int, str]:
    n = sum(evaluate_outcomes(db, h, today=today) for h in subscriber_hotels(db))
    return n, f"{n} karar birimi için uygulama tespiti ve sonuç ölçümü güncellendi."


def job_tune(db: Session, today: date | None = None, **_) -> tuple[int, str]:
    res = tune_weights(db, today=today)
    if res["changed"]:
        return len(res["changed"]), "Ağırlıklar ayarlandı: " + "; ".join(res["reasons"])
    return 0, f"Ayar gerekmedi (artış örneği {res['n_up']}, indirim örneği {res['n_down']})."


def job_roi(db: Session, today: date | None = None, **_) -> tuple[int, str]:
    n = 0
    for h in subscriber_hotels(db):
        sub = h.active_subscription
        if not sub:
            continue
        own = own_sales.measure(db, h, today)
        res = estimate_did(db, h, sub.started_at, today=today)
        n += 1 if "ok" in (own["status"], res.get("status")) else 0
    return n, f"{n} abone için etki ölçümü güncellendi."


def job_backtest(db: Session, today: date | None = None, **_) -> tuple[int, str]:
    n = 0
    for h in subscriber_hotels(db):
        res = backtest_svc.run_backtest(db, h, today=today)
        if res.get("summary"):
            backtest_svc.store_summary(db, h.id, res)
            n += 1
    return n, f"{n} abone için backtest özeti güncellendi."


JOBS: dict[str, tuple[str, Callable]] = {
    "daily_pipeline": ("Günlük veri hattı (fiyat + talep + öneri + uyum)", job_daily),
    "demand_refresh": ("Talep sinyali yenileme", job_demand),
    "second_look": ("Gün içi ikinci bakış (bu gece)", job_second_look),
    "ical_sync": ("Otel takvimlerini eşitle (iCal)", job_ical),
    "billing": ("Abonelik yenileme ve hatırlatmalar", job_billing),
    "suggestions": ("Fiyat önerisi üretimi", job_suggestions),
    "compset_rebuild": ("Rakip setlerini yeniden hesapla", job_compsets),
    "uptake": ("Öneriye uyum hesabı", job_uptake),
    "outcomes": ("Uygulama tespiti ve sonuç ölçümü", job_outcomes),
    "weights_tune": ("Motor ağırlıklarını sonuçlarla ayarla", job_tune),
    "roi_did": ("Etki ölçümü (karşılaştırma geceleri, kontrol otelleri)", job_roi),
    "backtest": ("Backtest özetleri", job_backtest),
}


def run_job(db: Session, name: str, trigger: str = "manual", **kwargs) -> JobRun:
    if name not in JOBS:
        raise KeyError(name)
    run = JobRun(job_name=name, status="running", trigger=trigger, started_at=utcnow())
    db.add(run)
    db.commit()
    try:
        records, message = JOBS[name][1](db, **kwargs)
        run.status, run.records, run.message = "success", records, message
    except Exception as exc:  # noqa: BLE001 - iş hatası kaydedilip yönetime gösterilir
        db.rollback()
        log.exception("İş başarısız: %s", name)
        run = db.get(JobRun, run.id)
        run.status = "failed"
        run.message = f"{type(exc).__name__}: {exc}\n{traceback.format_exc()[-1500:]}"
    run.finished_at = utcnow()
    db.commit()
    return run


def ensure_hotel_settings(db: Session, hotel: Hotel) -> HotelSettings:
    if hotel.settings is None:
        hotel.settings = HotelSettings(hotel_id=hotel.id)
        db.flush()
    return hotel.settings
