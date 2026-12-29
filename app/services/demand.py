"""Talep sinyali: uçuş ve arama ilgisi (SerpApi + Google Trends; demo modda sentetik) + etkinlik + tatil takvimi.

50 = yılın bu zamanı için normal. Uçuş ve arama ilgisi temel puanı verir; etkinlik ve tatil yalnız üstüne ekler.
Etkinlik ya da tatil olmaması talebin düşük olduğu anlamına gelmez, bu yüzden puanı aşağı çekmez."""
from __future__ import annotations

import logging
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AppSetting, DemandSignal, Event, utcnow
from app.services.calendar_tr import holiday_name, holiday_score
from app.services.providers.base import ProviderError

log = logging.getLogger(__name__)

WEIGHTS = {"event": 0.50, "holiday": 0.40}  # 100 puanlık etkinlik/tatil, 100'e kalan yolun ne kadarını kapatır


def demand_level(score: float) -> str:
    if score >= 70:
        return "Çok yüksek"
    if score >= 55:
        return "Yüksek"
    if score >= 40:
        return "Normal"
    if score >= 25:
        return "Düşük"
    return "Çok düşük"


def combine(flight: float, event: float, holiday: float) -> float:
    return round(sum(parts(flight, event, holiday)), 1)


def parts(flight: float, event: float, holiday: float) -> tuple[float, float, float]:
    """Skorun (uçuş ve arama, etkinlik, tatil) payları; toplamları skordur."""
    base, event, holiday = (max(0.0, min(100.0, float(v or 0))) for v in (flight, event, holiday))
    ev = (100 - base) * WEIGHTS["event"] * event / 100
    return base, ev, (100 - base - ev) * WEIGHTS["holiday"] * holiday / 100


BIG_EVENT = 40  # etkisi bundan küçük olan (tek konser gibi) etkinliğin adı gerekçede geçmez


def refresh_events(db: Session, provider, province: str, start: date, end: date) -> int:
    """İlin etkinliklerini veritabanına yazar. Kaynağın `events_ttl` süresi varsa (canlıda 7 gün) il o süre dolmadan
    yeniden sorulmaz; ildeki bütün oteller kayıtlı listeyi kullanır. Kaynak düşerse eldeki liste kalır."""
    ttl, source = getattr(provider, "events_ttl", 0), getattr(provider, "events_source", None)
    key, today = f"events_read:{province}", date.today()
    seen = db.get(AppSetting, key) if ttl else None
    if seen and 0 <= (today - date.fromisoformat(seen.value)).days < ttl:
        return 0
    try:
        found = provider.events(province, start, end)
    except ProviderError as exc:  # etkinlik kaynağı düşerse günlük iş durmasın; yarın yeniden denenir
        log.warning("Etkinlikler alınamadı (%s): %s", province, exc)
        return 0
    if ttl:
        if seen is None:
            db.add(AppSetting(key=key, value=today.isoformat()))
        else:
            seen.value, seen.updated_at = today.isoformat(), utcnow()
        # Tarihi değişen ya da iptal edilen etkinlik eski yerinde kalmasın; elle eklenenlere dokunulmaz
        kept = {ev.external_id for ev in found}
        for old in db.execute(select(Event).where(Event.province == province, Event.source == source, Event.start_date > today)).scalars().all():
            if old.external_id not in kept:
                db.delete(old)
    count = 0
    for ev in found:
        row = db.execute(select(Event).where(Event.external_id == ev.external_id)).scalar_one_or_none()
        if row is None:
            row = Event(external_id=ev.external_id, province=province, source=source or getattr(provider, "name", "api"))
            db.add(row)
            count += 1
        row.name, row.category, row.district = ev.name, ev.category, ev.district
        row.start_date, row.end_date, row.impact = ev.start_date, ev.end_date, ev.impact
    db.flush()
    return count


def refresh_demand(db: Session, provider, province: str, start: date, end: date, source: str = "demo") -> int:
    web = getattr(provider, "events_source", None)  # canlıda webden okunan etkinliklerin kaynağı
    refresh_events(db, provider, province, start - timedelta(days=7), end + timedelta(days=getattr(provider, "events_ttl", 0)))
    dates = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    flights = provider.flight_search_index(province, dates)
    events = list(db.execute(
        select(Event).where(Event.province == province, Event.end_date >= start, Event.start_date <= end)
    ).scalars())
    existing = {
        r.date: r for r in db.execute(
            select(DemandSignal).where(DemandSignal.province == province, DemandSignal.date >= start, DemandSignal.date <= end)
        ).scalars()
    }
    for d in dates:
        active = [e for e in events if e.start_date <= d <= e.end_date]
        read = [e.impact for e in active if web and e.source == web]
        # Webden okunan etkinlikler toplanmaz, en büyüğü sayılır: aynı geceye düşen beş konser "özel gece" etmez
        ev_score = min(100.0, float(sum(e.impact for e in active) - sum(read) + max(read, default=0)))
        hol = holiday_score(d)
        fl = float(flights.get(d, 50.0))
        score = combine(fl, ev_score, hol)
        row = existing.get(d)
        if row is None:
            row = DemandSignal(province=province, date=d)
            db.add(row)
        row.flight_score, row.event_score, row.holiday_score, row.demand_score = fl, ev_score, hol, score
        row.components = {
            "events": [e.name for e in active],
            "big": [{"name": e.name, "district": e.district} for e in sorted(active, key=lambda e: -e.impact) if e.impact >= BIG_EVENT],
            "holiday": holiday_name(d),
            "weights": WEIGHTS,
        }
        row.source = source
        row.updated_at = utcnow()
    db.flush()
    return len(dates)


def city_event(signal: DemandSignal | None, district: str | None) -> str | None:
    """O gece şehirdeki en büyük etkinliğin adı; etkinlik başka ilçedeyse ilçesi de yazılır. Küçük etkinlik söylenmez."""
    big = ((signal.components or {}).get("big") if signal else None) or []
    if not big:
        return None
    here = [e for e in big if e["district"] in (None, district)] or big
    return here[0]["name"] + (f" ({here[0]['district']})" if here[0]["district"] not in (None, district) else "")


def demand_map(db: Session, province: str, start: date, end: date) -> dict[date, DemandSignal]:
    return {
        r.date: r for r in db.execute(
            select(DemandSignal).where(DemandSignal.province == province, DemandSignal.date >= start, DemandSignal.date <= end)
        ).scalars()
    }
