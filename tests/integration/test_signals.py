"""Gün içinde değişen durum: ikinci bakış, hızlı dolan otel, dolan oda tipi."""
from datetime import date, datetime, time, timedelta, timezone

import pytest
from sqlalchemy import select

from app.models import AppSetting, Hotel, Notification, PriceSuggestion, RateSnapshot, RoomType
from app.services import ical, pipeline
from app.services.market import compset_ids
from app.services.providers.base import ProviderError
from app.services.providers.live import GOOGLE_ROOM_NAME

TODAY = date.today()


@pytest.fixture
def clean(db, demo_hotel):
    """Denemenin yazdığı değerler ve ayarlar diğer testlere kalmasın."""
    yield
    db.rollback()
    if row := db.get(AppSetting, "second_look"):
        db.delete(row)
    db.commit()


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


def test_night_is_repriced_the_hour_a_room_type_closes(db, demo_hotel, monkeypatch):
    monkeypatch.setattr(pipeline, "subscriber_hotels", lambda db: [demo_hotel])
    monkeypatch.setattr(ical, "own_occupancy", lambda db, h, a, b: {})
    state = {"closed": set()}
    monkeypatch.setattr(ical, "type_calendars", lambda db, h, today: {1: ical.TypeCalendar(set(state["closed"]), set(), TODAY)})
    monkeypatch.setattr(ical, "sync_all", lambda db: state.update(closed=state.get("next", set())) or (1, 0))
    seen = []
    monkeypatch.setattr(pipeline, "refresh_night", lambda db, h, a, b, t, title: seen.append((a, b)))
    pipeline.job_ical(db, TODAY)
    assert seen == []
    state["next"] = {TODAY + timedelta(days=4), TODAY + timedelta(days=300)}
    pipeline.job_ical(db, TODAY)
    assert seen == [(TODAY + timedelta(days=4),) * 2]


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
