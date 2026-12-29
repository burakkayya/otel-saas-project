"""Gerçek API istemcileri: ağ çağrısı yapılmadan (httpx.MockTransport) test edilir.

Örnek yanıtlar 24-25 Kasım 2026'da gerçek isteklerle alınan yanıtların kısaltılmış biçimidir.
Google Trends ve SerpApi örnekleri belgelerdeki biçimdir (gerçek istekle doğrulanmadı).
"""
import json
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest

from app.services.providers import live
from app.services.providers.base import HotelInfo, ProviderError
from app.services.providers.google_events import GoogleEventsClient


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    monkeypatch.setattr(live.time, "sleep", lambda *_: None)


def mock(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


# ---------------------------------------------------------------- ortak istek davranışı
def test_client_error_raises_without_retry():
    n = {"c": 0}

    def handler(req):
        n["c"] += 1
        return httpx.Response(401, text="unauthorized")

    c = GoogleEventsClient("T", live.SerpBudget(None, 240), client=mock(handler), retries=2)
    with pytest.raises(ProviderError):
        c.events("Muğla", date(2026, 7, 1), date(2026, 7, 2))
    assert n["c"] == 1


def test_server_error_is_retried():
    n = {"c": 0}

    def handler(req):
        n["c"] += 1
        return httpx.Response(503) if n["c"] < 3 else httpx.Response(200, json={})

    c = GoogleEventsClient("T", live.SerpBudget(None, 240), client=mock(handler), retries=2)
    assert c.events("Muğla", date(2026, 7, 1), date(2026, 7, 2)) == []
    assert n["c"] == 5  # ilk sorgu üçüncü denemede geçti, sonraki ikisi birer istek


# ---------------------------------------------------------------- DataForSEO
SEARCH = {"status_code": 20000, "tasks": [{"status_code": 20000, "result": [{"items": [
    {"hotel_identifier": "G-other", "title": "Başka Otel", "location": {"latitude": 37.2, "longitude": 27.6}},
    {"hotel_identifier": "G-dinc", "title": "Dinç Pansiyon", "location": {"latitude": 37.0345, "longitude": 27.4302}},
]}]}]}
CALENDAR = {"status_code": 20000, "tasks": [{"status_code": 20000, "result": [{"prices": {"prices_by_dates": [
    {"price": 58, "currency": "EUR", "check_in_date": "2026-12-05 00:00:00 +00:00"},
    {"price": 70, "currency": "EUR", "check_in_date": "2026-12-06 00:00:00 +00:00"},
]}}]}]}


def _dfs_handler(calls):
    def handler(req):
        calls.append(req.url.path)
        assert req.headers["Authorization"].startswith("Basic ")
        return httpx.Response(200, json=SEARCH if "hotel_searches" in req.url.path else CALENDAR)
    return handler


def test_dataforseo_find_hotel_and_calendar(tmp_path):
    calls = []
    cache = tmp_path / "ids.json"
    c = live.DataForSeoClient("L", "P", cache_path=str(cache), client=mock(_dfs_handler(calls)))
    info = HotelInfo("liteapi-lpaeb3e", "Dinc Pansiyon", "Muğla", "Bodrum", lat=37.0344, lng=27.4300)
    assert c.find_hotel(info, date(2026, 12, 5)) == "G-dinc"
    assert c.find_hotel(info, date(2026, 12, 5)) == "G-dinc" and len(calls) == 1  # önbellekten
    # Diskteki önbellek yeni süreçte de kullanılır
    c2 = live.DataForSeoClient("L", "P", cache_path=str(cache), client=mock(_dfs_handler(calls)))
    assert c2.find_hotel(info, date(2026, 12, 5)) == "G-dinc" and len(calls) == 1
    assert c.calendar("G-dinc", date(2026, 12, 5), 21) == {date(2026, 12, 5): 58.0, date(2026, 12, 6): 70.0}


def test_dataforseo_name_search_and_single_city(tmp_path):
    calls = []
    c = live.DataForSeoClient("L", "P", cache_path=str(tmp_path / "ids.json"), client=mock(_dfs_handler(calls)))
    found = c.search_hotels("Dinç", "Muğla", "Bodrum")
    assert [h.source_id for h in found] == ["google-G-other", "google-G-dinc"] and found[1].district == "Bodrum"
    assert len(c.list_city("Muğla", "Bodrum")) == 2 and len(calls) == 2
    assert len(c.list_city("Muğla", "Bodrum")) == 2 and len(calls) == 2  # ilçe listesi bir hafta önbellekten


def test_same_named_place_in_another_province_is_dropped(tmp_path):
    """Canlı deneme: "Beyoğlu" araması İstanbul yerine Maraş'taki otelleri getiriyordu."""
    asked = []

    def handler(req):
        asked.append(json.loads(req.content)[0])
        far = {"hotel_identifier": "M", "title": "Bahçe Park Otel", "location": {"latitude": 37.19, "longitude": 36.57}, "prices": {"price": 20}}
        near = {"hotel_identifier": "I", "title": "Pera Otel", "location": {"latitude": 41.03, "longitude": 28.97}, "prices": {"price": 40}}
        items = [] if asked[-1]["keyword"] == "Pera Otel Beyoğlu" else [far, near]
        return httpx.Response(200, json={"status_code": 20000, "tasks": [{"status_code": 20000, "result": [{"items": items}]}]})

    c = live.DataForSeoClient("L", "P", cache_path=str(tmp_path / "ids.json"), client=mock(handler))
    assert [h.name for h in c.list_city("İstanbul", "Beyoğlu")] == ["Pera Otel"] and asked[0]["keyword"] == "hotels in Beyoğlu, İstanbul"
    assert c.list_city("İstanbul", "Beyoğlu")[0].hint_price == 40 and len(asked) == 1  # bugün alınan listenin fiyatı atılmaz
    assert [h.name for h in c.search_hotels("Pera Otel", "İstanbul", "Beyoğlu")] == ["Pera Otel"]
    assert [a["keyword"] for a in asked[1:]] == ["Pera Otel Beyoğlu", "Pera Otel İstanbul"]  # ilk arama boşsa il adıyla


def test_calendar_starts_tonight():
    """Bu gecenin fiyatı da istenir: yoksa ana ekran canlıda boş kalır."""
    asked = []

    def handler(req):
        asked.append(json.loads(req.content)[0]["check_in"])
        return httpx.Response(200, json=CALENDAR)

    live.DataForSeoClient("L", "P", client=mock(handler)).calendar("G", date(2020, 1, 1), 60)
    assert asked == [datetime.now(timezone.utc).date().isoformat()]


def test_dataforseo_task_error_is_reported():
    bad = {"status_code": 20000, "tasks": [{"status_code": 40104, "status_message": "Please verify your account"}]}
    c = live.DataForSeoClient("L", "P", client=mock(lambda r: httpx.Response(200, json=bad)))
    with pytest.raises(ProviderError, match="verify"):
        c.calendar("G", date(2026, 12, 5), 21)
    with pytest.raises(ProviderError):
        live.DataForSeoClient("", "")


def test_dataforseo_hotels_rates_and_missing_nights():
    listing = {"status_code": 20000, "tasks": [{"status_code": 20000, "result": [{"items": [
        {"hotel_identifier": "A", "title": "Otel A", "stars": 3, "location": {"latitude": 37.0, "longitude": 27.4}},
        {"title": "kimliksiz"}]}]}]}
    cal = {"status_code": 20000, "tasks": [{"status_code": 20000, "result": [{"prices": {"prices_by_dates": [
        {"price": 58, "currency": "EUR", "check_in_date": "2026-12-05 00:00:00 +00:00"},
        {"price": 70, "currency": "EUR", "check_in_date": "2026-12-07 00:00:00 +00:00"}]}}]}]}
    calls = []

    def handler(req):
        calls.append(req.url.path)
        return httpx.Response(200, json=listing if "hotel_searches" in req.url.path else cal)

    c = live.DataForSeoClient("L", "P", client=mock(handler), cities={"Muğla": ["Bodrum"]})
    [info] = c.list_hotels("Muğla")
    assert (info.source_id, info.district, info.star_rating) == ("google-A", "Bodrum", 3)
    c.prefetch([info], date(2026, 12, 1))
    n = len(calls)
    got = {d: c.get_rates(info, date(2026, 12, d), date(2026, 12, 1)) for d in (5, 6, 7, 8)}
    assert len(calls) == n  # takvim bir kez çekilir
    assert got[5][0].price == 58.0 and got[5][0].available_rooms is None
    assert got[6][0].price is None  # aralık içinde fiyatsız gece
    assert got[8] == []  # takvim aralığının dışı bilinmiyor


# ---------------------------------------------------------------- Google Trends ve SerpApi
def _calendars(starts: dict[str, int]):
    """Otel → fiyat takviminin başladığı aralık günü."""
    def handler(req):
        key = json.loads(req.content)[0].get("hotel_identifier")
        rows = [{"price": 50, "currency": "EUR", "check_in_date": f"2026-12-{d:02d} 00:00:00 +00:00"} for d in range(starts[key], 29)]
        return httpx.Response(200, json={"status_code": 20000, "tasks": [{"status_code": 20000, "result": [{"prices": {"prices_by_dates": rows}}]}]})
    return handler


def test_hotel_sold_out_tonight_is_recorded_as_sold_out_not_as_unknown():
    c = live.DataForSeoClient("L", "P", client=mock(_calendars({"A": 5, "B": 6, "C": 20})))
    hotels = {k: HotelInfo(f"google-{k}", k, "Muğla", "Bodrum") for k in "ABC"}
    c.prefetch(list(hotels.values()), date(2026, 12, 5))
    tonight = {k: c.get_rates(h, date(2026, 12, 5), date(2026, 12, 5)) for k, h in hotels.items()}
    assert tonight["A"][0].price == 50 and tonight["B"][0].price is None
    assert tonight["C"] == []  # iki hafta sonra açılan otel dolu değil kapalıdır


def test_night_prices_and_guest_rating_come_from_one_listing(tmp_path):
    asked = []

    def handler(req):
        asked.append(json.loads(req.content)[0])
        here = {"latitude": 37.03, "longitude": 27.43}
        items = [{"hotel_identifier": "A", "title": "A", "location": here, "prices": {"price": 70}, "reviews": {"value": 4.4, "votes_count": 210}},
                 {"hotel_identifier": "B", "title": "B", "location": here}]
        return httpx.Response(200, json={"status_code": 20000, "tasks": [{"status_code": 20000, "result": [{"items": items}]}]})

    c = live.DataForSeoClient("L", "P", cache_path=str(tmp_path / "ids.json"), client=mock(handler))
    assert c.night_prices("Muğla", "Bodrum", date(2026, 12, 5)) == {"google-A": 70, "google-B": None}
    assert len(asked) == 1 and asked[0]["check_in"] == "2026-12-05"
    a, b = c.list_city("Muğla", "Bodrum")
    assert (a.guest_rating, a.votes, b.guest_rating) == (4.4, 210, None)


def test_trends_momentum_is_cached_weekly(tmp_path):
    calls = []
    graph = [{"values": [20]}] * 76 + [{"values": [30]}] * 14
    body = {"status_code": 20000, "tasks": [{"status_code": 20000, "result": [{"items": [
        {"type": "google_trends_graph", "data": graph}]}]}]}

    def handler(req):
        calls.append(1)
        return httpx.Response(200, json=body)

    c = live.GoogleTrendsClient("L", "P", cache_path=str(tmp_path / "t.json"), client=mock(handler))
    score = c.search_index("Muğla")
    assert 90 > score > 60 and len(calls) == len(c.MARKETS)
    again = live.GoogleTrendsClient("L", "P", cache_path=str(tmp_path / "t.json"), client=mock(handler))
    assert again.search_index("Muğla") == score and len(calls) == len(c.MARKETS)


def test_serpapi_price_pressure_and_monthly_limit(tmp_path):
    calls = []

    def handler(req):
        calls.append(req.url.params["arrival_id"])
        return httpx.Response(200, json={"price_insights": {"lowest_price": 130, "typical_price_range": [80, 120]}})

    c = live.SerpApiFlightsClient("K", cache_path=str(tmp_path / "f.json"), monthly_limit=3, client=mock(handler))
    day = date.today() + timedelta(days=15)
    far = date.today() + timedelta(days=200)
    assert c.flight_index("Muğla", [day, far]) == {day: 80.0}
    assert len(calls) == 3
    c.flight_index("Antalya", [day])
    assert len(calls) == 3  # aylık tavan
    demand = live.LiveDemand(None, c)
    assert demand.flight_search_index("Muğla", [day, far]) == {day: 80.0, far: 50.0}


# ---------------------------------------------------------------- Places, ECB
def test_google_places():
    def handler(req: httpx.Request):
        assert req.headers["X-Goog-Api-Key"] == "G"
        return httpx.Response(200, json={"places": [{"id": "p1", "location": {"latitude": 36.8, "longitude": 30.7},
                                                     "types": ["lodging"], "rating": 4.5}]})

    p = live.GooglePlacesClient("G", client=mock(handler)).lookup("Otel", None, "Antalya", "Lara")
    assert (p.place_id, p.lat, p.lng) == ("p1", 36.8, 30.7)


def test_ecb_fx():
    xml = "<Cube currency='USD' rate='1.16'/><Cube currency='TRY' rate='49.31'/>"
    c = live.EcbFxClient(client=mock(lambda r: httpx.Response(200, text=xml)))
    assert c.rates(date(2026, 11, 1)) == {"USD": 1.16, "TRY": 49.31, "EUR": 1.0}
    bad = live.EcbFxClient(client=mock(lambda r: httpx.Response(200, text="<x/>")))
    with pytest.raises(ProviderError):
        bad.rates(date(2026, 11, 1))


# ---------------------------------------------------------------- sağlayıcı fabrikası
def _live_cfg(**keys):
    from app.config import Settings

    cfg = Settings()
    cfg.data_provider = "live"
    for attr in ("dataforseo_login", "dataforseo_password", "serpapi_key", "google_maps_key"):
        setattr(cfg, attr, "")
    for k, v in keys.items():
        setattr(cfg, k, v)
    return cfg


def test_live_mode_falls_back_per_component():
    from app.services.providers import get_providers

    bundle = get_providers(cfg=_live_cfg(dataforseo_login="L", dataforseo_password="P"))
    assert bundle.mode == "mixed"
    assert isinstance(bundle.rates, live.DataForSeoClient)
    assert bundle.fx.name == "ecb"  # anahtarsız resmi kaynak, sahte kur değil
    assert bundle.demand.events("Muğla", date(2026, 7, 1), date(2026, 7, 2)) == []
    assert bundle.places.lookup("x", None, "Muğla", None).lat is None
    assert any("SerpApi" in m for m in bundle.missing)


def test_live_mode_full_bundle():
    from app.services.providers import get_providers

    bundle = get_providers(cfg=_live_cfg(dataforseo_login="L", dataforseo_password="P", serpapi_key="S",
                                         google_maps_key="G"))
    assert bundle.mode == "live" and not bundle.missing


def test_hotel_listing_is_fetched_weekly_and_carries_a_price_hint(tmp_path):
    calls = []
    body = {"status_code": 20000, "tasks": [{"status_code": 20000, "result": [{"items": [
        {"hotel_identifier": "A", "title": "Otel A", "stars": 4, "location": {"latitude": 37.0, "longitude": 27.4}, "prices": {"price": 123}},
        {"hotel_identifier": "B", "title": "Otel B", "location": {}, "prices": {"price": 0}}]}]}]}

    def handler(req):
        calls.append(1)
        return httpx.Response(200, json=body)

    kw = dict(cache_path=str(tmp_path / "ids.json"), client=mock(handler), cities={"Muğla": ["Bodrum"]})
    a, b = live.DataForSeoClient("L", "P", **kw).list_hotels("Muğla")
    assert a.hint_price == 123 and a.hint_date == date.today() + timedelta(days=14) and b.hint_price is None
    assert live.DataForSeoClient("L", "P", **kw).list_hotels("Muğla")[0].hint_price == 123  # aynı gün alınan fiyat geçerlidir
    saved = tmp_path / "ids_liste.json"
    saved.write_text(saved.read_text(encoding="utf-8").replace(date.today().isoformat(), (date.today() - timedelta(days=1)).isoformat()), encoding="utf-8")
    again = live.DataForSeoClient("L", "P", **kw).list_hotels("Muğla")
    assert len(calls) == 1 and [h.name for h in again] == ["Otel A", "Otel B"]
    assert again[0].hint_price is None  # dünkü listenin fiyatı bugünün gözlemi değildir


def test_search_interest_is_compared_with_the_same_weeks_of_earlier_years():
    season = [40 if 20 <= w % 52 <= 35 else 10 for w in range(156)]  # yazın dört kat aranan yer
    assert live.yearly_score(season) == 50  # mevsim tek başına "düşük talep" değildir
    assert live.yearly_score(season[:-5] + [v * 1.4 for v in season[-5:]]) == 70
    assert live.yearly_score(season[:50]) is None and live.yearly_score([0.0] * 156) is None


def test_live_mode_without_rate_account_fails_loudly():
    from app.services.providers import get_providers

    bundle = get_providers(cfg=_live_cfg())
    with pytest.raises(ProviderError):
        bundle.rates.list_hotels("Muğla")
    assert bundle.demand.flight_search_index("Muğla", [date(2026, 7, 1)]) == {date(2026, 7, 1): 50.0}
