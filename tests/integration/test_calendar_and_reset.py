"""Takvim ekleme/silme ve parola sıfırlama akışı."""
from datetime import date, timedelta

from sqlalchemy import select

from app.models import IcalFeed, PriceSuggestion, RoomType, User
from app.security import make_reset_token
from app.services import ical
from tests.conftest import HOTEL_EMAIL, HOTEL_PASSWORD, Browser, csrf_from, login

ADDED = select(IcalFeed).where(IcalFeed.url.not_like("demo:%"))  # demo otellerinin kurgusal takvimleri dışında
ICS = "BEGIN:VCALENDAR\nBEGIN:VEVENT\nDTSTART:20990101\nEND:VEVENT\nEND:VCALENDAR\n"


def test_calendar_add_list_remove(hotel_browser, db, monkeypatch):
    monkeypatch.setattr(ical, "fetch", lambda url, client=None: ICS)
    r = hotel_browser.post("/panel/ayarlar/takvim", {"label": "Deniz odası", "url": "https://x.test/a.ics", "units": "2"})
    assert r.status_code == 303
    assert "Deniz odası" in hotel_browser.get("/panel/ayarlar").text
    assert hotel_browser.get("/panel/performans").status_code == 200
    feed = db.execute(ADDED).scalar_one()
    db.rollback()
    assert hotel_browser.post(f"/panel/ayarlar/takvim/{feed.id}/sil").status_code == 303
    assert db.execute(ADDED).scalar_one_or_none() is None


def test_bad_calendar_is_not_saved(hotel_browser, db):
    hotel_browser.post("/panel/ayarlar/takvim", {"url": "https://127.0.0.1/a.ics"})
    assert db.execute(ADDED).scalar_one_or_none() is None


def test_many_calendars_are_pasted_at_once(hotel_browser, db, monkeypatch):
    """Her satır bir oda; tekrar eden satır bir kez eklenir, dolu geceler oda oda sayılır."""
    monkeypatch.setattr(ical, "fetch", lambda url, client=None: ICS)
    links = "\n".join(f"https://x.test/{i}.ics" for i in (1, 2, 3, 3))
    hotel_browser.post("/panel/ayarlar/takvim", {"url": links})
    feeds = list(db.execute(ADDED).scalars())
    assert sorted(f.label for f in feeds) == ["Oda 1", "Oda 2", "Oda 3"]
    assert "Öneriler henüz kendi satışınızdan öğrenmiyor" in hotel_browser.get("/panel/ayarlar").text  # üç oda öğrenmeye yetmez, eksik söylenir
    db.rollback()
    for f in feeds:
        hotel_browser.post(f"/panel/ayarlar/takvim/{f.id}/sil")
    # demo kurulumunun iç adresi dışarıdan takvim diye eklenemez
    monkeypatch.undo()
    hotel_browser.post("/panel/ayarlar/takvim", {"url": "demo:oda-1"})
    assert db.execute(select(IcalFeed).where(IcalFeed.url == "demo:oda-1")).scalar_one_or_none() is None


def test_impact_screens_follow_the_calendar(client, hotel_browser, admin_browser, db):
    """Takvimi bağlı otel ölçümün durumunu, bağlı olmayan otel ne yapacağını görür; ölçüm kapatılıp açılabilir."""
    assert "oda takvimlerinizi bağlayın" in hotel_browser.get("/panel/performans").text
    assert login(client, "otel3@otelradar.local", HOTEL_PASSWORD).status_code == 303
    connected = Browser(client)
    page = connected.get("/panel/performans").text
    assert "Ölçüm sürüyor" in page or "oda başına geliriniz tahmini" in page or "tesadüften ayırt edilemiyor" in page
    # kura on altı haftada bir düşer: önümüzdeki 90 günde karşılaştırma gecesi varsa ekranda yazar, yoksa yazmaz
    mine = db.execute(select(User).where(User.email == "otel3@otelradar.local")).scalar_one().hotel_id
    ahead = db.execute(select(PriceSuggestion).join(RoomType).where(RoomType.hotel_id == mine, PriceSuggestion.stay_date >= date.today(),
                                                                    PriceSuggestion.stay_date < date.today() + timedelta(days=90))
                       .order_by(PriceSuggestion.created_at)).scalars()
    held = any(s.rationale["scenario"] == "control" for s in {(s.room_type_id, s.stay_date): s for s in ahead}.values())
    assert ("Karşılaştırma gecesi" in connected.get("/panel/oneriler?gun=90").text) == held
    connected.post("/panel/ayarlar/olcum", {"on": ""})
    assert "Etki ölçülmüyor" in connected.get("/panel/performans").text
    assert "Otel ölçümü kapattı" in admin_browser.get("/admin/etki").text
    connected.post("/panel/ayarlar/olcum", {"on": "1"})
    assert "Etki ölçülmüyor" not in connected.get("/panel/performans").text
    hotel_id = db.execute(select(User).where(User.email == "otel3@otelradar.local")).scalar_one().hotel_id
    db.rollback()
    assert admin_browser.post(f"/admin/etki/{hotel_id}").status_code == 303
    assert admin_browser.get(f"/admin/oteller/{hotel_id}").status_code == 200


def test_password_reset_link(client, db):
    user = db.execute(select(User).where(User.email == HOTEL_EMAIL)).scalar_one()
    original = user.password_hash
    token = make_reset_token(user.id, original)
    assert "Yeni parola" in client.get(f"/sifre-sifirla?t={token}").text
    csrf = csrf_from(client)
    r = client.post("/sifre-sifirla", data={"t": token, "password": "Yeni12345!", "csrf_token": csrf},
                    follow_redirects=False)
    assert r.status_code == 303
    assert "geçersiz" in client.get(f"/sifre-sifirla?t={token}").text  # tek kullanımlık
    assert login(client, HOTEL_EMAIL, "Yeni12345!").status_code == 303
    db.expire_all()
    user = db.get(User, user.id)
    user.password_hash = original
    db.commit()
    assert login(client, HOTEL_EMAIL, HOTEL_PASSWORD).status_code == 303
