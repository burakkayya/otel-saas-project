"""Normal fiyat ve oda tipi takvimi canlı yolda: ekran → veritabanı → öneri."""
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
    RoomNormal,
    RoomType,
)
from app.services import billing, ical, normal_price, own_sales, panel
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
def test_squeeze_passes_and_the_price_returns_to_normal(bench):
    """Pazar sıkışır → zam; otelci uygular; sıkışma geçer → normal fiyata dönüş; sonra koru."""
    night = TODAY + timedelta(days=12)
    panel.save_normal_prices(bench.db, bench.hotel, {bench.std.id: "100"})
    bench.see(busy={night: 1.6})
    up = bench.advise()[("std", night)]
    assert up.rationale["action"] == "raise" and 130 <= up.suggested_price <= 160
    assert facade_rows(up)[0] == ["Normal fiyatınız", "€100"]
    bench.see(TODAY + timedelta(days=1), busy={night: 1.6}, own={night: float(up.suggested_price)})
    keep = bench.advise(TODAY + timedelta(days=1))[("std", night)]
    assert keep.rationale["action"] == "hold" and keep.rationale["headline"].startswith("Fiyatınız bu gecenin yoğunluğuna uygun")
    bench.see(TODAY + timedelta(days=2), own={night: float(up.suggested_price)})
    back = bench.advise(TODAY + timedelta(days=2))[("std", night)]
    assert back.suggested_price == 100 and back.rationale["headline"] == "Pazardaki sıkışma geçti: normal fiyatınıza dönün"
    bench.see(TODAY + timedelta(days=3))
    done = bench.advise(TODAY + timedelta(days=3))[("std", night)]
    assert done.rationale["action"] == "hold" and done.rationale["headline"] == "Pazarda sıkışma yok: normal fiyatınızı koruyun"


def facade_rows(s: PriceSuggestion) -> list[list[str]]:
    from app.services.facade import price_sum

    return price_sum(s.rationale, float(s.suggested_price))


def test_random_markets_never_put_any_room_under_its_normal_price(bench):
    """Üç hafta boyunca rastgele oynayan pazar ve rastgele uygulanan öneriler: hiçbir oda, hiçbir gece normal fiyatın altında değil."""
    rng = random.Random(8)
    panel.save_normal_prices(bench.db, bench.hotel, {bench.std.id: "96.5", bench.dlx.id: "141"})
    own: dict[date, float] = {}
    for i in range(0, 21, 3):
        today = TODAY + timedelta(days=i)
        nights = [today + timedelta(days=k) for k in range(31)]
        bench.see(today, busy={d: rng.choice([1, 1, 0.5, 0.8, 1.4, 2.5, 0]) for d in nights}, own={**{d: rng.choice([100, 100, 60, 130]) for d in nights}, **own})
        for (room, d), s in bench.advise(today).items():
            assert float(s.suggested_price) >= {"std": 96.5, "dlx": 141}[room], (room, d, s.rationale["headline"])
            assert s.price_floor <= s.suggested_price <= s.price_ceiling
            if room == "std" and rng.random() < 0.6:
                own[d] = float(s.suggested_price)


def test_hotel_unseen_on_google_gets_advice_from_its_normal_price(bench):
    bench.see(own={TODAY + timedelta(days=k): 0 for k in range(-20, 45)}, busy={TODAY + timedelta(days=12): 1.6})
    first = bench.advise()[("std", TODAY + timedelta(days=5))]
    assert first.rationale["scenario"] == "no_normal"
    panel.save_normal_prices(bench.db, bench.hotel, {bench.std.id: "80", bench.dlx.id: "120"})
    out = bench.advise()
    assert float(out[("std", TODAY + timedelta(days=5))].suggested_price) == 80 and float(out[("dlx", TODAY + timedelta(days=5))].suggested_price) == 120
    assert 105 <= float(out[("std", TODAY + timedelta(days=12))].suggested_price) <= 130 and out[("dlx", TODAY + timedelta(days=12))].suggested_price > 150


# ------------------------------------------------------------------ normal fiyat girişi
def test_starting_value_is_the_quietest_price_not_the_middle(bench):
    bench.see(own={TODAY + timedelta(days=k): 100 if k % 7 else 80 for k in range(45)} | {TODAY + timedelta(days=9): 8})
    rows = {r["name"]: r for r in panel.normal_prices(bench.db, bench.hotel)}
    assert rows["Standart Oda"]["price"] is None and rows["Standart Oda"]["start"] == 80, "yanlış girilmiş €8 başlangıç olmaz"
    assert rows["Deluxe Oda"]["start"] == 120


def test_our_own_raise_does_not_become_the_starting_value(bench):
    nights = {TODAY + timedelta(days=k): 1.6 for k in range(3, 6)}
    bench.see(busy=nights)
    up = bench.advise()
    bench.see(TODAY, own={d: float(up[("std", d)].suggested_price) for d in nights})
    assert {r["name"]: r["start"] for r in panel.normal_prices(bench.db, bench.hotel)}["Standart Oda"] == 100


@pytest.mark.parametrize(("text", "ok"), [("120", True), ("99,5", True), ("", True), ("0", False), ("-5", False), ("yüz", False), ("nan", False), ("250", False)])
def test_normal_price_is_checked_before_saving(bench, text, ok):
    bench.see()
    bench.db.get(HotelSettings, bench.hotel.id).max_price_eur = 200
    key = bench.std.id
    if ok:
        assert panel.save_normal_prices(bench.db, bench.hotel, {key: text}).startswith("Normal fiyatlarınız kaydedildi")
        assert normal_price.typed_prices(bench.db, [key]).get(key) == ({"120": 120, "99,5": 99.5}.get(text))
    else:
        with pytest.raises(panel.Refused) as e:
            panel.save_normal_prices(bench.db, bench.hotel, {key: text})
        assert set(e.value.fields) == {f"normal_{key}"} and normal_price.typed_prices(bench.db, [key]) == {}


def test_high_normal_price_is_answered_with_what_it_will_do(bench):
    bench.see()
    assert "altında: o gecelerde yükseltmeniz önerilecek" in panel.save_normal_prices(bench.db, bench.hotel, {bench.std.id: "130"})
    with pytest.raises(LookupError):
        panel.save_normal_prices(bench.db, bench.hotel, {bench.rival[0].id: "50"})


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
    assert ("?", TODAY) not in bench.advise(), "fiyatı da normal fiyatı da bilinmeyen odaya öneri verilmez"
    panel.save_normal_prices(bench.db, bench.hotel, {bench.std.id: "100", rooms[0].id: "220"})
    assert float(bench.advise()[("?", TODAY)].suggested_price) == 220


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


def test_hotel_with_ical_goes_under_its_typed_price_when_the_calendar_supports_it(bench, monkeypatch):
    """Normal fiyat tabanı yalnız iCal paylaşmayan otelindir: takvim bağlanınca kanıtlı indirim yazılan fiyatın altına inebilir."""
    night = TODAY + timedelta(days=10)
    bench.see(busy={night: 0.7})
    panel.save_normal_prices(bench.db, bench.hotel, {bench.std.id: "100", bench.dlx.id: "150"})
    kept = bench.advise()
    assert kept[("std", night)].suggested_price == 100 and kept[("std", night)].rationale["normal"]
    feed = watch(bench, monkeypatch, bench.std)
    out = bench.advise()
    q = out[("std", night)].rationale
    assert q["action"] == "lower" and out[("std", night)].suggested_price < 95 and q["scenario"] == "dip" and q["calendar"]["alike"][0] == 0
    assert all(s.rationale["normal"] is None and "ormal fiyat" not in s.rationale["headline"] + s.rationale["text"] for s in out.values())
    assert facade_rows(out[("std", night)])[0] == ["Kendi koyduğunuz fiyat", "€100"]
    assert "şu an kullanılmıyor" in panel.save_normal_prices(bench.db, bench.hotel, {bench.std.id: "100"})
    # takvim bir haftadır okunamıyorsa kanıt yoktur: otel yeniden iCal paylaşmayan otel gibi korunur
    feed.synced_at = at(TODAY - timedelta(days=ical.STALE_DAYS + 1))
    bench.db.flush()
    assert all(s.suggested_price >= {"std": 100, "dlx": 150}[room] for (room, _), s in bench.advise().items())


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
    for row in db.execute(select(RoomNormal)).scalars():
        db.delete(row)
    for feed in db.execute(select(IcalFeed).where(IcalFeed.url.not_like("demo:%"))).scalars():
        db.delete(feed)
    for rt in db.execute(select(RoomType).where(RoomType.raw_name == "Bahçe Suiti")).scalars():
        db.delete(rt)
    if told := db.get(AppSetting, f"average_rooms:{demo_hotel.id}"):
        db.delete(told)
    db.commit()


@pytest.fixture
def no_ical(monkeypatch, demo_hotel):
    """Demo otelinin takvimleri yokmuş gibi."""
    monkeypatch.setattr(ical, "feeds_for", lambda db, hotel_id: [])


def test_settings_screen_saves_normal_prices(hotel_browser, db, demo_hotel, tidy, no_ical):
    page = hotel_browser.get("/panel/ayarlar").text
    assert "Normal fiyatınız" in page and "Son 30 gecede ortalama kaç odanız doluydu?" in page
    rt = demo_hotel.room_types[0]
    r = hotel_browser.post("/panel/ayarlar/normal-fiyatlar", {f"normal_{rt.id}": "120", "nereden": "ayarlar"})
    assert r.status_code == 303 and r.headers["location"] == "/panel/ayarlar#normal-fiyatlar"
    db.expire_all()
    assert normal_price.typed_prices(db, [rt.id]) == {rt.id: 120}
    bad = hotel_browser.post("/panel/ayarlar/normal-fiyatlar", {f"normal_{rt.id}": "abc"})
    assert bad.status_code == 422 and "Fiyatı rakamla yazın" in bad.text and 'value="abc"' in bad.text
    assert hotel_browser.post("/panel/ayarlar/normal-fiyatlar", {"normal_999999": "50"}).status_code == 404


def test_hotel_with_ical_is_not_told_about_the_normal_price(hotel_browser, db, demo_hotel, tidy):
    db.add(IcalFeed(hotel_id=demo_hotel.id, label="Oda", url="https://k.test/demo.ics", units=1, busy={}, synced_at=datetime.now(timezone.utc)))
    db.commit()
    panel.regenerate(db, demo_hotel)  # önceki testler takvimsizmiş gibi öneri yazmış olabilir
    db.commit()
    for page in ("/panel", "/panel/ayarlar", "/panel/hos-geldiniz"):
        text = hotel_browser.get(page).text
        assert "ormal fiyat" not in text and "ortalama kaç odanız" not in text, page


def test_dashboard_asks_for_the_normal_price_then_for_the_average(hotel_browser, db, demo_hotel, tidy, no_ical, monkeypatch):
    days = panel.occupancy_days  # demo otelinin doluluğu Google'dan tahmin ediliyor; tahmini olmayan otele sorulur
    monkeypatch.setattr(panel, "occupancy_days", lambda *a: {d: {**v, "own": None} for d, v in days(*a).items()})
    assert "Normal fiyatınızı girin" in hotel_browser.get("/panel").text
    rt = demo_hotel.room_types[0]
    assert hotel_browser.post("/panel/ayarlar/normal-fiyatlar", {f"normal_{rt.id}": "90", "nereden": "panel"}).headers["location"] == "/panel"
    page = hotel_browser.get("/panel").text
    assert "Normal fiyatınızı girin" not in page and "ortalama kaç odanız doluydu?" in page
    assert "Normal fiyatınızı girin" in hotel_browser.get("/panel/hos-geldiniz").text
    assert hotel_browser.post("/panel/doluluk", {"rooms": "3", "nereden": "panel"}).status_code == 303
    assert "ortalama kaç odanız doluydu?" not in hotel_browser.get("/panel").text
    assert hotel_browser.post("/panel/doluluk", {"rooms": "9999", "nereden": "panel"}).status_code in (303, 422)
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


def test_half_empty_hotel_is_not_asked_for_a_raise(bench):
    """Ortalama doluluk sorusu yalnız iCal paylaşmayan otele sorulur ve yalnız zammı durdurur."""
    night = TODAY + timedelta(days=12)
    bench.see(busy={night: 1.6})
    ready = own_sales.readiness(bench.db, bench.hotel)
    assert panel.asks_average(bench.hotel, ready, {}) and not ready["shares"]
    assert bench.advise()[("std", night)].rationale["action"] == "raise"
    panel.set_average_rooms(bench.db, bench.hotel, "6")
    q = bench.advise()[("std", night)].rationale
    assert q["action"] == "hold" and q["scenario"] == "half_empty" and "%30" in q["headline"]
    ready = own_sales.readiness(bench.db, bench.hotel)
    assert ready["average"]["rooms"] == 6 and ready["average_fresh"] and not panel.asks_average(bench.hotel, ready, {})
    panel.set_average_rooms(bench.db, bench.hotel, "15")
    assert bench.advise()[("std", night)].rationale["action"] == "raise"
    with pytest.raises(panel.Refused):
        panel.set_average_rooms(bench.db, bench.hotel, "21")


def test_normal_price_is_asked_again_after_a_month(bench):
    bench.see()
    panel.save_normal_prices(bench.db, bench.hotel, {bench.std.id: "120", bench.dlx.id: "150"})  # görülen: 100 ve 150
    rows = panel.normal_prices(bench.db, bench.hotel)
    assert panel.to_ask(bench.db, rows) == []
    for rt in (bench.std, bench.dlx):
        bench.db.get(RoomNormal, rt.id).updated_at -= timedelta(days=normal_price.ASK_DAYS + 1)
    bench.db.flush()
    assert [r["id"] for r in panel.to_ask(bench.db, rows)] == [bench.std.id]  # deluxe'ün fiyatı düşmedi: sorulmaz
    panel.save_normal_prices(bench.db, bench.hotel, {bench.std.id: "120"})    # aynı fiyatı onaylamak da yeter
    assert panel.to_ask(bench.db, panel.normal_prices(bench.db, bench.hotel)) == []
