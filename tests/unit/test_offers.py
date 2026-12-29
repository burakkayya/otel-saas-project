"""Fiyatın kapsamı (oda, kahvaltı): Google otel sayfasını okuma ve aynı koşula çevirme. Örnekler gerçek yanıtlardan sadeleştirildi."""
from datetime import date

import httpx
import pytest

from app.services import offers
from app.services.providers import live


def rate(price, breakfast=False, guests=2, cancel=False, extra=()):
    r = {"num_guests": guests, "rate_per_night": {"extracted_lowest": price}, "inclusions": [*extra, *(["breakfast"] if breakfast else [])]}
    return {**r, **({"breakfast_included": True} if breakfast else {}), **({"free_cancellation": True} if cancel else {})}


def page(sources, breakfast_label=None):
    out = {"featured_prices": [{"source": s, "rooms": [{"name": n, "rates": rs} for n, rs in rooms.items()]} for s, rooms in sources.items()]}
    if breakfast_label is not None:
        out["amenities_detailed"] = {"groups": [{"title": "Food & drink", "list": [{"title": "Breakfast", **breakfast_label}]}]}
    return out


def test_breakfast_hotel_and_its_room_ladder():
    got = offers.read(page({
        "Agoda": {"Standard Double Room": [rate(36, True)], "Superior Double or Twin Room with Pool View": [rate(40, True)], "Standard Triple Room": [rate(30, True, guests=3)]},
        "Expedia": {"Standard Double Room": [rate(46, True)], "Superior Double or Twin Room, Pool View": [rate(51, True)], "Family Suite": [rate(85, True)], "Standard Triple Room": [rate(62, True)]}}))
    assert got["board"] == "breakfast" and got["sources"] == 2 and got["bb"] is None
    # en çok oda gösteren site okunur; kişi sayısı addan da anlaşılır
    assert got["rooms"] == [["Standard Double Room", 2, 1.0], ["Superior Double or Twin Room, Pool View", 2, 1.109], ["Standard Triple Room", 3, 1.348], ["Family Suite", 4, 1.848]]


def test_all_inclusive_label_wins_because_sites_write_it_as_breakfast():
    """Rixos ve Titanic: siteler "kahvaltı dahil" yazıyor, otel sayfasında "All inclusive available" var."""
    label = {"amenities": ["Breakfast", "All inclusive available"]}
    assert offers.read({**page({"Booking.com": {"Standard Room": [rate(387, True)]}}), **label})["board"] == "all"
    assert offers.read(label)["board"] == "all"
    assert offers.read({**page({"Agoda": {"Standard Room": [rate(100)]}}), **label})["board"] is None  # ikisini de satıyor: hangisi belirsiz


def test_levels_come_from_the_price_step_and_people_not_the_name():
    assert [offers.level(r, 2) for r in (1.0, 1.15, 1.28, 1.5, 1.55)] == ["standard", "standard", "deluxe", "deluxe", "suite"]
    assert offers.level(1.3, 3) == "family"
    assert offers.level(1.17, 2, "standard") == "standard" and offers.level(1.25, 2, "standard") == "deluxe"  # sınırda gidip gelmez
    assert offers._capacity("Luxury Suite, 2 Bedrooms") == 4 and offers._capacity("Üç Kişilik Oda") == 3 and offers._capacity("Deluxe Double or Twin") == 2


def test_rate_terms_win_over_the_free_breakfast_label():
    """Kale Hotel: sayfada "ücretsiz kahvaltı" yazıyor, üç sitede de fiyatlar kahvaltısız."""
    rooms = {"Basic Double Room, City View": [rate(35), rate(39, cancel=True)], "Deluxe Double Room": [rate(43)]}
    assert offers.read(page({"Expedia": rooms, "eDreams": rooms}, {"label": "free", "available": True}))["board"] == "room"


def test_unknown_stays_unknown():
    assert offers.read({"prices": [{"source": "Vio.com"}]})["board"] is None
    assert offers.read(page({}, {"label": "free", "available": True}))["board"] is None
    assert offers.read(page({}, {"available": False}))["board"] == "room"  # otel hiç kahvaltı vermiyor


def test_breakfast_share_is_measured_when_the_same_room_is_sold_both_ways():
    got = offers.read(page({"Booking.com": {"Double Room": [rate(100), rate(130, True)], "Deluxe Room": [rate(150), rate(180, True)]}}))
    assert got["board"] == "room" and got["bb"] == 0.25  # %30 ile %20'nin ortası
    assert offers.read(page({"X": {"Room": [rate(200, extra=["All-inclusive"])]}}))["board"] == "all"


def test_unbelievable_breakfast_gap_is_capped():
    """Pera Arya: 38 €'luk odanın kahvaltılısı 77 €. Bu fark olduğu gibi rakip fiyatına yansıtılmaz."""
    assert offers.breakfast_share([1.03]) == pytest.approx((offers.BREAKFAST * 5 + offers.MAX_SHARE) / 6)


def test_assumed_share_fades_as_hotels_are_measured():
    assert offers.breakfast_share([]) == offers.BREAKFAST
    assert offers.BREAKFAST > offers.breakfast_share([0.1] * 3) > offers.breakfast_share([0.1] * 50) > 0.1


def test_client_asks_one_page_and_keeps_the_shared_quota(tmp_path):
    asked = []

    def handler(req):
        asked.append(req.url.params)
        return httpx.Response(200, json=page({"Agoda": {"Standard Room": [rate(50, True)]}}))

    path = str(tmp_path / "used.json")
    client = live.SerpApiHotelsClient("K", live.SerpBudget(path, 43), client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert client.requests_left() == 3  # 40 sorgu uçuşlara ayrılır
    assert client.hotel_offers("google-TOKEN", "Mavi Otel", date(2027, 1, 13))["board"] == "breakfast"
    assert asked[0]["property_token"] == "TOKEN" and asked[0]["check_out_date"] == "2027-01-14"
    assert live.SerpBudget(path, 43).left() == 42  # başka süreç de aynı sayacı görür
    assert client.hotel_offers("demo-1", "Mavi Otel", date(2027, 1, 13)) == {} and len(asked) == 1
