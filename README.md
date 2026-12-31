# Toolbox

Windows için sağ kenardan açılan sıvı cam araç çubuğu. Fareyi ekranın sağ kenarına götürünce gelir, uzaklaşınca gizlenir. Bir simgenin üstüne gelince işlemler yuvarlak bir halka olarak açılır.

![Toolbox](gorseller/tanitim.png)

## Neler yapar

- **Görsel:** JPG, PNG, WEBP, BMP ve PDF dönüştürme, küçültme, boyutlandırma, görseldeki yazıyı okuma
- **PDF ve Ofis:** birleştirme, bölme, küçültme, parola koyma ve kaldırma; Word, Excel, CSV ve metin dönüşümleri
- **Dosya:** toplu adlandırma, ZIP, MD5/SHA256, çöpe gönderme
- **Pano:** harf düzeltme, düz metin, JSON, QR kod, çeviri
- **Ekran:** alan yakalama, ekrandaki yazıyı kopyalama, ekrana görsel iğneleme, renk seçme
- **Ekran kaydı:** tek tuşla (Ctrl+Alt+R) tam ekran ya da seçilen alan; bilgisayar sesi ve mikrofonla MP4
- **Müzik:** çal/durdur, önceki/sonraki, ses, çalan parçanın adı
- **Pencere:** hep üstte tutma, saydamlaştırma, yana yaslama
- **Notlar:** kendiliğinden kaydedilen cam not paneli, zamanlayıcı ve hatırlatıcı ("yarın 09:30 toplantı")
- **Araçlar:** RAM boşaltma, ağ bilgileri (IP, alt ağ maskesi, MAC, ağ geçidi, DNS, statik/dinamik), sürücü ayrıntıları ve en büyük dosyalar, şifre üretme
- **Argus:** gelişmiş görev yöneticisi [Argus](https://github.com/Ray-lea/Argus) tek tıkla açılır; ayrı bir programdır, kurulu değilse winget ile kurmayı önerir
- **Arama:** işlem, uygulama ve hesap (`1250*1,2`)
- **Hızlı:** sık ve yakın zamanda kullandıkların kendiliğinden öne gelir

## Kurulum

**[Toolbox'ı indir](https://github.com/mchtaktss/toolbox/releases/latest)** (Windows 10/11, 64 bit)

`Toolbox-Kurulum` dosyasını indir, çift tıkla, kur. Python ya da yönetici izni istemez. Windows uyarı gösterirse **Ek bilgi > Yine de çalıştır** de.

### Kaynak koddan çalıştırmak

Python 3.11 gerekir.

```powershell
git clone https://github.com/mchtaktss/toolbox.git
cd toolbox
python -m pip install -r requirements.txt
pythonw toolbox.py
```

İlk açılışta masaüstüne kısayol koyar.

### Kurulum dosyası üretmek

PyInstaller ve Inno Setup 6 kuruluysa:

```powershell
powershell -ExecutionPolicy Bypass -File kurulum\paketle.ps1
```

`cikti` klasöründe, Python istemeyen ve yönetici izni sormayan `Toolbox-Kurulum-<sürüm>.exe` oluşur.

## Kullanım

- Dosyayı çubuğa sürükle ya da doğrudan bir işlemin üstüne bırak.
- Halkada ikinci sayfaya fare tekerleğiyle ya da ortaya tıklayarak geç.
- Ayarlar için çubuğa sağ tıkla: dil, tema (otomatik, açık, koyu), cam rengi, buzlu cam, hep açık, açılışta başlat.
- Çubuk, camın arkasını canlı gösterebilmek için ekran görüntülerinde çıkmaz. Ayarlardaki "Çekimde görün" bunu değiştirir.

## Ada

Ada, Toolbox'ın isteğe bağlı parçasıdır; kurulumda sorulur, sonradan çubuğa sağ tıklayıp **Ada** ile açılıp kapatılır.

- **Çentik:** fareyi ekranın üst ortasına götür. Saat, hava, müzik, ses, parlaklık, takvim, odak sayacı ve dosya rafı açılır; sayfalar fare tekerleğiyle değişir.
- **Alt çubuk:** açık ve sabitlenmiş uygulamalar. Sağ tıkla sabitle, sırala ya da kapat.
- **Başlat çubuğu:** Windows'unki sen istemedikçe değişmez. **Başlat çubuğu** düğmesi ikisi arasında geçer, yine basınca eskisi döner. Ada ya da Toolbox kapanınca da geri gelir.
- **Kartlar:** masaüstünde saat, hava, sistem ve odak. Sürükleyerek yerleştir.
- **Telefon:** QR kodu telefonla okut, dosya ve metin gönder ya da al. İkisi de aynı ağda olmalı; Windows ilk seferde ağ izni sorabilir.

## Diller

Türkçe, İngilizce, Almanca, Fransızca, İspanyolca ve Rusça. Toolbox bilgisayarın diliyle açılır; o dil listede yoksa İngilizce olur. Kurulumda başka bir dil seçebilir, sonradan çubuğa sağ tıklayıp **Dil** ile değiştirebilirsin.

Hatırlatıcı cümleleri ("yarın 09:30 toplantı", "tomorrow 9:30 am meeting") ve hesap makinesinin virgül/nokta düzeni de seçilen dile uyar.

Yeni dil eklemek için `diller` klasöründeki bir dosyayı kopyalayıp çevirmek yeterli.

## Argus

Uygulamalar bölümündeki **Argus** düğmesi, ücretsiz ve açık kaynak görev yöneticisi [Argus](https://github.com/Ray-lea/Argus)'u açar. Windows'un görev yöneticisinde olmayan şunları gösterir:

- İşlemci sıcaklığı ve disk sağlığı
- Hangi programın hangi portu ya da dosyayı kullandığı
- Son 30 günün kaynak kullanımı ve geçmişteki bir anda bilgisayarı neyin yorduğu

Argus ayrı bir programdır ve Toolbox'ın içinde gelmez. Kurulu değilse Toolbox önce sorar, onaylarsan winget ile resmi paketini kurdurur.

## Bilmen gerekenler

- Word → PDF ve Excel → PDF için Microsoft Office kurulu olmalı.
- Yazı okuma, Windows'un kendi metin tanımasını kullanır; ilgili dil Windows'ta yüklü olmalı.
- Hatırlatıcılar Toolbox açıkken çalışır; kapalıyken kaçanlar açılışta gösterilir.
- Notlar, hatırlatıcılar ve ayarlar bilgisayarında, `%APPDATA%\Toolbox` klasöründe durur. "Çevir" ve "Google'da ara" metni tarayıcıda Google'a gönderir. Ada'da şehir seçersen hava bilgisi open-meteo.com'dan alınır.

## Sürüm notları

Her sürümde nelerin değiştiği: [SURUM-NOTLARI.md](SURUM-NOTLARI.md)

## Lisans

Toolbox, [GNU AGPL-3.0](LICENSE) ile lisanslanmıştır. Telif hakkı © 2026 mchtaktss. Kullanabilir, değiştirebilir ve aynı lisansla, kaynak kodunu da vererek dağıtabilirsin. Garanti verilmez.

Kullanılan kütüphaneler ve lisansları: [UCUNCU-TARAF-LISANSLARI.md](UCUNCU-TARAF-LISANSLARI.md)
