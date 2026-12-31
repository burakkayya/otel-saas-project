"""Fiyat öneri motoru. Doküman 5.4.

Girdiler: rakiplerin o gece alışılmış fiyatlarına göre oynaması (market_level), abone ve rakiplerin
tahmini doluluğu, kalan oda hızı, talep skoru.

Otelin takvimi oda oda bağlıysa kendi satışından öğrenilen iki çarpan eklenir (demand_model): fiyat düzeyi doğru mu ve
bu gece dolmak üzere mi. Takvim var ama satış sayılamıyorsa (oda tipi takvimi ya da henüz öğrenilmedi) öneri, takvimin
gösterdiği kanıtla iner ya da çıkar (calendar_price). iCal paylaşmayan otelde öneri normal fiyatın altına inmez ve yalnız
pazar o gece sıkışınca zam istenir (normal_price).

Karar sırası: pazarın söylediği fiyat → küçük yüzdelik ayarlar → taban/tavan → otelin kendi satışı → pazardaki belirsizlikten küçük
farkların mevcut fiyata çekilmesi → mantık korumaları (dolu otele indirim yok, uzak geceye tam indirim yok,
son günlerde boş otele zam yok) → otelin kendi sınırları.
Çıktılar: önerilen fiyat, taban, tavan, gerekçe (JSON). Öneri taban/tavan dışına çıkamaz.

"Maksimum kâr" hedefi, ödeme istekliliği üst sınırı tahmini olarak uygulanır. Bu üst
sınır yalnızca rakip fiyat dağılımından (P90) türetilir; dönüşüm verisi olmadığı için
gerçek ödeme istekliliği ölçülmez. Bu durum panelde açıkça belirtilir.
"""
from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field, replace
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AppSetting, CompetitorSet, Hotel, HotelSettings, PriceSuggestion, RoomType
from app.services import calendar_price, guest_scores, ical, normal_price, offers
from app.services.billing import calendar_rooms
from app.services.compset import build_compset
from app.services.demand import city_event, demand_level, demand_map
from app.services.market import category_price_by_hotel, compset_ids, latest_observations
from app.services.market_level import EARLY_LOOKS, LEAD_BAND, LOOKS, MIN_COMMON, UNKNOWN_NOISE, market_level
from app.services.market_level import moved as market_moved
from app.services.occupancy import compset_occupancy, expected_occupancy, pace_curve
from app.services.own_sales import COMMISSION, HotelPlan, average_full, is_special, plan_hotel, room_cost
from app.services.seasonality import coefficient_for, monthly_coefficients, season_label

MODEL_VERSION = "v6-normal"
MIN_COMPS = 2  # piyasa kıyası için gereken en az rakip fiyatı (aynı kategori, aynı gece)
HOLD_BAND_PCT = 3.0  # öneri mevcut fiyata bu kadar yakınsa "fiyatınızı koruyun"

DEFAULT_WEIGHTS = {
    "demand": 0.05,      # talep skoru 100 iken +%5, 0 iken -%5
    "inventory": 0.06,   # rakiplerin hızla dolması
    "season": 0.0,       # rakip fiyatı mevsimi zaten yansıtır; ayrıca eklemek mevsimi iki kez sayar
    "occupancy": 0.05,   # abone rakiplerden 25 puan daha doluysa +%5, geride ise -%5
    "pace": 0.07,        # bu tarihe kalan güne göre beklenen doluluğun 20 puan önünde/gerisinde ±%7
    "compression": 0.05, # pazar sıkışması (rakipler %85+ dolu ya da yarıdan çoğunda fiyat görünmüyor)
    "max_up": 0.30,
    "max_down": 0.25,
}
ADJUSTMENTS = ("demand", "inventory", "season", "occupancy", "pace", "compression")
# --- mantık korumaları
FULL_OCC = 0.85        # bu doluluğun üstünde fiyat indirilmez
EARLY_LEAD = 21        # bundan uzak gecede indirimin bir bölümü ertelenir (60. günde yarısı)
LAST_DAYS = 3          # son günlerde
EMPTY_OCC = 0.60       # bu doluluğun altındaki otele zam önerilmez: o gece satılmayan oda bir daha satılamaz
STEP_UP, STEP_DOWN = 0.25, 0.15  # olağan gecede tek öneride mevcut fiyattan en fazla sapma; gerisi sonraki günlerin önerisine kalır
SALES_UP, SALES_DOWN = 0.35, 0.22  # fiyat otelin kendi satışından öğrenildiyse adım daha geniştir
# Sabit sınır ani yoğunluğu kaçırıyordu (gerçek 30 Aralık: hesap 115 €, öneri 82 €, geceye bir gün). En az EVIDENCE rakip pazarın
# oynadığını gösteriyorsa sınır pazarın hareketi kadar açılır; hangi gün olduğu önemli değildir. Benzetim: docs/YAPILANLAR.md §31
EVIDENCE = 3
MOVE_UP, MOVE_DOWN = 1.0, 0.5
FARTHEST_UP, FARTHEST_DOWN = 1.5, 0.5
BUSY_MOVE, BUSY_GONE = 0.40, 0.50  # rakipler bu kadar pahalandıysa ya da bu payı satışta görünmüyorsa gece yoğundur
WINDOW_BACK, WINDOW_AHEAD = 60, 30  # kıyas için okunan geceler
STALE_DAYS = 21        # bundan eski gözlem gelecek gece için kullanılmaz
SURE_LEVEL = 0.5       # düzey düzeltmesine "yüksek güven" için duyarlılığın en az bu kadarı otelin verisinden gelmeli
WRONG_LOW, WRONG_HIGH = 2.0, 3.0  # gecenin fiyatı hem hesabın hem alışılmışın yarısı ya da üç katıysa yanlış girilmiş sayılır (iki katı, üst oda olabilir)
SMALL_PRICE = 34.0      # bunun altında öneri yarım avroya yuvarlanır
UPPER_ROOM = 1.15       # ucuz oda dolunca Google'da otelin bir üst odası görünür: bu kadar pahalı ve oranı tanınıyorsa o oda sayılır
LEARNED_NOISE = 0.35    # otelin kendi satışı biliniyorken pazardaki belirsizliğin üçte biri kadar fark yeter
CLOSED_RUN = 10        # üst üste bu kadar gece fiyatsız otel dolu değil, kapalıdır
STRATEGY_MULT = {"conservative": 0.6, "balanced": 1.0, "aggressive": 1.4}
STRATEGY_LABEL = {"conservative": "Temkinli", "balanced": "Dengeli", "aggressive": "Agresif"}


@dataclass
class PricingInputs:
    comp_prices: list[float]
    comp_prices_prev: list[float] = field(default_factory=list)
    comp_pairs: list[tuple[float, float]] = field(default_factory=list)  # (şimdi, 7 gün önce) aynı rakip
    comp_avail_now: list[int] = field(default_factory=list)
    comp_avail_prev: list[int] = field(default_factory=list)
    comp_closed: int = 0
    comp_gone: int = 0                         # o gece satışta görünmeyen aktif rakip (mevsimlik kapalı olan sayılmaz)
    comp_extra: int | None = None              # bunlardan olağandan fazla olanı (unusual_gone); verilmezse hepsi
    comp_known: int = 0                        # o gece durumu bilinen rakip (fiyatlı + satışta görünmeyen)
    demand_score: float = 50.0
    city_event: str | None = None  # o gece şehirdeki büyük etkinlik; yalnız gerekçede geçer, hesaba talep skoruyla girer
    season_coef: float = 1.0
    own_price: float | None = None
    lead_days: int = 0
    strategy: str = "balanced"
    min_price: float | None = None
    max_price: float | None = None
    floor_below_p25_pct: float = 10.0
    ceiling_margin_pct: float = 5.0
    room_premium: float = 1.0  # oda tipinin otelin aynı kategorideki en ucuz odasına oranı
    fallback_price: float | None = None  # rakip verisi yoksa (bölge medyanı)
    position_index: float = 1.0  # otelin tarihsel fiyatı / rakip medyanı (konumlama)
    own_occ: float | None = None   # abone otelin tahmini doluluğu (0..1)
    comp_occ: float | None = None  # rakiplerin medyan tahmini doluluğu (0..1)
    own_occ_7d: float | None = None
    comp_occ_7d: float | None = None
    compression: float | None = None  # o gece fiyatı görünmeyen rakip payı (doluluk verisi yoksa)
    expected_occ: float | None = None  # bu tarihe kalan güne göre normalde beklenen doluluk (kendi geçmişinden)
    comp_weights: list[float] = field(default_factory=list)  # comp_prices ile aynı sırada benzerlik ağırlıkları
    market_price: float | None = None  # pazarın bu gece otele söylediği fiyat (market_level); yoksa konumlama endeksi
    market_raw: float | None = None    # az rakip payı düşülmeden önceki pazar fiyatı
    market_low: float | None = None    # pazar hesaplarının en düşüğü ve en yükseği
    market_high: float | None = None
    market_noise: float | None = None  # o fiyatın göreli belirsizliği
    own_level: float | None = None     # otelin bu dönemdeki alışılmış fiyatı
    special_night: bool = False        # bayram, yılbaşı, uzun hafta sonu ya da büyük etkinlik
    level_factor: float | None = None  # otelin kendi satışından öğrenilen düzey düzeltmesi (demand_model); 1 = düzey doğru
    normal: normal_price.Rule | None = None  # iCal paylaşmayan otelde: normal fiyat kuralı
    evidence: calendar_price.Evidence | None = None  # iCal paylaşan ama satışı sayılamayan otelde: takvimin gösterdiği
    room_cost: float | None = None     # dolu odanın otele gideri (komisyon dahil, €): takvim kuralının indirimi bunun altına inmez
    market_shift: float = 1.0          # pazar düzeyindeki topluca kayma; kalan fark yalnız bu gecenindir
    weekend: bool = False
    level_known: float = 1.0           # duyarlılığın ne kadarı otelin kendi verisinden öğrenildi (0–1)
    scarcity: float = 1.0              # bu gecenin talebi odalara göre: dolacak gecede 1'in üstünde, sakin gecede altında
    trial: float = 0.0                 # fiyat denemesi: misafirin tepkisini ölçmek için öneriye eklenen küçük pay
    demand_rooms: float | None = None  # bu gece için otelin kendi fiyatıyla beklenen toplam satış: satılan + gelecek talep (oda)
    rooms: int | None = None
    sales_change: float | None = None  # otelin kendi satışına göre en çok kazandıran fiyat ÷ şu anki fiyatı (demand_model)
    upper_room: str | None = None      # görünen fiyat en ucuz odanın değil, adı verilen üst odanındır (ucuz oda satışta değil)
    control: bool = False              # karşılaştırma gecesi: öneri otelin kendi fiyatıdır


def weighted_quantile(values: list[float], weights: list[float], q: float) -> float:
    """Ağırlıklı yüzdelik (doğrusal ara değerli). Ağırlık yoksa ya da uyumsuzsa düz yüzdelik."""
    if not weights or len(weights) != len(values) or len(values) == 1:
        return _quantile(values, q)
    pairs = sorted(zip(values, weights))
    total = sum(w for _, w in pairs)
    if total <= 0:
        return _quantile(values, q)
    # her gözlemin orta nokta kümülatif konumu
    pos, acc = [], 0.0
    for _, w in pairs:
        pos.append((acc + w / 2) / total)
        acc += w
    if q <= pos[0]:
        return pairs[0][0]
    if q >= pos[-1]:
        return pairs[-1][0]
    for i in range(1, len(pairs)):
        if pos[i - 1] <= q <= pos[i]:
            span = pos[i] - pos[i - 1]
            t = (q - pos[i - 1]) / span if span else 0.0
            return pairs[i - 1][0] + (pairs[i][0] - pairs[i - 1][0]) * t
    return pairs[-1][0]


def pace_adjustment(own: float | None, expected: float | None, w_pace: float) -> float:
    """Rezervasyon hızı: doluluk, kalan güne göre beklenenin önündeyse artı, gerisindeyse eksi."""
    if own is None or expected is None:
        return 0.0
    return w_pace * max(-1.0, min(1.0, (own - expected) / 0.20))


def decide_action(price: float, own_price: float | None) -> str:
    """raise / lower / hold / set: otelciye söylenecek tek fiil."""
    if not own_price:
        return "set"
    # Ekranda gösterilen yuvarlanmış yüzdeyle aynı karar verilsin (−2,996 "−%3,0 Koru" görünmesin)
    change = round((price / own_price - 1) * 100, 1)
    return "raise" if change >= HOLD_BAND_PCT else "lower" if change <= -HOLD_BAND_PCT else "hold"


def pick_scenario(*, action: str, limited_by: str | None, unconstrained: float, own_occ: float | None,
                  comp_occ: float | None, expected_occ: float | None, median_change: float | None,
                  demand_score: float, anchor: float | None, compression: float | None = None,
                  market_move: float | None = None, guard: str | None = None, level: float | None = None,
                  scarcity: float = 1.0, demand_rooms: float | None = None, rooms: int | None = None,
                  trial: float = 0.0, busy: tuple[int, int] | None = None,
                  own_price: float | None = None, own_level: float | None = None, upper_room: str | None = None) -> tuple[str, str]:
    """Önerinin arkasındaki TEK ana neden: (senaryo kodu, otelcinin okuyacağı başlık).

    Başlık her zaman fiille aynı yöndedir: "İndir" diyen bir önerinin başlığı fiyatı aşağı çeken
    nedeni söyler. Yönü uyan bir sinyal yoksa fiyatın pazara göre konumu söylenir."""
    if guard == "control":
        return "control", "Karşılaştırma gecesi: kendi fiyatınızda kalın, önerilerin etkisi bu gecelerle ölçülür"
    if limited_by == "min_price":
        return "limit_min", f"Minimum fiyatınız öneriyi tutuyor: sınır olmasa €{unconstrained:.0f}"
    if limited_by == "max_price":
        return "limit_max", f"Maksimum fiyatınız öneriyi tutuyor: sınır olmasa €{unconstrained:.0f}"
    if guard == "upper_room":
        return "upper_room", f"En ucuz odanız bu gece satışta görünmüyor; görünen fiyat {upper_room} odanızın"
    if guard == "wrong" and own_price and own_level:
        return "wrong_price", f"Bu gecenin fiyatını kontrol edin: €{own_price:.0f}, alışılmış fiyatınız €{own_level:.0f}"
    if action == "hold" and guard == "full" and own_occ is not None:
        return "hold_full", f"İndirime gerek yok: tahmini doluluğunuz %{own_occ * 100:.0f}"
    if action == "hold" and guard == "special":
        return "hold_special", "Özel gece: indirime gerek yok, fiyatınızı koruyun"
    if action == "hold" and guard == "empty" and own_occ is not None:
        return "hold_empty", f"Zam için uygun değil: gece yakın, tahmini doluluğunuz %{own_occ * 100:.0f}"
    if action == "hold":
        return "on_track", "Fiyatınız yerinde: pazarla uyumlu"
    if busy and action != "lower":
        gone, of = busy
        full = f"{of} rakibin {gone} tanesi satışta görünmüyor" if gone else ""
        dear = f"piyasa sizin gibi bir otel için alışılmışın yaklaşık %{market_move * 100:.0f} üzerinde" if market_move and market_move >= 0.05 and gone < of else ""
        return "busy", "Yoğun gece: " + ", ".join(x for x in (full, dear) if x)
    up: list[tuple[str, str]] = []
    down: list[tuple[str, str]] = []
    learned: list[tuple[float, tuple[str, str]]] = []  # otelin kendi satışından gelen nedenler; en etkili olan söylenir
    if abs(scarcity - 1) >= 0.05 and demand_rooms and rooms:
        beds = f"satılanlarla birlikte {demand_rooms:.0f} oda talep bekleniyor, {rooms} odanız var"
        learned.append((scarcity - 1, ("filling", f"{'Bu gece dolabilir' if demand_rooms >= 0.9 * rooms else 'Talep bu gece yüksek'}: {beds}")
                        if scarcity > 1 else ("quiet", f"Sakin gece: {beds}")))
    if level is not None and abs(level - 1) >= 0.04:
        learned.append((level - 1, ("level_low", "Fiyat düzeyiniz satışınıza göre düşük: fiyat artınca satışınız az değişiyor")
                        if level > 1 else ("level_high", "Boş odanız var ve fiyat düzeyiniz satışınıza göre yüksek")))
    if abs(trial) >= 0.03:
        learned.append((trial, ("trial", f"Fiyat denemesi: öneri bu gece %{abs(trial) * 100:.0f} {'yukarıda' if trial > 0 else 'aşağıda'} tutuluyor, misafirin tepkisi ölçülüyor")))
    learned.sort(key=lambda x: -abs(x[0]))
    up += [x for v, x in learned if v > 0]
    down += [x for v, x in learned if v < 0]
    if comp_occ is None and compression is not None and compression >= 0.5:
        up.append(("compression", f"Pazar sıkışıyor: rakiplerin %{compression * 100:.0f}'inde bu gece fiyat görünmüyor"))
    if comp_occ is not None and comp_occ >= 0.85:
        up.append(("compression", f"Pazar doluyor: rakiplerin tahmini doluluğu %{comp_occ * 100:.0f}"))
    if market_move is not None and abs(market_move) >= 0.05:
        side = f"Rakipler bu gece alışılmış fiyatlarının %{abs(market_move) * 100:.0f} "
        if market_move > 0:
            up.append(("night_up", side + "üzerinde"))
        else:
            down.append(("night_down", side + "altında"))
    if own_occ is not None and expected_occ is not None and abs(own_occ - expected_occ) >= 0.10:
        if own_occ > expected_occ:
            up.append(("ahead", f"Beklenenden hızlı doluyorsunuz: %{own_occ * 100:.0f}, bu tarihte beklenen %{expected_occ * 100:.0f}"))
        else:
            down.append(("behind", f"Beklenenin gerisindesiniz: %{own_occ * 100:.0f}, bu tarihte beklenen %{expected_occ * 100:.0f}"))
    if own_occ is not None and comp_occ is not None and abs(own_occ - comp_occ) >= 0.12:
        if own_occ > comp_occ:
            up.append(("ahead_market", f"Rakiplerden daha dolusunuz: sizde %{own_occ * 100:.0f}, onlarda %{comp_occ * 100:.0f}"))
        else:
            down.append(("behind_market", f"Rakipler sizden hızlı doluyor: onlarda %{comp_occ * 100:.0f}, sizde %{own_occ * 100:.0f}"))
    if median_change is not None and abs(median_change) >= 5:
        if median_change > 0:
            up.append(("market_up", f"Rakipler fiyat yükseltti: 7 günde +%{median_change:.0f}"))
        else:
            down.append(("market_down", f"Rakipler fiyat indirdi: 7 günde −%{abs(median_change):.0f}"))
    if demand_score >= 70:
        up.append(("high_demand", f"Talep {demand_level(demand_score).lower()} ({demand_score:.0f}/100)"))
    if demand_score <= 25:
        down.append(("low_demand", f"Talep {demand_level(demand_score).lower()} ({demand_score:.0f}/100)"))
    if anchor is None:
        # Kıyas yoksa "benzer oteller €X" denemez: yalnızca fiille aynı yöndeki gerçek neden ya da açık uyarı
        same = up if action == "raise" else down if action == "lower" else up + down
        return same[0] if same else (
            "no_comp", "Kıyas için yeterli rakip fiyatı yok; öneri kendi fiyatınız, talep ve sezona dayanıyor")
    if action == "raise":
        return up[0] if up else ("price_low", f"Fiyatınız bu tarih için düşük: konumunuza göre piyasa düzeyi €{anchor:.0f}")
    if action == "lower" and own_price and own_level and own_price >= UPPER_ROOM * own_level and not down:
        return "price_high", f"Bu gece alışılmış fiyatınızın %{(own_price / own_level - 1) * 100:.0f} üstündesiniz, rakipler değil; ucuz odanız dolduysa değiştirmeyin"
    if action == "lower":
        return down[0] if down else ("price_high", f"Fiyatınız bu tarih için yüksek: konumunuza göre piyasa düzeyi €{anchor:.0f}")
    both = up + down
    return both[0] if both else ("on_track", "Fiyat pazarla uyumlu")


COMPRESSION_MIN_HOTELS = 4   # sıkışıklık için fiyat durumu bilinen en az rakip
COMPRESSION_ACTIVE_DAYS = 14  # son 14 günde fiyatı görülen rakip "aktif" sayılır


def sold_out(now: dict, comp_ids: list[int], as_of: date) -> dict[date, tuple[int, int]]:
    """Konaklama tarihi → (o gece fiyatı görünmeyen, durumu bilinen) aktif rakip sayısı.

    `now`: rakip → {tarih: gözlem}. Fiyat yokluğu "dolu" kanıtı değildir (kanal kapatma da olabilir); üst üste
    CLOSED_RUN gece fiyatsız otel mevsimlik kapalı sayılır ve o gecelerde hesaba girmez."""
    since = as_of - timedelta(days=COMPRESSION_ACTIVE_DAYS)
    active = [c for c in comp_ids
              if any(o.price_eur and o.observed_at.date() >= since for o in (now.get(c) or {}).values())]
    seen: dict[date, list[bool]] = {}
    for c in active:
        shut = closed_nights(now[c])
        for d, o in now[c].items():
            if d not in shut:
                seen.setdefault(d, []).append(o.price_eur is None)
    return {d: (sum(v), len(v)) for d, v in seen.items()}


def unusual_gone(gone: dict[date, tuple[int, int]], night: date) -> int:
    """O gece satışta görünmeyenlerden, aynı haftanın gününde olağan olandan fazlası. Her cumartesi tek gece satmayan
    (en az kalış şartı) ya da fiyatı sık okunamayan rakip o geceyi yoğun göstermez."""
    now = gone.get(night, (0, 0))[0]
    same = [gone[d][0] for k in (-28, -21, -14, -7, 7, 14, 21, 28) if (d := night + timedelta(days=k)) in gone]
    return max(0, now - int(statistics.median(same))) if len(same) >= 3 else now


def market_compression(now: dict, comp_ids: list[int], as_of: date) -> dict[date, float]:
    """Konaklama tarihi → aktif rakiplerden o gece fiyatı görünmeyenlerin payı (0..1)."""
    return {d: gone / known for d, (gone, known) in sold_out(now, comp_ids, as_of).items() if known >= COMPRESSION_MIN_HOTELS}


def closed_nights(obs: dict) -> set[date]:
    """Art arda en az CLOSED_RUN gece fiyatsız kalan dönemler."""
    out: set[date] = set()
    run: list[date] = []
    for d in sorted(obs):
        if obs[d].price_eur is not None or (run and (d - run[-1]).days > 1):
            if len(run) >= CLOSED_RUN:
                out.update(run)
            run = []
        if obs[d].price_eur is None:
            run.append(d)
    if len(run) >= CLOSED_RUN:
        out.update(run)
    return out


def settle(target: float, own: float | None, noise: float, lead_days: int, own_occ: float | None,
           comp_occ: float | None = None, special: bool = False, up: float = STEP_UP, down: float = STEP_DOWN, busy: bool = False) -> tuple[float, str | None]:
    """(fiyat, koruma): hesaplanan fiyattan otelciye söylenecek fiyata.

    Fark pazardaki belirsizlikten küçükse mevcut fiyat korunur, büyükse neredeyse tamamı önerilir. Yön de sınanır:
    dolan otele ve özel geceye indirim, son günlerde boş otele zam önerilmez; uzak gecede indirimin bir bölümü
    ertelenir. Tek adımda `down` / `up` payından büyük değişiklik önerilmez. busy: rakipler dolmuş ya da çok pahalanmış."""
    if not own:
        return target, None
    gap = target / own - 1
    if noise > 0 and gap:
        gap *= max(0.0, 1 - (noise / abs(gap)) ** 2)
    if gap < 0:
        if own_occ is not None and own_occ >= FULL_OCC:
            return own, "full"
        if special and gap < 0 and (own_occ is None or own_occ >= 0.5):
            return own, "special"
        if lead_days > EARLY_LEAD:
            gap *= 1 - 0.5 * min(1.0, (lead_days - EARLY_LEAD) / 39)
    elif gap > 0 and lead_days <= LAST_DAYS and own_occ is not None and own_occ < EMPTY_OCC and (comp_occ or 0) < FULL_OCC and not busy:
        return own, "empty"
    step = max(-down, min(up, gap))
    return own * (1 + step), None if step == gap else "step"


def occupancy_adjustment(own: float | None, comp: float | None, lead_days: int, w_occ: float,
                         w_comp: float, compression: float | None = None) -> tuple[float, float]:
    """(göreli doluluk ayarı, sıkışma ayarı). Veri yoksa (0, 0).

    Rakiplerin boş olması tek başına indirim nedeni değildir: sakin mevsimde herkes boştur ve fiyatlar bunu
    zaten yansıtır; her geceyi indirmek yalnız fiyat yarışı başlatır."""
    adj_rel = 0.0
    if own is not None and comp is not None:
        adj_rel = w_occ * max(-1.0, min(1.0, (own - comp) / 0.25))
    adj_comp = 0.0
    if comp is not None:
        if comp >= 0.85:
            adj_comp = w_comp * min(1.0, (comp - 0.85) / 0.15)
    elif compression is not None and compression >= 0.5:
        adj_comp = w_comp * min(1.0, (compression - 0.5) / 0.35)
    return adj_rel, adj_comp


@dataclass
class PricingResult:
    price: float
    floor: float
    ceiling: float
    rationale: dict


def _quantile(values: list[float], q: float) -> float:
    vals = sorted(values)
    if len(vals) == 1:
        return vals[0]
    pos = (len(vals) - 1) * q
    lo, hi = int(pos), min(int(pos) + 1, len(vals) - 1)
    return vals[lo] + (vals[hi] - vals[lo]) * (pos - lo)


def inventory_pressure(now: list[int], prev: list[int], closed: int = 0, total: int | None = None) -> float:
    """[-1, 1]: rakiplerin kalan odası hızla azalıyorsa pozitif, artıyorsa negatif.
    NOT: Kalan oda düşüşü satış kanıtı değildir (stop-sell, başka kanal vb.);
    yalnızca yön sinyali olarak kullanılır."""
    pairs = [(n, p) for n, p in zip(now, prev) if p and p > 0 and n is not None]
    if not pairs:
        base = 0.0
    else:
        base = statistics.fmean((p - n) / p for n, p in pairs)
    total = total or (len(now) + closed) or 1
    base += 0.3 * closed / total
    return round(max(-1.0, min(1.0, base * 1.5)), 3)


def _whole(price: float) -> float:
    """Tam avro; ucuz odada yarım avro (12,4 €'yu 12'ye yuvarlamak %3'lük bir indirim gibi görünür)."""
    return round(price * 2) / 2 if price < SMALL_PRICE else round(price)


def _whole_over(price: float, least: float) -> float:
    """Aynı yuvarlama; sonuç least'in altında kalırsa yukarı: normal fiyatın kuruş farkıyla bile altına inilmez."""
    k = 2 if price < SMALL_PRICE else 1
    return out if (out := _whole(price)) >= least else math.ceil(price * k - 1e-9) / k


def _with_strategy(inp: PricingInputs, mult: float) -> PricingInputs:
    """Temkinli: pazarın hareketinin %60'ı izlenir. Agresif: zamda az rakip payı düşülmez, hesabın tamamı istenir."""
    level = inp.own_level
    if mult < 1:
        return replace(inp, **{k: level + (v - level) * mult for k in ("market_price", "market_raw", "market_low", "market_high") if (v := getattr(inp, k))})
    return replace(inp, market_price=max(inp.market_price, inp.market_raw or 0))


def compute(inp: PricingInputs, weights: dict | None = None) -> PricingResult:
    w = {**DEFAULT_WEIGHTS, **(weights or {})}
    mult = STRATEGY_MULT.get(inp.strategy, 1.0)
    if inp.market_price and inp.own_level and mult != 1 and not inp.normal and not inp.evidence:  # bu iki kuralda strateji değişikliğin payını belirler
        inp = _with_strategy(inp, mult)
    use_w = len(inp.comp_weights) == len(inp.comp_prices) and bool(inp.comp_weights)
    kept = [(p, (inp.comp_weights[i] if use_w else 1.0)) for i, p in enumerate(inp.comp_prices) if p and p > 0]
    prices = [p for p, _ in kept]
    cw = [w_ for _, w_ in kept] if use_w else []
    noise = inp.market_noise if inp.market_noise is not None else UNKNOWN_NOISE
    evidence = max(inp.comp_known, len(prices) + inp.comp_gone)  # dolan rakip de pazarı gösterir
    confidence = "high" if evidence >= 4 and noise <= 0.08 else "medium" if evidence >= EVIDENCE else "low"
    move = inp.market_price / inp.own_level - 1 if inp.market_price and inp.own_level and evidence >= EVIDENCE else 0.0
    busy = move >= BUSY_MOVE or evidence >= COMPRESSION_MIN_HOTELS and (inp.comp_gone if inp.comp_extra is None else inp.comp_extra) / evidence >= BUSY_GONE
    rule = None
    if inp.normal or inp.evidence:
        now = normal_price.Market(inp.market_price / (inp.own_level * inp.market_shift) - 1 if inp.market_price and inp.own_level else 0.0,
                                  inp.comp_gone if inp.comp_extra is None else inp.comp_extra, inp.comp_gone, evidence, inp.market_shift)
        idle = inp.lead_days <= LAST_DAYS and inp.own_occ is not None and inp.own_occ < EMPTY_OCC and (inp.comp_occ or 0) < FULL_OCC and not busy
        if inp.normal:
            rule = normal_price.night(inp.own_price, inp.normal, inp.own_level, 0.0 if idle else normal_price.squeeze(now, mult))
        else:
            rule = calendar_price.night(inp.own_price, inp.evidence, now, inp.market_price if evidence >= EVIDENCE else None, inp.own_level,
                                        special=inp.special_night, lead=inp.lead_days, bold=mult, idle=idle)
    if rule:  # talep skoru, doluluk tahmini gibi küçük ayarlar bu kurallarda yoktur; normal fiyat üst sınırdan da önce gelir
        w = {**w, **dict.fromkeys(ADJUSTMENTS, 0.0)}
        inp = replace(inp, max_price=max(inp.max_price, rule.typed or 0) if inp.max_price else None)
    if confidence == "high" and inp.level_factor is not None and abs(inp.level_factor - 1) >= 0.04 and inp.level_known < SURE_LEVEL:
        confidence = "medium"  # düzey düzeltmesi henüz az geceyle öğrenildi
    # Otelin konumlaması (0,5–1,8) × odanın otelin en ucuz odasına oranı
    pi_cat = max(0.5, min(1.8, inp.position_index or 1.0))
    premium = max(1.0, min(6.0, inp.room_premium or 1.0))
    pi = pi_cat * premium
    if prices:
        # Rakip dağılımı otelin konumlama endeksiyle ölçeklenir (ör. pansiyon ile resort aynı fiyatlanmaz).
        # Size daha çok benzeyen rakip (benzerlik skoru, onayınız) dağılımda daha ağır basar.
        # Otelin rakiplere göre olağan farkı biliniyorsa çıkış noktası odur; bilinmiyorsa konumlama endeksi kullanılır.
        if inp.market_price:
            pi = inp.market_price / weighted_quantile(prices, cw, 0.5)
        median = weighted_quantile(prices, cw, 0.5) * pi
        p25, p75, p90 = (weighted_quantile(prices, cw, q) * pi for q in (0.25, 0.75, 0.9))
    elif inp.market_price:  # rakiplerin hepsi dolu: kıyaslanacak fiyat yok ama gece güçlü (market_level)
        pi, median = 1.0, inp.market_price
        p25, p75, p90 = median * 0.85, median * 1.15, median * 1.3
    else:
        median = inp.fallback_price or inp.own_price or 80.0
        p25, p75, p90 = median * 0.85, median * 1.15, median * 1.3

    if inp.comp_pairs:
        pairs = [(a, b) for a, b in inp.comp_pairs if a and b]
        median_change = round((statistics.median(a for a, _ in pairs) / statistics.median(b for _, b in pairs) - 1) * 100, 1) if pairs else None
    else:
        prev = [p for p in inp.comp_prices_prev if p and p > 0]
        median_change = round((statistics.median(prices) / statistics.median(prev) - 1) * 100, 1) if prev and prices else None

    # Oda sayısı bilinmiyorsa fiyatsız rakipler yalnız pazar sıkışmasında sayılır, burada ikinci kez değil
    pressure = inventory_pressure(inp.comp_avail_now, inp.comp_avail_prev, inp.comp_closed if inp.comp_avail_now else 0)
    adj_demand = w["demand"] * (inp.demand_score - 50) / 50
    adj_inv = w["inventory"] * pressure
    adj_season = w["season"] * (inp.season_coef - 1)
    adj_occ, adj_compress = occupancy_adjustment(inp.own_occ, inp.comp_occ, inp.lead_days,
                                                 w.get("occupancy", 0.0), w.get("compression", 0.0),
                                                 inp.compression)
    adj_pace = pace_adjustment(inp.own_occ, inp.expected_occ, w.get("pace", 0.0))
    factor = 1 + ((inp.level_factor or 1.0) * inp.scarcity * (1 + inp.trial) - 1) * min(1.0, mult)  # temkinli strateji düzeltmeyi de küçültür
    if inp.level_factor is not None:  # satış hızı talep modelinde zaten sayıldı
        adj_occ = adj_pace = 0.0
    total = max(-w["max_down"], min(w["max_up"],
                                    mult * (adj_demand + adj_inv + adj_season + adj_occ + adj_compress + adj_pace)))
    raw = median * (1 + total)

    floor = p25 * (1 - inp.floor_below_p25_pct / 100)
    margin = inp.ceiling_margin_pct / 100 + max(0.0, inp.season_coef - 1) * 0.20  # yüksek sezonda marj artar
    wtp_upper = p90
    ceiling = max(wtp_upper * (1 + margin), floor)
    target = max(floor, min(ceiling, raw))
    if inp.own_price and inp.market_price and inp.market_raw and not inp.sales_change:
        # Fiyat zaten hesapların arasındaysa (temkinli ile tam, yakın geceler ile yerleşik konum) dokunulmaz; değilse en yakın hesaba gidilir
        full, low, high = (max(floor, min(ceiling, target * x / inp.market_price)) for x in (inp.market_raw, inp.market_low or inp.market_raw, inp.market_high or inp.market_raw))
        target = inp.own_price if low <= inp.own_price <= high else max(min(target, full), min(max(target, full), inp.own_price))
    market_target = target
    if inp.sales_change and inp.own_price:
        # otelin satışı bu gecenin en çok kazandıran fiyatını doğrudan söylüyor; pazar hesabı yalnız gerekçede kalır
        target, noise_now = inp.own_price * (1 + (inp.sales_change - 1) * min(1.0, mult)), 0.0
    elif inp.level_factor is not None:
        target, noise_now = target * factor, noise * LEARNED_NOISE
    else:
        noise_now = noise
    lead = min(inp.lead_days, EARLY_LEAD) if inp.level_factor is not None else inp.lead_days  # gelecek talep modelde: indirim ertelenmez
    up, down = (SALES_UP, SALES_DOWN) if inp.sales_change else (STEP_UP, STEP_DOWN)
    up, down = max(up, min(FARTHEST_UP, move * MOVE_UP)), max(down, min(FARTHEST_DOWN, -move * MOVE_DOWN))
    if inp.own_price and inp.own_level and target > inp.own_price and inp.lead_days > LAST_DAYS:
        up = max(up, min(target, inp.own_level) / inp.own_price - 1)  # otelin kendi alışılmış fiyatına dönmek risk değildir, adım adım yapılmaz
    settled, guard = settle(target, inp.own_price, noise_now if prices or inp.market_price else UNKNOWN_NOISE, lead, inp.own_occ, inp.comp_occ,
                            inp.special_night, up, down, busy)
    if inp.own_price and inp.own_level and guard in (None, "step") and (
            min(target, inp.own_level) >= WRONG_LOW * inp.own_price or inp.own_price >= WRONG_HIGH * max(target, inp.own_level)):
        settled, guard = target, "wrong"  # 1000 yerine 100 yazılmış gibi: adım adım düzeltmenin anlamı yok
    if rule:
        target = market_target = rule.base
        settled, guard = target * (1 + rule.rise), "wrong" if rule.wrong else None
        if inp.own_price and not rule.wrong:
            if inp.evidence and rule.full:
                settled, guard = inp.own_price, "type_full"
            elif inp.evidence and inp.room_cost and settled < min(inp.own_price, inp.room_cost):
                settled, guard = min(inp.own_price, inp.room_cost), "cost"
            elif inp.own_occ is not None and inp.own_occ >= FULL_OCC and inp.own_price > settled:
                settled, guard = inp.own_price, "full"
            elif idle and normal_price.squeeze(now, mult):
                guard = "empty"
    if inp.upper_room and inp.own_price:
        settled, guard = inp.own_price, "upper_room"
    if inp.control and inp.own_price:
        settled, guard = inp.own_price, "control"
    if rule:
        settled = max(settled, rule.typed or 0)
    # Mevcut fiyat aralığın dışındaysa öneri ona doğru adım atar; aralık da öneriyi içine alır
    floor, ceiling = min(rule.base, settled) if rule else min(floor, settled), max(ceiling, settled)
    # Otelin kendi sınırları olmasaydı çıkacak fiyat (sınır öneriyi tutuyorsa otelciye söylenir)
    least = rule.typed or 0 if rule else 0
    unconstrained = _whole_over(settled, least)
    limited_by = None
    if inp.min_price and unconstrained < inp.min_price * 0.99:
        limited_by = "min_price"
    elif inp.max_price and unconstrained > inp.max_price * 1.01:
        limited_by = "max_price"
    if inp.min_price:
        floor = max(floor, inp.min_price)
    if inp.max_price:  # otelin üst sınırı her hesaptan önce gelir
        ceiling = min(ceiling, inp.max_price)
        floor = min(floor, max(ceiling, inp.min_price or 0))
    if ceiling < floor:
        ceiling = floor
    price = _whole_over(max(floor, min(ceiling, settled)), least)
    floor, ceiling = _whole_over(floor, least), _whole_over(ceiling, least)
    price = max(floor, min(ceiling, price))
    if inp.own_price and decide_action(max(floor, min(ceiling, settled)), inp.own_price) == "hold" and floor <= inp.own_price <= ceiling:
        price = _whole_over(inp.own_price, least)  # 13,4 €'yu 13'e yuvarlamak "indir" demek değildir
        if decide_action(price, inp.own_price) != "hold":
            price = inp.own_price
    clamped = "floor" if price == floor and raw < floor else "ceiling" if price == ceiling and raw > ceiling else None
    market_move = round(inp.market_price / (inp.own_level * (inp.market_shift if rule else 1.0)) - 1, 3) if inp.market_price and inp.own_level else None

    change_vs_own = round((price / inp.own_price - 1) * 100, 1) if inp.own_price else None
    change_vs_median = round((price / (median / pi) - 1) * 100, 1) if prices else None
    action = decide_action(price, inp.own_price)
    scenario, headline = pick_scenario(
        action=action, busy=(inp.comp_gone, evidence) if busy else None, anchor=median if prices or inp.market_price else None, limited_by=limited_by, unconstrained=unconstrained, own_occ=inp.own_occ, comp_occ=inp.comp_occ,
        expected_occ=inp.expected_occ, median_change=median_change, demand_score=inp.demand_score,
        compression=inp.compression, market_move=market_move, guard=guard, level=inp.level_factor,
        scarcity=inp.scarcity, demand_rooms=inp.demand_rooms, rooms=inp.rooms, trial=inp.trial, own_price=inp.own_price, own_level=inp.own_level, upper_room=inp.upper_room)
    if rule and scenario not in ("control", "limit_min", "limit_max", "upper_room") and guard not in ("full", "empty"):
        compared = bool(prices or inp.market_price)
        scenario, headline = (normal_price.reason(rule, now, action, inp.own_price, inp.own_level, compared) if inp.normal
                              else calendar_price.reason(rule, inp.evidence, now, action, inp.own_price, compared, inp.weekend))
    elif (inp.normal or inp.evidence) and not rule:
        scenario, headline = "no_normal", "Fiyatınızı göremiyoruz; bu yalnız rakip fiyatlarına göre bir tahmin" + (". Ayarlar'dan normal fiyatınızı girin" if inp.normal else "")

    if inp.city_event and action != "lower" and scenario not in ("control", "limit_min", "limit_max", "upper_room", "wrong_price", "hold_empty", "type_full", "below_normal"):
        headline += f"; bu tarihte şehirde {inp.city_event} var"

    parts = []
    if not prices:
        parts.append(f"{evidence} rakibin {inp.comp_gone} tanesi bu gece satışta görünmüyor; öneri alışılmış fiyatınızın üstünde tutuldu" if inp.market_price else "Kıyas için yeterli rakip fiyatı yok; öneri kendi fiyatınız, talep ve sezona dayanıyor")
    elif median_change is not None and abs(median_change) >= 1:
        parts.append(f"Rakip medyan fiyat son 7 günde %{abs(median_change):.0f} {'arttı' if median_change > 0 else 'azaldı'}")
    else:
        parts.append("Rakip medyan fiyat son 7 günde yatay")
    if inp.comp_occ is not None and inp.own_occ is not None:
        parts.append(f"tahmini doluluk sizde %{inp.own_occ * 100:.0f}, rakiplerde %{inp.comp_occ * 100:.0f}")
    elif inp.comp_occ is not None:
        parts.append(f"rakiplerin tahmini doluluğu %{inp.comp_occ * 100:.0f}")
    if inp.comp_occ is not None and inp.comp_occ >= 0.85:
        parts.append("pazar sıkışıyor")
    parts.append(f"talep skoru {demand_level(inp.demand_score).lower()} ({inp.demand_score:.0f})")
    if inp.city_event:
        parts.append(f"bu tarihte şehirde {inp.city_event} var")
    if abs(pressure) >= 0.15:
        parts.append("rakiplerde kalan oda hızla azalıyor" if pressure > 0 else "rakiplerde kalan oda artıyor")
    parts.append(season_label(inp.season_coef).lower())
    if abs(pi_cat - 1) >= 0.05:
        parts.append(f"konumlama endeksi {pi_cat:.2f} (fiyatınız tarihsel olarak rakip medyanının %{pi_cat * 100:.0f} düzeyinde)".replace(".", ",", 1))
    if premium >= 1.05:
        parts.append(f"bu oda en ucuz odanızdan %{(premium - 1) * 100:.0f} pahalı")
    if change_vs_own is not None:
        parts.append(f"öneri mevcut fiyatınıza göre {'+' if change_vs_own >= 0 else '−'}\u2060%{abs(change_vs_own):.0f}")
    elif change_vs_median is not None:
        parts.append(f"öneri rakip medyanına göre {'+' if change_vs_median >= 0 else '−'}\u2060%{abs(change_vs_median):.0f}")
    parts.append(f"taban €{floor:.0f}, tavan €{ceiling:.0f}")
    text = ", ".join(parts) + "."
    text = text[0].upper() + text[1:]

    rationale = {
        "text": text,
        "comp_count": len(prices),
        "comp_median": round(median / pi, 2) if prices else None,  # rakip yoksa uydurma medyan gösterilmez
        "anchor_price": round(median, 2),
        "own_level": round(inp.own_level, 2) if inp.own_level else None,
        "market_move_pct": round(market_move * 100, 1) if market_move is not None else None,
        "market_noise_pct": round(noise * 100, 1) if prices else None,
        "market_target": round(market_target, 2),  # otelin kendi satışı eklenmeden önceki hesap
        "target_price": round(target, 2),  # mevcut fiyata yaklaştırılmadan önceki hesap
        "level_factor": round(inp.level_factor, 3) if inp.level_factor is not None else None,
        "scarcity": round(inp.scarcity, 3),
        "trial_pct": round(inp.trial * 100, 1),
        "demand_rooms": inp.demand_rooms,
        "rooms": inp.rooms,
        "guard": guard,
        "normal": rule.note() if rule and inp.normal else None,
        "calendar": rule.note() | inp.evidence.note() if rule and inp.evidence else None,
        "position_index": round(pi_cat, 3),
        "room_premium": round(premium, 3),
        "comp_p25": round(p25 / pi, 2) if prices else None,
        "comp_p75": round(p75 / pi, 2) if prices else None,
        "comp_p90": round(p90 / pi, 2) if prices else None,
        "comp_min": round(min(prices), 2) if prices else None,
        "comp_max": round(max(prices), 2) if prices else None,
        "comp_median_change_7d_pct": median_change,
        "demand_score": round(inp.demand_score, 1),
        "demand_level": demand_level(inp.demand_score),
        "season_coef": round(inp.season_coef, 3),
        "season_label": season_label(inp.season_coef),
        "inventory_pressure": pressure,
        "comp_closed": inp.comp_closed,
        "adjustments_pct": {
            "demand": round(mult * adj_demand * 100, 2),
            "inventory": round(mult * adj_inv * 100, 2),
            "season": round(mult * adj_season * 100, 2),
            "occupancy": round(mult * adj_occ * 100, 2),
            "compression": round(mult * adj_compress * 100, 2),
            "pace": round(mult * adj_pace * 100, 2),
            "total": round(total * 100, 2),
        },
        "action": action,
        "scenario": scenario,
        "headline": headline,
        "expected_occ": inp.expected_occ,
        "pace_gap": round(inp.own_occ - inp.expected_occ, 3) if inp.own_occ is not None and inp.expected_occ is not None else None,
        "limited_by": limited_by,
        "unconstrained_price": unconstrained,
        "weighted_comps": bool(cw),
        "own_occ": inp.own_occ,
        "comp_occ": inp.comp_occ,
        "compression": inp.compression,
        "own_occ_7d": inp.own_occ_7d,
        "comp_occ_7d": inp.comp_occ_7d,
        "occ_note": "Doluluk satış kanalındaki açık oda sayısından tahmin edilir; kesin değer değildir.",
        "strategy": inp.strategy,
        "own_price": inp.own_price,
        "change_vs_own_pct": change_vs_own,
        "change_vs_median_pct": change_vs_median,
        "wtp_upper_estimate": round(wtp_upper, 2),
        "wtp_note": "Ödeme istekliliği üst sınırı yalnızca rakip fiyat dağılımından (P90) tahmin edilir; dönüşüm verisi yoktur.",
        "clamped": clamped,
        "confidence": confidence,
        "busy": {"gone": inp.comp_gone, "of": evidence} if busy else None,
        "lead_days": inp.lead_days,
    }
    return PricingResult(float(price), float(floor), float(ceiling), rationale)


def position_index(db: Session, hotel_id: int, comp_ids: list[int], category: str, as_of: date,
                   lookback: int = 60, default: float | None = 1.0) -> float | None:
    """Otelin son 60 gündeki fiyatının aynı tarihlerdeki rakip medyanına oranı (medyan).
    Abonelik sonrası önerilere uyum bu endeksi zamanla öneriye yaklaştırır; bu yüzden
    yalnızca as_of öncesi gözlenen veri kullanılır."""
    start, end = as_of - timedelta(days=lookback), as_of + timedelta(days=30)
    prices = category_price_by_hotel(db, [hotel_id, *comp_ids], category, start, end, as_of)
    return _position(prices.get(hotel_id, {}), prices, comp_ids, default)


def _position(own: dict, comps: dict, comp_ids: list[int], default: float | None) -> float | None:
    ratios = []
    for d, o in own.items():
        if not o.price_eur:
            continue
        cp = [comps[c][d].price_eur for c in comp_ids if d in comps.get(c, {}) and comps[c][d].price_eur]
        if len(cp) >= 2:
            ratios.append(o.price_eur / statistics.median(cp))
    if len(ratios) < 5:
        return default
    return round(statistics.median(ratios), 3)


def _fresh(obs: dict, as_of: date) -> dict:
    """Gelecek geceler için eski gözlemleri ayıklar: haftalardır taranamayan otelin fiyatı bugünün pazarı değildir."""
    since = as_of - timedelta(days=STALE_DAYS)
    return {k: o for k, o in obs.items() if (k[1] if isinstance(k, tuple) else k) < as_of or o.observed_at.date() >= since}


def _nearby_calendar(occ: dict[date, float], night: date) -> float | None:
    """Rezervasyon geçmişi yokken beklenen doluluk: otel takvimindeki komşu gecelerin (±10 gün) ortancası."""
    if night not in occ:
        return None
    near = [v for d, v in occ.items() if d != night and abs((d - night).days) <= 10]
    return round(statistics.median(near), 3) if len(near) >= 7 else None


def load_weights(db: Session) -> dict:
    row = db.get(AppSetting, "pricing_weights")
    return {**DEFAULT_WEIGHTS, **(row.value if row and isinstance(row.value, dict) else {})}


def current_model_version(db: Session) -> str:
    row = db.get(AppSetting, "model_version")
    return str(row.value) if row and row.value else MODEL_VERSION


def generate_for_hotel(
    db: Session, hotel: Hotel, start: date, end: date, as_of: date | None = None, persist: bool = True,
    created_at=None, coefs: list[float] | None = None, weights: dict | None = None, category: str | None = None,
    own_sales: bool = True,
) -> list[PriceSuggestion]:
    """category verilirse yalnız o kategorideki odalar için öneri üretilir. own_sales=False: otelin takvimindeki satıştan
    öğrenilen düzey, takvim kuralı ve normal fiyat kuralı katılmaz (geçmiş test yalnız pazar tahminini sınar)."""
    as_of = as_of or date.today()
    comp_ids = compset_ids(db, hotel.id)
    if not comp_ids:
        build_compset(db, hotel, today=as_of)
        comp_ids = compset_ids(db, hotel.id)
    comps = list(db.execute(select(CompetitorSet).where(CompetitorSet.hotel_id == hotel.id)).scalars())
    # Rakibin fiyatı otelin kapsamına çevrilir (kahvaltı); her şey dahil otel yalnız kendi gibilerle kıyaslanır
    same = offers.match(db, hotel, list(db.execute(select(Hotel).where(Hotel.id.in_(comp_ids))).scalars()))
    every, comp_ids = comp_ids, same.comparable(comp_ids, {c.competitor_hotel_id for c in comps if c.is_manual or c.feedback == "confirmed"})
    hs: HotelSettings | None = hotel.settings
    weights = weights or load_weights(db)
    version = current_model_version(db)
    demand = demand_map(db, hotel.province, start, end)
    if coefs is None:
        coefs = monthly_coefficients(db, hotel.province, hotel.district, today=as_of)["coef"]
    all_rts = list(db.execute(select(RoomType).where(RoomType.hotel_id == hotel.id)).scalars())
    own_rts = [r for r in all_rts if category is None or r.category == category]
    wide_start, wide_end = min(start, as_of) - timedelta(days=WINDOW_BACK), end + timedelta(days=WINDOW_AHEAD)
    own_latest = _fresh(latest_observations(db, [r.id for r in all_rts], wide_start, wide_end, as_of), as_of)
    # Rakiplerle yalnız en ucuz oda kıyaslanır; diğer odaların önerisi otelin kendi oda farkından gelir. Rakibin odasına verdiği ad önemsizdir.
    base, ratios, read_only = offers.room_ratios(db, hotel, wide_start, wide_end, as_of)
    own_prices: dict[int, dict[date, float]] = {}
    for (rid, d), o in own_latest.items():
        if o.price_eur:
            own_prices.setdefault(rid, {})[d] = o.price_eur
    occ = compset_occupancy(db, hotel.id, comp_ids, start, end, as_of)
    calendar_occ = ical.own_occupancy(db, hotel, start - timedelta(days=10), end + timedelta(days=10))
    # Rezervasyon hızı: otelin kendi geçmişinden, kalan güne göre beklenen doluluk eğrisi
    curves, curve_days = pace_curve(db, hotel.id, as_of)
    hist_coef = sum(coefficient_for(coefs, x) * w for x, w in curve_days.items()) / sum(curve_days.values()) if curve_days else 1.0
    # Rakip ağırlığı: benzerlik skoru + otelin onayı (elle eklenen ve onaylanan rakip daha ağır basar)
    comp_w: dict[int, float] = {}
    for c in comps:
        w_c = 0.5 + float(c.similarity_score) if c.similarity_score is not None else 1.0
        if c.is_manual or c.feedback == "confirmed":
            w_c *= 1.25
        comp_w[c.competitor_hotel_id] = round(w_c, 3)

    learned = plan_hotel(db, hotel, as_of, start, end, comp_w) if own_sales else HotelPlan()

    out: list[PriceSuggestion] = []
    if base is None:
        return out
    seen = offers.scaled(category_price_by_hotel(db, [hotel.id, *comp_ids], "standard", wide_start, wide_end, as_of), same.factor)
    pi = _position({d: o for d, o in seen.get(hotel.id, {}).items() if d <= as_of + timedelta(days=30)}, seen, comp_ids, None)
    now = {c: _fresh(seen.get(c, {}), as_of) for c in comp_ids}
    prev = offers.scaled(category_price_by_hotel(db, comp_ids, "standard", start, end, as_of - timedelta(days=7)), same.factor)
    rival_prices = {c: {d: o.price_eur for d, o in v.items() if o.price_eur} for c, v in now.items()}
    gone = sold_out({c: {d: o for d, o in v.items() if d >= start} for c, v in now.items()}, comp_ids, as_of)
    squeeze = market_compression({c: {d: o for d, o in v.items() if d >= start} for c, v in now.items()}, comp_ids, as_of)

    before = {}  # önceki haftalarda görülen fiyatlar: pazarın topluca kayması bunlarla anlaşılır
    for back in (*LOOKS, *EARLY_LOOKS):
        if back in EARLY_LOOKS and any(b in before for b in LOOKS):
            break
        then = as_of - timedelta(days=back)
        old = offers.scaled(category_price_by_hotel(db, [hotel.id, *comp_ids], "standard", max(then, start - timedelta(days=back + LEAD_BAND)), end, then), same.factor)
        priced = {h: {d: o.price_eur for d, o in v.items() if o.price_eur and (then - o.observed_at.date()).days <= 3} for h, v in old.items()}
        if priced.get(hotel.id):
            before[back] = (priced.pop(hotel.id), priced)

    # Satışı sayılamayan otelin kendi koyduğu fiyatlar, önerilerimiz çıkarılmış. iCal paylaşmıyorsa normal fiyat kuralı
    # (normal_price), paylaşıyorsa takvimin gösterdiği kanıt (calendar_price)
    whole = ical.hotel_calendar(db, hotel, as_of) if own_sales else None
    types = ical.type_calendars(db, hotel, as_of) if whole else {}
    average = average_full(db, hotel, as_of) if own_sales and not whole else None
    typed = normal_price.typed_prices(db, [r.id for r in all_rts]) if own_sales else {}
    notes = normal_price.last_notes(db, [r.id for r in all_rts], min(wide_start, as_of - timedelta(days=max(LOOKS))), wide_end, as_of, "calendar" if whole else "normal") if own_sales else {}
    chosen = calendar_price.own_choice if whole else normal_price.unraised
    mine = own_prices.get(base.id, {})
    if own_sales:
        mine = {d: chosen(p, notes.get((base.id, d)))[0] for d, p in mine.items()}
        if base.id in typed and len(mine) < MIN_COMMON:  # fiyatı Google'da görülmeyen otel: rakiplerin oynaması yazılan fiyata göre ölçülür
            mine = {wide_start + timedelta(days=i): typed[base.id] for i in range((wide_end - wide_start).days + 1)}
    ladder = typed.get(base.id) or (statistics.median(mine.values()) if mine else None)
    unseen = {r: round(p / ladder, 3) for r, p in typed.items() if r not in ratios and ladder}  # fiyatı hiç görülmeyen oda: farkı yazılan fiyatlardan
    moved, gap, spent = 0.0, None, None
    if whole:
        before = {b: ({d: chosen(p, notes.get((base.id, d)))[0] for d, p in own.items()}, theirs) for b, (own, theirs) in before.items()}
        moved = market_moved(mine, rival_prices, before)
        gap = guest_scores.gap(db, hotel, mine, as_of) if same.own != "all" else None
        spent = room_cost(db, hotel.id)

    def night(d: date) -> tuple[PricingInputs, dict | None]:
        """En ucuz odanın o geceki girdileri."""
        comp_now = [now.get(c, {}).get(d) for c in comp_ids]
        comp_prev = [prev.get(c, {}).get(d) for c in comp_ids]
        closed = sum(1 for o in comp_now if o is not None and o.price_eur is None)
        own = own_latest.get((base.id, d))
        ds = demand.get(d)
        level = market_level(mine, rival_prices, d, comp_w, gone=gone.get(d, (0, 0))[0], extra=unusual_gone(gone, d), today=as_of, seen=before)
        expected = expected_occupancy(curves, d, (d - as_of).days,
                                      coefficient_for(coefs, d) / hist_coef if hist_coef else 1.0)
        if expected is None:
            expected = _nearby_calendar(calendar_occ, d)
        lesson = learned.nights.get(d)
        inp = PricingInputs(
            comp_prices=[o.price_eur for o in comp_now if o and o.price_eur],
            comp_prices_prev=[o.price_eur for o in comp_prev if o and o.price_eur],
            comp_pairs=[(o.price_eur, p.price_eur) for o, p in zip(comp_now, comp_prev)
                        if o and p and o.price_eur and p.price_eur],
            comp_avail_now=[o.available for o, p in zip(comp_now, comp_prev) if o and p and o.available is not None],
            comp_avail_prev=[p.available for o, p in zip(comp_now, comp_prev) if o and p and o.available is not None],
            comp_closed=closed,
            comp_gone=gone.get(d, (0, 0))[0],
            comp_extra=unusual_gone(gone, d),
            comp_known=gone.get(d, (0, 0))[1],
            demand_score=float(ds.demand_score) if ds else 50.0,
            city_event=city_event(ds, hotel.district),
            season_coef=coefficient_for(coefs, d),
            own_price=own.price_eur if own else None,
            lead_days=(d - as_of).days,
            strategy=hs.strategy if hs else "balanced",
            min_price=float(hs.min_price_eur) if hs and hs.min_price_eur else None,
            max_price=float(hs.max_price_eur) if hs and hs.max_price_eur else None,
            floor_below_p25_pct=float(hs.floor_below_p25_pct) if hs else 10.0,
            ceiling_margin_pct=float(hs.ceiling_margin_pct) if hs else 5.0,
            position_index=pi if pi is not None else 1.0,
            market_price=level.price if level else None,
            market_raw=level.raw if level else None,
            market_low=level.low if level else None,
            market_high=level.high if level else None,
            market_noise=level.noise if level else None,
            own_level=level.own_level if level else None,
            special_night=is_special(ds),
            level_factor=lesson.level if lesson else None,
            level_known=learned.fit.known if lesson else 1.0,
            scarcity=lesson.scarcity if lesson else 1.0,
            trial=lesson.trial if lesson else 0.0,
            sales_change=lesson.change if lesson else None,
            market_shift=level.shift if level else 1.0,
            weekend=d.weekday() in (4, 5),
            demand_rooms=lesson.advice.demand if lesson else None,
            rooms=learned.rooms or None,
            control=d in learned.held,
            own_occ=calendar_occ[d] if d in calendar_occ else (occ.get(d) or {}).get("own"),
            comp_occ=(occ.get(d) or {}).get("comp"),
            own_occ_7d=(occ.get(d) or {}).get("own_7d"),
            comp_occ_7d=(occ.get(d) or {}).get("comp_7d"),
            compression=squeeze.get(d),
            expected_occ=expected,
            comp_weights=[comp_w.get(c, 1.0) for c, o in zip(comp_ids, comp_now) if o and o.price_eur],
        )
        if inp.own_price and inp.market_price and inp.own_price >= UPPER_ROOM * inp.market_price:
            inp.upper_room = next((r.raw_name for r in all_rts if r.id in read_only and ratios[r.id] >= UPPER_ROOM
                                   and abs(inp.own_price / inp.market_price / ratios[r.id] - 1) <= 0.08), None)
        if len(inp.comp_prices) < MIN_COMPS:
            # Tek rakiple piyasa kıyası yapılmaz: o fiyat piyasayı temsil etmez
            inp.comp_prices, inp.comp_weights = [], []
        return inp, same.note([c for c, o in zip(comp_ids, comp_now) if o and o.price_eur])

    partial = bool(whole and hotel.room_count and calendar_rooms(db, hotel.id) < hotel.room_count * ical.MIN_COVERAGE)

    def shown(rt: RoomType, d: date) -> calendar_price.Evidence:
        cal, back = types.get(rt.id, whole), calendar_price.WINDOW
        if partial and rt.id not in types:
            return calendar_price.Evidence(gap=gap, moved=moved, by_type=False, partial=True, last=notes.get((rt.id, d)))
        return calendar_price.Evidence(d in cal.closed, cal.filled(as_of, back, d), cal.filled(as_of, back), gap, moved, rt.id in types, last=notes.get((rt.id, d)))

    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    nights = {d: night(d) for d in days}
    for rt in own_rts:
        ratio = ratios.get(rt.id) or unseen.get(rt.id)
        if ratio is None:
            continue  # odanın en ucuz odaya göre farkı bilinmiyor: uydurma öneri verilmez
        for d in days:
            first, note = nights[d]
            by_rule = own_sales and d not in learned.nights
            if rt.id in unseen and not by_rule:
                continue
            own = own_latest.get((rt.id, d))
            usual = first.own_level if first.upper_room else first.own_price  # görünen fiyat üst odanınsa en ucuz odanınki bilinmiyor
            own_price = own.price_eur if own else usual * ratio if rt.id in read_only and usual else None
            if not first.comp_prices and own_price is None and not first.market_price and rt.id not in typed:
                continue  # ne rakip fiyatı ne kendi fiyatınız var: uydurma bir sayı önermek yerine o gün boş kalır
            inp = replace(first, own_price=own_price, upper_room=first.upper_room if rt.id == base.id else None, room_premium=ratio, market_price=first.market_price * ratio if first.market_price else None,
                          **{k: v * ratio for k in ("market_raw", "market_low", "market_high") if (v := getattr(first, k))},
                          own_level=first.own_level * ratio if first.own_level else None,
                          normal=normal_price.Rule(typed.get(rt.id), notes.get((rt.id, d)), average) if by_rule and not whole else None,
                          evidence=shown(rt, d) if by_rule and whole else None, room_cost=spent / (1 - COMMISSION) if spent else None)
            res = compute(inp, weights)
            ds = demand.get(d)
            res.rationale["as_of"] = as_of.isoformat()
            res.rationale["board"] = {**note, "left_out": len(every) - len(comp_ids)} if note else None
            if rt.id != base.id:
                res.rationale["room"] = {"ratio": ratio, "base": base.raw_name, "read": rt.id in read_only}
            res.rationale["demand_components"] = ds.components if ds else None
            s = PriceSuggestion(
                room_type_id=rt.id, stay_date=d, suggested_price=res.price, price_floor=res.floor,
                price_ceiling=res.ceiling, rationale=res.rationale, model_version=version,
            )
            if created_at is not None:
                s.created_at = created_at
            out.append(s)
    if persist:
        db.add_all(out)
        db.flush()
    return out
