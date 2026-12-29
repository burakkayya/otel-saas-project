"""Otel tipi tespiti ve rakip seçimindeki etkisi. Adlar gerçek Bodrum listesinden."""
from types import SimpleNamespace

import pytest

from app.services import hotel_type as ht


def hotel(name, **kw):
    return SimpleNamespace(**{"name": name, "hotel_type": None, "room_count": None, "star_rating": None, "province": "Muğla", "district": "Bodrum", **kw})


@pytest.mark.parametrize("name,kind", [
    ("Dinç Pansiyon", "pension"), ("NEW SEDAN PANSIYON", "pension"), ("Myndos Bed & Breakfast", "pension"),
    ("Duru Butik Otel", "boutique"), ("Bodrum Konağı", "boutique"), ("Ena Boutique Hotel & Residences", "boutique"),
    ("M Suite Butik Apart Hotel", "apart"), ("Myndos Residence", "apart"), ("Parkmarin Tatil Evleri", "apart"),
    ("Costa Bianca Otel - All Inclusive", "resort"), ("Ramada Resort by Wyndham Bodrum", "resort"), ("Yalı Otel Her Şey Dahil", "resort"),
    ("DoubleTree by Hilton Bodrum Marina Vista", "chain"), ("İKBAL TERMAL OTEL", "thermal"), ("Bodrum Ecofarm Camp Hostel", "hostel"),
    ("Mandra - Glamping & Camping", "camp"),
])
def test_type_is_read_from_the_name(name, kind):
    assert ht.detect(name) == (kind, True)


def test_unclear_name_is_not_called_certain():
    assert ht.detect("Kale Hotel") == ("midscale", False)
    assert ht.detect("The Plaza Bodrum", star=5, province="Muğla", district="Bodrum") == ("resort", False)
    assert ht.detect("The Plaza Ankara", star=5, province="Ankara") == ("midscale", False)  # şehirde beş yıldız tatil oteli değildir
    assert ht.detect("Rixos Premium Bodrum", province="Muğla", district="Bodrum") == ("resort", True)
    assert ht.detect("Rixos Pera İstanbul", province="İstanbul", district="Beyoğlu") == ("chain", True)
    assert ht.detect("Carina Resort Hotel", room_count=18)[0] != "resort"


def test_chosen_type_wins_over_the_name_and_can_be_left_to_detection():
    h = hotel("Dinç Pansiyon", hotel_type="boutique")
    assert ht.type_of(h) == ("boutique", True)
    assert ht.chosen(h, "") == "boutique" and ht.chosen(h, "uydurma") == "boutique"  # boş ya da tanınmayan değer değiştirmez
    h.hotel_type = ht.chosen(h, "auto")
    assert ht.type_of(h) == ("pension", True)


def test_similarity_prefers_the_same_kind_and_the_same_board():
    small, twin, plain = hotel("Duru Butik Otel"), hotel("Mia Butik Hotel"), hotel("Kale Hotel")
    resort, inclusive = hotel("Arin Resort Bodrum"), hotel("La Blanche Resort - All Inclusive")
    assert ht.similarity(small, twin) == 1.0
    assert ht.similarity(small, twin) > ht.similarity(small, plain) > ht.similarity(small, resort) > ht.similarity(small, inclusive)
    assert ht.similarity(resort, inclusive) == 0.5  # biri yemeği de satıyor
    assert ht.similarity(small, resort) == ht.similarity(resort, small)
