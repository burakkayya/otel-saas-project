"""Otel (müşteri) paneli: tüm ekranlar ve tüm işlemler."""
import re
from datetime import date

import pytest
from sqlalchemy import select

from app.models import CompetitorSet, Hotel, IcalFeed, Notification, PriceSuggestion, RoiEstimate, RoomType, User
from app.services import own_sales

PAGES = [
    "/panel", "/panel/hos-geldiniz", "/panel/oneriler", "/panel/oneriler?gorunum=takvim", "/panel/oneriler?sadece=onemli&gun=60",
    "/panel/oneriler?kategori=deluxe&gun=14", "/panel/rakipler", "/panel/pazar", "/panel/pazar?veri=oda&gun=30",
    "/panel/talep", "/panel/oda-tipleri", "/panel/performans", "/panel/backtest", "/panel/backtest?gun=30&oncul=3",
    "/panel/raporlar", "/panel/bildirimler", "/panel/ayarlar", "/panel/abonelik", "/panel/hesap",
]


@pytest.mark.parametrize("url", PAGES)
def test_hotel_pages_render(hotel_browser, url):
    r = hotel_browser.get(url)
    assert r.status_code == 200, r.text[:500]
    assert "Demo veri modu" in r.text
    assert "Beklenmeyen bir hata" not in r.text


def test_dashboard_has_recommendation_and_charts(hotel_browser):
    html = hotel_browser.get("/panel").text
    assert "Önerilen" in html and "Gerekçeyi incele" in html
    assert html.count('data-chart="') >= 2
    assert 'id="dash-price"' in html


def test_suggestion_detail_and_actions(hotel_browser, db, demo_hotel):
    html = hotel_browser.get("/panel/oneriler").text
    sid = int(re.search(r"/panel/oneriler/(\d+)\"", html).group(1))
    detail = hotel_browser.get(f"/panel/oneriler/{sid}")
    assert detail.status_code == 200 and "Fiyat nasıl oluştu" in detail.text and "Önerilen fiyat" in detail.text
    assert "Tahmini doluluğunuz" in detail.text
    # Elle işaretleme kaldırıldı; uygulama otomatik tespit edilir
    assert "Uyguladım" not in detail.text and "/aksiyon" not in detail.text
    assert hotel_browser.post(f"/panel/oneriler/{sid}/aksiyon", {"action": "applied"}).status_code in (404, 405)


def test_cannot_access_other_hotels_suggestion(hotel_browser, db, demo_hotel):
    other = db.execute(select(PriceSuggestion).join(RoomType).where(RoomType.hotel_id != demo_hotel.id)).scalars().first()
    assert hotel_browser.get(f"/panel/oneriler/{other.id}").status_code == 404


def test_regenerate_suggestions(hotel_browser):
    r = hotel_browser.post("/panel/oneriler/yenile")
    assert r.status_code == 303
    assert "yeniden hesaplandı" in hotel_browser.get("/panel/oneriler").text


def test_competitor_management(hotel_browser, db, demo_hotel):
    comps = [c.competitor_hotel_id for c in db.execute(select(CompetitorSet).where(CompetitorSet.hotel_id == demo_hotel.id)).scalars()]
    victim = comps[-1]
    assert hotel_browser.post(f"/panel/rakipler/{victim}/geri-bildirim", {"verdict": "rejected"}).status_code == 303
    db.expire_all()
    assert db.get(CompetitorSet, (demo_hotel.id, victim)) is None
    cand = db.execute(select(Hotel).where(Hotel.province == demo_hotel.province, Hotel.id != demo_hotel.id,
                                          Hotel.id.not_in(comps))).scalars().first()
    r = hotel_browser.post("/panel/rakipler/ekle", {"competitor_id": cand.id})
    assert r.status_code == 303
    db.expire_all()
    row = db.get(CompetitorSet, (demo_hotel.id, cand.id))
    assert row and row.is_manual and row.feedback == "confirmed"
    assert hotel_browser.post(f"/panel/rakipler/{cand.id}/cikar").status_code == 303
    assert hotel_browser.post("/panel/rakipler/yeniden-hesapla").status_code == 303
    assert hotel_browser.post(f"/panel/rakipler/{comps[0]}/geri-bildirim", {"verdict": "confirmed"}).status_code == 303
    assert hotel_browser.post(f"/panel/rakipler/{comps[0]}/geri-bildirim", {"verdict": "x"}).status_code == 400
    # başka ilden rakip eklenemez
    far = db.execute(select(Hotel).where(Hotel.province != demo_hotel.province)).scalars().first()
    assert hotel_browser.post("/panel/rakipler/ekle", {"competitor_id": far.id}).status_code == 400


def test_room_type_remap(hotel_browser, db, demo_hotel):
    rt = demo_hotel.room_types[0]
    old = rt.category
    r = hotel_browser.post(f"/panel/oda-tipleri/{rt.id}", {"category": "suite"})
    assert r.status_code == 303
    db.expire_all()
    rt2 = db.get(RoomType, rt.id)
    assert rt2.category == "suite" and rt2.mapped_by == "manual"
    hotel_browser.post(f"/panel/oda-tipleri/{rt.id}", {"category": old})
    assert hotel_browser.post(f"/panel/oda-tipleri/{rt.id}", {"category": "villa"}).status_code == 400


def test_settings_validation_and_save(hotel_browser, db, demo_hotel):
    bad = hotel_browser.post("/panel/ayarlar", {"strategy": "balanced", "tolerance_pct": "40", "min_price_eur": "200",
                                                "max_price_eur": "100", "floor_below_p25_pct": "10", "ceiling_margin_pct": "5"})
    assert bad.status_code == 422 and "Uyum toleransı" in bad.text and "Minimum fiyat" in bad.text
    ok = hotel_browser.post("/panel/ayarlar", {"strategy": "aggressive", "tolerance_pct": "6", "min_price_eur": "",
                                               "max_price_eur": "", "floor_below_p25_pct": "12", "ceiling_margin_pct": "8",
                                               "room_count": "14", "star_rating": "3", "notify_email": "1"})
    assert ok.status_code == 303
    db.expire_all()
    hs = db.get(Hotel, demo_hotel.id).settings
    assert hs.strategy == "aggressive" and float(hs.tolerance_pct) == 6
    hotel_browser.post("/panel/ayarlar", {"strategy": "balanced", "tolerance_pct": "5", "floor_below_p25_pct": "10",
                                          "ceiling_margin_pct": "5"})


def test_room_cost_is_saved_checked_and_cleared(hotel_browser, db, demo_hotel):
    base = {"strategy": "balanced", "tolerance_pct": "5", "floor_below_p25_pct": "10", "ceiling_margin_pct": "5"}
    for bad in ("0", "-3", "yirmi", "250"):
        r = hotel_browser.post("/panel/ayarlar", {**base, "max_price_eur": "200", "room_cost_eur": bad})
        assert r.status_code == 422 and 'id="room_cost_eur-err"' in r.text
    assert own_sales.room_cost(db, demo_hotel.id) is None
    assert hotel_browser.post("/panel/ayarlar", {**base, "room_cost_eur": "24,5"}).status_code == 303
    db.expire_all()
    assert own_sales.room_cost(db, demo_hotel.id) == 24.5
    assert 'name="room_cost_eur" value="24.5"' in hotel_browser.get("/panel/ayarlar").text
    hotel_browser.post("/panel/ayarlar", base)
    db.expire_all()
    assert own_sales.room_cost(db, demo_hotel.id) is None


def test_csv_reports(hotel_browser):
    for url, header in [("/panel/raporlar/oneriler.csv", "tarih;oda_tipi"), ("/panel/raporlar/pazar.csv", "otel;"),
                        ("/panel/raporlar/uyum.csv", "gozlem_zamani")]:
        r = hotel_browser.get(url)
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
        assert header in r.text.lstrip("﻿").splitlines()[0]
    assert len(hotel_browser.get("/panel/raporlar/oneriler.csv?gun=7").text.splitlines()) > 7


def test_notifications_mark_read(hotel_browser, db, demo_hotel):
    db.add(Notification(hotel_id=demo_hotel.id, title="Test", body="Gövde"))
    db.commit()
    assert hotel_browser.post("/panel/bildirimler/okundu").status_code == 303
    db.expire_all()
    assert not db.execute(select(Notification).where(Notification.hotel_id == demo_hotel.id,
                                                     Notification.is_read.is_(False))).first()


def test_account_password_change(hotel_browser, db):
    bad = hotel_browser.post("/panel/hesap", {"full_name": "Ad", "current_password": "yanlis", "new_password": "kisa"})
    assert bad.status_code == 422 and "Mevcut parola hatalı" in bad.text
    ok = hotel_browser.post("/panel/hesap", {"full_name": "Demo Yetkili", "current_password": "Demo1234!",
                                             "new_password": "Demo1234!"})
    assert ok.status_code == 303
    db.expire_all()
    assert db.execute(select(User).where(User.email == "otel@otelradar.local")).scalar_one().full_name == "Demo Yetkili"


def test_cancel_requires_confirmation(hotel_browser, db, demo_hotel):
    r = hotel_browser.post("/panel/abonelik/iptal", {"confirm": "hayır"})
    assert r.status_code == 303
    db.expire_all()
    assert db.get(Hotel, demo_hotel.id).active_subscription is not None


def test_cancel_subscription_end_to_end(client, db):
    """Ayrı bir abone (otel2) ile tam iptal akışı."""
    from tests.conftest import Browser, login

    u = db.execute(select(User).where(User.email == "otel2@otelradar.local")).scalar_one()
    assert login(client, "otel2@otelradar.local", "Demo1234!").status_code == 303
    b = Browser(client)
    assert b.post("/panel/abonelik/iptal", {"confirm": "IPTAL"}).status_code == 303
    db.expire_all()
    h = db.get(Hotel, u.hotel_id)
    assert not h.is_subscriber and h.active_subscription is None
    # geri al (diğer testler için)
    from app.models import Subscription

    sub = db.execute(select(Subscription).where(Subscription.hotel_id == h.id)).scalars().first()
    sub.status, sub.canceled_at, h.is_subscriber = "active", None, True
    db.commit()


def test_json_api(hotel_browser):
    rows = hotel_browser.get("/api/v1/suggestions?days=7").json()
    assert rows and {"stay_date", "suggested_price_eur", "rationale"} <= set(rows[0])
    assert date.fromisoformat(rows[0]["stay_date"]) >= date.today()
    m = hotel_browser.get("/api/v1/market?days=7").json()
    assert len(m["dates"]) == 7 and m["hotels"][0]["is_self"]
    d = hotel_browser.get("/api/v1/demand?days=10").json()
    assert len(d) == 10 and 0 <= d[0]["score"] <= 100


def test_no_definitive_revenue_claims_anywhere(hotel_browser):
    """Doküman 6.1(c): kesin gelir ifadeleri kullanılmaz; etki her yerde 'tahmini'."""
    from pathlib import Path

    forbidden = ("ek kâr", "kurtarılan gelir", "kazandırdık", "garanti ediyoruz")
    for f in Path("app/templates").rglob("*.html"):
        text = f.read_text(encoding="utf-8").lower()
        for phrase in forbidden:
            assert phrase not in text, f"{f}: '{phrase}'"
    perf = hotel_browser.get("/panel/performans").text
    assert "tahmini" in perf.lower()


def test_own_occupancy_is_read_from_connected_calendars(client, db):
    """Takvimi bağlı otelde ekran, motorun kullandığı doluluğu gösterir; satış kanalından ayrı bir tahmin yazmaz."""
    hotel_id = db.execute(select(IcalFeed.hotel_id).where(IcalFeed.url.like("demo:%"))).scalars().first()
    from tests.conftest import login

    user = db.execute(select(User).where(User.hotel_id == hotel_id)).scalars().first()
    s = db.execute(select(PriceSuggestion).join(RoomType).where(RoomType.hotel_id == hotel_id, PriceSuggestion.stay_date >= date.today())
                   .order_by(PriceSuggestion.created_at.desc(), PriceSuggestion.stay_date)).scalars().first()
    login(client, user.email, "Demo1234!")
    page = client.get(f"/panel/oneriler/{s.id}").text
    assert "oda takvimlerinizden" in page and "Tahmini doluluğunuz" not in page
    assert f"%{round(s.rationale['own_occ'] * 100)}" in page
    assert "Sizinki oda takvimlerinizden okunur" in client.get("/panel").text


def test_impact_screens_show_the_occupancy_difference(client, admin_browser, db):
    """Ölçüm sonuçlanınca otel ve yönetici, gelir farkının yanında doluluk farkını da görür."""
    from app.services import own_sales
    from tests.conftest import login

    hotel_id = db.execute(select(IcalFeed.hotel_id).where(IcalFeed.url.like("demo:%"))).scalars().first()
    found = {"status": "ok", "effect_pct": 8.2, "low_pct": 3.1, "high_pct": 13.5, "significant": True, "n_control": 21, "n_suggested": 90, "need": 7,
             "occ": {"points": 6.4, "low": 1.2, "high": 11.6, "significant": True, "suggested_pct": 61.0, "control_pct": 54.6}}
    row = RoiEstimate(hotel_id=hotel_id, period_start=date(2027, 1, 1), period_end=date(2027, 4, 1), method=own_sales.METHOD,
                      control_group_size=21, details=found, confidence="medium")
    db.add(row)
    db.commit()
    try:
        assert "+6,4 puan" in admin_browser.get("/admin/etki").text
        login(client, db.execute(select(User).where(User.hotel_id == hotel_id)).scalars().first().email, "Demo1234!")
        page = client.get("/panel/performans").text.replace("\u2060", "")
        assert "%8 daha yüksek" in page and "<dt>Doluluk</dt><dd>%61</dd>" in page and "karşılaştırma gecelerinde %55" in page
    finally:
        db.delete(row)
        db.commit()


def test_hotel_type_is_detected_corrected_and_moves_the_rivals(hotel_browser, demo_hotel, db):
    """Otel tipi ayarlarda görünür; düzeltilince rakip listesi yenilenir, "otomatik" seçilince tespite döner."""
    from app.models import CompetitorSet
    from app.services import hotel_type

    was = demo_hotel.hotel_type
    base = {"strategy": "balanced", "tolerance_pct": "5", "floor_below_p25_pct": "10", "ceiling_margin_pct": "5"}
    page = hotel_browser.get("/panel/ayarlar").text
    assert "Otel tipi" in page and "Otomatik (" in page
    assert "otel tipi" in hotel_browser.get("/panel/rakipler").text
    try:
        other = "thermal" if was != "thermal" else "resort"
        hotel_browser.post("/panel/ayarlar", {**base, "hotel_type": other})
        db.expire_all()
        assert demo_hotel.hotel_type == other
        auto = [c for c in db.query(CompetitorSet).filter_by(hotel_id=demo_hotel.id) if not c.is_manual]
        assert auto and all(c.components["type"] == hotel_type.similarity(demo_hotel, c.competitor) for c in auto)
        hotel_browser.post("/panel/ayarlar", base)  # tip gönderilmezse kayıt değişmez
        db.expire_all()
        assert demo_hotel.hotel_type == other
        hotel_browser.post("/panel/ayarlar", {**base, "hotel_type": "auto"})
        db.expire_all()
        assert demo_hotel.hotel_type is None
    finally:
        hotel_browser.post("/panel/ayarlar", {**base, "hotel_type": was or "auto"})
