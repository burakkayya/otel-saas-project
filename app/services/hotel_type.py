"""Otel tipi tespiti. Rakip seçimi tipe göre yapılır: pansiyonun rakibi tatil köyü değildir.

Google otel listesi tip vermez, yıldızı da çoğu küçük otelde boş ya da misafir puanından türetilmiştir. Bu yüzden önce ada
bakılır ("Butik", "Pansiyon", "Apart", "All Inclusive"…), ad söylemiyorsa otel "standart" sayılır ama kesin bilinmiyor denir.
Kaynağın verdiği ya da elle seçilen tip (Hotel.hotel_type) her zaman önce gelir; tespit saklanmaz, her seferinde hesaplanır.
"""
from __future__ import annotations

import re
import unicodedata

from app.services.seasonality import profile_for

LABELS = {"pension": "Pansiyon", "boutique": "Butik otel", "midscale": "Standart otel", "chain": "Zincir otel",
          "resort": "Tatil oteli", "apart": "Apart", "thermal": "Termal otel", "hostel": "Hostel", "camp": "Bungalov, kamp"}

_ALL_INCLUSIVE = re.compile(r"\b(ultra |ultimate )?all incl|\bher ?sey dahil|\bhersey dahil")
_CHAINS = (r"rixos|selectum|hilton|doubletree|hampton|ramada|wyndham|holiday inn|ihg|crowne plaza|intercontinental|marriott|sheraton|courtyard|"
           r"le meridien|radisson|park inn|novotel|ibis|mercure|movenpick|swissotel|best western|hyatt|kempinski|four points|"
           r"labranda|dedeman|anemon|divan|elite world|ramada encore|wyndham grand|tryp|moxy|aloft")
# Sıra önemlidir: "Butik Apart" aparttır, "Resort Hostel" hosteldir
_RULES = [(t, re.compile(rf"\b({p})")) for t, p in (
    ("hostel", r"hostel"),
    ("thermal", r"termal|thermal|kaplica"),
    ("apart", r"apart|villas\b|villalari|tatil evleri|gunluk daire|houses family"),
    ("camp", r"camp|kamp|\w*glamping|bungalo|tiny house"),
    ("pension", r"pansiyon|pension|motel|guest ?house|konukevi|konuk evi|misafirhane|bed breakfast|bed and breakfast"),
    ("boutique", r"butik|boutique|konak\b|konagi|kosku?\b|cave|magara|tas ev|stone house|special c(lass|ategory)|ozel (sinif|kategori)"),
    ("resort", r"resort|tatil koyu|holiday village"),
    ("chain", _CHAINS),
)]
_RESIDENCE = re.compile(r"\b(residence|rezidans|residences)\b")
_BEACH_CHAINS = re.compile(r"\b(rixos|selectum)\b")  # kıyıda tatil oteli, şehirde (Rixos Pera) zincir otel
_COAST = ("summer", "long", "antalya")
_SMALL = 40  # odası bundan az olan "Resort" adlı otel tatil köyü değildir

# Aynı misafirin ikisi arasında seçim yapma yakınlığı (0-1); yazılmayan çift 0,2
_NEAR = {frozenset(k): v for k, v in {
    ("pension", "boutique"): 0.5, ("pension", "apart"): 0.6, ("pension", "hostel"): 0.5, ("pension", "midscale"): 0.5,
    ("pension", "camp"): 0.4, ("boutique", "midscale"): 0.6, ("boutique", "apart"): 0.4, ("boutique", "chain"): 0.4,
    ("midscale", "chain"): 0.8, ("midscale", "apart"): 0.4, ("midscale", "resort"): 0.4, ("midscale", "thermal"): 0.4,
    ("chain", "resort"): 0.5, ("chain", "thermal"): 0.4, ("resort", "thermal"): 0.5}.items()}


def fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.replace("I", "i").replace("İ", "i").lower().replace("ı", "i"))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", s).split())


def all_inclusive(name: str) -> bool:
    return bool(_ALL_INCLUSIVE.search(fold(name)))


def detect(name: str, room_count: int | None = None, star: int | None = None, province: str = "", district: str | None = None) -> tuple[str, bool]:
    """(tip, addan kesin anlaşıldı mı)."""
    n = fold(name)
    if _ALL_INCLUSIVE.search(n):
        return "resort", True
    for kind, rx in _RULES:
        if rx.search(n) and not (kind == "resort" and room_count and room_count < _SMALL):
            return ("resort" if _BEACH_CHAINS.search(n) and profile_for(province, district) in _COAST else kind), True
    if _RESIDENCE.search(n) and not re.search(r"\b(h?otel)\b", n):
        return "apart", True
    if star == 5 and not (room_count and room_count < _SMALL) and profile_for(province, district) in _COAST:
        return "resort", False  # kıyıda beş yıldız çoğunlukla tatil otelidir
    return "midscale", False


def guess(hotel) -> tuple[str, bool]:
    return detect(hotel.name, hotel.room_count, hotel.star_rating, hotel.province, hotel.district)


def type_of(hotel) -> tuple[str, bool]:
    return (hotel.hotel_type, True) if hotel.hotel_type in LABELS else guess(hotel)


def chosen(hotel, value: str) -> str | None:
    """Formdan gelen seçim: "auto" tespite bırakır; tanınmayan ya da boş değer kaydı değiştirmez."""
    return None if value == "auto" else value if value in LABELS else hotel.hotel_type


def label(hotel) -> str:
    return LABELS[type_of(hotel)[0]]


def similarity(a, b) -> float:
    """İki otelin tip yakınlığı (0-1). Tip addan anlaşılamadıysa puan ortaya çekilir; yanlış tahmin rakip elemesin."""
    (ta, sure_a), (tb, sure_b) = type_of(a), type_of(b)
    s = 1.0 if ta == tb else _NEAR.get(frozenset((ta, tb)), 0.2)
    if not (sure_a and sure_b):
        s = (s + 0.5) / 2
    if all_inclusive(a.name) != all_inclusive(b.name):  # biri yemekleri de satıyor: fiyatı aynı şeyin fiyatı değil
        s *= 0.5
    return round(s, 3)
