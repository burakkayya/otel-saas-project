# Senaryo raporu: motor hangi durumda doğru, hangisinde yanlış hesaplıyor?

29 Aralık 2026, motor `v5.2-senaryo` (v5.3 aynı listeden geçiyor). Her durumun doğru fiyatı baştan yazıldı, öneri gerçek yoldan (veritabanı → motor → ekrandaki başlık) alındı.
Örnek otelin olağan fiyatı 100 €, 8 rakibi 72-150 € arasında, hafta sonu herkes %10 pahalı. Fiyatlar iki ayrı rastgele gürültüyle denendi, kötü olanı yazıldı.
Doğru fiyatlar elle yazılmış beklentilerdir, gerçek satış verisi değildir. Aynı liste kalıcı testtir: `tests/integration/test_scenarios.py`.

31 Aralık 2026 (v6): iCal paylaşmayan otelin kuralı değişti (v7: ortalama doluluk, YAPILANLAR §38), takvimli otelin kuralı ayrıdır; aşağıdaki tablo ve sanal otel sayıları önceki motorundur. Güncel ölçüm: `YAPILANLAR.md` §38.

| | Önceki motor | Şimdiki |
|---|---|---|
| İyi | 85 | 101 |
| Yavaş (yön doğru, fiyata birkaç günde varır) | 5 | 4 |
| Yanlış | 15 | 0 |

## Hâlâ iyi hesaplayamadığımız durumlar

Bunlar fiyat verisinden görülemez ya da bilerek yavaş gidilir; sanal otellerde kaybın geldiği yerler de bunlardır.

1. **Takvimi bağlı olmayan ve zaten değerinin çok üstünde fiyatlı otel.** Dolaylı işaretlerden (satışta görünmediği geceler, benzer puanlı oteller, otelcinin yazdığı ortalama) artık büyük ölçüde tanınır ama 128 denemede 6 otel yine %1'den çok kaybetti (en kötü %3,8). Kesin çözüm iCal: takvimi bağlı 30 denemede toplam kâr artışı %8,9, %1'den çok kaybeden 1 otel (%1,1).
2. **Rakip fiyatlarının çok oynak olduğu yer (gerçek Beyoğlu verisi).** Bütün rakipler %50 pahalandığında 100 gecenin 14'ünde motor "koruyun" diyordu, şimdi 6'sında. Rakiplerin beşi dolup kalanlar pahalanınca 21'indeydi, şimdi 8'inde.
3. **İlk hafta.** Topluca ucuzlama hemen görülür. Topluca pahalanmada zam bilerek 7 gün bekletilir: erken zam denemelerde zarar eden oteli artırdı.
4. **Yavaş kayan sezon.** Otel sezonu tek fiyatla geçiyorsa uzak gecelerde zammın bir bölümü ilk günde, kalanı sonraki haftalarda önerilir.
5. **Büyük indirim.** Tek adımda en çok %15 (pazar yarıya indiyse %25); gece yakınsa hepsi yetişmeyebilir.
6. **Ucuz odası dolan otel.** Üst odaların oranı haftalık okumada varsa tanınır; yoksa başlık "ucuz odanız dolduysa değiştirmeyin" diye uyarır.
7. **Gün içinde başlayan yoğunluk.** Kendi doluluğunuz takvimden saatte bir okunur ve öneri yenilenir. Rakiplere öğleden sonra ikinci bakış hazır, varsayılan kapalı; kapalıyken ertesi sabah görülür.


## A Piyasa oynaması

| Durum | Otelin fiyatı | Doğrusu | Önceki öneri | Şimdiki öneri | Sonuç |
|---|---|---|---|---|---|
| Hiçbir şey değişmedi | 99 | 100 | 99 | 99 | İyi |
| Hiçbir şey değişmedi, cumartesi | 110 | 110 | 110 | 110 | İyi |
| Bütün rakipler o gece x1.1 | 99 | 108 | 109 | 109 | İyi |
| Bütün rakipler o gece x1.2 | 99 | 117 | 117 | 117 | İyi |
| Bütün rakipler o gece x1.5 | 100 | 142 | 138 | 138 | İyi |
| Bütün rakipler o gece x2.0 | 100 | 185 | 178 | 177 | İyi |
| Bütün rakipler o gece x3.0 | 99 | 270 | 248 | 248 | İyi |
| Bütün rakipler o gece x0.9 | 99 | 92 | 94 | 94 | İyi |
| Bütün rakipler o gece x0.8 | 99 | 84 | 85 | 85 | İyi |
| Bütün rakipler o gece x0.6 | 99 | 68 | 84 | 84 | Yavaş |
| Yarısı %60 pahalandı, yarısı aynı | 99 | 118 | 121 | 120 | İyi |
| 8 rakipten 3'ü %60 pahalandı | 99 | 105 | 100 | 99 | İyi |
| Yarısı pahalandı, yarısı ucuzladı | 99 | 100 | 99 | 99 | İyi |
| Tek rakip x5 (yanlış fiyat) | 99 | 100 | 99 | 99 | İyi |
| Tek rakip x0,2 (yanlış fiyat) | 99 | 100 | 99 | 99 | İyi |
| İki rakip x4 (yanlış fiyat) | 99 | 100 | 100 | 99 | İyi |
| Üç gecelik festival, hepsi x1,6 | 100 | 150 | 146 | 146 | İyi |
| On gecelik bayram, hepsi x1,6 | 100 | 150 | 146 | 146 | İyi |
| Üç haftalık fuar dönemi, hepsi x1,5 | 100 | 143 | 99 (yanlış) | 137 | İyi |

## B Pazar bütün gecelerde kaydı

| Durum | Otelin fiyatı | Doğrusu | Önceki öneri | Şimdiki öneri | Sonuç |
|---|---|---|---|---|---|
| Rakipler bugün bütün gecelerde x1.3, yakın gece | 100 | 124 | 100 (yanlış) | 121 | İyi |
| Rakipler bugün bütün gecelerde x1.3, 13. gece | 100 | 124 | 99 (yanlış) | 125 | İyi |
| Rakipler bugün bütün gecelerde x1.3, 40. gece | 100 | 124 | 100 (yanlış) | 123 | İyi |
| Rakipler bugün bütün gecelerde x0.8, yakın gece | 101 | 84 | 101 (yanlış) | 85 | İyi |
| Rakipler bugün bütün gecelerde x0.8, 13. gece | 99 | 84 | 100 (yanlış) | 85 | İyi |
| Rakipler bugün bütün gecelerde x0.8, 40. gece | 100 | 84 | 100 (yanlış) | 89 | İyi |
| Sezon açılıyor: rakipler her gece biraz pahalı, otel sabit (20. gece) | 100 | 122 | 100 (yanlış) | 118 | İyi |
| Sezon açılıyor: rakipler her gece biraz pahalı, otel sabit (50. gece) | 99 | 155 | 99 (yanlış) | 129 | Yavaş |
| Sezon kapanıyor: rakipler giderek ucuz, otel sabit (40. gece) | 100 | 72 | 100 (yanlış) | 85 | Yavaş |
| Sezon açılıyor, otel de aynı artışı yapmış | 150 | 148 | 150 | 150 | İyi |

## C Dolan rakipler

| Durum | Otelin fiyatı | Doğrusu | Önceki öneri | Şimdiki öneri | Sonuç |
|---|---|---|---|---|---|
| 1 rakip satışta değil, kalanlar aynı | 99 | 100 | 99 | 99 | İyi |
| 3 rakip satışta değil, kalanlar aynı | 99 | 104 | 99 | 99 | İyi |
| 5 rakip satışta değil, kalanlar aynı | 99 | 110 | 100 | 99 | İyi |
| 5 rakip satışta değil, kalanlar x1,6 | 99 | 155 | 147 | 148 | İyi |
| 7 rakip satışta değil, kalan x1,8 | 99 | 140 | 139 | 132 | İyi |
| 7 rakip satışta değil, kalan aynı fiyat | 99 | 115 | 135 | 99 | İyi |
| Hepsi satışta değil | 100 | 135 | 134 | 136 | İyi |
| Hepsi satışta değil, bu gece | 100 | 135 | 135 | 136 | İyi |
| Yalnız ucuzlar doldu, pahalılar aynı | 99 | 106 | 100 | 99 | İyi |
| Yalnız pahalılar doldu, ucuzlar aynı | 99 | 104 | 99 | 99 | İyi |
| 5 rakip kış boyu kapalı | 99 | 100 | 99 | 99 | İyi |
| Bütün rakipler kış boyu kapalı | 99 | 100 | 99 | 99 | İyi |
| 5 rakip her cumartesi en az iki gece istiyor (tek gece fiyatı yok) | 110 | 110 | 110 | 110 | İyi |
| 5 rakip 8 gece üst üste dolu, kalanlar x1,3 | 99 | 128 | 124 | 125 | İyi |
| Rakipler dolmuş ama kalanlar ucuzlamış | 100 | 95 | 88 | 100 | İyi |
| 7 rakip satışta değil, kalan x5 (yanlış) | 100 | 135 | 250 (yanlış) | 148 | İyi |
| 6 rakip satışta değil, kalan 2 aynı fiyat | 99 | 115 | 103 | 104 | İyi |
| Gece yaklaşırken 4 rakip dolu, kalan x1,2 | 111 | 122 | 125 | 128 | İyi |

## D Otelin kendi fiyatı

| Durum | Otelin fiyatı | Doğrusu | Önceki öneri | Şimdiki öneri | Sonuç |
|---|---|---|---|---|---|
| Yanlış girilmiş: 10 € (olağan 100) | 10 | 100 | 12 (yanlış) | 101 | İyi |
| Yanlış girilmiş: 1000 € (olağan 100) | 992 | 100 | 851 (yanlış) | 101 | İyi |
| O gece %40 ucuz kalmış | 60 | 100 | 74 | 100 | İyi |
| O gece %40 pahalı kalmış | 140 | 100 | 119 | 119 | Yavaş |
| O gece otelin fiyatı yok | – | 100 | 101 | 101 | İyi |
| Bu gece son dakika indirimi yapmış (60), doluluk bilinmiyor | 60 | 70 | 75 | 75 | İyi |
| Yoğun gece, otel fiyatı zaten 155 yapmış (rakip x1,6) | 154 | 155 | 148 | 154 | İyi |
| Yoğun gece, otel 220 yapmış (rakip x1,6) | 220 | 165 | 187 | 187 | İyi |
| Otel hafta sonu zam yapmıyor, rakipler %10 yapıyor | 100 | 108 | 104 | 105 | İyi |
| Otel hafta sonu %40 zam yapıyor, rakipler %10 | 140 | 125 | 119 | 119 | İyi |
| Otel hep aynı fiyat, rakipler hafta sonu x1,5 | 100 | 140 | 136 | 137 | İyi |
| Ucuz oda bitti, Google'da pahalı odası görünüyor (170) | 169 | 170 | 143 (yanlış) | 169 | İyi |
| Otel yeni bağlandı, geçmiş yok, rakipler x1,5 | 100 | 143 | 135 | 136 | İyi |
| Otel yalnız bu gece için fiyat açmış | 99 | – | 99 | 99 | İyi |
| Pahalı otel (1.500 €), rakipler x1,3 | 1488 | 1875 | 1864 | 1863 | İyi |
| Çok ucuz otel (12 €), değişiklik yok | 12 | 12 | 12 | 12 | İyi |
| Ucuz oda bitti, pahalı odası görünüyor: suitin önerisi | 170 | 170 | 246 (yanlış) | 170 | İyi |

## E Doluluk ve son günler

| Durum | Otelin fiyatı | Doğrusu | Önceki öneri | Şimdiki öneri | Sonuç |
|---|---|---|---|---|---|
| Bu gece, otel boş, pazar aynı | 100 | 100 | 100 | 100 | İyi |
| Bu gece, otel boş, rakipler x0,8 | 100 | 82 | 85 | 85 | İyi |
| Bu gece, otel boş, rakipler x1,3 | 100 | 112 | 100 | 100 | İyi |
| Bu gece, otel boş, rakipler x1,6 (yoğun) | 100 | 150 | 145 | 145 | İyi |
| Otel %95 dolu, rakipler x0,7 | 99 | 100 | 99 | 99 | İyi |
| Otel %95 dolu, geceye 30 gün, pazar aynı | 110 | 112 | 116 | 118 | İyi |
| Otel boş, komşu geceler dolu, pazar aynı | 99 | 95 | 93 | 93 | İyi |
| Uzak gece (55. gün), rakipler x0,7 | 101 | 85 | 87 | 87 | İyi |
| Uzak gece (55. gün), rakipler x1,6 | 101 | 150 | 145 | 146 | İyi |

## F Takvim bilgisi

| Durum | Otelin fiyatı | Doğrusu | Önceki öneri | Şimdiki öneri | Sonuç |
|---|---|---|---|---|---|
| Bayram ama rakipler aynı fiyatta | 99 | 103 | 105 | 104 | İyi |
| Bayram, rakipler x0,8 | 100 | 95 | 100 | 100 | İyi |
| Talep skoru 0, rakipler aynı | 100 | 97 | 98 | 100 | İyi |
| Talep skoru 100, rakipler aynı | 99 | 104 | 106 | 105 | İyi |
| Talep skoru 100, rakipler x0,8 | 99 | 86 | 90 | 90 | İyi |

## G Az ya da eksik veri

| Durum | Otelin fiyatı | Doğrusu | Önceki öneri | Şimdiki öneri | Sonuç |
|---|---|---|---|---|---|
| 0 rakip, pazar aynı | 99 | 100 | 99 | 99 | İyi |
| 1 rakip, pazar aynı | 99 | 100 | 99 | 99 | İyi |
| 2 rakip, pazar aynı | 99 | 100 | 99 | 99 | İyi |
| 3 rakip, pazar aynı | 99 | 100 | 99 | 99 | İyi |
| 1 rakip, o gece x1,5 | 99 | 110 | 99 | 99 | İyi |
| 2 rakip, o gece x1,5 | 99 | 125 | 124 | 124 | İyi |
| 3 rakip, o gece x1,5 | 99 | 135 | 129 | 129 | İyi |
| Rakip fiyatlarının yarısı okunamadı | 99 | 100 | 100 | 99 | İyi |
| Rakipler çok farklı düzeyde (30-400 €) | 99 | 100 | 99 | 99 | İyi |
| Rakipler çok farklı düzeyde, hepsi x1,5 | 100 | 143 | 138 | 138 | İyi |
| Rakip fiyatları çok oynak (±%15) | 95 | 100 | 98 | 95 | İyi |
| Bir rakip takipten yeni çıktı, biri yeni girdi | 99 | 100 | 100 | 99 | İyi |

## H Oda, sınır, strateji

| Durum | Otelin fiyatı | Doğrusu | Önceki öneri | Şimdiki öneri | Sonuç |
|---|---|---|---|---|---|
| Suit, pazar aynı | 175 | 180 | 180 | 175 | İyi |
| Suit, rakipler x1,6 | 175 | 270 | 256 | 256 | İyi |
| Suit o gece standartla aynı fiyatta kalmış | 97 | 180 | 121 | 181 | İyi |
| En çok 120 € sınırı, rakipler x1,6 | 99 | 120 | 120 | 120 | İyi |
| En az 95 € sınırı, rakipler x0,6 | 99 | 95 | 95 | 95 | İyi |
| En az 130 € sınırı, fiyat 100 | 99 | 130 | 130 | 130 | İyi |
| Temkinli, rakipler x1,6 | 100 | 135 | 128 | 127 | İyi |
| Agresif, rakipler x1,6 | 99 | 158 | 146 | 159 | İyi |
| Temkinli, rakipler x1,2 | 99 | 110 | 117 | 110 | İyi |
| Agresif, rakipler x1,2 | 99 | 119 | 117 | 121 | İyi |

## I Otelin konumu

| Durum | Otelin fiyatı | Doğrusu | Önceki öneri | Şimdiki öneri | Sonuç |
|---|---|---|---|---|---|
| Otel rakiplerinin %50 üstünde (bilerek), pazar aynı | 149 | 150 | 149 | 149 | İyi |
| Otel rakiplerinin %50 üstünde, rakipler x1,6 | 150 | 195 | 221 | 184 | İyi |
| Otel rakiplerinin yarısı fiyatta, rakipler x1,6 | 50 | 75 | 73 | 73 | İyi |
| Otel rakiplerinin yarısı fiyatta, rakipler x0,6 | 50 | 42 | 42 | 42 | İyi |
| Otel rakiplerinin %50 üstünde, rakipler kalıcı x1,3 | 149 | 160 | 149 | 175 | İyi |
