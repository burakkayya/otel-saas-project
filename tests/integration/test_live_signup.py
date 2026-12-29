"""Canlı kayıt akışı: ili hiç taranmamış otel ilçe listesinden bulunur, ilk taraması gece beklenmeden yapılır."""
import re
from datetime import date, timedelta

import pytest
from sqlalchemy import delete, select

from app.config import settings
from app.models import AppSetting, CompetitorSet, Hotel, Notification, PriceSuggestion, RateSnapshot, RoomType, User
from app.services import onboarding, pipeline, report
from app.services.providers.base import HotelInfo, ProviderBundle, RateItem
from app.services.providers.live import GOOGLE_ROOM_NAME, NeutralDemand, NullPlaces
from tests.conftest import Browser

TODAY = date.today()


class Google:
    """İlçe listesi, fiyat takvimi ve otel sayfası; hangi isteğin kaç kez gittiğini sayar."""
    name = "google_hotels"

    def __init__(self):
        self.asked = []

    def list_city(self, province, city):
        self.asked.append(("liste", city))
        return [HotelInfo(f"google-s{i}", f"{'Ahlat Göl' if i == 0 else 'Van Gölü'} Otel {i}", province, city, 38.75 + i / 1000, 42.49, 3,
                          hint_price=(20 if i > 9 else 60) + i, hint_date=TODAY + timedelta(days=14)) for i in range(14)]

    def list_hotels(self, province):
        return self.list_city(province, "Ahlat")

    def search_hotels(self, name, province, district):
        self.asked.append(("ad", name))
        return []

    def get_rates(self, hotel, stay, observed):
        sid = hotel if isinstance(hotel, str) else hotel.source_id
        i = int(sid.removeprefix("google-s"))
        return [RateItem(GOOGLE_ROOM_NAME, (20 if i > 9 else 60) + i + stay.day % 4, "EUR", None)]


class Fx:
    def rates(self, day):
        return {"EUR": 1.0}


@pytest.fixture
def google(db, monkeypatch):
    fake = Google()
    bundle = ProviderBundle(fake, NeutralDemand(), NullPlaces(), Fx(), mode="live")
    for module in (onboarding, pipeline, report):
        monkeypatch.setattr(module, "get_providers", lambda tracker=None: bundle)
    monkeypatch.setattr(settings, "data_provider", "live")
    yield fake
    db.rollback()
    ids = list(db.execute(select(Hotel.id).where(Hotel.province == "Bitlis")).scalars())
    rts = select(RoomType.id).where(RoomType.hotel_id.in_(ids))
    db.execute(delete(PriceSuggestion).where(PriceSuggestion.room_type_id.in_(rts)))
    db.execute(delete(RateSnapshot).where(RateSnapshot.room_type_id.in_(rts)))
    db.execute(delete(AppSetting).where(AppSetting.key == "report_quota"))
    for h in db.execute(select(Hotel).where(Hotel.id.in_(ids))).scalars():
        db.execute(delete(User).where(User.hotel_id == h.id))
        h.is_subscriber = False
    db.commit()
    db.execute(delete(CompetitorSet).where(CompetitorSet.hotel_id.in_(ids)))
    db.commit()


def sign_up(client, name, email):
    b = Browser(client)
    b.post("/kayit", {"hotel_name": name, "address": "Göl kenarı", "province": "Bitlis", "district": "Ahlat", "full_name": "Deneme Kişi", "email": email,
                      "room_count": "20", "kvkk": "1"})
    page = client.get("/kayit/eslestir")
    client.get("/kayit/eslestir")  # sayfa yenilenince yeniden aranmaz
    first = re.search(r'name="hotel_choice" value="(\w+)"', page.text).group(1)
    return b, first


def test_unscanned_province_is_listed_once_and_first_scan_runs_at_signup(client, db, google):
    b, choice = sign_up(client, "Ahlat Göl Otel 0", "ahlat@test.local")
    assert choice != "new" and google.asked == [("liste", "Ahlat")]  # listede bulundu: ayrıca ad araması yapılmaz
    r = b.post("/kayit/tamamla", {"hotel_choice": choice, "password": "Parola123", "password2": "Parola123"})
    assert r.status_code == 303
    db.expire_all()
    h = db.get(Hotel, int(choice))
    rivals = [c.competitor for c in db.execute(select(CompetitorSet).where(CompetitorSet.hotel_id == h.id)).scalars()]
    assert h.source_id == "google-s0" and len(rivals) == 8
    assert not {r.source_id for r in rivals} & {f"google-s{i}" for i in range(10, 14)}  # kendi fiyat düzeyinden seçilir (60 €, 30 € değil)
    assert db.execute(select(PriceSuggestion.id).join(RoomType).where(RoomType.hotel_id == h.id)).first()
    titles = set(db.execute(select(Notification.title).where(Notification.hotel_id == h.id)).scalars())
    assert "İlk önerileriniz hazır" in titles
    assert "hazırlanıyor" not in client.get("/panel/hos-geldiniz").text
    assert 'class="wall"' in client.get("/panel").text


def test_hotel_google_does_not_know_still_gets_rivals(client, db, google):
    """Listede de aramada da olmayan otel: konumu bulunamadıysa ilçenin ortası alınır, rakipleri ve önerileri yine çıkar."""
    b, choice = sign_up(client, "Bambaşka İsimli Konukevi", "konukevi@test.local")
    assert ("ad", "Bambaşka İsimli Konukevi") in google.asked
    b.post("/kayit/tamamla", {"hotel_choice": "new", "password": "Parola123", "password2": "Parola123"})
    db.expire_all()
    h = db.execute(select(Hotel).where(Hotel.name == "Bambaşka İsimli Konukevi")).scalar_one()
    assert h.source_id is None and h.lat is not None and len(db.execute(select(CompetitorSet).where(CompetitorSet.hotel_id == h.id)).all()) == 8
    assert db.execute(select(PriceSuggestion.id).join(RoomType).where(RoomType.hotel_id == h.id)).first()
    assert "Konumunuz yaklaşık" in client.get("/panel/bildirimler").text
