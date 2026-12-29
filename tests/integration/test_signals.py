"""Takvimsiz otelin işaretleri canlı yolda: ortalama doluluk, misafir puanı, gün içi ikinci bakış, hızlı dolan otel."""
from datetime import date, datetime, time, timedelta, timezone

import pytest
from sqlalchemy import select

from app.models import AppSetting, Hotel, Notification, PriceSuggestion, RateSnapshot, RoomType
from app.services import guest_scores, ical, own_sales, pipeline, pricing
from app.services.market import compset_ids
from app.services.providers.base import HotelInfo, ProviderError
from app.services.providers.live import GOOGLE_ROOM_NAME

TODAY = date.today()


@pytest.fixture
def clean(db, demo_hotel):
    """Denemenin yazdığı değerler ve ayarlar diğer testlere kalmasın."""
    yield
    db.rollback()
    for key in (f"average_rooms:{demo_hotel.id}", guest_scores.KEY, "second_look"):
        if row := db.get(AppSetting, key):
            db.delete(row)
    db.commit()


# ------------------------------------------------------------------ ortalama doluluk
def test_hotel_without_a_calendar_tells_its_average_once(hotel_browser, db, demo_hotel, clean, monkeypatch):
    from app.routers import hotel as router

    monkeypatch.setattr(router, "occupancy_days", lambda *a: {TODAY: {"own": None, "comp": None}})
    title = "Son 30 gecede ortalama kaç odanız doluydu?"
    assert title in hotel_browser.get("/panel").text
    assert own_sales.average_full(db, demo_hotel, TODAY) is None
    r = hotel_browser.post("/panel/doluluk", {"rooms": str(demo_hotel.room_count // 2), "nereden": "panel"})
    assert r.status_code == 303 and r.headers["location"] == "/panel"
    db.expire_all()
    assert 0.4 < own_sales.average_full(db, demo_hotel, TODAY) <= 0.5
    assert own_sales.average_full(db, demo_hotel, TODAY + timedelta(days=60)) is None  # eskidi, yeniden sorulur
    assert title not in hotel_browser.get("/panel").text
    assert f"Yaklaşık {demo_hotel.room_count // 2} oda" in hotel_browser.get("/panel/ayarlar").text


@pytest.mark.parametrize("value", ["-1", "9999", "beş", ""])
def test_impossible_numbers_are_refused(hotel_browser, db, demo_hotel, clean, value):
    hotel_browser.post("/panel/doluluk", {"rooms": value})
    assert own_sales.average_full(db, demo_hotel, TODAY) is None


def test_half_empty_hotel_without_a_calendar_is_asked_for_smaller_raises(db, demo_hotel, clean, monkeypatch):
    monkeypatch.setattr(pricing, "compset_occupancy", lambda *a: {})

    def total():
        return sum(float(s.suggested_price) for s in pricing.generate_for_hotel(db, demo_hotel, TODAY, TODAY + timedelta(days=25), persist=False)
                   if s.rationale["action"] == "raise")

    own_sales.set_average_full(db, demo_hotel.id, demo_hotel.room_count, TODAY)
    busy = total()
    own_sales.set_average_full(db, demo_hotel.id, 1, TODAY)
    assert busy > 0 and total() < busy


def test_often_full_hotel_is_told_why_its_price_is_low(db, demo_hotel, monkeypatch):
    monkeypatch.setattr(pricing, "compset_occupancy", lambda *a: {})

    def ask(full):
        monkeypatch.setattr(pricing, "seen_full", lambda prices, today: (full, 35))
        return pricing.generate_for_hotel(db, demo_hotel, TODAY, TODAY + timedelta(days=25), persist=False)

    usual, often = ask(7), ask(20)
    assert sum(float(s.suggested_price) for s in often) > sum(float(s.suggested_price) for s in usual)
    assert any(s.rationale["headline"].startswith("Son 35 gecenin 20 tanesinde") for s in often)


# ------------------------------------------------------------------ misafir puanı
def test_guest_scores_are_kept_with_the_weekly_listing(db, demo_hotel, clean):
    near = list(db.execute(select(Hotel).where(Hotel.province == demo_hotel.province, Hotel.district == demo_hotel.district, Hotel.source_id.is_not(None))).scalars())
    infos = {h.source_id: HotelInfo(h.source_id, h.name, h.province, h.district, guest_rating=4.2, votes=100, hint_price=50.0, hint_date=TODAY) for h in near}
    infos["x"] = HotelInfo("x", "Puansız", "Muğla", "Bodrum")
    assert guest_scores.store(db, infos, TODAY) == len(near)
    rated = demo_hotel if demo_hotel.source_id else near[0]
    gap = guest_scores.gap(db, rated, {TODAY: 75.0}, TODAY)
    assert gap is None if len(near) < 13 else 0.4 < gap < 0.6
    assert guest_scores.gap(db, rated, {TODAY: 75.0}, TODAY + timedelta(days=90)) is None  # eskimiş


# ------------------------------------------------------------------ gün içi
class Look:
    name = "google"

    def __init__(self, prices):
        self.prices, self.asked = prices, []

    def night_prices(self, province, city, night):
        self.asked.append((province, city, night))
        return self.prices if len(self.asked) == 1 else {}


def bundle(rates):
    return type("B", (), {"rates": rates, "mode": "live"})()


def test_second_look_is_off_by_default(db, monkeypatch):
    monkeypatch.setattr(pipeline, "get_providers", lambda tracker=None: pytest.fail("kapalıyken istek atılmamalı"))
    assert pipeline.job_second_look(db, TODAY)[0] == 0


def test_second_look_stores_only_what_changed_since_morning(db, demo_hotel, clean, monkeypatch):
    morning = datetime.combine(TODAY, time(0, 1), tzinfo=timezone.utc)
    ids = compset_ids(db, demo_hotel.id)[:4]
    rivals = [db.get(Hotel, i) for i in ids]
    old_ids = {h.id: h.source_id for h in rivals}
    monkeypatch.setattr(pipeline, "subscriber_hotels", lambda db: [demo_hotel])
    seen = []
    monkeypatch.setattr(pipeline, "refresh_night", lambda db, h, a, b, t, title: seen.append((h.id, a, b)) or 1)
    for n, h in enumerate(rivals):
        h.source_id = f"google-t{n}"
        rt = pipeline.ensure_room_type(db, h, GOOGLE_ROOM_NAME)
        db.flush()
        db.add(RateSnapshot(room_type_id=rt.id, stay_date=TODAY, observed_at=morning, price_original=100, currency="EUR", price_eur=100, source="google"))
    pipeline.set_setting(db, "second_look", True)
    look = Look({"google-t0": 101.0, "google-t1": 140.0, "google-t2": None, "google-t3": 100.0, "google-yabanci": 60.0})
    monkeypatch.setattr(pipeline, "get_providers", lambda tracker=None: bundle(look))
    rows, message = pipeline.job_second_look(db, TODAY)
    assert rows == 2 and len(look.asked) == 1 and seen == [(demo_hotel.id, TODAY, TODAY)], message  # %40 pahalanan ve satıştan düşen

    empty = Look({f"google-t{n}": None for n in range(4)})  # hiç fiyat gelmediyse herkes dolu sanılmaz
    monkeypatch.setattr(pipeline, "get_providers", lambda tracker=None: bundle(empty))
    assert pipeline.job_second_look(db, TODAY)[0] == 0
    for h in rivals:
        h.source_id = old_ids[h.id]
    db.rollback()


def test_second_look_survives_a_provider_error(db, demo_hotel, clean, monkeypatch):
    class Broken:
        name = "google"

        def night_prices(self, *a):
            raise ProviderError("bakiye bitti")

    monkeypatch.setattr(pipeline, "subscriber_hotels", lambda db: [demo_hotel])
    monkeypatch.setattr(pipeline, "get_providers", lambda tracker=None: bundle(Broken()))
    pipeline.set_setting(db, "second_look", True)
    assert pipeline.job_second_look(db, TODAY)[0] == 0


def test_night_is_repriced_the_hour_the_hotel_fills_up(db, demo_hotel, monkeypatch):
    monkeypatch.setattr(pipeline, "subscriber_hotels", lambda db: [demo_hotel])
    level = {"now": 0.3}
    monkeypatch.setattr(ical, "own_occupancy", lambda db, h, a, b: {TODAY: 0.4, TODAY + timedelta(days=3): level["now"]})
    monkeypatch.setattr(ical, "sync_all", lambda db: level.update(now=level.get("next", 0.3)) or (1, 0))
    seen = []
    monkeypatch.setattr(pipeline, "refresh_night", lambda db, h, a, b, t, title: seen.append((a, b)))
    pipeline.job_ical(db, TODAY)
    assert seen == []
    level["next"] = 0.55
    pipeline.job_ical(db, TODAY)
    assert seen == [(TODAY + timedelta(days=3),) * 2]


def test_refreshed_night_tells_the_hotel_only_when_the_price_really_moved(db, demo_hotel, monkeypatch):
    rt = db.execute(select(RoomType).where(RoomType.hotel_id == demo_hotel.id)).scalars().first()
    q = select(PriceSuggestion).where(PriceSuggestion.room_type_id == rt.id, PriceSuggestion.stay_date == TODAY).order_by(PriceSuggestion.id.desc())
    old = float(db.execute(q).scalars().first().suggested_price)

    def fake(k, action):
        s = PriceSuggestion(room_type_id=rt.id, stay_date=TODAY, suggested_price=old * k, rationale={"action": action, "headline": "Yoğun gece"})
        return lambda *a, **kw: [s]

    title = "Bu gece gün içinde hareketlendi"
    for k, action, told in ((1.03, "raise", 0), (1.3, "hold", 0), (1.3, "raise", 1)):
        monkeypatch.setattr(pipeline, "generate_for_hotel", fake(k, action))
        assert pipeline.refresh_night(db, demo_hotel, TODAY, TODAY, TODAY, title) == told
    note = [n for n in db.new if isinstance(n, Notification)]
    assert len(note) == 1 and "Yoğun gece" in note[0].body
    db.rollback()


def test_admin_switches_the_second_look(admin_browser, db, clean):
    form = {"scan_scope": "all", "horizon_days": "30"}
    admin_browser.post("/admin/sistem", {**form, "second_look": "1"})
    db.expire_all()
    assert pipeline.get_setting(db, "second_look") is True
    assert 'name="second_look" value="1" checked' in admin_browser.get("/admin/sistem").text
    admin_browser.post("/admin/sistem", form)
    db.expire_all()
    assert pipeline.get_setting(db, "second_look") is False
