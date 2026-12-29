"""Etkinlikler canlı yolda: il başına haftada bir okunur, bütün oteller kayıtlı listeyi kullanır, adı gerekçede geçer."""
from datetime import date, timedelta

import pytest
from sqlalchemy import delete, select

from app.models import AppSetting, DemandSignal, Event
from app.services import demand, own_sales, pricing
from app.services.providers.base import EventInfo, ProviderError

TODAY = date.today()
PROV = "Bayburt"  # başka testin kullanmadığı il


class Source:
    name, events_source, events_ttl = "combined", "google_events", 7

    def __init__(self, events=(), fail=False):
        self.list, self.fail, self.calls = list(events), fail, 0

    def events(self, *a):
        self.calls += 1
        if self.fail:
            raise ProviderError("kota bitti")
        return self.list

    def flight_search_index(self, province, dates):
        return dict.fromkeys(dates, 50.0)


def event(name, ahead, days=3, impact=45, district=None):
    s = TODAY + timedelta(days=ahead)
    return EventInfo(f"google-{name}-{s}", name, "expos", s, s + timedelta(days=days - 1), impact, district)


@pytest.fixture
def clean(db):
    yield
    db.rollback()
    db.execute(delete(Event).where(Event.province == PROV))
    db.execute(delete(DemandSignal).where(DemandSignal.province == PROV))
    db.execute(delete(AppSetting).where(AppSetting.key == f"events_read:{PROV}"))
    db.commit()


def names(db):
    return sorted(db.execute(select(Event.name).where(Event.province == PROV)).scalars())


def run(db, src):
    return demand.refresh_demand(db, src, PROV, TODAY, TODAY + timedelta(days=30), "live")


def test_a_province_is_read_once_a_week_and_kept_in_the_database(db, clean):
    src = Source([event("Kale Fuarı", 5)])
    run(db, src), run(db, src)
    assert src.calls == 1 and names(db) == ["Kale Fuarı"]
    sig = demand.demand_map(db, PROV, TODAY, TODAY + timedelta(days=30))
    assert sig[TODAY + timedelta(days=5)].components["events"] == ["Kale Fuarı"]  # tarihi takvimdeki geceyle eşleşir
    assert [d for d, s in sig.items() if s.event_score] == [TODAY + timedelta(days=i) for i in (5, 6, 7)]
    db.get(AppSetting, f"events_read:{PROV}").value = (TODAY - timedelta(days=7)).isoformat()
    db.add(Event(province=PROV, name="Elle eklenen", start_date=TODAY + timedelta(days=9), end_date=TODAY + timedelta(days=9), source="manual"))
    db.flush()
    src.list = [event("Yeni Festival", 8)]  # öteki iptal oldu
    run(db, src)
    assert src.calls == 2 and names(db) == ["Elle eklenen", "Yeni Festival"]


def test_a_failing_source_keeps_the_old_list_and_is_tried_again(db, clean):
    run(db, Source([event("Kale Fuarı", 5)]))
    db.get(AppSetting, f"events_read:{PROV}").value = (TODAY - timedelta(days=8)).isoformat()
    db.flush()
    broken = Source(fail=True)
    assert run(db, broken) == 31 and run(db, broken) == 31
    assert broken.calls == 2 and names(db) == ["Kale Fuarı"]


def test_many_small_events_do_not_make_a_special_night(db, clean):
    run(db, Source([event(f"Konser {i}", 5, 1, 45) for i in range(5)]))
    night = demand.demand_map(db, PROV, TODAY, TODAY + timedelta(days=30))[TODAY + timedelta(days=5)]
    assert float(night.event_score) == 45 and not own_sales.is_special(night)


def test_big_event_is_named_with_its_district_and_small_one_is_not(db, clean):
    run(db, Source([event("Kale Fuarı", 5, impact=45, district="Demirözü"), event("Küçük Konser", 12, 1, 15)]))
    sig = demand.demand_map(db, PROV, TODAY, TODAY + timedelta(days=30))
    big, small = sig[TODAY + timedelta(days=5)], sig[TODAY + timedelta(days=12)]
    assert demand.city_event(big, "Merkez") == "Kale Fuarı (Demirözü)" and demand.city_event(big, "Demirözü") == "Kale Fuarı"
    assert demand.city_event(small, None) is None and demand.city_event(None, None) is None


def test_event_name_is_in_the_reason():
    rivals = dict(comp_prices=[130.0] * 6, comp_prices_prev=[130.0] * 6, own_price=100.0, lead_days=20)
    r = pricing.compute(pricing.PricingInputs(**rivals, city_event="Kale Fuarı")).rationale
    assert r["action"] == "raise" and r["headline"].endswith("; bu tarihte şehirde Kale Fuarı var") and "şehirde Kale Fuarı var" in r["text"]
    plain = pricing.compute(pricing.PricingInputs(**rivals)).rationale
    assert "şehirde" not in plain["text"] + plain["headline"]
    assert pricing.compute(pricing.PricingInputs(**rivals, city_event="Kale Fuarı")).price == pricing.compute(pricing.PricingInputs(**rivals)).price
    down = pricing.compute(pricing.PricingInputs(**{**rivals, "own_price": 190.0}, city_event="Kale Fuarı")).rationale
    assert down["action"] == "lower" and "Kale Fuarı" not in down["headline"] and "Kale Fuarı" in down["text"]
