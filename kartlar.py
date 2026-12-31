"""Masaüstünde duran küçük kartlar: saat, hava, sistem, odak."""

from __future__ import annotations

import time
from datetime import datetime

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication

import ada as ana
import cam
import islem
import yuzey
from dil import tr
from yuzey import BEYAZ, KALIN, ORTA, SAGA, SOLA, SOLUK, Yuzey

BOYLAR = {"saat": (264, 132), "hava": (264, 132), "sistem": (264, 160), "odak": (264, 142)}
GUNLER = tr("Pazartesi Salı Çarşamba Perşembe Cuma Cumartesi Pazar").split()


class Kart(Yuzey):
    def __init__(self, ada, ad):
        self.ayar = ada.ayar["kartlar"][ad]
        super().__init__(self._katman())
        self.ada, self.ad = ada, ad
        self.setFixedSize(*BOYLAR[ad])
        self.tut = None
        self.icinde = False
        area = QGuiApplication.primaryScreen().availableGeometry()
        spot = self.ayar.get("yer")
        order = list(BOYLAR).index(ad)
        place = QPoint(*spot) if spot else QPoint(area.left() + 24, area.top() + 24 + order * 160)
        # Çıkarılmış ekranda kalan kart görünür yere döner.
        if not any(s.availableGeometry().intersects(QRect(place, self.size())) for s in QGuiApplication.screens()):
            place = QPoint(area.left() + 24, area.top() + 24 + order * 160)
        self.move(place)
        self.tazele = QTimer(self, interval=250, timeout=self._cam)
        self.tazele.start()

    def _cam(self):
        """Duvar kâğıdı seyrek değişir; kart taşınırken cam peşinden sık yenilenir."""
        if self.ada.oyun:
            return
        # İki ayrı şeyin de her seferinde çalışması için | kullanılır.
        if self.cam_tazele(time.monotonic(), self.tut is not None) | self.tema.t.step(self.tazele.interval() / 1000):
            self.update()

    def bitir(self):
        self.tazele.stop()
        self.arka.stop()

    def _katman(self):
        return Qt.WindowType.WindowStaysOnTopHint if self.ayar.get("ustte") else Qt.WindowType.WindowStaysOnBottomHint

    def _degis(self, key):
        self.ayar[key] = not self.ayar.get(key)
        self.ada.kaydet()
        if key == "ustte":
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, bool(self.ayar[key]))
            self.setWindowFlag(Qt.WindowType.WindowStaysOnBottomHint, not self.ayar[key])
            self.show()

    def enterEvent(self, _event):
        self.icinde = True
        self.update()

    def leaveEvent(self, event):
        self.icinde = False
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        if event.button() == Qt.MouseButton.LeftButton and not self.kayan and not self.ayar.get("kilit"):
            self.tut = event.globalPosition().toPoint() - self.pos()
            self.tazele.setInterval(33)

    def mouseMoveEvent(self, event):
        if self.tut is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self.tut)
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.tut is not None:
            self.tut = None
            self.tazele.setInterval(250)
            self.ayar["yer"] = [self.x(), self.y()]
            self.ada.kaydet()
        super().mouseReleaseEvent(event)

    def ciz(self, p):
        if self.ada.veri is None:
            return
        r = QRectF(self.rect()).adjusted(8, 8, -8, -8)
        self.cam_ciz(cam.rounded(r, 22), r, self.tut is not None, 0.0)
        b = r.adjusted(18, 12, -18, -12)
        self.yazi(QRectF(b.x(), b.y(), 120, 18), ana.KARTLAR[self.ad], 11.5, SOLUK, KALIN, SOLA)
        if self.icinde:
            for i, (key, glyph, tip, fn, on) in enumerate((
                ("kapat", "\ue711", tr("Kapat"), lambda: self.ada.kart_degis(self.ad), False),
                ("ustte", "\ue718", tr("Üstte tut"), lambda: self._degis("ustte"), self.ayar.get("ustte")),
                ("kilit", "\ue72e", tr("Yerini kilitle"), lambda: self._degis("kilit"), self.ayar.get("kilit")),
            )):
                self.daire(b.right() - 9 - i * 25, b.y() + 9, 10, glyph, key, fn, acik=bool(on), ipucu=tip, boy=10)
        getattr(self, "_" + self.ad)(b)

    def _saat(self, b):
        now = datetime.now()
        self.yazi(QRectF(b.x(), b.y() + 18, b.width(), 50), now.strftime("%H:%M"), 42, BEYAZ, KALIN, SOLA)
        self.yazi(QRectF(b.x(), b.y() + 70, b.width(), 20), f"{now.day} {ana.AYLAR[now.month - 1]} {GUNLER[now.weekday()]}", 13, SOLUK, ORTA, SOLA)

    def _hava(self, b):
        h, place = self.ada.veri.hava, self.ada.ayar["sehir"].get("ad")
        if not h:
            self.alan(QRectF(b.x(), b.y() + 22, b.width(), 70), "sec", self.ada.sehir_sor)
            self.yazi(QRectF(b.x(), b.y() + 34, b.width(), 30), tr("Hava bekleniyor…") if place else tr("Şehir seçmek için tıkla"), 14, BEYAZ, KALIN, SOLA)
            return
        self.yazi(QRectF(b.x(), b.y() + 18, 110, 50), f"{h['derece']}°", 40, BEYAZ, KALIN, SOLA)
        yuzey.hava_ciz(self.p, b.right() - 24, b.y() + 46, 38, h["simge"], self.bulut())
        self.yazi(QRectF(b.x(), b.y() + 70, b.width() - 80, 20), f"{place} · {h['yazi']}", 12.5, SOLUK, ORTA, SOLA)
        self.yazi(QRectF(b.right() - 76, b.y() + 70, 76, 20), f"{h['alt']}° / {h['ust']}°", 12, SOLUK, KALIN, SAGA)

    def _sistem(self, b):
        v = self.ada.veri
        for i, (name, value, color) in enumerate(((tr("İşlemci"), v.cpu, "#4C8DFF"), (tr("Bellek"), v.ram, "#A06BFF"))):
            y = b.y() + 26 + i * 34
            self.yazi(QRectF(b.x(), y, 120, 18), name, 12.5, BEYAZ, KALIN, SOLA)
            self.yazi(QRectF(b.right() - 60, y, 60, 18), tr("%{0}", value), 12.5, BEYAZ, KALIN, SAGA)
            self.cubuk(QRectF(b.x(), y + 20, b.width(), 6), value / 100, QColor(color))
        third = b.width() / 3
        for i, text in enumerate((islem.fmt_size(v.bos), "↓ " + islem.fmt_size(int(v.inen)), "↑ " + islem.fmt_size(int(v.giden)))):
            self.yazi(QRectF(b.x() + i * third, b.y() + 100, third, 20), text, 11, SOLUK, KALIN, (SOLA, yuzey.ORTALA, SAGA)[i])

    def _odak(self, b):
        isler = self.ada.host.isler
        left = isler.check_left()
        self.yazi(QRectF(b.x(), b.y() + 20, b.width(), 40), left or "25:00", 34, BEYAZ, KALIN, SOLA)
        if left:
            self.dugme(QRectF(b.x(), b.y() + 68, b.width(), 32), tr("Durdur"), "dur", isler.timer_stop)
            return
        size = (b.width() - 16) / 3
        for i, minutes in enumerate((25, 5, 15)):
            name = tr("Odak") if minutes == 25 else tr("Mola")
            self.dugme(QRectF(b.x() + i * (size + 8), b.y() + 68, size, 32), tr("{0} dk", minutes), str(minutes), lambda m=minutes, n=name: isler._start_timer(m, n), ana=minutes == 25)
