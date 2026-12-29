"""Ücretsiz fiyat raporu: üye olmayan otelcinin önümüzdeki 30 gecede rakiplerine göre yeri.

Kişisel veri istenmez. Canlı modda her yeni rapor ücretli istek yaptığı için (otel araması, ilçe listesi, en çok 9 fiyat
takvimi) günlük sınır vardır ve her otele bir kez rapor hazırlanır. Rapor fiyat önermez, durumu gösterir.
"""
from __future__ import annotations

import difflib
import logging
import secrets
import statistics
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal
from app.models import AppSetting, Hotel, RateSnapshot, RoomType, utcnow
from app.services import offers
from app.services.compset import haversine_km, rank_candidates
from app.services.market import category_price_by_hotel
from app.services.pipeline import get_setting, ingest_rates, set_setting, store_listing_prices, upsert_hotel
from app.services.providers import ProviderBundle, UsageTracker, get_providers
from app.services.providers.base import HotelInfo, ProviderError
from app.services.regions import region, scan_cities
from app.services.room_mapping import normalize

log = logging.getLogger(__name__)

NIGHTS = 30
NEAR = 0.05          # rakiplerin ortasına bu kadar yakın fiyat "aynı düzey" sayılır
CLASS_GAP = 0.30     # alışılmış fark bundan büyükse otel başka bir fiyat sınıfındadır; fark hata sayılmaz
MIN_RIVALS = 3       # bir gecenin karşılaştırılması için fiyat veren en az rakip
MIN_NIGHTS = 5       # sonuç cümlesi için karşılaştırılabilen en az gece
REUSE_DAYS, KEEP_DAYS = 3, 30
STUCK = timedelta(minutes=10)
FRESH = timedelta(hours=36)
GENERIC = set("otel oteli hotel hotels butik boutique resort spa pansiyon suites suite apart the and ve by".split())


# --------------------------------------------------------------------------- günlük sınır
def take(db: Session, kind: str, limit: int) -> bool:
    """Günün hakkından bir tane kullanır; hak bittiyse False. Web birden çok süreçle çalıştığı için sayaç veritabanındadır."""
    row = db.execute(select(AppSetting).where(AppSetting.key == "report_quota").with_for_update()).scalar_one_or_none()
    today = date.today().isoformat()
    used = dict(row.value) if row and row.value.get("day") == today else {"day": today}
    if used.get(kind, 0) >= limit:
        db.rollback()
        return False
    used[kind] = used.get(kind, 0) + 1
    set_setting(db, "report_quota", used)
    db.commit()
    return True


# --------------------------------------------------------------------------- otel arama
def name_score(typed: str, name: str) -> float:
    a, b = normalize(typed), normalize(name)
    words = set(a.split()) - GENERIC
    if words and words <= set(b.split()):  # "Mavi" yazan "Mavi Bodrum Boutique Hotel"i bulsun
        return 1.0 if a == b else 0.9
    return difflib.SequenceMatcher(None, a, b).ratio()


def _candidate(info: HotelInfo) -> dict:
    return {"source_id": info.source_id, "name": info.name, "province": info.province, "district": info.district,
            "lat": info.lat, "lng": info.lng, "star": info.star_rating, "price": info.hint_price,
            "night": info.hint_date.isoformat() if info.hint_date else None}


def tidy_district(province: str, typed: str) -> str:
    """Bilinen ilçeyse listedeki yazımı ("bodrum" -> "Bodrum"): aynı ilçe iki kez aranmasın."""
    typed = " ".join(typed.split())[:60]
    return next((c for c in scan_cities(province) if normalize(c) == normalize(typed)), typed)


def find_hotels(db: Session, name: str, province: str, district: str, unlimited: bool = False, quota: str = "search") -> list[dict]:
    """Önce kendi kayıtlarımız; iyi bir eşleşme yoksa ve sağlayıcı arama yapabiliyorsa Google'da ad araması."""
    known = []
    for h in db.execute(select(Hotel).where(Hotel.province == province, Hotel.source_id.is_not(None), Hotel.is_active.is_(True))).scalars():
        score = name_score(name, h.name)
        if score >= 0.6:
            same = bool(h.district) and normalize(h.district) == normalize(district)
            known.append((score + 0.1 * same, score, HotelInfo(
                h.source_id, h.name, h.province, h.district or district, star_rating=h.star_rating,
                lat=float(h.lat) if h.lat is not None else None, lng=float(h.lng) if h.lng is not None else None)))
    known.sort(key=lambda k: k[0], reverse=True)
    infos = [k[2] for k in known[:5]]
    if not any(k[1] >= 0.85 for k in known):
        tracker = UsageTracker()
        rates = get_providers(tracker).rates
        if hasattr(rates, "search_hotels") and (take(db, quota, settings.report_daily_limit * 3) or unlimited):
            center = region(province)
            try:
                found = [i for i in rates.search_hotels(name, province, district)
                         if i.lat is None or haversine_km(center[0], center[1], i.lat, i.lng) <= 200]
            except ProviderError as exc:
                log.warning("Rapor için otel araması başarısız: %s", exc)
                found = []
            seen = {i.source_id for i in infos}
            infos = ([i for i in found if i.source_id not in seen] + infos)[:5]
            tracker.flush(db)
            db.commit()
    return [_candidate(i) for i in infos]


# --------------------------------------------------------------------------- rapor kaydı
def load(db: Session, token: str) -> dict | None:
    data = get_setting(db, f"report:{token}")
    if not data:
        return None
    age = utcnow() - datetime.fromisoformat(data["at"])
    if data["status"] == "preparing" and age > STUCK:
        return {**data, "status": "failed"}
    return {**data, "status": "expired"} if age > timedelta(days=KEEP_DAYS) else data


def open_report(db: Session, cand: dict, unlimited: bool = False) -> tuple[str | None, str]:
    """(rapor adresi, durum). Her otelin tek ücretsiz raporu vardır; hazırlanamayan ya da boş çıkan rapor haktan düşmez.

    new: yeni rapor hazırlanacak · old: otelin var olan raporu · used: hak kullanıldı, raporun süresi doldu · full: günün sınırı doldu.
    Yönetici (unlimited) sınırlara takılmaz ve üç günden eski raporu yenileyebilir."""
    key = f"report_of:{cand['source_id']}"
    ref = get_setting(db, key) or {}
    old = load(db, ref["token"]) if ref else None
    if old and old["status"] in ("preparing", "ready", "empty"):
        recent_enough = utcnow() - datetime.fromisoformat(old["at"]) < timedelta(days=REUSE_DAYS)
        if recent_enough or (old["status"] == "ready" and not unlimited):
            return ref["token"], "old"
    if ref.get("used") and not unlimited:
        return None, "used"
    if not (take(db, "report", settings.report_daily_limit) or unlimited):
        return None, "full"
    for row in db.execute(select(AppSetting).where(AppSetting.key.like("report:%"),  # "report_of" kalır: hak bir kezdir
                                                   AppSetting.updated_at < utcnow() - timedelta(days=KEEP_DAYS))).scalars():
        db.delete(row)
    token = secrets.token_urlsafe(9)
    set_setting(db, f"report:{token}", {"status": "preparing", "at": utcnow().isoformat(), "hotel": cand})
    set_setting(db, key, {"token": token, "used": bool(ref.get("used"))})
    db.commit()
    return token, "new"


def recent(db: Session, limit: int = 20) -> list[dict]:
    """Yönetim ekranı: son istenen raporlar (aranacak oteller)."""
    rows = db.execute(select(AppSetting).where(AppSetting.key.like("report:%")).order_by(AppSetting.updated_at.desc()).limit(limit)).scalars()
    return [{"token": r.key.split(":", 1)[1], **{k: r.value[k] for k in ("status", "at", "hotel")}} for r in rows]


# --------------------------------------------------------------------------- hazırlama
def _fresh(db: Session, hotel_ids: list[int], start: date, end: date) -> set[int]:
    """Bu aralıkta yakın zamanda taranmış oteller: fiyatı yeniden çekilmez."""
    q = select(RoomType.hotel_id).join(RateSnapshot, RateSnapshot.room_type_id == RoomType.id).where(
        RoomType.hotel_id.in_(hotel_ids), RateSnapshot.stay_date.between(start, end), RateSnapshot.observed_at >= utcnow() - FRESH,
    ).group_by(RoomType.hotel_id).having(func.count(func.distinct(RateSnapshot.stay_date)) >= NIGHTS * 2 / 3)
    return set(db.execute(q).scalars())


def _collect(db: Session, providers: ProviderBundle, hotels: list[Hotel], days: list[date]) -> None:
    done = _fresh(db, [h.id for h in hotels], days[0], days[-1])
    todo = [h for h in hotels if h.id not in done and h.source_id]
    if not todo:
        return
    db.commit()  # ağ beklenirken veritabanı kilitli kalmasın
    if hasattr(providers.rates, "prefetch"):
        providers.rates.prefetch([h.source_id for h in todo], date.today())
    ingest_rates(db, providers, todo, days, utcnow(), record_events=False)
    db.commit()


def prepare(token: str) -> None:
    """Arka plan işi: fiyatları toplar, raporu yazar. Hata olursa rapor "failed" olur, sayfa tekrar denemeyi önerir."""
    with SessionLocal() as db:
        data = get_setting(db, f"report:{token}")
        tracker = UsageTracker()
        try:
            result = _prepare(db, get_providers(tracker), data["hotel"])
        except Exception:  # noqa: BLE001 - ziyaretçi sayfası yarım kalmasın
            log.exception("Fiyat raporu hazırlanamadı")
            db.rollback()
            result = {"status": "failed"}
        set_setting(db, f"report:{token}", {**data, **result})
        if result["status"] == "ready":
            set_setting(db, f"report_of:{data['hotel']['source_id']}", {"token": token, "used": True})
        tracker.flush(db)
        db.commit()


def _prepare(db: Session, providers: ProviderBundle, cand: dict) -> dict:
    observed = utcnow()
    info = HotelInfo(cand["source_id"], cand["name"], cand["province"], cand["district"], cand["lat"], cand["lng"], cand["star"],
                     hint_price=cand["price"], hint_date=date.fromisoformat(cand["night"]) if cand["night"] else None)
    hotel = db.execute(select(Hotel).where(Hotel.source_id == info.source_id)).scalar_one_or_none() or upsert_hotel(db, info)
    days = [date.today() + timedelta(days=i) for i in range(1, NIGHTS + 1)]
    _collect(db, providers, [hotel], days)  # önce kendi fiyatı: rakipler benzer fiyat bandından seçilsin
    if hasattr(providers.rates, "list_city") and cand["district"]:
        infos = {i.source_id: i for i in providers.rates.list_city(cand["province"], cand["district"])}
        known = set(db.execute(select(Hotel.source_id).where(Hotel.source_id.in_(infos))).scalars())
        for sid, i in infos.items():
            if sid not in known:  # var olan kayıt, ziyaretçinin yazdığı ilçeyle değiştirilmez
                upsert_hotel(db, i)
        store_listing_prices(db, infos, observed, providers.rates.name)
        db.commit()
    ranked = [c for c in rank_candidates(db, hotel)[0] if c.hotel.source_id][:settings.compset_size]
    _collect(db, providers, [c.hotel for c in ranked], days)
    offers.refresh(db, providers.offers, [hotel, *(c.hotel for c in ranked)], spare=offers.SPARE)
    same = offers.match(db, hotel, [c.hotel for c in ranked])
    prices = offers.scaled(category_price_by_hotel(db, [hotel.id] + [c.hotel.id for c in ranked], "standard", days[0], days[-1]), same.factor)

    def row(hid: int) -> list[float | None]:
        return [prices[hid][d].price_eur if d in prices.get(hid, {}) else None for d in days]

    rivals = [{"name": c.hotel.name, "km": c.distance_km, "star": c.hotel.star_rating, "prices": row(c.hotel.id),
               "board": same.boards.get(c.hotel.id), "converted": c.hotel.id in same.factor,
               "lat": float(c.hotel.lat) if c.hotel.lat is not None else None,
               "lng": float(c.hotel.lng) if c.hotel.lng is not None else None} for c in ranked]
    rivals = [r for r in rivals if any(r["prices"])]
    out = {"at": observed.isoformat(), "demo": settings.is_demo, "start": days[0].isoformat(), "own": row(hotel.id), "rivals": rivals, "board": same.own, "share": same.share}
    comparable = sum(1 for i in range(NIGHTS) if sum(1 for r in rivals if r["prices"][i]) >= MIN_RIVALS)
    return {**out, "status": "ready" if comparable >= MIN_NIGHTS else "empty"}


# --------------------------------------------------------------------------- okuma
def _ticks(lo: float, hi: float) -> list[int]:
    step = next((s for s in (5, 10, 20, 25, 50, 100, 200, 250, 500, 1000) if (hi - lo) / s <= 4), 2000)
    first, last = int(lo // step) * step, -int(-hi // step) * step
    return list(range(first, max(last, first + step) + 1, step))


def view(data: dict) -> dict:
    """Ekranda gösterilen her şey: geceler, sayılar, sonuç cümlesi, otel sıralaması."""
    start = date.fromisoformat(data["start"])
    rivals, nights = data["rivals"], []
    usual = [r for r in rivals if sum(1 for p in r["prices"] if p) >= NIGHTS / 2]  # çoğu gece satışta olan rakipler
    for i, own in enumerate(data["own"]):
        seen = sorted(r["prices"][i] for r in rivals if r["prices"][i])
        n = {"date": start + timedelta(days=i), "own": own, "count": len(seen), "mid": None, "gap": None, "side": None,
             "closed": len(usual) >= MIN_RIVALS and sum(1 for r in usual if not r["prices"][i]) > len(usual) / 2}
        if len(seen) >= MIN_RIVALS:
            most = seen[1:-1] if len(seen) >= 6 else seen  # tek bir uç otel aralığı şişirmesin
            n.update(mid=statistics.median(seen), lo=most[0], hi=most[-1])
            if own:
                n["gap"] = own / n["mid"] - 1
                n["side"] = "near" if abs(n["gap"]) <= NEAR else "low" if n["gap"] < 0 else "high"
        nights.append(n)
    compared = [n for n in nights if n["side"]]
    count = {s: sum(1 for n in compared if n["side"] == s) for s in ("low", "near", "high")}
    total = len(compared)
    usual_gap = statistics.median(n["gap"] for n in compared) if compared else 0.0
    apart = total >= MIN_NIGHTS and abs(usual_gap) > CLASS_GAP
    if total < MIN_NIGHTS:
        lead, mean = "none", "Otelinizin fiyatı herkese açık aramada görünmüyor. Bu geceler satışa kapalı olabilir ya da otel aramada farklı bir adla duruyor olabilir."
        say = "Fiyatınızı bulamadık, rakiplerinizinki burada"
    elif apart:
        side = "üstünde" if usual_gap > 0 else "altında"
        lead, say = "class", f"Fiyatınız çevrenizin belirgin {side}"
        mean = (f"Çoğu gece rakiplerin ortasının yaklaşık %{abs(usual_gap) * 100:.0f} {side} satıyorsunuz. Bu kadar düzenli bir fark genellikle "
                "otelin sınıfından gelir, fiyat hatasından değil. Farkın alışılmıştan saptığı gecelere bakın.")
    elif count["low"] >= total / 2:
        lead, say = "low", f"{count['low']} gece rakiplerinizin altındasınız"
        mean = "Altta kalmak her zaman hata değildir. Ama dolacak bir gecede odayı gereğinden ucuza veriyor olabilirsiniz."
    elif count["high"] >= total / 2:
        lead, say = "high", f"{count['high']} gece rakiplerinizin üstündesiniz"
        mean = "Üstte olmak her zaman hata değildir. Ama boş kalan gecelerde misafiri rakibinize kaptırıyor olabilirsiniz."
    elif count["near"] >= total / 2:
        lead, say = "near", f"{count['near']} gece rakiplerinizle aynı düzeydesiniz"
        mean = "Genel düzeyiniz çevrenizle uyumlu. Fark, ayrıştığınız gecelerde."
    else:
        lead, say = "mixed", f"{count['low']} gece rakiplerinizin altında, {count['high']} gece üstündesiniz"
        mean = "Fiyatınız geceden geceye rakiplerinizden farklı hareket ediyor. En çok ayrıştığınız gecelerden başlayın."
    shown = [v for n in nights if n["mid"] for v in (n["lo"], n["hi"], n["own"]) if v]
    ticks = _ticks(min(shown), max(shown))
    span = ticks[-1] - ticks[0]

    def pos(v: float | None) -> float | None:
        return round((v - ticks[0]) / span * 100, 1) if v else None

    for n in nights:
        n["y"] = {k: pos(n[k]) for k in ("own", "mid", "lo", "hi")} if n["mid"] else None
    base = usual_gap if apart else 0.0  # öne çıkan geceler: rakiplerden ya da (başka sınıftaysa) kendi alışılmış farkından sapanlar
    ladder = [{"name": r["name"], "km": r["km"], "star": r["star"], "me": False, "rank": k, "board": r.get("board"), "converted": r.get("converted"), "typical": statistics.median([p for p in r["prices"] if p]),
               "nights": sum(1 for p in r["prices"] if p)} for k, r in enumerate(rivals, 1)]
    mine = [p for p in data["own"] if p]
    if mine:
        ladder.append({"name": data["hotel"]["name"], "km": None, "star": data["hotel"]["star"], "me": True, "rank": None, "board": data.get("board"), "converted": False,
                       "typical": statistics.median(mine), "nights": len(mine)})
    ladder.sort(key=lambda r: -r["typical"])
    return {"nights": nights, "count": count, "total": total, "lead": lead, "say": say, "mean": mean, "ladder": ladder,
            "ticks": [(t, pos(t) or 0) for t in ticks], "closed": sum(1 for n in nights if n["closed"]),
            "missing": sum(1 for n in nights if n["mid"] and not n["own"]),
            "peaks": sorted(sorted((n for n in compared if abs(n["gap"] - base) > NEAR), key=lambda n: -abs(n["gap"] - base))[:3], key=lambda n: n["date"])}
