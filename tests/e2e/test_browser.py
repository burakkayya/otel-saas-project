"""Gerçek tarayıcıyla uçtan uca testler.

Çalıştırma:  pytest -m e2e tests/e2e
Gereksinim:  pip install playwright && python -m playwright install chromium
             (ya da sistemdeki Chrome için CHROME_PATH=/yol/chrome)
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.e2e
playwright_api = pytest.importorskip("playwright.sync_api")

ROOT = Path(__file__).resolve().parents[2]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def server():
    tmp = Path(tempfile.mkdtemp(prefix="otelradar-e2e-"))
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{(tmp / 'e2e.db').as_posix()}", "PASSWORD_ITERATIONS": "1000",
           "DATA_PROVIDER": "demo", "ADMIN_EMAIL": "admin@otelradar.local", "ADMIN_PASSWORD": "Admin123!",
           "PYTHONPATH": str(ROOT)}
    subprocess.run([sys.executable, "-m", "app.cli", "seed", "--scale", "0.3", "--history", "45", "--horizon", "30"],
                   cwd=ROOT, env=env, check=True, capture_output=True)
    port = _free_port()
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port)], cwd=ROOT, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    for _ in range(60):
        try:
            import httpx

            if httpx.get(base + "/health", timeout=1).status_code == 200:
                break
        except Exception:  # noqa: BLE001 - sunucu henüz açılmadı
            time.sleep(0.5)
    yield base
    proc.terminate()
    proc.wait(timeout=10)


@pytest.fixture(scope="module")
def browser():
    with playwright_api.sync_playwright() as p:
        kw = {"args": ["--no-sandbox"]}
        if os.environ.get("CHROME_PATH"):
            kw["executable_path"] = os.environ["CHROME_PATH"]
        try:
            b = p.chromium.launch(**kw)
        except Exception as exc:  # noqa: BLE001
            pytest.skip(f"Chromium başlatılamadı: {exc}")
        yield b
        b.close()


class Page:
    def __init__(self, page, base):
        self.page, self.base, self.errors = page, base, []
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.on("console", lambda m: self.errors.append(m.text) if m.type == "error" and "ERR_" not in m.text else None)

    def go(self, path):
        resp = self.page.goto(self.base + path)
        self.page.wait_for_load_state("networkidle")
        return resp

    def login(self, email, password):
        self.go("/giris")
        self.page.fill("#email", email)
        self.page.fill("#password", password)
        self.page.click("form[action='/giris'] button[type=submit]")
        self.page.wait_for_load_state("networkidle")


@pytest.fixture
def page(browser, server):
    ctx = browser.new_context(viewport={"width": 1366, "height": 900})
    p = Page(ctx.new_page(), server)
    yield p
    ctx.close()


def charts_drawn(page) -> int:
    return page.evaluate("""() => [...document.querySelectorAll('canvas[data-chart]')]
        .filter(c => window.Chart && Chart.getChart(c) && c.width > 0).length""")


def open_details(page) -> None:
    page.evaluate("document.querySelectorAll('details').forEach(d => { d.open = true })")
    page.wait_for_timeout(200)


def test_landing_and_pricing(page):
    page.go("/")
    assert "Türkiye" in page.page.inner_text("h1")
    page.page.click("text=Paketler")
    page.page.wait_for_load_state("networkidle")
    assert page.page.locator(".plan").count() >= 3
    assert not page.errors


def test_hotel_navigation_and_charts(page):
    page.login("otel@otelradar.local", "Demo1234!")
    assert page.page.url.endswith("/panel")
    get = lambda sel: page.page.eval_on_selector_all(sel, "els => els.map(e => e.getAttribute('href'))")  # noqa: E731
    links = get(".nav a")
    assert len(links) == 5
    for href in list(links):
        page.go(href)
        links += [h for h in get(".subnav a") if h not in links]
    assert len(links) >= 12
    for href in links:
        resp = page.go(href)
        assert resp.status == 200, href
        open_details(page.page)
        expected = page.page.locator("canvas[data-chart]").count()
        assert charts_drawn(page.page) == expected, href
    assert not page.errors, page.errors


def test_suggestion_list_shows_detected_status(page):
    """Öneri listesinde elle işaretleme yok; uygulanan günlerde sistemin tespit ettiği durum var."""
    page.login("otel@otelradar.local", "Demo1234!")
    page.go("/panel/oneriler")
    assert page.page.locator("button:has-text('Uyguladım')").count() == 0
    statuses = page.page.locator("tbody .act")
    assert statuses.count() >= 5
    assert not page.errors, page.errors


def test_theme_toggle_persists(page):
    page.login("otel@otelradar.local", "Demo1234!")
    before = page.page.evaluate("document.documentElement.getAttribute('data-theme')")
    page.page.click(".user-menu > summary")
    page.page.click(".user-menu [data-theme-toggle]")
    after = page.page.evaluate("document.documentElement.getAttribute('data-theme')")
    assert after in ("dark", "light") and after != before
    page.go("/panel/pazar")
    assert page.page.evaluate("document.documentElement.getAttribute('data-theme')") == after
    open_details(page.page)
    assert charts_drawn(page.page) >= 1


def test_mobile_tab_bar(browser, server):
    """Telefonda ana menü altta sabit durur, bütün öğeler ekrandadır ve sayfa yatay kaymaz."""
    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    p = Page(ctx.new_page(), server)
    p.login("otel@otelradar.local", "Demo1234!")
    boxes = p.page.eval_on_selector_all(".nav a", "els => els.map(e => e.getBoundingClientRect().toJSON())")
    assert len(boxes) == 5
    assert all(b["x"] >= 0 and b["right"] <= 390 and 740 < b["top"] and b["bottom"] <= 844 and b["height"] >= 44 for b in boxes)
    assert p.page.evaluate("document.documentElement.scrollWidth") <= 391, "mobilde yatay kaydırma olmamalı"
    p.page.click(".nav a:has-text('Pazar')")
    p.page.wait_for_load_state("networkidle")
    assert p.page.url.endswith("/panel/pazar")
    ctx.close()


def test_account_menu_keyboard(browser, server):
    """Hesap menüsü klavyeyle açılır; Esc kapatır ve odağı düğmeye geri verir."""
    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    p = Page(ctx.new_page(), server)
    p.login("otel@otelradar.local", "Demo1234!")
    p.page.focus(".user-menu > summary")
    p.page.keyboard.press("Enter")
    assert p.page.locator(".user-menu .menu-list").is_visible()
    p.page.keyboard.press("Escape")
    assert not p.page.locator(".user-menu .menu-list").is_visible()
    assert p.page.evaluate("document.activeElement.closest('.user-menu') !== null")
    ctx.close()


def test_facade_picks_nights_and_rooms(page):
    """Cephe: pencereye tıklamak ya da ok tuşu geceyi değiştirir; oda seçince bütün pencereler o odaya geçer."""
    page.login("otel@otelradar.local", "Demo1234!")
    p = page.page
    link = lambda: p.get_attribute("[data-f=link]", "href")  # noqa: E731
    first, wins = link(), p.locator(".win")
    assert wins.count() >= 14 and wins.nth(0).get_attribute("aria-pressed") == "true"
    p.focus(".win[aria-pressed=true]")
    p.keyboard.press("ArrowRight")
    p.keyboard.press("ArrowRight")
    assert link() != first and wins.nth(2).get_attribute("aria-pressed") == "true"
    assert p.inner_text("[data-f=price]") == wins.nth(2).locator("b").inner_text()
    assert p.inner_text("[data-f=sum] tr:last-child td:first-child") == "Önerilen fiyat"
    wins.nth(0).click()
    assert link() == first
    rooms = p.locator("[data-room]")
    if rooms.count() > 1:
        rooms.nth(1).click()
        assert link() != first and rooms.nth(1).get_attribute("aria-pressed") == "true"
    p.click("[data-wall='1']")
    p.wait_for_timeout(700)
    assert p.evaluate("document.querySelector('.wall-row').scrollLeft") > 100
    assert not page.errors, page.errors


def test_landing_map_switches_place_and_night(page):
    """Tanıtım haritası: yer seçince harita ve fiyatlar, gece seçince fiyat ve açıklama değişir."""
    page.go("/")
    p = page.page
    before = p.inner_text("[data-t=me]")
    p.click("[data-night='0']")
    assert p.locator("[data-night='0']").get_attribute("aria-current") == "true" and p.inner_text("[data-t=me]") != before
    p.click("[data-place]:has-text('Uludağ')")
    p.wait_for_selector("[data-place][aria-current]:has-text('Uludağ')")
    assert "uludag" in p.get_attribute("[data-day] img", "src") and "yer=uludag" in p.url
    assert "Uludağ" in p.inner_text(".rivals")
    assert not page.errors, page.errors


def test_public_pages_fit_phone_width(browser, server):
    """Herkese açık sayfalarda 390 px'te yatay taşma olmaz."""
    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    page = ctx.new_page()
    for url in ("/", "/fiyatlar", "/yasal/kvkk", "/olmayan-sayfa"):
        page.goto(server + url)
        assert page.evaluate("document.documentElement.scrollWidth") <= 391, url
    ctx.close()


def test_registration_in_browser(page):
    page.go("/kayit")
    page.page.fill("#hotel_name", "Tarayıcı Test Oteli")
    page.page.select_option("#province", "Antalya")
    options = page.page.eval_on_selector_all("#district-list option", "els => els.map(e => e.value)")
    assert "Belek" in options
    page.page.fill("#district", "Belek")
    page.page.fill("#full_name", "Tarayıcı Testçi")
    page.page.fill("#email", "tarayici@test.local")
    page.page.check("input[name=kvkk]")
    page.page.click("button:has-text('otelimi bul')")
    page.page.wait_for_load_state("networkidle")
    assert "/kayit/eslestir" in page.page.url
    page.page.check("input[value=new]")
    page.page.fill("#password", "Parola123")
    page.page.fill("#password2", "Parola123")
    page.page.click("button:has-text('Hesabımı oluştur')")
    page.page.wait_for_load_state("networkidle")
    assert page.page.url.endswith("/panel/hos-geldiniz")


def test_admin_job_and_impersonation(page):
    page.login("admin@otelradar.local", "Admin123!")
    assert page.page.url.endswith("/admin")
    open_details(page.page)
    assert charts_drawn(page.page) >= 2
    page.go("/admin/veri-hatti")
    page.page.locator("form:has(input[value=uptake]) button").click()
    page.page.wait_for_load_state("networkidle")
    assert "başlatıldı" in page.page.inner_text(".flashes")
    page.go("/admin")
    page.page.locator("button[title='Otel panelini görüntüle']").first.click()
    page.page.wait_for_load_state("networkidle")
    assert "Yönetici görünümü" in page.page.inner_text("body")
    page.page.click("button:has-text('Yönetime dön')")
    page.page.wait_for_load_state("networkidle")
    assert "/admin" in page.page.url
    for path in ("/admin/api-maliyet", "/admin/model", "/admin/talep", "/admin/oteller/1"):
        assert page.go(path).status == 200
    assert not page.errors, page.errors


def test_dashboard_details_open_on_demand(browser, server):
    """Grafikler ilk bakışta görünmez; bölüm açılınca çizilir."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    p = Page(ctx.new_page(), server)
    p.login("otel@otelradar.local", "Demo1234!")
    assert charts_drawn(p.page) == 0 and not p.page.locator("canvas[data-source='dash-price']").is_visible()
    p.page.click("summary:has-text('Önümüzdeki 60 gün')")
    p.page.wait_for_timeout(300)
    assert p.page.locator("canvas[data-source='dash-price']").is_visible() and charts_drawn(p.page) == 1
    assert not p.errors, p.errors
    ctx.close()


def test_landing_start_form_leads_to_registration(browser, server):
    """Tanıtımdaki otel adı kutusu kayıt formuna taşır ve adı doldurur; ürün görüntüleri yüklenir, JS hatası olmaz."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(server + "/")
    assert page.locator(".land-map img").last.is_visible()
    page.fill("#otel-ust", "Deniz Feneri Butik Otel")
    page.click(".landing-hero .start-form button")
    page.wait_for_url("**/kayit?otel=*")
    assert page.input_value("#hotel_name") == "Deniz Feneri Butik Otel"
    page.goto(server + "/")
    for y in range(0, 9000, 600):
        page.evaluate(f"window.scrollTo(0, {y})")
        page.wait_for_timeout(60)
    page.wait_for_load_state("networkidle")
    broken = page.evaluate("[...document.images].filter(i => i.complete && i.naturalWidth === 0).length")
    assert broken == 0 and not errors
    page.wait_for_timeout(800)
    hidden = page.evaluate("[...document.querySelectorAll('.reveal')].filter(e => getComputedStyle(e).opacity < 0.9).length")
    assert hidden == 0, "kaydırınca ürün görüntüleri görünmeli"
    ctx.close()
