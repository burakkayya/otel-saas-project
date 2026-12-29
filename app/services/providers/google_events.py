"""Şehrin yaklaşan etkinlikleri: SerpApi üzerinden Google araması.

Google'ın ayrı etkinlik sayfası Ağustos-Eylül 2026'da kapandı; SerpApi `google_events` ve DataForSEO `google/events`
uç noktaları bu yüzden boş dönüyor. Etkinlikler artık olağan aramanın içinde: etkinlik kutusu (`events_results`) ve
fuar/festival takvimi sayfalarının özet metinleri. İl başına haftada QUERIES sorgu; sonuç veritabanında durur
(demand.refresh_events), ildeki bütün oteller aynı listeyi kullanır.

Webden okunan etkinlik kesin bilgi değildir: etkisi BIG'i geçmez. "Özel gece" eşiğinin (own_sales.SPECIAL_EVENT)
altında kaldığı için tek başına indirimi durduramaz; fiyatı asıl rakiplerin hareketi belirler."""
from __future__ import annotations

import re
from datetime import date, timedelta

import httpx

from app.services.hotel_type import fold
from app.services.providers.base import EventInfo, ProviderError
from app.services.providers.live import SLOW_TIMEOUT, SerpApiFlightsClient, SerpBudget, _Base
from app.services.regions import PROVINCES, scan_cities

BIG, SMALL = 45, 15   # büyük etkinlik (adı gerekçede geçer) ve konser gibi olağan etkinlik
LONGEST = 14          # gün; daha uzunu etkinlik değil sergi ya da kampanyadır
METROPOLIS = {"İstanbul", "Ankara", "İzmir"}  # tek konser otel talebini oynatmaz
_EN = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")
_TR = ("ocak", "subat", "mart", "nisan", "mayis", "haziran", "temmuz", "agustos", "eylul", "ekim", "kasim", "aralik")
MONTHS = {n[:3]: i % 12 + 1 for i, n in enumerate(_EN + _TR)}
_MON = r"([A-Za-zÇĞİÖŞÜçğıöşü]{3,9})\.?"
_YEAR = r"(?:,?\s*(20\d\d))?"
_DASH = r"\s*[-–—]\s*"
_RANGES = (
    ("dmy-dmy", re.compile(rf"(?<!\d)(\d\d)\.(\d\d)\.(20\d\d){_DASH}(\d\d)\.(\d\d)\.(20\d\d)")),
    ("dm-dm", re.compile(rf"(?<![\d.])(\d{{1,2}})\s+{_MON}{_YEAR}{_DASH}(\d{{1,2}})\s+{_MON}{_YEAR}")),
    ("d-dm", re.compile(rf"(?<![\d.])(\d{{1,2}}){_DASH}(\d{{1,2}})\s+{_MON}{_YEAR}")),
)
_KINDS = (("expos", r"\b(fuar|fuari|fuarlar|fuarlari|expo|fair|exhibition)\b"), ("festivals", r"\b(festival\w*|senlig\w*|senlik\w*|karnaval\w*|fest)\b"),
          ("conferences", r"\b(kongre\w*|congress|zirve\w*|summit|sempozyum\w*|konferans\w*|conference)\b"),
          ("sports", r"\b(maraton\w*|marathon|sampiyona\w*|championship|grand prix|turnuva\w*|tournament|triatlon|ironman|ralli|rally)\b"))
_CONCERT = re.compile(r"\b(konser\w*|concert\w*|orkestra\w*|orchestra|tour|turne)\b")
_HALL = re.compile(r"\b(arena|stad\w*|stadium|acik ?hava\w*|antik tiyatro\w*|expo center|spor salonu)\b")
_MATCH = re.compile(r"\s(?:[-–—]|vs\.?)\s")
_GUESS = re.compile(r"\b(tahmin\w*|kesin degil|iptal\w*|ertelen\w*|cancel\w*|postpon\w*)\b")
_LISTING = re.compile(r"\b(takvim\w*|calendar|liste\w*|bilet\w*|etkinlikleri|festivalleri|fuarlari|kongreleri|tum|yaklasan)\b")
_PLAIN = {"ve", "ile", "the", "in", "of", "yerel", "ulusal", "uluslararasi", "geleneksel", "etkinlik", "etkinlikler", "etkinlikleri", "events"}
_DATED = re.compile(r"\b\d{1,2}\s*[-–]?\s*\d{0,2}\s+(" + "|".join(_TR) + r")\b")


def kind(text: str) -> str | None:
    """Metinde fuar, festival, kongre ya da büyük spor organizasyonu geçiyorsa türü."""
    t = fold(text)
    return next((k for k, pattern in _KINDS if re.search(pattern, t)), None)


def _month(word: str) -> int | None:
    w = fold(word)
    return MONTHS.get(w[:3]) if w in _EN + _TR or len(w) == 3 else None


def _day(day: str, month: int | None, year: int) -> date | None:
    try:
        return date(year, month, int(day)) if month else None
    except ValueError:
        return None


def box_dates(value, today: date) -> tuple[date, date] | None:
    """Etkinlik kutusunun yılsız tarihi: "Jan 16", "Sat, Jan 2, 21:00", "Jan 30 – Feb 2", "Jan 16 – 18", "2 Oca". Okunamazsa None."""
    text = str((value.get("start_date") or value.get("when") or "") if isinstance(value, dict) else value or "")
    found: list[tuple[int, int]] = []
    for m in re.finditer(rf"{_MON}\s+(\d{{1,2}})(?![\d:])|(?<![\d:])(\d{{1,2}})\s+{_MON}", text):
        month, day = (_month(m[1]), m[2]) if m[1] else (_month(m[4]), m[3])
        if month:
            found.append((month, int(day)))
    if not found:
        return None
    if len(found) == 1 and (m := re.search(rf"\d{{1,2}}{_DASH}(\d{{1,2}})(?![\d:])", text)):
        found.append((found[0][0], int(m[1])))
    year = today.year
    start = _day(str(found[0][1]), found[0][0], year)
    if start and start < today - timedelta(days=60):
        start = _day(str(found[0][1]), found[0][0], year + 1)
    if start is None:
        return None
    end = _day(str(found[-1][1]), found[-1][0], start.year + (found[-1][0] < start.month)) if len(found) > 1 else start
    return (start, end) if end and 0 <= (end - start).days <= LONGEST else (start, start)


def _clean(text: str) -> str:
    text = re.sub(r"^[\s.,;:·|()\-–—>»]+|[\s,;:·|(\-–—]+$", "", text)
    return re.sub(r"\s+", " ", text).strip(" .")


def _specific(name: str, places: list[str]) -> bool:
    """"Muğla Festival ve Etkinlik" bir ad değildir: tür, yer ve genel sözler çıkınca geriye bir şey kalmalı."""
    skip = _PLAIN | {w for p in places for w in fold(p).split()}
    return any(len(w) >= 3 and not w.isdigit() and w not in skip and not kind(w) for w in fold(name).split())


def _name(before: str, after: str, places: list[str]) -> str | None:
    """Tarihin hemen yanındaki, türünü söyleyen etkinlik adı: önce sonrası ("8–11 Nisan, X Fuarı"), değilse öncesi ("X Festivali, 12-14 Mart")."""
    after = re.split(r"\s;|\s·|\.\s|\.\.\.|…| tarih|, (?=\d)", after.lstrip(" ,:·)"), maxsplit=1)[0].split(", ")
    before = re.split(r"\s;\s|\s·\s(?=.*\w)|(?<=[a-zçğıöşü\d]{3})\.\s|\.\.\.|…|:\s|\)\s*,\s*", before.rstrip(" ,.:·;(|"))[-1]
    for part in (*(", ".join(after[:n]) for n in (1, 2, 3)), before):
        name = re.sub(r" (ve|ile) \d*$", "", _clean(re.sub(r"\b20\d\d\b", "", part)))
        if (8 <= len(name) <= 70 and kind(name) and len(name.split()) >= 2 and _specific(name, places)
                and not _DATED.search(fold(name)) and not re.search(r"\b(takvim\w*|bilet\w*|merkez\w*|center|tarih\w*|isletme)\b", fold(name))):
            return name
    return None


def read_page(title: str, snippet: str, places: list[str]) -> list[tuple[str, date, date]]:
    """Arama sonucunun metnindeki birden çok gün süren etkinlikler. Belirsiz olan okunmaz: yılı yazmayan, "tahmini"
    denen, adı ya da şehri anlaşılmayan (ülke geneli listeler) satır atlanır."""
    out = []
    if _GUESS.search(fold(f"{title} {snippet}")):
        return out
    wanted = [fold(p) for p in places]
    local = any(re.search(rf"\b{p}", fold(title)) for p in wanted)
    years = set(re.findall(r"\b20\d\d\b", f"{title} {snippet}"))
    only = years.pop() if len(years) == 1 else None
    for text in (title, snippet):
        for form, pattern in _RANGES:
            for m in pattern.finditer(text):
                g = m.groups()
                if form == "dmy-dmy":
                    start, end = _day(g[0], int(g[1]), int(g[2])), _day(g[3], int(g[4]), int(g[5]))
                else:
                    year = g[-1] or (g[2] if form == "dm-dm" else None) or only
                    if not year:
                        continue
                    if form == "dm-dm":
                        end = _day(g[3], _month(g[4]), int(year))
                        start = _day(g[0], _month(g[1]), int(g[2] or year))
                        if start and end and start > end and not g[2]:
                            start = _day(g[0], _month(g[1]), int(year) - 1)
                    else:
                        start, end = _day(g[0], _month(g[2]), int(year)), _day(g[1], _month(g[2]), int(year))
                if not start or not end or not 1 <= (end - start).days < LONGEST:
                    continue
                name = _name(text[:m.start()], text[m.end():], places)
                if not name and text is snippet and not _LISTING.search(fold(title)):
                    name = _name(title, "", places)  # tek etkinliğin sayfası: ad başlıkta, tarih özette
                if name and (local or any(re.search(rf"\b{p}", fold(name)) for p in wanted)):
                    out.append((name, start, end))
    return out


def _same(a: str, b: str) -> bool:
    x, y = set(fold(a).split()), set(fold(b).split())
    return len(x & y) >= 0.6 * min(len(x), len(y))


class GoogleEventsClient(_Base):
    provider_key = "serpapi"
    name = "google_events"
    TTL_DAYS = 7     # il başına haftada bir
    QUERIES = 3
    RESERVE = 20     # ayın son sorguları uçuş ve otel aramalarına kalır

    def __init__(self, api_key: str, budget: SerpBudget, **kw):
        super().__init__(**kw)
        if not api_key:
            raise ProviderError("SERPAPI_KEY tanımlı değil")
        if self._default_client:
            self.client = httpx.Client(timeout=SLOW_TIMEOUT)
        self.api_key, self.budget = api_key, budget

    def _search(self, q: str, hl: str) -> dict:
        self.budget.spend()
        return self._request("GET", SerpApiFlightsClient.URL, "google_events", params={
            "engine": "google", "api_key": self.api_key, "q": q, "hl": hl, "gl": "tr", "location": "Turkey"})

    def _box(self, item: dict, province: str, places: list[str], today: date) -> EventInfo | None:
        title, when = _clean(str(item.get("title") or "")), box_dates(item.get("date"), today)
        if not title or not when or _GUESS.search(fold(title)):
            return None
        address = item.get("address") or []
        address = [address] if isinstance(address, str) else [str(a) for a in address]
        town = address[-1].split(",")[0].strip() if address else None
        where = " ".join(address)
        what = kind(title)
        concert = _CONCERT.search(fold(title)) or item.get("source") in ("Bandsintown", "Songkick")
        if what:  # tek günlük "festival" çoğu kez bir salon programıdır
            impact = BIG if what != "festivals" or when[1] > when[0] else SMALL
        elif _HALL.search(fold(where)):
            what = "concerts" if concert else "sports" if _MATCH.search(title) else "community"
            impact = BIG if concert and province not in METROPOLIS else SMALL  # lig maçı ve benzeri: olağan akşam
        elif concert:
            what, impact = "concerts", SMALL
        else:
            return None  # kurs, buluşma, tiyatro: otel talebini oynatmaz, listeyi kalabalıklaştırır
        district = town if town and fold(town) != fold(province) and fold(town) in {fold(p) for p in places} else None
        return self._event(province, title, what, *when, impact, district)

    @staticmethod
    def _event(province: str, name: str, what: str, start: date, end: date, impact: int, district: str | None) -> EventInfo:
        return EventInfo(external_id=f"google-{fold(province)}-{start.isoformat()}-{fold(name).replace(' ', '-')[:60]}", name=name,
                         category=what, start_date=start, end_date=end, impact=impact, district=district)

    def events(self, province: str, start: date, end: date) -> list[EventInfo]:
        if province not in PROVINCES or self.budget.left() < self.QUERIES + self.RESERVE:
            raise ProviderError("etkinlik sorgusu yapılmadı: aylık SerpApi hakkı bitmek üzere" if province in PROVINCES else f"bilinmeyen il: {province}")
        today = date.today()
        near = today + timedelta(days=10)
        months = (near, (near.replace(day=1) + timedelta(days=32)).replace(day=1))
        places = list(dict.fromkeys([province, *scan_cities(province)]))
        found: list[EventInfo] = []
        for m in months:
            data = self._search(f"events in {province} {_EN[m.month - 1].capitalize()} {m.year}", "en")
            found += [e for it in data.get("events_results") or [] if (e := self._box(it, province, places, today))]
        pages = self._search(f"{province} fuar festival kongre takvimi {months[1].year}", "tr")
        for page in pages.get("organic_results") or []:
            title, snippet = str(page.get("title") or ""), str(page.get("snippet") or "")
            for name, s, e in read_page(title, snippet, places):
                district = next((p for p in places[1:] if fold(p) != fold(province) and re.search(rf"\b{fold(p)}", fold(name))), None)
                found.append(self._event(province, name, kind(name) or "festivals", s, e, BIG, district))
        out: list[EventInfo] = []
        for ev in sorted(found, key=lambda e: (-e.impact, e.start_date)):
            if ev.end_date < start or ev.start_date > end:
                continue
            if not any(o.start_date <= ev.end_date and ev.start_date <= o.end_date and _same(o.name, ev.name) for o in out):
                out.append(ev)
        return sorted(out, key=lambda e: e.start_date)
