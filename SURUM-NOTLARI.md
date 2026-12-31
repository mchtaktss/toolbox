# Sürüm notları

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
