"""Fiyat kapsamı veritabanında: haftalık okuma, kota, rakip fiyatının çevrilmesi ve ekranlar."""
from datetime import date, datetime, time, timedelta, timezone

import pytest
from sqlalchemy import select

from app.models import AppSetting, CompetitorSet, Hotel, RateSnapshot, RoomType
from app.services import offers
from app.services.pricing import generate_for_hotel
from app.services.providers.base import ProviderError

TODAY = date.today()


class Source:
    def __init__(self, left=1000, answer=None):
        self.left, self.answer, self.asked = left, answer or {"board": "breakfast", "bb": None, "rooms": []}, []

    def requests_left(self):
        return self.left - len(self.asked)

    def hotel_offers(self, source_id, name, night):
        self.asked.append(source_id)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.fixture
def rivals(db, demo_hotel):
    rows = db.execute(select(CompetitorSet).where(CompetitorSet.hotel_id == demo_hotel.id).order_by(CompetitorSet.rank)).scalars()
    ids = [demo_hotel.id, *(c.competitor_hotel_id for c in rows)]
    keys = [f"{p}:{i}" for i in ids for p in ("offer", "board")]
    saved = {s.key: s.value for s in db.execute(select(AppSetting).where(AppSetting.key.in_(keys))).scalars()}
    yield [db.get(Hotel, i) for i in ids[1:]]
    db.rollback()
    for s in db.execute(select(AppSetting).where(AppSetting.key.in_(keys))).scalars():
        db.delete(s)
    db.flush()
    db.add_all(AppSetting(key=k, value=v) for k, v in saved.items())
    db.commit()


def put(db, hotel, board, at=TODAY, **kw):
    offers._put(db, f"offer:{hotel.id}", {"at": at.isoformat(), "seen": at.isoformat(), "board": board, "bb": None, "rooms": [], **kw})
    db.flush()


def test_rival_price_is_converted_to_the_hotels_own_terms(db, demo_hotel, rivals):
    put(db, demo_hotel, "breakfast")
    for r, b in zip(rivals, ("room", "breakfast", None, "all")):
        put(db, r, b)
    put(db, rivals[4], "room", bb=0.4)
    m = offers.match(db, demo_hotel, rivals[:5])
    assert set(m.factor) == {rivals[0].id, rivals[4].id}
    assert m.factor[rivals[0].id] == pytest.approx(1 + m.share, abs=1e-3) and m.factor[rivals[4].id] == 1.4  # kendi ölçümü varsa o
    assert m.note([r.id for r in rivals[:5]]) == {"own": "breakfast", "same": 1, "converted": 2, "unknown": 1, "different": 1}
    offers.choose(db, demo_hotel.id, "room")  # otelcinin seçimi tespitten önce gelir
    assert offers.match(db, demo_hotel, rivals[:5]).factor == {rivals[1].id: pytest.approx(1 / (1 + m.share), abs=1e-3)}
    offers.choose(db, demo_hotel.id, "auto")
    assert offers.boards(db, [demo_hotel])[demo_hotel.id] == "breakfast"


def test_suggestion_uses_converted_prices_and_says_so(db, demo_hotel, rivals):
    night = TODAY + timedelta(days=12)

    def median():
        s = next(s for s in generate_for_hotel(db, demo_hotel, night, night, persist=False, category="standard") if s.rationale.get("comp_median"))
        return s.rationale["comp_median"], s.rationale["board"], float(s.suggested_price)

    for h in (demo_hotel, *rivals):
        put(db, h, "breakfast")
    plain, note, before = median()
    assert note["converted"] == 0 and note["same"] > 0
    for r in rivals:
        put(db, r, "room")
    lifted, note, after = median()
    share = offers.match(db, demo_hotel, rivals).share
    resorts = [r for r in rivals if r.id not in offers.boards(db, rivals)]  # tatil otelinde "yalnız oda" okuması kesin sayılmaz, çevrilmez
    assert plain * 1.1 < lifted <= plain * (1 + share) * 1.01 and note["same"] == 0 and note["converted"] >= len(rivals) - len(resorts) - 1 > 0
    assert after == pytest.approx(before, rel=0.03)  # hepsinde sabit olan fark öneriyi oynatmaz: motor alışılmış farkı izler


def test_weekly_reading_respects_quota_and_keeps_old_answers(db, demo_hotel, rivals):
    for h in rivals:
        put(db, h, "room", at=TODAY)
    src = Source()
    assert offers.refresh(db, src, rivals) == 0 and not src.asked  # bir hafta dolmadan sorulmaz
    old = TODAY - timedelta(days=8)
    for h in rivals:
        put(db, h, "room", at=old)
    src = Source(answer={"board": None, "bb": None, "rooms": []})
    offers.refresh(db, src, rivals, today=TODAY)
    assert 1 <= len(src.asked) <= len(rivals)
    asked = [h for h in rivals if h.source_id in src.asked]
    assert all(offers.profiles(db, [h.id])[h.id]["board"] == "room" for h in asked)  # bu hafta bilgi çıkmadı: önceki durur
    for h in rivals:
        put(db, h, "room", at=old)
    assert offers.refresh(db, Source(left=0), rivals) == 0
    broken = Source(answer=ProviderError("yok"))
    assert offers.refresh(db, broken, rivals) == 0 and len(broken.asked) <= 3  # kaynak yanıt vermiyorsa kota harcanmaz


def test_screens_show_terms_and_room_prices(hotel_browser, db, demo_hotel, rivals):
    put(db, demo_hotel, "breakfast")
    for r in rivals:
        put(db, r, "room", rooms=[["Standard Room", 2, 1.0], ["Suite", 2, 2.0]])
    db.commit()
    page = hotel_browser.get("/panel/rakipler").text
    assert "yalnız oda" in page and "aynı koşula çevrildi" in page and "Oda tipine göre fiyatlar" in page and "kahvaltı dahil karşılığı" in page
    assert "Temel oda" in page and "En üst oda" in page
    assert "kahvaltı farkı eklendi" in hotel_browser.get("/panel/pazar").text
    assert "Otomatik (kahvaltı dahil)" in hotel_browser.get("/panel/ayarlar").text
    base = {"strategy": "balanced", "tolerance_pct": "5", "floor_below_p25_pct": "10", "ceiling_margin_pct": "5"}
    hotel_browser.post("/panel/ayarlar", {**base, "board": "room"})
    assert offers.chosen(db, demo_hotel.id) == "room"
    assert "aynı koşula çevrildi" not in hotel_browser.get("/panel/rakipler").text
    hotel_browser.post("/panel/ayarlar", {**base, "board": "auto"})
    db.expire_all()
    assert offers.chosen(db, demo_hotel.id) is None


@pytest.fixture
def google_hotels(db):
    """Canlıdaki gibi oteller: her birinde yalnız Google'ın en düşük fiyatı izlenir, odalar haftalık okumadan bilinir."""
    observed = datetime.combine(TODAY, time(6), tzinfo=timezone.utc)
    made = []
    for i, price in enumerate((100, 90, 110, 95)):
        h = Hotel(source_id=f"google-oda{i}", name=f"Oda Oteli {i}", province="İzmir", district="Foça", lat=38.66, lng=26.75 + i / 1000)
        db.add(h)
        db.flush()
        rt = RoomType(hotel_id=h.id, raw_name="Standart oda (Google en düşük fiyat)", category="standard", mapped_by="rule", confidence=0.93, reviewed=False)
        db.add(rt)
        db.flush()
        db.add_all(RateSnapshot(room_type_id=rt.id, stay_date=TODAY + timedelta(days=k), observed_at=observed, price_original=price, currency="EUR", price_eur=price,
                                available_rooms=None, source="test") for k in range(31))
        made.append(h)
    db.add_all(CompetitorSet(hotel_id=made[0].id, competitor_hotel_id=h.id, rank=i, similarity_score=0.8, distance_km=0.1, is_manual=False) for i, h in enumerate(made[1:], 1))
    db.flush()
    yield made
    db.rollback()


def test_rooms_are_matched_by_level_not_by_name(db, google_hotels):
    me, a, b, c = google_hotels
    put(db, me, "breakfast", rooms=[["Deluxe Room", 2, 1.0], ["Grand Room", 2, 1.55], ["Family Room", 4, 1.8]])
    put(db, a, "breakfast", rooms=[["Standard Room", 2, 1.0], ["Deluxe Room", 2, 1.3], ["Suite", 2, 1.52]])
    put(db, b, "breakfast", rooms=[["Economy Room", 2, 1.0], ["Superior Room", 2, 1.1], ["Triple Room", 3, 1.6]])
    t = offers.room_table(db, me, [a, b, c], TODAY, TODAY + timedelta(days=13))
    assert t["cats"] == ["Temel oda", "Üst oda", "En üst oda", "3-4 kişilik"]
    assert [v and (v["name"], round(v["price"])) for v in t["own"]] == [("Deluxe Room", 100), None, ("Grand Room", 155), ("Family Room", 180)]
    first, second, third = (r["cells"] for r in t["rows"])
    assert first[2]["name"] == "Suite" and first[1]["name"] == "Deluxe Room"  # rakibin süiti, bizim "Grand Room"un karşılığı
    assert second[1] is None and second[3]["name"] == "Triple Room"  # %10 pahalı "Superior" ayrı bir basamak değildir
    assert third[0]["price"] == 95 and third[1:] == [None] * 3  # odaları bilinmeyen rakip yalnız en ucuz odasıyla durur


def test_every_room_gets_a_suggestion_from_the_hotels_own_gap(db, google_hotels):
    me = google_hotels[0]
    put(db, me, "breakfast", rooms=[["Deluxe Room", 2, 1.0], ["Sea View Room", 2, 1.28], ["Grand Suite", 2, 1.7]])
    offers.sync_rooms(db, me, TODAY)
    offers.sync_rooms(db, me, TODAY)  # ikinci okuma odaları çoğaltmaz
    rooms = {r.raw_name: r for r in db.execute(select(RoomType).where(RoomType.hotel_id == me.id)).scalars()}
    assert {n: r.category for n, r in rooms.items()} == {"Standart oda (Google en düşük fiyat)": "standard", "Sea View Room": "deluxe", "Grand Suite": "suite"}
    out = generate_for_hotel(db, me, TODAY, TODAY + timedelta(days=5), persist=False)
    price = {(s.room_type_id, s.stay_date): s for s in out}
    base = rooms["Standart oda (Google en düşük fiyat)"].id
    for name, ratio in (("Sea View Room", 1.28), ("Grand Suite", 1.7)):
        for k in range(6):
            d = TODAY + timedelta(days=k)
            s = price[rooms[name].id, d]
            assert abs(float(s.suggested_price) - float(price[base, d].suggested_price) * ratio) <= 2
            assert s.rationale["room"]["read"] and s.rationale["own_price"] == pytest.approx(100 * ratio)
    rooms["Grand Suite"].category, rooms["Grand Suite"].mapped_by = "deluxe", "manual"  # otelcinin seçtiği basamak
    offers.sync_rooms(db, me, TODAY)
    assert rooms["Grand Suite"].category == "deluxe"
    t = offers.room_table(db, me, google_hotels[1:], TODAY, TODAY + timedelta(days=13))
    assert t is not None and "En üst oda" not in t["cats"]
    put(db, me, "breakfast", rooms=[["Deluxe Room", 2, 1.0]])  # oda artık satışta görünmüyor: farkı bilinmeyen odaya öneri uydurulmaz
    assert {s.room_type_id for s in generate_for_hotel(db, me, TODAY, TODAY, persist=False)} == {base}


def test_all_inclusive_hotel_is_compared_with_its_own_kind(db, demo_hotel, rivals):
    from app.services.compset import build_compset

    put(db, demo_hotel, "breakfast")
    for r in rivals:
        put(db, r, "breakfast")
    put(db, rivals[-1], "all")
    m = offers.match(db, demo_hotel, rivals)
    ids = [r.id for r in rivals]
    assert m.apart == {rivals[-1].id} and m.comparable(ids) == ids[:-1]
    assert m.comparable(ids, {rivals[-1].id}) == ids  # otelci onayladıysa kalır
    assert offers.Match("all", m.boards).comparable(ids) == ids  # kendi gibi üç rakip yoksa hiçbiri çıkarılmaz
    night = TODAY + timedelta(days=12)
    s = next(s for s in generate_for_hotel(db, demo_hotel, night, night, persist=False, category="standard"))
    assert s.rationale["board"]["left_out"] == 1 and s.rationale["board"]["different"] == 0
    rows = build_compset(db, demo_hotel, size=len(rivals) - 1)
    assert rivals[-1].id not in {c.competitor_hotel_id for c in rows if not c.is_manual}


def test_daily_job_skips_hotels_the_source_does_not_know(db, monkeypatch):
    """Elle kaydolan otelin kaynak kimliği yoktur; günlük tarama bu yüzden durmamalı."""
    from app.services import pipeline

    manual = Hotel(name="Elle Kayıt Oteli", province="Muğla", district="Bodrum", is_subscriber=False)
    known = db.execute(select(Hotel).where(Hotel.source_id.is_not(None))).scalars().first()
    seen = []
    monkeypatch.setattr(pipeline, "scan_scope_hotels", lambda _db: [manual, known])
    monkeypatch.setattr(pipeline, "ingest_rates", lambda _db, _p, hotels, *a, **k: seen.extend(hotels) or 0)
    monkeypatch.setattr(pipeline, "active_provinces", lambda _db: [])
    monkeypatch.setattr(pipeline, "subscriber_hotels", lambda _db: [])
    pipeline.job_daily(db)
    db.rollback()
    assert seen == [known]
