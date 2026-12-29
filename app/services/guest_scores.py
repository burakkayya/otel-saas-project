"""Google misafir puanı ve yorum sayısı: haftalık otel listesiyle birlikte gelir, ayrı istek gerektirmez."""
from __future__ import annotations

import statistics
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AppSetting, Hotel, utcnow
from app.services import hotel_type
from app.services.blind_level import value_gap
from app.services.providers.base import HotelInfo

KEY = "guest_scores"
STALE = 45  # gün


def store(db: Session, infos: dict[str, HotelInfo], today: date) -> int:
    """Otel → [puan, yorum, o listedeki fiyat, fiyatın gecesi, okunduğu gün]."""
    rated = {sid: i for sid, i in infos.items() if i.guest_rating and i.hint_price and i.hint_date}
    if not rated:
        return 0
    ids = db.execute(select(Hotel.id, Hotel.source_id).where(Hotel.source_id.in_(rated))).all()
    new = {str(hid): [rated[s].guest_rating, rated[s].votes or 0, rated[s].hint_price, rated[s].hint_date.isoformat(), today.isoformat()] for hid, s in ids}
    row = db.get(AppSetting, KEY)
    if row is None:
        db.add(AppSetting(key=KEY, value=new))
    else:
        row.value, row.updated_at = {**row.value, **new}, utcnow()
    db.flush()
    return len(new)


def gap(db: Session, hotel: Hotel, own: dict[date, float], today: date) -> float | None:
    """Otel, aynı ilçede puanı, yorumu ve yıldızı kendisine benzeyenlerden ne kadar pahalı? Bilinmiyorsa None."""
    row = db.get(AppSetting, KEY)
    scores = {int(k): v for k, v in (row.value if row else {}).items() if (today - date.fromisoformat(v[4])).days <= STALE}
    if hotel.id not in scores:
        return None
    near = db.execute(select(Hotel).where(Hotel.id.in_(scores), Hotel.province == hotel.province, Hotel.district == hotel.district, Hotel.id != hotel.id)).scalars()
    peers = [{"price": scores[h.id][2], "stars": h.star_rating, "rating": scores[h.id][0], "votes": scores[h.id][1]}
             for h in near if not hotel_type.all_inclusive(h.name)]
    rating, votes, listed, night, _ = scores[hotel.id]
    # Tek gecelik liste fiyatı yanlış ya da indirimli olabilir: önümüzdeki ayın ortası o geceye yakınsa o alınır
    ahead = [p for d, p in own.items() if abs((d - date.fromisoformat(night)).days) <= 10]
    price = own.get(date.fromisoformat(night)) or (statistics.median(ahead) if ahead else listed)
    return value_gap({"price": price, "stars": hotel.star_rating, "rating": rating, "votes": votes}, peers)
