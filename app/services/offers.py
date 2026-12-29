"""Fiyatın kapsamı: rakibin en ucuz fiyatı yalnız oda mı, kahvaltı dahil mi; hangi odası kaça?

Google fiyat takvimi gecede tek fiyat verir, neyin fiyatı olduğunu söylemez. Kapsam haftada bir, otelin satışta olduğu tek bir
gece için Google otel sayfasından okunur (SerpApi, otel başına bir istek) ve rakip fiyatı otelin kendi kapsamına çevrilir.
Bilinmeyen kapsam tahmin edilmez: fiyat olduğu gibi kalır ve ekranda "bilinmiyor" denir.
"""
from __future__ import annotations

import logging
import re
import statistics
from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CATEGORY_LABELS, AppSetting, Hotel, RoomType, utcnow
from app.services import hotel_type
from app.services.market import Obs, category_price_by_hotel, latest_observations

log = logging.getLogger(__name__)

BOARDS = {"room": "yalnız oda", "breakfast": "kahvaltı dahil", "half": "yarım pansiyon", "all": "her şey dahil"}
TTL_DAYS = 7          # kapsam bu kadar günde bir yenilenir
KEEP_DAYS = 60        # yeni okumada bilgi çıkmazsa eskisi bu kadar süre geçerli sayılır
BREAKFAST = 0.25      # kahvaltının oda fiyatına payı: aynı odayı iki türlü satan otel az bulunduğunda kullanılan varsayım
MAX_SHARE = 0.60      # 38 €'luk odaya 39 € kahvaltı ekleyen otel var (canlı deneme): misafirin ödemeyeceği fark tam yansıtılmaz
PRIOR_HOTELS = 5      # varsayım, bu kadar otelden ölçülmüş gibi ağırlık taşır
LOOK_AHEAD = (7, 45)  # örnek gece bu günler arasından seçilir
MIN_SAME = 3          # aynı kapsamda bundan az rakip kalıyorsa farklı kapsam satanlar da kıyasta tutulur
SPARE = 100           # ücretsiz rapor, aylık kotada abonelere en az bu kadar sorgu bırakır


# --------------------------------------------------------------------------- Google yanıtını okuma
def _board(text: str, breakfast: bool) -> str:
    t = text.lower()
    if re.search(r"all[- ]inclusive", t):
        return "all"
    if re.search(r"(half|full)[- ]board|dinner", t):
        return "half"
    return "breakfast" if breakfast or "breakfast" in t else "room"


def _capacity(name: str, guests: int = 2) -> int:
    n = name.lower()
    if re.search(r"quadruple|quad\b|four|dört|family|famil|aile|connect|(2|two) bedroom|2\+2", n):
        return max(4, guests)
    return max(3 if re.search(r"triple|three|üç kişi|uc kisi|2\+1", n) else 2, guests)


def _ladder(rows: list[tuple]) -> list[list]:
    """[[oda adı, kişi, en ucuz iki kişilik odaya oran]]. Oda adları siteden siteye değiştiği için en çok oda gösteren tek site okunur."""
    sites: dict[str, dict[str, tuple[int, float]]] = {}
    for site, name, price, _, _, guests in rows:
        rooms = sites.setdefault(site, {})
        name = next((n for n in rooms if n.lower() == name.lower()), name)  # aynı oda "Grand Room" ve "grand room" diye iki kez yazılıyor
        if name not in rooms or (guests, price) < rooms[name]:
            rooms[name] = (guests, price)
    if not sites:
        return []
    rooms = max(sites.values(), key=lambda r: (len(r), -min(p for _, p in r.values())))
    sized = [(n, _capacity(n, g), p) for n, (g, p) in rooms.items()]
    base = min((p for _, c, p in sized if c == 2), default=min(p for _, _, p in sized))
    return sorted(([n, c, round(p / base, 3)] for n, c, p in sized), key=lambda r: r[2])[:12]


def read(data: dict) -> dict:
    """Google otel sayfası (SerpApi) → {"board", "bb", "rooms": [[oda adı, kişi, en ucuz odaya oran]], "sources"}.

    Otelin "ücretsiz kahvaltı" etiketi kullanılmaz: gerçek örneklerde satış sitelerinin kahvaltısız fiyatlarıyla çelişiyordu.
    "All inclusive available" etiketi kullanılır: siteler her şey dahil fiyatı da "kahvaltı dahil" diye yazıyor (Rixos, Titanic)."""
    rows = []  # (site, oda, fiyat, kapsam, ücretsiz iptal, kişi)
    for src in data.get("featured_prices") or []:
        for room in src.get("rooms") or []:
            name = str(room.get("name") or "").strip()
            for rate in room.get("rates") or [room]:
                price = (rate.get("rate_per_night") or {}).get("extracted_lowest")
                if not price or not name or "combo" in name.lower():
                    continue
                rows.append((src.get("source"), name, float(price), _board(" ".join(rate.get("inclusions") or []), bool(rate.get("breakfast_included"))),
                             bool(rate.get("free_cancellation")), int(rate.get("num_guests") or room.get("num_guests") or 2)))
    listed = [a for g in (data.get("amenities_detailed") or {}).get("groups") or [] for a in g.get("list") or []]
    inclusive = "All inclusive available" in (data.get("amenities") or []) or any(a.get("title") == "All inclusive available" and a.get("available") for a in listed)
    for_two = [r for r in rows if r[5] == 2]
    out: dict = {"board": None, "bb": None, "rooms": [], "sources": len({r[0] for r in rows})}
    if not for_two:
        served = [a for a in listed if a.get("title") == "Breakfast"]
        if inclusive:
            out["board"] = "all"
        elif served and not any(a.get("available") for a in served):
            out["board"] = "room"  # otel hiç kahvaltı vermiyor
        return out
    board = min(for_two, key=lambda r: r[2])[3]
    out["rooms"] = _ladder([r for r in rows if r[3] == board])
    out["board"] = board
    if inclusive and board != "half":  # hem her şey dahil hem yalnız oda satan otelde en ucuz fiyatın kapsamı belirsizdir
        out["board"] = None if board == "room" else "all"
    # Aynı sitede aynı oda hem kahvaltılı hem kahvaltısız satılıyorsa kahvaltının payı doğrudan ölçülür
    plain = {(s, n, c): p for s, n, p, b, c, _ in for_two if b == "room"}
    pairs = [p / plain[s, n, c] - 1 for s, n, p, b, c, _ in for_two if b == "breakfast" and (s, n, c) in plain]
    if pairs:
        out["bb"] = round(statistics.median(pairs), 3)
    return out


# --------------------------------------------------------------------------- saklama
def _values(db: Session, prefix: str, ids: list[int]) -> dict[int, dict | str]:
    keys = {f"{prefix}:{i}": i for i in ids}
    if not keys:
        return {}
    return {keys[k]: v for k, v in db.execute(select(AppSetting.key, AppSetting.value).where(AppSetting.key.in_(keys))) if v}


def profiles(db: Session, ids: list[int]) -> dict[int, dict]:
    return _values(db, "offer", ids)


def chosen(db: Session, hotel_id: int) -> str | None:
    """Otelcinin Ayarlar'da seçtiği kapsam; seçmediyse None (tespit kullanılır)."""
    return _values(db, "board", [hotel_id]).get(hotel_id)


def _put(db: Session, key: str, value) -> None:
    row = db.get(AppSetting, key)
    if row is None:
        db.add(AppSetting(key=key, value=value))
    else:
        row.value, row.updated_at = value, utcnow()


def choose(db: Session, hotel_id: int, value: str) -> None:
    """Formdan gelen seçim: "auto" tespite bırakır; boş ya da tanınmayan değer kaydı değiştirmez."""
    if value == "auto" and chosen(db, hotel_id):
        _put(db, f"board:{hotel_id}", None)
    elif value in BOARDS and value != chosen(db, hotel_id):
        _put(db, f"board:{hotel_id}", value)
    db.flush()


def boards(db: Session, hotels: list[Hotel]) -> dict[int, str]:
    """Kapsamı bilinen oteller: otelcinin seçimi, okunan kapsam, adında "All Inclusive" yazması."""
    ids = [h.id for h in hotels]
    picked, seen, out = _values(db, "board", ids), profiles(db, ids), {}
    for h in hotels:
        found = (seen.get(h.id) or {}).get("board")
        if found == "room" and hotel_type.type_of(h)[0] == "resort":
            found = None  # tatil otelinde kahvaltı yazmaması "yalnız oda" demek değildir; çoğu her şey dahildir
        value = picked.get(h.id) or ("all" if hotel_type.all_inclusive(h.name) else found)
        if value:
            out[h.id] = value
    return out


# --------------------------------------------------------------------------- aynı kapsama çevirme
def breakfast_share(measured: list[float]) -> float:
    """Kahvaltının payı: ölçülen oteller varsayımla harmanlanır, sayıları arttıkça varsayımın ağırlığı düşer."""
    known = [min(MAX_SHARE, max(0.0, m)) for m in measured]
    return (BREAKFAST * PRIOR_HOTELS + sum(known)) / (PRIOR_HOTELS + len(known))


@dataclass
class Match:
    """Rakip fiyatlarının otelin kapsamına çevrilmesi."""
    own: str | None = None
    boards: dict[int, str] = field(default_factory=dict)
    factor: dict[int, float] = field(default_factory=dict)  # yalnız çevrilen rakipler (≠ 1)
    share: float = BREAKFAST
    measured: int = 0      # payın ölçüldüğü otel sayısı

    @property
    def apart(self) -> set[int]:
        """Biri her şey dahil, öbürü değil: fiyat aynı şeyin fiyatı değildir ve farkı ölçülemez."""
        return {i for i, b in self.boards.items() if self.own and (b == "all") != (self.own == "all")}

    def comparable(self, ids: list[int], keep: set[int] = frozenset()) -> list[int]:
        """Kıyasa giren rakipler: farklı kapsam satanlar çıkarılır (otelcinin onayladıkları kalır). Geriye üçten az kalırsa hiçbiri çıkarılmaz."""
        left = [i for i in ids if i not in self.apart or i in keep]
        return left if len(left) >= MIN_SAME else ids

    def note(self, ids: list[int]) -> dict | None:
        """Gerekçede saklanan özet: kaç rakip aynı kapsamda, kaçı çevrildi, kaçı farklı ya da bilinmiyor."""
        if not self.own:
            return None
        return {"own": self.own, "same": sum(1 for i in ids if self.boards.get(i) == self.own), "converted": sum(1 for i in ids if i in self.factor),
                "unknown": sum(1 for i in ids if i not in self.boards),
                "different": sum(1 for i in ids if i in self.boards and self.boards[i] != self.own and i not in self.factor)}


def match(db: Session, hotel: Hotel, others: list[Hotel]) -> Match:
    known = boards(db, [hotel, *others])
    own = known.pop(hotel.id, None)
    if own is None:
        return Match(boards=known)
    every = [v.get("bb") for v in db.execute(select(AppSetting.value).where(AppSetting.key.like("offer:%"))).scalars() if v]
    measured = [m for m in every if m is not None]
    share, seen = breakfast_share(measured), profiles(db, [hotel.id, *(o.id for o in others)])
    m = Match(own, known, share=share, measured=len(measured))
    if own in ("room", "breakfast"):  # yarım pansiyon ve her şey dahilin payı ölçülemiyor: çevrilmez, "farklı kapsam" denir
        for hid, b in known.items():
            if b != own and b in ("room", "breakfast"):
                bb = (seen.get(hid) or {}).get("bb")
                up = 1 + (min(MAX_SHARE, max(0.0, bb)) if bb is not None else share)
                m.factor[hid] = round(up if own == "breakfast" else 1 / up, 4)
    return m


def scaled(prices: dict[int, dict[date, Obs]], factor: dict[int, float]) -> dict[int, dict[date, Obs]]:
    return {h: {d: Obs(round(o.price_eur * factor[h], 2) if o.price_eur else o.price_eur, o.available, o.observed_at) for d, o in v.items()}
            if h in factor else v for h, v in prices.items()}


# --------------------------------------------------------------------------- haftalık okuma
def _sample_night(prices: dict[date, Obs]) -> date | None:
    """Satışta olduğu bilinen, fiyatı olağan bir gece (kapalı geceye istek harcanmaz)."""
    open_ = {d: o.price_eur for d, o in prices.items() if o.price_eur}
    if not open_:
        return None
    usual = statistics.median(open_.values())
    return min(open_, key=lambda d: (abs(open_[d] / usual - 1) > 0.05, d))


def refresh(db: Session, client, hotels: list[Hotel], today: date | None = None, spare: int = 0) -> int:
    """Kapsamı eskimiş otelleri okur; önce hiç okunmamışlar. Aylık kota aşılmaz, yenilemeler aya yayılır. Okunan otel sayısını döndürür."""
    today = today or date.today()
    if client is None:
        return 0
    old = profiles(db, [h.id for h in hotels])
    new = [h for h in hotels if h.source_id and h.id not in old]
    stale = sorted((h for h in hotels if h.source_id and h.id in old and (today - date.fromisoformat(old[h.id]["at"])).days >= TTL_DAYS), key=lambda h: old[h.id]["at"])
    if not new and not stale:
        return 0
    left = client.requests_left() - spare
    days_left = monthrange(today.year, today.month)[1] - today.day + 1
    todo = new[:max(0, left)]
    todo += stale[:max(0, -(-(left - len(todo)) // days_left))]
    prices = category_price_by_hotel(db, [h.id for h in todo], "standard", today + timedelta(days=LOOK_AHEAD[0]), today + timedelta(days=LOOK_AHEAD[1]), today)
    asks = [(h, night) for h in todo if (night := _sample_night(prices.get(h.id, {})))]
    db.commit()  # ağ beklenirken veritabanı kilitli kalmasın
    found: list[tuple[Hotel, dict]] = []
    failed = 0
    for h, night in asks:
        try:
            found.append((h, client.hotel_offers(h.source_id, h.name, night)))
            failed = 0
        except Exception as exc:  # noqa: BLE001 - kapsam yardımcı bilgidir: okunamazsa fiyat taraması ve rapor sürer
            log.warning("Fiyat kapsamı okunamadı: %s", exc)
            failed += 1
            if failed >= 3:
                break  # kaynak yanıt vermiyor: kotayı harcamayı bırak
    for h, got in found:
        was = old.get(h.id) or {}
        keep = was if was.get("seen") and (today - date.fromisoformat(was["seen"])).days <= KEEP_DAYS else {}
        value = {"at": today.isoformat(), "seen": today.isoformat() if got.get("board") else keep.get("seen"),
                 "board": got.get("board") or keep.get("board"), "bb": got["bb"] if got.get("bb") is not None else keep.get("bb"),
                 "rooms": got.get("rooms") or keep.get("rooms") or []}
        _put(db, f"offer:{h.id}", value)
    db.commit()
    return len(found)


# --------------------------------------------------------------------------- odalar
# Oda adı otelden otele başka anlama gelir: gerçek örneklerde "Deluxe" en ucuz odayla aynı fiyattan %61 pahalıya, "Suite" %52-124
# pahalıya kadar değişiyordu. Bu yüzden odalar ada göre değil, kişi sayısına ve otelin kendi içindeki basamağına göre eşleşir.
UPPER, TOP = 1.15, 1.50   # en ucuz iki kişilik odadan bu kadar pahalıysa üst / en üst oda
EDGE = 0.04               # sınıra bu kadar yakın oda, önceki basamağında kalır
LEVELS = ("standard", "deluxe", "suite", "family")  # RoomType.category: temel, üst, en üst, 3-4 kişilik (CATEGORY_LABELS)
MAX_ROOMS = 6


def level(ratio: float, capacity: int, before: str | None = None) -> str:
    if capacity > 2:
        return "family"
    now = "suite" if ratio > TOP else "deluxe" if ratio > UPPER else "standard"
    near = any(abs(ratio - edge) <= EDGE for edge in (UPPER, TOP))
    return before if near and before in LEVELS[:3] and abs(LEVELS.index(before) - LEVELS.index(now)) == 1 else now


def room_ratios(db: Session, hotel: Hotel, start: date, end: date, as_of: date | None = None) -> tuple[RoomType | None, dict[int, float], set[int]]:
    """(en ucuz oda, oda → en ucuz odaya oran, oranı fiyat gözleminden değil haftalık okumadan bilinenler). Oranı bilinmeyen oda sözlükte yoktur."""
    rts = sorted(db.execute(select(RoomType).where(RoomType.hotel_id == hotel.id)).scalars(), key=lambda r: r.id)
    prices: dict[int, dict[date, float]] = {}
    for (rid, d), o in latest_observations(db, [r.id for r in rts], start, end, as_of).items():
        if o.price_eur:
            prices.setdefault(rid, {})[d] = o.price_eur
    if not rts:
        return None, {}, set()
    if not prices:
        base = next((r for r in rts if r.category == "standard"), rts[0])
    else:
        small = [r for r in rts if r.id in prices and _capacity(r.raw_name) == 2] or [r for r in rts if r.id in prices]
        base = min(small, key=lambda r: statistics.median(prices[r.id].values()))
    ratios, read_only = {base.id: 1.0}, set()
    known = {name: ratio for name, _, ratio in (profiles(db, [hotel.id]).get(hotel.id) or {}).get("rooms") or []}
    for r in rts:
        both = set(prices.get(r.id, {})) & set(prices.get(base.id, {}))
        if r.id != base.id and both:
            ratios[r.id] = round(max(1.0, statistics.median(prices[r.id][d] / prices[base.id][d] for d in both)), 3)
        elif r.id != base.id and r.raw_name in known:
            ratios[r.id] = max(1.0, known[r.raw_name])
            read_only.add(r.id)
    return base, ratios, read_only


def sync_rooms(db: Session, hotel: Hotel, today: date | None = None) -> None:
    """Abonenin odaları: haftalık okumada görülen odalar eklenir, basamak fiyata göre yazılır. Otelcinin seçtiği basamak değişmez."""
    today = today or date.today()
    have = {r.raw_name for r in db.execute(select(RoomType).where(RoomType.hotel_id == hotel.id)).scalars()}
    known = {(cap, round(ratio, 2)): name for name, cap, ratio in reversed((profiles(db, [hotel.id]).get(hotel.id) or {}).get("rooms") or [])}
    for (_, ratio), name in sorted(known.items(), key=lambda k: k[0][1])[:MAX_ROOMS + 1]:  # aynı fiyatlı odalardan biri yeter
        if ratio > 1.02 and name not in have:  # en ucuz oda zaten fiyat takvimiyle izleniyor
            db.add(RoomType(hotel_id=hotel.id, raw_name=name, category="other", mapped_by="rule", confidence=0.9, reviewed=False))
    db.flush()
    base, ratios, _ = room_ratios(db, hotel, today, today + timedelta(days=30))
    if len(ratios) < 2:
        return
    for r in db.execute(select(RoomType).where(RoomType.id.in_(ratios), RoomType.reviewed.is_(False), RoomType.mapped_by != "manual")).scalars():
        r.category, r.confidence = "standard" if r.id == base.id else level(ratios[r.id], _capacity(r.raw_name), r.category), 0.9
    db.flush()


def room_table(db: Session, hotel: Hotel, rivals: list[Hotel], start: date, end: date) -> dict | None:
    """Basamak başına önümüzdeki gecelerin ortanca fiyatı ve odanın gerçek adı, otelin kapsamına çevrilmiş. Yalnız bilgi içindir."""
    ids = [hotel.id, *(r.id for r in rivals)]
    m, seen = match(db, hotel, rivals), profiles(db, ids)
    rts = {r.id: r for r in db.execute(select(RoomType).where(RoomType.hotel_id.in_(ids))).scalars()}
    nights: dict[int, list[float]] = {}
    for (rid, _), o in latest_observations(db, list(rts), start, end).items():
        if o.price_eur:
            nights.setdefault(rid, []).append(o.price_eur)
    found: dict[int, list[tuple[str, int, float]]] = {}
    for rid, v in nights.items():
        found.setdefault(rts[rid].hotel_id, []).append((rts[rid].raw_name, _capacity(rts[rid].raw_name), statistics.median(v)))
    fixed = {r.raw_name: r.category for r in rts.values() if r.hotel_id == hotel.id and r.mapped_by == "manual"}

    def cells(hid: int) -> dict[str, dict]:
        rooms = found.get(hid) or []
        if len(rooms) == 1 and (known := (seen.get(hid) or {}).get("rooms")):
            rooms = [(n, c, rooms[0][2] * ratio) for n, c, ratio in known]  # odalar tek tek izlenmiyor: haftalık okumadaki oran
        base = min((p for _, c, p in rooms if c == 2), default=min((p for _, _, p in rooms), default=0))
        out: dict[str, dict] = {}
        for name, cap, price in sorted(rooms, key=lambda r: r[2]):
            at = fixed[name] if hid == hotel.id and fixed.get(name) in LEVELS else level(price / base, cap)
            out.setdefault(at, {"price": price * m.factor.get(hid, 1.0), "name": name})
        return out

    every = {i: cells(i) for i in ids}
    cats = [c for c in LEVELS if any(c in v for v in every.values())]
    if len(cats) < 2:
        return None
    rows = [{"hotel": r, "cells": [every[r.id].get(c) for c in cats]} for r in rivals if every[r.id]]
    mids = [statistics.median(v) if len(v := [r["cells"][i]["price"] for r in rows if r["cells"][i]]) >= 2 else None for i in range(len(cats))]
    return {"cats": [CATEGORY_LABELS[c] for c in cats], "own": [every[hotel.id].get(c) for c in cats], "rows": rows, "mid": mids}
