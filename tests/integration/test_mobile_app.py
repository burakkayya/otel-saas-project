"""Telefon uygulamasından gelen istekler: uzun oturum, kayıt ve fiyat ekranı olmayan görünüm."""
from __future__ import annotations

import re
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import settings
from app.main import app
from app.models import User
from tests.conftest import ADMIN_EMAIL, ADMIN_PASSWORD, HOTEL_EMAIL, HOTEL_PASSWORD, csrf_from, login

APP = {"User-Agent": "Mozilla/5.0 (Linux; Android 16) OtelRadarApp/1.0"}


def age(response) -> int:
    return int(re.search(r"Max-Age=(\d+)", response.headers["set-cookie"], re.I).group(1))


@pytest.mark.parametrize("path", ["/", "/fiyatlar", "/kayit", "/rapor"])
def test_app_opens_on_sign_in_not_on_marketing_pages(client, path):
    r = client.get(path, headers=APP, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/giris"
    assert client.get(path, follow_redirects=False).status_code == 200


def test_app_pages_never_lead_to_buying_or_signing_up(client):
    pages = [client.get(p, headers=APP).text for p in ("/giris", "/yasal/gizlilik")]
    phone = TestClient(app, headers=APP)
    login(phone, HOTEL_EMAIL, HOTEL_PASSWORD)
    pages += [phone.get(p).text for p in ("/panel", "/panel/oneriler", "/panel/ayarlar", "/panel/abonelik", "/panel/hesap")]
    for html in pages:
        assert 'class="in-app"' in html and "native.js" in html and "viewport-fit=cover" in html
        assert 'href="/kayit' not in html and 'href="/fiyatlar' not in html and 'href="/rapor"' not in html
    assert "data-reminder" in pages[-1]
    login(client, HOTEL_EMAIL, HOTEL_PASSWORD)
    web = client.get("/panel/hesap").text
    assert "data-reminder" not in web and "native.js" not in web and "in-app" not in web


def test_phone_stays_signed_in_for_a_month_after_the_last_visit(client, monkeypatch):
    from app import web

    assert age(client.get("/giris")) == settings.session_max_age == 12 * 3600
    phone = TestClient(app, headers=APP)
    assert age(phone.get("/giris")) == settings.app_session_max_age == 30 * 86400
    login(phone, HOTEL_EMAIL, HOTEL_PASSWORD)
    assert "set-cookie" in phone.get("/panel").headers and "set-cookie" not in phone.get("/panel").headers

    class Tomorrow(date):
        @classmethod
        def today(cls):
            return date.today() + timedelta(days=1)

    monkeypatch.setattr(web, "date", Tomorrow)
    assert age(phone.get("/panel")) == 30 * 86400


def test_changing_the_password_signs_other_devices_out(client, db):
    from app.security import hash_password

    demo_user = db.execute(select(User).where(User.email == HOTEL_EMAIL)).scalar_one()
    old = demo_user.password_hash
    phone = TestClient(app, headers=APP)
    login(phone, HOTEL_EMAIL, HOTEL_PASSWORD)
    assert phone.get("/panel", follow_redirects=False).status_code == 200
    try:
        demo_user.password_hash = hash_password("YeniParola1")
        db.commit()
        assert phone.get("/panel", follow_redirects=False).status_code == 303
    finally:
        demo_user.password_hash = old
        db.commit()


def test_browser_cookie_does_not_live_longer_by_posing_as_the_app(client):
    login(client, HOTEL_EMAIL, HOTEL_PASSWORD)
    assert client.get("/panel", follow_redirects=False).status_code == 200
    assert client.get("/panel", headers=APP, follow_redirects=False).status_code == 303


def test_admin_who_resets_their_own_password_still_sees_the_new_one(client, db):
    admin = db.execute(select(User).where(User.email == ADMIN_EMAIL)).scalar_one()
    old = admin.password_hash
    login(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    try:
        r = client.post(f"/admin/kullanicilar/{admin.id}/parola", data={"csrf_token": csrf_from(client, "/admin/kullanicilar")})
        assert r.status_code == 200 and r.url.path == "/admin/kullanicilar"
        assert re.search(r"Gc[\w-]{8,}7", r.text)
    finally:
        db.refresh(admin)
        admin.password_hash = old
        db.commit()


@pytest.mark.parametrize("headers", [{}, APP])
def test_an_old_copy_of_the_cookie_does_not_work_after_signing_out(headers):
    phone = TestClient(app, headers=headers)
    login(phone, HOTEL_EMAIL, HOTEL_PASSWORD)
    token = csrf_from(phone, "/panel")
    copy = phone.cookies["or_session"]
    phone.post("/cikis", data={"csrf_token": token})
    old = TestClient(app, headers=headers, cookies={"or_session": copy})
    assert old.post("/cikis", data={"csrf_token": token}, follow_redirects=False).status_code == 303  # iki kez dokunma
    old = TestClient(app, headers=headers, cookies={"or_session": copy})
    assert old.get("/panel", follow_redirects=False).status_code == 303
    login(phone, HOTEL_EMAIL, HOTEL_PASSWORD)
    assert phone.get("/panel", follow_redirects=False).status_code == 200


def test_health_can_be_read_by_the_offline_screen(client):
    assert client.get("/health").headers["access-control-allow-origin"] == "*"
