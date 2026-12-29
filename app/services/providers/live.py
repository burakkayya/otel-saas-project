"""Gerçek API istemcileri.

Rakip fiyatı: DataForSEO Google Hotels; arama ilgisi: DataForSEO Google Trends; uçuş fiyatı: SerpApi Google Flights; fiyatın kapsamı (oda, kahvaltı): SerpApi Google Hotels;
konum: Google Places; kur: ECB. Doluluk için otelin kendi iCal takvimi (services/ical.py).
Etkinlik (PredictHQ) istemcisi hazır ama kapalı: PREDICTHQ_ENABLED=true ile açılır.
"""
from __future__ import annotations

import difflib
import json
import logging
import os
import re
import time
import unicodedata
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from typing import Any

import httpx

from app.services.providers.base import (
    EventInfo,
    HotelInfo,
    PlaceInfo,
    ProviderError,
    RateItem,
)
from app.services.regions import PROVINCES, flight_routes, scan_cities

# httpx INFO düzeyinde tam adresi yazar; SerpApi anahtarı adreste gittiği için loglara düşmemeli
logging.getLogger("httpx").setLevel(logging.WARNING)

Recorder = Callable[..., None]
SLOW_TIMEOUT = httpx.Timeout(90.0, connect=10.0)


def _noop(*_a, **_k) -> None:
    return None


def _load_json(path: str | None) -> dict:
    if not path or not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save_json(path: str | None, data: dict) -> None:
    if not path:
        return
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


class _Base:
    provider_key = "base"

    def __init__(self, client: httpx.Client | None = None, recorder: Recorder | None = None, retries: int = 2):
        self._default_client = client is None
        self.client = client or httpx.Client(timeout=httpx.Timeout(20.0, connect=10.0))
        self.record = recorder or _noop
        self.retries = retries

    def _request(self, method: str, url: str, endpoint: str, **kwargs) -> Any:
        last_exc: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                resp = self.client.request(method, url, **kwargs)
                if resp.status_code == 429 or resp.status_code >= 500:
                    raise ProviderError(f"{self.provider_key} {endpoint}: HTTP {resp.status_code}")
                if resp.status_code >= 400:
                    self.record(self.provider_key, endpoint, 1, True)
                    raise ProviderError(f"{self.provider_key} {endpoint}: HTTP {resp.status_code} {resp.text[:200]}")
                self.record(self.provider_key, endpoint, 1, False)
                return resp.json()
            except (httpx.HTTPError, ProviderError) as exc:
                last_exc = exc
                if isinstance(exc, ProviderError) and "HTTP 4" in str(exc) and "429" not in str(exc):
                    raise
                if attempt < self.retries:
                    time.sleep(min(2**attempt * 0.5, 4))
        self.record(self.provider_key, endpoint, 1, True)
        raise ProviderError(re.sub(r"api_key=[^&\s'\"]+", "api_key=***", str(last_exc)))


# --------------------------------------------------------------------------- DataForSEO (Google Hotels)
GOOGLE_ROOM_NAME = "En ucuz oda"  # Google takvimi hangi oda olduğunu söylemez
ID_PREFIX = "google-"


def parse_city_map(raw: str) -> dict[str, list[str]]:
    """'Muğla:Bodrum,Marmaris;Antalya:Kemer' -> {"Muğla": ["Bodrum", "Marmaris"], "Antalya": ["Kemer"]}"""
    out: dict[str, list[str]] = {}
    for part in (raw or "").split(";"):
        if ":" not in part:
            continue
        prov, cities = part.split(":", 1)
        out[prov.strip()] = [c.strip() for c in cities.split(",") if c.strip()]
    return out


def _norm_name(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s).lower().replace("ı", "i"))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", s).split())


def _place(city: str | None, province: str) -> str:
    return province if not city or city == province else f"{city}, {province}"


class _DataForSeo(_Base):
    provider_key = "dataforseo"
    BASE = "https://api.dataforseo.com/v3"

    def __init__(self, login: str, password: str, **kw):
        super().__init__(**kw)
        if not (login and password):
            raise ProviderError("DATAFORSEO_LOGIN / PASSWORD tanımlı değil")
        if self._default_client:
            self.client = httpx.Client(timeout=SLOW_TIMEOUT)
        self.auth = (login, password)

    def _post(self, path: str, endpoint: str, task: dict) -> dict:
        data = self._request("POST", f"{self.BASE}/{path}", endpoint, auth=self.auth, json=[task])
        tasks = data.get("tasks") or []
        if data.get("status_code") != 20000 or not tasks or tasks[0].get("status_code") != 20000:
            msg = (tasks[0].get("status_message") if tasks else None) or data.get("status_message")
            raise ProviderError(f"dataforseo {endpoint}: {msg}")
        return (tasks[0].get("result") or [{}])[0] or {}


class DataForSeoClient(_DataForSeo):
    """Google Hotels: tek fiyat kaynağı. Kalan oda sayısı vermez.

    - list_hotels: ilçe başına tek arama, haftada bir (liste önbellekten okunur).
    - get_rates: otelin fiyat takvimi (tek istek, ~2 ay, gecelik en düşük fiyat). Takvim aralığında olup fiyatı
      olmayan gece fiyatsız (None) satır olarak döner: pazar sıkışıklığı bundan hesaplanır."""

    name = "google_hotels"
    WORKERS = 10
    LISTING_TTL_DAYS = 7

    def __init__(self, login: str, password: str, cache_path: str | None = None,
                 cities: dict[str, list[str]] | None = None, max_per_city: int = 40, horizon_days: int = 60, **kw):
        super().__init__(login, password, **kw)
        self.cache_path = cache_path
        self.cities = cities  # boşsa il başına varsayılan ilçeler (regions.scan_cities)
        self.extra_cities: dict[str, list[str]] = {}
        self.max_per_city = max_per_city
        self.horizon_days = horizon_days
        self._ids: dict[str, str | None] = _load_json(cache_path)
        self.listing_path = cache_path.replace(".json", "_liste.json") if cache_path else None
        self._listings: dict[str, dict] = _load_json(self.listing_path)
        self._cal: dict[str, dict[date, float]] = {}

    def add_city(self, province: str, city: str | None) -> None:
        """Varsayılan listede olmayan ilçeyi (abonenin ilçesi) taramaya ekler; elle verilen harita değiştirilmez."""
        if not self.cities and city and city not in scan_cities(province) + self.extra_cities.get(province, []):
            self.extra_cities.setdefault(province, []).append(city)

    def _search(self, keyword: str, check_in: date, depth: int) -> list[dict]:
        res = self._post("business_data/google/hotel_searches/live", "hotel_searches", {
            "keyword": keyword, "location_code": 2792, "language_code": "en",
            "check_in": check_in.isoformat(), "check_out": (check_in + timedelta(days=1)).isoformat(),
            "currency": "EUR", "adults": 2, "depth": depth})
        return res.get("items") or []

    @staticmethod
    def _items(raw: list[dict], night: date) -> list[dict]:
        """Google arama sonucu -> saklanan sade otel kaydı (kimliği ya da adı olmayan satır atlanır)."""
        items = []
        for it in raw:
            gid, title = it.get("hotel_identifier"), str(it.get("title") or "").strip()
            if not gid or not title:
                continue
            loc = it.get("location") or {}
            try:
                stars = int(float(it.get("stars") or 0)) or None
            except (TypeError, ValueError):
                stars = None
            items.append({"id": gid, "title": title, "lat": loc.get("latitude"), "lng": loc.get("longitude"), "stars": stars,
                          "price": (it.get("prices") or {}).get("price") or None, "night": night.isoformat()})
        return items

    @staticmethod
    def _info(it: dict, province: str, city: str, fresh: bool = True) -> HotelInfo:
        return HotelInfo(
            source_id=f"{ID_PREFIX}{it['id']}", name=it["title"], province=province, district=city,
            lat=it["lat"], lng=it["lng"], star_rating=it["stars"], hint_price=it["price"] if fresh else None,
            hint_date=date.fromisoformat(it["night"]) if fresh and it["price"] else None)

    @staticmethod
    def _near(province: str, items: list[dict]) -> list[dict]:
        """Aynı adlı yer başka ilde de olabilir (Beyoğlu: İstanbul ve Maraş): il merkezinden 200 km'den uzak sonuç atılır."""
        from app.services.compset import haversine_km
        from app.services.regions import region

        lat, lng = region(province)[:2]
        return [i for i in items if i["lat"] is None or haversine_km(lat, lng, i["lat"], i["lng"]) <= 200]

    def search_hotels(self, name: str, province: str, district: str) -> list[HotelInfo]:
        """Ada göre arama: önce ilçeyle, sonuç çıkmazsa il adıyla (Google fazla ayrıntılı sorguda boş dönebiliyor)."""
        night = date.today() + timedelta(days=14)
        for place in dict.fromkeys((district or province, province)):
            if items := self._near(province, self._items(self._search(f"{name} {place}", night, 18), night)):
                return [self._info(it, province, district) for it in items]
        return []

    def list_city(self, province: str, city: str) -> list[HotelInfo]:
        """Tek ilçenin otelleri; il taramasıyla aynı haftalık önbelleği kullanır."""
        items, fresh = self._listing(province, city)
        return [self._info(it, province, city, fresh) for it in items]

    def _listing(self, province: str, city: str) -> tuple[list[dict], bool]:
        """(oteller, bugün mü çekildi). Otel listesi günden güne değişmez; haftalık yenileme maliyeti düşürür."""
        key, today = f"{province}/{city}", date.today()
        hit = self._listings.get(key)
        if hit and hit.get("depth") == self.max_per_city and (today - date.fromisoformat(hit["at"])).days < self.LISTING_TTL_DAYS:
            return hit["items"], hit["at"] == today.isoformat()  # bugün alınan listenin fiyatı bugün de geçerlidir
        night = today + timedelta(days=14)
        items = self._near(province, self._items(self._search(f"hotels in {_place(city, province)}", night, self.max_per_city), night))
        if items:  # boş sonuç bir hafta saklanmaz, yarın yeniden aranır
            self._listings[key] = {"at": today.isoformat(), "depth": self.max_per_city, "items": items}
            _save_json(self.listing_path, self._listings)
        return items, True

    def list_hotels(self, province: str) -> list[HotelInfo]:
        cities = (self.cities.get(province, []) if self.cities
                  else scan_cities(province) + self.extra_cities.get(province, []))
        out: dict[str, HotelInfo] = {}
        failed: list[ProviderError] = []
        for city in cities:
            try:
                items, fresh = self._listing(province, city)
            except ProviderError as exc:
                failed.append(exc)
                continue
            for it in items:
                out.setdefault(it["id"], self._info(it, province, city, fresh))
        if failed and len(failed) == len(cities):
            raise failed[0]
        return list(out.values())

    def find_hotel(self, info: HotelInfo, check_in: date) -> str | None:
        """Ad benzerliği ≥0,8 ya da (≥0,5 ve 400 m içinde) olan en benzer Google sonucu."""
        if info.source_id.startswith(ID_PREFIX):
            return info.source_id[len(ID_PREFIX):]
        if info.source_id in self._ids:
            return self._ids[info.source_id]
        best, best_score = None, 0.0
        for it in self._search(f"{info.name} {info.district or info.province}", check_in, 18):
            sim = difflib.SequenceMatcher(None, _norm_name(info.name), _norm_name(it.get("title") or "")).ratio()
            loc = it.get("location") or {}
            near = False
            if info.lat is not None and loc.get("latitude") is not None:
                from app.services.compset import haversine_km

                near = haversine_km(info.lat, info.lng, float(loc["latitude"]), float(loc["longitude"])) <= 0.4
            if (sim >= 0.8 or (sim >= 0.5 and near)) and sim > best_score:
                best, best_score = it.get("hotel_identifier"), sim
        self._ids[info.source_id] = best
        _save_json(self.cache_path, self._ids)
        return best

    def calendar(self, gid: str, start: date, days: int) -> dict[date, float]:
        rng = "month" if days <= 31 else "three_months"
        start = max(start, datetime.now(timezone.utc).date())  # Google saatiyle "bugünden önce olamaz": Türkiye'de gece 00-03 arası bir gün ileridir
        res = self._post("business_data/google/hotel_info/live/advanced", "hotel_info", {
            "hotel_identifier": gid, "location_code": 2792, "language_code": "en",
            "check_in": start.isoformat(), "check_out": (start + timedelta(days=1)).isoformat(),
            "currency": "EUR", "adults": 2, "load_prices_by_dates": True, "prices_date_range": rng})
        out: dict[date, float] = {}
        for row in (res.get("prices") or {}).get("prices_by_dates") or res.get("prices_by_dates") or []:
            try:
                if str(row.get("currency") or "EUR").upper() == "EUR" and row.get("price"):
                    out[date.fromisoformat(str(row["check_in_date"])[:10])] = float(row["price"])
            except (KeyError, TypeError, ValueError):
                continue
        return out

    def _load(self, hotel: HotelInfo | str, start: date) -> None:
        sid = hotel if isinstance(hotel, str) else hotel.source_id
        if sid in self._cal:
            return
        cal: dict[date, float] = {}
        try:
            if isinstance(hotel, HotelInfo):
                gid = self.find_hotel(hotel, start + timedelta(days=7))
            else:
                gid = sid[len(ID_PREFIX):] if sid.startswith(ID_PREFIX) else self._ids.get(sid)
            if gid:
                cal = self.calendar(gid, start, self.horizon_days)
        except ProviderError:
            pass  # bir otelin verisi alınamazsa diğerleri etkilenmez
        self._cal[sid] = cal

    def prefetch(self, hotels: list[HotelInfo | str], observed: date) -> None:
        """Takvimleri paralel çeker (25 otel birkaç on saniyede)."""
        with ThreadPoolExecutor(max_workers=self.WORKERS) as pool:
            list(pool.map(lambda h: self._load(h, observed), hotels))

    def get_rates(self, hotel: HotelInfo | str, stay_date: date, observed: date) -> list[RateItem]:
        self._load(hotel, observed)
        cal = self._cal.get(hotel if isinstance(hotel, str) else hotel.source_id) or {}
        if not cal or not (min(cal) <= stay_date <= max(cal)):
            return []
        price = cal.get(stay_date)
        return [RateItem(GOOGLE_ROOM_NAME, round(price, 2) if price else None, "EUR", None)]


# --------------------------------------------------------------------------- DataForSEO (Google Trends)
def yearly_score(weeks: list[float]) -> float | None:
    """Son dört tam haftanın arama ilgisi, önceki iki yılın AYNI haftalarına göre. Fark yok = 50, +%20 = 60; 5..95.

    Mevsim böylece sadeleşir: aralıkta Bodrum aramalarının azalması düşük talep değil, her yılki düzendir."""
    if len(weeks) < 57:
        return None
    now = sum(weeks[-5:-1]) / 4  # son hafta henüz bitmemiş olabilir
    past = [sum(weeks[-5 - 52 * y:-1 - 52 * y]) / 4 for y in (1, 2) if len(weeks) >= 5 + 52 * y]
    base = sum(past) / len(past)
    if base < 2:  # çok az aranan terimde oran anlamsızdır
        return None
    return round(max(5.0, min(95.0, 50 + 50 * (now / base - 1))), 1)


class GoogleTrendsClient(_DataForSeo):
    """Bölgesel arama ilgisi: kaynak pazarlardan "<il> hotel" aramaları, geçen yılların aynı haftalarına göre. Haftada bir çekilir."""

    name = "google_trends"
    # (ülke kodu, dil, arama terimi)
    MARKETS = ((2792, "tr", "{p} otel"), (2276, "de", "{p} hotel"), (2826, "en", "{p} hotel"),
               (2616, "pl", "{p} hotel"), (2528, "nl", "{p} hotel"))
    TTL_DAYS = 7
    # Yurt dışından aranan ad il adından farklı olan yerler; diğerlerinde il adı
    DESTINATIONS = {"Muğla": "Bodrum", "Nevşehir": "Cappadocia", "Aydın": "Kusadasi", "Denizli": "Pamukkale"}

    def __init__(self, login: str, password: str, cache_path: str | None = None, **kw):
        super().__init__(login, password, **kw)
        self.cache_path = cache_path
        self._cache: dict = _load_json(cache_path)

    def search_index(self, province: str) -> float | None:
        hit = self._cache.get(province)
        if hit and (date.today() - date.fromisoformat(hit["at"])).days < self.TTL_DAYS:
            return hit["score"]
        scores = []
        for loc, lang, term in self.MARKETS:
            try:
                res = self._post("keywords_data/google_trends/explore/live", "google_trends", {
                    "keywords": [term.format(p=self.DESTINATIONS.get(province, province))], "location_code": loc, "language_code": lang,
                    "time_range": "past_5_years"})
            except ProviderError:
                continue
            graph = next((i for i in res.get("items") or [] if i.get("type") == "google_trends_graph"), {})
            values = [float(d["values"][0]) for d in graph.get("data") or []
                      if not d.get("missing_data") and d.get("values") and d["values"][0] is not None]
            s = yearly_score(values)
            if s is not None:
                scores.append(s)
        score = round(sum(scores) / len(scores), 1) if scores else None
        if score is not None:
            self._cache[province] = {"at": date.today().isoformat(), "score": score}
            _save_json(self.cache_path, self._cache)
        return score


# --------------------------------------------------------------------------- SerpApi (Google Flights, Google Hotels)
AIRPORTS = {"LON": "LHR,LGW,STN", "MOW": "SVO,VKO,DME", "PAR": "CDG,ORY", "IST": "IST,SAW", "ANK": "ESB", "IZM": "ADB"}


class SerpBudget:
    """Aylık SerpApi sorgu sayacı. Dosyada durur; her kullanımda yeniden okunur (web ve zamanlayıcı aynı kotayı harcar)."""

    def __init__(self, path: str | None, monthly_limit: int):
        self.path, self.limit, self._used = path, monthly_limit, {}

    def left(self) -> int:
        self._used = _load_json(self.path) if self.path else self._used
        return max(0, self.limit - self._used.get(date.today().strftime("%Y-%m"), 0))

    def spend(self) -> None:
        month = date.today().strftime("%Y-%m")
        self.left()
        self._used = {month: self._used.get(month, 0) + 1}
        _save_json(self.path, self._used)


class SerpApiHotelsClient(_Base):
    """Google otel sayfası: tek gece için site site oda adı, fiyat ve kahvaltının dahil olup olmadığı."""

    provider_key = "serpapi"
    RESERVE = 40  # uçuş sorgularına ayrılan pay

    def __init__(self, api_key: str, budget: SerpBudget, **kw):
        super().__init__(**kw)
        if not api_key:
            raise ProviderError("SERPAPI_KEY tanımlı değil")
        if self._default_client:
            self.client = httpx.Client(timeout=SLOW_TIMEOUT)
        self.api_key, self.budget = api_key, budget

    def requests_left(self) -> int:
        return self.budget.left() - self.RESERVE

    def hotel_offers(self, source_id: str, name: str, night: date) -> dict:
        from app.services.offers import read

        if not source_id.startswith(ID_PREFIX):
            return {}
        self.budget.spend()
        return read(self._request("GET", SerpApiFlightsClient.URL, "google_hotels", params={
            "engine": "google_hotels", "api_key": self.api_key, "q": name, "property_token": source_id[len(ID_PREFIX):],
            "check_in_date": night.isoformat(), "check_out_date": (night + timedelta(days=1)).isoformat(),
            "adults": 2, "currency": "EUR", "gl": "tr", "hl": "en"}))


class SerpApiFlightsClient(_Base):
    """Uçuş fiyat baskısı: ilin ana rotasında 2/4/6/8 hafta sonrasının en ucuz bileti, o rotanın olağan aralığına göre.

    Skor = 50 + 100 × (en düşük / olağan orta − 1), 5..95. Haftada bir; aylık istek tavanı aşılmaz."""

    provider_key = "serpapi"
    name = "serpapi"
    URL = "https://serpapi.com/search"
    SAMPLE_DAYS = (14, 28, 42, 56)
    NEAR_DAYS = 7
    TTL_DAYS = 7

    def __init__(self, api_key: str, cache_path: str | None = None, monthly_limit: int = 240, budget: SerpBudget | None = None, **kw):
        super().__init__(**kw)
        if not api_key:
            raise ProviderError("SERPAPI_KEY tanımlı değil")
        if self._default_client:
            self.client = httpx.Client(timeout=SLOW_TIMEOUT)
        self.api_key = api_key
        self.cache_path = cache_path
        self.budget = budget or SerpBudget(None, monthly_limit)
        self._cache: dict = _load_json(cache_path)

    def _sample(self, origin: str, dest: str, day: date) -> float | None:
        self.budget.spend()
        data = self._request("GET", self.URL, "google_flights", params={
            "engine": "google_flights", "api_key": self.api_key, "type": 2,
            "departure_id": AIRPORTS.get(origin, origin), "arrival_id": AIRPORTS.get(dest, dest),
            "outbound_date": day.isoformat(), "currency": "EUR"})
        info = data.get("price_insights") or {}
        low, rng = info.get("lowest_price"), info.get("typical_price_range") or []
        if not low or len(rng) != 2 or sum(rng) <= 0:
            return None
        return round(max(5.0, min(95.0, 50 + 100 * (float(low) / (sum(rng) / 2) - 1))), 1)

    def _samples(self, province: str) -> dict[date, float]:
        hit = self._cache.get(province)
        if hit and (date.today() - date.fromisoformat(hit["at"])).days < self.TTL_DAYS:
            return {date.fromisoformat(d): v for d, v in hit["samples"].items()}
        routes = flight_routes(province)
        if not routes or not self.budget.left():
            return {}
        origin, dest = routes[0]
        out: dict[date, float] = {}
        ok = False
        for ahead in self.SAMPLE_DAYS:
            if not self.budget.left():
                break
            day = date.today() + timedelta(days=ahead)
            try:
                score = self._sample(origin, dest, day)
                ok = True
            except ProviderError:
                continue
            if score is not None:
                out[day] = score
        if ok:
            self._cache[province] = {"at": date.today().isoformat(),
                                     "samples": {d.isoformat(): v for d, v in out.items()}}
        _save_json(self.cache_path, self._cache)
        return out

    def flight_index(self, province: str, dates: list[date]) -> dict[date, float]:
        samples = self._samples(province)
        out = {}
        for d in dates:
            near = min(samples, key=lambda s: abs((s - d).days), default=None)
            if near is not None and abs((near - d).days) <= self.NEAR_DAYS:
                out[d] = samples[near]
        return out


class LiveDemand:
    """Arama ilgisi (Trends) + uçuş fiyat baskısı (SerpApi). İkisi de yoksa nötr (50)."""

    name = "live_demand"

    def __init__(self, trends: GoogleTrendsClient | None = None, flights: SerpApiFlightsClient | None = None):
        self.trends, self.flights = trends, flights

    def flight_search_index(self, province: str, dates: list[date]) -> dict[date, float]:
        search = self.trends.search_index(province) if self.trends else None
        fares = self.flights.flight_index(province, dates) if self.flights else {}
        out = {}
        for d in dates:
            parts = [v for v in (search, fares.get(d)) if v is not None]
            out[d] = round(sum(parts) / len(parts), 1) if parts else 50.0
        return out

    def events(self, province: str, start: date, end: date) -> list[EventInfo]:
        return []


# --------------------------------------------------------------------------- PredictHQ
class PredictHQClient(_Base):
    provider_key = "predicthq"
    name = "predicthq"
    CENTERS = {"Muğla": (37.0, 28.2, "80km"), "Antalya": (36.88, 30.7, "90km")}
    CATEGORIES = "concerts,conferences,expos,festivals,performing-arts,sports,community,public-holidays,school-holidays"

    def __init__(self, token: str, **kw):
        super().__init__(**kw)
        if not token:
            raise ProviderError("PREDICTHQ_TOKEN tanımlı değil")
        self.headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}

    def events(self, province: str, start: date, end: date) -> list[EventInfo]:
        if province not in self.CENTERS and province not in PROVINCES:
            return []
        lat, lng, radius = self.CENTERS.get(province) or (*PROVINCES[province][:2], "60km")
        out: list[EventInfo] = []
        url = "https://api.predicthq.com/v1/events/"
        params: dict | None = {
            "within": f"{radius}@{lat},{lng}",
            "active.gte": start.isoformat(), "active.lte": end.isoformat(),
            "category": self.CATEGORIES, "limit": 200, "sort": "start",
            # Muğla çemberi Rodos'u (Yunanistan) da kapsıyor: yalnızca Türkiye'deki etkinlikler
            "country": "TR",
        }
        pages = 0
        while url and pages < 10:
            data = self._request("GET", url, "events", headers=self.headers, params=params)
            for ev in data.get("results", []):
                try:
                    s = date.fromisoformat(ev["start"][:10])
                    e = date.fromisoformat((ev.get("end") or ev["start"])[:10])
                except (KeyError, ValueError):
                    continue
                # Genel önem sırası: local_rank küçük yerel maçları bile 70+ yapıp talebi şişiriyordu
                rank = ev.get("rank") if ev.get("rank") is not None else 50
                out.append(EventInfo(
                    external_id=f"phq-{ev.get('id')}", name=ev.get("title", "Etkinlik"),
                    category=ev.get("category", "other"), start_date=s, end_date=e,
                    impact=int(min(100, rank if isinstance(rank, (int, float)) else 50)),
                ))
            url = data.get("next")
            params = None
            pages += 1
        return out

    def flight_search_index(self, province: str, dates: list[date]) -> dict[date, float]:  # pragma: no cover
        return {}


# --------------------------------------------------------------------------- Google Places
class GooglePlacesClient(_Base):
    provider_key = "google_places"
    name = "google_places"

    def __init__(self, api_key: str, **kw):
        super().__init__(**kw)
        if not api_key:
            raise ProviderError("GOOGLE_MAPS_KEY tanımlı değil")
        self.api_key = api_key

    def lookup(self, name: str, address: str | None, province: str, district: str | None) -> PlaceInfo:
        data = self._request(
            "POST", "https://places.googleapis.com/v1/places:searchText", "searchText",
            headers={
                "X-Goog-Api-Key": self.api_key,
                "X-Goog-FieldMask": "places.id,places.location,places.types,places.rating,places.formattedAddress",
            },
            json={"textQuery": f"{name} {address or ''} {district or ''} {province} Türkiye", "languageCode": "tr"},
        )
        places = data.get("places") or []
        if not places:
            return PlaceInfo(None, None, None)
        p = places[0]
        loc = p.get("location") or {}
        return PlaceInfo(p.get("id"), loc.get("latitude"), loc.get("longitude"), p.get("types") or [],
                         p.get("rating"), p.get("formattedAddress"))


# --------------------------------------------------------------------------- ECB (anahtarsız kur)
class EcbFxClient(_Base):
    """Avrupa Merkez Bankası günlük referans kurları (anahtar gerektirmez). FX_API_KEY yoksa kullanılır."""

    provider_key = "ecb"
    name = "ecb"
    URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"

    def rates(self, day: date) -> dict[str, float]:
        import re as _re

        resp = self.client.get(self.URL)
        if resp.status_code != 200:
            self.record(self.provider_key, "daily", 1, True)
            raise ProviderError(f"ecb: HTTP {resp.status_code}")
        self.record(self.provider_key, "daily", 1, False)
        rates = {m.group(1): float(m.group(2)) for m in _re.finditer(r"currency='([A-Z]{3})' rate='([0-9.]+)'", resp.text)}
        if "TRY" not in rates:
            raise ProviderError("ecb: TRY kuru bulunamadı")
        rates["EUR"] = 1.0
        return rates


# --------------------------------------------------------------------------- canlı modda eksik bileşenler
class MissingRates:
    """Canlı modda DataForSEO hesabı yoksa sahte veri üretmek yerine açık hata verir."""

    name = "missing"

    def list_hotels(self, province):
        raise ProviderError("DATAFORSEO_LOGIN / PASSWORD tanımlı değil: canlı modda otel fiyat verisi çekilemez.")

    def get_rates(self, hotel, stay_date, observed):
        raise ProviderError("DATAFORSEO_LOGIN / PASSWORD tanımlı değil: canlı modda otel fiyat verisi çekilemez.")


class NeutralDemand:
    """Uçuş/etkinlik kaynağı yoksa nötr değer döndürür (50 puan, etkinlik yok); demo veri KULLANILMAZ."""

    name = "neutral"

    def flight_search_index(self, province, dates):
        return {d: 50.0 for d in dates}

    def events(self, province, start, end):
        return []


class NullPlaces:
    name = "none"

    def lookup(self, name, address, province, district):
        from app.services.providers.base import PlaceInfo

        return PlaceInfo(None, None, None)
