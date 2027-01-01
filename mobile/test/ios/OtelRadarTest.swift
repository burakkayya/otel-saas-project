import XCTest

/// Uygulamayı benzeticide baştan sona dener. Demo sunucu 8020'de, denetim ucu 8021'de olmalı (../sunucu.py).
/// Giriş bilgisi TEST_RUNNER_EPOSTA ve TEST_RUNNER_PAROLA ile verilir (tests/conftest.py'deki demo hesap).
final class OtelRadarTest: XCTestCase {
    let app = XCUIApplication(bundleIdentifier: "com.otelradar.app")
    let phone = XCUIApplication(bundleIdentifier: "com.apple.springboard")
    let email = ProcessInfo.processInfo.environment["EPOSTA"] ?? ""
    let password = ProcessInfo.processInfo.environment["PAROLA"] ?? ""

    override func setUp() { continueAfterFailure = false }

    // MARK: yardımcılar
    func shot(_ name: String) {
        sleep(1)
        let a = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        a.name = "ios-" + name; a.lifetime = .keepAlways
        add(a)
    }
    func fail(_ text: String, _ file: StaticString, _ line: UInt) { shot("HATA"); print(app.debugDescription); XCTFail(text, file: file, line: line) }
    func id(_ name: String) -> XCUIElement { app.descendants(matching: .any).matching(identifier: name).firstMatch }
    func text(_ part: String) -> XCUIElement { app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS %@", part)).firstMatch }

    func see(_ e: XCUIElement, _ what: String, _ timeout: TimeInterval = 30, file: StaticString = #filePath, line: UInt = #line) {
        if !e.waitForExistence(timeout: timeout) { fail("Görünmedi: \(what)", file, line) }
    }
    func see(_ part: String, _ timeout: TimeInterval = 30, file: StaticString = #filePath, line: UInt = #line) { see(text(part), part, timeout, file: file, line: line) }

    /// Görünene dek kaydırıp dokunur; sekme çubuğunun altında kalana dokunmaz.
    func tap(_ e: XCUIElement, _ what: String, file: StaticString = #filePath, line: UInt = #line) {
        see(e, what, file: file, line: line)
        // Klavyenin altında kalan öğe "dokunulabilir" görünür ama dokunuş tuşa gider: klavyenin üstüne kaydırılır
        let limit = { self.app.keyboards.firstMatch.exists ? self.app.keyboards.firstMatch.frame.minY - 8 : self.app.frame.height * 0.86 }
        for _ in 0..<10 where !e.isHittable || e.frame.midY > limit() { app.swipeUp(velocity: .slow) }
        if !e.isHittable { fail("Dokunulamadı: \(what)", file, line) }
        e.tap()
    }
    func tap(_ name: String, file: StaticString = #filePath, line: UInt = #line) { tap(id(name), name, file: file, line: line) }
    func button(_ part: String) -> XCUIElement { app.buttons.matching(NSPredicate(format: "label CONTAINS %@", part)).firstMatch }
    /// Seçenek düğmeleri (radio) iPhone'da "button" türünde sayılmaz.
    func exact(_ label: String) -> XCUIElement { app.descendants(matching: .any).matching(NSPredicate(format: "label == %@", label)).firstMatch }
    func tab(_ name: String, file: StaticString = #filePath, line: UInt = #line) {
        let b = app.tabBars.buttons[name]
        see(b, "sekme \(name)", file: file, line: line); b.tap()
    }
    func type(_ name: String, _ value: String, file: StaticString = #filePath, line: UInt = #line) {
        let e = id(name)
        see(e, name, file: file, line: line); e.tap()
        if let old = e.value as? String, !old.isEmpty { e.typeText(String(repeating: XCUIKeyboardKey.delete.rawValue, count: max(old.count, 30))) }
        guard let first = value.first else { return }
        // Benzeticinin klavyesi ilk harften sonra kısa süre takılır ve ardından gelen harfleri düşürür: ilki yazılır, beklenir, kalanı yazılır
        e.typeText(String(first)); usleep(700_000)
        if value.count > 1 { e.typeText(String(value.dropFirst())) }
        let typed = e.value as? String ?? ""
        if e.elementType == .secureTextField { XCTAssertEqual(typed.count, value.count, "\(name): yazılan harf sayısı", file: file, line: line) }
        else { XCTAssertEqual(typed, value, "\(name): alandaki yazı", file: file, line: line) }
    }
    func server(_ path: String) {
        let done = expectation(description: path)
        URLSession.shared.dataTask(with: URL(string: "http://localhost:8021/" + path)!) { _, _, _ in done.fulfill() }.resume()
        wait(for: [done], timeout: 90)
    }
    /// Aşağı çekip yeniler: swipeDown kısa kalır, yenileme başlamaz.
    func pull() {
        app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.35)).press(forDuration: 0.05, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.95)))
    }
    /// iOS parola kaydetmeyi sorabilir; test hesabı kaydedilmez.
    func dismissPasswordOffer() {
        for host in [phone, app] {
            for name in ["Not Now", "Şimdi Değil", "Şimdi değil"] where host.buttons[name].waitForExistence(timeout: 2) { host.buttons[name].tap(); return }
        }
    }
    func signIn(_ word: String) {
        type("eposta", email); type("parola", word)
        app.typeText("\n") // klavyenin Git tuşu
    }
    func open(file: StaticString = #filePath, line: UInt = #line) {
        server("basla"); app.launch()
        if id("eposta").waitForExistence(timeout: 8) { signIn(password); dismissPasswordOffer() }
        see(id("cephe"), "Bugün ekranı", 60, file: file, line: line)
    }

    // MARK: denemeler
    func test1_giris_ve_sekmeler() {
        server("basla"); app.launch()
        see(id("eposta"), "giriş", 60); sleep(2); shot("01-giris")
        XCTAssertEqual(app.webViews.count, 0, "uygulamada web görünümü olmamalı")
        for word in ["Ücretsiz den", "Kayıt ol", "€", "₺"] { XCTAssertFalse(text(word).exists, "girişte satış metni: \(word)") }

        signIn("yanlis-parola"); see("hatalı"); shot("02-yanlis-parola"); dismissPasswordOffer()
        type("parola", password); app.typeText("\n"); dismissPasswordOffer()
        see(id("cephe"), "Bugün ekranı", 60); shot("03-bugun")

        let before = id("baslik").label + id("fiyat").label
        id("pencere-2").tap(); sleep(1)
        XCTAssertNotEqual(id("baslik").label + id("fiyat").label, before, "başka gece seçilince cevap değişmeli")

        for (name, screen, file) in [("Öneriler", "oneriler", "04-oneriler"), ("Pazar", "pazar", "05-pazar"), ("Sonuçlar", "sonuclar", "06-sonuclar"), ("Ayarlar", "ayarlar", "07-ayarlar"), ("Bugün", "bugun", "08-bugun")] {
            tab(name); see(id(screen), name); sleep(1); shot(file)
            XCTAssertEqual(app.webViews.count, 0, "\(name): web görünümü olmamalı")
        }
    }

    func test2_gerekce_ve_kenardan_geri() {
        open(); tap("gerekce"); see(id("oneri"), "gerekçe"); sleep(1); shot("09-gerekce"); app.swipeUp(); shot("10-gerekce-alt")
        app.coordinate(withNormalizedOffset: CGVector(dx: 0, dy: 0.6)).press(forDuration: 0.05, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: 0.95, dy: 0.6)))
        XCTAssertTrue(id("bugun").waitForExistence(timeout: 10) && id("oneri").waitForNonExistence(timeout: 10), "kenardan kaydırınca geri dönmeli")
        tab("Öneriler"); exact("Takvim").tap(); sleep(1); shot("11-oneri-takvimi")
    }

    func test3_rakipler_ve_talep() {
        open(); tab("Pazar"); tap("rakiplere-git"); see(id("harita"), "harita zemini"); see("OpenStreetMap katkıcıları"); shot("12-rakipler")
        tap(button("rakibimiz değil"), "Çıkar"); see(app.alerts.firstMatch, "onay penceresi"); shot("13-onay"); app.alerts.buttons["Vazgeç"].tap()
        app.navigationBars.buttons.firstMatch.tap(); tap(button("Talep takvimi"), "Talep takvimi"); see(id("talep"), "talep"); sleep(1); shot("14-talep")
    }

    func test4_kurallar_ve_rapor() {
        open(); tab("Ayarlar"); tap("fiyat-kurallari")
        type("min_price_eur", "900"); type("max_price_eur", "100"); tap("kaydet")
        see(id("min_price_eur-hata"), "alan hatası"); sleep(6) // alttaki sonuç yazısı kaybolur; ekran hatalı alana kendisi kaymış olmalı
        XCTAssertTrue(id("min_price_eur").isHittable, "ekran hatalı alana kaymalı")
        see("Minimum fiyat, maksimum fiyattan küçük olmalı", 5); shot("15-alan-hatasi")
        type("min_price_eur", ""); type("max_price_eur", ""); tap("kaydet"); see("Ayarlar kaydedildi"); shot("16-kurallar")
        app.navigationBars.buttons.firstMatch.tap()

        tab("Sonuçlar"); tap("raporlara-git"); see(id("raporlar"), "raporlar"); tap(button("dosyayı al"), "dosya")
        let sheet = app.otherElements["ActivityListView"]
        see(sheet, "paylaşım penceresi", 60); shot("17-paylas")
        app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.2)).tap()
        XCTAssertTrue(sheet.waitForNonExistence(timeout: 20), "paylaşım penceresi kapanmalı")
    }

    func test5_hatirlatma() {
        open(); tab("Ayarlar"); tap("hatirlatma"); tap("hatirlatma-ac")
        let allow = phone.alerts.buttons.matching(NSPredicate(format: "label IN {'Allow','İzin Ver'}")).firstMatch
        see(allow, "bildirim izni", 15); allow.tap()
        see("için hatırlatma kuruldu"); shot("18-hatirlatma")
        tap(button("Saat: "), "saat"); see("Hatırlatma saati"); shot("19-saat"); app.buttons["Kapat"].tap()
        sleep(1); app.terminate(); app.launch(); see(id("cephe"), "oturum sürmeli", 60)
        tab("Ayarlar"); tap("hatirlatma"); see(id("hatirlatma-ac"), "anahtar")
        XCTAssertEqual("\(id("hatirlatma-ac").value ?? "")", "1", "hatırlatma kurulu görünmeli")
    }

    func test6_baglanti() {
        open(); tab("Pazar"); see(id("pazar"), "pazar"); sleep(1)
        server("dur"); pull(); see("Gösterilen veri"); shot("20-cevrimdisi")
        tab("Sonuçlar"); tap(button("Geçmiş test"), "Geçmiş test"); see("Veri alınamadı"); shot("21-veri-yok")
        server("basla"); button("Yeniden dene").tap(); see("gün önceden", 60); shot("22-geri-geldi"); app.navigationBars.buttons.firstMatch.tap() // üstteki ekranda sekme çubuğu yok
        server("bozuk"); tab("Bugün"); see(id("bugun"), "bugün"); pull(); see("Gösterilen veri"); server("basla")
    }

    func test8_doluluk_ve_oda_tipi() {
        open(); tab("Bugün")
        let rooms = app.textFields.matching(NSPredicate(format: "label BEGINSWITH %@", "Ortalama dolu oda")).firstMatch
        tap(rooms, "ortalama doluluk"); rooms.typeText("3"); shot("29-doluluk-sor"); tap(id("ortalama-kaydet"), "ortalama-kaydet")
        let before = "klavye \(app.keyboards.firstMatch.exists ? "\(app.keyboards.firstMatch.frame)" : "yok")"
        if !rooms.waitForNonExistence(timeout: 30) { // tek satırda yazılır: kütükte yalnız hata satırı görünür
            XCTFail("soru kalkmadı; düğme \(id("ortalama-kaydet").frame), \(before); ekranda: " + app.staticTexts.allElementsBoundByIndex.map(\.label).joined(separator: " | ").replacingOccurrences(of: "\n", with: " "))
        }
        tab("Ayarlar")

        tap(button("Doluluk takvimleri"), "Doluluk takvimleri"); see(id("takvimler"), "takvimler"); tap("tip-ekle")
        see(id("tip-adresi-hata"), "bağlantı hatası"); shot("32-oda-tipi-hata")
        type("tip-oda", "4"); type("tip-adresi", "https://ornek.invalid/tip.ics"); tap("tip-ekle")
        see("ulaşılamadı"); shot("33-oda-tipi-okunamadi")
    }

    func test7_koyu_yatay_ve_cikis() {
        open()
        XCUIDevice.shared.appearance = .dark; sleep(1); shot("23-koyu-bugun"); tab("Öneriler"); shot("24-koyu-oneriler"); tab("Pazar"); shot("25-koyu-pazar"); XCUIDevice.shared.appearance = .light
        tab("Bugün"); XCUIDevice.shared.orientation = .landscapeLeft; sleep(1); shot("26-yatay"); XCUIDevice.shared.orientation = .portrait; sleep(1)
        tab("Ayarlar"); tap("hesabim"); see(id("hesap"), "hesap"); shot("27-hesap"); tap("hesabi-sil"); see("kalıcı olarak silinir"); shot("28-hesap-sil")
        app.navigationBars.buttons.firstMatch.tap(); app.navigationBars.buttons.firstMatch.tap()
        tap("cikis"); app.alerts.buttons["Çıkış yap"].tap(); see(id("eposta"), "giriş")
        app.terminate(); app.launch(); see(id("eposta"), "yeniden açılınca giriş istenmeli", 60)
    }
}
