"""Ücretsiz fiyat raporu: hesap, günlük sınır, ziyaretçi akışı ve canlı sağlayıcı yolu."""
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import delete, select

from app.config import settings
from app.models import AppSetting, Hotel, RateSnapshot, RoomType, utcnow
from app.security import report_limiter
from app.services import report
from app.services.pipeline import get_setting, set_setting
from app.services.providers import get_providers
from app.services.providers.base import HotelInfo, ProviderError, RateItem
from tests.conftest import Browser

FORM = {"hotel_name": "", "province": "Muğla", "district": "bodrum"}


@pytest.fixture(autouse=True)
def clean(db):
    db.execute(delete(AppSetting).where(AppSetting.key.like("report%")))
    db.commit()
    report_limiter._fails.clear()


@pytest.fixture
def hotel(db) -> Hotel:
    return db.execute(select(Hotel).where(Hotel.district == "Bodrum", Hotel.is_subscriber.is_(False), Hotel.source_id.is_not(None))
                      .order_by(Hotel.id)).scalars().first()


def data(own, *rivals, start=date(2027, 1, 4)):
    return {"start": start.isoformat(), "at": utcnow().isoformat(), "own": own, "hotel": {"name": "Benim Otel", "star": 3},
            "rivals": [{"name": f"R{i}", "km": 1.0, "star": 3, "prices": p} for i, p in enumerate(rivals)]}


# --------------------------------------------------------------------------- hesap
def test_view_counts_and_sentence():
    r = report.view(data([80.0] * 20 + [103.0] * 6 + [130.0] * 4, [100.0] * 30, [90.0] * 30, [120.0] * 30))
    assert r["count"] == {"low": 20, "near": 6, "high": 4} and r["total"] == 30
    assert r["say"] == "20 gece rakiplerinizin altındasınız"
    assert [n["own"] for n in r["peaks"]] == [130.0] * 3  # +%30, −%20'den büyük fark
    assert [h["name"] for h in r["ladder"]] == ["R2", "R0", "R1", "Benim Otel"]
    assert all(0 <= v <= 100 for n in r["nights"] for v in n["y"].values())


@pytest.mark.parametrize("own,lead", [(115.0, "high"), (101.0, "near"), (None, "none")])
def test_view_leads(own, lead):
    r = report.view(data([own] * 30, [100.0] * 30, [90.0] * 30, [120.0] * 30))
    assert r["lead"] == lead
    assert r["missing"] == (30 if own is None else 0)


def test_other_price_class_is_not_called_a_mistake():
    r = report.view(data([200.0] * 28 + [150.0, 260.0], [100.0] * 30, [90.0] * 30, [120.0] * 30))
    assert r["lead"] == "class" and r["say"] == "Fiyatınız çevrenizin belirgin üstünde" and "%100" in r["mean"]
    assert [n["own"] for n in r["peaks"]] == [150.0, 260.0]  # yalnız alışılmış farktan sapan geceler


def test_nights_with_too_few_rivals_are_not_compared():
    r = report.view(data([80.0] * 30, [100.0] * 30, [90.0] * 30, [120.0] * 10 + [None] * 20))
    assert r["total"] == 10 and r["nights"][15]["side"] is None and r["nights"][15]["y"] is None


def test_closed_rivals_and_trimmed_range():
    full, half = [100.0] * 30, [100.0] * 20 + [None] * 10
    r = report.view(data([80.0] * 30, full, half, half, half))
    assert r["closed"] == 10
    r = report.view(data([80.0] * 30, *[[p] * 30 for p in (30.0, 90.0, 95.0, 100.0, 110.0, 500.0)]))
    assert (r["nights"][0]["lo"], r["nights"][0]["hi"], r["nights"][0]["mid"]) == (90.0, 110.0, 97.5)


def test_name_score_finds_short_names():
    assert report.name_score("Mavi", "Mavi Bodrum Boutique Hotel") == 0.9
    assert report.name_score("otel", "Mavi Bodrum Boutique Hotel") < 0.6  # yalnız genel sözcük eşleşme sayılmaz
    assert report.tidy_district("Muğla", " bodrum ") == "Bodrum" and report.tidy_district("Muğla", "Akyaka") == "Akyaka"


# --------------------------------------------------------------------------- ziyaretçi akışı
def ask(b: Browser, name: str, choice="0"):
    r = b.post("/rapor", {**FORM, "hotel_name": name})
    assert r.status_code == 303 and r.headers["location"] == "/rapor/sec", r.text
    page = b.get("/rapor/sec").text
    return page, b.post("/rapor/hazirla", {"choice": choice})


def test_visitor_gets_report_without_account(client, hotel):
    b = Browser(client)
    assert "E-posta ve telefon istemeyiz" in client.get("/rapor").text
    page, r = ask(b, hotel.name)
    assert hotel.name in page
    url = r.headers["location"]
    r = client.get(url)
    assert r.status_code == 200 and r.headers["X-Robots-Tag"] == "noindex"
    assert "Gece gece fiyatınız" in r.text and "Örnek veri" in r.text and "tanıtım verisiyle" in r.text
    assert "/kayit?otel=" in r.text and "kalan oda" not in r.text
    assert client.get(url + "/harita.svg").status_code == 200
    form = client.get("/kayit", params={"otel": hotel.name, "il": "Muğla", "ilce": "Bodrum"}).text
    assert 'value="Bodrum"' in form and "<option selected>Muğla</option>" in form


def test_same_hotel_reuses_report_and_limit_stops_new_ones(client, db, hotel, monkeypatch):
    b = Browser(client)
    first = ask(b, hotel.name)[1].headers["location"]
    monkeypatch.setattr(settings, "report_daily_limit", 1)
    assert ask(b, hotel.name)[1].headers["location"] == first  # yeni rapor çıkmaz, hazır olan açılır
    assert "daha önce istenmişti" in client.get(first).text
    other = db.execute(select(Hotel).where(Hotel.district == "Bodrum", Hotel.id != hotel.id, Hotel.source_id.is_not(None))).scalars().first()
    r = ask(b, other.name)[1]
    assert r.status_code == 429 and "raporları doldu" in r.text


def test_admin_is_not_limited_and_sees_requests(admin_browser, hotel, monkeypatch):
    monkeypatch.setattr(settings, "report_daily_limit", 0)
    assert ask(admin_browser, hotel.name)[1].headers["location"].startswith("/rapor/")
    page = admin_browser.get("/admin/oteller").text
    assert "Ücretsiz rapor isteyen oteller" in page and hotel.name in page


def test_form_errors_and_visitor_limit(client):
    b = Browser(client)
    r = b.post("/rapor", {"hotel_name": "ab", "province": "Atlantis", "district": ""})
    assert r.status_code == 422
    for msg in ("en az 3", "Listeden bir il", "İlçe ya da bölge"):
        assert msg in r.text
    assert client.post("/rapor", data={**FORM, "hotel_name": "Mavi"}).status_code == 400  # CSRF
    for _ in range(10):
        assert b.post("/rapor", {**FORM, "hotel_name": "Zzyzx Qwerty"}).status_code == 303
    assert "Otelinizi bulamadık" in client.get("/rapor/sec").text
    assert b.post("/rapor", {**FORM, "hotel_name": "Zzyzx Qwerty"}).status_code == 429


def test_pages_without_report(client):
    assert client.get("/rapor/olmayan").status_code == 404
    assert client.get("/rapor/olmayan/harita.svg").status_code == 404
    assert client.get("/rapor/sec", follow_redirects=False).headers["location"] == "/rapor"
    assert Browser(client).post("/rapor/hazirla", {"choice": "0"}).headers["location"] == "/rapor"


def test_waiting_stuck_and_failed(client, db, hotel, monkeypatch):
    cand = report._candidate(HotelInfo(hotel.source_id, hotel.name, hotel.province, hotel.district))
    token, state = report.open_report(db, cand)
    assert state == "new" and 'http-equiv="refresh"' in client.get(f"/rapor/{token}").text
    set_setting(db, f"report:{token}", {**get_setting(db, f"report:{token}"), "at": (utcnow() - timedelta(minutes=11)).isoformat()})
    db.commit()
    assert "Rapor hazırlanamadı" in client.get(f"/rapor/{token}").text
    again, state = report.open_report(db, cand)
    assert state == "new" and again != token

    def boom(*a, **k):
        raise ProviderError("kota")
    monkeypatch.setattr(report, "_prepare", boom)
    report.prepare(again)
    assert "Rapor hazırlanamadı" in client.get(f"/rapor/{again}").text
    db.expire_all()
    assert report.open_report(db, cand)[1] == "new"  # hazırlanamayan rapor haktan düşmez


def age(db, token, days):
    data = get_setting(db, f"report:{token}")
    set_setting(db, f"report:{token}", {**data, "at": (utcnow() - timedelta(days=days)).isoformat()})
    db.commit()


def test_hotel_gets_only_one_report(client, admin_browser, db, hotel):
    b = Browser(client)
    url = ask(b, hotel.name)[1].headers["location"]
    age(db, url.rsplit("/", 1)[1], 20)
    assert ask(b, hotel.name)[1].headers["location"] == url  # 20 gün sonra da aynı rapor
    age(db, url.rsplit("/", 1)[1], 31)
    assert "süresi doldu" in client.get(url).text
    r = ask(b, hotel.name)[1]
    assert r.status_code == 403 and "hakkı kullanıldı" in r.text and "/kayit?otel=" in r.text
    fresh = ask(admin_browser, hotel.name)[1].headers["location"]  # yönetici yenileyebilir
    assert fresh != url and admin_browser.get(fresh).status_code == 200


def test_empty_report_does_not_use_the_right(db, hotel, monkeypatch):
    cand = report._candidate(HotelInfo(hotel.source_id, hotel.name, hotel.province, hotel.district))
    token, _ = report.open_report(db, cand)
    monkeypatch.setattr(report, "_prepare", lambda *a: {"status": "empty"})
    report.prepare(token)
    db.expire_all()
    assert report.open_report(db, cand) == (token, "old")
    age(db, token, 4)
    assert report.open_report(db, cand)[1] == "new"


def test_old_reports_are_deleted_but_the_right_stays_used(db, hotel):
    cand = report._candidate(HotelInfo(hotel.source_id, hotel.name, hotel.province, hotel.district))
    old, _ = report.open_report(db, cand)
    report.prepare(old)
    db.expire_all()
    for row in db.execute(select(AppSetting).where(AppSetting.key.like("report%"))).scalars():
        row.updated_at = utcnow() - timedelta(days=31)
    db.commit()
    report.open_report(db, {**cand, "source_id": "baska"})
    assert get_setting(db, f"report:{old}") is None and report.open_report(db, cand) == (None, "used")


# --------------------------------------------------------------------------- canlı sağlayıcı yolu
class FakeGoogle:
    name = "google_hotels"

    def __init__(self):
        self.calls = []

    def _hotels(self):
        return [HotelInfo(f"google-R{i}", f"Rize Otel {i}", "Rize", "Ayder", 40.95 + i / 500, 41.10, 3, hint_price=60.0 + i,
                          hint_date=date.today() + timedelta(days=14)) for i in range(12)]

    def search_hotels(self, name, province, district):
        self.calls.append("search")
        far = HotelInfo("google-uzak", "Rize Otel Kaş", province, district, 36.2, 29.6, 3)
        return [far, *self._hotels()[:2]]

    def list_city(self, province, city):
        self.calls.append("list")
        return self._hotels()

    def prefetch(self, ids, observed):
        self.calls += ids

    def get_rates(self, sid, stay, observed):
        return [RateItem("Standart oda", None if stay.day == 1 else 50.0 + int(sid.split("R")[1]), "EUR", None)]


def test_live_path_searches_once_and_fetches_at_most_nine_calendars(db, monkeypatch):
    fake, real = FakeGoogle(), get_providers()
    real.rates = fake
    real.offers = SimpleNamespace(requests_left=lambda: 109, hotel_offers=lambda sid, name, night: {
        "board": "breakfast" if sid == "google-R0" else "room", "bb": None, "rooms": []})
    monkeypatch.setattr(report, "get_providers", lambda tracker=None: real)
    found = report.find_hotels(db, "Rize Otel", "Rize", "Ayder")
    assert [f["source_id"] for f in found] == ["google-R0", "google-R1"]  # 200 km'den uzaktaki sonuç elenir
    token, _ = report.open_report(db, found[0])
    report.prepare(token)
    db.expire_all()
    out = get_setting(db, f"report:{token}")
    assert out["status"] == "ready" and len(out["rivals"]) == 8 and out["own"].count(50.0) >= 28
    assert fake.calls[:3] == ["search", "google-R0", "list"] and len(fake.calls) == 11
    assert out["board"] == "breakfast" and all(r["converted"] for r in out["rivals"])  # 9 sorgu: otel ve sekiz rakibi
    first = out["rivals"][0]
    assert max(p for p in first["prices"] if p) == pytest.approx((50 + int(first["name"].split()[-1])) * 1.25, abs=0.01)
    # ziyaretçinin yazdığı ilçe var olan kaydı değiştirmez; yakın zamanda taranan otel yeniden çekilmez
    h = db.execute(select(Hotel).where(Hotel.source_id == "google-R3")).scalar_one()
    h.district = "Çamlıhemşin"
    db.commit()
    token, _ = report.open_report(db, {**found[1], "district": "uydurma"})
    report.prepare(token)
    db.refresh(h)
    assert h.district == "Çamlıhemşin" and len(fake.calls) <= 13
    ids = select(Hotel.id).where(Hotel.province == "Rize")
    db.execute(delete(AppSetting).where(AppSetting.key.in_([f"offer:{i}" for i in db.execute(ids).scalars()])))
    db.execute(delete(RateSnapshot).where(RateSnapshot.room_type_id.in_(select(RoomType.id).where(RoomType.hotel_id.in_(ids)))))
    db.execute(delete(RoomType).where(RoomType.hotel_id.in_(ids)))
    db.execute(delete(Hotel).where(Hotel.province == "Rize"))
    db.commit()


def test_search_quota(db, monkeypatch):
    monkeypatch.setattr(settings, "report_daily_limit", 0)
    fake, real = FakeGoogle(), get_providers()
    real.rates = fake
    monkeypatch.setattr(report, "get_providers", lambda tracker=None: real)
    assert report.find_hotels(db, "Rize Otel", "Rize", "Ayder") == [] and fake.calls == []
    assert len(report.find_hotels(db, "Rize Otel", "Rize", "Ayder", unlimited=True)) == 2
    set_setting(db, "report_quota", {"day": "2020-01-01", "search": 99})
    db.commit()
    assert report.take(db, "search", 1) and not report.take(db, "search", 1)  # sayaç her gün sıfırlanır
