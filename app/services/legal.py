"""Yasal metinler: sitedeki sayfalar ve telefon uygulaması aynı metni gösterir."""
from __future__ import annotations

DRAFT = True  # hukukçu onayından sonra False yapılır; uyarı sitede ve uygulamada birlikte kalkar
DRAFT_NOTE = "Bu metin bir taslaktır ve yayına alınmadan önce bir hukukçu tarafından gözden geçirilmelidir."
TITLES = {
    "gizlilik": "Gizlilik Politikası",
    "kvkk": "KVKK Aydınlatma Metni",
    "kullanim-kosullari": "Kullanım Koşulları",
}
_PARTS = {
    "kvkk": [
        ("Veri sorumlusu", "{app} hizmeti kapsamında, otel yetkilisinin ad soyad ve e-posta bilgileri hesabın oluşturulması ve hizmetin sunulması amacıyla işlenir."),
        ("İşlenen veriler", "Yetkili ad soyad, e-posta adresi, oturum ve işlem kayıtları (IP adresi, zaman). Ayrıca otel için girilenler: fiyat sınırları, oda gideri, oda sayısı, ortalama doluluk ve takvim bağlantıları. Takvimlerden yalnızca dolu geceler okunur, misafir bilgisi alınmaz. Otelin iç sistemlerinden (PMS, kanal yöneticisi) hiçbir veri alınmaz."),
        ("Amaç ve hukuki sebep", "Sözleşmenin kurulması ve ifası, hukuki yükümlülüklerin yerine getirilmesi ve meşru menfaat kapsamında hizmet güvenliğinin sağlanması."),
        ("Haklarınız", "KVKK madde 11 kapsamındaki haklarınız için {contact}."),
    ],
    "gizlilik": [
        ("Topladığımız veriler", "Ad soyad, e-posta adresi, oturum ve işlem kayıtları (IP adresi, zaman), otel için girdiğiniz fiyat, gider, doluluk ve takvim bilgileri. Rakip analizi için kullanılan fiyat verileri halka açık kaynaklardan ve lisanslı API sağlayıcılarından alınır."),
        ("Verilerin paylaşımı", "{app} verilerinizi satmaz ve reklam için kullanmaz. Veriler yalnızca hizmetin çalışması için gereken sağlayıcılarda işlenir (barındırma ve e-posta sağlayıcılarının adları yayına alınmadan önce buraya eklenecek)."),
        ("Güvenlik", "Parolanız ve telefon uygulamasının oturum anahtarı sunucuda açık halde tutulmaz, yalnızca geri çevrilemeyen özetleri saklanır. Telefon uygulaması sunucuya şifreli bağlantıyla (https) ulaşır."),
        ("Çerezler", "Yalnızca oturum açık kalsın diye zorunlu bir oturum çerezi kullanılır. Reklam veya izleme çerezi kullanılmaz."),
        ("Telefon uygulaması", "Uygulama, oturum anahtarınızı telefonunuzun güvenli alanında, son açtığınız ekranların verisini de uygulamanın kendi alanında saklar; çıkış yaptığınızda ikisi de silinir. "
                               "Bildirim izni yalnızca sizin kurduğunuz günlük hatırlatma içindir. Uygulamada reklam ve izleme aracı yoktur."),
        ("Saklama süresi", "Abonelik iptalinden sonra hesap verileri 30 gün saklanır, ardından silinir veya anonimleştirilir. Hesabınızı uygulamadaki Hesabım ekranından silerseniz ad, e-posta ve oturum bilgileriniz hemen silinir; otelin başka kullanıcısı yoksa takvimleriniz, kurallarınız, önerileriniz ve bildirimleriniz de silinir. Fatura kayıtları yasal süreleri boyunca saklanır."),
        ("İletişim", "Gizlilikle ilgili sorularınız ve silme talepleriniz için {contact}."),
    ],
    "kullanim-kosullari": [
        ("Hizmetin kapsamı", "{app}, fiyat önerisi sunan bir karar destek aracıdır. Fiyatların uygulanması ve sonuçları tamamen tesisin sorumluluğundadır."),
        ("Etki rakamları", "Panelde gösterilen tüm gelir ve etki rakamları tahminidir; garanti edilmiş bir sonuç değildir."),
        ("Abonelik ve iptal", "Ücretsiz dönem bittiğinde abonelik, oda sayısına uyan paketin aylık ücretiyle kendiliğinden başlar ve aylık yenilenir. Bitişten 14 ve 3 gün önce bildirim gönderilir; dönem bitmeden iptal edilirse ücret doğmaz. "
                              "Abonelik panelden istenildiği zaman iptal edilebilir. Oda sayısı bağlanan takvimlerle doğrulanır; değişirse yeni ücret bir sonraki faturada geçerli olur."),
    ],
}


def parts(slug: str, app: str, support: str = "") -> list[tuple[str, str]]:
    contact = f"{support} adresine yazabilirsiniz" if support else "bize yazabilirsiniz (iletişim adresi yayına alınmadan önce buraya eklenecek)"
    return [(title, body.format(app=app, contact=contact)) for title, body in _PARTS[slug]]
