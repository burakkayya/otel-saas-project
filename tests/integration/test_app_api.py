"""Telefon uygulamasının veri servisi: oturum, ekran verisi, işlemler, mağaza kuralları."""
from __future__ import annotations

import json
import re
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, update

from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.models import (
    AppSession,
    AppSetting,
    AuditLog,
    CompetitorSet,
    Hotel,
    HotelSettings,
    IcalFeed,
    Notification,
    PriceSuggestion,
    RoomType,
    StayOutcome,
    User,
    utcnow,
)
from app.security import hash_password, login_limiter
from app.services import panel
from tests.conftest import ADMIN_EMAIL, ADMIN_PASSWORD, HOTEL_EMAIL, HOTEL_PASSWORD, csrf_from, login

API = "/api/app/v1"
SCREENS = ["durum", "bugun", "oneriler", "oneriler?gun=90&sadece=onemli", "pazar", "pazar?gun=30", "talep", "rakipler", "etki", "gecmis-test", "raporlar",
           "ayarlar", "oda-tipleri", "abonelik", "bildirimler", "kurulum"]


class Phone:
    def __init__(self, email: str = HOTEL_EMAIL, password: str = HOTEL_PASSWORD):
        self.client = TestClient(app)
        r = self.client.post(f"{API}/giris", json={"email": email, "password": password})
        assert r.status_code == 200, r.text
        self.first = r.json()
        self.client.headers["Authorization"] = f"Bearer {self.first['token']}"

    def get(self, path: str):
        return self.client.get(f"{API}/{path}")

    def post(self, path: str, body: dict | None = None):
        return self.client.post(f"{API}/{path}", json=body or {})


@pytest.fixture
def phone():
    return Phone()


@pytest.fixture
def spare(db):
    """Aynı otelin ikinci yetkilisi: silme ve parola denemeleri demo hesabına dokunmasın."""
    hotel_id = db.execute(select(User.hotel_id).where(User.email == HOTEL_EMAIL)).scalar_one()
    user = User(email="ikinci@ornek.test", full_name="İkinci Yetkili", password_hash=hash_password("IkinciParola1"), role="hotel", hotel_id=hotel_id)
    db.add(user)
    db.commit()
    uid = user.id
    yield user
    db.expire_all()
    db.execute(update(AuditLog).where(AuditLog.user_id == uid).values(user_id=None))
    db.delete(db.get(User, uid))
    db.commit()


# --------------------------------------------------------------------------- oturum
def test_sign_in_gives_a_key_and_only_its_hash_is_stored(phone, db):
    assert phone.first["hotel"]["name"] and phone.first["user"]["email"] == HOTEL_EMAIL
    token = phone.first["token"]
    assert len(token) > 40 and "set-cookie" not in phone.get("durum").headers
    assert token not in [s.token_hash for s in db.execute(select(AppSession)).scalars()]


def test_wrong_password_is_told_apart_from_an_ended_session(client):
    login_limiter.reset("testclient:yanlis@ornek.test")
    bad = {"email": "Yanlis@ornek.test ", "password": "x"}
    for _ in range(login_limiter.max_attempts):
        r = client.post(f"{API}/giris", json=bad)
        assert (r.status_code, r.json()["detail"]) == (400, "E-posta veya parola hatalı.")
    r = client.post(f"{API}/giris", json=bad)
    assert r.status_code == 429 and "5 dakika" in r.json()["detail"]
    login_limiter.reset("testclient:yanlis@ornek.test")
    assert client.post(f"{API}/giris", json={}).status_code == 422


@pytest.mark.parametrize("path", [s for s in SCREENS if "?" not in s] + ["rakipler/harita.svg", "raporlar/oneriler-30-gun.csv"])
def test_screens_need_a_session(client, path):
    for headers in ({}, {"Authorization": "Bearer yanlis"}, {"Authorization": "Bearer "}):
        assert client.get(f"{API}/{path}", headers=headers).status_code == 401


def test_the_site_cookie_does_not_open_the_app_service(client):
    login(client, HOTEL_EMAIL, HOTEL_PASSWORD)
    assert client.get(f"{API}/bugun").status_code == 401


def test_admin_account_is_sent_to_the_site(client):
    r = client.post(f"{API}/giris", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    assert r.status_code == 403 and "otel hesapları" in r.json()["detail"]


def test_signing_out_ends_the_session_on_the_server(phone):
    other = Phone()
    assert phone.post("cikis").status_code == 204 and phone.post("cikis").status_code == 204
    assert phone.get("durum").status_code == 401 and other.get("durum").status_code == 200


def test_session_ends_thirty_days_after_the_last_use(phone, db):
    row = db.execute(select(AppSession).order_by(AppSession.id.desc())).scalars().first()
    row.used_at = utcnow() - timedelta(days=29)
    db.commit()
    assert phone.get("durum").status_code == 200
    db.refresh(row)
    assert (utcnow().replace(tzinfo=None) - row.used_at.replace(tzinfo=None)).total_seconds() < 60
    row.used_at = utcnow() - timedelta(seconds=settings.app_session_max_age + 60)
    db.commit()
    assert phone.get("durum").status_code == 401


def test_changing_the_password_keeps_this_phone_and_signs_the_others_out(spare):
    first, second = Phone(spare.email, "IkinciParola1"), Phone(spare.email, "IkinciParola1")
    r = first.post("hesap", {"full_name": "İkinci Yetkili", "current_password": "yanlis", "new_password": "YeniParola22"})
    assert r.status_code == 422 and r.json()["errors"]
    r = first.post("hesap", {"full_name": "Yeni Ad", "current_password": "IkinciParola1", "new_password": "YeniParola22"})
    assert r.status_code == 200 and r.json()["user"]["name"] == "Yeni Ad"
    assert first.get("durum").status_code == 200 and second.get("durum").status_code == 401


def test_account_can_be_deleted_in_the_app(spare, db, demo_hotel):
    phone, feeds, uid, email = Phone(spare.email, "IkinciParola1"), db.execute(select(func.count()).select_from(IcalFeed)).scalar(), spare.id, spare.email
    r = phone.post("hesap/sil", {"password": "yanlis"})
    assert r.status_code == 422 and r.json()["errors"]["password"]
    assert phone.post("hesap/sil", {"password": "IkinciParola1"}).status_code == 200
    db.expire_all()
    gone = db.get(User, uid)
    assert not gone.is_active and email not in gone.email and "Yetkili" not in gone.full_name
    assert phone.get("durum").status_code == 401
    assert phone.client.post(f"{API}/giris", json={"email": email, "password": "IkinciParola1"}).status_code == 400
    assert not db.execute(select(AuditLog).where(AuditLog.user_id == uid, AuditLog.ip.is_not(None))).first()
    assert not db.execute(select(AuditLog).where(AuditLog.entity_id == email)).first()
    # otelin başka yetkilisi var: abonelik ve takvimler kalır
    assert db.get(Hotel, demo_hotel.id).active_subscription and db.execute(select(func.count()).select_from(IcalFeed)).scalar() == feeds


def test_deleting_the_last_account_deletes_the_hotels_own_data(db, demo_hotel):
    from app.services import panel

    user = db.execute(select(User).where(User.email == HOTEL_EMAIL)).scalar_one()
    try:
        db.add(IcalFeed(hotel_id=demo_hotel.id, label="Deneme", url="https://ornek.test/a.ics", units=1))
        db.flush()
        panel.delete_account(db, user, demo_hotel)
        db.flush()
        db.refresh(demo_hotel)
        assert demo_hotel.active_subscription is None
        for table in (IcalFeed, HotelSettings, StayOutcome, Notification, CompetitorSet):
            assert not db.execute(select(table).where(table.hotel_id == demo_hotel.id)).first(), table
        rooms = [r.id for r in demo_hotel.room_types]
        assert rooms and not db.execute(select(PriceSuggestion).where(PriceSuggestion.room_type_id.in_(rooms))).first()
        assert not db.get(AppSetting, f"average_rooms:{demo_hotel.id}")
    finally:
        db.rollback()


def test_password_reset_never_tells_whether_an_account_exists(client):
    answers = {client.post(f"{API}/parola-sifirla", json={"email": e}).json()["message"] for e in (HOTEL_EMAIL, "yok@ornek.test")}
    assert len(answers) == 1


# --------------------------------------------------------------------------- ekranlar
@pytest.mark.parametrize("path", SCREENS)
def test_every_screen_answers_without_selling_anything(phone, path):
    r = phone.get(path)
    assert r.status_code == 200, r.text
    body = json.dumps(r.json(), ensure_ascii=False)
    # Mağaza kuralı: uygulamada satın almaya ya da kayda giden yol, paket fiyatı yok
    assert not re.search(r"/fiyatlar|/kayit|/rapor\b|₺|Abone ol|satın al", body)
    assert "None" not in body and "NaN" not in body


BLOCKS = {"text", "facts", "rows", "table", "chart", "band", "steps", "link"}


def blocks(value):
    if isinstance(value, dict):
        if "t" in value:
            yield value
        value = list(value.values())
    if isinstance(value, list):
        for v in value:
            yield from blocks(v)


def test_screens_use_only_blocks_the_app_can_draw(phone, db, demo_hotel):
    first = phone.get("oneriler").json()["rows"][0]["id"]
    found = [b for p in [*SCREENS, f"oneriler/{first}"] for b in blocks(phone.get(p).json())]
    assert {b["t"] for b in found} <= BLOCKS and {"text", "facts", "rows", "table", "chart", "steps"} <= {b["t"] for b in found}
    for b in found:
        if b["t"] == "chart":
            assert b["alt"] and b["unit"] in ("eur", "pct", "score", "") and all(len(s["data"]) == len(b["labels"]) for s in b["series"])
            assert all(re.fullmatch(r"series-[1-4]", s["color"]) for s in b["series"])
        if b["t"] == "table":
            assert all(len(r) == len(b["head"]) for r in b["rows"])


def test_today_matches_the_site(phone, hotel_browser):
    today = phone.get("bugun").json()
    assert len(today["rooms"]) >= 1 and len(today["rooms"][0]["nights"]) >= 30
    page = hotel_browser.get("/panel").text
    assert today["focus"]["text"].split(" 30 günde ")[-1].split(",")[0].rstrip(".") in page
    assert all(r["why"] for r in today["focus"]["rows"])


def test_suggestion_of_another_hotel_is_hidden(phone, db, demo_hotel):
    other = db.execute(select(PriceSuggestion.id).join(RoomType).where(RoomType.hotel_id != demo_hotel.id)).scalars().first()
    assert phone.get(f"oneriler/{other or 10**9}").status_code == 404


def test_an_old_suggestion_opens_as_the_latest_one(phone, db, demo_hotel):
    """Uygulamada açık kalan öneri, yeni hesaplamadan sonra eski fiyatı göstermez."""
    old_id = phone.get("oneriler").json()["rows"][3]["id"]
    old = db.get(PriceSuggestion, old_id)
    new = PriceSuggestion(**{c.name: getattr(old, c.name) for c in PriceSuggestion.__table__.columns if c.name not in ("id", "created_at", "suggested_price")},
                          suggested_price=777, created_at=utcnow())
    db.add(new)
    db.commit()
    try:
        assert phone.get(f"oneriler/{old_id}").json() == phone.get(f"oneriler/{new.id}").json()
        assert "777" in phone.get(f"oneriler/{old_id}").text
    finally:
        db.delete(new)
        db.commit()


def test_rival_map_is_a_drawing_not_a_page(phone):
    r = phone.get("rakipler/harita.svg")
    assert r.headers["content-type"] == "image/svg+xml" and r.text.startswith("<svg")
    area = phone.get("rakipler").json()["map"]
    assert {"name", "rank", "x", "y", "far"} <= set(area["points"][0]) and (area["w"], area["h"]) == (400, 340)


def test_reports_are_csv_files(phone):
    names = [f["name"] for r in phone.get("raporlar").json()["reports"] for f in r["files"]]
    assert len(names) == 5
    for n in names:
        r = phone.get(f"raporlar/{n}")
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv") and ";" in r.text
    assert phone.get("raporlar/yok.csv").status_code == 404


def test_legal_texts_are_open_and_the_same_as_on_the_site(client):
    texts = client.get(f"{API}/yasal").json()
    assert [p["slug"] for p in texts["pages"]] == ["gizlilik", "kvkk", "kullanim-kosullari"]
    for page in texts["pages"]:
        html = client.get(f"/yasal/{page['slug']}").text
        assert page["title"] in html and all(part["title"] in html for part in page["parts"])
        assert (texts["draft"] in html) == bool(texts["draft"])


# --------------------------------------------------------------------------- işlemler
def test_settings_are_saved_and_errors_name_the_field(phone, db, demo_hotel):
    before = phone.get("ayarlar").json()["values"]
    r = phone.post("ayarlar", {"values": {**before, "min_price_eur": "500", "max_price_eur": "100"}})
    assert r.status_code == 422 and set(r.json()["errors"]) == {"min_price_eur", "max_price_eur"}
    try:
        assert phone.post("ayarlar", {"values": {**before, "min_price_eur": "41,5"}}).status_code == 200
        after = phone.get("ayarlar").json()["values"]
        assert after == {**before, "min_price_eur": "41,5"}
    finally:
        assert phone.post("ayarlar", {"values": before}).status_code == 200


def test_only_the_changed_field_is_written(phone, db, demo_hotel):
    """Telefondaki eski kopyadan açılan form, bu arada sitede değiştirilen ayarı geri almaz."""
    before = phone.get("ayarlar").json()["values"]
    hs = db.execute(select(HotelSettings).where(HotelSettings.hotel_id == demo_hotel.id)).scalar_one()
    try:
        hs.min_price_eur = 43
        db.commit()
        other = "aggressive" if before["strategy"] != "aggressive" else "balanced"
        assert phone.post("ayarlar", {"values": {"strategy": other}}).status_code == 200
        assert phone.get("ayarlar").json()["values"] == {**before, "min_price_eur": "43", "strategy": other}
        r = phone.post("ayarlar", {"values": {"max_price_eur": "40"}})  # sitede yazılan alt sınırla birlikte denetlenir
        assert r.status_code == 422 and "max_price_eur" in r.json()["errors"]
    finally:
        assert phone.post("ayarlar", {"values": before}).status_code == 200


def test_saving_in_the_app_keeps_the_email_choice(phone, db, demo_hotel):
    from app.models import HotelSettings

    hs = db.execute(select(HotelSettings).where(HotelSettings.hotel_id == demo_hotel.id)).scalar_one()
    old = hs.notify_email
    for choice in (True, False):
        hs.notify_email = choice
        db.commit()
        phone.post("ayarlar", {"values": phone.get("ayarlar").json()["values"]})
        db.refresh(hs)
        assert hs.notify_email is choice
    hs.notify_email = old
    db.commit()


def test_calendars_are_added_and_removed(phone, monkeypatch, db, demo_hotel):
    from app.services import ical

    r = phone.post("takvimler", {"label": "", "url": "", "units": 1})
    assert r.status_code == 422 and r.json()["detail"]
    monkeypatch.setattr(ical, "sync_feed", lambda feed, *_: [setattr(feed, "synced_at", utcnow()), setattr(feed, "busy", {})])
    r = phone.post("takvimler", {"label": "Oda 101", "url": "https://ornek.test/101.ics", "units": 1})
    assert r.status_code == 200, r.text
    feed = next(f for f in phone.get("ayarlar").json()["calendars"] if f["label"].startswith("Oda 101"))
    assert phone.client.delete(f"{API}/takvimler/{feed['id']}").status_code == 200
    assert phone.client.delete(f"{API}/takvimler/{feed['id']}").status_code == 404


def test_average_occupancy_is_asked_and_shown_in_the_suggestion(phone, db, demo_hotel):
    asked = phone.get("bugun").json()["ask_rooms"]
    assert asked and asked["total"] == demo_hotel.room_count
    try:
        assert phone.post("doluluk", {"rooms": "3"}).status_code == 200
        assert phone.get("bugun").json()["ask_rooms"] is None
        for row in phone.get("oneriler").json()["rows"][:10]:
            assert phone.get(f"oneriler/{row['id']}").status_code == 200
    finally:
        db.execute(delete(AppSetting).where(AppSetting.key == f"average_rooms:{demo_hotel.id}"))
        db.commit()


def test_one_link_per_room_type(phone, monkeypatch, db, demo_hotel):
    from app.services import ical

    monkeypatch.setattr(ical, "sync_feed", lambda feed, *_: [setattr(feed, "synced_at", utcnow()), setattr(feed, "busy", {})] and True)
    room = phone.get("ayarlar").json()["room_types"][0]
    url = "https://ornek.test/tip.ics"
    body = {"room_type": int(room["id"]), "url": url, "rooms": "4"}
    try:
        assert phone.post("takvimler/oda-tipi", {**body, "rooms": "x"}).status_code == 422
        assert phone.post("takvimler/oda-tipi", {**body, "room_type": 999999}).status_code == 404
        r = phone.post("takvimler/oda-tipi", body)
        assert r.status_code == 200, r.text
        form = phone.get("ayarlar").json()
        assert any(c["label"].endswith("(oda tipi)") for c in form["calendars"])
    finally:
        for feed in db.execute(select(IcalFeed).where(IcalFeed.url == url)).scalars():
            db.delete(feed)
        db.commit()


def test_unreadable_and_repeated_calendars_are_told(phone, monkeypatch, db, demo_hotel):
    from app.services import ical

    def read(feed, *_):
        feed.busy, feed.error = {}, "Takvim okunamadı."
        return "bozuk" not in feed.url

    monkeypatch.setattr(ical, "sync_feed", read)
    good, bad = "https://ornek.test/iyi.ics", "https://ornek.test/bozuk.ics"
    try:
        r = phone.post("takvimler", {"label": "", "url": f"{good}\n{bad}", "units": 1})
        assert r.status_code == 200 and r.json()["failed"] == [bad], r.text
        assert phone.post("takvimler", {"label": "", "url": good, "units": 1}).status_code == 422
        assert db.execute(select(func.count()).select_from(IcalFeed).where(IcalFeed.url == good)).scalar() == 1
    finally:
        db.execute(delete(IcalFeed).where(IcalFeed.url.in_([good, bad])))
        db.commit()


def test_one_broken_calendar_does_not_stop_the_others(phone, monkeypatch, db, demo_hotel):
    from app.services import ical

    def read(feed, *_):
        if "bozuk" in feed.url:
            raise RuntimeError("beklenmeyen")
        feed.busy, feed.synced_at = {}, utcnow()
        return True

    monkeypatch.setattr(ical, "sync_feed", read)
    good, bad = "https://ornek.test/iyi2.ics", "https://ornek.test/bozuk2.ics"
    try:
        r = phone.post("takvimler", {"label": "", "url": f"{bad}\n{good}", "units": 1})
        assert r.status_code == 200 and r.json()["failed"] == [bad], r.text
        feed = db.execute(select(IcalFeed).where(IcalFeed.url == good)).scalar_one()
        db.add(IcalFeed(hotel_id=feed.hotel_id, label="Bozuk", url=bad, units=1, busy={}))
        db.commit()
        ok, failed = ical.sync_all(db)
        assert ok >= 1 and failed == 1
    finally:
        db.rollback()
        db.execute(delete(IcalFeed).where(IcalFeed.url.in_([good, bad])))
        db.commit()


def test_room_count_saved_while_calendars_are_read_is_kept(phone, monkeypatch, db, demo_hotel):
    from app.services import ical

    before, urls = demo_hotel.room_count, [f"https://ornek.test/oda{i}.ics" for i in range(3)]
    had = sum(f.units for f in db.execute(select(IcalFeed).where(IcalFeed.hotel_id == demo_hotel.id)).scalars())

    def read(feed, *_):
        feed.busy, feed.synced_at = {}, utcnow()
        return True

    def colleague(feeds):  # okuma sürerken iş arkadaşı sitede oda sayısını yükseltir
        with SessionLocal() as other:
            other.get(Hotel, demo_hotel.id).room_count = had + 50
            other.commit()
        return [f for f in feeds if read(f)], {}

    monkeypatch.setattr(panel, "_read", colleague)
    monkeypatch.setattr(ical, "sync_feed", read)
    try:
        demo_hotel.room_count = 1
        db.commit()
        assert phone.post("takvimler", {"label": "", "url": "\n".join(urls), "units": 1}).status_code == 200
        db.expire_all()
        assert db.get(Hotel, demo_hotel.id).room_count == had + 50
    finally:
        db.execute(delete(IcalFeed).where(IcalFeed.url.in_(urls)))
        db.get(Hotel, demo_hotel.id).room_count = before
        db.commit()


def test_the_scan_keeps_the_star_the_hotel_chose(phone, db, demo_hotel):
    from app.services.pipeline import upsert_hotel
    from app.services.providers.base import HotelInfo

    h = db.get(Hotel, demo_hotel.id)
    before, star = phone.get("ayarlar").json()["values"], h.star_rating
    listed = HotelInfo(h.source_id, h.name, h.province, h.district, star_rating=star)
    try:
        h.star_rating = None  # yıldızı hiç bilinmeyen otel "Yıldızı yok" derse o da seçimdir
        db.commit()
        for choice, kept in (("0", None), ("2", 2)):
            assert phone.post("ayarlar", {"values": {"star_rating": choice}}).status_code == 200
            db.expire_all()
            assert upsert_hotel(db, listed).star_rating == kept
    finally:
        db.rollback()
        assert phone.post("ayarlar", {"values": before}).status_code == 200
        db.execute(delete(AppSetting).where(AppSetting.key == f"star:{demo_hotel.id}"))
        db.commit()
    db.expire_all()
    assert upsert_hotel(db, HotelInfo(h.source_id, h.name, h.province, h.district, star_rating=star)).star_rating == star


def test_star_rating_can_be_cleared_and_room_count_is_required(phone, db, demo_hotel):
    before = phone.get("ayarlar").json()["values"]
    try:
        assert phone.post("ayarlar", {"values": {**before, "star_rating": "0"}}).status_code == 200
        db.expire_all()
        assert db.get(Hotel, demo_hotel.id).star_rating is None
        r = phone.post("ayarlar", {"values": {**before, "room_count": ""}})
        assert r.status_code == 422 and set(r.json()["errors"]) == {"room_count"}
    finally:
        assert phone.post("ayarlar", {"values": before}).status_code == 200


def test_rivals_can_be_added_confirmed_and_removed(phone):
    seen = phone.get("rakipler").json()
    first = seen["rivals"][0]
    assert phone.post(f"rakipler/{first['id']}/karar", {"verdict": "confirmed"}).status_code == 200
    assert phone.get("rakipler").json()["rivals"][0]["state"] == "Onaylı"
    assert phone.post(f"rakipler/{first['id']}/karar", {"verdict": "baska"}).status_code == 422
    assert phone.post("rakipler/999999/karar", {"verdict": "confirmed"}).status_code == 404
    assert phone.post("rakipler", {"id": 999999}).status_code == 400
    assert phone.post(f"rakipler/{first['id']}/karar", {"verdict": "rejected"}).status_code == 200
    try:
        assert first["id"] not in [r["id"] for r in phone.get("rakipler").json()["rivals"]]
    finally:
        assert phone.post("rakipler", {"id": first["id"]}).status_code == 200


def test_room_type_level_can_be_changed(phone, db):
    rooms = phone.get("oda-tipleri").json()
    room = rooms["rooms"][0]
    other = next(o["id"] for o in rooms["options"] if o["id"] != room["category"])
    before = {c: getattr(db.get(RoomType, room["id"]), c) for c in ("category", "mapped_by", "reviewed", "confidence")}
    assert phone.post(f"oda-tipleri/{room['id']}", {"category": other}).status_code == 200
    assert phone.post(f"oda-tipleri/{room['id']}", {"category": "yok"}).status_code == 400
    db.expire_all()
    rt = db.get(RoomType, room["id"])
    assert rt.category == other
    for k, v in before.items():
        setattr(rt, k, v)
    db.commit()


def test_notifications_open_app_screens_and_can_be_read(phone, db, demo_hotel):
    db.add(Notification(hotel_id=demo_hotel.id, title="Deneme", body="Metin", level="info", link="/panel/oneriler"))
    db.commit()
    note = phone.get("bildirimler").json()["notes"][0]
    assert (note["title"], note["to"], note["read"]) == ("Deneme", "/panel/oneriler", False) and phone.get("durum").json()["unread"] >= 1
    assert phone.post("bildirimler/okundu").status_code == 200
    assert phone.get("durum").json()["unread"] == 0


def test_billing_notices_carry_no_price_in_the_app(db, demo_hotel):
    """Metinler gerçek faturalama turundan gelir: başlık değişirse bu deneme düşer."""
    from app import app_view
    from app.services import billing

    sub = demo_hotel.active_subscription
    try:
        db.execute(delete(Notification).where(Notification.hotel_id == demo_hotel.id))
        sub.status, sub.renews_at, day = "trial", date(2030, 1, 20), date(2030, 1, 7)
        billing.run(db, day)
        db.execute(update(Notification).where(Notification.hotel_id == demo_hotel.id).values(created_at=utcnow().replace(year=2030, month=1, day=7)))
        billing.run(db, date(2030, 1, 20))
        billing.run(db, date(2030, 2, 19))
        notes = app_view.notifications(db, demo_hotel)
        assert len({n["title"] for n in notes}) >= 3, notes
        assert not [n for n in notes if re.search("€|KDV|ödeme için", n["body"])]
    finally:
        db.rollback()


def test_measuring_and_recalculation(phone):
    assert phone.post("olcum", {"on": False}).status_code == 200 and phone.post("olcum", {"on": True}).status_code == 200
    assert "yeniden hesaplandı" in phone.post("oneriler/yenile").json()["message"]
    assert phone.post("doluluk", {"rooms": "abc"}).status_code == 422
    assert phone.post("kurulum").status_code == 200


# --------------------------------------------------------------------------- sitenin oturumu
def test_changing_the_password_signs_other_browsers_out(client, db):
    user = db.execute(select(User).where(User.email == HOTEL_EMAIL)).scalar_one()
    old = user.password_hash
    login(client, HOTEL_EMAIL, HOTEL_PASSWORD)
    assert client.get("/panel", follow_redirects=False).status_code == 200
    try:
        user.password_hash = hash_password("YeniParola1")
        db.commit()
        assert client.get("/panel", follow_redirects=False).status_code == 303
    finally:
        user.password_hash = old
        db.commit()


def test_admin_who_resets_their_own_password_still_sees_the_new_one(client, db):
    admin = db.execute(select(User).where(User.email == ADMIN_EMAIL)).scalar_one()
    old = admin.password_hash
    login(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    try:
        r = client.post(f"/admin/kullanicilar/{admin.id}/parola", data={"csrf_token": csrf_from(client, "/admin/kullanicilar")})
        assert r.status_code == 200 and r.url.path == "/admin/kullanicilar"
        assert re.search(r"Gc[\w-]{8,}7", r.text)
    finally:
        db.refresh(admin)
        admin.password_hash = old
        db.commit()


def test_an_old_copy_of_the_cookie_does_not_work_after_signing_out(client):
    login(client, HOTEL_EMAIL, HOTEL_PASSWORD)
    token, copy = csrf_from(client, "/panel"), client.cookies["or_session"]
    client.post("/cikis", data={"csrf_token": token})
    old = TestClient(app, cookies={"or_session": copy})
    assert old.post("/cikis", data={"csrf_token": token}, follow_redirects=False).status_code == 303  # iki kez dokunma
    old = TestClient(app, cookies={"or_session": copy})
    assert old.get("/panel", follow_redirects=False).status_code == 303
    login(client, HOTEL_EMAIL, HOTEL_PASSWORD)
    assert client.get("/panel", follow_redirects=False).status_code == 200
