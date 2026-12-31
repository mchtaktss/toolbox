"""Ada: ekranın üstündeki çentik ile alt çubuk, masaüstü kartları ve telefon aktarımının yöneticisi."""

from __future__ import annotations

import calendar
import io
import math
import os
import time
from datetime import date, datetime
from pathlib import Path

from PySide6.QtCore import QMimeData, QObject, QPointF, QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QCursor, QDrag, QGuiApplication, QImage, QPainterPath, QPixmap
from PySide6.QtWidgets import QApplication, QFileDialog

import araclar
import cam
import islem
import kayit
import mevsim
import notlar
import pencereler as pen
import sistem
import yuzey
from dil import KOD, tr
from telefon import Telefon
from yuzey import BEYAZ, KALIN, KIRMIZI, SAGA, SOLA, SOLUK, Yuzey

EN, ENP = 236, 580  # Çentiğin kapalı ve açık genişliği.
BOY = 34
GENIS, UZUN = 680, 430  # Pencerenin tamamı; boş yerleri saydamdır ve tıklama geçirir.
SAYFALAR = ("kontrol", "muzik", "takvim", "odak", "raf", "telefon", "ayar")
SAYFA_BOY = {"kontrol": 312, "muzik": 236, "takvim": 346, "odak": 238, "raf": 262, "telefon": 306, "ayar": 372}
SAYFA_AD = {
    "kontrol": (tr("Kontrol"), "\ue9e9"), "muzik": (tr("Müzik"), "\ue8d6"), "takvim": (tr("Takvim"), "\ue787"),
    "odak": (tr("Odak"), "\ue916"), "raf": (tr("Raf"), "\ue8b7"), "telefon": (tr("Telefon"), "\ue8ea"), "ayar": (tr("Ayarlar"), "\ue713"),
}
GUNLER = tr("Pzt Sal Çar Per Cum Cmt Paz").split()
AYLAR = tr("Ocak Şubat Mart Nisan Mayıs Haziran Temmuz Ağustos Eylül Ekim Kasım Aralık").split()
CENTIK = {"akilli": tr("Akıllı"), "sabit": tr("Hep açık"), "gizli": tr("Gizli")}
DOK = {"kapali": tr("Kapalı"), "akilli": tr("Akıllı"), "sabit": tr("Hep açık"), "gizli": tr("Gizli")}
KARTLAR = {"saat": tr("Saat"), "hava": tr("Hava"), "sistem": tr("Sistem"), "odak": tr("Odak")}
ILK = {
    "acik": False, "baslat": False, "centik": "akilli", "dok": "akilli", "mevsim": "oto", "sehir": {}, "kartlar": {},
    "sabit": None, "kayit_ses": True, "kayit_mik": False,
}


def sirada(options, now):
    keys = list(options)
    return keys[(keys.index(now) + 1) % len(keys)] if now in keys else keys[0]


class Ada(QObject):
    """host: Toolbox çubuğu (isler, files, toast, spotlight, log)."""

    def __init__(self, host):
        super().__init__()
        self.host = host
        self.yol = islem.app_data() / "ada.json"
        self.ayar = {**ILK, "kartlar": {}, "sehir": {}}
        self._yukle()
        self.veri = None
        self.centik = self.dok = None
        self.kartlar = {}
        self.oyun = False
        self.telefon = Telefon()
        self.telefon.geldi.connect(self._dosya_geldi)
        self.telefon.metin.connect(self._metin_geldi)
        self.timer = QTimer(self, interval=1000, timeout=self._saniye)

    # --- Ayarlar ----------------------------------------------------------------------

    def _yukle(self):
        data = notlar.load_json(self.yol, {})
        if isinstance(data, dict):
            self.ayar.update({k: v for k, v in data.items() if k in ILK and (ILK[k] is None or type(v) is type(ILK[k]))})
        # Kurulumda yapılan seçim bir kez okunur, sonra ayarlar kullanıcınındır.
        choice = islem.app_data() / "ada-secim.txt"
        try:
            word = choice.read_text(encoding="utf-8-sig").strip()
            choice.unlink()
            self.ayar["acik"], self.ayar["baslat"] = word in ("ada", "hepsi"), word == "hepsi"
            self.kaydet()
        except OSError:
            pass

    def kaydet(self):
        try:
            notlar.save_json(self.yol, self.ayar)
        except OSError as exc:
            self.host.log(str(exc))

    def degis(self, key, value):
        self.ayar[key] = value
        self.kaydet()
        self.uygula()

    @property
    def mevsim(self) -> str:
        return mevsim.simdiki(self.ayar["mevsim"])

    # --- Açma kapama ----------------------------------------------------------------------

    def basla(self):
        """Toolbox açılınca: önceki açılıştan gizli kalmış başlat çubuğu varsa geri gelir."""
        import dok

        dok.baslat_geri()
        if self.ayar["acik"]:
            self.uygula()

    def ac_kapa(self):
        self.degis("acik", not self.ayar["acik"])
        self.host.toast.say(tr("Ada açık. Ekranın üst ortasına gel.") if self.ayar["acik"] else tr("Ada kapandı, her şey eski hâlinde."))

    def baslat_degis(self):
        """Windows'un başlat çubuğu ile Ada'nınki arasında geçer."""
        self.ayar["baslat"] = not self.ayar["baslat"]
        if self.ayar["baslat"]:
            self.ayar["acik"] = True
            if self.ayar["dok"] == "kapali":
                self.ayar["dok"] = "akilli"
        self.degis("baslat", self.ayar["baslat"])
        self.host.toast.say(
            tr("Başlat çubuğu Ada'nın. Geri almak için aynı düğmeye bas.") if self.ayar["baslat"] else tr("Windows başlat çubuğu geri geldi.")
        )

    def uygula(self):
        import dok
        import kartlar

        if not self.ayar["acik"]:
            self.kapat()
            return
        if self.veri is None:
            self.veri = sistem.Veri(self.host.log)
            self.veri.degisti.connect(self._tazelendi)
            self.veri.hata.connect(self.host.isler.fail)
            self.veri.sehir = self.ayar["sehir"]
            self.veri.basla()
            self.centik = Centik(self)
            self.centik.show()
            self.timer.start()
        if self.ayar["dok"] == "kapali":
            # Alt çubuk yokken Windows'unki de gizliyse kullanıcı çubuksuz kalır.
            self.ayar["baslat"] = False
            if self.dok:
                self.dok.bitir()
                self.dok = None
        elif self.dok is None:
            self.dok = dok.Dok(self)
            self.dok.show()
        (dok.baslat_gizle if self.ayar["baslat"] else dok.baslat_geri)()
        if self.dok:
            self.dok.yerles()
        for name in KARTLAR:
            on = self.ayar["kartlar"].get(name, {}).get("acik")
            if on and name not in self.kartlar:
                self.kartlar[name] = kartlar.Kart(self, name)
                self.kartlar[name].show()
            elif not on and name in self.kartlar:
                card = self.kartlar.pop(name)
                card.bitir()
                card.hide()
                card.deleteLater()
        self.centik.update()

    def kapat(self):
        import dok

        dok.baslat_geri()
        self.telefon.kapat()
        self.timer.stop()
        if self.veri:
            self.veri.bitir()
            self.veri = None
        for item in self.pencereler():
            if item is not None:
                item.bitir()
                item.hide()
                item.deleteLater()
        self.centik = self.dok = None
        self.kartlar = {}

    def pencereler(self):
        return [self.centik, self.dok, *self.kartlar.values()]

    def _saniye(self):
        self.telefon.yokla()
        playing = araclar.fullscreen_running()
        if playing != self.oyun:
            # Tam ekran oyun ya da filmde her şey çekilir, arkada iş yapılmaz.
            self.oyun = self.veri.uyku = playing
            for item in self.pencereler():
                if item is not None:
                    item.setVisible(not playing)
        if self.oyun:
            return
        import dok

        dok.baslat_bekle(self.ayar["baslat"])
        for card in self.kartlar.values():
            card.update()
        self.centik.update()

    def _tazelendi(self):
        if self.centik and not self.oyun:
            self.centik.update()

    # --- Ortak işler --------------------------------------------------------------------------

    def sehir_sor(self):
        name = pen.ask_text(tr("Hangi şehrin havası?"), tr("Hava bilgisi open-meteo.com'dan alınır, yalnız şehir gider."), self.ayar["sehir"].get("ad", ""))
        if name and name.strip():

            def find():
                place = sistem.sehir_bul(name.strip())
                self.veri.sehir = self.ayar["sehir"] = place
                self.kaydet()

            self.veri.yap("sehir", find, "hava")

    def kart_degis(self, name):
        card = self.ayar["kartlar"].setdefault(name, {})
        card["acik"] = not card.get("acik")
        self.kaydet()
        self.uygula()

    def _dosya_geldi(self, path):
        self.host.toast.say(tr("Telefondan geldi: {0}\nGörmek için tıkla.", Path(path).name), icon="\ue8ea", action=lambda: islem.reveal(path), ms=7000)

    def _metin_geldi(self, text):
        QApplication.clipboard().setText(text)
        self.host.toast.say(tr("Telefondan gelen metin panoda."), icon="\ue8ea")


class Centik(Yuzey):
    def __init__(self, ada: Ada):
        super().__init__()
        self.ada, self.host = ada, ada.host
        self.setAcceptDrops(True)
        self.resize(GENIS, UZUN)
        self.w = cam.Spring(EN, 420, 34)
        self.h = cam.Spring(BOY, 420, 34)
        self.gel = cam.Spring(0, 380, 36)  # 0: ekranın üstüne çekilmiş, 1: yerinde.
        self.gel.to = 1
        self.sayfa = "kontrol"
        self.acik = False
        self.girdi = self.cikti = 0.0
        self.selam = time.monotonic() + 3
        self.ay = date.today().replace(day=1)
        self.kapak_of = None
        self.kapak = QPixmap()
        self.qr_of, self.qr = "", QPixmap()
        self.suruklenen = self.hareket = False
        self.kutu_yeri = QRectF(GENIS / 2 - EN / 2, 0, EN, BOY)
        self.yagis = mevsim.Yagis()
        self.son = time.perf_counter()
        self.kapali = self.oynadi = False
        self.kare = QTimer(self, interval=60, timeout=self._kare)
        self.kare.start()
        self.yerles()
        QGuiApplication.primaryScreen().geometryChanged.connect(self.yerles)

    def yerles(self, *_a):
        g = QGuiApplication.primaryScreen().geometry()
        self.move(g.center().x() - GENIS // 2 + 1, g.top())

    def bitir(self):
        self.kapali = True
        self.kare.stop()
        self.arka.stop()

    # --- Hareket ---------------------------------------------------------------------------

    def ac(self, sayfa=None):
        if sayfa:
            self.sayfa = sayfa
        self.acik = True
        self.ada.veri.acik = True
        self.ada.veri.tazele("ses", "muzik", "radyo", "sistem", "parlak")
        self.w.to, self.h.to, self.gel.to = ENP, SAYFA_BOY[self.sayfa], 1
        self.cikti = 0.0
        self.raise_()
        self._hizli()

    def kucul(self):
        self.acik = False
        if self.ada.veri:
            self.ada.veri.acik = False
        self.w.to, self.h.to = EN, BOY
        self._hizli()

    def _hizli(self):
        if self.kare.interval() != 15:
            self.son = time.perf_counter()
            self.kare.setInterval(15)

    def _kare(self):
        if self.ada.oyun:
            return
        now = time.perf_counter()
        dt, self.son = min(0.05, now - self.son), now
        here = self.mapFromGlobal(QCursor.pos())
        self._izle(here, time.monotonic())
        moving = False
        for spring in (self.w, self.h, self.gel):
            moving |= spring.step(dt)
        self.hareket = moving
        # Tamamen çekilmişken arkaya bakılmaz.
        if self.gel.x > 0.01 or self.gel.to:
            fresh = self.cam_tazele(time.monotonic(), self.acik or moving, self.kutu_yeri)
            if fresh | self.tema.t.step(dt):
                self.update()
        falling = self.acik and self.ada.mevsim != "yok"
        if falling:
            self.yagis.ilerle(dt)
        if moving or falling or moving != self.oynadi:
            self.oynadi = moving  # Durunca bir kez daha, bu sefer tam camla çizilir.
            self.update()
        # Açık panelde taneler 30 karede süzülür; kapalıyken yalnız fareye bakılır.
        want = 15 if moving else 33 if falling else 60
        if self.kare.interval() != want:
            self.kare.setInterval(want)

    def _izle(self, here, now):
        x, y = here.x(), here.y()
        half = self.w.x / 2 + (14 if self.acik else 2)
        inside = abs(x - GENIS / 2) <= half and -2 <= y <= self.h.x * self.gel.x + (14 if self.acik else 1)
        if not self.acik:
            mode = self.ada.ayar["centik"]
            hide = mode == "gizli"
            if mode == "akilli":
                front = yuzey.ondeki()
                mine = QRectF(self.x() + GENIS / 2 - EN / 2, self.y(), EN, BOY)
                hide = front is not None and front.intersects(mine)
            busy = kayit_suruyor(self.host) or now < self.selam
            at_edge = abs(x - GENIS / 2) <= EN / 2 and -2 <= y <= 5
            goal = 1 if not hide or busy or at_edge or (inside and self.gel.to == 1) else 0
            if goal != self.gel.to:
                self.gel.to = goal
                self._hizli()
            if not inside or QApplication.mouseButtons():
                self.girdi = 0.0
            elif not self.girdi:
                self.girdi = now
            elif now - self.girdi > 0.16 and self.gel.x > 0.8:
                self.girdi = 0.0
                self.ac()
        elif inside or self.kayan or self.suruklenen or QApplication.activePopupWidget() or QApplication.activeModalWidget():
            self.cikti = 0.0
        elif not self.cikti:
            self.cikti = now
        elif now - self.cikti > 0.45:
            self.kucul()

    def wheelEvent(self, event):
        if self.acik:
            step = -1 if event.angleDelta().y() > 0 else 1
            self.git(SAYFALAR[(SAYFALAR.index(self.sayfa) + step) % len(SAYFALAR)])

    def git(self, sayfa):
        self.sayfa = sayfa
        self.h.to = SAYFA_BOY[sayfa]
        self._hizli()

    # --- Dosya bırakma ------------------------------------------------------------------------

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and event.source() is not self:
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
            self.suruklenen = True
            self.ac("raf")

    def dragLeaveEvent(self, _event):
        self.suruklenen = False

    def dropEvent(self, event):
        self.suruklenen = False
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        self.ekle([u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()])

    def ekle(self, paths):
        for path in paths:
            path = str(Path(path))
            if os.path.exists(path) and path not in self.host.files:
                self.host.files.append(path)
        self.host.files_changed()
        self.update()

    # --- Çizim -----------------------------------------------------------------------------------

    def ciz(self, p):
        if self.kapali or self.ada.veri is None:
            return
        w, h = self.w.x, self.h.x
        x, top = GENIS / 2 - w / 2, (self.gel.x - 1) * (BOY - 4)
        path = yuzey.centik_yolu(x, w, h, 24 if h > 60 else 16, 10, top)
        self.kutu_yeri = QRectF(x, top, w, h)
        self.cam_ciz(path, self.kutu_yeri, self.hareket)
        opened = max(0.0, min(1.0, (h - BOY) / 90))
        if self.ada.mevsim != "yok":
            side = 16 if h < 60 else 24
            p.save()
            p.setOpacity(max(0.0, min(1.0, self.gel.x)))
            mevsim.sus(p, x + side * 0.7, x + w - side * 0.7, top + h - 1, 1, self.ada.mevsim)
            p.restore()
        clip = QPainterPath()
        clip.addRect(QRectF(x, top, w, h))
        p.setClipPath(clip)
        if opened < 1:
            p.setOpacity(1 - opened)
            self._kapali(x, top, w)
        if opened > 0.3:
            p.setOpacity((opened - 0.3) / 0.7)
            left = GENIS / 2 - ENP / 2 + 24
            box = QRectF(left, 0, ENP - 48, SAYFA_BOY[self.sayfa])
            if self.acik:
                self.yagis.ciz(p, QRectF(x, 0, w, h), self.ada.mevsim)
            self._ust(box)
            getattr(self, "_" + self.sayfa)(QRectF(box.x(), 48, box.width(), box.height() - 48 - 44))
            self._sekmeler(QRectF(box.x(), box.height() - 42, box.width(), 34))

    def _kapali(self, x, y, w):
        v, rec, now = self.ada.veri, kayit_suruyor(self.host), datetime.now()
        left = self.host.isler.check_left()
        self.yazi(QRectF(x + w / 2 - 34, y, 68, BOY), now.strftime("%H:%M"), 14, BEYAZ, KALIN)
        if rec:
            self.p.setPen(Qt.PenStyle.NoPen)
            self.p.setBrush(KIRMIZI)
            self.p.drawEllipse(QPointF(x + 18, y + BOY / 2), 5, 5)
            self.yazi(QRectF(x + 28, y, 52, BOY), kayit.sure_yaz(rec.sure), 12, BEYAZ, KALIN, SOLA)
        elif v.muzik.get("caliyor"):
            self._dalga(x + 18, y + BOY / 2)
        elif v.hava:
            yuzey.hava_ciz(self.p, x + 22, y + BOY / 2, 16, v.hava["simge"], self.bulut())
            self.yazi(QRectF(x + 34, y, 44, BOY), f"{v.hava['derece']}°", 12, BEYAZ, KALIN, SOLA)
        else:
            self.yazi(QRectF(x + 14, y, 64, BOY), f"{now.day} {AYLAR[now.month - 1][:3]}", 12, SOLUK, KALIN, SOLA)
        if left:
            self.yazi(QRectF(x + w - 78, y, 64, BOY), left, 12, QColor("#FFB020"), KALIN, SAGA)
        elif v.pil is not None:
            self.simge(x + w - 58, y + BOY / 2, "\ue83e" if v.sarj else "\ue83f", 15)
            self.yazi(QRectF(x + w - 48, y, 34, BOY), str(v.pil), 12, BEYAZ, KALIN, SAGA)
        else:
            self.yazi(QRectF(x + w - 78, y, 64, BOY), tr("%{0}", v.cpu), 12, SOLUK, KALIN, SAGA)

    def _dalga(self, x, y):
        """Çalan müzik işareti; kapalı çentikte saniyede bir kıpırdar."""
        self.p.setPen(Qt.PenStyle.NoPen)
        self.p.setBrush(yuzey.vurgu())
        t = time.monotonic() * (3 if self.acik else 1)
        for i in range(4):
            tall = 5 + 7 * abs(math.sin(t * 1.7 + i * 1.3))
            self.p.drawRoundedRect(QRectF(x + i * 5 - 4, y - tall / 2, 3, tall), 1.5, 1.5)

    def _ust(self, b):
        v, now, y = self.ada.veri, datetime.now(), 6
        icon, text = (v.hava["simge"], f"{v.hava['derece']}°") if v.hava else ("parcali", tr("Hava"))
        hot = self.alan(QRectF(b.x() - 4, y, 74, 30), "sehir", self.ada.sehir_sor, ipucu=tr("Şehir seç"))
        yuzey.hava_ciz(self.p, b.x() + 10, y + 15, 18 if hot else 16, icon, self.bulut())
        self.yazi(QRectF(b.x() + 24, y, 46, 30), text, 12.5, BEYAZ, KALIN, SOLA)
        self.simge(b.x() + 88, y + 15, "\ue950", 14, SOLUK)
        self.yazi(QRectF(b.x() + 101, y, 40, 30), tr("%{0}", v.cpu), 12.5, BEYAZ, KALIN, SOLA)
        mid = b.center().x()
        self.yazi(QRectF(mid - 72, y, 64, 30), now.strftime("%H:%M"), 17, BEYAZ, KALIN, SAGA)
        self.yazi(QRectF(mid + 4, y, 84, 30), f"{now.day} {AYLAR[now.month - 1]}", 12.5, SOLUK, KALIN, SOLA)
        r = b.right()
        self.simge(r - 48, y + 15, "\ueea0", 14, SOLUK)
        self.yazi(QRectF(r - 38, y, 40, 30), tr("%{0}", v.ram), 12.5, BEYAZ, KALIN, SAGA)
        if v.pil is not None:
            self.simge(r - 118, y + 15, "\ue83e" if v.sarj else "\ue83f", 15, SOLUK)
            self.yazi(QRectF(r - 106, y, 42, 30), tr("%{0}", v.pil), 12.5, BEYAZ, KALIN, SOLA)

    def _sekmeler(self, b):
        step = 46
        x = b.center().x() - step * (len(SAYFALAR) - 1) / 2
        for name in SAYFALAR:
            title, glyph = SAYFA_AD[name]
            self.daire(x, b.center().y(), 15, glyph, "s_" + name, lambda n=name: self.git(n), acik=name == self.sayfa, ipucu=title, boy=14)
            x += step

    # Sayfalar -------------------------------------------------------------------------------------

    def _kontrol(self, b):
        v, isler = self.ada.veri, self.host.isler
        w, gap = (b.width() - 20) / 3, 10
        for i, (key, name, glyph) in enumerate((("wifi", "Wi-Fi", "\ue701"), ("bt", "Bluetooth", "\ue702"))):
            on = v.radyo.get(key)
            word = tr("Yok") if on is None else tr("Açık#durum") if on else tr("Kapalı")
            link = "ms-settings:network-wifi" if key == "wifi" else "ms-settings:bluetooth"
            self.karo(
                QRectF(b.x() + i * (w + gap), b.y(), w, 52), glyph, name, word, key,
                (lambda k=key, o=on: self._radyo(k, not o)) if on is not None else (lambda u=link: islem.launch(u)),
                bool(on), sag=lambda u=link: islem.launch(u), ipucu=tr("Sağ tık: ayarları aç"),
            )
        rec = kayit_suruyor(self.host)
        self.karo(
            QRectF(b.x() + 2 * (w + gap), b.y(), w, 52), "\ue71a" if rec else "\ue7c8", tr("Kaydı bitir") if rec else tr("Ekranı kaydet"),
            kayit.sure_yaz(rec.sure) if rec else tr("Tam ekran"), "kayit", isler.kayit_tam, renk=KIRMIZI,
        )
        y = b.y() + 88
        items = (
            ("\ue7a8", tr("Alan kaydı"), lambda: self._cekil(isler.kayit_alan), False),
            ("\ue722", tr("Alan yakala"), lambda: self._cekil(isler.bul("alan")[0].is_), False),
            ("\uec46", tr("Uyanık tut"), isler.toggle_awake, isler.awake),
            ("\ue793", tr("Koyu / Açık"), lambda: isler._say(araclar.toggle_dark()), False),
            ("\ue74f", tr("Sessiz"), self._sustur, v.sessiz),
            ("\ue70b", tr("Notlarım"), lambda: self._cekil(isler.notes), False),
            ("\ue721", tr("Ara"), lambda: self._cekil(self.host.spotlight), False),
        )
        step = b.width() / len(items)
        for i, (glyph, name, fn, on) in enumerate(items):
            x = b.x() + step * (i + 0.5)
            self.daire(x, y, 20, glyph, f"k{i}", fn, acik=on)
            self.yazi(QRectF(x - step / 2 + 1, y + 23, step - 2, 16), name, 10.5, SOLUK)
        y += 56
        rows = [("\ue767", tr("Ses"), v.ses, self._ses)]
        if v.parlak is not None:
            rows.append(("\ue706", tr("Parlaklık"), v.parlak, self._parlak))
        for glyph, name, value, fn in rows:
            self.simge(b.x() + 9, y + 11, glyph, 14, SOLUK)
            self.yazi(QRectF(b.x() + 26, y, 74, 22), name, 12.5, BEYAZ, KALIN, SOLA)
            self.kaydirac(QRectF(b.x() + 106, y, b.width() - 156, 22), value, "s_" + name, fn)
            self.yazi(QRectF(b.right() - 42, y, 42, 22), tr("%{0}", round(value * 100)), 12, SOLUK, KALIN, SAGA)
            y += 32

    def _cekil(self, fn):
        """Panel kapanır, sonra iş başlar: çekimde panel görünmesin."""
        self.kucul()
        QTimer.singleShot(260, lambda: self._guvenli(fn))

    def _guvenli(self, fn):
        try:
            fn()
        except Exception as exc:
            self.host.isler.fail(str(exc))

    def _radyo(self, key, on):
        self.ada.veri.radyo[key] = on
        self.ada.veri.yap(key, lambda: sistem.radyo_yaz(key, on), "radyo")

    def _ses(self, value):
        self.ada.veri.ses = value
        self.ada.veri.yap("ses", lambda: sistem.ses_yaz(value))

    def _sustur(self):
        on = self.ada.veri.sessiz = not self.ada.veri.sessiz
        self.ada.veri.yap("sustur", lambda: sistem.ses_sustur(on), "ses")

    def _parlak(self, value):
        self.ada.veri.parlak = value
        self.ada.veri.yap("parlak", lambda: sistem.parlak_yaz(value))

    def _muzik(self, b):
        m = self.ada.veri.muzik
        cover = QRectF(b.x(), b.y() + 4, 118, 118)
        if m.get("kapak") is not self.kapak_of:
            self.kapak_of = m.get("kapak")
            image = QImage.fromData(self.kapak_of) if self.kapak_of else QImage()
            self.kapak = QPixmap.fromImage(image.scaled(236, 236, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)) if not image.isNull() else QPixmap()
        if m and not self.kapak.isNull():
            path = cam.rounded(cover, 16)
            self.p.save()
            self.p.setClipPath(path, Qt.ClipOperation.IntersectClip)
            size = min(self.kapak.width(), self.kapak.height())
            self.p.drawPixmap(cover, self.kapak, QRectF((self.kapak.width() - size) / 2, (self.kapak.height() - size) / 2, size, size))
            self.p.restore()
        else:
            self.kutu(cover, QColor(255, 255, 255, 18), 16)
            self.simge(cover.center().x(), cover.center().y(), "\ue8d6", 34, SOLUK)
        x, w = cover.right() + 22, b.width() - 140
        if not m:
            self.yazi(QRectF(x, b.y() + 26, w, 24), tr("Çalan bir şey yok"), 16, BEYAZ, KALIN, SOLA)
            self.dugme(QRectF(x, b.y() + 62, 150, 34), tr("Spotify'ı aç"), "spot", lambda: self._cekil(self.host.isler.spotify), ana=True)
            return
        self.yazi(QRectF(x, b.y() + 2, w - 30, 26), m["ad"], 17, BEYAZ, KALIN, SOLA, kucul=False)
        self.yazi(QRectF(x, b.y() + 28, w - 30, 20), m["kisi"], 13, SOLUK, ORTA_, SOLA, kucul=False)
        if m["caliyor"]:
            self._dalga(b.right() - 18, b.y() + 18)
        if m.get("sure", 0) > 1:
            place = m["konum"] + (max(0, time.time() - m["an"]) if m["caliyor"] else 0)
            place = min(place, m["sure"])
            self.cubuk(QRectF(x, b.y() + 58, w, 5), place / m["sure"], yuzey.vurgu())
            self.yazi(QRectF(x, b.y() + 65, 60, 16), kayit.sure_yaz(place), 10.5, SOLUK, KALIN, SOLA)
            self.yazi(QRectF(b.right() - 60, b.y() + 65, 60, 16), kayit.sure_yaz(m["sure"]), 10.5, SOLUK, KALIN, SAGA)
        mid = x + w / 2
        for dx, glyph, name, r in ((-56, "\ue892", "try_skip_previous_async", 17), (0, "\ue769" if m["caliyor"] else "\ue768", "try_toggle_play_pause_async", 22), (56, "\ue893", "try_skip_next_async", 17)):
            self.daire(mid + dx, b.y() + 104, r, glyph, name, lambda n=name: self.ada.veri.yap("komut", lambda: sistem.muzik_komut(n), "muzik"), acik=r > 20)

    def _takvim(self, b):
        today = date.today()
        self.yazi(QRectF(b.x(), b.y(), 220, 26), f"{AYLAR[self.ay.month - 1]} {self.ay.year}", 16, BEYAZ, KALIN, SOLA)
        side = b.right() - 190
        self.daire(side - 62, b.y() + 13, 13, "\ue76b", "ay-", lambda: self._ay(-1), boy=11)
        self.daire(side - 30, b.y() + 13, 13, "\ue76c", "ay+", lambda: self._ay(1), boy=11)
        step, first = (side - 16 - b.x()) / 7, 6 if KOD == "en" else 0
        items = self.host.isler.reminders.items
        marked = {date.fromtimestamp(r["zaman"]) for r in items}
        for i in range(7):
            self.yazi(QRectF(b.x() + i * step, b.y() + 34, step, 18), GUNLER[(i + first) % 7], 11, SOLUK, KALIN)
        for row, week in enumerate(calendar.Calendar(first).monthdatescalendar(self.ay.year, self.ay.month)):
            for i, day in enumerate(week):
                cx, cy = b.x() + (i + 0.5) * step, b.y() + 68 + row * 30
                if day == today:
                    self.p.setPen(Qt.PenStyle.NoPen)
                    self.p.setBrush(yuzey.vurgu())
                    self.p.drawEllipse(QPointF(cx, cy), 13, 13)
                self.yazi(QRectF(cx - 15, cy - 12, 30, 24), day.day, 12.5, yuzey.AK if day == today else BEYAZ if day.month == self.ay.month else QColor(255, 255, 255, 90), KALIN)
                if day in marked:
                    self.p.setPen(Qt.PenStyle.NoPen)
                    self.p.setBrush(QColor("#FFB020"))
                    self.p.drawEllipse(QPointF(cx, cy + 12), 2.4, 2.4)
        self.yazi(QRectF(side, b.y(), 190, 26), tr("Hatırlatıcılar"), 13, BEYAZ, KALIN, SOLA)
        y = b.y() + 32
        for item in items[:4]:
            self.kutu(QRectF(side, y, 190, 40), QColor(255, 255, 255, 16), 10)
            self.yazi(QRectF(side + 10, y + 3, 172, 18), item["metin"], 12, BEYAZ, KALIN, SOLA, kucul=False)
            self.yazi(QRectF(side + 10, y + 20, 172, 16), notlar.when_text(item["zaman"], item["tekrar"]), 10.5, SOLUK, ORTA_, SOLA)
            y += 45
        if not items:
            self.yazi(QRectF(side, y, 190, 24), tr("Hatırlatıcı yok"), 12, SOLUK, ORTA_, SOLA)
        self.dugme(QRectF(side, b.y() + 216, 190, 32), tr("Hatırlatıcı ekle"), "hat", lambda: self._cekil(self.host.isler.reminder_open), ana=True)

    def _ay(self, step):
        month = self.ay.year * 12 + self.ay.month - 1 + step
        self.ay = date(month // 12, month % 12 + 1, 1)

    def _odak(self, b):
        isler, left = self.host.isler, self.host.isler.check_left()
        total = getattr(isler, "timer_len", 0) * 60
        c = QPointF(b.x() + 58, b.y() + 58)
        part = 1 - (isler.timer_end - time.time()) / total if left and total else 0
        self.p.setBrush(Qt.BrushStyle.NoBrush)
        self.p.setPen(cam.QPen(self.ton(QColor(255, 255, 255, 40)), 7))
        self.p.drawEllipse(c, 50, 50)
        if left:
            self.p.setPen(cam.QPen(yuzey.vurgu(), 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            self.p.drawArc(QRectF(c.x() - 50, c.y() - 50, 100, 100), 90 * 16, -int(360 * 16 * part))
        self.yazi(QRectF(c.x() - 42, c.y() - 16, 84, 32), left or "25:00", 20, BEYAZ, KALIN)
        x, w = b.x() + 136, b.width() - 136
        self.yazi(QRectF(x, b.y(), w, 26), isler.timer_name if left else tr("Odaklan, sonra mola ver"), 16, BEYAZ, KALIN, SOLA)
        size = (w - 30) / 4
        for i, (minutes, name) in enumerate(((25, tr("Odak")), (50, tr("Odak")), (5, tr("Mola")), (15, tr("Mola")))):
            self.dugme(
                QRectF(x + i * (size + 10), b.y() + 38, size, 34), tr("{0} dk", minutes), f"o{minutes}",
                lambda m=minutes, n=name: isler._start_timer(m, n), ana=name == tr("Odak"), renk="#FF6A4D",
            )
            self.yazi(QRectF(x + i * (size + 10), b.y() + 72, size, 18), name, 10.5, SOLUK)
        if left:
            self.dugme(QRectF(x, b.y() + 94, 130, 30), tr("Durdur"), "dur", isler.timer_stop)

    def _raf(self, b):
        files = [f for f in self.host.files if os.path.exists(f)]
        if not files:
            self.kutu(QRectF(b.x(), b.y(), b.width(), 112), QColor(255, 255, 255, 30 if self.suruklenen else 12), 16, QColor(255, 255, 255, 60))
            self.simge(b.center().x(), b.y() + 40, "\ue896", 24, SOLUK)
            self.yazi(QRectF(b.x(), b.y() + 62, b.width(), 24), tr("Dosyaları buraya bırak, sonra istediğin yere sürükle"), 13, SOLUK)
        step = 90
        for i, path in enumerate(files[:6]):
            r = QRectF(b.x() + i * step, b.y(), 82, 112)
            hot = self.alan(r, "f" + path, lambda f=path: islem.launch(f), surukle=lambda f=path: self._tasi([f]), ipucu=Path(path).name)
            self.kutu(r, QColor(255, 255, 255, 36 if hot else 14), 14)
            icon = dosya_resmi(path)
            self.p.drawPixmap(QRectF(r.center().x() - 24, r.y() + 14, 48, 48), icon, QRectF(icon.rect()))
            self.yazi(r.adjusted(6, 70, -6, -8), Path(path).name, 10.5, BEYAZ, ORTA_, kucul=False)
            if hot or self.ustunde == "x" + path:
                self.daire(r.right() - 11, r.y() + 11, 9, "\ue711", "x" + path, lambda f=path: self._at(f), boy=8)
        y, w = b.y() + 126, (b.width() - 30) / 4
        more = len(files) - 6
        self.dugme(QRectF(b.x(), y, w, 34), tr("Dosya ekle"), "r1", self._sec, ana=not files)
        if files:
            self.dugme(QRectF(b.x() + w + 10, y, w, 34), tr("Dönüştür"), "r2", lambda: self._cekil(lambda: self.host.add_files([])), ana=True)
            self.dugme(QRectF(b.x() + 2 * (w + 10), y, w, 34), tr("Telefona"), "r3", lambda: self._telefon_ac(files))
            self.dugme(QRectF(b.x() + 3 * (w + 10), y, w, 34), tr("Boşalt (+{0})", more) if more > 0 else tr("Boşalt"), "r4", self._bosalt)

    def _sec(self):
        paths, _kind = QFileDialog.getOpenFileNames(None, tr("Dosya seç"), self.host.isler.last_dir, islem.TUM)
        self.ekle(paths)

    def _at(self, path):
        self.host.files.remove(path)
        self.host.files_changed()

    def _bosalt(self):
        self.host.files.clear()
        self.host.files_changed()

    def _tasi(self, paths):
        """Raftan başka programa sürükleme; dosyanın kendisi yerinde kalır."""
        drag, mime = QDrag(self), QMimeData()
        mime.setUrls([QUrl.fromLocalFile(f) for f in paths])
        drag.setMimeData(mime)
        drag.setPixmap(dosya_resmi(paths[0]))
        drag.exec(Qt.DropAction.CopyAction)

    def _telefon_ac(self, files=()):
        phone = self.ada.telefon
        self.git("telefon")
        if not phone.sunucu:
            phone.dosyalar = []
            self._guvenli(phone.ac)
        phone.dosyalar += [f for f in files if os.path.isfile(f) and f not in phone.dosyalar]

    def _telefon(self, b):
        phone = self.ada.telefon
        if not phone.sunucu:
            self.simge(b.x() + 60, b.y() + 78, "\ue8ea", 64, SOLUK)
            x, w = b.x() + 140, b.width() - 140
            self.yazi(QRectF(x, b.y() + 14, w, 26), tr("Telefonla dosya ve metin paylaş"), 16, BEYAZ, KALIN, SOLA)
            self.yazi(QRectF(x, b.y() + 42, w, 20), tr("Telefon aynı Wi-Fi'da olsun, kamerayla kodu okut."), 12, SOLUK, ORTA_, SOLA)
            self.yazi(QRectF(x, b.y() + 62, w, 20), tr("İnternete bir şey gitmez, kapatınca adres geçersiz olur."), 12, SOLUK, ORTA_, SOLA)
            self.dugme(QRectF(x, b.y() + 98, 160, 36), tr("QR kodu aç"), "qr", self._telefon_ac, ana=True)
            return
        if self.qr_of != phone.url:
            self.qr_of, self.qr = phone.url, qr_resmi(phone.url)
        box = QRectF(b.x(), b.y(), 168, 168)
        self.kutu(box, yuzey.AK, 16)
        self.p.save()
        self.p.setRenderHint(self.p.RenderHint.SmoothPixmapTransform, False)
        self.p.drawPixmap(box.adjusted(8, 8, -8, -8), self.qr, QRectF(self.qr.rect()))
        self.p.restore()
        hot = self.alan(QRectF(b.x(), b.y() + 174, 168, 22), "ip", lambda: self._guvenli(phone.siradaki_adres), ipucu=tr("Açılmıyorsa tıkla: başka ağ adresini dene"))
        self.yazi(QRectF(b.x(), b.y() + 174, 168, 22), phone.adres + "  ⟳", 11.5, BEYAZ if hot else SOLUK, KALIN)
        x, w = b.x() + 190, b.width() - 190
        self.yazi(QRectF(x, b.y(), w, 24), tr("Telefon bağlandı") if phone.bagli else tr("Kodu telefonla okut"), 15, QColor("#34C779") if phone.bagli else BEYAZ, KALIN, SOLA)
        half = (w - 10) / 2
        self.dugme(QRectF(x, b.y() + 34, half, 34), tr("Dosya ekle"), "t1", self._telefon_sec, ana=True)
        self.dugme(QRectF(x + half + 10, b.y() + 34, half, 34), tr("Panoyu gönder"), "t2", self._pano)
        lines = [(tr("Gönderilen"), Path(f).name) for f in phone.dosyalar[-4:]] + [(tr("Gelen"), Path(f).name) for f in phone.gelen[-4:]]
        y = b.y() + 78
        for kind, name in lines[-4:]:
            self.yazi(QRectF(x, y, 74, 20), kind, 11, SOLUK, KALIN, SOLA)
            self.yazi(QRectF(x + 78, y, w - 78, 20), name, 12, BEYAZ, ORTA_, SOLA, kucul=False)
            y += 21
        if not lines:
            self.yazi(QRectF(x, y, w, 20), tr("Henüz aktarılan bir şey yok."), 12, SOLUK, ORTA_, SOLA)
        self.dugme(QRectF(x, b.y() + 164, half, 32), tr("Bağlantıyı kapat"), "t3", phone.kapat)

    def _telefon_sec(self):
        paths, _kind = QFileDialog.getOpenFileNames(None, tr("Dosya seç"), self.host.isler.last_dir, islem.TUM)
        self.ada.telefon.dosyalar += [f for f in paths if f not in self.ada.telefon.dosyalar]

    def _pano(self):
        text = QApplication.clipboard().text()
        self.ada.telefon.pano = text
        self.host.toast.say(tr("Metin telefonda görünüyor.") if text else tr("Panoda metin yok. Önce bir yazı kopyala."))

    def _ayar(self, b):
        a, ada = self.ada.ayar, self.ada
        w, gap = (b.width() - 20) / 3, 10
        rows = [
            ("\ue8fc", tr("Başlat çubuğu"), tr("Ada") if a["baslat"] else tr("Orijinal"), ada.baslat_degis, a["baslat"]),
            ("\ue90e", tr("Alt çubuk"), DOK[a["dok"]], lambda: ada.degis("dok", sirada(DOK, a["dok"])), a["dok"] != "kapali"),
            ("\ue78b", tr("Çentik"), CENTIK[a["centik"]], lambda: ada.degis("centik", sirada(CENTIK, a["centik"])), False),
            ("\ue793", tr("Mevsim"), mevsim.TURLER.get(a["mevsim"], ""), lambda: ada.degis("mevsim", sirada(mevsim.TURLER, a["mevsim"])), False),
            ("\ue707", tr("Şehir"), a["sehir"].get("ad") or tr("Seçilmedi"), ada.sehir_sor, False),
            ("\ue771", tr("Renk"), cam.RENKLER[cam.AYAR["renk"]][0], lambda: self.host.ayar_bas("a_renk"), False),
            ("\ue767", tr("Kayıtta ses"), tr("Açık#durum") if a["kayit_ses"] else tr("Kapalı"), lambda: ada.degis("kayit_ses", not a["kayit_ses"]), a["kayit_ses"]),
            ("\ue720", tr("Kayıtta mikrofon"), tr("Açık#durum") if a["kayit_mik"] else tr("Kapalı"), lambda: ada.degis("kayit_mik", not a["kayit_mik"]), a["kayit_mik"]),
            ("\ue7e8", tr("Ada'yı kapat"), tr("Toolbox kalır"), lambda: QTimer.singleShot(0, ada.ac_kapa), False),
        ]
        for i, (glyph, name, value, fn, on) in enumerate(rows):
            r = QRectF(b.x() + (i % 3) * (w + gap), b.y() + (i // 3) * 60, w, 52)
            self.karo(r, glyph, name, value, f"a{i}", fn, on)
        y = b.y() + 188
        self.yazi(QRectF(b.x(), y, b.width(), 20), tr("Masaüstü kartları"), 12.5, SOLUK, KALIN, SOLA)
        size = (b.width() - 30) / 4
        for i, (name, title) in enumerate(KARTLAR.items()):
            on = a["kartlar"].get(name, {}).get("acik")
            r = QRectF(b.x() + i * (size + 10), y + 26, size, 36)
            hot = self.alan(r, "kart" + name, lambda n=name: ada.kart_degis(n))
            self.kutu(r, BEYAZ if on else QColor(255, 255, 255, 40 if hot else 20), 11)
            self.yazi(r.adjusted(6, 0, -6, 0), title, 12.5, yuzey.TERS if on else BEYAZ, KALIN)


ORTA_ = yuzey.ORTA
_resimler: dict = {}


def dosya_resmi(path: str) -> QPixmap:
    """Görselin kendisi, değilse Windows'taki simgesi."""
    if path not in _resimler:
        image = QImage()
        if Path(path).suffix.lower() in islem.IMAGE_EXT and os.path.getsize(path) < 25_000_000:
            image = QImage(path)
        if image.isNull():
            from dok import exe_simgesi

            _resimler[path] = exe_simgesi(path)
        else:
            _resimler[path] = QPixmap.fromImage(image.scaled(96, 96, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
    return _resimler[path]


def qr_resmi(text: str) -> QPixmap:
    import qrcode

    out = io.BytesIO()
    qrcode.make(text, box_size=4, border=1).save(out, "PNG")
    pixmap = QPixmap()
    pixmap.loadFromData(out.getvalue())
    return pixmap


def kayit_suruyor(host):
    """Süren kayıt nesnesi ya da None."""
    return getattr(host.isler, "kayit", None)
