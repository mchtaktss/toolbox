# Sürüm notları

## 1.4.2 (31.12.2026)

- **RAM boşalt:** seçilen programlar yeşil çerçeve ve onay işaretiyle belli olur, kaç tane seçildiği düğmede yazar (seçim önceden ekranda görünmüyordu)
- **Seçilenleri kapat:** normal yoldan 4 saniyede kapanmayan program zorla kapatılır; onay penceresi bunu önceden söyler

## 1.4.1 (31.12.2026)

- **RAM boşalt:** onay penceresi arkada kalıp Toolbox'ı ve Ada'yı kilitleyebiliyordu; artık hep önde açılır
- RAM ve disk pencereleri açıkken Toolbox ve Ada kullanılmaya devam eder
- İş sürerken düğmeler sönük durur, işaretlediğin programlar yenilemede silinmez
- RAM boşaltılırken önündeki program ve Windows masaüstü yavaşlatılmaz

## 1.4.0 (31.12.2026)

**Ekran kaydı**
- Tek tuşla başlar ve biter (Ctrl+Alt+R): tam ekran ya da çizdiğin alan
- Bilgisayar sesi, istersen mikrofon ve fare imleciyle MP4 olarak `Videolar\Toolbox` klasörüne

**Ada (isteğe bağlı)**
- Ekranın üstünde Toolbox'la aynı sıvı camdan bir çentik: saat, hava, müzik, ses, parlaklık, Wi-Fi, Bluetooth, takvim, odak sayacı ve dosya rafı
- Altta uygulama çubuğu: açık ve sabitlenmiş programlar
- Masaüstü kartları: saat, hava, sistem, odak
- QR kodla telefon ve bilgisayar arasında dosya ve metin aktarma; yalnız yerel ağda, internete çıkmadan
- Mevsim süsleri: kar, sonbahar, çiçek, sarmaşık
- Tam ekran oyun ve filmde kendiliğinden çekilir

**Seçim senin**
- Kurulum sorar: yalnız Toolbox, Ada ile birlikte ya da başlat çubuğunun yerine de Ada
- Windows'un başlat çubuğu sen istemedikçe değişmez; tek tıkla geri gelir
- Ada, Toolbox ayarlarından tek düğmeyle açılıp kapanır

Cam artık ekranın yalnız gereken parçasını aldığı için Toolbox da daha az işlemci kullanır.

## 1.3.0 (31.12.2026)

- **Altı dil:** Türkçe, İngilizce, Almanca, Fransızca, İspanyolca, Rusça
- Bilgisayarın diliyle açılır; o dil yoksa İngilizce olur
- Kurulumda dil seçilebilir, sonradan çubuğa sağ tıklayıp **Dil** ile değiştirilebilir
- Hatırlatıcı cümleleri ve hesap makinesi seçilen dile uyar

## 1.2.0 (31.12.2026)

**Yenilikler**
- **RAM boşalt:** Arka plandaki programların o an kullanmadığı belleği geri alır ve ne kadar boşaldığını gösterir. Çok RAM kullanan açık programları sıralar; seçtiklerini onayını alıp normal yoldan kapatır, zorla sonlandırmaz.
- **Ağ bilgileri** (eski "IP ve ad"): IP adresi, alt ağ maskesi, MAC adresi, ağ geçidi, DNS, DHCP sunucusu, hız ve IP'nin statik mi dinamik mi olduğu. Bağlı olmayan kartların MAC adresleri de listelenir.
- **Disk durumu:** Her sürücünün doluluğu, modeli, türü ve sağlık durumu. Sürücüyü tarayıp en büyük 100 dosyayı listeler; tıklayınca klasöründe gösterir, hiçbir şeyi silmez.
- **Argus düğmesi:** Uygulamalar bölümünde. Gelişmiş görev yöneticisi Argus'u açar, kurulu değilse kurmayı önerir.

**Argus nedir?**
[Argus](https://github.com/Ray-lea/Argus), Windows için ücretsiz ve açık kaynak bir görev yöneticisidir. Windows'un kendi görev yöneticisinde olmayan şunları gösterir:
- İşlemci sıcaklığı ve disk sağlığı
- Hangi programın hangi portu ya da dosyayı kullandığı
- Son 30 günün kaynak kullanımı: geçmişte bir ana tıklayıp o sırada bilgisayarı neyin yorduğunu görebilirsin

Argus ayrı bir programdır, Toolbox'ın içinde gelmez. Düğmeye ilk bastığında sorar; onaylarsan winget ile resmi paketi indirilir ve Windows yönetici izni ister. İstemezsen Toolbox onsuz da eksiksiz çalışır.

**Lisans**
Toolbox artık AGPL-3.0 ile lisanslı. Kullanılan kütüphaneler UCUNCU-TARAF-LISANSLARI.md dosyasında.

## 1.1.0 (30.12.2026)

- Tema seçimi: Otomatik, Açık, Koyu (çubuğa sağ tıkla)
- Cam rengi: mavi, mor, pembe, turuncu, yeşil

## 1.0.0 (30.12.2026)

- İlk sürüm: sağ kenardan açılan cam çubuk, işlem halkası, notlar ve hatırlatıcılar
