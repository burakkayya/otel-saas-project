"""Etki ölçümü: başka otel taramadan, otelin kendi içinde kontrol grubu.

İlk iki ay sekiz haftada bir, sonra on altı haftada bir, hafta içi ve hafta sonu için ayrı ayrı kurayla "karşılaştırma gecesi"
seçilir (demand_model.arm); o gecelerde otel kendi fiyatında kalır. Öneri verilen gecelerin oda başına geliri bunlarla
kıyaslanır. Hangi gecenin seçildiği kuraya bağlı olduğu için talep farkı iki tarafa eşit düşer.

Belirsizlik de kuradan hesaplanır: aynı geceler başka kuralarla bölünseydi fark ne kadar oynardı? Gerçek fark bu
oynamanın içindeyse "henüz ayırt edilemiyor" denir. Gelir, takvimde kapanan gecenin kapandığı günkü fiyatıdır; tahmindir.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from datetime import date

from app.services.demand_model import group_of, is_weekend

MIN_CONTROL_NIGHTS = 7   # ilk iki ayın kurası bu kadar gece ayırır
MIN_GROUPS = 2            # bir hafta içi, bir hafta sonu grubu: hata payı bu kadar az geceyle de doğru kalıyor (YAPILANLAR §23)
DRAWS = 400
Z90 = 1.645


@dataclass
class NightResult:
    night: date
    control: bool
    value: float  # oda başına gelir ÷ o gecenin pazar endeksi
    occ: float = 0.0  # dolan odaların payı (0–1)


Groups = list[dict[int, tuple[float, int]]]  # hafta → (gecelerin toplamı, gece sayısı)


def _sides(groups: Groups, pick: list[int]) -> tuple[float, float]:
    """(öneri gecelerinin, karşılaştırma gecelerinin) gece ortalaması; her grup kendi içinde kıyaslanır."""
    with_, without, nights = 0.0, 0.0, 0
    for g, control in zip(groups, pick):
        total, n = sum(s for s, _ in g.values()), sum(k for _, k in g.values())
        base, k = g[control]
        with_ += n * (total - base) / (n - k)
        without += n * base / k
        nights += n
    return with_ / nights, without / nights


def _ratio(with_: float, without: float) -> float | None:
    return math.log(with_ / without) if with_ > 0 and without > 0 else None


def _compare(groups: Groups, pick: list[int], gap, seed: int) -> tuple[float, float] | None:
    """(fark, belirsizliği): aynı geceler DRAWS kez başka kurayla bölünür, farkın kendiliğinden ne kadar oynadığına bakılır."""
    effect = gap(*_sides(groups, pick))
    if effect is None:
        return None
    rng = random.Random(seed)
    draws = [gap(*_sides(groups, [rng.choice(list(g)) for g in groups])) for _ in range(DRAWS)]
    draws = [d for d in draws if d is not None]
    drift = sum(draws) / max(1, len(draws))  # iki grubun gece sayısı farklı olduğu için oran sıfırda bile hafif artıya kayar
    return effect - drift, math.sqrt(sum((d - drift) ** 2 for d in draws) / max(1, len(draws)))


def measure(nights: list[NightResult], seed: int = 0, since: date | None = None) -> dict:
    """{status, effect_pct, low_pct, high_pct, significant, occ, n_control, n_suggested}. Etki oda başına gelir farkıdır (%);
    occ doluluk farkıdır (yüzde puan)."""
    cells: dict[tuple[int, bool], dict[int, list[NightResult]]] = {}
    for n in nights:
        first, _, at = group_of(n.night, since)
        cells.setdefault((first, is_weekend(n.night)), {}).setdefault(at, []).append(n)
    groups, filled, pick = [], [], []
    for weeks in cells.values():
        control = [w for w, ns in weeks.items() if ns[0].control]
        if len(control) != 1 or len(weeks) < 2:
            continue
        groups.append({w: (sum(x.value for x in ns), len(ns)) for w, ns in weeks.items()})
        filled.append({w: (sum(x.occ for x in ns), len(ns)) for w, ns in weeks.items()})
        pick.append(control[0])
    n_control = sum(g[p][1] for g, p in zip(groups, pick))
    n_all = sum(n for g in groups for _, n in g.values())
    out = {"status": "collecting", "n_control": n_control, "n_suggested": n_all - n_control, "need": MIN_CONTROL_NIGHTS}
    if n_control < MIN_CONTROL_NIGHTS or len(groups) < MIN_GROUPS:
        return out
    found = _compare(groups, pick, _ratio, seed)
    if found is None:
        return out
    effect, sd = found
    more, more_sd = _compare(filled, pick, lambda a, b: a - b, seed)
    ours, theirs = _sides(filled, pick)
    pct = lambda v: round((math.exp(v) - 1) * 100, 1)  # noqa: E731
    points = lambda v: round(v * 100, 1)  # noqa: E731
    occ = {"points": points(more), "low": points(more - Z90 * more_sd), "high": points(more + Z90 * more_sd),
           "significant": abs(more) > Z90 * more_sd, "suggested_pct": points(ours), "control_pct": points(theirs)}
    return {**out, "status": "ok", "occ": occ, "effect_pct": pct(effect), "low_pct": pct(effect - Z90 * sd), "high_pct": pct(effect + Z90 * sd),
            "log_effect": round(effect, 4), "log_sd": round(sd, 4), "significant": abs(effect) > Z90 * sd}


def pooled(results: list[dict]) -> dict | None:
    """Otellerin ölçümlerini birleştirir (kesinliği yüksek olan ağır basar): tek otelde görünmeyen etki birlikte görünür."""
    ok = [r for r in results if r.get("status") == "ok" and r.get("log_sd")]
    if len(ok) < 2:
        return None
    w = [1 / r["log_sd"] ** 2 for r in ok]
    mean = sum(r["log_effect"] * k for r, k in zip(ok, w)) / sum(w)
    sd = math.sqrt(1 / sum(w))
    pct = lambda v: round((math.exp(v) - 1) * 100, 1)  # noqa: E731
    return {"hotels": len(ok), "effect_pct": pct(mean), "low_pct": pct(mean - Z90 * sd), "high_pct": pct(mean + Z90 * sd),
            "significant": abs(mean) > Z90 * sd}
