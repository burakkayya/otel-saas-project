"""Otel (müşteri) paneli. Veri ve işlemler services/panel.py'de; telefon uygulaması da oradan beslenir."""
from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import Response
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import (
    CATEGORY_LABELS,
    CompetitorSet,
    Hotel,
    IcalFeed,
    Notification,
    Plan,
    PriceSuggestion,
    RoomType,
    Subscription,
)
from app.routers.public import map_response
from app.services import analytics, offers, panel, turkey_map
from app.services.backtest import run_backtest
from app.services.compset import build_compset, remove_competitor, set_feedback
from app.services.demand import parts as score_parts
from app.services.outcomes import STATUS_LABELS
from app.services.pipeline import ensure_hotel_settings
from app.services.seasonality import MONTHS_TR
from app.web import HotelContext, audit, csrf_protect, redirect, render, require_hotel, sign_in, unread_count

router = APIRouter(prefix="/panel")
MAP_SIZE = {"cizgi": (1100, 260), "gun": (1400, 900)}


def ctx(request: Request, hc: HotelContext, db: Session, active: str, **extra) -> dict:
    sub = hc.hotel.active_subscription
    return {"user": hc.user, "hotel": hc.hotel, "impersonating": hc.impersonating, "active": active,
            "unread": unread_count(db, hc.hotel.id), "last_scan": panel.last_scan(db), "subscription": sub, "CATEGORY_LABELS": CATEGORY_LABELS, **extra}


@router.get("/harita.svg", include_in_schema=False)
def own_map(hc: HotelContext = Depends(require_hotel), tur: str = "cizgi", olcek: float = Query(3000, ge=60, le=20000)):
    """Otelin kendi çevresi. "cizgi": sayfa başlığındaki sakin çizim; "gun": Rakiplerim ekranındaki gündüz haritası."""
    h = hc.hotel
    if tur not in MAP_SIZE or not turkey_map.covers(h.lat, h.lng):
        raise HTTPException(404)
    w, hgt = MAP_SIZE[tur]
    return map_response(turkey_map.picture(float(h.lat), float(h.lng), round(olcek), w, hgt, tur), private=True)


# --------------------------------------------------------------------------- panel
@router.get("")
def dashboard(request: Request, hc: HotelContext = Depends(require_hotel), db: Session = Depends(get_db)):
    return render(request, "hotel/dashboard.html", **ctx(request, hc, db, "dashboard", **panel.dashboard(db, hc.hotel)))


@router.get("/hos-geldiniz")
def welcome(request: Request, hc: HotelContext = Depends(require_hotel), db: Session = Depends(get_db)):
    return render(request, "hotel/welcome.html", **ctx(request, hc, db, "dashboard", **panel.onboarding(db, hc.hotel)))


@router.post("/hos-geldiniz", dependencies=[Depends(csrf_protect)])
def welcome_done(request: Request, hc: HotelContext = Depends(require_hotel), db: Session = Depends(get_db)):
    ensure_hotel_settings(db, hc.hotel).onboarding_done = True
    db.commit()
    return redirect("/panel", request, "Kurulum tamamlandı. İyi satışlar!")


# --------------------------------------------------------------------------- öneriler
@router.get("/oneriler")
def suggestions(request: Request, kategori: str | None = None, gun: int = Query(30, ge=7, le=90),
                sadece: str | None = None, gorunum: str = "liste",
                hc: HotelContext = Depends(require_hotel), db: Session = Depends(get_db)):
    cats = panel.categories(hc.hotel)
    cat = kategori if kategori in cats else (cats[0] if cats else None)
    today = date.today()
    rows = analytics.suggestion_rows(db, hc.hotel, today, today + timedelta(days=gun - 1), category=cat)
    counts = {a: sum(1 for r in rows if r["action"] == a) for a in ("raise", "lower", "hold")}
    if sadece == "onemli":
        rows = [r for r in rows if r["action"] in ("raise", "lower")]
    # takvim görünümü için aylara böl
    months: dict[tuple[int, int], list] = {}
    for r in rows:
        months.setdefault((r["date"].year, r["date"].month), []).append(r)
    return render(request, "hotel/suggestions.html", **ctx(
        request, hc, db, "suggestions", rows=rows, cats=cats, cat=cat, gun=gun, sadece=sadece, gorunum=gorunum,
        months=months, tolerance=panel.tolerance(hc.hotel),
        status_labels=STATUS_LABELS, counts=counts))


@router.get("/oneriler/{suggestion_id}")
def suggestion_detail(suggestion_id: int, request: Request, hc: HotelContext = Depends(require_hotel),
                      db: Session = Depends(get_db)):
    s = db.get(PriceSuggestion, suggestion_id)
    if s is None or s.room_type.hotel_id != hc.hotel.id:
        raise HTTPException(404)
    return render(request, "hotel/suggestion_detail.html", **ctx(request, hc, db, "suggestions", status_labels=STATUS_LABELS, **panel.suggestion(db, hc.hotel, s)))


@router.post("/doluluk", dependencies=[Depends(csrf_protect)])
def average_rooms(request: Request, rooms: str = Form(""), nereden: str = Form(""), hc: HotelContext = Depends(require_hotel), db: Session = Depends(get_db)):
    back = "/panel/ayarlar#doluluk" if nereden == "ayarlar" else "/panel"
    try:
        n = panel.set_average_rooms(db, hc.hotel, rooms)
    except panel.Refused as exc:
        return redirect(back, request, str(exc), exc.level)
    audit(db, request, hc.user, "average_rooms", "hotel", hc.hotel.id, {"rooms": n})
    db.commit()
    return redirect(back, request, "Kaydedildi. Öneriler doluluğunuza göre yenilendi.")


@router.post("/oneriler/yenile", dependencies=[Depends(csrf_protect)])
def regenerate(request: Request, hc: HotelContext = Depends(require_hotel), db: Session = Depends(get_db)):
    n = panel.regenerate(db, hc.hotel)
    audit(db, request, hc.user, "suggestions_regenerated", "hotel", hc.hotel.id, {"count": n})
    db.commit()
    return redirect("/panel/oneriler", request, f"{n} öneri güncel ayarlarınızla yeniden hesaplandı.")


# --------------------------------------------------------------------------- rakipler
@router.get("/rakipler")
def competitors(request: Request, hc: HotelContext = Depends(require_hotel), db: Session = Depends(get_db)):
    return render(request, "hotel/competitors.html", **ctx(request, hc, db, "competitors", **panel.rivals(db, hc.hotel)))


@router.post("/rakipler/ekle", dependencies=[Depends(csrf_protect)])
def competitor_add(request: Request, competitor_id: int = Form(...), hc: HotelContext = Depends(require_hotel),
                   db: Session = Depends(get_db)):
    comp = db.get(Hotel, competitor_id)
    try:
        panel.add_rival(db, hc.hotel, comp)
    except LookupError as exc:
        raise HTTPException(400, "Geçersiz rakip") from exc
    except panel.Refused as exc:
        return redirect("/panel/rakipler", request, str(exc), exc.level)
    audit(db, request, hc.user, "competitor_added", "hotel", comp.id)
    db.commit()
    return redirect("/panel/rakipler", request, f"{comp.name} rakip setinize eklendi.")


@router.post("/rakipler/{competitor_id}/geri-bildirim", dependencies=[Depends(csrf_protect)])
def competitor_feedback(competitor_id: int, request: Request, verdict: str = Form(...),
                        hc: HotelContext = Depends(require_hotel), db: Session = Depends(get_db)):
    if verdict not in ("confirmed", "rejected"):
        raise HTTPException(400)
    set_feedback(db, hc.hotel.id, competitor_id, verdict)
    audit(db, request, hc.user, f"competitor_{verdict}", "hotel", competitor_id)
    db.commit()
    msg = "Rakip onaylandı." if verdict == "confirmed" else "Rakip setten çıkarıldı ve bir daha önerilmeyecek."
    return redirect("/panel/rakipler", request, msg)


@router.post("/rakipler/{competitor_id}/cikar", dependencies=[Depends(csrf_protect)])
def competitor_remove(competitor_id: int, request: Request, hc: HotelContext = Depends(require_hotel),
                      db: Session = Depends(get_db)):
    remove_competitor(db, hc.hotel, competitor_id)
    audit(db, request, hc.user, "competitor_removed", "hotel", competitor_id)
    db.commit()
    return redirect("/panel/rakipler", request, "Rakip setten çıkarıldı.")


@router.post("/rakipler/yeniden-hesapla", dependencies=[Depends(csrf_protect)])
def competitor_rebuild(request: Request, hc: HotelContext = Depends(require_hotel), db: Session = Depends(get_db)):
    build_compset(db, hc.hotel)
    db.commit()
    return redirect("/panel/rakipler", request, "Rakip seti yeniden hesaplandı. Elle eklediğiniz rakipler korundu.")


# --------------------------------------------------------------------------- pazar
@router.get("/pazar")
def market(request: Request, gun: int = Query(14, ge=7, le=60), veri: str = "fiyat",
           hc: HotelContext = Depends(require_hotel), db: Session = Depends(get_db)):
    cats, cat = ["standard"], "standard"  # rakiplerle en ucuz oda kıyaslanır; oda basamakları Rakiplerim ekranında
    today = date.today()
    grid = analytics.market_grid(db, hc.hotel, cat, today, today + timedelta(days=gun - 1))
    return render(request, "hotel/market.html", **ctx(request, hc, db, "market", grid=grid, cats=cats, cat=cat,
                                                         gun=gun, veri=veri))


# --------------------------------------------------------------------------- talep
@router.get("/talep")
def demand(request: Request, hc: HotelContext = Depends(require_hotel), db: Session = Depends(get_db)):
    return render(request, "hotel/demand.html", **ctx(request, hc, db, "demand", score_parts=score_parts, months=MONTHS_TR, today_=date.today(),
                                                         timedelta_7=timedelta(days=7), **panel.demand(db, hc.hotel)))


# --------------------------------------------------------------------------- oda tipleri
@router.get("/oda-tipleri")
def room_types(request: Request, hc: HotelContext = Depends(require_hotel), db: Session = Depends(get_db)):
    return render(request, "hotel/room_types.html", **ctx(request, hc, db, "room_types", UPPER=offers.UPPER, TOP=offers.TOP, **panel.rooms_with_ratio(db, hc.hotel)))


@router.post("/oda-tipleri/{rt_id}", dependencies=[Depends(csrf_protect)])
def room_type_update(rt_id: int, request: Request, category: str = Form(...), hc: HotelContext = Depends(require_hotel),
                     db: Session = Depends(get_db)):
    rt = db.get(RoomType, rt_id)
    if rt is None or rt.hotel_id != hc.hotel.id:
        raise HTTPException(404)
    try:
        old = panel.set_room_category(rt, category)
    except LookupError as exc:
        raise HTTPException(400) from exc
    audit(db, request, hc.user, "room_type_mapped", "room_type", rt.id, {"from": old, "to": category})
    db.commit()
    return redirect("/panel/oda-tipleri", request, f"“{rt.raw_name}” {CATEGORY_LABELS[category]} olarak eşlendi.")


# --------------------------------------------------------------------------- performans
@router.get("/performans")
def performance(request: Request, hc: HotelContext = Depends(require_hotel), db: Session = Depends(get_db)):
    return render(request, "hotel/performance.html", **ctx(request, hc, db, "performance", **panel.performance(db, hc.hotel)))


@router.get("/backtest")
def backtest(request: Request, gun: int = Query(45, ge=14, le=90), oncul: int = Query(7, ge=1, le=30),
             kategori: str = "standard", hc: HotelContext = Depends(require_hotel), db: Session = Depends(get_db)):
    cats = panel.categories(hc.hotel)
    cat = kategori if kategori in cats else (cats[0] if cats else "standard")
    result = run_backtest(db, hc.hotel, days=gun, lead=oncul, category=cat)
    return render(request, "hotel/backtest.html", **ctx(request, hc, db, "backtest", result=result, gun=gun, oncul=oncul,
                                                           cats=cats, cat=cat))


# --------------------------------------------------------------------------- raporlar
@router.get("/raporlar")
def reports(request: Request, hc: HotelContext = Depends(require_hotel), db: Session = Depends(get_db)):
    return render(request, "hotel/reports.html", **ctx(request, hc, db, "reports"))


def _file(name: str, text: str) -> Response:
    return Response(text, media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/raporlar/oneriler.csv")
def report_suggestions(gun: int = Query(60, ge=1, le=90), hc: HotelContext = Depends(require_hotel), db: Session = Depends(get_db)):
    return _file("oneriler.csv", panel.suggestions_csv(db, hc.hotel, gun))


@router.get("/raporlar/pazar.csv")
def report_market(kategori: str = "standard", gun: int = Query(30, ge=1, le=60), hc: HotelContext = Depends(require_hotel),
                  db: Session = Depends(get_db)):
    if kategori not in CATEGORY_LABELS:
        raise HTTPException(404)
    return _file(f"pazar_{kategori}.csv", panel.market_csv(db, hc.hotel, kategori, gun))


@router.get("/raporlar/uyum.csv")
def report_uptake(hc: HotelContext = Depends(require_hotel), db: Session = Depends(get_db)):
    return _file("uyum.csv", panel.uptake_csv(db, hc.hotel))


# --------------------------------------------------------------------------- bildirimler
@router.get("/bildirimler")
def notifications(request: Request, hc: HotelContext = Depends(require_hotel), db: Session = Depends(get_db)):
    notes = list(db.execute(select(Notification).where(Notification.hotel_id == hc.hotel.id)
                            .order_by(Notification.created_at.desc()).limit(100)).scalars())
    return render(request, "hotel/notifications.html", **ctx(request, hc, db, "notifications", notes=notes))


@router.post("/bildirimler/okundu", dependencies=[Depends(csrf_protect)])
def notifications_read(request: Request, hc: HotelContext = Depends(require_hotel), db: Session = Depends(get_db)):
    db.execute(update(Notification).where(Notification.hotel_id == hc.hotel.id).values(is_read=True))
    db.commit()
    return redirect("/panel/bildirimler", request, "Tüm bildirimler okundu olarak işaretlendi.")


# --------------------------------------------------------------------------- ayarlar
@router.get("/ayarlar")
def settings_page(request: Request, hc: HotelContext = Depends(require_hotel), db: Session = Depends(get_db)):
    state = panel.settings_state(db, hc.hotel)
    db.commit()
    return render(request, "hotel/settings.html", **ctx(request, hc, db, "settings", errors=[], **state))


async def _fields(request: Request) -> dict[str, str]:
    return {k: str(v) for k, v in (await request.form()).items()}


@router.post("/ayarlar/normal-fiyatlar", dependencies=[Depends(csrf_protect)])
def normal_prices_save(request: Request, form: dict = Depends(_fields), hc: HotelContext = Depends(require_hotel), db: Session = Depends(get_db)):
    """normal_<oda no> alanları; boş alan silinir."""
    typed = {k: v for k, v in form.items() if k.startswith("normal_") and k[7:].isdigit()}
    try:
        message = panel.save_normal_prices(db, hc.hotel, {int(k[7:]): v for k, v in typed.items()})
    except panel.Refused as exc:
        return render(request, "hotel/settings.html", status_code=422,
                      **ctx(request, hc, db, "settings", errors=list(dict.fromkeys(exc.fields.values())), fe=exc.fields, typed=typed, **panel.settings_state(db, hc.hotel)))
    except LookupError as exc:
        raise HTTPException(404) from exc
    audit(db, request, hc.user, "normal_prices_saved", "hotel", hc.hotel.id, {"rooms": len(typed)})
    db.commit()
    return redirect("/panel" if form.get("nereden") == "panel" else "/panel/ayarlar#normal-fiyatlar", request, message)


@router.post("/ayarlar/takvim", dependencies=[Depends(csrf_protect)])
def calendar_add(request: Request, label: str = Form(""), url: str = Form(""), units: int = Form(1, ge=1, le=500), kind: str = Form(""),
                 room_type: str = Form(""), new_room: str = Form(""), hc: HotelContext = Depends(require_hotel), db: Session = Depends(get_db)):
    """kind="tip": oda tipinin tek bağlantısı; değilse her satır bir oda."""
    try:
        if kind == "tip":
            added, message, level, _ = panel.add_type_calendar(db, hc.hotel, int(room_type) if room_type.isdigit() else None, new_room, url, units)
        else:
            added, message, level, _ = panel.add_calendars(db, hc.hotel, label, url, units)
    except panel.Refused as exc:
        return redirect("/panel/ayarlar#takvimler", request, str(exc), exc.level)
    except LookupError as exc:
        raise HTTPException(404) from exc
    if added:
        audit(db, request, hc.user, "calendar_added", "hotel", hc.hotel.id, {"count": added})
        db.commit()
    return redirect("/panel/ayarlar#takvimler", request, message, level)


@router.post("/ayarlar/olcum", dependencies=[Depends(csrf_protect)])
def measuring_toggle(request: Request, on: str = Form(""), hc: HotelContext = Depends(require_hotel), db: Session = Depends(get_db)):
    message = panel.set_measuring(db, hc.hotel, bool(on))
    audit(db, request, hc.user, "measuring_on" if on else "measuring_off", "hotel", hc.hotel.id)
    db.commit()
    return redirect("/panel/ayarlar#takvimler", request, message)


@router.post("/ayarlar/takvim/{feed_id}/sil", dependencies=[Depends(csrf_protect)])
def calendar_remove(feed_id: int, request: Request, hc: HotelContext = Depends(require_hotel), db: Session = Depends(get_db)):
    feed = db.get(IcalFeed, feed_id)
    if feed is None or feed.hotel_id != hc.hotel.id:
        raise HTTPException(404)
    db.delete(feed)
    audit(db, request, hc.user, "calendar_removed", "hotel", hc.hotel.id)
    db.commit()
    return redirect("/panel/ayarlar#takvimler", request, "Takvim kaldırıldı.")


@router.post("/ayarlar", dependencies=[Depends(csrf_protect)])
def settings_save(request: Request, strategy: str = Form("balanced"), tolerance_pct: str = Form("5"),
                  min_price_eur: str = Form(""), max_price_eur: str = Form(""), room_cost_eur: str = Form(""), floor_below_p25_pct: str = Form("10"),
                  ceiling_margin_pct: str = Form("5"), room_count: str = Form(""), star_rating: str = Form(""), hotel_type: str = Form(""), board: str = Form(""),
                  notify_email: str = Form(""), hc: HotelContext = Depends(require_hotel), db: Session = Depends(get_db)):
    form = {"strategy": strategy, "tolerance_pct": tolerance_pct, "min_price_eur": min_price_eur, "max_price_eur": max_price_eur, "room_cost_eur": room_cost_eur,
            "floor_below_p25_pct": floor_below_p25_pct, "ceiling_margin_pct": ceiling_margin_pct, "room_count": room_count, "star_rating": star_rating,
            "hotel_type": hotel_type, "board": board}
    try:
        message = panel.save_settings(db, hc.hotel, form, bool(notify_email))
    except panel.Refused as exc:
        return render(request, "hotel/settings.html", status_code=422,
                      **ctx(request, hc, db, "settings", errors=list(dict.fromkeys(exc.fields.values())), fe=exc.fields,
                             form={**form, "notify_email": bool(notify_email)}, **panel.settings_state(db, hc.hotel)))
    audit(db, request, hc.user, "settings_updated", "hotel", hc.hotel.id)
    db.commit()
    return redirect("/panel/ayarlar", request, message)


# --------------------------------------------------------------------------- abonelik
@router.get("/abonelik")
def subscription(request: Request, hc: HotelContext = Depends(require_hotel), db: Session = Depends(get_db)):
    subs = list(db.execute(select(Subscription).where(Subscription.hotel_id == hc.hotel.id)
                           .order_by(Subscription.started_at.desc())).scalars())
    plans = list(db.execute(select(Plan).where(Plan.is_active.is_(True)).order_by(Plan.sort_order)).scalars())
    invoices = [i for s in subs for i in s.invoices]
    invoices.sort(key=lambda i: i.issued_at, reverse=True)
    comp_count = db.execute(select(func.count()).select_from(CompetitorSet).where(CompetitorSet.hotel_id == hc.hotel.id)).scalar()
    return render(request, "hotel/subscription.html", **ctx(request, hc, db, "subscription", subs=subs, plans=plans,
                                                               invoices=invoices, comp_count=comp_count))


@router.post("/abonelik/iptal", dependencies=[Depends(csrf_protect)])
def cancel(request: Request, confirm: str = Form(""), hc: HotelContext = Depends(require_hotel), db: Session = Depends(get_db)):
    if hc.hotel.active_subscription is None:
        raise HTTPException(400)
    if confirm.strip().upper() not in ("İPTAL", "IPTAL"):  # telefon klavyesi "iptal" ya da "İptal" yazabilir
        return redirect("/panel/abonelik", request, "İptal için onay kutusuna İPTAL yazın.", "warning")
    audit(db, request, hc.user, "subscription_canceled", "subscription", panel.cancel_subscription(hc.hotel))
    db.commit()
    return redirect("/panel/abonelik", request, "Aboneliğiniz iptal edildi. Verileriniz 30 gün saklanır.", "info")


# --------------------------------------------------------------------------- hesap
@router.get("/hesap")
def account(request: Request, hc: HotelContext = Depends(require_hotel), db: Session = Depends(get_db)):
    return render(request, "hotel/account.html", **ctx(request, hc, db, "account", errors=[]))


@router.post("/hesap", dependencies=[Depends(csrf_protect)])
def account_save(request: Request, full_name: str = Form(...), current_password: str = Form(""), new_password: str = Form(""),
                 hc: HotelContext = Depends(require_hotel), db: Session = Depends(get_db)):
    if hc.impersonating:
        return redirect("/panel/hesap", request, "Yönetici görünümünde hesap bilgileri değiştirilemez.", "warning")
    try:
        changed = panel.save_account(hc.user, full_name, current_password, new_password)
    except panel.Refused as exc:
        return render(request, "hotel/account.html", status_code=422,
                      **ctx(request, hc, db, "account", errors=list(exc.fields.values()), fe=exc.fields, form={"full_name": full_name}))
    if changed:
        sign_in(request, hc.user)
        audit(db, request, hc.user, "password_changed", "user", hc.user.id)
    db.commit()
    return redirect("/panel/hesap", request, "Hesap bilgileriniz güncellendi.")
