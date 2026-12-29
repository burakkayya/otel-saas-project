"""Ekranlar için veri derleme (panel, pazar, admin özetleri)."""
from __future__ import annotations

import math
import statistics
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    ApiUsage,
    CompetitorSet,
    Hotel,
    JobRun,
    Plan,
    PriceSuggestion,
    RateSnapshot,
    RoiEstimate,
    RoomType,
    Subscription,
)
from app.services import offers, turkey_map
from app.services.demand import demand_map
from app.services.market import _aware, category_price_by_hotel, compset_ids, latest_observations
from app.services.regions import PROVINCES


def latest_suggestions(db: Session, rt_ids: list[int], start: date, end: date) -> dict[tuple[int, date], PriceSuggestion]:
    if not rt_ids:
        return {}
    rows = db.execute(
        select(PriceSuggestion).where(PriceSuggestion.room_type_id.in_(rt_ids), PriceSuggestion.stay_date >= start,
                                      PriceSuggestion.stay_date <= end)
        .order_by(PriceSuggestion.created_at, PriceSuggestion.id)
    ).scalars()
    out: dict[tuple[int, date], PriceSuggestion] = {}
    for s in rows:
        out[(s.room_type_id, s.stay_date)] = s
    return out


def primary_room_type(hotel: Hotel, category: str | None = None) -> RoomType | None:
    rts = sorted(hotel.room_types, key=lambda r: r.id)
    if category:
        for r in rts:
            if r.category == category:
                return r
    for pref in ("standard", "deluxe", "family", "suite", "other"):
        for r in rts:
            if r.category == pref:
                return r
    return rts[0] if rts else None


def row_action(suggested: float, own_price: float | None) -> str:
    """Güncel gözlenen fiyata göre tek fiil: raise / lower / hold / set."""
    from app.services.pricing import decide_action

    return decide_action(suggested, own_price)


def row_priority(change: float | None, own_occ: float | None, lead: int) -> float:
    """Hangi güne önce bakılmalı: fark büyük, satılacak oda çok ve tarih yakınsa öncelik yüksek."""
    if change is None:
        return 0.0
    rooms_left = 1 - own_occ if own_occ is not None else 0.5
    return round(abs(change) * (0.3 + rooms_left) / (1 + max(lead, 0) / 14), 2)


def suggestion_rows(db: Session, hotel: Hotel, start: date, end: date, category: str | None = None) -> list[dict]:
    rts = [r for r in hotel.room_types if not category or r.category == category]
    rt_ids = [r.id for r in rts]
    sugg = latest_suggestions(db, rt_ids, start, end)
    own = latest_observations(db, rt_ids, start, end)
    dm = demand_map(db, hotel.province, start, end)
    from app.services.outcomes import status_map

    outcomes = status_map(db, rt_ids, start, end)
    rows = []
    for rt in sorted(rts, key=lambda r: r.id):
        d = start
        while d <= end:
            s = sugg.get((rt.id, d))
            if s:
                o = own.get((rt.id, d))
                r = s.rationale or {}
                own_price = o.price_eur if o else r.get("own_price") if (r.get("room") or {}).get("read") else None  # fiyatı tek tek izlenmeyen oda: en ucuz oda × oda farkı
                change = round((float(s.suggested_price) / own_price - 1) * 100, 1) if own_price else None
                ds = dm.get(d)
                rows.append({
                    "id": s.id, "room_type": rt, "date": d, "suggested": float(s.suggested_price),
                    "floor": float(s.price_floor or 0), "ceiling": float(s.price_ceiling or 0),
                    "own": own_price, "own_available": o.available if o else None,
                    "change": change, "median": r.get("comp_median"), "demand": float(ds.demand_score) if ds else r.get("demand_score"),
                    "demand_level": r.get("demand_level"), "text": r.get("text"), "confidence": r.get("confidence"), "rationale": r,
                    "created_at": s.created_at, "season": r.get("season_label"),
                    "outcome": outcomes.get((rt.id, d)), "own_occ": r.get("own_occ"), "comp_occ": r.get("comp_occ"),
                    "expected_occ": r.get("expected_occ"), "scenario": r.get("scenario"),
                    "headline": r.get("headline"), "action": row_action(float(s.suggested_price), own_price),
                    "priority": row_priority(change, r.get("own_occ"), (d - date.today()).days),
                })
            d += timedelta(days=1)
    return rows


def market_grid(db: Session, hotel: Hotel, category: str, start: date, end: date, raw: bool = False) -> dict:
    """raw: rakip fiyatları kanalda göründüğü gibi (dışa aktarma); değilse otelin kapsamına çevrilmiş (kahvaltı farkı)."""
    comp = compset_ids(db, hotel.id)
    ids = [hotel.id] + comp
    prices = category_price_by_hotel(db, ids, category, start, end)
    prev = category_price_by_hotel(db, ids, category, start, end, as_of=date.today() - timedelta(days=7))
    hotels = {h.id: h for h in db.execute(select(Hotel).where(Hotel.id.in_(ids))).scalars()}
    same = offers.match(db, hotel, [h for i, h in hotels.items() if i != hotel.id])
    if not raw:
        prices, prev = offers.scaled(prices, same.factor), offers.scaled(prev, same.factor)
    dates = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    rows = []
    for hid in ids:
        cells = []
        for d in dates:
            o = prices.get(hid, {}).get(d)
            p = prev.get(hid, {}).get(d)
            cells.append({
                "price": o.price_eur if o else None, "available": o.available if o else None,
                "closed": bool(o and o.price_eur is None),
                "change": round((o.price_eur / p.price_eur - 1) * 100, 1) if o and p and o.price_eur and p.price_eur else None,
            })
        rows.append({"hotel": hotels.get(hid), "is_self": hid == hotel.id, "cells": cells, "converted": hid in same.factor})
    medians, p25s, p75s, own_series = [], [], [], []
    for i in range(len(dates)):
        vals = [r["cells"][i]["price"] for r in rows if not r["is_self"] and r["cells"][i]["price"]]
        if vals:
            vals.sort()
            medians.append(round(statistics.median(vals), 2))
            p25s.append(round(vals[max(0, int((len(vals) - 1) * 0.25))], 2))
            p75s.append(round(vals[min(len(vals) - 1, int(round((len(vals) - 1) * 0.75)))], 2))
        else:
            medians.append(None)
            p25s.append(None)
            p75s.append(None)
        own_series.append(rows[0]["cells"][i]["price"])
    return {"dates": dates, "rows": rows, "median": medians, "p25": p25s, "p75": p75s, "own": own_series, "board": same.own, "converted": len(same.factor)}


def hotel_dashboard(db: Session, hotel: Hotel, today: date | None = None) -> dict:
    today = today or date.today()
    end = today + timedelta(days=59)
    rt = primary_room_type(hotel)
    cat = rt.category if rt else "standard"
    rows = suggestion_rows(db, hotel, today, end, category=cat)
    rows = [r for r in rows if rt and r["room_type"].id == rt.id]
    grid = market_grid(db, hotel, cat, today, end)
    dm = demand_map(db, hotel.province, today, end)
    next30 = [r for r in rows if r["date"] <= today + timedelta(days=29)]
    own_avg = statistics.fmean([r["own"] for r in next30 if r["own"]]) if any(r["own"] for r in next30) else None
    sug_avg = statistics.fmean([r["suggested"] for r in next30]) if next30 else None
    med_now = [m for m in grid["median"][:30] if m]
    under = sum(1 for r in next30 if r["change"] is not None and r["change"] >= 8)
    over = sum(1 for r in next30 if r["change"] is not None and r["change"] <= -8)
    demand_vals = [float(dm[d].demand_score) for d in sorted(dm) if d <= today + timedelta(days=6)]
    labels = [d.isoformat() for d in grid["dates"]]
    by_date = {r["date"]: r for r in rows}
    return {
        "room_type": rt,
        "category": cat,
        "today_row": next((by_date[d] for d in (today, today + timedelta(days=1), today + timedelta(days=2)) if d in by_date), None),  # bu gecenin satışı kapanmışsa ilk açık gece
        "kpi": {
            "sug_avg": sug_avg, "own_avg": own_avg,
            "sug_vs_own": round((sug_avg / own_avg - 1) * 100, 1) if sug_avg and own_avg else None,
            "median_avg": statistics.fmean(med_now) if med_now else None,
            "demand_7d": statistics.fmean(demand_vals) if demand_vals else None,
            "under": under, "over": over,
        },
        "chart": {
            "labels": labels,
            "suggested": [by_date[d]["suggested"] if d in by_date else None for d in grid["dates"]],
            "floor": [by_date[d]["floor"] if d in by_date else None for d in grid["dates"]],
            "ceiling": [by_date[d]["ceiling"] if d in by_date else None for d in grid["dates"]],
            "own": grid["own"], "median": grid["median"], "p25": grid["p25"], "p75": grid["p75"],
            "demand": [float(dm[d].demand_score) if d in dm else None for d in grid["dates"]],
        },
        "next7": [by_date[d] for d in sorted(by_date) if d <= today + timedelta(days=6)],
        # Önce bunlara bakın: önümüzdeki 21 günde fiyat değişikliği gereken, önceliği en yüksek 5 gün
        "focus": sorted(sorted((r for r in rows if today < r["date"] <= today + timedelta(days=21)
                                and r["action"] in ("raise", "lower")), key=lambda r: -r["priority"])[:5],
                        key=lambda r: r["date"]),
        "action_counts": {a: sum(1 for r in next30 if r["action"] == a) for a in ("raise", "lower", "hold")},
        "expected_occ": [round(by_date[d]["expected_occ"] * 100) if d in by_date and by_date[d]["expected_occ"] is not None
                         else None for d in grid["dates"]],
        "grid": grid,
    }


def admin_overview(db: Session, today: date | None = None) -> dict:
    today = today or date.today()
    subs = list(db.execute(select(Subscription)).scalars())
    active = [s for s in subs if s.status in ("active", "past_due")]
    trial = [s for s in subs if s.status == "trial"]
    mrr = sum(float(s.plan.monthly_price_eur) for s in active)
    # MRR geçmişi: son 6 ay, ay sonundaki aktif abonelikler
    ends, d = [], today
    for _ in range(6):
        ends.append(d)
        d = d.replace(day=1) - timedelta(days=1)
    mrr_series = []
    for m_end in reversed(ends):
        val = sum(float(s.plan.monthly_price_eur) for s in subs
                  if s.started_at <= m_end and (s.canceled_at is None or s.canceled_at > m_end) and s.status != "trial")
        mrr_series.append({"label": f"{m_end.month:02d}/{m_end.year}", "value": round(val, 2)})
    by_plan = defaultdict(int)
    for s in active + trial:
        by_plan[s.plan.name] += 1
    hotels = db.execute(select(func.count(Hotel.id))).scalar() or 0
    by_prov = dict(db.execute(select(Hotel.province, func.count(Hotel.id)).group_by(Hotel.province)).all())
    since = datetime.combine(today - timedelta(days=13), datetime.min.time(), tzinfo=timezone.utc)
    snaps = db.execute(
        select(func.date(RateSnapshot.observed_at), func.count(RateSnapshot.id))
        .where(RateSnapshot.observed_at >= since).group_by(func.date(RateSnapshot.observed_at))
    ).all()
    snap_series = {str(d)[:10]: c for d, c in snaps}
    usage = db.execute(
        select(ApiUsage.provider, func.sum(ApiUsage.requests)).where(ApiUsage.day >= today - timedelta(days=29))
        .group_by(ApiUsage.provider)
    ).all()
    last_runs = list(db.execute(select(JobRun).order_by(JobRun.started_at.desc()).limit(8)).scalars())
    failed_24h = db.execute(select(func.count(JobRun.id)).where(
        JobRun.status == "failed", JobRun.started_at >= datetime.now(timezone.utc) - timedelta(hours=24))).scalar() or 0
    low_conf = db.execute(select(func.count(RoomType.id)).where(RoomType.confidence < 0.75, RoomType.reviewed.is_(False))).scalar() or 0
    roi = list(db.execute(select(RoiEstimate).where(RoiEstimate.method == "control_group_did")
                          .order_by(RoiEstimate.created_at.desc()).limit(20)).scalars())
    last_snapshot = db.execute(select(func.max(RateSnapshot.observed_at))).scalar()
    runs14 = db.execute(select(JobRun.started_at, JobRun.status).where(
        JobRun.started_at >= datetime.now(timezone.utc) - timedelta(days=14))).all()
    by_day: dict[date, set] = defaultdict(set)
    for started, status in runs14:
        by_day[_aware(started).date()].add(status)
    health = []
    for i in range(14):
        d = today - timedelta(days=13 - i)
        st = by_day.get(d, set())
        kind = "none" if not st else "fail" if st == {"failed"} else "mixed" if "failed" in st else "ok"
        health.append({"day": d.isoformat(), "kind": kind, "statuses": sorted(st)})
    return {
        "mrr": mrr, "arr": mrr * 12, "active": len(active), "trial": len(trial),
        "canceled": sum(1 for s in subs if s.status == "canceled"),
        "arpa": mrr / len(active) if active else 0,
        "mrr_series": mrr_series, "by_plan": dict(by_plan), "hotels": hotels, "by_province": by_prov,
        "snap_series": [{"day": (today - timedelta(days=13 - i)).isoformat(),
                         "count": snap_series.get((today - timedelta(days=13 - i)).isoformat(), 0)} for i in range(14)],
        "usage": {p: int(r or 0) for p, r in usage}, "last_runs": last_runs, "failed_24h": failed_24h,
        "low_conf": low_conf, "roi": roi, "health": health, "last_snapshot": _aware(last_snapshot) if last_snapshot else None,
        "plans": list(db.execute(select(Plan).order_by(Plan.sort_order)).scalars()),
        "compsets": db.execute(select(func.count(func.distinct(CompetitorSet.hotel_id)))).scalar() or 0,
    }


def rival_map(hotel: Hotel, competitors: list, half: tuple[int, int] = (225, 200), size: tuple[int, int] = (1400, 900)) -> dict | None:
    """Rakipleri otelin gerçek çevresinin haritasına yerleştirir (piksel, otel ortada). Konumu bilinmeyen otelde None.

    Tek bir çok uzak rakip ölçeği bozmasın: medyanın 4 katından uzaktakiler çerçevenin kenarına "uzak" olarak konur."""
    from app.services.compset import haversine_km

    if not turkey_map.covers(hotel.lat, hotel.lng):
        return None
    lat, lng = float(hotel.lat), float(hotel.lng)
    pts = [{"name": c.competitor.name, "rank": c.rank, "manual": c.is_manual, "lat": float(c.competitor.lat), "lng": float(c.competitor.lng),
            "km": haversine_km(lat, lng, c.competitor.lat, c.competitor.lng)} for c in competitors if c.competitor.lat is not None]
    if not pts:
        return None
    dists = sorted(p["km"] for p in pts)
    cap = max(4 * dists[len(dists) // 2], 5.0) if len(dists) >= 3 else dists[-1]
    scale = turkey_map.fit_scale([(p["lat"] - lat, p["lng"] - lng) for p in pts if p["km"] <= cap], *half)
    for p in pts:
        p["far"] = p["km"] > cap
        x, y = turkey_map.project(p["lat"], p["lng"], lat, lng, scale)
        k = max(abs(x) / half[0], abs(y) / half[1])
        p["x"], p["y"] = (x / k, y / k) if k > 1 else (x, y)
    _spread(pts)
    rings = [km for km in (.5, 1, 2, 5, 10, 20, 50, 100) if 60 <= km / turkey_map.KM_PER_DEG * scale <= max(half)][-2:]
    taken = [(p["x"] - 24, p["y"] - 24, p["x"] + 24, p["y"] + 24) for p in pts] + [(-40, -24, 40, 24)]
    labels = turkey_map.pick_labels({"labels": turkey_map.places(lat, lng, scale, *size)}, taken, 6,
                                    (-half[0] - 20, -half[1] - 10, half[0] + 20, half[1] + 10))
    return {"points": pts, "scale": scale, "labels": labels, "w": size[0], "h": size[1],
            "rings": [(km, round(km / turkey_map.KM_PER_DEG * scale)) for km in rings]}


def _spread(pts: list[dict], gap: float = 30) -> None:
    """Üst üste binen işaretleri birbirinden uzaklaştırır; ortadaki otel yerinde kalır."""
    me = {"x": 0.0, "y": 0.0, "me": True}
    for _ in range(40):
        moved = False
        for i, a in enumerate(pts):
            for b in [me, *pts[:i]]:
                need = gap + 8 if b is me else gap
                dx, dy = a["x"] - b["x"], a["y"] - b["y"]
                d = math.hypot(dx, dy)
                if d >= need:
                    continue
                if d < .5:  # aynı nokta: sırasına göre değişen bir yöne it
                    dx, dy, d = math.cos(a["rank"] * 2.4), math.sin(a["rank"] * 2.4), 1.0
                push, moved = (need - d) / (1 if b is me else 2) + .1, True
                a["x"], a["y"] = a["x"] + dx / d * push, a["y"] + dy / d * push
                if b is not me:
                    b["x"], b["y"] = b["x"] - dx / d * push, b["y"] - dy / d * push
        if not moved:
            break
    for p in pts:
        p["x"], p["y"] = round(p["x"]), round(p["y"])


def province_pins(by_province: dict[str, int], limit: int = 9) -> list[dict]:
    """İzlenen otel sayıları ülke haritasında: konum, resmin yüzdesi olarak.

    En kalabalık iller adıyla yazılır; adı daha kalabalık bir komşunun adına binecek iller yalnız nokta olur."""
    lat0, lng0, scale, w, h = turkey_map.COUNTRY
    pins = []
    for name, n in sorted(by_province.items(), key=lambda x: -x[1]):
        if name in PROVINCES:
            x, y = turkey_map.project(*PROVINCES[name][:2], lat0, lng0, scale)
            x, y = round(50 + x / w * 100, 2), round(50 + y / h * 100, 2)
            named = [p for p in pins if p["name"]]
            clear = len(named) < limit and all(abs(p["x"] - x) >= 11.5 or abs(p["y"] - y) >= 9 for p in named)
            pins.append({"name": name if clear else "", "n": n, "x": x, "y": y})
    return pins
