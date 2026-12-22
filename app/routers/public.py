"""Herkese açık sayfalar: tanıtım, paketler, yasal metinler, sağlık kontrolü."""
from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Hotel, Plan, User
from app.web import current_user, fmt_date, render

router = APIRouter()


def sample_horizon() -> dict:
    """Tanıtım ve giriş sayfalarındaki örnek ufuk: kurgusal bir otelin 60 gecesi, hafta sonları ve iki etkinlikle."""
    import math

    today, days = date.today(), []
    for i in range(60):
        d = today + timedelta(days=i)
        weekend = 1.0 if d.weekday() in (4, 5) else 0.35 if d.weekday() == 3 else 0.0
        event = math.exp(-((i - 19) / 3.2) ** 2) + 0.8 * math.exp(-((i - 45) / 4.5) ** 2)
        wave = math.sin(i / 60 * math.pi)
        demand = min(96, round(34 + 20 * wave + 14 * weekend + 34 * event))
        median = round(142 + 16 * wave + 15 * weekend + 26 * event + 3 * math.sin(i * 1.7))
        own = round(139 + 9 * wave + 12 * weekend + 2 * math.sin(i * 2.3))
        suggested = round(median * (0.83 + demand / 100 * 0.29))
        change = suggested / own - 1
        action = "raise" if change > 0.03 else "lower" if change < -0.03 else "hold"
        why = ("Bölgede etkinlik var, talep çok yüksek" if event > 0.55 else "Hafta sonu talebi yüksek" if weekend == 1.0 and demand >= 55
               else "Talep normalin altında" if action == "lower" else "Talep artıyor, rakipler fiyat yükseltti" if action == "raise" else "Fiyatınız piyasayla uyumlu")
        days.append({"d": d.isoformat(), "l": fmt_date(d, "day"), "s": suggested, "o": own, "m": median, "q": demand, "a": action, "h": why,
                     "c": "high" if i < 30 else "medium"})
    return {"focus": 19, "rooms": [{"name": "Deluxe Deniz Manzaralı", "days": days}]}


LEGAL = {
    "gizlilik": "Gizlilik Politikası",
    "kvkk": "KVKK Aydınlatma Metni",
    "kullanim-kosullari": "Kullanım Koşulları",
}


@router.get("/")
def landing(request: Request, db: Session = Depends(get_db), user: User | None = Depends(current_user)):
    plans = list(db.execute(select(Plan).where(Plan.is_active.is_(True)).order_by(Plan.sort_order)).scalars())
    tracked = db.execute(select(func.count(Hotel.id)).where(Hotel.is_active.is_(True))).scalar() or 0
    return render(request, "public/landing.html", plans=plans, user=user, tracked=tracked, horizon=sample_horizon())


@router.get("/fiyatlar")
def pricing(request: Request, db: Session = Depends(get_db), user: User | None = Depends(current_user)):
    plans = list(db.execute(select(Plan).where(Plan.is_active.is_(True)).order_by(Plan.sort_order)).scalars())
    return render(request, "public/pricing.html", plans=plans, user=user)


@router.get("/yasal/{slug}")
def legal(slug: str, request: Request, user: User | None = Depends(current_user)):
    if slug not in LEGAL:
        raise HTTPException(404)
    return render(request, "public/legal.html", slug=slug, title=LEGAL[slug], user=user, legal_pages=LEGAL)


@router.get("/health")
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok"}
