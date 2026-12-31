"""Ada'nın çentik, alt çubuk ve kartlarının ortak zemini: Toolbox'ın sıvı camı ve tıklanan alanlar."""

from __future__ import annotations

import ctypes
import math
import os
from ctypes import wintypes

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QToolTip, QWidget

import cam

BEYAZ = QColor(255, 255, 255)  # Yazı rengi: açık camda kendiliğinden koyuya döner (ton).
TERS = QColor(1, 1, 1)  # Seçili düğmenin üstündeki yazı; BEYAZ'ın karşıtı.
AK = QColor(254, 254, 254)  # Renkli düğmede, camdan bağımsız hep beyaz.
SOLUK = QColor(255, 255, 255, 185)
KIRMIZI = QColor("#FF4558")
KALIN, ORTA = QFont.Weight.DemiBold, QFont.Weight.Medium
ORTALA = Qt.AlignmentFlag.AlignCenter
SOLA = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
SAGA = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight

user32 = ctypes.WinDLL("user32")
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]


def vurgu() -> QColor:
    return QColor(cam.RENKLER[cam.AYAR["renk"]][1] or "#3D8BFF")


def sinif(hwnd) -> str:
    name = ctypes.create_unicode_buffer(80)
    user32.GetClassNameW(hwnd, name, 80)
    return name.value


KABUK = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "XamlExplorerHostIslandWindow"}


def ondeki() -> QRectF | None:
    """Öndeki pencerenin ana ekrandaki yeri (Qt ölçüsüyle); masaüstü ve Toolbox sayılmaz."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd or sinif(hwnd) in KABUK:
        return None
    pid, r = wintypes.DWORD(), wintypes.RECT()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if pid.value == os.getpid() or not user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return None
    k = QGuiApplication.primaryScreen().devicePixelRatio()
    return QRectF(r.left / k, r.top / k, (r.right - r.left) / k, (r.bottom - r.top) / k)


class Yuzey(QWidget):
    """Çizerken alan() ile tıklanacak yerler bildirilir; fare işini bu sınıf yapar."""

    def __init__(self, flags=Qt.WindowType.WindowStaysOnTopHint, odak=False):
        super().__init__(None)
        flags |= Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.NoDropShadowWindowHint
        if not odak:
            flags |= Qt.WindowType.WindowDoesNotAcceptFocus
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setMouseTracking(True)
        self.alanlar = []
        self.ustunde = None
        self.kayan = None
        self.p = None
        self.arka, self.tema, self.cam_kare = cam.Backdrop(), cam.Theme(), {}
        self.son_alim = 0.0

    # --- Cam ---------------------------------------------------------------------------

    def showEvent(self, event):
        super().showEvent(event)
        self.cekimde(cam.AYAR["gorunur"])

    def cekimde(self, gorunur):
        """Çekimde görünmeyen pencere kendi camında da görünmez."""
        cam.exclude_from_capture(self, not gorunur)

    def cam_tazele(self, now, etkin, bolge=None) -> bool:
        """Arkadaki ekranı arka planda aldırır; yeni görüntü geldiyse True."""
        changed = self.arka.poll()
        if changed or now - self.son_alim > 1:
            self.tema.follow(self.arka.light_in(bolge or QRectF(self.rect())))
        # Çekimde görünürken pencere kendini de alırdı; o zaman yalnız gizliyken bakılır.
        if cam.AYAR["gorunur"] and self.isVisible() and not self.arka.soft.isNull():
            return changed
        wait = (0.2 if self.arka.still else 0.08) if etkin else (0.6 if self.arka.still else 0.25)
        if now - self.son_alim > wait:
            self.son_alim = now
            self.arka.request(self.geometry())
        return changed

    def cam_ciz(self, path, box, hizli=False, ek=0.1):
        ek += 0.3 if cam.AYAR["gorunur"] else 0
        cam.draw_glass(self.p, [((round(box.x(), 1), round(box.y(), 1), round(box.width(), 1), round(box.height(), 1)), path, box)], self.arka, self.tema, ek, self.cam_kare, hizli)

    def ton(self, color) -> QColor:
        """Beyazı camın yazı rengine çevirir: açık camda koyu, koyu camda beyaz."""
        rgb = color.rgb() & 0xFFFFFF
        if rgb == 0xFFFFFF:
            return cam.with_alpha(self.tema.text, color.alphaF())
        if rgb == 0x010101:
            return cam.mix(QColor(14, 16, 24), QColor(255, 255, 255), self.tema.t.x)
        return color

    def bulut(self) -> QColor:
        return cam.mix(BEYAZ, QColor("#7C8BA6"), self.tema.t.x)

    # --- Alanlar ve fare --------------------------------------------------------------

    def alan(self, rect, key, tikla=None, kaydir=None, sag=None, ipucu="", surukle=None):
        """Alanı kaydeder; fare üstündeyse True döner."""
        self.alanlar.append((QRectF(rect), key, tikla, kaydir, sag, ipucu, surukle))
        return self.ustunde == key

    def bul(self, pos):
        for item in reversed(self.alanlar):
            if item[0].contains(pos):
                return item
        return None

    def mouseMoveEvent(self, event):
        pos = event.position()
        if self.kayan and event.buttons() & Qt.MouseButton.LeftButton:
            rect, _key, _tikla, kaydir, _sag, _ipucu, surukle = self.kayan
            if kaydir:
                kaydir(max(0.0, min(1.0, (pos.x() - rect.x()) / rect.width())))
            elif surukle and (pos - self.basilan).manhattanLength() > 12:
                self.kayan = None
                surukle()
            self.update()
            return
        hit = self.bul(pos)
        key = hit[1] if hit else None
        if key != self.ustunde:
            self.ustunde = key
            self.setCursor(Qt.CursorShape.PointingHandCursor if hit and (hit[2] or hit[3]) else Qt.CursorShape.ArrowCursor)
            if hit and hit[5]:
                QToolTip.showText(event.globalPosition().toPoint(), hit[5], self)
            else:
                QToolTip.hideText()
            self.update()

    def leaveEvent(self, _event):
        self.ustunde = None
        self.update()

    def mousePressEvent(self, event):
        hit = self.bul(event.position())
        if event.button() == Qt.MouseButton.RightButton:
            if hit and hit[4]:
                hit[4]()
            return
        self.kayan, self.basilan = hit, event.position()
        if hit and hit[3]:
            hit[3](max(0.0, min(1.0, (event.position().x() - hit[0].x()) / hit[0].width())))
            self.update()

    def mouseReleaseEvent(self, event):
        hit, self.kayan = self.kayan, None
        if event.button() == Qt.MouseButton.LeftButton and hit and hit[2] and hit[0].contains(event.position()):
            hit[2]()
            self.update()

    # --- Çizim parçaları ------------------------------------------------------------------

    def ciz(self, p: QPainter) -> None:
        raise NotImplementedError

    def paintEvent(self, _event):
        self.alanlar = []
        self.p = p = QPainter(self)
        try:
            p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
            self.ciz(p)
        finally:
            # Kalem açık kalırsa Qt uygulamayı düşürür; çizimde hata olsa da kapanır.
            p.end()
            self.p = None

    def yazi(self, rect, text, size=12, color=BEYAZ, weight=ORTA, flags=ORTALA, kucul=True):
        """Sığmazsa önce küçülür, yine sığmazsa üç noktayla kesilir."""
        p, rect = self.p, QRectF(rect)
        text = str(text).replace("\u00ad", "")
        while True:
            font = cam.text_font(size, weight)
            wide = QFontMetricsF(font).horizontalAdvance(text)
            if wide <= rect.width() or not kucul or size <= 9.5:
                break
            size -= 0.5
        p.setFont(font)
        cam.draw_text(p, rect, flags, QFontMetricsF(font).elidedText(text, Qt.TextElideMode.ElideRight, rect.width() + 1), self.ton(color))

    def simge(self, x, y, glyph, size=16, color=BEYAZ):
        self.p.setFont(cam.icon_font(size) if len(glyph) == 1 and ord(glyph) >= 0xE000 else cam.text_font(size * 0.8, KALIN))
        cam.draw_text(self.p, QRectF(x - 40, y - 30, 80, 60), ORTALA, glyph, self.ton(color))

    def kutu(self, rect, color, radius=12, cizgi=None):
        self.p.setPen(QPen(self.ton(cizgi), 1) if cizgi else Qt.PenStyle.NoPen)
        self.p.setBrush(self.ton(color))
        self.p.drawRoundedRect(QRectF(rect), radius, radius)

    def daire(self, x, y, r, glyph, key, tikla, acik=False, ipucu="", renk=None, boy=None):
        hot = self.alan(QRectF(x - r, y - r, 2 * r, 2 * r), key, tikla, ipucu=ipucu)
        if renk:
            back, ink = cam.mix(QColor(renk), AK, 0.14 if hot else 0), AK
        elif acik:
            back, ink = BEYAZ, TERS
        else:
            back, ink = QColor(255, 255, 255, 46 if hot else 22), BEYAZ
        self.p.setPen(Qt.PenStyle.NoPen)
        self.p.setBrush(self.ton(back))
        self.p.drawEllipse(QPointF(x, y), r, r)
        self.simge(x, y, glyph, boy or r * 0.9, ink)

    def karo(self, rect, glyph, ad, alt, key, tikla, acik=False, renk=None, sag=None, ipucu=""):
        """Simge + iki satır yazılı büyük düğme."""
        r = QRectF(rect)
        hot = self.alan(r, key, tikla, sag=sag, ipucu=ipucu)
        if renk:
            back, ink = cam.mix(QColor(renk), AK, 0.1 if hot else 0), AK
        elif acik:
            back, ink = QColor(255, 255, 255, 255 if hot else 238), TERS
        else:
            back, ink = QColor(255, 255, 255, 34 if hot else 17), BEYAZ
        self.kutu(r, back, 14, QColor(255, 255, 255, 26))
        self.simge(r.x() + 25, r.center().y(), glyph, 18, ink)
        self.yazi(QRectF(r.x() + 46, r.y() + 7, r.width() - 54, 20), ad, 13, ink, KALIN, SOLA)
        self.yazi(QRectF(r.x() + 46, r.y() + 26, r.width() - 54, 18), alt, 11, cam.with_alpha(ink, 0.8), ORTA, SOLA)

    def dugme(self, rect, text, key, tikla, ana=False, renk=None, glyph=""):
        r = QRectF(rect)
        hot = self.alan(r, key, tikla)
        color = QColor(renk) if renk else vurgu()
        self.kutu(r, cam.mix(color, AK, 0.14 if hot else 0) if ana else QColor(255, 255, 255, 44 if hot else 24), 11)
        if glyph:
            self.simge(r.x() + 18, r.center().y(), glyph, 13)
            r.adjust(22, 0, 0, 0)
        self.yazi(r.adjusted(8, 0, -8, 0), text, 12.5, AK if ana else BEYAZ, KALIN)

    def kaydirac(self, rect, value, key, fn, renk=BEYAZ):
        r = QRectF(rect)
        hot = self.alan(r, key, kaydir=fn)
        line = QRectF(r.x(), r.center().y() - 3.5, r.width(), 7)
        self.kutu(line, QColor(255, 255, 255, 36), 3.5)
        if value > 0:
            self.kutu(QRectF(line.x(), line.y(), max(7, line.width() * value), 7), renk, 3.5)
        if hot or (self.kayan and self.kayan[1] == key):
            self.p.setBrush(self.ton(BEYAZ))
            self.p.drawEllipse(QPointF(line.x() + line.width() * value, r.center().y()), 7, 7)

    def cubuk(self, rect, value, renk):
        r = QRectF(rect)
        self.kutu(r, QColor(255, 255, 255, 30), r.height() / 2)
        if value > 0:
            self.kutu(QRectF(r.x(), r.y(), max(r.height(), r.width() * min(1, value)), r.height()), renk, r.height() / 2)


def hava_ciz(p: QPainter, x, y, size, kind, color=None):
    """Hava işaretleri: gunes, ay, parcali, bulut, sis, yagmur, kar, firtina."""
    p.save()
    p.translate(x, y)
    p.scale(size / 24, size / 24)
    none, ink, gold = Qt.PenStyle.NoPen, QColor(color or BEYAZ), QColor("#FFC94D")

    def line(c, width=2.0):
        p.setPen(QPen(c, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))

    if kind in ("gunes", "parcali"):
        cx, cy, r = (0, 0, 5) if kind == "gunes" else (4, -4, 4)
        line(gold)
        for i in range(8):
            a = math.radians(i * 45)
            p.drawLine(QPointF(cx + (r + 2.6) * math.cos(a), cy + (r + 2.6) * math.sin(a)), QPointF(cx + (r + 5) * math.cos(a), cy + (r + 5) * math.sin(a)))
        p.setPen(none)
        p.setBrush(gold)
        p.drawEllipse(QPointF(cx, cy), r, r)
    if kind == "ay":
        moon, bite = QPainterPath(), QPainterPath()
        moon.addEllipse(QPointF(0, 0), 8.5, 8.5)
        bite.addEllipse(QPointF(4.5, -3), 7.5, 7.5)
        p.fillPath(moon.subtracted(bite), QColor("#D9E2FF"))
    if kind not in ("gunes", "ay"):
        up = 0 if kind in ("bulut", "parcali") else -3
        cloud = QPainterPath()
        cloud.setFillRule(Qt.FillRule.WindingFill)
        cloud.addEllipse(QPointF(-4.5, 2 + up), 4.8, 4.8)
        cloud.addEllipse(QPointF(1.5, -1 + up), 6, 6)
        cloud.addEllipse(QPointF(6.5, 2.8 + up), 4, 4)
        cloud.addRect(QRectF(-4.5, 2 + up, 11, 4.8))
        p.fillPath(cloud, ink)
        if kind == "yagmur":
            line(QColor("#63B3FF"))
            for dx in (-4, 1, 6):
                p.drawLine(QPointF(dx, 7), QPointF(dx - 1.6, 11))
        elif kind == "kar":
            p.setPen(none)
            p.setBrush(QColor("#BFE3FF"))
            for dx, dy in ((-4, 8), (1, 10.5), (6, 8)):
                p.drawEllipse(QPointF(dx, dy), 1.5, 1.5)
        elif kind == "sis":
            line(cam.with_alpha(ink, 0.7), 1.7)
            for dy in (7, 10.4):
                p.drawLine(QPointF(-7, dy), QPointF(8, dy))
        elif kind == "firtina":
            line(gold)
            p.drawPolyline([QPointF(2, 5), QPointF(-1.5, 8.6), QPointF(2, 8.6), QPointF(-1, 12.5)])
    p.restore()


def pencere_ciz(p: QPainter, x, y, size, color):
    """Başlat düğmesi: dört kare."""
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    k, g = size * 0.44, size * 0.06
    for sx in (-1, 1):
        for sy in (-1, 1):
            p.drawRoundedRect(QRectF(x + (g if sx > 0 else -g - k), y + (g if sy > 0 else -g - k), k, k), k * 0.2, k * 0.2)


def centik_yolu(x, w, h, r=18, omuz=10, y=0.0) -> QPainterPath:
    """Ekranın üst kenarına yapışık, omuzları dışa kıvrılan çentik."""
    r = min(r, h / 2)
    omuz = min(omuz, h / 2)
    path = QPainterPath(QPointF(x - omuz, y))
    path.quadTo(x, y, x, y + omuz)
    path.lineTo(x, y + h - r)
    path.quadTo(x, y + h, x + r, y + h)
    path.lineTo(x + w - r, y + h)
    path.quadTo(x + w, y + h, x + w, y + h - r)
    path.lineTo(x + w, y + omuz)
    path.quadTo(x + w, y, x + w + omuz, y)
    path.closeSubpath()
    return path
