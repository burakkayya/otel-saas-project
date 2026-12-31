"""Takvimi bağlı ama satışı sayılamayan otelin kuralı: fiyat, takvimin gösterdiği kanıta göre iner ya da çıkar.

Oda tipinin tek bağlantısı kaç oda satıldığını söylemez; yalnız "bu tip bu gece doldu ya da kapalı" der. Bu bile düzeyi
sınamaya yeter: benzer geceleri dolmayan otelde indirim yer açar, dolan otelde para bırakır. Oda oda bağlı otel de satışından
öğrenmeye yetecek gece birikene dek bu kuralla fiyatlanır.

Çıkış noktası otelcinin o gece için kendi koyduğu fiyattır (önerilerimiz çıkarılmış). Normal fiyat tabanı yoktur; onun yerine
her indirim iki ayrı kanıt ister: takvimde benzer geceler dolmuyor VE pazar o yönü gösteriyor. Kanıt yoksa fiyat korunur.

- Rakipler bu gece alışılmışın altında ve benzer geceler dolmuyor: fark kadar indirim.
- Rakipler son haftalarda aynı geceleri topluca ucuzlattı ve benzer geceler pek dolmuyor: indirim; puanı kendisine benzeyen
  otellerin fiyatının altına inilmez.
- Son haftalarda hiç dolmamış ve puanı benzeyen otellerden belirgin pahalı: düzey indirimi.
- Pazar o gece sıkışmış: zam (normal_price.squeeze); hiç dolmayan otelde küçük, arada bir dolan otelde tam.
- Benzer geceler sık doluyor: düzey zammı; rakipler topluca pahalandıysa onun yarısı da eklenir.

Ölçüm: docs/YAPILANLAR.md §36.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from app.services.market_level import SOLD_OUT
from app.services.normal_price import WRONG_HIGH, WRONG_LOW, Market, squeeze

SAME = 1.03            # fiyat, önerdiğimiz aralığın bu kadar yakınındaysa önerimizden kalmadır
WINDOW = 35            # son bu kadar gecenin takvimine bakılır
ENOUGH = 21            # bundan az gece izlenmişse indirim önerilmez
USUAL_FULL = 0.20      # benzer gecelerinin bu kadarı dolan otelin düzeyi doğru sayılır
PRIOR = 5              # az gecede oran olağana çekilir
RISE, RISE_MOST = 0.40, 0.15       # sık dolan otelde fazlanın zamma çevrilen payı ve en büyük zam
NEVER, FULL_FROM = 0.04, 0.12      # gecelerinin bu payından azı dolan otel "hiç dolmuyor"; ikincisinden sonra sıkışma zammı tam istenir
QUIET_SHARE = 0.25     # hiç dolmayan otelde sıkışma zammının istenen payı
CUT_MOST = 0.25        # en büyük indirim
DIP, DIP_FULL = 0.05, 0.10         # pazarın o geceki düşüşünün bu kadarı olağandır; benzer gecelerin bundan azı doluyorsa kalanı izlenir
MOVED, MOVED_FULL = 0.04, 0.15     # rakiplerin topluca kayması (log); benzer gecelerin bundan azı doluyorsa düşüş izlenir
SLACK = 0.10           # düşüş izlenirken benzer puanlı otellerin en çok bu kadar altına inilir
UP_FULL, UP_SHARE, UP_GAP = 0.30, 0.50, 0.20  # topluca pahalanma: benzer gecelerin bu kadarı doluyor ve otel zaten pahalı değilse yarısı izlenir
DEAR = 0.30            # hiç dolmayan otel benzer puanlılardan bu kadar pahalıysa (log) fazlası indirilir
EARLY, LATEST, WAIT = 21, 60, 0.5  # gün: uzak gecede indirim yarıya kadar bekletilir


@dataclass
class Evidence:
    """Bir odanın bir gecesi için takvimin ve benzer otellerin gösterdiği."""
    full: bool = False                # takvim bu gece kapalı
    alike: tuple[int, int] = (0, 0)   # benzer gecelerin (dolan, izlenen) sayısı: hafta içi ya da hafta sonu
    all: tuple[int, int] = (0, 0)     # son haftaların bütün geceleri
    gap: float | None = None          # puanı benzeyen otellere göre fiyat farkı (0,3 = %30 pahalı); bilinmiyorsa None
    moved: float = 0.0                # rakiplerin aynı geceler için son haftalardaki toplu fiyat değişikliği, otelinki düşülmüş (log)
    by_type: bool = True              # oda tipinin kendi takvimi; False: bağlı bütün takvimler birlikte
    partial: bool = False             # bağlı takvimler odaların yarısından azını gösteriyor: otelin dolup dolmadığı bilinmez
    last: dict | None = None          # gecenin son önerisinde saklanan Plan.note()

    def note(self) -> dict:
        """Ekranda gösterilen kanıt; öneriyle saklanır."""
        return {"alike": list(self.alike), "all": list(self.all), "gap_pct": None if self.gap is None else round(self.gap * 100), "moved_pct": round(math.expm1(self.moved) * 100),
                "by_type": self.by_type, "full": self.full}


@dataclass
class Plan:
    base: float                       # otelcinin kendi koyduğu fiyat
    parts: list[tuple[str, float]] = field(default_factory=list)  # (neden, pay); çarpılarak uygulanır
    ours: bool = False                # şu anki fiyat önerimizden kalma
    wrong: bool = False
    full: bool = False
    low: float = 0.0                  # bu gece için şimdiye dek önerilen fiyatların aralığı
    high: float = 0.0
    typed: None = None                # normal_price.Night ile aynı biçim: burada yazılan taban yoktur

    @property
    def rise(self) -> float:
        return math.prod(1 + x for _, x in self.parts) - 1

    def note(self) -> dict:
        price = self.base * (1 + self.rise)
        return {"base": round(self.base, 2), "low": round(min(self.low or price, self.base, price), 2), "high": round(max(self.high, self.base, price), 2),
                "parts": [[k, round(x * 100, 1)] for k, x in self.parts]}


def own_choice(own: float | None, last: dict | None) -> tuple[float | None, bool]:
    """(otelcinin o gece için kendi koyduğu fiyat, şu anki fiyat önerimizden mi kalma). Önerdiğimiz aralıktaki fiyat önerimizdir:
    onun üstüne yeniden indirim eklenirse fiyat her gün biraz daha düşer."""
    if not last:
        return own, False
    low, high = last.get("low", last["base"]), last.get("high", last["base"] * (1 + last.get("rise_pct", 0) / 100))  # ikincisi: normal fiyat kuralının notu
    if own is None or low / SAME <= own <= high * SAME:
        return last["base"], own is not None and abs(own / last["base"] - 1) >= SAME - 1
    return own, False


def night(own: float | None, e: Evidence, m: Market, price: float | None, level: float | None, *, special: bool = False, lead: int = 0,
          bold: float = 1.0, idle: bool = False) -> Plan | None:
    """price: pazarın bu gece otele söylediği fiyat; level: otelin bu dönemdeki alışılmış fiyatı. bold: otelcinin seçtiği strateji.
    idle: gece yakın ve otel boş; zam istenmez."""
    base, ours = own_choice(own, e.last)
    if base is None and not level:
        return None
    up = 0.0 if idle else squeeze(m, bold)
    wrong = bool(own and level and not ours and (own * WRONG_LOW <= level or own >= WRONG_HIGH * level * (1 + up)))
    if wrong or base is None:
        base = level
    same = bool(e.last and "low" in e.last and e.last["base"] == round(base, 2))
    out = Plan(base, [], ours, wrong, e.full, e.last["low"] if same else 0.0, e.last["high"] if same else 0.0)
    (full, seen), (every, nights) = e.alike, e.all
    known, share, often = nights >= ENOUGH, full / seen if seen else 0.0, (full + USUAL_FULL * PRIOR) / (seen + PRIOR)
    if known:
        up *= QUIET_SHARE + (1 - QUIET_SHARE) * min(1.0, every / nights / FULL_FROM)
    squeezed = max(0.0, min(base, level or base) * (1 + up) / base - 1)  # otelci geceyi kendisi pahalandırdıysa aynı yoğunluk ikinci kez eklenmez
    softer = min(1.0, bold)
    if squeezed:
        out.parts.append(("squeeze", squeezed))
    if not idle and often > USUAL_FULL and e.moved > -MOVED:
        out.parts.append(("often", softer * min(RISE_MOST, RISE * (often - USUAL_FULL))))
    if not idle and known and e.moved > MOVED and share >= UP_FULL and e.gap is not None and e.gap < UP_GAP:
        out.parts.append(("market_up", softer * UP_SHARE * math.expm1(e.moved)))
    if out.parts or special or not known or not seen:
        return out
    cuts = []
    if price and share <= DIP_FULL and price / base - 1 < -DIP:
        cuts.append(("dip", price / base - 1 + DIP))
    if e.moved < -MOVED and share <= MOVED_FULL and e.gap is not None:
        cuts.append(("market_down", max(math.expm1(e.moved), -max(0.0, math.log1p(e.gap) + SLACK))))
    if e.gap is not None and every <= NEVER * nights:
        cuts.append(("dear", min(0.0, DEAR - math.log1p(e.gap))))
    why, cut = min(cuts, key=lambda c: c[1], default=("", 0.0))
    cut = max(-CUT_MOST, cut) * softer * (1 - WAIT * max(0.0, min(1.0, (lead - EARLY) / (LATEST - EARLY))))
    if cut < 0:
        out.parts.append((why, cut))
    return out


def reason(p: Plan, e: Evidence, m: Market, action: str, own: float | None, compared: bool, weekend: bool) -> tuple[str, str]:
    """(senaryo kodu, otelcinin okuyacağı başlık)."""
    if p.wrong:
        return "wrong_price", f"Bu gecenin fiyatını kontrol edin: €{own:.0f}, alışılmış fiyatınız €{p.base:.0f}"
    if p.full:
        return "type_full", f"{'Bu oda tipi' if e.by_type else 'Bağlı odalarınızın hepsi'} bu gece dolu ya da satışa kapalı: fiyatınıza dokunmayın"
    (full, seen), (_, nights) = e.alike, e.all
    kind = "hafta sonu" if weekend else "hafta içi"
    filled = f"son {seen} {kind} gecesinin {full} tanesinde {'bu oda tipi doldu' if e.by_type else 'bağlı odalarınızın hepsi doldu'}"
    if not full:
        filled = f"{'bu oda tipi' if e.by_type else 'otel'} son {seen} {kind} gecesinde hiç dolmadı"
    parts = dict(p.parts)
    lead = next(iter(parts), None)
    if action == "hold" and lead and abs(p.rise) >= 0.03:
        return lead, f"Fiyatınız yerinde: {_why(lead, m, e, p, filled)}"
    if action != "hold" and lead and (p.rise > 0) == (action in ("raise", "set")):
        return lead, _why(lead, m, e, p, filled)[:1].upper() + _why(lead, m, e, p, filled)[1:]
    if action == "lower":
        return "eased", "Zammın nedeni geçti: kendi fiyatınıza dönün" if not lead else f"Sıkışma hafifledi: {_why(lead, m, e, p, filled)}"
    if action == "raise":
        return "recovered", "İndirimin nedeni geçti: kendi fiyatınıza dönün" if not lead else f"İndirimin nedeni zayıfladı: {_why(lead, m, e, p, filled)}"
    if not compared:
        return "no_comp", "Kıyas için yeterli rakip fiyatı yok: fiyatınızı koruyun"
    if e.partial:
        return "few_rooms", "Bağlı takvimler odalarınızın yarısından azını gösteriyor: indirim önerilmez. Bu gece pazarda sıkışma yok"
    if nights < ENOUGH:
        return "watching", f"Takviminiz {nights} gecedir izleniyor; {ENOUGH} gece dolmadan indirim önerilmez. Bu gece pazarda sıkışma yok"
    return "steady", f"Fiyatınızı koruyun: pazarda sıkışma yok, {filled}"


def _why(key: str, m: Market, e: Evidence, p: Plan, filled: str) -> str:
    if key == "squeeze":
        why = [f"{m.known} rakibin {m.gone} tanesi satışta görünmüyor"] if m.gone >= SOLD_OUT else []
        if m.move >= 0.03 or not why:
            why.append(f"rakipler alışılmış fiyatlarının %{m.move * 100:.0f} üzerinde")
        return "pazar bu gece sıkışık: " + ", ".join(why)
    if key == "often":
        return f"{filled}: fiyatınız düşük kalıyor"
    if key == "market_up":
        return f"rakipler son haftalarda size göre %{math.expm1(e.moved) * 100:.0f} pahalandı ve {filled}"
    if key == "market_down":
        return f"rakipler son haftalarda size göre %{-math.expm1(e.moved) * 100:.0f} ucuzladı ve {filled}"
    if key == "dear":
        return f"puanı size benzeyen otellerden yaklaşık %{e.gap * 100:.0f} pahalısınız ve son {e.all[1]} gecenin {f'yalnız {e.all[0]} tanesinde' if e.all[0] else 'hiçbirinde'} dol{'dunuz' if e.all[0] else 'madınız'}"
    return f"rakipler bu gece alışılmış fiyatlarının %{max(0.0, -m.move) * 100:.0f} altında ve {filled}" if m.move <= -0.03 else f"fiyatınız bu gece pazarın üstünde ve {filled}"
