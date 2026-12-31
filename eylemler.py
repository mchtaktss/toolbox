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
import dil
import disk
import islem
import kayit
import notlar
import pencereler as pen
from dil import tr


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
    return dil.sade(text.replace("\u00ad", ""))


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
        self.timer_len = 0
        self.kayit = None
        self.kumanda = None
        self.last_dir = str(Path.home())
        self.pins = []
        self.araclar_ = {}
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
            tus("ses_kis", tr("Ses kıs"), "\ue993", 0xAE, tr("Sesi azaltır."), "volume"),
            tus("ses_ac", tr("Ses aç"), "\ue995", 0xAF, tr("Sesi yükseltir."), "volume"),
            tus("sessiz", tr("Sessiz"), "\ue74f", 0xAD, tr("Sesi kapatır veya açar."), "mute volume"),
        ]
        return [
            Bolum(tr("Görsel"), "\ue8b9", "#FF7A45", [
                E("jpg", tr("JPG yap"), "JPG", tr("Görseli JPG yapar."), lambda: self._img("JPEG"), "jpeg donustur cevir resim"),
                E("png", tr("PNG yap"), "PNG", tr("Görseli PNG yapar."), lambda: self._img("PNG"), "donustur cevir resim"),
                E("webp", tr("WEBP yap"), "WEBP", tr("Görseli WEBP yapar."), lambda: self._img("WEBP"), "donustur cevir resim"),
                E("bmp", tr("BMP yap"), "BMP", tr("Görseli BMP yapar."), lambda: self._img("BMP"), "donustur cevir resim"),
                E("img_pdf", tr("PDF yap"), "\uea90", tr("Görselleri tek PDF'te toplar."), lambda: self._do("image", islem.images_to_pdf), "resim pdf birlestir"),
                E("img_oku", tr("Yazıyı oku"), "\ue8d2", tr("Görseldeki yazıyı metne çevirir."), lambda: self._do("image", araclar.images_text), "ocr metin tanima"),
                E("sikistir", tr("Küçült"), "\ue73f", tr("Dosya boyutunu düşürür."), self.compress, "sikistir kalite jpg"),
                E("boyut", tr("Boyutlandır"), "\ue799", tr("Genişliğini piksel olarak ayarlar."), self.resize, "resize genislik"),
                E("sola", tr("Sola çevir"), "\ue7a7", tr("Görseli sola döndürür."), lambda: self._do("image", lambda f: islem.rotate_images(f, 90)), "dondur"),
                E("saga", tr("Sağa çevir"), "\ue7a6", tr("Görseli sağa döndürür."), lambda: self._do("image", lambda f: islem.rotate_images(f, -90)), "dondur"),
            ]),
            Bolum(tr("PDF ve Ofis"), "\uea90", "#FF4D5E", [
                E("pdf_png", tr("PNG'ye"), "PNG", tr("Her PDF sayfasını PNG yapar."), lambda: self._do("pdf", lambda f: islem.pdf_to_images(f, "PNG")), "pdf resim"),
                E("pdf_jpg", tr("JPG'ye"), "JPG", tr("Her PDF sayfasını JPG yapar."), lambda: self._do("pdf", lambda f: islem.pdf_to_images(f, "JPEG")), "pdf resim"),
                E("pdf_word", tr("Word'e"), "W", tr("PDF metnini Word belgesine alır."), lambda: self._do("pdf", islem.pdf_to_docx), "pdf docx"),
                E("pdf_excel", tr("Excel'e"), "X", tr("PDF tablolarını Excel'e alır."), lambda: self._do("pdf", islem.pdf_to_xlsx), "pdf xlsx tablo"),
                E("pdf_metin", tr("Metne"), "TXT", tr("PDF'in yazısını düz metin yapar."), lambda: self._do("pdf", islem.pdf_to_txt), "pdf txt"),
                E("pdf_birles", tr("Birleştir"), "\uea3c", tr("PDF'leri sırayla tek dosya yapar."), self.pdf_merge, "pdf merge"),
                E("pdf_bol", tr("Böl"), "\ue8c6", tr("Sayfaları ayırır veya seçtiklerini alır."), self.pdf_split, "pdf split sayfa"),
                E("pdf_kucult", tr("Küçült"), "\ue73f", tr("PDF'in dosya boyutunu düşürür."), lambda: self._do("pdf", araclar.pdf_shrink), "pdf sikistir"),
                E("pdf_dondur", tr("Döndür"), "\ue7ad", tr("Tüm sayfaları sağa çevirir."), lambda: self._do("pdf", araclar.pdf_rotate), "pdf cevir"),
                E("pdf_kilit", tr("Parola koy"), "\ue72e", tr("PDF'i parolayla kilitler."), self.pdf_lock, "pdf sifre"),
                E("pdf_ac", tr("Parola kaldır"), "\ue785", tr("Parolasını bildiğin PDF'in kilidini kaldırır."), self.pdf_unlock, "pdf sifre"),
                E("word_pdf", "Word → PDF", "\ue8a5", tr("Word belgesini PDF yapar."), lambda: self._do("word", islem.word_to_pdf), "docx"),
                E("excel_pdf", "Excel → PDF", "\ue9f9", tr("Excel dosyasını PDF yapar."), lambda: self._do("excel", islem.excel_to_pdf), "xlsx"),
                E("csv_excel", "CSV → Excel", "CSV", tr("CSV dosyasını Excel yapar."), lambda: self._do("csv", islem.csv_to_xlsx), "xlsx"),
                E("excel_csv", "Excel → CSV", "XLS", tr("Excel sayfasını CSV yapar."), lambda: self._do("xlsx", islem.xlsx_to_csv), "xlsx"),
            ]),
            Bolum(tr("Dosya"), "\ue8b7", "#FFB020", [
                E("dosya_sec", tr("Dosya seç"), "\ue8e5", tr("Üzerinde çalışılacak dosyaları seçer."), self.pick_files, "ekle ac"),
                E("temizle", tr("Listeyi boşalt"), "\ue894", tr("Seçili listeyi boşaltır, dosyaya dokunmaz."), self.clear_files, "temizle"),
                E("goster", tr("Klasörde göster"), "\ue838", tr("Dosyanın klasörünü açar."), self.reveal, "konum"),
                E("yol", tr("Yolu kopyala"), "\ue71b", tr("Dosya yolunu panoya alır."), lambda: self._copy("\n".join(self.take("any")), tr("Yol kopyalandı.")), "path"),
                E("isim", tr("Adı kopyala"), "\ue8c8", tr("Dosya adını panoya alır."), lambda: self._copy("\n".join(Path(f).name for f in self.take("any")), tr("Ad kopyalandı.")), "isim"),
                E("adlandir", tr("Adlandır"), "\ue8ac", tr("Bir dosyayı ya da hepsini sırayla adlandırır."), self.rename, "yeniden toplu isim rename"),
                E("zip", tr("ZIP yap"), "\uf012", tr("Dosya veya klasörü ZIP yapar."), self.zip_make, "sikistir arsiv"),
                E("unzip", tr("ZIP aç"), "\ue8b7", tr("ZIP'i yanına açar."), lambda: self._do("zip", islem.unzip), "cikar extract"),
                E("ozet", tr("Bilgi"), "\ue946", tr("Boyutunu ve türünü gösterir."), lambda: self._text(tr("Dosya bilgisi"), islem.summary_text(self.take("any"))), "ozet boyut"),
                E("saglama", tr("Sağlama"), "\ue928", tr("MD5 ve SHA256 kodunu üretir."), lambda: self._do("any", islem.file_hashes), "hash md5 sha256"),
                E("cope", tr("Çöpe gönder"), "\ue74d", tr("Geri dönüşüm kutusuna taşır."), self.trash, "sil", tehlike=True),
            ]),
            Bolum(tr("Pano"), "\ue77f", "#A66BFF", [
                E("pano_gor", tr("Göster"), "\ue7b3", tr("Panodaki metni açar."), lambda: self._clip(lambda t: pen.show_text(tr("Pano"), t)), "clipboard"),
                E("pano_gecmis", tr("Geçmiş"), "\ue81c", tr("Windows pano geçmişini açar."), lambda: self._later(lambda: araclar.win_key(0x56)), "win v"),
                E("duz", tr("Düz metin"), "\ue8e9", tr("Biçimi atar, yalnız yazıyı bırakır."), lambda: self._change(lambda t: t), "bicim temizle"),
                E("buyuk", tr("BÜYÜK"), "AA", tr("Metni büyük harf yapar."), lambda: self._change(lambda t: islem.transform(t, "upper")), "harf upper"),
                E(tr("kucuk"), tr("küçük"), "aa", tr("Metni küçük harf yapar."), lambda: self._change(lambda t: islem.transform(t, "lower")), "harf lower"),
                E("baslik", tr("Başlık"), "Aa", tr("Kelimelerin baş harfini büyütür."), lambda: self._change(lambda t: islem.transform(t, "title")), "harf title"),
                E("bosluk", tr("Boşluk sil"), "\ue75c", tr("Fazla boşlukları temizler."), lambda: self._change(lambda t: islem.transform(t, "space")), "duzelt"),
                E("json", tr("JSON düzelt"), "{ }", tr("Panodaki JSON'u okunur yapar."), lambda: self._change(araclar.pretty_json), "guzellestir"),
                E("say", tr("Say"), "\ue8ef", tr("Karakter, kelime ve satır sayar."), lambda: self._clip(lambda t: pen.show_text(tr("Sayım"), islem.count_text(t))), "karakter kelime"),
                E("qr", tr("QR yap"), "\ued14", tr("Metinden QR kod üretir."), lambda: self._clip(self.qr), "karekod"),
                E("cevir", tr("Çevir"), "\uf2b7", tr("Metni Google Çeviri'de açar."), lambda: self._clip(lambda t: webbrowser.open(f"https://translate.google.com/?sl=auto&tl={dil.KOD}&op=translate&text=" + quote(t[:1500]))), "translate ingilizce"),
                E("google", tr("Google'da ara"), "\ue774", tr("Metni tarayıcıda arar."), lambda: self._clip(lambda t: webbrowser.open("https://www.google.com/search?q=" + quote(t[:500]))), "internet"),
                E("pano_txt", tr("Metin kaydet"), "\ue74e", tr("Panodaki metni TXT yapar."), lambda: self._clip(lambda t: self.work(lambda: islem.save_text(t, self._doc(tr("pano"), ".txt")))), "txt"),
                E("pano_word", tr("Word kaydet"), "\ue8a5", tr("Panodaki metni Word belgesi yapar."), lambda: self._clip(lambda t: self.work(lambda: islem.text_to_docx(t, self._doc(tr("pano"), ".docx")))), "docx"),
                E("pano_gorsel", tr("Görsel kaydet"), "\ue8b9", tr("Panodaki görseli PNG yapar."), self.clip_image, "resim"),
                E("pano_sil", tr("Boşalt"), "\ue74d", tr("Panoyu temizler."), self.clip_clear, "temizle"),
            ]),
            Bolum(tr("Ekran"), "\ue722", "#22C7E8", [
                E("kayit", tr("Ekranı kaydet"), "\ue7c8", tr("Bas başlar, yine bas biter. Kısayol: Ctrl+Alt+R"), self.kayit_tam, "ekran kaydi video cek record", acik=lambda: self.kayit is not None),
                E("kayit_alan", tr("Alan kaydet"), "\ue714", tr("Seçtiğin alanın videosunu çeker."), self.kayit_alan, "ekran kaydi video cek record"),
                E("alan", tr("Alan yakala"), "\ue7a8", tr("Seçtiğin alanı panoya alır ve kaydeder."), lambda: self._region(tr("Yakalamak için alan çiz"), self._save_shot), "ekran goruntusu kirp screenshot"),
                E("ekran_kaydet", tr("Tüm ekran"), "\ue7f4", tr("Ekranın tamamını kaydeder."), lambda: self._later(lambda: self._save_shot(self._screen(), False)), "ekran goruntusu screenshot"),
                E("ekran_pano", tr("Panoya al"), "\ue8c8", tr("Tüm ekranı panoya alır."), lambda: self._later(self._shot_clip), "ekran goruntusu kopyala"),
                E("ekran_oku", tr("Yazı yakala"), "\ue8d2", tr("Ekrandaki yazıyı kopyalanabilir yapar."), lambda: self._region(tr("Yazının üzerini çiz"), self._read_shot), "ocr metin tanima"),
                E("igne", tr("Ekrana iğnele"), "\ue718", tr("Seçtiğin alan ekranda üstte durur."), lambda: self._region(tr("İğnelenecek alanı çiz"), self._pin_shot), "sabitle pin"),
                E("renk", tr("Renk seç"), "\uef3c", tr("Ekrandan renk kodu alır."), self.color, "pipet hex rgb"),
                ac("alinti", tr("Ekran alıntısı"), "\uf406", "ms-screenclip:", tr("Windows'un alıntı aracını açar."), "snipping"),
                ac("buyutec", tr("Büyüteç"), "\ue71e", "magnify.exe", tr("Windows büyütecini açar.")),
                ac("klavye", tr("Ekran klavyesi"), "\ue765", "osk.exe", tr("Ekran klavyesini açar.")),
                E("yansit", tr("Yansıt"), "\uebc6", tr("İkinci ekran seçeneklerini açar."), lambda: self._later(lambda: araclar.win_key(0x50)), "projeksiyon ekran win p"),
            ]),
            Bolum(tr("Müzik"), "\ue8d6", "#FF4FA3", [
                tus("cal", tr("Çal / Durdur"), "\ue768", 0xB3, tr("Müziği başlatır veya duraklatır."), "play pause muzik sarki"),
                tus("sonraki", tr("Sonraki"), "\ue893", 0xB0, tr("Sonraki parçaya geçer."), "next muzik sarki"),
                ses[1],
                ses[2],
                ses[0],
                E("spotify", "Spotify", "\ue8d6", tr("Spotify'ı, yoksa web sayfasını açar."), self.spotify, "muzik"),
                E("ytmusic", "YT Music", "\ue714", tr("YouTube Music'i açar."), lambda: webbrowser.open("https://music.youtube.com"), "youtube muzik"),
                ac("ses_ayar", tr("Ses çıkışı"), "\ue7f5", "ms-settings:sound", tr("Hoparlör ve kulaklık seçimini açar."), "hoparlor kulaklik"),
                tus("dur", tr("Tamamen dur"), "\ue71a", 0xB2, tr("Çalmayı bitirir."), "stop muzik"),
                tus("onceki", tr("Önceki"), "\ue892", 0xB1, tr("Önceki parçaya döner."), "previous muzik sarki"),
            ]),
            Bolum(tr("Pencere"), "\ue7c4", "#4C8DFF", [
                E("ustte", tr("Üstte tut"), "\ue718", tr("Öndeki pencereyi hep üstte tutar veya bırakır."), lambda: self._say(tr("Pencere hep üstte.") if araclar.toggle_topmost() else tr("Pencere serbest.")), "sabitle always on top"),
                E("saydam", tr("Saydam yap"), "\ue7b3", tr("Öndeki pencereyi yarı saydam yapar veya geri alır."), lambda: self._say(tr("Pencere saydam.") if araclar.toggle_ghost() else tr("Pencere normal.")), "seffaf"),
                E("sol_yasla", tr("Sola yasla"), "\ue90c", tr("Pencereyi sol yarıya yerleştirir."), lambda: araclar.win_key(0x25), "yarim snap"),
                E("sag_yasla", tr("Sağa yasla"), "\ue90d", tr("Pencereyi sağ yarıya yerleştirir."), lambda: araclar.win_key(0x27), "yarim snap"),
                E("tam", tr("Büyüt"), "\ue740", tr("Pencereyi büyütür veya eski haline getirir."), araclar.toggle_maximize, "tam ekran maximize"),
                E("indir", tr("Küçült#pencere"), "\ue921", tr("Pencereyi görev çubuğuna indirir."), araclar.minimize, "minimize"),
                E("gorev", tr("Tüm pencereler"), "\ue7c4", tr("Açık pencereleri yan yana gösterir."), lambda: self._later(lambda: araclar.win_key(0x09)), "gorev gorunumu task view"),
                E("masaustu_goster", tr("Masaüstü"), "\ue7f4", tr("Pencereleri gizler veya geri getirir."), lambda: araclar.win_key(0x44), "goster gizle"),
            ]),
            Bolum(tr("Notlar"), "\ue70b", "#FFB020", [
                E("not_yaz", tr("Yeni not"), "\ue70f", tr("Cam not panelinde boş not açar."), lambda: self.notes(new=True), "not yaz ekle"),
                E("not_ac", tr("Notlarım"), "\ue70b", tr("Notlarını cam panelde gösterir."), self.notes, "not ac liste"),
                E("hatirlat", tr("Hatırlatıcı"), "\uea8f", tr("Zamanı gelince ekranda haber verir."), self.reminder_open, "hatirlatici alarm animsatici"),
                E("pano_not", tr("Panodan not"), "\ue77f", tr("Panodaki yazıyı not yapar."), lambda: self._clip(self.notes), "kopyala"),
                E("sayac", tr("Zamanlayıcı"), "\ue916", tr("Süre bitince haber verir. Çalışırken basarsan durur."), self.timer, "alarm sure", acik=lambda: self.timer_end is not None),
                E("odak", tr("25 dk odak"), "\uf272", tr("25 dakikalık çalışma süresi başlatır."), lambda: self._start_timer(25, tr("Odak")), "pomodoro"),
            ]),
            Bolum(tr("Araçlar"), "\ue90f", "#2FD08A", [
                E("uyanik", tr("Uyanık tut"), "\uec32", tr("Bilgisayarın uyumasını engeller."), self.toggle_awake, "uyku engelle kahve caffeine", kal=True, acik=lambda: self.awake),
                E("sifre", tr("Şifre üret"), "\ue8d7", tr("Güçlü şifre üretip panoya koyar."), lambda: self._copy(araclar.password(), tr("18 karakterlik şifre panoda.")), "parola"),
                E("saat", tr("Tarih kopyala"), "\ue823", tr("Tarih ve saati panoya alır."), lambda: self._copy(datetime.now().strftime(tr("%d.%m.%Y") + " %H:%M"), tr("Tarih ve saat panoda.")), "saat"),
                E("ram", tr("RAM boşalt"), "\ue9d9", tr("Belleği boşaltır, çok RAM kullanan programları gösterir."), self.memory, "bellek hizlandir temizle ram memory"),
                E("ip", tr("Ağ bilgileri"), "\ue968", tr("IP, maske, MAC, ağ geçidi, DNS ve statik/dinamik bilgisini gösterir."), lambda: self.work(islem.network_info), "ip ve ad mac adresi alt ag maskesi statik dinamik dhcp dns"),
                E("disk", tr("Disk durumu"), "\ueda2", tr("Sürücü ayrıntılarını ve en büyük dosyaları gösterir."), self.disks, "bos yer doluluk buyuk dosya boyut"),
                ac("hesap", tr("Hesap mak."), "\ue8ef", "calc.exe", tr("Hesap makinesini açar."), "hesap makinesi"),
            ]),
            Bolum(tr("Klasörler"), "\ue8f1", "#FFD23F", [
                ac("k_masa", tr("Masaüstü"), "\ue7f4", "shell:Desktop", tr("Masaüstü klasörünü açar."), "klasor"),
                ac("k_indir", tr("İndirilenler"), "\ue896", "shell:Downloads", tr("İndirilenler klasörünü açar."), "klasor download"),
                ac("k_belge", tr("Belgeler"), "\ue8a5", "shell:Personal", tr("Belgeler klasörünü açar."), "klasor"),
                ac("k_resim", tr("Resimler"), "\ue8b9", "shell:My Pictures", tr("Resimler klasörünü açar."), "klasor"),
                ac("k_muzik", tr("Müzik"), "\ue8d6", "shell:My Music", tr("Müzik klasörünü açar."), "klasor"),
                ac("k_video", tr("Videolar"), "\ue714", "shell:My Video", tr("Videolar klasörünü açar."), "klasor"),
                ac("k_son", tr("Son açılan"), "\ue81c", "shell:Recent", tr("Son kullanılan dosyaları açar."), "klasor"),
                ac("k_pc", tr("Bu bilgisayar"), "\ue977", "shell:MyComputerFolder", tr("Sürücüleri açar."), "klasor"),
                ac("k_profil", tr("Kullanıcı"), "\ue77b", "shell:Profile", tr("Kullanıcı klasörünü açar."), "klasor profil"),
                ac("k_cop", tr("Geri dönüşüm"), "\ue74d", "shell:RecycleBinFolder", tr("Geri dönüşüm kutusunu açar."), "cop"),
                ac("k_baslangic", tr("Başlangıç"), "\ue7b5", "shell:Startup", tr("Açılışta başlayanlar klasörünü açar."), "klasor startup"),
            ]),
            Bolum(tr("Uygulamalar"), "\ue71d", "#7C7BFF", [
                ac("u_gezgin", tr("Gezgin"), "\uec50", "explorer.exe", tr("Dosya gezginini açar."), "explorer"),
                ac("u_paint", "Paint", "\ue790", "mspaint.exe", tr("Paint'i açar."), "boya"),
                ac("u_gorev", tr("Görev Yön."), "\ue9d9", "taskmgr.exe", tr("Görev Yöneticisi'ni açar."), "gorev yoneticisi task manager"),
                E("u_argus", "Argus", "\ue9d9", tr("Gelişmiş görev yöneticisini açar, kurulu değilse kurar."), self.argus, "gorev yoneticisi surec performans sicaklik port task manager"),
                ac("u_ayar", tr("Ayarlar"), "\ue713", "ms-settings:", tr("Windows ayarlarını açar.")),
                ac("u_program", tr("Programlar"), "\ue74c", "ms-settings:appsfeatures", tr("Yüklü uygulamaları açar."), "kaldir"),
                ac("u_ps", "PowerShell", "\ue756", "powershell.exe", tr("PowerShell'i açar."), "terminal"),
                ac("u_cmd", tr("Komut istemi"), "C:\\", "cmd.exe", tr("Komut istemini açar."), "terminal"),
                ac("u_rdp", tr("Uzak masaüstü"), "\ue8af", "mstsc.exe", tr("Uzak masaüstü bağlantısını açar."), "rdp"),
                E("u_calistir", tr("Çalıştır"), "\ue768", tr("Çalıştır penceresini açar."), islem.file_run, "win r"),
                ac("u_denetim", tr("Denetim M."), "\ue770", "control.exe", tr("Denetim Masası'nı açar."), "denetim masasi control"),
                ac("u_aygit", tr("Aygıt Yön."), "\ue772", "devmgmt.msc", tr("Aygıt Yöneticisi'ni açar."), "aygit yoneticisi driver"),
                ac("u_bilgi", tr("Sistem bilgisi"), "\ue946", "msinfo32.exe", tr("Sistem bilgilerini açar.")),
                ac("u_disk", tr("Disk temizle"), "\uea99", "cleanmgr.exe", tr("Disk Temizleme'yi açar.")),
                ac("u_kaynak", tr("Kaynak izle"), "\ue9f5", "resmon.exe", tr("Kaynak İzleyicisi'ni açar."), "resmon"),
                ac("u_karakter", tr("Karakterler"), "\ue8c1", "charmap.exe", tr("Özel karakter tablosunu açar."), "eslem"),
            ]),
            Bolum(tr("Sistem"), "\ue7e8", "#FF6B6B", [
                E("kilitle", tr("Kilitle"), "\ue72e", tr("Oturumu kilitler."), islem.lock_workstation, "lock"),
                E("tema", tr("Koyu / Açık"), "\ue793", tr("Windows görünümünü değiştirir."), lambda: self._say(araclar.toggle_dark()), "tema karanlik dark"),
                E("parlak_art", tr("Parlaklık +"), "\ue706", tr("Ekranı aydınlatır."), lambda: self.work(lambda: araclar.brightness(15), quiet=True), "isik", kal=True),
                E("parlak_az", tr("Parlaklık −"), "\uec8a", tr("Ekranı karartır."), lambda: self.work(lambda: araclar.brightness(-15), quiet=True), "isik", kal=True),
                E("ekran_kapat", tr("Ekranı kapat"), "\ue7f4", tr("Ekran kapanır, bilgisayar çalışır."), lambda: QTimer.singleShot(900, islem.monitor_off), "monitor"),
                ac("wifi", "Wi-Fi", "\ue701", "ms-settings:network-wifi", tr("Wi-Fi ayarlarını açar."), "internet ag"),
                ac("bluetooth", "Bluetooth", "\ue702", "ms-settings:bluetooth", tr("Bluetooth ayarlarını açar.")),
                E("uyku", tr("Uyku"), "\ue708", tr("Bilgisayarı uyutur."), lambda: self._sure(tr("Uyku moduna geçilsin mi?"), "", tr("Uyut"), islem.sleep_pc), "sleep"),
                E("yeniden", tr("Yeniden başlat"), "\ue777", tr("Bilgisayarı yeniden başlatır."), lambda: self._sure(tr("Yeniden başlatılsın mı?"), tr("Kaydetmediğin işler kaybolabilir."), tr("Yeniden başlat"), lambda: islem.shutdown("restart")), "restart", tehlike=True),
                E("kapat", tr("Kapat#sistem"), "\ue7e8", tr("Bilgisayarı kapatır."), lambda: self._sure(tr("Bilgisayar kapatılsın mı?"), tr("Kaydetmediğin işler kaybolabilir."), tr("Kapat#sistem"), lambda: islem.shutdown("poweroff")), "shutdown", tehlike=True),
                E("oturum", tr("Oturumu kapat"), "\uf3b1", tr("Kullanıcı oturumunu kapatır."), lambda: self._sure(tr("Oturum kapatılsın mı?"), tr("Kaydetmediğin işler kaybolabilir."), tr("Oturumu kapat"), lambda: islem.shutdown("logoff")), "cikis logoff", tehlike=True),
                E("cop_bosalt", tr("Çöpü boşalt"), "\ue74d", tr("Geri dönüşüm kutusunu boşaltır."), lambda: self._sure(tr("Çöp boşaltılsın mı?"), tr("İçindeki dosyalar kalıcı olarak silinir."), tr("Boşalt"), self._empty), "geri donusum recycle", tehlike=True),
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
                self._say(tr("Önceki işlem sürüyor, bitince tekrar dene."), icon="\ue823", color="#FFB020")
            return
        if not quiet:
            self._say(tr("İşleniyor…"), busy=True, color="#4C8DFF")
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
            head = paths[0].name if len(paths) == 1 else tr("{0} dosya hazır", len(paths))
            self._say(
                tr("{0}\n{1}\nGörmek için tıkla.", head, notes) if notes else tr("{0}\nGörmek için tıkla.", head),
                action=lambda: islem.reveal(paths[0]),
                ms=7000,
            )
        elif result["text"]:
            self.host.toast.dismiss()
            pen.show_text(result["title"], result["text"])
        else:
            self._say(notes or tr("Tamam."))

    # --- Dosyalar ----------------------------------------------------------

    def pick(self, kind, multi=True):
        self.host.hide_now()
        if multi:
            files, _f = QFileDialog.getOpenFileNames(None, tr("Dosya seç"), self.last_dir, islem.FILTERS[kind])
        else:
            one, _f = QFileDialog.getOpenFileName(None, tr("Dosya seç"), self.last_dir, islem.FILTERS[kind])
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
        self._say(tr("Liste boşaltıldı."))

    def reveal(self):
        files = self.take("any")
        if files:
            islem.reveal(files[0])

    def compress(self):
        files = self.take("image")
        if files:
            quality = pen.ask_int(tr("Görseli küçült"), 75, 40, 95, sub=tr("Kalite: düşük sayı daha küçük dosya demek."))
            if quality:
                self.work(lambda: islem.compress_images(files, quality))

    def resize(self):
        files = self.take("image")
        if files:
            width = pen.ask_int(tr("Yeni genişlik"), 1280, 16, 8000, " px")
            if width:
                self.work(lambda: islem.resize_images(files, width))

    def pdf_merge(self):
        files = [f for f in self.host.files if islem.matches(f, "pdf")]
        if len(files) < 2:
            files += [f for f in self.pick("pdf") if f not in files]
        if len(files) < 2:
            raise RuntimeError(tr("Birleştirmek için en az iki PDF seç."))
        self.work(lambda: islem.pdf_merge(files))

    def pdf_split(self):
        files = self.take("pdf")
        if not files:
            return
        spec = pen.ask_text(tr("PDF'i böl"), tr("Boş bırakırsan her sayfa ayrı dosya olur."), placeholder=tr("örnek: 1-3,5"))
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
        first = pen.ask_text(tr("PDF parolası"), tr("Unutursan dosya açılamaz. Asıl dosyan değişmez."), secret=True)
        if not first:
            return
        if pen.ask_text(tr("Parolayı tekrar yaz"), secret=True) != first:
            raise RuntimeError(tr("Parolalar aynı değil, işlem yapılmadı."))
        self.work(lambda: araclar.pdf_protect(files, first))

    def pdf_unlock(self):
        files = self.take("pdf")
        if files:
            word = pen.ask_text(tr("PDF'in parolası"), secret=True)
            if word is not None:
                self.work(lambda: araclar.pdf_unlock(files, word))

    def rename(self):
        files = self.take("any")
        if not files:
            return
        if len(files) == 1:
            name = pen.ask_text(tr("Yeni ad"), text=Path(files[0]).name)
            if not name:
                return
            renamed = [islem.rename_path(files[0], name)]
        else:
            pattern = pen.ask_text(tr("{0} dosyayı adlandır", len(files)), tr("# yerine sıra numarası gelir."), text=tr("Dosya #"))
            if not pattern:
                return
            renamed = araclar.bulk_rename(files, pattern)["paths"]
        if self.host.files:
            swap = dict(zip(files, map(str, renamed)))
            self.host.files[:] = [swap.get(f, f) for f in self.host.files]
            self.host.files_changed()
        self._say(tr("Ad değişti.\nGörmek için tıkla."), action=lambda: islem.reveal(renamed[0]))

    def zip_make(self):
        files = list(self.host.files)
        if not files:
            what = pen.choose(tr("ZIP yap"), tr("Ne sıkıştırılsın?"), tr("Klasör"), tr("Dosyalar"))
            if what == tr("Dosyalar"):
                files = self.pick("any")
            elif what == tr("Klasör"):
                folder = QFileDialog.getExistingDirectory(None, tr("Klasör seç"), self.last_dir)
                files = [folder] if folder else []
        if files:
            self.work(lambda: islem.make_zip(files))

    def trash(self):
        files = self.take("any")
        if not files:
            return
        names = "\n".join(Path(f).name for f in files[:5])
        if len(files) > 5:
            names += tr("\nve {0} dosya daha", len(files) - 5)
        if pen.confirm(tr("Çöpe gönderilsin mi?"), names, tr("Çöpe gönder")):
            islem.trash(files)
            self.host.files[:] = [f for f in self.host.files if f not in files]
            self.host.files_changed()
            self._say(tr("Geri dönüşüme taşındı."))

    # --- Pano ---------------------------------------------------------------

    def _doc(self, name, suffix) -> Path:
        folder = islem.documents_dir() / "Toolbox"
        folder.mkdir(parents=True, exist_ok=True)
        return folder / f"{name}-{islem.stamp()}{suffix}"

    def _clip(self, fn):
        text = QApplication.clipboard().text()
        if not text.strip():
            raise RuntimeError(tr("Panoda metin yok. Önce bir yazı kopyala."))
        fn(text)

    def _change(self, fn):
        self._clip(lambda t: self._copy(fn(t), tr("Pano güncellendi, yapıştırabilirsin.")))

    def qr(self, text):
        dest = islem.output_dir() / f"qr-{islem.stamp()}.png"
        self.work(lambda: islem.qr_png(text, dest))

    def clip_image(self):
        image = QApplication.clipboard().image()
        if image.isNull():
            raise RuntimeError(tr("Panoda görsel yok."))
        dest = islem.output_dir() / tr("pano-{0}.png", islem.stamp())
        image.save(str(dest), "PNG")
        self._say(tr("{0}\nGörmek için tıkla.", dest.name), action=lambda: islem.reveal(dest))

    def clip_clear(self):
        QApplication.clipboard().clear()
        self._say(tr("Pano boşaltıldı."))

    # --- Ekran ---------------------------------------------------------------

    def _screen(self):
        return QGuiApplication.primaryScreen().grabWindow(0)

    def _save_shot(self, pixmap, clip=True):
        dest = islem.output_dir() / tr("ekran-{0}.png", islem.stamp())
        if not pixmap.save(str(dest), "PNG"):
            raise RuntimeError(tr("Ekran görüntüsü kaydedilemedi."))
        if clip:
            QApplication.clipboard().setPixmap(pixmap)
        self._say(
            (tr("Panoda ve kaydedildi.") if clip else tr("Ekran kaydedildi.")) + tr("\nGörmek için tıkla."),
            action=lambda: islem.reveal(dest),
        )

    def _shot_clip(self):
        QApplication.clipboard().setPixmap(self._screen())
        self._say(tr("Ekran görüntüsü panoda."))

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

    # --- Ekran kaydı -----------------------------------------------------------

    def kayit_tam(self):
        if self.kayit:
            self.kayit.dur()
        else:
            self._later(lambda: self._kaydet(QGuiApplication.primaryScreen(), None))

    def kayit_alan(self):
        if self.kayit:
            self.kayit.dur()
            return

        def start():
            self.picker = pen.RegionPicker("alan", tr("Kaydedilecek alanı çiz"))
            screen = self.picker.screen_
            self.picker.yer.connect(lambda r: QTimer.singleShot(250, lambda: self._guard(self._kaydet, screen, r)))
            self.picker.show()

        self._later(start)

    def _kaydet(self, screen, area):
        if self.kayit:
            return
        box = kayit.fiziksel(area, screen) if area else None
        if box and (box.width() < 64 or box.height() < 64):
            raise RuntimeError(tr("Alan çok küçük, daha büyük çiz."))
        options = self.host.ada.ayar
        self.kayit = kayit.Kayit(kayit.hedef(), screen, box, options["kayit_ses"], options["kayit_mik"])
        self.kayit.bitti.connect(self._kayit_bitti)
        self.kumanda = kayit.KayitCubugu(self.kayit, screen, area)
        self.kumanda.show()
        self.kayit.basla()
        if self.kayit and self.kayit.uyari:
            self._say(tr("Kayıt başladı ama şu ses alınamadı: {0}", ", ".join(self.kayit.uyari)), icon="\ue783", color="#FFB020")

    def _kayit_bitti(self, path, error):
        self.kayit.deleteLater()
        self.kumanda.timer.stop()
        self.kumanda.close()
        self.kumanda.deleteLater()
        self.kayit = self.kumanda = None
        if error:
            self.fail(error)
        else:
            self._say(tr("Kayıt hazır: {0}\nGörmek için tıkla.", Path(path).name), icon="\ue714", action=lambda: islem.reveal(path), ms=8000)

    def color(self):
        def start():
            self.picker = pen.RegionPicker("renk", tr("Rengi almak için tıkla"))
            self.picker.color.connect(got)
            self.picker.show()

        def got(c):
            code = c.name().upper()
            QApplication.clipboard().setText(code)
            self._say(tr("{0} kopyalandı\nRGB {1}, {2}, {3}", code, c.red(), c.green(), c.blue()), icon="\uef3c", color=code)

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
            self._say(tr("Zamanlayıcı durduruldu."))
            return
        minutes = pen.ask_int(tr("Zamanlayıcı"), 10, 1, 600, tr(" dakika"))
        if minutes:
            self._start_timer(minutes, tr("Süre"))

    def _start_timer(self, minutes, name):
        self.timer_end = datetime.now().timestamp() + minutes * 60
        self.timer_name, self.timer_len = name, minutes
        self._say(tr("{0} dakika başladı.", minutes), icon="\ue916", color="#2FD08A")

    def timer_stop(self):
        self.timer_end = None
        self._say(tr("Zamanlayıcı durduruldu."))

    def check_left(self) -> str:
        """Kalan süre; süre bitince haber vermek check_timer'ın işi."""
        left = (self.timer_end or 0) - datetime.now().timestamp()
        return f"{int(left // 60)}:{int(left % 60):02d}" if left > 0 else ""

    def check_timer(self) -> str:
        """Her saniye çağrılır; kalan süreyi yazı olarak verir."""
        if self.timer_end is None:
            return ""
        left = self.timer_end - datetime.now().timestamp()
        if left <= 0:
            self.timer_end = None
            QApplication.beep()
            self._say(tr("{0} doldu!", self.timer_name), icon="\ue916", color="#FFB020", ms=20000)
            return ""
        return f"{int(left // 60)}:{int(left % 60):02d}"

    def toggle_awake(self):
        self.awake = not self.awake
        araclar.keep_awake(self.awake)
        self._say(tr("Bilgisayar uyumayacak.") if self.awake else tr("Uyku ayarı normale döndü."), icon="\uec32")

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
        sub = tr("Ücretsiz ve açık kaynak görev yöneticisi. Winget ile indirilip kurulur, Windows yönetici izni ister.")
        if pen.confirm(tr("Argus kurulu değil, kurulsun mu?"), sub, tr("Kur")) and not araclar.argus_install():
            webbrowser.open("https://github.com/Ray-lea/Argus/releases/latest")

    def arac_ac(self, kind):
        """Araç penceresi tek kopya açılır ve hiçbir şeyi bekletmez."""
        window = self.araclar_.get(kind)
        if window is None or not (window.isVisible() or (window.job is not None and window.job.isRunning())):
            window = self.araclar_[kind] = kind()
        window.show()
        window.raise_()
        window.activateWindow()

    def araclari_kapat(self):
        for window in self.araclar_.values():
            window.close()
            if window.job is not None:
                window.job.wait(12000)

    def memory(self):
        self.arac_ac(bellek.BellekPenceresi)

    def disks(self):
        self.arac_ac(disk.DiskPenceresi)

    def _empty(self):
        islem.empty_recycle()
        self._say(tr("Çöp boşaltıldı."))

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
        apps = next(b for b in self.bolumler if b.ad == tr("Uygulamalar"))
        return Eylem(ident, short, "\ue71d", tr("{0} uygulamasını açar.", name), lambda: islem.launch(path)), apps

    def search(self, text: str) -> list[dict]:
        text = text.strip()
        out = []
        answer = araclar.calculate(text)
        if answer is not None:
            out.append(dict(simge="\ue8ef", ad=answer, alt=tr("Enter: sonucu kopyala"), renk="#2FD08A",
                            git=lambda: self._copy(answer, tr("{0} kopyalandı.", answer))))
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
                entry = dict(simge="\ue71d", ad=name, alt=tr("Uygulama"), renk="#7C7BFF", git=lambda p=path: self.host.launch(self.bul("app:" + p)[0]))
                # Adı aranan kelimeyle başlayan uygulama işlemlerin önüne geçer.
                out.insert(1 if answer else 0, entry) if fold(name).startswith(fold(text)) else out.append(entry)
            out.append(dict(simge="\ue774", ad=tr("“{0}” için Google'da ara", text), alt=tr("Tarayıcıda açılır"), renk="#4C8DFF",
                            git=lambda: webbrowser.open("https://www.google.com/search?q=" + quote(text))))
        else:
            out += [self._entry(*self.bul(i)) for i in self.host.favorites()]
        return out

    def _entry(self, eylem, bolum):
        return dict(simge=eylem.simge, ad=eylem.ad, alt=f"{bolum.ad}  ·  {eylem.aciklama}", renk=bolum.renk,
                    git=lambda: self.host.launch(eylem))
