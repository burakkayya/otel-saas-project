"""Kayıt ve ilk kurulum: otel adı + adres -> OTA kaydıyla eşleştirme -> otomatik profil,
compset ve ilk öneriler. Doküman bölüm 3, adım 1-3."""
from __future__ import annotations

import difflib
import logging
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal
from app.models import Hotel, Notification, Plan, PriceSuggestion, RoomType, Subscription, User
from app.security import hash_password
from app.services.billing import plan_for_rooms
from app.services.compset import build_compset
from app.services.pipeline import ensure_hotel_settings, get_setting, run_job, upsert_hotel
from app.services.pricing import generate_for_hotel
from app.services.providers import UsageTracker, get_providers
from app.services.providers.base import HotelInfo, ProviderError
from app.services.room_mapping import normalize

log = logging.getLogger(__name__)
FIRST_SCAN_TITLES = ("İlk önerileriniz hazır", "İlk tarama tamamlanamadı")


@dataclass
class MatchCandidate:
    hotel: Hotel
    score: float


def find_candidates(db: Session, name: str, province: str, district: str | None, limit: int = 5) -> list[MatchCandidate]:
    q = select(Hotel).where(Hotel.province == province, Hotel.is_subscriber.is_(False), Hotel.source_id.is_not(None))
    target = normalize(name)
    out = []
    for h in db.execute(q).scalars():
        score = difflib.SequenceMatcher(None, target, normalize(h.name)).ratio()
        if district and h.district and normalize(h.district) == normalize(district):
            score += 0.25
        out.append(MatchCandidate(h, round(score, 3)))
    out.sort(key=lambda c: c.score, reverse=True)
    return out[:limit]


def search_source(db: Session, name: str, province: str, district: str | None) -> None:
    """Otelin ili daha önce taranmadıysa kaydı bizde yoktur. Önce ilçenin otel listesi alınır (ilk tarama da onu kullanır, ikinci kez
    ödenmez), otel orada yoksa Google'da adıyla aranır; bulunanlar seçeneklere eklenir."""
    from app.services.report import find_hotels, name_score, take, tidy_district  # döngüsel içe aktarma olmasın

    district = tidy_district(province, district or province)
    if any(name_score(name, h) >= 0.85 for h in db.execute(select(Hotel.name).where(Hotel.province == province, Hotel.source_id.is_not(None))).scalars()):
        return
    tracker = UsageTracker()
    rates = get_providers(tracker).rates
    if hasattr(rates, "list_city") and take(db, "signup_list", settings.report_daily_limit * 3):
        try:
            for info in rates.list_city(province, district):
                upsert_hotel(db, info)
        except ProviderError as exc:
            log.warning("Kayıt için ilçe listesi alınamadı: %s", exc)
        tracker.flush(db)
        db.commit()
    for c in find_hotels(db, name, province, district, quota="signup"):
        if db.execute(select(Hotel.id).where(Hotel.source_id == c["source_id"])).scalar_one_or_none() is None:
            upsert_hotel(db, HotelInfo(c["source_id"], c["name"], c["province"], c["district"], c["lat"], c["lng"], c["star"]))
    db.commit()


def first_scan(hotel_id: int) -> None:
    """Arka plan işi: yeni otelin kendi fiyatı, rakipleri ve ilk önerileri. Gece taraması beklenmez."""
    with SessionLocal() as db:
        run = run_job(db, "daily_pipeline", trigger="signup", only=hotel_id)
        ready = run.status == "success" and db.execute(select(PriceSuggestion.id).join(RoomType).where(RoomType.hotel_id == hotel_id)).first()
        db.add(Notification(hotel_id=hotel_id, title=FIRST_SCAN_TITLES[0 if ready else 1],
                            body="Rakip setiniz ve fiyat önerileriniz hazır." if ready else
                            "Çevrenizdeki otellerin fiyatına şu an ulaşamadık. Bu gece yeniden denenecek.", level="success" if ready else "warning", link="/panel"))
        db.commit()


def complete_registration(
    db: Session, *, full_name: str, email: str, password: str, room_count: int, hotel_id: int | None,
    hotel_name: str, address: str, province: str, district: str | None, star_rating: int | None,
    today: date | None = None,
) -> tuple[User, Hotel]:
    today = today or date.today()
    if hotel_id:
        hotel = db.get(Hotel, hotel_id)
        if hotel is None or hotel.is_subscriber:
            raise ValueError("Seçilen otel kaydı kullanılamıyor.")
        hotel.address = address or hotel.address
    else:
        providers = get_providers()
        place = providers.places.lookup(hotel_name, address, province, district)
        hotel = Hotel(name=hotel_name, province=province, district=district, address=address,
                      star_rating=star_rating, lat=place.lat, lng=place.lng, place_id=place.place_id)
        db.add(hotel)
        db.flush()
        for raw, cat in (("Standart Oda", "standard"), ("Deluxe Oda", "deluxe")):
            db.add(RoomType(hotel_id=hotel.id, raw_name=raw, category=cat, mapped_by="manual", confidence=1, reviewed=True))
        db.add(Notification(hotel_id=hotel.id, title="Oteliniz OTA kaynaklarında bulunamadı",
                            body="Kendi fiyatlarınız izlenemediği için öneriler rakip dağılımına göre üretilir. "
                                 "Oda tiplerinizi Oda Tipleri ekranından düzenleyebilirsiniz.", level="warning",
                            link="/panel/oda-tipleri"))
    hotel.is_subscriber = True
    hotel.room_count = max(room_count, hotel.room_count or 0)  # kaynaktaki kayıt daha çok oda gösteriyorsa o geçerli
    plan = db.execute(select(Plan).where(Plan.code == plan_for_rooms(hotel.room_count))).scalar_one()
    hs = ensure_hotel_settings(db, hotel)
    hs.onboarding_done = False
    user = User(email=email.lower().strip(), password_hash=hash_password(password), full_name=full_name,
                role="hotel", hotel_id=hotel.id)
    db.add(user)
    db.add(Subscription(hotel_id=hotel.id, plan_id=plan.id, status="trial", started_at=today,
                        renews_at=today + timedelta(days=settings.trial_days)))
    db.flush()
    if settings.is_demo:
        build_compset(db, hotel, today=today)
        horizon = min(int(get_setting(db, "horizon_days", settings.horizon_days)), plan.horizon_days)
        generate_for_hotel(db, hotel, today, today + timedelta(days=horizon), as_of=today)
    body = "Rakip setiniz ve ilk fiyat önerileriniz hazır." if settings.is_demo else "Rakipleriniz ve ilk fiyat önerileriniz hazırlanıyor, birkaç dakika sürebilir."
    db.add(Notification(hotel_id=hotel.id, title="Hoş geldiniz!", body=f"{body} {settings.trial_days} günlük deneme süreniz başladı.", level="success", link="/panel"))
    db.flush()
    return user, hotel
