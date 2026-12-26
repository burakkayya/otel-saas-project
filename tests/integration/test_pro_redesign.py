"""Profesyonel arayüz turu: tanıtım akışı, iddialı ama doğru metin, panel görünüm seçimi, marka varlıkları."""
import re
from pathlib import Path


def test_landing_start_form_prefills_registration(client):
    """Tanıtımdaki 'otelinizin adı' kutusu kayıt formunu önceden doldurur."""
    html = client.get("/").text
    assert 'action="/kayit"' in html and 'name="otel"' in html
    reg = client.get("/kayit", params={"otel": "  Mavi Koy Butik Otel  "}).text
    assert 'value="Mavi Koy Butik Otel"' in reg
    long = client.get("/kayit", params={"otel": "x" * 400}).text
    assert 'value="' + "x" * 120 + '"' in long
    assert "<script>alert(1)</script>" not in client.get("/kayit", params={"otel": "<script>alert(1)</script>"}).text


def test_landing_has_no_unbacked_claims(client):
    """İddialı ama doğru: uydurma müşteri sayısı, referans ya da kesin gelir artışı vaadi yok."""
    html = client.get("/").text.lower()
    for phrase in ("gelirinizi artır", "garanti", "müşterimiz", "daha fazla gelir", "ek kâr", "kurtarılan gelir"):
        assert phrase not in html
    assert "ölçülür" in html and "güven düzeyi" in html


def test_landing_sample_is_labelled(client):
    """Açılıştaki kurgusal öneri 'örnek' olarak etiketlidir."""
    assert "Örnek öneri" in client.get("/").text


def test_dashboard_keeps_details_closed(hotel_browser):
    """İlk bakışta öneri ve yapılacaklar görünür; grafikler ve gerekçe kapalı bölümlerdedir."""
    html = hotel_browser.get("/panel").text
    assert "data-density" not in html
    first_look = re.sub(r"<details.*?</details>", "", re.sub(r'<details class="table-view">.*?</details>', "", html, flags=re.S), flags=re.S)
    assert "Önce bunlara bakın" in first_look and "Gerekçeyi incele" in first_look
    assert "data-chart=" not in first_look and 'class="drivers"' not in first_look
    assert html.count('<details class="more"') >= 2


def test_sidebar_is_short_and_reaches_every_section(hotel_browser, admin_browser):
    """Ana menü kısa kalır; diğer ekranlara bölüm içi sekmelerden ulaşılır."""
    for browser, start, limit, targets in (
        (hotel_browser, "/panel", 5, {"/panel/rakipler", "/panel/talep", "/panel/backtest", "/panel/raporlar", "/panel/oda-tipleri", "/panel/abonelik", "/panel/hesap"}),
        (admin_browser, "/admin", 6, {"/admin/kullanicilar", "/admin/faturalar", "/admin/paketler", "/admin/oda-eslemeleri", "/admin/talep", "/admin/etki", "/admin/uyumluluk", "/admin/denetim"}),
    ):
        nav = re.search(r'<nav class="nav".*?</nav>', browser.get(start).text, re.S).group(0)
        links = re.findall(r'href="([^"]+)"', nav)
        assert len(links) == limit
        found = set(links)
        for href in links:
            sub = re.search(r'<nav class="subnav".*?</nav>', browser.get(href).text, re.S)
            found |= set(re.findall(r'href="([^"]+)"', sub.group(0))) if sub else set()
        assert targets <= found, targets - found


def test_product_shots_exist_and_are_local(client):
    """Tanıtımdaki ürün görüntüleri yerel dosyalardır ve gerçekten vardır."""
    import re

    html = client.get("/").text
    srcs = re.findall(r'<img src="(/static/img/shots/[^"?]+)', html)
    assert len(srcs) >= 4
    for s in srcs:
        assert Path("app" + s).exists(), s
        assert client.get(s).status_code == 200


def test_logo_mark_is_shared(client, hotel_browser):
    """Yeni logo işareti (oda kapısı kilidi + radar ekranı) her düzende aynı makrodan gelir; favicon günceldir."""
    for html in (client.get("/").text, client.get("/giris").text, hotel_browser.get("/panel").text):
        assert 'class="bm-radar"' in html
    assert "bm" not in Path("app/static/img/favicon.svg").read_text(encoding="utf-8")
    assert client.get("/static/img/favicon.svg").status_code == 200


def test_all_landing_samples_are_labelled(client):
    """Kurgusal veri gösteren her görsel (canlı panel ve ürün görüntüleri) 'Örnek veri' etiketi taşır."""
    html = client.get("/").text
    assert html.count("Örnek veri") >= 4 and "Örnek öneri" in html


def test_public_copy_avoids_outcome_promises(client):
    """Tanıtım ve paket metinleri kesin sonuç vaat etmez, tutarlıdır ve pilot kapsamını söyler."""
    landing, pricing = client.get("/").text, client.get("/fiyatlar").text
    for phrase in ("rakiplerinizden önce", "doğru fiyat.", "kaldıramayacağı", "Ertesi sabah", "Rakiplerimi göster"):
        assert phrase not in landing and phrase not in pricing, phrase
    assert "Pilot dönemde" in pricing and "OTA" in pricing


def test_reveal_hidden_state_requires_running_js():
    """Ürün görüntülerinin gizli başlangıcı yalnızca app.js gözlemciyi kurduğunda geçerlidir (JS hatasında içerik görünür)."""
    css = Path("app/static/css/site.css").read_text(encoding="utf-8")
    js = Path("app/static/js/app.js").read_text(encoding="utf-8")
    assert ".reveal-ready .reveal" in css and ".js-motion .reveal" not in css
    assert 'classList.add("reveal-ready")' in js and "@media print { .reveal" in css


def test_hero_shows_detected_status_instead_of_manual_button(hotel_browser):
    """Kahraman alanda elle 'Uyguladım' yok; sistemin tespit ettiği durum rozeti var."""
    html = hotel_browser.get("/panel").text
    hero = html.split('class="answer-row"', 1)[1].split("</section>", 1)[0]
    assert "/aksiyon" not in hero and "Uyguladım" not in hero
    assert any(s in hero for s in ("Uygulandı", "Kısmen uygulandı", "Uygulanmadı", "Henüz gözlenmedi"))


def test_dashboard_does_not_claim_prices_are_right_when_unobserved(hotel_browser, monkeypatch):
    """Otelin fiyatı hiç gözlenmediyse "Fiyatlarınız yerinde" denmez."""
    from app.services import analytics

    real = analytics.hotel_dashboard

    def unobserved(*a, **kw):
        return {**real(*a, **kw), "focus": [], "action_counts": {"raise": 0, "lower": 0, "hold": 0}}

    monkeypatch.setattr(analytics, "hotel_dashboard", unobserved)
    # cephe verisi (JSON) fiyatı gözlenen gecelerin kendi gerekçelerini taşır; burada yalnız ekrandaki özet sınanır
    html = re.sub(r'<script type="application/json".*?</script>', "", hotel_browser.get("/panel").text, flags=re.S)
    assert "yerinde" not in html and "henüz gözlenmedi" in html
