"""İşlem listesi ve her işlemin yaptığı iş. Çizim burada değil, toolbox.py'de."""

from __future__ import annotations

import os
import webbrowser
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable
from urllib.parse import quote

from PySide6.QtCore import QTimer, QThread, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QFileDialog

import araclar
import bellek
import disk
import islem
import notlar
import pencereler as pen


@dataclass
class Eylem:
    id: str
    ad: str
    simge: str
    aciklama: str
    is_: Callable
    anahtar: str = ""
    tehlike: bool = False
    kal: bool = False  # Basınca çubuk açık kalsın (ses, parça geçme gibi).
    acik: Callable | None = None  # Aç/kapa işlemlerinde şu anki durum.


@dataclass
class Bolum:
    ad: str
    simge: str
    renk: str
    eylemler: list[Eylem] = field(default_factory=list)


def fold(text: str) -> str:
    text = text.replace("İ", "i").replace("I", "ı").lower()
    return text.translate(str.maketrans("çğıöşüâîû", "cgiosuaiu"))


class Worker(QThread):
    done = Signal(object, str)

    def __init__(self, fn):
        super().__init__()
        self._fn = fn

    def run(self):
        try:
            self.done.emit(self._fn(), "")
        except Exception as exc:
            self.done.emit(None, str(exc) or exc.__class__.__name__)


class Islemler:
    """host: çubuk. Kullanılanlar: files, files_changed(), hide_now(), toast, state."""

    def __init__(self, host):
        self.host = host
        self.job = None
        self.awake = False
        self.timer_end = None
        self.timer_name = ""
        self.last_dir = str(Path.home())
        self.pins = []
        self.reminders = notlar.Reminders()
        self.note_panel = None
        self.reminder_panel = None
        self.picker = None
        self.apps = None
        self.bolumler = self._catalog()
        self.hepsi = {}
        for bolum in self.bolumler:
            for eylem in bolum.eylemler:
                self.hepsi.setdefault(eylem.id, (eylem, bolum))

    # --- Liste ------------------------------------------------------------

    def _catalog(self) -> list[Bolum]:
        E = Eylem

        def ac(ident, ad, simge, hedef, aciklama, anahtar=""):
            return E(ident, ad, simge, aciklama, lambda: islem.launch(hedef), anahtar)

        def tus(ident, ad, simge, kod, aciklama, anahtar=""):
            return E(ident, ad, simge, aciklama, lambda: islem.chord([kod]), anahtar, kal=True)

        ses = [
            tus("ses_kis", "Ses kıs", "\ue993", 0xAE, "Sesi azaltır.", "volume"),
            tus("ses_ac", "Ses aç", "\ue995", 0xAF, "Sesi yükseltir.", "volume"),
            tus("sessiz", "Sessiz", "\ue74f", 0xAD, "Sesi kapatır veya açar.", "mute volume"),
        ]
        return [
            Bolum("Görsel", "\ue8b9", "#FF7A45", [
                E("jpg", "JPG yap", "JPG", "Görseli JPG yapar.", lambda: self._img("JPEG"), "jpeg donustur cevir resim"),
                E("png", "PNG yap", "PNG", "Görseli PNG yapar.", lambda: self._img("PNG"), "donustur cevir resim"),
                E("webp", "WEBP yap", "WEBP", "Görseli WEBP yapar.", lambda: self._img("WEBP"), "donustur cevir resim"),
                E("bmp", "BMP yap", "BMP", "Görseli BMP yapar.", lambda: self._img("BMP"), "donustur cevir resim"),
                E("img_pdf", "PDF yap", "\uea90", "Görselleri tek PDF'te toplar.", lambda: self._do("image", islem.images_to_pdf), "resim pdf birlestir"),
                E("img_oku", "Yazıyı oku", "\ue8d2", "Görseldeki yazıyı metne çevirir.", lambda: self._do("image", araclar.images_text), "ocr metin tanima"),
                E("sikistir", "Küçült", "\ue73f", "Dosya boyutunu düşürür.", self.compress, "sikistir kalite jpg"),
                E("boyut", "Boyutlandır", "\ue799", "Genişliğini piksel olarak ayarlar.", self.resize, "resize genislik"),
                E("sola", "Sola çevir", "\ue7a7", "Görseli sola döndürür.", lambda: self._do("image", lambda f: islem.rotate_images(f, 90)), "dondur"),
                E("saga", "Sağa çevir", "\ue7a6", "Görseli sağa döndürür.", lambda: self._do("image", lambda f: islem.rotate_images(f, -90)), "dondur"),
            ]),
            Bolum("PDF ve Ofis", "\uea90", "#FF4D5E", [
                E("pdf_png", "PNG'ye", "PNG", "Her PDF sayfasını PNG yapar.", lambda: self._do("pdf", lambda f: islem.pdf_to_images(f, "PNG")), "pdf resim"),
                E("pdf_jpg", "JPG'ye", "JPG", "Her PDF sayfasını JPG yapar.", lambda: self._do("pdf", lambda f: islem.pdf_to_images(f, "JPEG")), "pdf resim"),
                E("pdf_word", "Word'e", "W", "PDF metnini Word belgesine alır.", lambda: self._do("pdf", islem.pdf_to_docx), "pdf docx"),
                E("pdf_excel", "Excel'e", "X", "PDF tablolarını Excel'e alır.", lambda: self._do("pdf", islem.pdf_to_xlsx), "pdf xlsx tablo"),
                E("pdf_metin", "Metne", "TXT", "PDF'in yazısını düz metin yapar.", lambda: self._do("pdf", islem.pdf_to_txt), "pdf txt"),
                E("pdf_birles", "Birleştir", "\uea3c", "PDF'leri sırayla tek dosya yapar.", self.pdf_merge, "pdf merge"),
                E("pdf_bol", "Böl", "\ue8c6", "Sayfaları ayırır veya seçtiklerini alır.", self.pdf_split, "pdf split sayfa"),
                E("pdf_kucult", "Küçült", "\ue73f", "PDF'in dosya boyutunu düşürür.", lambda: self._do("pdf", araclar.pdf_shrink), "pdf sikistir"),
                E("pdf_dondur", "Döndür", "\ue7ad", "Tüm sayfaları sağa çevirir.", lambda: self._do("pdf", araclar.pdf_rotate), "pdf cevir"),
                E("pdf_kilit", "Parola koy", "\ue72e", "PDF'i parolayla kilitler.", self.pdf_lock, "pdf sifre"),
                E("pdf_ac", "Parola kaldır", "\ue785", "Parolasını bildiğin PDF'in kilidini kaldırır.", self.pdf_unlock, "pdf sifre"),
                E("word_pdf", "Word → PDF", "\ue8a5", "Word belgesini PDF yapar.", lambda: self._do("word", islem.word_to_pdf), "docx"),
                E("excel_pdf", "Excel → PDF", "\ue9f9", "Excel dosyasını PDF yapar.", lambda: self._do("excel", islem.excel_to_pdf), "xlsx"),
                E("csv_excel", "CSV → Excel", "CSV", "CSV dosyasını Excel yapar.", lambda: self._do("csv", islem.csv_to_xlsx), "xlsx"),
                E("excel_csv", "Excel → CSV", "XLS", "Excel sayfasını CSV yapar.", lambda: self._do("xlsx", islem.xlsx_to_csv), "xlsx"),
            ]),
            Bolum("Dosya", "\ue8b7", "#FFB020", [
                E("dosya_sec", "Dosya seç", "\ue8e5", "Üzerinde çalışılacak dosyaları seçer.", self.pick_files, "ekle ac"),
                E("temizle", "Listeyi boşalt", "\ue894", "Seçili listeyi boşaltır, dosyaya dokunmaz.", self.clear_files, "temizle"),
                E("goster", "Klasörde göster", "\ue838", "Dosyanın klasörünü açar.", self.reveal, "konum"),
                E("yol", "Yolu kopyala", "\ue71b", "Dosya yolunu panoya alır.", lambda: self._copy("\n".join(self.take("any")), "Yol kopyalandı."), "path"),
                E("isim", "Adı kopyala", "\ue8c8", "Dosya adını panoya alır.", lambda: self._copy("\n".join(Path(f).name for f in self.take("any")), "Ad kopyalandı."), "isim"),
                E("adlandir", "Adlandır", "\ue8ac", "Bir dosyayı ya da hepsini sırayla adlandırır.", self.rename, "yeniden toplu isim rename"),
                E("zip", "ZIP yap", "\uf012", "Dosya veya klasörü ZIP yapar.", self.zip_make, "sikistir arsiv"),
                E("unzip", "ZIP aç", "\ue8b7", "ZIP'i yanına açar.", lambda: self._do("zip", islem.unzip), "cikar extract"),
                E("ozet", "Bilgi", "\ue946", "Boyutunu ve türünü gösterir.", lambda: self._text("Dosya bilgisi", islem.summary_text(self.take("any"))), "ozet boyut"),
                E("saglama", "Sağlama", "\ue928", "MD5 ve SHA256 kodunu üretir.", lambda: self._do("any", islem.file_hashes), "hash md5 sha256"),
                E("cope", "Çöpe gönder", "\ue74d", "Geri dönüşüm kutusuna taşır.", self.trash, "sil", tehlike=True),
            ]),
            Bolum("Pano", "\ue77f", "#A66BFF", [
                E("pano_gor", "Göster", "\ue7b3", "Panodaki metni açar.", lambda: self._clip(lambda t: pen.show_text("Pano", t)), "clipboard"),
                E("pano_gecmis", "Geçmiş", "\ue81c", "Windows pano geçmişini açar.", lambda: self._later(lambda: araclar.win_key(0x56)), "win v"),
                E("duz", "Düz metin", "\ue8e9", "Biçimi atar, yalnız yazıyı bırakır.", lambda: self._change(lambda t: t), "bicim temizle"),
                E("buyuk", "BÜYÜK", "AA", "Metni büyük harf yapar.", lambda: self._change(lambda t: islem.transform(t, "upper")), "harf upper"),
                E("kucuk", "küçük", "aa", "Metni küçük harf yapar.", lambda: self._change(lambda t: islem.transform(t, "lower")), "harf lower"),
                E("baslik", "Başlık", "Aa", "Kelimelerin baş harfini büyütür.", lambda: self._change(lambda t: islem.transform(t, "title")), "harf title"),
                E("bosluk", "Boşluk sil", "\ue75c", "Fazla boşlukları temizler.", lambda: self._change(lambda t: islem.transform(t, "space")), "duzelt"),
                E("json", "JSON düzelt", "{ }", "Panodaki JSON'u okunur yapar.", lambda: self._change(araclar.pretty_json), "guzellestir"),
                E("say", "Say", "\ue8ef", "Karakter, kelime ve satır sayar.", lambda: self._clip(lambda t: pen.show_text("Sayım", islem.count_text(t))), "karakter kelime"),
                E("qr", "QR yap", "\ued14", "Metinden QR kod üretir.", lambda: self._clip(self.qr), "karekod"),
                E("cevir", "Çevir", "\uf2b7", "Metni Google Çeviri'de açar.", lambda: self._clip(lambda t: webbrowser.open("https://translate.google.com/?sl=auto&tl=tr&op=translate&text=" + quote(t[:1500]))), "translate ingilizce"),
                E("google", "Google'da ara", "\ue774", "Metni tarayıcıda arar.", lambda: self._clip(lambda t: webbrowser.open("https://www.google.com/search?q=" + quote(t[:500]))), "internet"),
                E("pano_txt", "Metin kaydet", "\ue74e", "Panodaki metni TXT yapar.", lambda: self._clip(lambda t: self.work(lambda: islem.save_text(t, self._doc("pano", ".txt")))), "txt"),
                E("pano_word", "Word kaydet", "\ue8a5", "Panodaki metni Word belgesi yapar.", lambda: self._clip(lambda t: self.work(lambda: islem.text_to_docx(t, self._doc("pano", ".docx")))), "docx"),
                E("pano_gorsel", "Görsel kaydet", "\ue8b9", "Panodaki görseli PNG yapar.", self.clip_image, "resim"),
                E("pano_sil", "Boşalt", "\ue74d", "Panoyu temizler.", self.clip_clear, "temizle"),
            ]),
            Bolum("Ekran", "\ue722", "#22C7E8", [
                E("alan", "Alan yakala", "\ue7a8", "Seçtiğin alanı panoya alır ve kaydeder.", lambda: self._region("Yakalamak için alan çiz", self._save_shot), "ekran goruntusu kirp screenshot"),
                E("ekran_kaydet", "Tüm ekran", "\ue7f4", "Ekranın tamamını kaydeder.", lambda: self._later(lambda: self._save_shot(self._screen(), False)), "ekran goruntusu screenshot"),
                E("ekran_pano", "Panoya al", "\ue8c8", "Tüm ekranı panoya alır.", lambda: self._later(self._shot_clip), "ekran goruntusu kopyala"),
                E("ekran_oku", "Yazı yakala", "\ue8d2", "Ekrandaki yazıyı kopyalanabilir yapar.", lambda: self._region("Yazının üzerini çiz", self._read_shot), "ocr metin tanima"),
                E("igne", "Ekrana iğnele", "\ue718", "Seçtiğin alan ekranda üstte durur.", lambda: self._region("İğnelenecek alanı çiz", self._pin_shot), "sabitle pin"),
                E("renk", "Renk seç", "\uef3c", "Ekrandan renk kodu alır.", self.color, "pipet hex rgb"),
                ac("alinti", "Ekran alıntısı", "\uf406", "ms-screenclip:", "Windows'un alıntı aracını açar.", "snipping"),
                ac("buyutec", "Büyüteç", "\ue71e", "magnify.exe", "Windows büyütecini açar."),
                ac("klavye", "Ekran klavyesi", "\ue765", "osk.exe", "Ekran klavyesini açar."),
                E("yansit", "Yansıt", "\uebc6", "İkinci ekran seçeneklerini açar.", lambda: self._later(lambda: araclar.win_key(0x50)), "projeksiyon ekran win p"),
            ]),
            Bolum("Müzik", "\ue8d6", "#FF4FA3", [
                tus("cal", "Çal / Durdur", "\ue768", 0xB3, "Müziği başlatır veya duraklatır.", "play pause muzik sarki"),
                tus("sonraki", "Sonraki", "\ue893", 0xB0, "Sonraki parçaya geçer.", "next muzik sarki"),
                ses[1],
                ses[2],
                ses[0],
                E("spotify", "Spotify", "\ue8d6", "Spotify'ı, yoksa web sayfasını açar.", self.spotify, "muzik"),
                E("ytmusic", "YT Music", "\ue714", "YouTube Music'i açar.", lambda: webbrowser.open("https://music.youtube.com"), "youtube muzik"),
                ac("ses_ayar", "Ses çıkışı", "\ue7f5", "ms-settings:sound", "Hoparlör ve kulaklık seçimini açar.", "hoparlor kulaklik"),
                tus("dur", "Tamamen dur", "\ue71a", 0xB2, "Çalmayı bitirir.", "stop muzik"),
                tus("onceki", "Önceki", "\ue892", 0xB1, "Önceki parçaya döner.", "previous muzik sarki"),
            ]),
            Bolum("Pencere", "\ue7c4", "#4C8DFF", [
                E("ustte", "Üstte tut", "\ue718", "Öndeki pencereyi hep üstte tutar veya bırakır.", lambda: self._say("Pencere hep üstte." if araclar.toggle_topmost() else "Pencere serbest."), "sabitle always on top"),
                E("saydam", "Saydam yap", "\ue7b3", "Öndeki pencereyi yarı saydam yapar veya geri alır.", lambda: self._say("Pencere saydam." if araclar.toggle_ghost() else "Pencere normal."), "seffaf"),
                E("sol_yasla", "Sola yasla", "\ue90c", "Pencereyi sol yarıya yerleştirir.", lambda: araclar.win_key(0x25), "yarim snap"),
                E("sag_yasla", "Sağa yasla", "\ue90d", "Pencereyi sağ yarıya yerleştirir.", lambda: araclar.win_key(0x27), "yarim snap"),
                E("tam", "Büyüt", "\ue740", "Pencereyi büyütür veya eski haline getirir.", araclar.toggle_maximize, "tam ekran maximize"),
                E("indir", "Küçült", "\ue921", "Pencereyi görev çubuğuna indirir.", araclar.minimize, "minimize"),
                E("gorev", "Tüm pencereler", "\ue7c4", "Açık pencereleri yan yana gösterir.", lambda: self._later(lambda: araclar.win_key(0x09)), "gorev gorunumu task view"),
                E("masaustu_goster", "Masaüstü", "\ue7f4", "Pencereleri gizler veya geri getirir.", lambda: araclar.win_key(0x44), "goster gizle"),
            ]),
            Bolum("Notlar", "\ue70b", "#FFB020", [
                E("not_yaz", "Yeni not", "\ue70f", "Cam not panelinde boş not açar.", lambda: self.notes(new=True), "not yaz ekle"),
                E("not_ac", "Notlarım", "\ue70b", "Notlarını cam panelde gösterir.", self.notes, "not ac liste"),
                E("hatirlat", "Hatırlatıcı", "\uea8f", "Zamanı gelince ekranda haber verir.", self.reminder_open, "hatirlatici alarm animsatici"),
                E("pano_not", "Panodan not", "\ue77f", "Panodaki yazıyı not yapar.", lambda: self._clip(self.notes), "kopyala"),
                E("sayac", "Zamanlayıcı", "\ue916", "Süre bitince haber verir. Çalışırken basarsan durur.", self.timer, "alarm sure", acik=lambda: self.timer_end is not None),
                E("odak", "25 dk odak", "\uf272", "25 dakikalık çalışma süresi başlatır.", lambda: self._start_timer(25, "Odak"), "pomodoro"),
            ]),
            Bolum("Araçlar", "\ue90f", "#2FD08A", [
                E("uyanik", "Uyanık tut", "\uec32", "Bilgisayarın uyumasını engeller.", self.toggle_awake, "uyku engelle kahve caffeine", kal=True, acik=lambda: self.awake),
                E("sifre", "Şifre üret", "\ue8d7", "Güçlü şifre üretip panoya koyar.", lambda: self._copy(araclar.password(), "18 karakterlik şifre panoda."), "parola"),
                E("saat", "Tarih kopyala", "\ue823", "Tarih ve saati panoya alır.", lambda: self._copy(datetime.now().strftime("%d.%m.%Y %H:%M"), "Tarih ve saat panoda."), "saat"),
                E("ram", "RAM boşalt", "\ue9d9", "Belleği boşaltır, çok RAM kullanan programları gösterir.", self.memory, "bellek hizlandir temizle ram memory"),
                E("ip", "Ağ bilgileri", "\ue968", "IP, maske, MAC, ağ geçidi, DNS ve statik/dinamik bilgisini gösterir.", lambda: self.work(islem.network_info), "ip ve ad mac adresi alt ag maskesi statik dinamik dhcp dns"),
                E("disk", "Disk durumu", "\ueda2", "Sürücü ayrıntılarını ve en büyük dosyaları gösterir.", self.disks, "bos yer doluluk buyuk dosya boyut"),
                ac("hesap", "Hesap mak.", "\ue8ef", "calc.exe", "Hesap makinesini açar.", "hesap makinesi"),
            ]),
            Bolum("Klasörler", "\ue8f1", "#FFD23F", [
                ac("k_masa", "Masaüstü", "\ue7f4", "shell:Desktop", "Masaüstü klasörünü açar.", "klasor"),
                ac("k_indir", "İndirilenler", "\ue896", "shell:Downloads", "İndirilenler klasörünü açar.", "klasor download"),
                ac("k_belge", "Belgeler", "\ue8a5", "shell:Personal", "Belgeler klasörünü açar.", "klasor"),
                ac("k_resim", "Resimler", "\ue8b9", "shell:My Pictures", "Resimler klasörünü açar.", "klasor"),
                ac("k_muzik", "Müzik", "\ue8d6", "shell:My Music", "Müzik klasörünü açar.", "klasor"),
                ac("k_video", "Videolar", "\ue714", "shell:My Video", "Videolar klasörünü açar.", "klasor"),
                ac("k_son", "Son açılan", "\ue81c", "shell:Recent", "Son kullanılan dosyaları açar.", "klasor"),
                ac("k_pc", "Bu bilgisayar", "\ue977", "shell:MyComputerFolder", "Sürücüleri açar.", "klasor"),
                ac("k_profil", "Kullanıcı", "\ue77b", "shell:Profile", "Kullanıcı klasörünü açar.", "klasor profil"),
                ac("k_cop", "Geri dönüşüm", "\ue74d", "shell:RecycleBinFolder", "Geri dönüşüm kutusunu açar.", "cop"),
                ac("k_baslangic", "Başlangıç", "\ue7b5", "shell:Startup", "Açılışta başlayanlar klasörünü açar.", "klasor startup"),
            ]),
            Bolum("Uygulamalar", "\ue71d", "#7C7BFF", [
                ac("u_gezgin", "Gezgin", "\uec50", "explorer.exe", "Dosya gezginini açar.", "explorer"),
                ac("u_paint", "Paint", "\ue790", "mspaint.exe", "Paint'i açar.", "boya"),
                ac("u_gorev", "Görev Yön.", "\ue9d9", "taskmgr.exe", "Görev Yöneticisi'ni açar.", "gorev yoneticisi task manager"),
                E("u_argus", "Argus", "\ue9d9", "Gelişmiş görev yöneticisini açar, kurulu değilse kurar.", self.argus, "gorev yoneticisi surec performans sicaklik port task manager"),
                ac("u_ayar", "Ayarlar", "\ue713", "ms-settings:", "Windows ayarlarını açar."),
                ac("u_program", "Programlar", "\ue74c", "ms-settings:appsfeatures", "Yüklü uygulamaları açar.", "kaldir"),
                ac("u_ps", "PowerShell", "\ue756", "powershell.exe", "PowerShell'i açar.", "terminal"),
                ac("u_cmd", "Komut istemi", "C:\\", "cmd.exe", "Komut istemini açar.", "terminal"),
                ac("u_rdp", "Uzak masaüstü", "\ue8af", "mstsc.exe", "Uzak masaüstü bağlantısını açar.", "rdp"),
                E("u_calistir", "Çalıştır", "\ue768", "Çalıştır penceresini açar.", islem.file_run, "win r"),
                ac("u_denetim", "Denetim M.", "\ue770", "control.exe", "Denetim Masası'nı açar.", "denetim masasi control"),
                ac("u_aygit", "Aygıt Yön.", "\ue772", "devmgmt.msc", "Aygıt Yöneticisi'ni açar.", "aygit yoneticisi driver"),
                ac("u_bilgi", "Sistem bilgisi", "\ue946", "msinfo32.exe", "Sistem bilgilerini açar."),
                ac("u_disk", "Disk temizle", "\uea99", "cleanmgr.exe", "Disk Temizleme'yi açar."),
                ac("u_kaynak", "Kaynak izle", "\ue9f5", "resmon.exe", "Kaynak İzleyicisi'ni açar.", "resmon"),
                ac("u_karakter", "Karakterler", "\ue8c1", "charmap.exe", "Özel karakter tablosunu açar.", "eslem"),
            ]),
            Bolum("Sistem", "\ue7e8", "#FF6B6B", [
                E("kilitle", "Kilitle", "\ue72e", "Oturumu kilitler.", islem.lock_workstation, "lock"),
                E("tema", "Koyu / Açık", "\ue793", "Windows görünümünü değiştirir.", lambda: self._say(araclar.toggle_dark()), "tema karanlik dark"),
                E("parlak_art", "Parlaklık +", "\ue706", "Ekranı aydınlatır.", lambda: self.work(lambda: araclar.brightness(15), quiet=True), "isik", kal=True),
                E("parlak_az", "Parlaklık −", "\uec8a", "Ekranı karartır.", lambda: self.work(lambda: araclar.brightness(-15), quiet=True), "isik", kal=True),
                E("ekran_kapat", "Ekranı kapat", "\ue7f4", "Ekran kapanır, bilgisayar çalışır.", lambda: QTimer.singleShot(900, islem.monitor_off), "monitor"),
                ac("wifi", "Wi-Fi", "\ue701", "ms-settings:network-wifi", "Wi-Fi ayarlarını açar.", "internet ag"),
                ac("bluetooth", "Bluetooth", "\ue702", "ms-settings:bluetooth", "Bluetooth ayarlarını açar."),
                E("uyku", "Uyku", "\ue708", "Bilgisayarı uyutur.", lambda: self._sure("Uyku moduna geçilsin mi?", "", "Uyut", islem.sleep_pc), "sleep"),
                E("yeniden", "Yeniden başlat", "\ue777", "Bilgisayarı yeniden başlatır.", lambda: self._sure("Yeniden başlatılsın mı?", "Kaydetmediğin işler kaybolabilir.", "Yeniden başlat", lambda: islem.shutdown("restart")), "restart", tehlike=True),
                E("kapat", "Kapat", "\ue7e8", "Bilgisayarı kapatır.", lambda: self._sure("Bilgisayar kapatılsın mı?", "Kaydetmediğin işler kaybolabilir.", "Kapat", lambda: islem.shutdown("poweroff")), "shutdown", tehlike=True),
                E("oturum", "Oturumu kapat", "\uf3b1", "Kullanıcı oturumunu kapatır.", lambda: self._sure("Oturum kapatılsın mı?", "Kaydetmediğin işler kaybolabilir.", "Oturumu kapat", lambda: islem.shutdown("logoff")), "cikis logoff", tehlike=True),
                E("cop_bosalt", "Çöpü boşalt", "\ue74d", "Geri dönüşüm kutusunu boşaltır.", lambda: self._sure("Çöp boşaltılsın mı?", "İçindeki dosyalar kalıcı olarak silinir.", "Boşalt", self._empty), "geri donusum recycle", tehlike=True),
            ]),
        ]

    # --- Çalıştırma ve ortak yardımcılar -----------------------------------

    def run(self, eylem: Eylem) -> None:
        try:
            eylem.is_()
        except Exception as exc:
            self.fail(str(exc) or exc.__class__.__name__)

    def fail(self, message: str) -> None:
        self.host.log(message)
        self.host.toast.say(message, "\ue783", "#FF5A5F", ms=6000)

    def _say(self, text, **kw):
        self.host.toast.say(text, **kw)

    def _later(self, fn):
        """Çubuk ekrandan çekilsin, sonra çalışsın."""

        def go():
            try:
                fn()
            except Exception as exc:
                self.fail(str(exc))

        self.host.hide_now()
        QTimer.singleShot(420, go)

    def _sure(self, title, sub, yes, fn):
        if pen.confirm(title, sub, yes):
            fn()

    def _text(self, title, text):
        if text:
            pen.show_text(title, text)

    def _copy(self, text, message):
        if text:
            QApplication.clipboard().setText(text)
            self._say(message)

    def work(self, fn, quiet=False):
        if self.job is not None:
            if not quiet:
                self._say("Önceki işlem sürüyor, bitince tekrar dene.", icon="\ue823", color="#FFB020")
            return
        if not quiet:
            self._say("İşleniyor…", busy=True, color="#4C8DFF")
        self.job = Worker(fn)
        self.job.done.connect(lambda result, error: self._finished(result, error, quiet))
        self.job.start()

    def _finished(self, result, error, quiet):
        # İş parçacığı tam bitmeden nesnesi silinirse Qt uygulamayı kapatır.
        self.job.wait()
        self.job = None
        if error:
            self.fail(error)
            return
        if quiet:
            return
        paths, notes = result["paths"], " ".join(result["warnings"])
        if paths:
            head = paths[0].name if len(paths) == 1 else f"{len(paths)} dosya hazır"
            self._say(
                f"{head}\n{notes}\nGörmek için tıkla." if notes else f"{head}\nGörmek için tıkla.",
                action=lambda: islem.reveal(paths[0]),
                ms=7000,
            )
        elif result["text"]:
            self.host.toast.dismiss()
            pen.show_text(result["title"], result["text"])
        else:
            self._say(notes or "Tamam.")

    # --- Dosyalar ----------------------------------------------------------

    def pick(self, kind, multi=True):
        self.host.hide_now()
        if multi:
            files, _f = QFileDialog.getOpenFileNames(None, "Dosya seç", self.last_dir, islem.FILTERS[kind])
        else:
            one, _f = QFileDialog.getOpenFileName(None, "Dosya seç", self.last_dir, islem.FILTERS[kind])
            files = [one] if one else []
        if files:
            self.last_dir = str(Path(files[0]).parent)
        return files

    def take(self, kind):
        """Listede uygun dosya varsa onları, yoksa seçtirdiklerini verir."""
        files = [f for f in self.host.files if islem.matches(f, kind)]
        return files or self.pick(kind)

    def _do(self, kind, fn):
        files = self.take(kind)
        if files:
            self.work(lambda: fn(files))

    def _img(self, kind):
        self._do("image", lambda files: islem.images_to(files, kind))

    def pick_files(self):
        self.host.add_files(self.pick("any"))

    def clear_files(self):
        self.host.files.clear()
        self.host.files_changed()
        self._say("Liste boşaltıldı.")

    def reveal(self):
        files = self.take("any")
        if files:
            islem.reveal(files[0])

    def compress(self):
        files = self.take("image")
        if files:
            quality = pen.ask_int("Görseli küçült", 75, 40, 95, sub="Kalite: düşük sayı daha küçük dosya demek.")
            if quality:
                self.work(lambda: islem.compress_images(files, quality))

    def resize(self):
        files = self.take("image")
        if files:
            width = pen.ask_int("Yeni genişlik", 1280, 16, 8000, " px")
            if width:
                self.work(lambda: islem.resize_images(files, width))

    def pdf_merge(self):
        files = [f for f in self.host.files if islem.matches(f, "pdf")]
        if len(files) < 2:
            files += [f for f in self.pick("pdf") if f not in files]
        if len(files) < 2:
            raise RuntimeError("Birleştirmek için en az iki PDF seç.")
        self.work(lambda: islem.pdf_merge(files))

    def pdf_split(self):
        files = self.take("pdf")
        if not files:
            return
        spec = pen.ask_text("PDF'i böl", "Boş bırakırsan her sayfa ayrı dosya olur.", placeholder="örnek: 1-3,5")
        if spec is None:
            return
        if spec.strip():
            self.work(lambda: islem.pdf_extract(files, spec))
        else:
            self.work(lambda: islem.pdf_split_all(files))

    def pdf_lock(self):
        files = self.take("pdf")
        if not files:
            return
        first = pen.ask_text("PDF parolası", "Unutursan dosya açılamaz. Asıl dosyan değişmez.", secret=True)
        if not first:
            return
        if pen.ask_text("Parolayı tekrar yaz", secret=True) != first:
            raise RuntimeError("Parolalar aynı değil, işlem yapılmadı.")
        self.work(lambda: araclar.pdf_protect(files, first))

    def pdf_unlock(self):
        files = self.take("pdf")
        if files:
            word = pen.ask_text("PDF'in parolası", secret=True)
            if word is not None:
                self.work(lambda: araclar.pdf_unlock(files, word))

    def rename(self):
        files = self.take("any")
        if not files:
            return
        if len(files) == 1:
            name = pen.ask_text("Yeni ad", text=Path(files[0]).name)
            if not name:
                return
            renamed = [islem.rename_path(files[0], name)]
        else:
            pattern = pen.ask_text(f"{len(files)} dosyayı adlandır", "# yerine sıra numarası gelir.", text="Dosya #")
            if not pattern:
                return
            renamed = araclar.bulk_rename(files, pattern)["paths"]
        if self.host.files:
            swap = dict(zip(files, map(str, renamed)))
            self.host.files[:] = [swap.get(f, f) for f in self.host.files]
            self.host.files_changed()
        self._say("Ad değişti.\nGörmek için tıkla.", action=lambda: islem.reveal(renamed[0]))

    def zip_make(self):
        files = list(self.host.files)
        if not files:
            what = pen.choose("ZIP yap", "Ne sıkıştırılsın?", "Klasör", "Dosyalar")
            if what == "Dosyalar":
                files = self.pick("any")
            elif what == "Klasör":
                folder = QFileDialog.getExistingDirectory(None, "Klasör seç", self.last_dir)
                files = [folder] if folder else []
        if files:
            self.work(lambda: islem.make_zip(files))

    def trash(self):
        files = self.take("any")
        if not files:
            return
        names = "\n".join(Path(f).name for f in files[:5])
        if len(files) > 5:
            names += f"\nve {len(files) - 5} dosya daha"
        if pen.confirm("Çöpe gönderilsin mi?", names, "Çöpe gönder"):
            islem.trash(files)
            self.host.files[:] = [f for f in self.host.files if f not in files]
            self.host.files_changed()
            self._say("Geri dönüşüme taşındı.")

    # --- Pano ---------------------------------------------------------------

    def _doc(self, name, suffix) -> Path:
        folder = islem.documents_dir() / "Toolbox"
        folder.mkdir(parents=True, exist_ok=True)
        return folder / f"{name}-{islem.stamp()}{suffix}"

    def _clip(self, fn):
        text = QApplication.clipboard().text()
        if not text.strip():
            raise RuntimeError("Panoda metin yok. Önce bir yazı kopyala.")
        fn(text)

    def _change(self, fn):
        self._clip(lambda t: self._copy(fn(t), "Pano güncellendi, yapıştırabilirsin."))

    def qr(self, text):
        dest = islem.output_dir() / f"qr-{islem.stamp()}.png"
        self.work(lambda: islem.qr_png(text, dest))

    def clip_image(self):
        image = QApplication.clipboard().image()
        if image.isNull():
            raise RuntimeError("Panoda görsel yok.")
        dest = islem.output_dir() / f"pano-{islem.stamp()}.png"
        image.save(str(dest), "PNG")
        self._say(f"{dest.name}\nGörmek için tıkla.", action=lambda: islem.reveal(dest))

    def clip_clear(self):
        QApplication.clipboard().clear()
        self._say("Pano boşaltıldı.")

    # --- Ekran ---------------------------------------------------------------

    def _screen(self):
        return QGuiApplication.primaryScreen().grabWindow(0)

    def _save_shot(self, pixmap, clip=True):
        dest = islem.output_dir() / f"ekran-{islem.stamp()}.png"
        if not pixmap.save(str(dest), "PNG"):
            raise RuntimeError("Ekran görüntüsü kaydedilemedi.")
        if clip:
            QApplication.clipboard().setPixmap(pixmap)
        self._say(
            ("Panoda ve kaydedildi." if clip else "Ekran kaydedildi.") + "\nGörmek için tıkla.",
            action=lambda: islem.reveal(dest),
        )

    def _shot_clip(self):
        QApplication.clipboard().setPixmap(self._screen())
        self._say("Ekran görüntüsü panoda.")

    def _region(self, hint, fn):
        def start():
            self.picker = pen.RegionPicker("alan", hint)
            self.picker.region.connect(lambda pixmap: self._guard(fn, pixmap))
            self.picker.show()

        self._later(start)

    def _guard(self, fn, *args):
        try:
            fn(*args)
        except Exception as exc:
            self.fail(str(exc))

    def _read_shot(self, pixmap):
        source = islem.app_data() / f"alan-{islem.stamp()}.png"
        pixmap.save(str(source), "PNG")

        def read():
            try:
                return araclar.images_text([source])
            finally:
                source.unlink(missing_ok=True)

        self.work(read)

    def _pin_shot(self, pixmap):
        pin = pen.PinnedImage(pixmap)
        self.pins.append(pin)
        pin.destroyed.connect(lambda: self.pins.remove(pin) if pin in self.pins else None)
        pin.show()

    def color(self):
        def start():
            self.picker = pen.RegionPicker("renk", "Rengi almak için tıkla")
            self.picker.color.connect(got)
            self.picker.show()

        def got(c):
            code = c.name().upper()
            QApplication.clipboard().setText(code)
            self._say(f"{code} kopyalandı\nRGB {c.red()}, {c.green()}, {c.blue()}", icon="\uef3c", color=code)

        self._later(start)

    # --- Müzik, araçlar, sistem ------------------------------------------------

    def spotify(self):
        try:
            os.startfile("spotify:")
        except OSError:
            webbrowser.open("https://open.spotify.com")

    def timer(self):
        if self.timer_end is not None:
            self.timer_end = None
            self._say("Zamanlayıcı durduruldu.")
            return
        minutes = pen.ask_int("Zamanlayıcı", 10, 1, 600, " dakika")
        if minutes:
            self._start_timer(minutes, "Süre")

    def _start_timer(self, minutes, name):
        self.timer_end = datetime.now().timestamp() + minutes * 60
        self.timer_name = name
        self._say(f"{minutes} dakika başladı.", icon="\ue916", color="#2FD08A")

    def check_timer(self) -> str:
        """Her saniye çağrılır; kalan süreyi yazı olarak verir."""
        if self.timer_end is None:
            return ""
        left = self.timer_end - datetime.now().timestamp()
        if left <= 0:
            self.timer_end = None
            QApplication.beep()
            self._say(f"{self.timer_name} doldu!", icon="\ue916", color="#FFB020", ms=20000)
            return ""
        return f"{int(left // 60)}:{int(left % 60):02d}"

    def toggle_awake(self):
        self.awake = not self.awake
        araclar.keep_awake(self.awake)
        self._say("Bilgisayar uyumayacak." if self.awake else "Uyku ayarı normale döndü.", icon="\uec32")

    def notes(self, text="", new=False):
        """Not paneli tektir; açıksa öne gelir. text verilirse yeni not olur."""
        if self.note_panel is None or not self.note_panel.isVisible():
            self.note_panel = notlar.NotePanel()
        self.note_panel.show()
        self.note_panel.activateWindow()
        if text or new:
            self.note_panel.new(text)

    def reminder_open(self):
        if self.reminder_panel is None or not self.reminder_panel.isVisible():
            if self.reminder_panel is not None:
                self.reminder_panel.deleteLater()
            self.reminder_panel = notlar.ReminderPanel(self.reminders)
        self.reminder_panel.show()
        self.reminder_panel.activateWindow()

    def argus(self):
        path = araclar.argus_path()
        if path:
            islem.launch(path)
            return
        sub = "Ücretsiz ve açık kaynak görev yöneticisi. Winget ile indirilip kurulur, Windows yönetici izni ister."
        if pen.confirm("Argus kurulu değil, kurulsun mu?", sub, "Kur") and not araclar.argus_install():
            webbrowser.open("https://github.com/Ray-lea/Argus/releases/latest")

    def memory(self):
        bellek.BellekPenceresi().exec()

    def disks(self):
        disk.DiskPenceresi().exec()

    def _empty(self):
        islem.empty_recycle()
        self._say("Çöp boşaltıldı.")

    # --- Arama -------------------------------------------------------------------

    def bul(self, ident: str):
        """Kimlikten (işlem, bölüm); aramadan açılan uygulamalar 'app:yol' diye tutulur."""
        if ident in self.hepsi:
            return self.hepsi[ident]
        path = ident[4:]
        if not ident.startswith("app:") or not os.path.exists(path):
            return None
        name = Path(path).stem
        short = name if len(name) <= 22 else name[:21] + "…"
        apps = next(b for b in self.bolumler if b.ad == "Uygulamalar")
        return Eylem(ident, short, "\ue71d", f"{name} uygulamasını açar.", lambda: islem.launch(path)), apps

    def search(self, text: str) -> list[dict]:
        text = text.strip()
        out = []
        answer = araclar.calculate(text)
        if answer is not None:
            out.append(dict(simge="\ue8ef", ad=answer, alt="Enter: sonucu kopyala", renk="#2FD08A",
                            git=lambda: self._copy(answer, f"{answer} kopyalandı.")))
        words = fold(text).split()
        if words:
            scored = []
            for eylem, bolum in self.hepsi.values():
                name = fold(eylem.ad)
                blob = " ".join((name, fold(bolum.ad), fold(eylem.anahtar), fold(eylem.aciklama)))
                if all(word in blob for word in words):
                    rank = 0 if name.startswith(words[0]) else 1 if words[0] in name else 2
                    scored.append((rank, len(scored), eylem, bolum))
            for _r, _n, eylem, bolum in sorted(scored, key=lambda s: s[:2])[:14]:
                out.append(self._entry(eylem, bolum))
            if self.apps is None:
                self.apps = araclar.installed_apps()
            hits = [a for a in self.apps if all(word in fold(a[0]) for word in words)]
            hits.sort(key=lambda a: (not fold(a[0]).startswith(words[0]), a[0]))
            for name, path in hits[:8]:
                entry = dict(simge="\ue71d", ad=name, alt="Uygulama", renk="#7C7BFF", git=lambda p=path: self.host.launch(self.bul("app:" + p)[0]))
                # Adı aranan kelimeyle başlayan uygulama işlemlerin önüne geçer.
                out.insert(1 if answer else 0, entry) if fold(name).startswith(fold(text)) else out.append(entry)
            out.append(dict(simge="\ue774", ad=f"“{text}” için Google'da ara", alt="Tarayıcıda açılır", renk="#4C8DFF",
                            git=lambda: webbrowser.open("https://www.google.com/search?q=" + quote(text))))
        else:
            out += [self._entry(*self.bul(i)) for i in self.host.favorites()]
        return out

    def _entry(self, eylem, bolum):
        return dict(simge=eylem.simge, ad=eylem.ad, alt=f"{bolum.ad}  ·  {eylem.aciklama}", renk=bolum.renk,
                    git=lambda: self.host.launch(eylem))
