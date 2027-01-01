"""iCal (.ics) ile otelin kendi doluluğu ve uygulanan önerilerin tahmini etkisi.

Takvimde kapalı gece satış kanıtı değildir (bakım, elle kapatma da olabilir); sonuçlar "tahmini"dir.
Takvim adresini kullanıcı girdiği için yalnızca herkese açık https adreslerine gidilir."""
from __future__ import annotations

import ipaddress
import logging
import socket
import time
from dataclasses import dataclass, field
from datetime import date, timedelta
from urllib.parse import urljoin, urlsplit

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, object_session

from app.models import Hotel, IcalFeed, IcalRelease, StayOutcome, utcnow
from app.services.demand_model import Bookings

# httpx INFO düzeyinde tam adresi yazar; otelin gizli takvim bağlantısı loglara düşmemeli
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger(__name__)

DEMO_URL = "demo:"
FETCH_SECONDS = 15  # bir takvimin okunması toplam bu kadar sürebilir
MAX_BYTES = 2_000_000
MAX_FEEDS = 60
HORIZON_DAYS = 400
MIN_COVERAGE = 0.5  # takvimler otelin odalarının en az yarısını temsil etmeli
MIN_ROOMS = 4       # bundan az odada satış sayısı tesadüften ayrılmaz
KEEP_DAYS = 400     # geçmiş geceler bu kadar saklanır: kanallar geçen geceyi takvimden siler, satış geçmişi bizde kalır
FINE_UNITS = 2      # satış sayısı yalnız bir-iki odalık takvimlerden okunur; on odalık takvim ancak hepsi dolunca kapanır
STALE_DAYS = 7      # bu kadar gündür okunamayan takvim sayılmaz: donmuş takvim "oda satılmıyor" gibi görünür
SHUT_RUN, SHUT_RUN_UNKNOWN = 21, 45  # aynı gün topluca kapanan bu kadar gece satış değil, odanın satıştan çekilmesidir


LATE = "Takvim adresi zamanında yanıt vermedi."


class IcalError(ValueError):
    pass


def check_url(url: str) -> str:
    """https ve yalnızca genel IP'ler (iç ağa istek attırılamasın)."""
    url = url.strip()
    if url.startswith("webcal://"):
        url = "https://" + url[len("webcal://"):]
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise IcalError("Takvim adresi https ile başlamalı.")
    try:
        infos = socket.getaddrinfo(parts.hostname, parts.port or 443, proto=socket.IPPROTO_TCP)
    except (OSError, ValueError) as exc:
        raise IcalError("Takvim adresine ulaşılamadı.") from exc
    if not all(ipaddress.ip_address(i[4][0]).is_global for i in infos):
        raise IcalError("Bu adres kullanılamaz.")
    return url


def fetch(url: str, client: httpx.Client | None = None) -> str:
    if client is None:
        with httpx.Client() as own:
            return fetch(url, own)
    end = time.monotonic() + FETCH_SECONDS
    try:
        for _ in range(4):
            url = check_url(url)  # her yönlendirme yeniden denetlenir
            with client.stream("GET", url, follow_redirects=False, timeout=max(1.0, end - time.monotonic())) as resp:
                if resp.is_redirect:
                    url = urljoin(url, resp.headers.get("location", ""))
                    continue
                if resp.status_code != 200:
                    raise IcalError(f"Takvim okunamadı (HTTP {resp.status_code}).")
                body = b""
                for chunk in resp.iter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        raise IcalError("Takvim dosyası çok büyük.")
                    if time.monotonic() > end:  # damla damla gönderen sunucu işi tutamaz
                        raise IcalError(LATE)
            text = body.decode("utf-8", errors="replace")
            if "BEGIN:VCALENDAR" not in text:
                raise IcalError("Bu adres bir iCal takvimi değil.")
            return text
    except IcalError:
        raise
    except httpx.TimeoutException as exc:
        raise IcalError(LATE) from exc
    except httpx.HTTPError as exc:
        raise IcalError("Takvim adresine ulaşılamadı.") from exc
    except (httpx.InvalidURL, ValueError) as exc:
        raise IcalError("Takvim adresi geçersiz.") from exc
    raise IcalError("Çok fazla yönlendirme.")


def _day(value: str) -> date:
    v = value.strip()
    return date(int(v[:4]), int(v[4:6]), int(v[6:8]))


def parse_busy(text: str, today: date | None = None) -> set[date]:
    """VEVENT aralıklarındaki geceler (DTEND hariç). İptal edilen ve "boş" işaretli olaylar sayılmaz."""
    today = today or date.today()
    lo, hi = today - timedelta(days=90), today + timedelta(days=HORIZON_DAYS)
    lines: list[str] = []
    for raw in text.replace("\r\n", "\n").split("\n"):
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    nights: set[date] = set()
    event: dict[str, str] | None = None
    for line in lines:
        if line == "BEGIN:VEVENT":
            event = {}
        elif line == "END:VEVENT" and event is not None:
            if event.get("STATUS") != "CANCELLED" and event.get("TRANSP") != "TRANSPARENT":
                try:
                    start = _day(event["DTSTART"])
                    end = _day(event["DTEND"]) if "DTEND" in event else start + timedelta(days=1)
                except (KeyError, ValueError):
                    start = end = lo
                d = max(start, lo)
                while d < min(end, hi):
                    nights.add(d)
                    d += timedelta(days=1)
            event = None
        elif event is not None and ":" in line:
            key, value = line.split(":", 1)
            event[key.split(";", 1)[0].upper()] = value.strip().upper()
    return nights


def feeds_for(db: Session, hotel_id: int) -> list[IcalFeed]:
    return list(db.execute(select(IcalFeed).where(IcalFeed.hotel_id == hotel_id).order_by(IcalFeed.id)).scalars())


def sync_feed(feed: IcalFeed, client: httpx.Client | None = None, today: date | None = None) -> bool:
    today = today or date.today()
    if feed.url.startswith(DEMO_URL) and feed.synced_at:  # demo kurulumunun kurgusal takvimi: ağdan okunacak bir şey yok
        feed.synced_at = utcnow()
        return True
    try:
        nights = parse_busy(fetch(feed.url, client), today)
    except IcalError as exc:
        feed.error = str(exc)
        return False
    old = feed.busy or {}
    # İlk eşitlemede kapalı olan gecelerin ne zaman kapandığı bilinmez (boş bırakılır)
    seen = today.isoformat() if feed.synced_at else ""
    db = object_session(feed)
    if db is not None and feed.id:
        db.add_all(IcalRelease(feed_id=feed.id, night=date.fromisoformat(k), closed_on=date.fromisoformat(v) if v else None, opened_on=today)
                   for k, v in old.items() if date.fromisoformat(k) > today and date.fromisoformat(k) not in nights)
    past = {k: v for k, v in old.items() if today - timedelta(days=KEEP_DAYS) <= date.fromisoformat(k) < today}
    feed.busy = dict(sorted({**past, **{d.isoformat(): old.get(d.isoformat(), seen) for d in nights}}.items()))
    feed.synced_at, feed.error = utcnow(), None
    return True


def sync_safely(feed: IcalFeed, client: httpx.Client | None = None) -> bool:
    """Beklenmeyen bir hata yalnız bu takvimi etkiler; ötekiler okunmaya devam eder."""
    try:
        return sync_feed(feed, client)
    except Exception as exc:  # noqa: BLE001 - başka otellerin takvimi durmasın
        log.error("Takvim okunamadı (%s): %s", feed.id, type(exc).__name__)  # hata metninde gizli adres olabilir
        feed.error = "Takvim okunamadı."
        return False


def sync_all(db: Session, client: httpx.Client | None = None) -> tuple[int, int]:
    ok = failed = 0
    for feed in db.execute(select(IcalFeed)).scalars():
        if sync_safely(feed, client):
            ok += 1
        else:
            failed += 1
    db.flush()
    return ok, failed


def countable(feed: IcalFeed) -> bool:
    """Bu takvimin kapanmasından satış sayılabilir mi? Oda tipinin tek bağlantısı ancak bütün odalar dolunca kapanır."""
    return feed.units <= (1 if feed.room and feed.room.whole else FINE_UNITS)


def own_occupancy(db: Session, hotel: Hotel, start: date, end: date) -> dict[date, float]:
    """Oda oda bağlanmış takvimlerden gece bazında doluluk. Takvim yoksa ya da odaların yarısından azını kapsıyorsa boş.
    Birçok odayı birlikte gösteren takvim açıkken kaç odanın satıldığını söylemez; sıfır sayılmasın diye katılmaz."""
    feeds = [f for f in feeds_for(db, hotel.id) if f.synced_at and countable(f)]
    units = sum(f.units for f in feeds)
    if not units or (hotel.room_count and units < hotel.room_count * MIN_COVERAGE):
        return {}
    out, d = {}, start
    while d <= end:
        out[d] = round(sum(f.units for f in feeds if d.isoformat() in (f.busy or {})) / units, 3)
        d += timedelta(days=1)
    return out


def _shut(busy: dict[date, date | None]) -> set[date]:
    """Odanın satıştan çekildiği geceler: aynı gün topluca kapanan uzun kesintisiz dönem (bakım, sezon kapanışı, uzun kiralama)."""
    out: set[date] = set()
    run: list[date] = []
    for d in sorted(busy):
        run = [*run, d] if run and (d - run[-1]).days == 1 and busy[d] == busy[run[-1]] else [d]
        if len(run) >= (SHUT_RUN if busy[d] else SHUT_RUN_UNKNOWN):
            out.update(run)
    return out


@dataclass
class TypeCalendar:
    """Takvimden okunan: hangi geceler oda tipinin (ya da bağlı bütün odaların) hepsi dolu ya da satışa kapalı. Satış sayısı değildir."""
    closed: set[date]     # o gece bu tipten oda satılamaz
    sold: set[date]       # bunlardan uzun kapanış (bakım, sezon sonu) olmayanlar
    since: date           # izlenmeye başlandığı gün

    def filled(self, today: date, back: int, like: date | None = None) -> tuple[int, int]:
        """(dolan, izlenen) gece: son `back` gecede; like verilirse yalnız onun gün türünden (hafta içi / hafta sonu)."""
        past = [d for k in range(1, back + 1) if (d := today - timedelta(days=k)) >= self.since and (d in self.sold or d not in self.closed)
                and (like is None or (d.weekday() in (4, 5)) == (like.weekday() in (4, 5)))]
        return sum(d in self.sold for d in past), len(past)


def fresh(f: IcalFeed, today: date) -> bool:
    return bool(f.synced_at and (today - f.synced_at.date()).days <= STALE_DAYS)


def type_calendars(db: Session, hotel: Hotel, today: date) -> dict[int, TypeCalendar]:
    """Oda tipi → tek bağlantıyla izlenen takvimi. Aynı tip birkaç kanaldan bağlandıysa gece ancak hepsinde kapalıysa kapalıdır."""
    found: dict[int, list[TypeCalendar]] = {}
    for f in feeds_for(db, hotel.id):
        if f.room and f.room.whole and fresh(f, today):
            found.setdefault(f.room.room_type_id, []).append(_nights(f))
    return {rid: _together(v) for rid, v in found.items()}


def hotel_calendar(db: Session, hotel: Hotel, today: date) -> TypeCalendar | None:
    """Bağlı bütün takvimler birlikte: gece ancak hepsinde kapalıysa kapalıdır. Hiç takvim okunmadıysa None: otel iCal paylaşmıyor."""
    every = [_nights(f) for f in feeds_for(db, hotel.id) if fresh(f, today)]
    return _together(every) if every else None


def _nights(f: IcalFeed) -> TypeCalendar:
    busy = {date.fromisoformat(k): date.fromisoformat(v) if v else None for k, v in (f.busy or {}).items()}
    return TypeCalendar(set(busy), set(busy) - _shut(busy), f.created_at.date())


def _together(cals: list[TypeCalendar]) -> TypeCalendar:
    return TypeCalendar(set.intersection(*(c.closed for c in cals)), set.intersection(*(c.sold for c in cals)), max(c.since for c in cals))


@dataclass
class SalesCalendar:
    """Oda oda bağlanmış takvimlerden okunan satış."""
    rooms: int
    connected: date                    # bütün takvimlerin izlenmeye başladığı gün
    closings: dict[date, list[tuple[date | None, int]]]  # gece → [(kapandığı gün, oda)]; None: bağlanmadan önce
    booked: list[tuple[date, int, date]]  # (kapandığı gün, kaç gecelik konaklama, giriş günü)
    reopened: dict[date, list[tuple[date | None, date, int]]] = field(default_factory=dict)  # gece → [(kapandığı, yeniden açıldığı gün, oda)]

    def stays(self, as_of: date) -> dict[int, int]:
        """Son üç ayda gelen konaklamaların süreleri: aynı odada aynı gün kapanan art arda geceler tek konaklamadır."""
        out: dict[int, int] = {}
        for seen, n, _ in self.booked:
            if 0 <= (as_of - seen).days <= 90:
                out[n] = out.get(n, 0) + 1
        return out

    def arrivals(self, as_of: date) -> dict[date, dict[int, int]]:
        """Takvim bağlandıktan sonra yapılan ve duran konaklamalar: giriş günü → {kaç gün kala kapandığı: sayısı}."""
        out: dict[date, dict[int, int]] = {}
        for seen, _, first in self.booked:
            if seen <= as_of:
                at, lead = out.setdefault(first, {}), max(0, (first - seen).days)
                at[lead] = at.get(lead, 0) + 1
        return out

    def bookings(self, night: date, as_of: date) -> Bookings | None:
        known = (night - self.connected).days
        if known < 0:
            return None  # bağlanmadan önceki gecelerin satışını takvim göstermez
        moves = [(seen or self.connected, n) for seen, n in self.closings.get(night, [])]
        for closed, opened, n in self.reopened.get(night, []):
            moves += [(closed or self.connected, n), (opened, -n)]
        path, busy = [], 0
        for day, n in sorted(moves, key=lambda x: x[0]):
            if day <= as_of:
                busy += n
                path.append((max(0, min(known, (night - day).days)), busy))
        return Bookings(busy, path, known)


def sales_calendar(db: Session, hotel: Hotel, as_of: date) -> SalesCalendar | None:
    """Satış sayılabilecek kadar ince takvim yoksa None: motor o zaman yalnız pazara bakar."""
    lo, hi = as_of - timedelta(days=60), as_of + timedelta(days=60)
    feeds = []
    for f in feeds_for(db, hotel.id):
        if fresh(f, as_of) and countable(f) and f.created_at.date() <= as_of:
            busy = {date.fromisoformat(k): date.fromisoformat(v) if v else None for k, v in (f.busy or {}).items()}
            if not _shut({d: s for d, s in busy.items() if lo <= d <= hi}):
                feeds.append((f, busy))
    rooms = sum(f.units for f, _ in feeds)
    if rooms < MIN_ROOMS or (hotel.room_count and rooms < hotel.room_count * MIN_COVERAGE):
        return None
    closings: dict[date, list[tuple[date | None, int]]] = {}
    booked: list[tuple[date, int, date]] = []
    for f, busy in feeds:
        run = 0
        for d, seen in sorted(busy.items()):
            closings.setdefault(d, []).append((seen, f.units))
            run += 1
            if seen and busy.get(d + timedelta(days=1), 0) != seen:
                booked.append((seen, run, d - timedelta(days=run - 1)))
            if busy.get(d + timedelta(days=1), 0) != seen:
                run = 0
    units, reopened = {f.id: f.units for f, _ in feeds}, {}
    for r in db.execute(select(IcalRelease).where(IcalRelease.feed_id.in_(units), IcalRelease.night >= as_of - timedelta(days=KEEP_DAYS))).scalars():
        reopened.setdefault(r.night, []).append((r.closed_on, r.opened_on, units[r.feed_id]))
    return SalesCalendar(rooms, max(f.created_at.date() for f, _ in feeds), closings, booked, reopened)


def impact(db: Session, hotel_id: int) -> dict | None:
    """Uygulanan önerilerin, sonradan takvimde kapanan gecelerdeki tahmini karşılığı (nedensellik iddiası yok)."""
    feeds = [f for f in feeds_for(db, hotel_id) if f.synced_at]
    if not feeds:
        return None
    rows = db.execute(select(StayOutcome).where(
        StayOutcome.hotel_id == hotel_id, StayOutcome.status.in_(("applied", "partial")),
        StayOutcome.applied_at.is_not(None))).scalars()
    raised, raise_nights, lowered_nights = 0.0, 0, 0
    for r in rows:
        if r.price_before is None or r.observed_price is None:
            continue
        applied = r.applied_at.date().isoformat()
        closed_after = any((f.busy or {}).get(r.stay_date.isoformat(), "") >= applied for f in feeds)
        if not closed_after:
            continue
        diff = float(r.observed_price) - float(r.price_before)
        if diff > 0:
            raised += diff
            raise_nights += 1
        elif diff < 0:
            lowered_nights += 1
    return {"raise_nights": raise_nights, "raise_diff_eur": round(raised, 2), "lowered_nights": lowered_nights}
