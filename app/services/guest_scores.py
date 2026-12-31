"""Google misafir puanı ve yorum sayısı: haftalık otel listesiyle birlikte gelir, ayrı istek gerektirmez.

Yıldızı, puanı ve yorum sayısı aynı olan otellerin fiyatı kaba bir ölçüdür (gerçek Beyoğlu'nda 54 otelde hata %33); bu yüzden tek
başına fiyat değiştirmez, yalnız takvimin gösterdiğini doğrular (calendar_price)."""
from __future__ import annotations

import math
import statistics
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AppSetting, Hotel, utcnow
from app.services import hotel_type
from app.services.providers.base import HotelInfo

KEY = "guest_scores"
STALE = 45  # gün
MIN_PEERS = 12
RIDGE = 0.3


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


def _solve(a: list[list[float]], y: list[float]) -> list[float]:
    n = len(a[0])
    m = [[sum(r[i] * r[j] for r in a) + (RIDGE if i == j and i else 0.0) for j in range(n)] + [sum(r[i] * v for r, v in zip(a, y))] for i in range(n)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(m[r][i]))
        m[i], m[p] = m[p], m[i]
        for r in range(n):
            if r != i:
                k = m[r][i] / m[i][i]
                m[r] = [u - k * w for u, w in zip(m[r], m[i])]
    return [m[i][n] / m[i][i] for i in range(n)]


def value_gap(me: dict, peers: list[dict]) -> float | None:
    """Otelin fiyatı, yıldızı, puanı ve yorum sayısı kendisi gibi olan bir otelin beklenen fiyatından ne kadar yüksek?
    me / peers: {"price", "stars", "rating", "votes"}; aynı ilçede en az MIN_PEERS puanlı otel gerekir."""
    known = [p for p in peers if p.get("price") and p.get("rating")]
    if len(known) < MIN_PEERS or not me.get("price") or not me.get("rating"):
        return None
    stars = statistics.median([p["stars"] for p in known if p.get("stars")] or [3])
    rate = statistics.median(p["rating"] for p in known)

    def feats(p: dict) -> list[float]:
        return [1.0, (p.get("stars") or stars) - stars, p["rating"] - rate, math.log10(max(p.get("votes") or 1, 1)) - 2]

    b = _solve([feats(p) for p in known], [math.log(p["price"]) for p in known])
    return round(me["price"] / math.exp(sum(x * w for x, w in zip(feats(me), b))) - 1, 3)
