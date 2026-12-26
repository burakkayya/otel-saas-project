"""Türkiye'nin 81 ili: merkez konum, en yakın havalimanı ve sezon profili.

Kayıt formu bütün illeri kabul eder. Tarama maliyeti ise abone sayısıyla sınırlı kalır: yalnızca abonesi olan
illerle veri kaynağında tanımlı iller taranır (`active_provinces`).
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Hotel
from app.services.providers.demo import DISTRICTS

# il: (enlem, boylam, havalimanı, sezon profili)
PROVINCES: dict[str, tuple[float, float, str, str]] = {
    "Adana": (37.00, 35.32, "COV", "city"), "Adıyaman": (37.76, 38.28, "ADF", "city"),
    "Afyonkarahisar": (38.76, 30.54, "KZR", "thermal"), "Ağrı": (39.72, 43.05, "AJI", "city"),
    "Aksaray": (38.37, 34.03, "NAV", "kapadokya"), "Amasya": (40.65, 35.83, "MZH", "city"),
    "Ankara": (39.92, 32.85, "ANK", "city"), "Antalya": (36.89, 30.70, "AYT", "antalya"),
    "Ardahan": (41.11, 42.70, "KSY", "city"), "Artvin": (41.18, 41.82, "RZV", "blacksea"),
    "Aydın": (37.85, 27.85, "IZM", "long"), "Balıkesir": (39.65, 27.88, "EDO", "summer"),
    "Bartın": (41.63, 32.34, "ONQ", "blacksea"), "Batman": (37.88, 41.13, "BAL", "city"),
    "Bayburt": (40.26, 40.22, "ERZ", "city"), "Bilecik": (40.14, 29.98, "IST", "city"),
    "Bingöl": (38.88, 40.50, "BGG", "city"), "Bitlis": (38.40, 42.11, "MSR", "city"),
    "Bolu": (40.74, 31.61, "ANK", "thermal"), "Burdur": (37.72, 30.29, "ISE", "city"),
    "Bursa": (40.19, 29.06, "IST", "city"), "Çanakkale": (40.15, 26.41, "CKZ", "summer"),
    "Çankırı": (40.60, 33.62, "ANK", "city"), "Çorum": (40.55, 34.95, "MZH", "city"),
    "Denizli": (37.78, 29.09, "DNZ", "thermal"), "Diyarbakır": (37.91, 40.24, "DIY", "city"),
    "Düzce": (40.84, 31.16, "IST", "city"), "Edirne": (41.68, 26.56, "IST", "city"),
    "Elazığ": (38.67, 39.22, "EZS", "city"), "Erzincan": (39.75, 39.49, "ERC", "city"),
    "Erzurum": (39.90, 41.27, "ERZ", "ski"), "Eskişehir": (39.78, 30.52, "ANK", "city"),
    "Gaziantep": (37.06, 37.38, "GZT", "city"), "Giresun": (40.91, 38.39, "OGU", "blacksea"),
    "Gümüşhane": (40.46, 39.48, "TZX", "blacksea"), "Hakkari": (37.58, 43.74, "YKO", "city"),
    "Hatay": (36.20, 36.16, "HTY", "city"), "Iğdır": (39.92, 44.05, "IGD", "city"),
    "Isparta": (37.76, 30.55, "ISE", "city"), "İstanbul": (41.01, 28.98, "IST", "city"),
    "İzmir": (38.42, 27.14, "IZM", "long"), "Kahramanmaraş": (37.58, 36.93, "KCM", "city"),
    "Karabük": (41.20, 32.63, "ONQ", "city"), "Karaman": (37.18, 33.22, "KYA", "city"),
    "Kars": (40.60, 43.10, "KSY", "ski"), "Kastamonu": (41.38, 33.78, "KFS", "blacksea"),
    "Kayseri": (38.73, 35.49, "ASR", "ski"), "Kırıkkale": (39.85, 33.51, "ANK", "city"),
    "Kırklareli": (41.74, 27.22, "IST", "city"), "Kırşehir": (39.15, 34.16, "ASR", "city"),
    "Kilis": (36.72, 37.12, "GZT", "city"), "Kocaeli": (40.77, 29.92, "IST", "city"),
    "Konya": (37.87, 32.48, "KYA", "city"), "Kütahya": (39.42, 29.98, "KZR", "thermal"),
    "Malatya": (38.35, 38.31, "MLX", "city"), "Manisa": (38.61, 27.43, "IZM", "city"),
    "Mardin": (37.31, 40.74, "MQM", "city"), "Mersin": (36.80, 34.63, "COV", "long"),
    "Muğla": (37.21, 28.36, "BJV", "summer"), "Muş": (38.73, 41.49, "MSR", "city"),
    "Nevşehir": (38.62, 34.71, "NAV", "kapadokya"), "Niğde": (37.97, 34.68, "ASR", "city"),
    "Ordu": (40.98, 37.88, "OGU", "blacksea"), "Osmaniye": (37.07, 36.25, "COV", "city"),
    "Rize": (41.02, 40.52, "RZV", "blacksea"), "Sakarya": (40.77, 30.40, "IST", "city"),
    "Samsun": (41.29, 36.33, "SZF", "blacksea"), "Siirt": (37.93, 41.94, "SXZ", "city"),
    "Sinop": (42.03, 35.15, "NOP", "blacksea"), "Sivas": (39.75, 37.02, "VAS", "city"),
    "Şanlıurfa": (37.16, 38.79, "GNY", "city"), "Şırnak": (37.52, 42.46, "NKT", "city"),
    "Tekirdağ": (40.98, 27.51, "IST", "city"), "Tokat": (40.31, 36.55, "TJK", "city"),
    "Trabzon": (41.00, 39.72, "TZX", "blacksea"), "Tunceli": (39.11, 39.55, "EZS", "city"),
    "Uşak": (38.67, 29.41, "KZR", "city"), "Van": (38.49, 43.38, "VAN", "city"),
    "Yalova": (40.65, 29.27, "IST", "thermal"), "Yozgat": (39.82, 34.81, "ASR", "city"),
    "Zonguldak": (41.45, 31.79, "ONQ", "blacksea"),
}
ALL_PROVINCES: tuple[str, ...] = tuple(PROVINCES)

# Canlı taramada il başına sorgulanacak ilçe ve bölgeler; listede olmayan ilde il merkezi ve abonelerin ilçeleri taranır.
SCAN_CITIES: dict[str, list[str]] = {
    "Muğla": ["Bodrum", "Marmaris", "Fethiye", "Dalaman", "Datça", "Köyceğiz", "Milas", "Ortaca"],
    "Antalya": ["Antalya", "Alanya", "Kemer", "Belek", "Side", "Manavgat", "Kaş", "Kalkan"],
    "İzmir": ["İzmir", "Çeşme", "Alaçatı", "Urla", "Foça", "Selçuk"], "Aydın": ["Kuşadası", "Didim", "Aydın"],
    "Nevşehir": ["Göreme", "Ürgüp", "Uçhisar", "Avanos", "Nevşehir"], "Balıkesir": ["Ayvalık", "Edremit", "Erdek", "Balıkesir"],
    "Çanakkale": ["Çanakkale", "Bozcaada", "Ayvacık", "Gökçeada"], "Denizli": ["Pamukkale", "Denizli"],
    "Trabzon": ["Trabzon", "Çaykara", "Akçaabat"], "Bursa": ["Bursa", "Mudanya", "İznik"], "Karabük": ["Safranbolu", "Karabük"],
    "Mersin": ["Mersin", "Erdemli", "Silifke"], "Rize": ["Rize", "Çamlıhemşin"], "Bolu": ["Bolu", "Mudurnu"],
}


def region(province: str) -> tuple[float, float, str, str] | None:
    return PROVINCES.get(province)


def base_provinces() -> tuple[str, ...]:
    """Abonesi olmasa da taranan iller."""
    raw = tuple(p.strip() for p in settings.scan_provinces_raw.split(",") if p.strip() in PROVINCES)
    if raw or settings.is_demo:
        return raw or tuple(DISTRICTS)
    from app.services.providers.live import parse_city_map

    return tuple(parse_city_map(settings.liteapi_cities)) or ("Muğla", "Antalya")


def active_provinces(db: Session) -> list[str]:
    """Taranacak iller: veri kaynağında tanımlı olanlar ve abonesi bulunanlar (Türkçe alfabe sırasıyla)."""
    subs = db.execute(select(Hotel.province).where(Hotel.is_subscriber.is_(True)).distinct()).scalars()
    wanted = set(base_provinces()) | set(subs)
    return [p for p in ALL_PROVINCES if p in wanted]


def scan_cities(province: str) -> list[str]:
    return list(SCAN_CITIES.get(province) or ([province] if province in PROVINCES else []))


def flight_routes(province: str) -> list[tuple[str, str]]:
    """Uçuş talebi vekili için kaynak pazar -> ilin havalimanı rotaları."""
    if province not in PROVINCES:
        return []
    dest = PROVINCES[province][2]
    if dest in ("IST", "ANK", "IZM"):  # büyük şehirler: yurt dışı pazarlar da var
        return [(o, dest) for o in ("LON", "BER", "MOW", "PAR", "AYT")]
    return [(o, dest) for o in ("IST", "ANK", "IZM", "BER")]
