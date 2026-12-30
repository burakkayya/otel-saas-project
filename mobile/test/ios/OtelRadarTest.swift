import XCTest

/// Uygulamayı benzeticide baştan sona dener. Demo sunucu 8020'de, denetim ucu 8021'de olmalı (../sunucu.py).
final class OtelRadarTest: XCTestCase {
    let app = XCUIApplication(bundleIdentifier: "com.otelradar.app")
    let phone = XCUIApplication(bundleIdentifier: "com.apple.springboard")
    var web: XCUIElement { app.webViews.firstMatch }

    override func setUp() { continueAfterFailure = false }

    func shot(_ name: String) {
        sleep(2)
        let a = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        a.name = "ios-" + name; a.lifetime = .keepAlways
        add(a)
    }

    func see(_ text: String, _ timeout: TimeInterval = 30, file: StaticString = #filePath, line: UInt = #line) {
        let found = web.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS %@ OR value CONTAINS %@", text, text)).firstMatch
        if !found.waitForExistence(timeout: timeout) { shot("HATA"); print(app.debugDescription); XCTFail("Görünmedi: \(text)", file: file, line: line) }
    }

    func tap(_ e: XCUIElement, file: StaticString = #filePath, line: UInt = #line) {
        if !e.waitForExistence(timeout: 20) { shot("HATA"); print(app.debugDescription); XCTFail("Bulunamadı: \(e)", file: file, line: line) }
        e.tap()
    }

    func type(_ e: XCUIElement, _ text: String) {
        tap(e)
        if let old = e.value as? String, !old.isEmpty, e.elementType == .textField { e.typeText(String(repeating: XCUIKeyboardKey.delete.rawValue, count: old.count)) }
        e.typeText(text)
    }

    func server(_ path: String) {
        let done = expectation(description: path)
        URLSession.shared.dataTask(with: URL(string: "http://localhost:8021/" + path)!) { _, _, _ in done.fulfill() }.resume()
        wait(for: [done], timeout: 90)
    }

    /// iOS parola kaydetmeyi sorabilir; test hesabı kaydedilmez.
    func dismissPasswordOffer() {
        for host in [phone, app] {
            for name in ["Not Now", "Şimdi Değil", "Şimdi değil"] where host.buttons[name].waitForExistence(timeout: 2) { host.buttons[name].tap(); return }
        }
    }

    func test1_giristen_cikisa() {
        app.launch()
        see("Giriş yapın", 60); sleep(3); shot("01-giris")
        XCTAssertFalse(web.links["Ücretsiz deneyin"].exists)

        let mail = web.textFields.firstMatch, pass = web.secureTextFields.firstMatch
        type(mail, "otel@otelradar.local"); type(pass, "yanlis-parola"); tap(web.buttons["Giriş yap"])
        see("E-posta veya parola hatalı"); shot("02-yanlis-parola")

        dismissPasswordOffer()
        type(web.secureTextFields.firstMatch, "Demo1234!"); tap(web.buttons["Giriş yap"])
        dismissPasswordOffer()
        XCTAssertTrue(web.links["Öneriler"].waitForExistence(timeout: 40)); shot("03-bugun")

        for (tab, text, name) in [("Öneriler", "Fiyat önerileri", "04-oneriler"), ("Pazar", "Rakip fiyatları", "05-pazar"),
                                  ("Sonuçlar", "Etki", "06-sonuclar"), ("Ayarlar", "Fiyat kuralları", "07-ayarlar"), ("Bugün", "Bugün", "08-bugun")] {
            tap(web.links[tab]); see(text); shot(name)
            let nav = web.links["Ayarlar"].frame
            XCTAssertLessThan(nav.maxY, app.frame.maxY - 15, "alt menü ana ekran çizgisinin üstünde olmalı")
            XCTAssertGreaterThan(nav.maxY, app.frame.maxY - 110, "alt menü ekranın dibinde olmalı")
        }
    }

    /// Her deneme oturumu açık uygulamadan başlar; biri kalırsa öbürleri yine çalışır.
    func open() {
        server("basla")
        app.launch()
        if !web.links["Öneriler"].waitForExistence(timeout: 40) { shot("HATA"); print(app.debugDescription); XCTFail("panel açılmadı") }
    }

    func test2_kenardan_kaydirma() {
        open(); tap(web.links["Sonuçlar"]); see("Geçmiş test"); tap(web.links["Ayarlar"]); see("Fiyat sınırlarınız"); sleep(1)
        let before = web.links["Geçmiş test"]
        for x in [0.0, 0.004, 0.015] where !before.exists {
            app.coordinate(withNormalizedOffset: CGVector(dx: x, dy: 0.7))
                .press(forDuration: 0.1, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: 0.95, dy: 0.7)), withVelocity: 600, thenHoldForDuration: 0.1)
            print("kaydırma x=\(x):", before.waitForExistence(timeout: 6))
        }
        shot("09-geri-kaydirma")
        XCTAssertTrue(before.exists, "kenardan kaydırınca önceki ekran gelmeli")
    }

    // DENEY-BASLA
    func test2b_deney() {
        for v in ["yalin", "gecissiz", "esnek", "temsilcisiz", "kendi", "geri"] {
            app.launchArguments = ["-deney", v]
            open(); tap(web.links["Sonuçlar"]); see("Geçmiş test"); tap(web.links["Ayarlar"]); see("Fiyat sınırlarınız"); sleep(2)
            app.coordinate(withNormalizedOffset: CGVector(dx: 0, dy: 0.7)).press(forDuration: 0.05, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: 0.8, dy: 0.7)))
            print("DENEY \(v):", web.links["Geçmiş test"].waitForExistence(timeout: 8)); shot("deney-" + v)
        }
        app.launchArguments = []
    }
    // DENEY-BITIR

    func test3_csv() {
        open()
        // CSV: telefonun paylaşım penceresi
        tap(web.links["Sonuçlar"]); tap(web.links["Raporlar"]); see("Öneriye uyum")
        tap(web.links.matching(NSPredicate(format: "label CONTAINS 'indir'")).firstMatch)
        let sheet = app.otherElements["ActivityListView"]
        if !sheet.waitForExistence(timeout: 60) { shot("HATA"); print(app.debugDescription); XCTFail("paylaşım penceresi açılmadı") }
        shot("10-csv-paylas")
        app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.25)).tap() // pencerenin dışı
        if !sheet.waitForNonExistence(timeout: 10) {
            app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.59)).press(forDuration: 0.1, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.98)))
        }
        XCTAssertTrue(sheet.waitForNonExistence(timeout: 20), "paylaşım penceresi kapanmalı")
        see("Öneriye uyum")
    }

    func test4_hatirlatma() {
        open()
        // günlük hatırlatma ve izin penceresi
        tap(web.links["Ayarlar"]); tap(web.links["Hesabım"]); see("Günlük hatırlatma")
        let box = web.switches.firstMatch.exists ? web.switches.firstMatch : web.checkBoxes.firstMatch
        tap(box)
        let allow = phone.alerts.buttons.matching(NSPredicate(format: "label IN {'Allow','İzin Ver'}")).firstMatch
        XCTAssertTrue(allow.waitForExistence(timeout: 15)); allow.tap()
        see("için kuruldu"); shot("11-hatirlatma")

        // kapatıp açınca oturum ve hatırlatma sürer
        sleep(2); app.terminate(); app.launch()
        XCTAssertTrue(web.links["Öneriler"].waitForExistence(timeout: 40))
        tap(web.links["Ayarlar"]); tap(web.links["Hesabım"]); see("Günlük hatırlatma")
        let again = web.switches.firstMatch.exists ? web.switches.firstMatch : web.checkBoxes.firstMatch
        XCTAssertEqual("\(again.value ?? "")", "1", "hatırlatma kurulu görünmeli")
    }

    func test5_baglanti() {
        open()
        // bağlantı kopar, gelince kendiliğinden döner
        server("dur"); tap(web.links["Pazar"])
        see("Bağlantı kurulamadı"); shot("12-cevrimdisi")
        server("basla")
        XCTAssertTrue(web.links["Öneriler"].waitForExistence(timeout: 40)); shot("13-geri-geldi")

        // sunucu 503 verirken de aynı ekran, düzelince kendiliğinden döner
        server("bozuk"); tap(web.links["Pazar"])
        see("Bağlantı kurulamadı")
        server("basla")
        XCTAssertTrue(web.links["Öneriler"].waitForExistence(timeout: 40))

        // sayfa yüklenirken başka bağlantıya dokunulursa ikincisi açılır, çevrimdışı ekranı araya girmez
        server("dondur"); tap(web.links["Pazar"]); sleep(1); tap(web.links["Ayarlar"]); sleep(1); server("coz")
        see("Fiyat kuralları")
    }

    func test6_yatay_ve_cikis() {
        open()
        // yatay
        XCUIDevice.shared.orientation = .landscapeLeft; shot("14-yatay"); XCUIDevice.shared.orientation = .portrait; sleep(1)

        // çıkış
        tap(web.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS 'hesap menüsü'")).firstMatch)
        shot("15-menu"); tap(web.buttons["Çıkış yap"]); see("Giriş yapın")
        app.terminate(); app.launch(); see("Giriş yapın", 40)
    }
}
