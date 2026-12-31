"""Sıvı cam çizimi: arkadaki ekranı canlı alır, kenarda büker, ışık verir."""

from __future__ import annotations

import ctypes
import math
import os
import threading
from ctypes import wintypes

from PIL import Image, ImageEnhance, ImageFilter
from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
    QTransform,
)

from dil import tr

ICON_FONT = "Segoe Fluent Icons"
TEXT_FONT = "Segoe UI Variable Text"

# Ortak görünüm ayarları; toolbox.py açılışta doldurur.
TEMALAR = {"oto": tr("Otomatik"), "acik": tr("Açık"), "koyu": tr("Koyu")}
RENKLER = {
    "yok": (tr("Renksiz"), ""),
    "mavi": (tr("Mavi"), "#2F7BFF"),
    "mor": (tr("Mor"), "#8A4DFF"),
    "pembe": (tr("Pembe"), "#FF4F9A"),
    "turuncu": (tr("Turuncu"), "#FF8A2B"),
    "yesil": (tr("Yeşil"), "#1FB877"),
}
AYAR = {"tema": "oto", "renk": "yok", "buzlu": False, "gorunur": bool(os.environ.get("CAM_GORUNUR"))}


def exclude_from_capture(widget, exclude: bool) -> None:
    """Pencereyi ekran yakalamadan çıkarır; böylece cam kendi kendini görmez."""
    function = ctypes.windll.user32.SetWindowDisplayAffinity
    function.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    function(int(widget.winId()), 0x11 if exclude else 0)


class Spring:
    def __init__(self, value=0.0, stiffness=260.0, damping=24.0):
        self.x = self.to = float(value)
        self.v = 0.0
        self.k, self.c = stiffness, damping

    def step(self, dt: float) -> bool:
        """İlerletir; hâlâ hareket ediyorsa True döner."""
        steps = max(1, math.ceil(dt / 0.006))
        h = dt / steps
        for _ in range(steps):
            self.v += (self.k * (self.to - self.x) - self.c * self.v) * h
            self.x += self.v * h
        limit = max(0.001, abs(self.to) * 0.0004)
        if abs(self.to - self.x) < limit and abs(self.v) < limit * 12:
            self.x, self.v = self.to, 0.0
            return False
        return True

    def jump(self, value: float) -> None:
        self.x = self.to = float(value)
        self.v = 0.0


def mix(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor(
        round(a.red() + (b.red() - a.red()) * t),
        round(a.green() + (b.green() - a.green()) * t),
        round(a.blue() + (b.blue() - a.blue()) * t),
        round(a.alpha() + (b.alpha() - a.alpha()) * t),
    )


def with_alpha(color: QColor, alpha: float) -> QColor:
    result = QColor(color)
    result.setAlphaF(max(0.0, min(1.0, alpha)))
    return result


def icon_font(size: float) -> QFont:
    font = QFont(ICON_FONT)
    font.setPixelSize(max(1, round(size)))
    return font


def text_font(size: float, weight=QFont.Weight.Normal) -> QFont:
    font = QFont(TEXT_FONT)
    font.setPixelSize(max(1, round(size)))
    font.setWeight(weight)
    return font


def _qimage(image: Image.Image) -> QImage:
    data = image.convert("RGBA").tobytes("raw", "BGRA")
    q = QImage(data, image.width, image.height, image.width * 4, QImage.Format.Format_ARGB32_Premultiplied)
    return q.copy()  # Kopya, Python belleği silinince de yaşar.


_user, _gdi = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
_user.GetDC.restype = _gdi.CreateCompatibleDC.restype = wintypes.HDC
_user.GetDC.argtypes = [wintypes.HWND]
_user.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
_gdi.CreateCompatibleDC.argtypes = _gdi.DeleteDC.argtypes = [wintypes.HDC]
_gdi.CreateDIBSection.restype = _gdi.SelectObject.restype = wintypes.HANDLE
_gdi.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.UINT, ctypes.c_void_p, wintypes.HANDLE, wintypes.DWORD]
_gdi.SelectObject.argtypes = [wintypes.HDC, wintypes.HANDLE]
_gdi.DeleteObject.argtypes = [wintypes.HANDLE]
_gdi.BitBlt.argtypes = [wintypes.HDC, *[ctypes.c_int] * 4, wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD]


def ekran_al(box) -> Image.Image:
    """Ekranın yalnız istenen parçası (fiziksel piksel); bütün ekranı kopyalamaz."""
    left, top, right, bottom = box
    w, h = max(1, right - left), max(1, bottom - top)
    screen, bits = _user.GetDC(None), ctypes.c_void_p()
    dc = _gdi.CreateCompatibleDC(screen)
    head = (ctypes.c_uint32 * 11)(40, w, (1 << 32) - h, 1 | 32 << 16)
    bitmap = _gdi.CreateDIBSection(dc, head, 0, ctypes.byref(bits), None, 0)
    old = _gdi.SelectObject(dc, bitmap) if bitmap else None
    try:
        if not bitmap or not _gdi.BitBlt(dc, 0, 0, w, h, screen, left, top, 0x00CC0020):
            raise OSError("ekran alınamadı")
        _gdi.GdiFlush()
        return Image.frombytes("RGB", (w, h), ctypes.string_at(bits, w * h * 4), "raw", "BGRX")
    finally:
        if bitmap:
            _gdi.SelectObject(dc, old)
            _gdi.DeleteObject(bitmap)
        _gdi.DeleteDC(dc)
        _user.ReleaseDC(None, screen)


class Backdrop:
    """Pencerenin arkasındaki ekran parçası: net kopya, buğulu kopya, parlaklık."""

    def __init__(self):
        self.clear = QImage()
        self.soft = QImage()
        self.light = 0.2
        self.version = 0
        self.still = False
        self._last = None
        self._gray = None
        self._ready = None
        self._thread = None
        self._want = threading.Event()
        self._job = None
        self._stop = False

    def grab(self, rect: QRect) -> bool:
        """Hemen alır; pencere açılmadan önceki tek çekim için."""
        self._make(*self._spec(rect))
        return self.poll()

    def request(self, rect: QRect) -> None:
        """Arka planda alır; arayüz beklemez. Sonuç poll() ile gelir."""
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()
        if not self._want.is_set():
            self._job = self._spec(rect)
            self._want.set()

    def stop(self) -> None:
        self._stop = True
        self._want.set()
        if self._thread:
            self._thread.join(0.5)

    def poll(self) -> bool:
        ready, self._ready = self._ready, None
        if ready is None:
            return False
        self.clear, self.soft, self.light, self._gray = ready
        self.version += 1
        return True

    def light_in(self, rect: QRectF) -> float:
        """Verilen bölgenin ortalama parlaklığı, 0..1."""
        if self._gray is None or self.soft.isNull():
            return self.light
        kx, ky = self._gray.width / self.soft.width(), self._gray.height / self.soft.height()
        box = (int(rect.left() * kx), int(rect.top() * ky), math.ceil(rect.right() * kx), math.ceil(rect.bottom() * ky))
        box = (max(0, box[0]), max(0, box[1]), min(self._gray.width, box[2]), min(self._gray.height, box[3]))
        if box[2] <= box[0] or box[3] <= box[1]:
            return self.light
        return self._gray.crop(box).resize((1, 1), Image.Resampling.BOX).getpixel((0, 0)) / 255

    @staticmethod
    def _spec(rect: QRect):
        screen = QGuiApplication.screenAt(rect.center()) or QGuiApplication.primaryScreen()
        origin, ratio = screen.geometry().topLeft(), screen.devicePixelRatio()
        # Qt ekranın başlangıcını fiziksel piksel olarak bırakır, içini ölçekler.
        x = origin.x() + (rect.x() - origin.x()) * ratio
        y = origin.y() + (rect.y() - origin.y()) * ratio
        box = (round(x), round(y), round(x + rect.width() * ratio), round(y + rect.height() * ratio))
        return box, (rect.width(), rect.height())

    def _loop(self):
        while True:
            self._want.wait()
            if self._stop:
                return
            try:
                self._make(*self._job)
            except OSError:
                pass  # Kilit ekranında görüntü alınamaz; eskisi kalır.
            self._want.clear()

    def _make(self, box, size):
        shot = ekran_al(box)
        half = shot.resize((max(1, size[0] // 2), max(1, size[1] // 2)), Image.Resampling.BILINEAR, reducing_gap=1.0)
        key = (half.tobytes(), AYAR["buzlu"])
        # Arkası kıpırdamıyorsa çubuk daha seyrek bakar.
        self.still = key == self._last
        if self.still:
            return
        self._last = key
        vivid = ImageEnhance.Color(half).enhance(1.45)
        soft = vivid.filter(ImageFilter.GaussianBlur(9 if AYAR["buzlu"] else 2.2))
        light = half.convert("L").resize((1, 1), Image.Resampling.BOX).getpixel((0, 0)) / 255
        self._ready = (
            _qimage(vivid.filter(ImageFilter.GaussianBlur(0.8)).resize(size, Image.Resampling.BILINEAR)),
            _qimage(soft.resize(size, Image.Resampling.BILINEAR)),
            light,
            half.convert("L").reduce(8),
        )


class Theme:
    """Arka plan açıksa açık cam + koyu yazı, koyuysa koyu cam + beyaz yazı."""

    def __init__(self):
        self.t = Spring(0.0, 60, 16)
        self.light = 0.2

    def follow(self, light: float) -> None:
        self.light = round(light, 2)
        if AYAR["tema"] != "oto":
            self.t.to = 1.0 if AYAR["tema"] == "acik" else 0.0
            return
        # Arada kalan parlaklıkta gidip gelmesin diye iki ayrı eşik var.
        if self.t.to < 0.5 and light > 0.62:
            self.t.to = 1.0
        elif self.t.to > 0.5 and light < 0.50:
            self.t.to = 0.0

    @property
    def text(self) -> QColor:
        return mix(QColor(255, 255, 255), QColor(18, 22, 32), self.t.x)

    @property
    def tint(self) -> QColor:
        # Koyu cam açık zeminde, açık cam koyu zeminde kalınlaşır; yazı hep okunur.
        dark = QColor(12, 15, 26, round(92 + 150 * self.light))
        white = QColor(255, 255, 255, round(96 + 150 * (1 - self.light)))
        hue = RENKLER[AYAR["renk"]][1]
        if hue:
            # Renk camı biraz kalınlaştırır, yoksa arkadaki görüntüde kaybolur.
            for base, share in ((dark, 0.42), (white, 0.36)):
                alpha = min(255, base.alpha() + 34)
                base.setRgb(mix(base, QColor(hue), share).rgb())
                base.setAlpha(alpha)
        return mix(dark, white, self.t.x)


def bent(image: QImage, bounds: QRectF, sx: float, sy: float) -> QBrush:
    """Dokuyu merkeze doğru sıkıştırır: kenarda dışarısı içeri kıvrılmış görünür."""
    c = bounds.center()
    brush = QBrush(image)
    brush.setTransform(
        QTransform().translate(c.x(), c.y()).scale(sx, sy).translate(-c.x(), -c.y())
    )
    return brush


CLEAR_PEN = Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap, Qt.PenJoinStyle.RoundJoin


def _glass_piece(path, box, back: Backdrop, theme: Theme, extra_tint: float):
    """Tek cam parçayı kendi küçük görüntüsüne çizer: (konum, görüntü)."""
    area = box.adjusted(-9, -9, 9, 9).toAlignedRect()
    layer = QImage(area.size(), QImage.Format.Format_ARGB32_Premultiplied)
    layer.fill(0)
    lp = QPainter(layer)
    # Dokular zaten yumuşak; ayrıca süzmek kareyi iki kat yavaşlatır.
    lp.setRenderHint(QPainter.RenderHint.Antialiasing)
    lp.translate(-area.topLeft())
    full = QRectF(area)
    if back.soft.isNull():
        lp.fillRect(full, QColor(30, 34, 46))
    else:
        lp.drawImage(area, back.soft, area)
        # Mercek kenarı: içten dışa kademe kademe daha çok büker.
        for width, squeeze in ((24, 0.92), (11, 0.80), (5, 0.66)):
            brush = bent(back.clear, box, squeeze, 1 - (1 - squeeze) * 0.6)
            lp.strokePath(path, QPen(brush, width, *CLEAR_PEN))
    tint = theme.tint
    if extra_tint:
        tint.setAlphaF(min(1.0, tint.alphaF() + extra_tint))
    lp.fillRect(full, tint)

    sheen = QLinearGradient(box.topLeft(), box.bottomRight())
    sheen.setColorAt(0.0, QColor(255, 255, 255, 58))
    sheen.setColorAt(0.35, QColor(255, 255, 255, 8))
    sheen.setColorAt(0.7, QColor(255, 255, 255, 0))
    sheen.setColorAt(1.0, QColor(255, 255, 255, 30))
    lp.fillRect(full, sheen)

    # Kenar ışığı arkadaki renkten ödünç alınır.
    if not back.clear.isNull():
        lp.setCompositionMode(QPainter.CompositionMode.CompositionMode_Screen)
        lp.strokePath(path, QPen(bent(back.clear, box, 0.62, 0.8), 3.4, *CLEAR_PEN))
        lp.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    lp.strokePath(path, QPen(QColor(255, 255, 255, 26), 9, *CLEAR_PEN))
    rim = QLinearGradient(box.topLeft(), box.bottomRight())
    rim.setColorAt(0.0, QColor(255, 255, 255, 235))
    rim.setColorAt(0.3, QColor(255, 255, 255, 80))
    rim.setColorAt(0.6, QColor(255, 255, 255, 46))
    rim.setColorAt(1.0, QColor(255, 255, 255, 190))
    lp.strokePath(path, QPen(QBrush(rim), 2.4, *CLEAR_PEN))

    # Yumuşak kenarlı kesim: camın biçimi tek seferde maske olur.
    mask = QImage(area.size(), QImage.Format.Format_ARGB32_Premultiplied)
    mask.fill(0)
    mp = QPainter(mask)
    mp.setRenderHint(QPainter.RenderHint.Antialiasing)
    mp.translate(-area.topLeft())
    mp.fillPath(path, QColor(0, 0, 0))
    mp.end()
    lp.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    lp.drawImage(area.topLeft(), mask)
    # Gölge camın altına girer.
    lp.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOver)
    for width, alpha in ((13, 7), (8, 10), (3.5, 15)):
        lp.strokePath(path, QPen(QColor(0, 0, 0, alpha), width, *CLEAR_PEN))
    lp.end()
    return area.topLeft(), layer


def _glass_fast(p: QPainter, shapes, back: Backdrop, theme: Theme, cache) -> None:
    """Hareket kareleri: pencere boyu hazır cam dokusu, her biçim ondan kesilir."""
    key = (id(back), back.version, round(theme.t.x, 1), theme.light, AYAR["renk"])
    if cache.get("doku", (None,))[0] != key:
        sheet = back.soft.copy()
        sp = QPainter(sheet)
        sp.fillRect(sheet.rect(), theme.tint)
        sp.fillRect(sheet.rect(), QColor(255, 255, 255, 14))
        sp.end()
        cache["doku"] = (key, QBrush(sheet))
    brush = cache["doku"][1]
    for _key, path, box in shapes:
        p.strokePath(path, QPen(QColor(0, 0, 0, 20), 5, *CLEAR_PEN))
        p.fillPath(path, brush)
        rim = QLinearGradient(box.topLeft(), box.bottomRight())
        rim.setColorAt(0.0, QColor(255, 255, 255, 225))
        rim.setColorAt(0.35, QColor(255, 255, 255, 80))
        rim.setColorAt(0.6, QColor(255, 255, 255, 60))
        rim.setColorAt(1.0, QColor(255, 255, 255, 180))
        p.strokePath(path, QPen(QBrush(rim), 1.5, *CLEAR_PEN))


def draw_glass(p: QPainter, shapes, back: Backdrop, theme: Theme, extra_tint=0.0, cache=None, fast=False) -> None:
    """shapes: [(anahtar, QPainterPath, QRectF)]. Anahtarı değişmeyen cam yeniden çizilmez."""
    cache = {} if cache is None else cache
    if fast and not back.soft.isNull():
        _glass_fast(p, shapes, back, theme, cache)
        return
    for slot, (key, path, box) in enumerate(shapes):
        if path.isEmpty():
            continue
        key = (key, id(back), back.version, round(theme.t.x, 3), theme.light, AYAR["renk"])
        if cache.get(slot, (None,))[0] != key:
            cache[slot] = (key, *_glass_piece(path, box, back, theme, extra_tint))
        p.drawImage(cache[slot][1], cache[slot][2])


def rounded(rect: QRectF, radius: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    return path


def arc_points(cx, cy, r, a0, a1, step=1.6):
    """a0'dan a1'e yay noktaları (derece, y aşağı)."""
    count = max(2, int(abs(math.radians(a1 - a0)) * max(r, 1) / step) + 1)
    return [
        QPointF(
            cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / count)),
            cy + r * math.sin(math.radians(a0 + (a1 - a0) * i / count)),
        )
        for i in range(count + 1)
    ]


def dock_path(left, top, right, bottom, corner, by, amount, socket, top_f, bottom_f):
    """Sol kenarında boncuk için sıvı oyuk olan dikey çubuk.

    amount 0 iken oyuk yok, 1 iken boncuk tam yuvada. Omuz yayları hem kenara
    hem oyuğa teğet olduğundan çizgi hiçbir yerde kırılmaz.
    Dönen değer: (yol, boncuk merkezi x).
    """
    offset = -socket + (socket + 3) * max(0.0, min(1.05, amount))
    bx = left + offset

    def shoulder(f):
        reach = math.sqrt(max(0.0, (socket + f) ** 2 - (f - offset) ** 2))
        angle = math.degrees(math.atan2(reach, f - offset))
        return reach, angle

    points = []
    points += arc_points(right - corner, top + corner, corner, -90, 0)
    points += arc_points(right - corner, bottom - corner, corner, 0, 90)
    points += arc_points(left + corner, bottom - corner, corner, 90, 180)
    if amount > 0.01:
        reach, angle = shoulder(bottom_f)
        # Alt omuz: kenardan yuvaya, sonra yuvanın içi, sonra üst omuz.
        points += arc_points(left + bottom_f, by + reach, bottom_f, 180, 180 + angle, 1.2)
        reach_t, angle_t = shoulder(top_f)
        points += arc_points(bx, by, socket, angle, -angle_t, 1.2)
        points += arc_points(left + top_f, by - reach_t, top_f, 180 - angle_t, 180, 1.2)
    points += arc_points(left + corner, top + corner, corner, 180, 270)
    path = QPainterPath()
    path.addPolygon(QPolygonF(points))
    path.closeSubpath()
    return path, bx


def ring_path(cx, cy, inner, outer, sweep):
    """Sağdan (boncuk tarafından) iki yana açılan halka; sweep 0..180."""
    path = QPainterPath()
    if sweep >= 179.5:
        path.setFillRule(Qt.FillRule.OddEvenFill)
        path.addEllipse(QPointF(cx, cy), outer, outer)
        path.addEllipse(QPointF(cx, cy), inner, inner)
        return path
    if sweep <= 1:
        return path
    mid, half = (inner + outer) / 2, (outer - inner) / 2
    points = arc_points(cx, cy, outer, -sweep, sweep, 3)
    ex, ey = cx + mid * math.cos(math.radians(sweep)), cy + mid * math.sin(math.radians(sweep))
    points += arc_points(ex, ey, half, sweep, sweep + 180, 3)
    points += arc_points(cx, cy, inner, sweep, -sweep, 3)
    ex, ey = cx + mid * math.cos(math.radians(-sweep)), cy + mid * math.sin(math.radians(-sweep))
    points += arc_points(ex, ey, half, -sweep + 180, -sweep + 360, 3)
    path.addPolygon(QPolygonF(points))
    path.closeSubpath()
    path.setFillRule(Qt.FillRule.WindingFill)
    return path


def draw_bead(p: QPainter, x, y, r, stretch, color: QColor, strength=1.0) -> None:
    """Işıklı cam boncuk; hızlandıkça uzar."""
    if r < 1:
        return
    rx, ry = r * (1 - stretch * 0.22), r * (1 + stretch * 0.30)
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    glow = QRadialGradient(QPointF(x, y), r * 1.75)
    glow.setColorAt(0.0, with_alpha(color, 0.62 * strength))
    glow.setColorAt(0.55, with_alpha(color, 0.24 * strength))
    glow.setColorAt(1.0, with_alpha(color, 0.0))
    p.setBrush(glow)
    p.drawEllipse(QPointF(x, y), r * 1.75, r * 1.75)
    body = QRadialGradient(QPointF(x - rx * 0.3, y - ry * 0.45), r * 1.7)
    body.setColorAt(0.0, mix(color, QColor(255, 255, 255), 0.55))
    body.setColorAt(0.45, color)
    body.setColorAt(1.0, mix(color, QColor(0, 0, 0), 0.32))
    p.setBrush(body)
    p.drawEllipse(QPointF(x, y), rx, ry)
    gloss = QLinearGradient(QPointF(x, y - ry), QPointF(x, y))
    gloss.setColorAt(0.0, QColor(255, 255, 255, 165))
    gloss.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.setBrush(gloss)
    p.drawEllipse(QPointF(x, y - ry * 0.42), rx * 0.68, ry * 0.46)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, 120), 1.1))
    p.drawEllipse(QPointF(x, y), rx - 0.6, ry - 0.6)
    p.restore()


def draw_icon(p: QPainter, x, y, glyph: str, size: float, color: QColor) -> None:
    """Tek karakter simge yazı tipinden, uzun metin (JPG gibi) normal yazıdan çizilir."""
    p.save()
    symbol = len(glyph) == 1 and ord(glyph) >= 0xE000
    if symbol:
        p.setFont(icon_font(size))
    else:
        p.setFont(text_font(size * (0.72 if len(glyph) <= 3 else 0.56), QFont.Weight.Bold))
    draw_text(p, QRectF(x - 45, y - 30, 90, 60), Qt.AlignmentFlag.AlignCenter, glyph, color)
    p.restore()


def draw_text(p: QPainter, rect: QRectF, flags, text: str, color: QColor) -> None:
    """Açık yazıya koyu, koyu yazıya açık ince gölge verir; her zeminde seçilir."""
    bright = color.lightnessF() > 0.45
    p.setPen(QColor(0, 0, 0, 110) if bright else QColor(255, 255, 255, 120))
    p.drawText(rect.translated(0, 1), flags, text)
    p.setPen(color)
    p.drawText(rect, flags, text)
