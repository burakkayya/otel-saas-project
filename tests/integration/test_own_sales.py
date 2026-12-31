"""Takvimi oda oda bağlı otel, baştan sona gerçek yoldan: .ics metni → eşitleme → fiyat gözlemleri → öneri → etki ölçümü.

Otel ve misafirler tests/sim/otel_sim.py'deki sanal dünyadan gelir; motor yalnız veritabanındakini görür."""
from __future__ import annotations

import statistics
from datetime import date, datetime, time, timedelta, timezone

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.db import Base
from app.models import (
    CompetitorSet,
    Hotel,
    HotelSettings,
    IcalFeed,
    IcalRelease,
    PriceSuggestion,
    RateSnapshot,
    RoiEstimate,
    RoomType,
)
from app.services import ical, own_sales
from app.services.pricing import generate_for_hotel
from tests.sim import otel_sim as S

CONNECTED = S.DAY0 - timedelta(days=S.WARMUP)


def _at(d: date, hour: int = 6) -> datetime:
    return datetime.combine(d, time(hour), tzinfo=timezone.utc)


class Bench:
    """Sanal otelin veritabanındaki karşılığı: her oda için bir takvim, her tarama için fiyat gözlemleri."""

    def __init__(self, world: S.World, monkeypatch, units: int = 1):
        self.world, self.units = world, units
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        self.db = Session(engine)
        self.hotel = Hotel(name="Sanal Otel", province="Muğla", district="Bodrum", hotel_type="boutique", star_rating=3,
                           room_count=world.rooms, is_subscriber=True)
        self.rivals = [Hotel(name=f"Rakip {j}", province="Muğla", district="Bodrum", hotel_type="boutique", star_rating=3)
                       for j in world.rivals]
        self.db.add_all([self.hotel, *self.rivals])
        self.db.flush()
        self.db.add(HotelSettings(hotel_id=self.hotel.id))
        self.room = {h.id: RoomType(hotel_id=h.id, raw_name="Standart Oda", category="standard") for h in [self.hotel, *self.rivals]}
        self.db.add_all(self.room.values())
        self.db.add_all(CompetitorSet(hotel_id=self.hotel.id, competitor_hotel_id=h.id, rank=i + 1) for i, h in enumerate(self.rivals))
        self.feeds = [IcalFeed(hotel_id=self.hotel.id, label=f"Oda {i + 1}", url=f"https://takvim.test/{i}.ics", units=units,
                               created_at=_at(CONNECTED)) for i in range(world.rooms // units)]
        self.db.add_all(self.feeds)
        self.db.flush()
        self.slots: dict[int, list[tuple[int, date]]] = {}  # rezervasyon → [(oda, gece)]
        monkeypatch.setattr(ical, "fetch", lambda url, client=None: self.texts[url])
        self.texts: dict[str, str] = {}

    def _calendars(self, view) -> None:
        """Rezervasyonları odalara yerleştirir ve kanalın yayınladığı gibi yalnız bugünden sonrasını .ics yazar."""
        for key in [k for k in self.slots if k not in view.ledger]:
            del self.slots[key]
        taken = {s for v in self.slots.values() for s in v}
        for key, (ci, n) in view.ledger.items():
            if key in self.slots or ci + timedelta(days=n) < view.today:
                continue
            nights = [ci + timedelta(days=k) for k in range(n)]
            room = next((r for r in range(self.world.rooms) if all((r, d) not in taken for d in nights)), None)
            put = [(room, d) for d in nights] if room is not None else [
                (next(r for r in range(self.world.rooms) if (r, d) not in taken and not taken.add((r, d))), d) for d in nights]
            taken.update(put)
            self.slots[key] = put
        busy: dict[int, dict[date, int]] = {}
        for put in self.slots.values():
            for r, d in put:
                if d >= view.today:
                    busy.setdefault(r // self.units, {}).setdefault(d, 0)
                    busy[r // self.units][d] += 1
        for i, f in enumerate(self.feeds):
            events = "".join(f"BEGIN:VEVENT\r\nDTSTART;VALUE=DATE:{d:%Y%m%d}\r\nDTEND;VALUE=DATE:{d + timedelta(days=1):%Y%m%d}\r\nEND:VEVENT\r\n"
                             for d, n in busy.get(i, {}).items() if n == self.units)
            self.texts[f.url] = f"BEGIN:VCALENDAR\r\n{events}END:VCALENDAR\r\n"

    def observe(self, view) -> None:
        if view.today < CONNECTED:
            return
        self._calendars(view)
        for f in self.feeds:
            assert ical.sync_feed(f, today=view.today)
            f.synced_at = _at(view.today)  # sanal gün: gerçek saat kalırsa takvim bayat sayılır
        if (view.today - CONNECTED).days % 5 == 0 or view.today == S.DAY0 - timedelta(days=1):
            self.scan(view)

    def scan(self, view) -> None:
        rows = []
        for k in range(S.HORIZON + 1):
            d = view.today + timedelta(days=k)
            quotes = {self.hotel.id: view.price.get(d), **{h.id: view.quotes[j].get(d) for h, j in zip(self.rivals, self.world.rivals)}}
            rows += [RateSnapshot(room_type_id=self.room[h].id, stay_date=d, observed_at=_at(view.today), price_eur=p,
                                  currency="EUR", source="test") for h, p in quotes.items()]
        self.db.add_all(rows)
        self.db.flush()

    def policy(self, view) -> dict[date, float]:
        self.scan(view)
        found = generate_for_hotel(self.db, self.hotel, view.today, view.today + timedelta(days=S.HORIZON), as_of=view.today,
                                   created_at=_at(view.today, 7), coefs=[1.0] * 12)
        return {s.stay_date: float(s.suggested_price) for s in found if s.rationale["action"] != "hold"}


@pytest.fixture(scope="module")
def cheap_hotel():
    """Sezon boyu olması gerekenden %25 ucuz satan şehir oteli; öneriler 12 hafta boyunca haftada bir uygulanır.
    40 oda: 12 haftada duyarlılığını öğrenmeye yetecek satış. Aynı ayarda denenen sekiz otelin sekizinde de kâr arttı."""
    with pytest.MonkeyPatch.context() as mp:
        world = S.World(17, -0.25, kind="şehir", rooms=40, load=1.2, eta=1.4)
        bench = Bench(world, mp)
        result = S.run(world, bench.policy, every=7, days=84, connected=CONNECTED, observer=bench.observe)
        yield bench, result, S.run(world, None, days=84)
        bench.db.close()


def _last(bench) -> list[PriceSuggestion]:
    newest = bench.db.execute(select(func.max(PriceSuggestion.created_at))).scalar()
    return list(bench.db.execute(select(PriceSuggestion).where(PriceSuggestion.created_at == newest)).scalars())


def test_calendar_keeps_past_nights_and_reads_sales(cheap_hotel):
    bench, result, _ = cheap_hotel
    today = S.DAY0 + timedelta(days=83)
    cal = ical.sales_calendar(bench.db, bench.hotel, today)
    assert cal.rooms == 40 and cal.connected == CONNECTED
    # kanal geçmiş geceleri yayınlamaz; satış geçmişi yine de eksiksiz durur
    for back in (1, 20, 60):
        night = today - timedelta(days=back)
        assert cal.bookings(night, today).sold == result["sold"].get(night, 0)
    assert cal.bookings(CONNECTED - timedelta(days=3), today) is None
    lengths = cal.stays(today)
    assert 1.2 < sum(n * c for n, c in lengths.items()) / sum(lengths.values()) < 2.6  # sanal otelde ortalama 1,8


def test_season_long_underpricing_is_found_and_corrected(cheap_hotel):
    bench, result, own = cheap_hotel
    nights = [S.DAY0 + timedelta(days=k) for k in range(60, 84)]
    moved = statistics.median(result["price"][d] / bench.world.own[d] for d in nights)
    assert moved > 1.05
    assert result["profit"] > own["profit"] * 1.04


def test_held_nights_keep_the_hotels_own_price(cheap_hotel):
    bench, result, _ = cheap_hotel
    last = _last(bench)
    held = [s for s in last if s.rationale["guard"] == "control"]
    assert 2 <= len(held) <= 14  # ilk iki aydan sonra on altı haftada bir
    for s in held:
        assert s.rationale["action"] == "hold" and s.rationale["scenario"] == "control"
        assert result["price"][s.stay_date] == bench.world.own[s.stay_date]
    assert any(s.rationale["level_factor"] for s in last)


def test_measured_effect_matches_the_simulated_truth(cheap_hotel):
    bench, result, own = cheap_hotel
    today = S.DAY0 + timedelta(days=84)
    res = own_sales.measure(bench.db, bench.hotel, today)
    assert res["status"] == "ok" and res["n_control"] >= 7
    first = CONNECTED
    held = own_sales.held_nights(bench.hotel.id, [first + timedelta(days=k) for k in range((today - first).days)], {}, CONNECTED)
    sold = [d for d in result["paid"] if first <= d < today and d not in held]
    truth = sum(result["paid"][d] for d in sold) / sum(own["paid"].get(d, 0) for d in sold) - 1
    assert res["low_pct"] <= truth * 100 <= res["high_pct"]
    full = sum(result["sold"].get(d, 0) - own["sold"].get(d, 0) for d in sold) / len(sold) / bench.world.rooms * 100
    assert res["occ"]["low"] <= full <= res["occ"]["high"]
    row = own_sales.latest(bench.db, bench.hotel.id)
    assert row.method == "comparison_nights" and row.details["n_control"] == res["n_control"]


def test_measurement_can_be_switched_off(cheap_hotel):
    bench, _, _ = cheap_hotel
    own_sales.set_measuring(bench.db, bench.hotel.id, False)
    try:
        today = S.DAY0 + timedelta(days=84)
        assert own_sales.measure(bench.db, bench.hotel, today) == {"status": "off"}
        plan = own_sales.plan_hotel(bench.db, bench.hotel, today, today, today + timedelta(days=30))
        assert plan.held == set() and plan.nights
    finally:
        own_sales.set_measuring(bench.db, bench.hotel.id, True)
    assert bench.db.execute(select(func.count(RoiEstimate.id))).scalar() >= 0


def test_room_cost_raises_the_price_that_pays(cheap_hotel):
    """Otelin girdiği gider komisyonla büyütülür; pahalıya mal olan oda daha yüksek fiyattan satılır."""
    bench, _, _ = cheap_hotel
    today = S.DAY0 + timedelta(days=84)

    def level(cost: float | None) -> float:
        own_sales.set_room_cost(bench.db, bench.hotel.id, cost)
        return statistics.median(p.advice.level for p in own_sales.plan_hotel(bench.db, bench.hotel, today, today, today + timedelta(days=30)).nights.values())
    price = statistics.median(bench.world.own.values())
    assert level(price * 0.05) <= level(None) < level(price * 0.5)
    own_sales.set_room_cost(bench.db, bench.hotel.id, None)


def test_whole_floor_calendar_is_not_read_as_sales(monkeypatch):
    """Beş odalık tek takvim ancak beşi de dolunca kapanır: satış sayısı da doluluk da çıkarılamaz, motor yalnız pazara bakar."""
    world = S.World(3, 0, kind="şehir", rooms=20, load=1.0, eta=2.0)
    bench = Bench(world, monkeypatch, units=5)
    S.run(world, None, days=1, connected=CONNECTED, observer=bench.observe)
    assert ical.sales_calendar(bench.db, bench.hotel, S.DAY0) is None
    assert own_sales.plan_hotel(bench.db, bench.hotel, S.DAY0, S.DAY0, S.DAY0 + timedelta(days=5)).nights == {}
    assert ical.own_occupancy(bench.db, bench.hotel, S.DAY0, S.DAY0) == {}  # açık takvim "boş otel" demek değildir
    bench.db.close()


def test_closed_room_is_not_a_sale():
    start = date(2027, 6, 1)
    closed = {start + timedelta(days=i): date(2027, 5, 1) for i in range(30)}
    booked = {start + timedelta(days=i): date(2027, 5, 1 + i % 7) for i in range(30)}
    assert ical._shut(closed) and not ical._shut(booked)


def test_cancelled_night_leaves_a_trace(monkeypatch):
    """İptal edilip yeniden satılan oda: takvimin son hali ikisini de aynı gösterir, geçmiş ikisini ayırır."""
    bench = Bench(S.World(3, 0, kind="şehir", rooms=4, load=1.0, eta=2.0), monkeypatch)
    night, start = S.DAY0 + timedelta(days=30), S.DAY0
    for f in bench.feeds:
        f.created_at = _at(start - timedelta(days=1))
    event = f"BEGIN:VEVENT\r\nDTSTART;VALUE=DATE:{night:%Y%m%d}\r\nDTEND;VALUE=DATE:{night + timedelta(days=1):%Y%m%d}\r\nEND:VEVENT\r\n"
    for day, busy in ((0, 0), (5, 4), (12, 3), (20, 4)):  # boş → dört oda da dolu → bir iptal → yeniden dolu
        for i, f in enumerate(bench.feeds):
            bench.texts[f.url] = f"BEGIN:VCALENDAR\r\n{event if i < busy else ''}END:VCALENDAR\r\n"
            assert ical.sync_feed(f, today=start + timedelta(days=day))
            f.synced_at = _at(start + timedelta(days=day))  # sanal gün: gerçek saat kalırsa takvim bayat sayılır
        bench.db.flush()
    row = bench.db.execute(select(IcalRelease)).scalars().one()
    assert (row.night, row.closed_on, row.opened_on) == (night, start + timedelta(days=5), start + timedelta(days=12))
    cal = ical.sales_calendar(bench.db, bench.hotel, start + timedelta(days=21))
    seen = dict(cal.bookings(night, start + timedelta(days=21)).path)  # aynı günün son durumu
    assert seen == {25: 4, 18: 3, 10: 4}
    assert cal.bookings(night, start + timedelta(days=15)).sold == 3
    assert cal.arrivals(start + timedelta(days=21)) == {night: {25: 3, 10: 1}}
    bench.db.close()
