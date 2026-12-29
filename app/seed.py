"""Demo veri tohumu. Boş bir veritabanını, tüm ekranların dolu görüneceği şekilde
gerçekçi (kurgusal) verilerle doldurur. Gerçek veri modunda yalnızca temel
kayıtlar (paketler, yönetici, uyumluluk listesi) oluşturulur."""
from __future__ import annotations

import logging
import math
import random
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    AuditLog,
    ComplianceItem,
    Hotel,
    IcalFeed,
    Invoice,
    JobRun,
    Notification,
    Plan,
    PriceSuggestion,
    RateSnapshot,
    Subscription,
    User,
    utcnow,
)
from app.security import hash_password
from app.services import backtest as backtest_svc
from app.services import offers, own_sales
from app.services.billing import DUE_DAYS, plan_for_rooms
from app.services.compset import build_compset, set_feedback
from app.services.costs import ensure_provider_costs
from app.services.demand import refresh_demand
from app.services.ical import MAX_FEEDS
from app.services.market import _aware, compset_ids
from app.services.occupancy import hotel_occupancy
from app.services.outcomes import evaluate_outcomes
from app.services.pipeline import ensure_hotel_settings, ingest_rates, set_setting, upsert_hotel
from app.services.pricing import MODEL_VERSION, generate_for_hotel
from app.services.providers import UsageTracker, get_providers
from app.services.providers.demo import DISTRICTS
from app.services.roi import estimate_did
from app.services.seasonality import monthly_coefficients
from app.services.uptake import record_uptake, uptake_stats

log = logging.getLogger(__name__)

# Bütün paketlerde aynı motor, aynı rakip sayısı ve aynı ufuk vardır; paketi yalnız oda sayısı belirler.
_SAME = dict(max_competitors=12, max_room_types=8, horizon_days=60)
PLANS = [
    dict(code="baslangic", name="Küçük", target="1–15 oda", monthly_price_eur=29, sort_order=1, features=[], **_SAME),
    dict(code="profesyonel", name="Orta", target="16–40 oda", monthly_price_eur=59, sort_order=2, features=[], **_SAME),
    dict(code="buyuk", name="Büyük", target="41–100 oda", monthly_price_eur=119, sort_order=3, features=[], **_SAME),
    dict(code="resort", name="Resort ve Zincir", target="101 oda ve üzeri", monthly_price_eur=249, sort_order=4, features=[], **_SAME),
]

COMPLIANCE = [
    ("data_source_terms", "Veri kaynakları (DataForSEO, SerpApi) kullanım koşulları ve izleme amaçlı kullanım yazılı olarak teyit edildi", "high"),
    ("ota_commercial_use", "Booking.com ve aggregator verilerinin ticari kullanım durumu teyit edildi", "high"),
    ("amadeus_terms", "SerpApi ile alınan uçuş fiyatının talep sinyali olarak ticari kullanımı teyit edildi", "medium"),
    ("predicthq_terms", "PredictHQ Developer Plan ticari kullanım kapsamı teyit edildi", "medium"),
    ("google_caching", "Google Places ve Distance Matrix önbellekleme ve saklama kısıtları kontrol edildi", "medium"),
    ("kvkk", "Kişisel veri (otel yetkilisi iletişim bilgisi) için KVKK uyumu değerlendirildi", "high"),
    ("contracts", "Abonelik sözleşmesi ve gizlilik politikası hazırlandı (hukukçu onayı)", "high"),
]

SUBSCRIBER_PICKS = [
    # (il, ilçe, tercih edilen tip, abonelik kaç gün önce, uyum eğilimi)
    ("Muğla", "Bodrum", "boutique", 49, 0.80),
    ("Muğla", "Bodrum", "resort", 42, 0.65),
    ("Muğla", "Fethiye", "midscale", 42, 0.55),
    ("Muğla", "Marmaris", "resort", 35, 0.70),
    ("Muğla", "Datça", "pension", 28, 0.45),
    ("Muğla", "Dalyan", "boutique", 21, 0.60),
    ("Antalya", "Belek", "resort", 42, 0.75),
    ("Antalya", "Kaş", "boutique", 28, 0.50),
    ("İstanbul", "Beyoğlu", "boutique", 98, 0.70),
    ("Nevşehir", "Göreme", "boutique", 30, 0.65),
    ("Bursa", "Uludağ", "midscale", 24, 0.55),
]


# Önceki sürümlerin varsayılan paketleri (fiyat, maddeler). Yönetici değiştirmemişse güncel pakete taşınır.
_OLD_DEFAULTS = {
    "baslangic": (49, [["5 rakiplik compset", "2 oda kategorisi", "30 günlük öneri ufku", "Günlük e-posta özeti"],
                       ["5 rakiplik rakip seti", "2 oda kategorisi", "30 günlük öneri ufku", "Günlük panel özeti (e-posta yakında)"]]),
    "profesyonel": (129, [["8 rakiplik compset", "4 oda kategorisi", "60 günlük öneri ufku", "Talep sinyalleri", "Backtest raporu"],
                          ["8 rakiplik rakip seti", "4 oda kategorisi", "60 günlük öneri ufku", "Talep sinyalleri", "Backtest raporu"]]),
    "resort": (349, [["12 rakiplik compset", "Sınırsız oda kategorisi", "90 günlük öneri ufku", "Kontrol grubu etki ölçümü",
                      "Öncelikli destek"],
                     ["12 rakiplik rakip seti", "8 oda kategorisi", "90 günlük öneri ufku",
                      "Kontrol grubu ile tahmini etki ölçümü", "Öncelikli destek"]]),
}


def ensure_base(db: Session) -> None:
    """Her ortamda gerekli temel kayıtlar."""
    for p in PLANS:
        existing = db.execute(select(Plan).where(Plan.code == p["code"])).scalar_one_or_none()
        if existing is None:
            db.add(Plan(**p))
        elif p["code"] in _OLD_DEFAULTS:
            price, texts = _OLD_DEFAULTS[p["code"]]
            if float(existing.monthly_price_eur) == price and list(existing.features or []) in texts:
                for key, value in p.items():
                    setattr(existing, key, value)
    if db.execute(select(User).where(User.email == settings.admin_email)).scalar_one_or_none() is None:
        db.add(User(email=settings.admin_email, password_hash=hash_password(settings.admin_password),
                    full_name="Sistem Yöneticisi", role="admin"))
    for key, title, risk in COMPLIANCE:
        if db.execute(select(ComplianceItem).where(ComplianceItem.key == key)).scalar_one_or_none() is None:
            db.add(ComplianceItem(key=key, title=title, risk=risk))
    ensure_provider_costs(db)
    from app.services.pipeline import DEFAULT_SCAN_SCOPE, get_setting
    if get_setting(db, "model_version") in (None, "v2.0-market"):
        set_setting(db, "model_version", MODEL_VERSION)
    if get_setting(db, "scan_scope") is None:
        set_setting(db, "scan_scope", DEFAULT_SCAN_SCOPE)
    if get_setting(db, "horizon_days") is None:
        set_setting(db, "horizon_days", settings.horizon_days)
    db.commit()


def _observation_plan(today: date, history_days: int, horizon: int) -> dict[date, list[date]]:
    """Hangi gözlem gününde hangi konaklama tarihlerinin tarandığı."""
    leads = (30, 14, 7, 1)
    plan: dict[date, set[date]] = defaultdict(set)
    first_stay = today - timedelta(days=history_days)
    last_stay = today + timedelta(days=horizon)
    d = first_stay
    while d <= last_stay:
        for lead in leads:
            obs = d - timedelta(days=lead)
            if obs <= today:
                plan[obs].add(d)
        d += timedelta(days=1)
    # Son iki haftada gelecek tarihler haftalık tam tarama (7 günlük trend için)
    for back in (14, 7, 0):
        obs = today - timedelta(days=back)
        for i in range(horizon + 1):
            stay = today + timedelta(days=i)
            if stay >= obs:
                plan[obs].add(stay)
    return {k: sorted(v) for k, v in sorted(plan.items())}


def _pick_subscribers(db: Session, scale: float) -> list[tuple[Hotel, int, float]]:
    picks = []
    used: set[int] = set()
    for prov, dist, htype, ago, adoption in SUBSCRIBER_PICKS:
        q = select(Hotel).where(Hotel.province == prov).order_by(Hotel.id)
        cands = list(db.execute(q).scalars())
        cands = [h for h in cands if h.id not in used]
        best = next((h for h in cands if h.district == dist and h.hotel_type == htype), None) \
            or next((h for h in cands if h.district == dist), None) \
            or next((h for h in cands if h.hotel_type == htype), None) \
            or (cands[0] if cands else None)
        if best is None:
            continue
        used.add(best.id)
        picks.append((best, ago, adoption))
        if scale < 0.5 and len(picks) >= 3:
            break
    return picks


DEMO_SENSITIVITY = 1.8  # demo misafirinin fiyat duyarlılığı: fiyat %10 artınca satış yaklaşık %17 azalır


def _demo_calendars(db: Session, hotel: Hotel, start: date, today: date, horizon: int, rng: random.Random) -> list[IcalFeed]:
    """DEMO: otelin her odası için takvim. Gecenin satışı, satış kanalındaki kalan odadan çıkarılan doluluktur."""
    rooms = min(hotel.room_count or 20, MAX_FEEDS)
    first, last = start - timedelta(days=7), today + timedelta(days=horizon)
    busy: list[dict[str, str]] = [{} for _ in range(rooms)]
    before: dict[date, float] = {}
    known: dict[date, date] = {}
    as_of = start - timedelta(days=30)
    while as_of <= today:
        for d, o in hotel_occupancy(db, [hotel.id], max(as_of, first), last, as_of).get(hotel.id, {}).items():
            sold, had = round(o.occ * rooms), int(before.get(d, 0))
            for k in range(had, sold):
                span = max(1, (as_of - known.get(d, as_of - timedelta(days=6))).days)
                seen = as_of - timedelta(days=rng.randrange(span))
                busy[(k + d.toordinal() // 3) % rooms][d.isoformat()] = seen.isoformat() if seen >= start else ""
            before[d], known[d] = max(had, sold), as_of
        as_of += timedelta(days=2)
    feeds = [IcalFeed(hotel_id=hotel.id, label=f"Oda {101 + i}", url=f"demo:oda-{101 + i}", units=1, busy=dict(sorted(b.items())),
                      synced_at=utcnow(), created_at=datetime.combine(start, time(5, 0), tzinfo=timezone.utc)) for i, b in enumerate(busy)]
    db.add_all(feeds)
    db.flush()
    return feeds


def _own_night_prices(db: Session, hotel: Hotel, start: date) -> dict[date, float]:
    _, ids = own_sales.main_rooms(db, hotel)
    return {stay: float(p) for stay, p in db.execute(
        select(RateSnapshot.stay_date, func.avg(RateSnapshot.price_eur)).where(
            RateSnapshot.room_type_id.in_(ids), RateSnapshot.observed_at >= datetime.combine(start, time(0), tzinfo=timezone.utc),
            RateSnapshot.price_eur.is_not(None)).group_by(RateSnapshot.stay_date))}


def _react(feeds: list[IcalFeed], old: dict[date, float], new: dict[date, float], start: date, rng: random.Random) -> None:
    """DEMO: uygulanan öneri satışı da değiştirsin. Pahalanan gecede bazı satışlar silinir, ucuzlayanda eklenir."""
    for d, was in old.items():
        change = math.exp(-DEMO_SENSITIVITY * (new.get(d, was) / was - 1)) - 1
        key = d.isoformat()
        for f in feeds:
            closed = (f.busy or {}).get(key)
            if closed and change < 0 and rng.random() < -change:
                f.busy = {k: v for k, v in f.busy.items() if k != key}
            elif closed is None and change > 0 and rng.random() < change * sum(key in (x.busy or {}) for x in feeds) / len(feeds):
                f.busy = {**(f.busy or {}), key: max(start, d - timedelta(days=rng.randrange(1, 15))).isoformat()}


def _simulate_adoption(db: Session, hotel: Hotel, start: date, adoption: float, rng: random.Random,
                       held: set[date] = frozenset()) -> int:
    """DEMO: abone otelin önerilerin bir kısmını uyguladığını simüle eder. Karşılaştırma gecelerinde fiyat değişmez."""
    rt_ids = [r.id for r in hotel.room_types]
    sugg: dict[tuple[int, date], list[tuple[datetime, float]]] = defaultdict(list)
    for rt, stay, created, price in db.execute(
        select(PriceSuggestion.room_type_id, PriceSuggestion.stay_date, PriceSuggestion.created_at,
               PriceSuggestion.suggested_price).where(PriceSuggestion.room_type_id.in_(rt_ids))
    ):
        sugg[(rt, stay)].append((_aware(created), float(price)))
    for v in sugg.values():
        v.sort()
    start_dt = datetime.combine(start, time(0), tzinfo=timezone.utc)
    snaps = db.execute(
        select(RateSnapshot.id, RateSnapshot.room_type_id, RateSnapshot.stay_date, RateSnapshot.observed_at,
               RateSnapshot.price_eur, RateSnapshot.price_original)
        .where(RateSnapshot.room_type_id.in_(rt_ids), RateSnapshot.observed_at >= start_dt,
               RateSnapshot.price_eur.is_not(None))
    ).all()
    changed = 0
    for sid, rt, stay, obs, price_eur, price_orig in snaps:
        lst = sugg.get((rt, stay))
        if not lst or stay in held:
            continue
        obs = _aware(obs)
        prior = [p for c, p in lst if c <= obs - timedelta(hours=1)]
        if not prior or rng.random() > adoption:
            continue
        new_eur = round(prior[-1] * (1 + rng.uniform(-0.02, 0.02)), 2)
        ratio = float(price_orig) / float(price_eur) if price_eur else 1.0
        db.execute(update(RateSnapshot).where(RateSnapshot.id == sid).values(
            price_eur=new_eur, price_original=round(new_eur * ratio, 2)))
        changed += 1
    db.flush()
    return changed


def seed_demo(db: Session, scale: float = 1.0, history_days: int = 120, horizon: int = 60, today: date | None = None,
              verbose: bool = False) -> dict:
    today = today or date.today()
    ensure_base(db)
    if db.execute(select(func.count(Hotel.id))).scalar():
        return {"skipped": True, "reason": "Veritabanında zaten otel var."}
    t0 = utcnow()
    run = JobRun(job_name="seed_demo", status="running", trigger="seed", started_at=t0)
    db.add(run)
    db.commit()
    rng = random.Random(42)
    set_setting(db, "horizon_days", horizon)

    tracker = UsageTracker()
    providers = get_providers(tracker, scale=scale)
    infos = {}
    hotels: list[Hotel] = []
    for prov in DISTRICTS:
        for info in providers.rates.list_hotels(prov):
            infos[info.source_id] = info
            hotels.append(upsert_hotel(db, info, providers))
    tracker.flush(db, today - timedelta(days=history_days + 30))
    db.commit()
    if verbose:
        print(f"  {len(hotels)} otel oluşturuldu")

    plan = _observation_plan(today, history_days, horizon)
    total_rows = 0
    for obs_day, stays in plan.items():
        observed = datetime.combine(obs_day, time(6, 0), tzinfo=timezone.utc)
        total_rows += ingest_rates(db, providers, hotels, stays, observed, infos, record_events=obs_day >= today - timedelta(days=14))
        tracker.flush(db, obs_day)
        db.commit()
    if verbose:
        print(f"  {total_rows} fiyat gözlemi yazıldı")

    for prov in DISTRICTS:
        refresh_demand(db, providers.demand, prov, today - timedelta(days=history_days + 7), today + timedelta(days=horizon), "demo")
    tracker.flush(db, today)
    db.commit()

    plans = {p.code: p for p in db.execute(select(Plan)).scalars()}
    subscribers = _pick_subscribers(db, scale)
    demo_users = []
    for idx, (h, ago, adoption) in enumerate(subscribers):
        plan_code = plan_for_rooms(h.room_count)
        start = today - timedelta(days=ago)
        h.is_subscriber = True
        hs = ensure_hotel_settings(db, h)
        hs.strategy = ["balanced", "aggressive", "balanced", "conservative"][idx % 4]
        hs.onboarding_done = True
        sub = Subscription(hotel_id=h.id, plan_id=plans[plan_code].id, status="active",
                           started_at=start, renews_at=start + timedelta(days=30 * (ago // 30 + 1)))
        db.add(sub)
        db.flush()
        m = start
        n = 1
        while m <= today:
            db.add(Invoice(subscription_id=sub.id, number=f"INV-{h.id:04d}-{n:03d}", period_start=m,
                           period_end=m + timedelta(days=29), amount_eur=plans[plan_code].monthly_price_eur,
                           status="paid" if m + timedelta(days=DUE_DAYS) <= today else "open", issued_at=m))
            m += timedelta(days=30)
            n += 1
        email = "otel@otelradar.local" if idx == 0 else f"otel{idx + 1}@otelradar.local"
        db.add(User(email=email, password_hash=hash_password("Demo1234!"),
                    full_name=f"{h.name} Yetkilisi", role="hotel", hotel_id=h.id))
        demo_users.append(email)
        build_compset(db, h, today=start)
        rivals = select(Hotel).where(Hotel.id.in_(compset_ids(db, h.id)))
        offers.refresh(db, providers.offers, [h, *db.execute(rivals).scalars()], today)
        offers.sync_rooms(db, h, today)
        coefs = monthly_coefficients(db, h.province, h.district, today=today)["coef"]
        feeds = _demo_calendars(db, h, start, today, horizon, rng) if idx % 3 == 2 else []  # üç aboneden birinin takvimi bağlı
        as_of = start
        while as_of < today:  # haftalık geçmiş öneri çalıştırmaları; bugünkü set aşağıda
            created = datetime.combine(as_of, time(5, 0), tzinfo=timezone.utc)
            generate_for_hotel(db, h, as_of, as_of + timedelta(days=horizon), as_of=as_of, created_at=created, coefs=coefs)
            as_of += timedelta(days=7)
        db.commit()
        was = _own_night_prices(db, h, start) if feeds else {}
        _simulate_adoption(db, h, start, adoption, rng,
                           own_sales.held_between(db, h, start, today + timedelta(days=horizon), today) if feeds else set())
        if feeds:
            _react(feeds, was, _own_night_prices(db, h, start), start, rng)
            db.flush()
        # Bugünkü güncel öneri seti (uyum simülasyonundan sonra, güncel fiyatlarla)
        generate_for_hotel(db, h, today, today + timedelta(days=horizon), as_of=today,
                           created_at=datetime.combine(today, time(5, 0), tzinfo=timezone.utc), coefs=coefs)
        record_uptake(db, h)
        evaluate_outcomes(db, h, today=today, lookback_days=min(history_days, 45))
        own_sales.measure(db, h, today)
        db.commit()
        if verbose:
            print(f"  abone: {h.name} ({plan_code})")


    for idx, (h, *_rest) in enumerate(subscribers):
        sub = h.active_subscription
        estimate_did(db, h, sub.started_at, today=today)
        res = backtest_svc.run_backtest(db, h, today=today, days=30 if scale < 0.5 else 45)
        if res.get("summary"):
            backtest_svc.store_summary(db, h.id, res)
        # örnek compset geri bildirimi
        ids = compset_ids(db, h.id)
        if ids:
            set_feedback(db, h.id, ids[0], "confirmed")
            if len(ids) > 3 and idx % 2 == 0:
                set_feedback(db, h.id, ids[1], "confirmed")
        stats = uptake_stats(db, h.id, today=today)
        db.add(Notification(hotel_id=h.id, title="Haftalık özet hazır",
                            body=f"Son 60 günde gözlenen fiyatlarınızın %{stats['rate'] or 0:.0f}'i önerilerle uyumlu.",
                            level="info", link="/panel/performans"))
        db.add(Notification(hotel_id=h.id, title="Rakip setiniz güncellendi",
                            body="Sistem 5 rakip önerdi. Uygun olmayanları Rakipler ekranından değiştirebilirsiniz.",
                            level="success", link="/panel/rakipler", is_read=True))
        db.commit()

    admin = db.execute(select(User).where(User.role == "admin")).scalars().first()
    db.add(AuditLog(user_id=admin.id if admin else None, action="seed_demo", entity="system",
                    details={"hotels": len(hotels), "snapshots": total_rows, "subscribers": len(subscribers)}))
    run = db.get(JobRun, run.id)
    run.status, run.finished_at, run.records = "success", utcnow(), total_rows
    run.message = f"Demo veri: {len(hotels)} otel, {total_rows} fiyat gözlemi, {len(subscribers)} abone."
    db.commit()
    return {"hotels": len(hotels), "snapshots": total_rows, "subscribers": len(subscribers), "users": demo_users}


__all__ = ["seed_demo", "ensure_base"]
