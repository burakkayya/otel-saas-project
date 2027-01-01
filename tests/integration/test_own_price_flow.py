"""Takvimsiz otel ve oda tipi takvimi canlı yolda: ekran → veritabanı → öneri."""
import random
from datetime import date, datetime, time, timedelta, timezone

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db import Base
from app.models import (
    AppSetting,
    CompetitorSet,
    Hotel,
    HotelSettings,
    IcalFeed,
    PriceSuggestion,
    RateSnapshot,
    RoomType,
)
from app.services import billing, ical, own_sales, panel
from app.services.pricing import generate_for_hotel

TODAY = date.today()
LEVELS = [72, 80, 88, 95, 105, 112, 125, 150]


def at(d: date, h: int = 6) -> datetime:
    return datetime.combine(d, time(h), tzinfo=timezone.utc)


class Bench:
    """Sekiz rakipli küçük bir otel: standart €100, deluxe €150; takvim bağlı değil."""

    def __init__(self, rooms: int | None = 20):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        self.db = db = Session(engine)
        self.hotel = Hotel(name="Sınama Oteli", province="Muğla", district="Bodrum", room_count=rooms, is_subscriber=True)
        rivals = [Hotel(name=f"Rakip {i}", province="Muğla", district="Bodrum") for i in range(len(LEVELS))]
        db.add_all([self.hotel, *rivals])
        db.flush()
        db.add(HotelSettings(hotel_id=self.hotel.id))
        self.std, self.dlx = (RoomType(hotel_id=self.hotel.id, raw_name=n, category=c) for n, c in (("Standart Oda", "standard"), ("Deluxe Oda", "deluxe")))
        self.rival = [RoomType(hotel_id=h.id, raw_name="Oda", category="standard") for h in rivals]
        db.add_all([self.std, self.dlx, *self.rival])
        db.add_all(CompetitorSet(hotel_id=self.hotel.id, competitor_hotel_id=h.id, rank=i + 1) for i, h in enumerate(rivals))
        db.flush()

    def see(self, today: date = TODAY, busy: dict[date, float] | None = None, own: dict[date, float] | None = None, days: int = 45):
        """O günün taraması. busy: gece → rakiplerin katı (0: hepsi satışta değil); own: gece → standart odanın fiyatı."""
        busy, own, rng = busy or {}, own or {}, random.Random(3)
        rows = []
        for k in range(-20, days):
            d = today + timedelta(days=k)
            when = min(d, today)
            for rt, p in [(self.std, own.get(d, 100)), (self.dlx, own.get(d, 100) * 1.5), *((r, lv * rng.uniform(.98, 1.02) * busy.get(d, 1)) for r, lv in zip(self.rival, LEVELS, strict=True))]:
                rows.append(dict(room_type_id=rt.id, stay_date=d, observed_at=at(when), price_original=p or None, currency="EUR", price_eur=p or None, available_rooms=None, source="t"))
        self.db.execute(RateSnapshot.__table__.insert(), rows)
        self.db.expire_all()

    def advise(self, today: date = TODAY, days: int = 30) -> dict[tuple[str, date], PriceSuggestion]:
        out = generate_for_hotel(self.db, self.hotel, today, today + timedelta(days=days), as_of=today, created_at=at(today, 7))
        names = {self.std.id: "std", self.dlx.id: "dlx"}
        return {(names.get(s.room_type_id, "?"), s.stay_date): s for s in out}


@pytest.fixture
def bench():
    b = Bench()
    yield b
    b.db.close()


def links(monkeypatch, busy: dict[str, list[date]]):
    """Adres → dolu geceler."""
    monkeypatch.setattr(ical, "fetch", lambda url, client=None: "BEGIN:VCALENDAR\r\n" + "".join(
        f"BEGIN:VEVENT\r\nDTSTART;VALUE=DATE:{d:%Y%m%d}\r\nDTEND;VALUE=DATE:{d + timedelta(days=1):%Y%m%d}\r\nEND:VEVENT\r\n" for d in busy.get(url, [])) + "END:VCALENDAR\r\n")


# ------------------------------------------------------------------ kural, gün gün
def test_hotel_without_a_calendar_tells_its_average_and_is_priced_by_it(bench):
    """Yazılan ortalama doluluk: boş otelde ucuzlayan gece indirilir, dolu otelde indirilmez."""
    night = TODAY + timedelta(days=10)
    bench.see(busy={night: 0.7})
    ready = own_sales.readiness(bench.db, bench.hotel)
    assert panel.asks_average(bench.hotel, ready) and not ready["shares"]
    first = bench.advise()[("std", night)]
    assert first.suggested_price == 100 and first.rationale["scenario"] == "no_average"
    panel.set_average_rooms(bench.db, bench.hotel, "6")
    low = bench.advise()[("std", night)]
    assert low.rationale["action"] == "lower" and low.suggested_price < 95 and low.rationale["calendar"]["average"] == 30
    assert not panel.asks_average(bench.hotel, own_sales.readiness(bench.db, bench.hotel))
    panel.set_average_rooms(bench.db, bench.hotel, "19")
    assert bench.advise()[("std", night)].suggested_price >= 100
    with pytest.raises(panel.Refused):
        panel.set_average_rooms(bench.db, bench.hotel, "21")


def test_following_the_advice_for_three_weeks_does_not_ratchet_down(bench):
    panel.set_average_rooms(bench.db, bench.hotel, "5")
    own: dict[date, float] = {}
    night = TODAY + timedelta(days=30)
    for i in range(0, 21, 3):
        today = TODAY + timedelta(days=i)
        bench.see(today, busy={night: 0.7}, own=own)
        own[night] = float(bench.advise(today)[("std", night)].suggested_price)
    assert 70 <= own[night] < 95


# ------------------------------------------------------------------ oda tipinin tek bağlantısı
def test_room_type_link_is_connected_and_read_honestly(bench, monkeypatch):
    bench.see()
    nights = [TODAY + timedelta(days=k) for k in (4, 5, 11)]
    links(monkeypatch, {"https://k.test/dlx.ics": nights})
    added, message, level, _ = panel.add_type_calendar(bench.db, bench.hotel, bench.dlx.id, "", " https://k.test/dlx.ics ", 8)
    assert (added, level) == (1, "success") and message == "Deluxe Oda takvimi bağlandı: önümüzdeki dönemde 3 gece dolu ya da satışa kapalı."
    feed = bench.db.execute(select(IcalFeed)).scalar_one()
    assert (feed.room.room_type_id, feed.room.whole, feed.units, feed.label) == (bench.dlx.id, True, 8, "Deluxe Oda")
    # satış sayısı ve doluluk ondan okunmaz
    assert ical.own_occupancy(bench.db, bench.hotel, TODAY, nights[-1]) == {} and ical.sales_calendar(bench.db, bench.hotel, TODAY) is None
    assert own_sales.readiness(bench.db, bench.hotel)["rooms"] == 0
    out = bench.advise()
    shut = out[("dlx", nights[0])].rationale
    assert shut["scenario"] == "type_full" and shut["action"] == "hold"
    assert out[("std", nights[0])].rationale["scenario"] == "few_rooms" and out[("std", nights[0])].suggested_price == 100
    bench.db.delete(feed)
    bench.db.flush()
    assert ical.type_calendars(bench.db, bench.hotel, TODAY) == {} and ical.hotel_calendar(bench.db, bench.hotel, TODAY) is None


def test_missing_room_type_is_added_by_name(bench, monkeypatch):
    bench.see()
    links(monkeypatch, {})
    for _ in range(2):  # aynı adla ikinci bağlantı yeni oda açmaz
        panel.add_type_calendar(bench.db, bench.hotel, None, " Deniz  Manzaralı Suit ", f"https://k.test/{_}.ics", 3)
        bench.db.refresh(bench.hotel)
    rooms = [r for r in bench.hotel.room_types if r.raw_name == "Deniz Manzaralı Suit"]
    assert len(rooms) == 1 and rooms[0].mapped_by == "manual"
    assert ("?", TODAY) not in bench.advise(), "fiyatı bilinmeyen odaya öneri verilmez"


@pytest.mark.parametrize(("room", "name", "url", "rooms"), [("dlx", "", "", 3), ("dlx", "", "https://a.test/1.ics\nhttps://a.test/2.ics", 3), (None, "", "https://a.test/1.ics", 3), ("dlx", "", "https://a.test/1.ics", 0)])
def test_incomplete_room_type_link_is_refused(bench, monkeypatch, room, name, url, rooms):
    links(monkeypatch, {})
    with pytest.raises(panel.Refused):
        panel.add_type_calendar(bench.db, bench.hotel, bench.dlx.id if room else None, name, url, rooms)
    with pytest.raises(LookupError):
        panel.add_type_calendar(bench.db, bench.hotel, bench.rival[0].id, "", "https://a.test/1.ics", 2)


def test_unreadable_link_leaves_no_room_type_behind(bench, monkeypatch):
    def broken(url, client=None):
        raise ical.IcalError("Takvim adresine ulaşılamadı.")

    monkeypatch.setattr(ical, "fetch", broken)
    added, message, level, _ = panel.add_type_calendar(bench.db, bench.hotel, None, "Teras Suit", "https://a.test/1.ics", 2)
    assert (added, level) == (0, "error") and message == "Takvim adresine ulaşılamadı."
    bench.db.commit()
    assert not bench.db.execute(select(RoomType).where(RoomType.raw_name == "Teras Suit")).first() and not bench.db.execute(select(IcalFeed)).first()


def watch(bench, monkeypatch, rt, busy: set[date] | None = None, units: int = 12, days: int = 40) -> IcalFeed:
    """Oda tipinin tek bağlantısı `days` gündür izleniyor; busy: dolmuş geceler."""
    links(monkeypatch, {})
    panel.add_type_calendar(bench.db, bench.hotel, rt.id, "", f"https://k.test/{rt.id}.ics", units)
    feed = bench.db.execute(select(IcalFeed).order_by(IcalFeed.id.desc())).scalars().first()
    feed.created_at = at(TODAY - timedelta(days=days))
    feed.busy = {d.isoformat(): (d - timedelta(days=3)).isoformat() for d in busy or ()}
    bench.db.flush()
    bench.db.refresh(bench.hotel)
    return feed


PAST = [TODAY - timedelta(days=k) for k in range(1, 36)]


def test_type_that_fills_often_is_raised_a_little(bench, monkeypatch):
    """Son beş haftada hafta içi hep dolan tip: benzer gecelere ölçülü zam, gerekçesiyle."""
    bench.see()
    watch(bench, monkeypatch, bench.std, {d for d in PAST if d.weekday() not in (4, 5)})
    for (room, d), s in bench.advise().items():
        q = s.rationale
        if room == "std" and d.weekday() not in (4, 5):
            assert q["scenario"] == "often" and 100 < s.suggested_price <= 116 and "hafta içi gecesinin" in q["headline"]
        else:
            assert q["action"] != "lower"


def test_calendar_of_a_few_rooms_does_not_speak_for_the_hotel(bench, monkeypatch):
    """Yirmi odalı otelin tek odasının takvimi boş: otel boş demek değildir, indirim önerilmez."""
    night = TODAY + timedelta(days=10)
    bench.see(busy={night: 0.7})
    links(monkeypatch, {})
    panel.add_calendars(bench.db, bench.hotel, "Oda 101", "https://k.test/101.ics", 1)
    bench.db.execute(select(IcalFeed)).scalar_one().created_at = at(TODAY - timedelta(days=40))
    bench.db.flush()
    out = bench.advise()
    assert all(s.rationale["action"] != "lower" for s in out.values()) and out[("std", night)].rationale["scenario"] == "few_rooms"


def test_same_type_on_two_channels_is_closed_only_when_both_are(bench, monkeypatch):
    a, b = TODAY + timedelta(days=3), TODAY + timedelta(days=4)
    links(monkeypatch, {"https://k.test/1.ics": [a, b], "https://k.test/2.ics": [b]})
    for i in (1, 2):
        panel.add_type_calendar(bench.db, bench.hotel, bench.dlx.id, "", f"https://k.test/{i}.ics", 5)
    assert ical.type_calendars(bench.db, bench.hotel, TODAY)[bench.dlx.id].closed == {b}
    assert billing.calendar_rooms(bench.db, bench.hotel.id) == 5, "aynı odalar iki kez sayılmaz"


def test_long_closure_is_not_counted_as_often_full(bench, monkeypatch):
    links(monkeypatch, {})
    panel.add_type_calendar(bench.db, bench.hotel, bench.dlx.id, "", "https://k.test/1.ics", 5)
    feed = bench.db.execute(select(IcalFeed)).scalar_one()
    feed.created_at = at(TODAY - timedelta(days=60))
    feed.busy = {(TODAY - timedelta(days=k)).isoformat(): (TODAY - timedelta(days=50)).isoformat() for k in range(1, 40)}
    bench.db.flush()
    cal = ical.type_calendars(bench.db, bench.hotel, TODAY)[bench.dlx.id]
    assert cal.filled(TODAY, 35) == (0, 0) and len(cal.closed) == 39


# ------------------------------------------------------------------ ekran
@pytest.fixture
def tidy(db, demo_hotel):
    yield
    db.rollback()
    for feed in db.execute(select(IcalFeed).where(IcalFeed.url.not_like("demo:%"))).scalars():
        db.delete(feed)
    for rt in db.execute(select(RoomType).where(RoomType.raw_name == "Bahçe Suiti")).scalars():
        db.delete(rt)
    if told := db.get(AppSetting, f"average_rooms:{demo_hotel.id}"):
        db.delete(told)
    db.commit()


def test_screens_ask_only_a_hotel_without_ical_for_its_average(hotel_browser, db, demo_hotel, tidy, monkeypatch):
    monkeypatch.setattr(ical, "feeds_for", lambda db, hotel_id: [])
    title = "ortalama kaç odanız doluydu?"
    assert title in hotel_browser.get("/panel").text and title in hotel_browser.get("/panel/ayarlar").text
    assert "ormal fiyat" not in hotel_browser.get("/panel/ayarlar").text + hotel_browser.get("/panel/hos-geldiniz").text
    assert hotel_browser.post("/panel/doluluk", {"rooms": "3", "nereden": "panel"}).headers["location"] == "/panel"
    assert title not in hotel_browser.get("/panel").text
    db.expire_all()
    assert own_sales.average_full(db, demo_hotel, TODAY) == pytest.approx(3 / demo_hotel.room_count)


def test_settings_screen_connects_a_room_type(hotel_browser, db, demo_hotel, tidy, monkeypatch):
    links(monkeypatch, {})
    r = hotel_browser.post("/panel/ayarlar/takvim", {"kind": "tip", "room_type": "", "new_room": "Bahçe Suiti", "url": "https://k.test/b.ics", "units": "4"})
    assert r.status_code == 303
    db.expire_all()
    feed = db.execute(select(IcalFeed).where(IcalFeed.url == "https://k.test/b.ics")).scalar_one()
    assert feed.room.whole and feed.units == 4 and db.get(RoomType, feed.room.room_type_id).raw_name == "Bahçe Suiti"
    assert "Bahçe Suiti" in hotel_browser.get("/panel/ayarlar").text
    assert hotel_browser.post("/panel/ayarlar/takvim", {"kind": "tip", "room_type": "999999", "url": "https://k.test/c.ics", "units": "4"}).status_code == 404
