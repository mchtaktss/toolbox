"""Mevsim süsleri: kar, sonbahar, çiçek, sarmaşık. Hepsi kodla çizilir, görsel dosyası yoktur."""

from __future__ import annotations

import math
import random
from datetime import date

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen

from dil import tr

TURLER = {
    "oto": tr("Otomatik"), "yok": tr("Kapalı"), "kar": tr("Kar"), "yaprak": tr("Sonbahar"),
    "cicek": tr("Çiçek"), "sarmasik": tr("Sarmaşık"),
}


def simdiki(secim: str) -> str:
    if secim != "oto":
        return secim
    month = date.today().month
    return "kar" if month in (12, 1, 2) else "cicek" if month < 6 else "sarmasik" if month < 9 else "yaprak"


def _yaprak(p, x, y, size, angle, color):
    p.save()
    p.translate(x, y)
    p.rotate(angle)
    path = QPainterPath(QPointF(0, 0))
    path.quadTo(size * 0.55, -size * 0.5, size, 0)
    path.quadTo(size * 0.55, size * 0.5, 0, 0)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    p.drawPath(path)
    p.setPen(QPen(color.darker(135), 0.8))
    p.drawLine(QPointF(0, 0), QPointF(size * 0.85, 0))
    p.restore()


def _cicek(p, x, y, size, angle, color):
    p.save()
    p.translate(x, y)
    p.rotate(angle)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    for _ in range(5):
        p.drawEllipse(QPointF(0, -size * 0.5), size * 0.33, size * 0.46)
        p.rotate(72)
    p.setBrush(QColor("#FFD36B"))
    p.drawEllipse(QPointF(0, 0), size * 0.2, size * 0.2)
    p.restore()


def _kar(p, x0, x1, y, yon, rnd):
    """yon 1: kenardan aşağı sarkar (çentik), -1: kenarın üstünde birikir (alt çubuk)."""
    path = QPainterPath(QPointF(x0, y + 2.5 * yon))
    x = x0
    while x < x1:
        step = min(rnd.uniform(16, 34), x1 - x)
        path.quadTo(x + step / 2, y - rnd.uniform(4, 9), x + step, y - rnd.uniform(0, 2))
        x += step
    path.lineTo(x1, y + 3.5)
    path.lineTo(x0, y + 3.5)
    path.closeSubpath()
    shade = QLinearGradient(0, y - 8, 0, y + 4)
    shade.setColorAt(0, QColor(255, 255, 255))
    shade.setColorAt(1, QColor(196, 222, 246))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(shade)
    p.drawPath(path)
    if yon > 0:
        x = x0 + rnd.uniform(8, 20)
        while x < x1 - 8:
            long, wide = rnd.uniform(5, 16), rnd.uniform(2, 3.6)
            ice = QLinearGradient(0, y, 0, y + long)
            ice.setColorAt(0, QColor(240, 249, 255, 245))
            ice.setColorAt(1, QColor(170, 210, 245, 130))
            p.setBrush(ice)
            tip = QPainterPath(QPointF(x - wide, y + 2))
            tip.quadTo(x - wide * 0.2, y + long * 0.6, x, y + 2 + long)
            tip.quadTo(x + wide * 0.2, y + long * 0.6, x + wide, y + 2)
            tip.closeSubpath()
            p.drawPath(tip)
            x += rnd.uniform(12, 40)


def _dal(p, x0, x1, y, yon, rnd, renk):
    """Kenar boyunca dalgalanan dal; noktaları döner."""
    path, points, x = QPainterPath(QPointF(x0, y)), [], x0
    while x < x1:
        step = min(26, x1 - x)
        bend = rnd.uniform(-3, 4) * yon
        path.quadTo(x + step / 2, y + bend * 1.6, x + step, y)
        points.append((x + step / 2, y + bend * 0.8))
        x += step
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(renk, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawPath(path)
    return points


def sus(p: QPainter, x0: float, x1: float, y: float, yon: int, tur: str, tohum=7) -> None:
    """Yatay kenarı süsler. Aynı tohum hep aynı süsü verir, çizim titremez."""
    if tur == "yok" or x1 - x0 < 30:
        return
    rnd = random.Random(tohum)
    p.save()
    if tur == "kar":
        _kar(p, x0, x1, y, yon, rnd)
    else:
        bark = {"yaprak": QColor("#7A4B2A"), "cicek": QColor("#7B5548"), "sarmasik": QColor("#2F6B3C")}[tur]
        for px, py in _dal(p, x0, x1, y, yon, rnd, bark):
            for _ in range(2):
                dx, dy, turn = rnd.uniform(-10, 10), rnd.uniform(-2, 3), rnd.uniform(20, 160) * yon
                if tur == "yaprak":
                    color = QColor(rnd.choice(("#E2622B", "#F0A030", "#C93F2B", "#B8762E")))
                    _yaprak(p, px + dx, py + dy, rnd.uniform(9, 15), turn, color)
                elif tur == "sarmasik":
                    color = QColor(rnd.choice(("#3FA653", "#2E8B45", "#66BF5E")))
                    _yaprak(p, px + dx, py + dy, rnd.uniform(8, 13), turn, color)
            if tur == "cicek":
                color = QColor(rnd.choice(("#FFB7CF", "#FF9CBD", "#FFD9E6")))
                _cicek(p, px + rnd.uniform(-7, 7), py + rnd.uniform(-1, 3) * yon, rnd.uniform(8, 12), rnd.uniform(0, 72), color)
    p.restore()


class Yagis:
    """Panel açıkken süzülen az sayıda tane; panel kapalıyken hiç çalışmaz."""

    def __init__(self, count=16):
        self.rnd = random.Random()
        self.tane = [[self.rnd.random(), self.rnd.random(), self.rnd.uniform(0.5, 1), self.rnd.uniform(0, 6.3)] for _ in range(count)]

    def ilerle(self, dt):
        for t in self.tane:
            t[1] += dt * 0.16 * t[2]
            t[3] += dt * 1.3
            if t[1] > 1:
                t[0], t[1] = self.rnd.random(), 0.0

    def ciz(self, p, rect: QRectF, tur):
        if tur == "yok":
            return
        p.save()
        p.setClipRect(rect)
        for x, y, k, a in self.tane:
            px, py = rect.x() + x * rect.width() + math.sin(a) * 9, rect.y() + y * rect.height()
            p.setOpacity(0.7 * math.sin(math.pi * min(1, y + 0.05)) * k)
            if tur == "kar":
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(255, 255, 255))
                p.drawEllipse(QPointF(px, py), 2.2 * k, 2.2 * k)
            else:
                color = {"yaprak": "#F0A030", "cicek": "#FFB7CF", "sarmasik": "#66BF5E"}[tur]
                _yaprak(p, px, py, 8 * k, a * 57, QColor(color))
        p.restore()
