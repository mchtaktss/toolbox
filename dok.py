"""Ada'nın alt uygulama çubuğu ve Windows başlat çubuğunu gizleyip geri getirme."""

from __future__ import annotations

import ctypes
import math
import os
import re
import time
from ctypes import wintypes
from pathlib import Path

import psutil
from PySide6.QtCore import QFileInfo, QPoint, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QBitmap, QColor, QCursor, QGuiApplication, QPainter, QPixmap, QRegion
from PySide6.QtWidgets import QFileDialog, QFileIconProvider, QMenu

import araclar
import bellek
import cam
import islem
import mevsim
import yuzey
from dil import tr
from yuzey import BEYAZ, KALIN, Yuzey, user32

# --- Windows başlat çubuğu ----------------------------------------------------------------


class _Appbar(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD), ("hwnd", wintypes.HWND), ("msg", wintypes.UINT), ("edge", wintypes.UINT),
        ("rect", wintypes.RECT), ("param", wintypes.LPARAM),
    ]


user32.FindWindowW.restype = wintypes.HWND
user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.IsWindowVisible.argtypes = [wintypes.HWND]


def _isaret() -> Path:
    """Çubuk gizliyken duran dosya: içinde Windows'un önceki ayarı yazar."""
    return islem.app_data() / "baslat-gizli.txt"


def _bar(message, state=0) -> int:
    data = _Appbar(hwnd=user32.FindWindowW("Shell_TrayWnd", None), param=state)
    data.size = ctypes.sizeof(data)
    call = ctypes.windll.shell32.SHAppBarMessage
    call.argtypes, call.restype = [wintypes.DWORD, ctypes.POINTER(_Appbar)], ctypes.c_size_t
    return call(message, ctypes.byref(data))


def baslat_gizle() -> None:
    if not _isaret().exists():
        # Önce not alınır; Toolbox yarıda kapansa bile sonraki açılışta geri gelir.
        _isaret().write_text(str(_bar(4)), encoding="utf-8")
        _bar(10, 1)
    user32.ShowWindow(user32.FindWindowW("Shell_TrayWnd", None), 0)


def baslat_geri() -> None:
    mark = _isaret()
    if not mark.exists():
        return
    try:
        old = int(mark.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = 0
    user32.ShowWindow(user32.FindWindowW("Shell_TrayWnd", None), 5)
    _bar(10, old)
    mark.unlink(missing_ok=True)


def baslat_bekle(hidden: bool) -> None:
    """Windows çubuğu kendiliğinden geri getirirse (gezgin yeniden açılınca) yeniden gizler."""
    if hidden and user32.IsWindowVisible(user32.FindWindowW("Shell_TrayWnd", None)):
        _bar(10, 1)
        user32.ShowWindow(user32.FindWindowW("Shell_TrayWnd", None), 0)


# --- Açık pencereler -----------------------------------------------------------------------

user32.GetWindow.restype = wintypes.HWND
user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.FindWindowExW.restype = wintypes.HWND
user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.IsIconic.argtypes = user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
_dwm = ctypes.WinDLL("dwmapi").DwmGetWindowAttribute
_dwm.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
_yollar: dict[int, str] = {}


def _exe(pid: int) -> str:
    if pid not in _yollar:
        try:
            _yollar[pid] = psutil.Process(pid).exe()
        except (psutil.Error, OSError):
            _yollar[pid] = ""
    return _yollar[pid]


def pencereler() -> dict[str, list[tuple[int, str]]]:
    """Programın yolu -> [(pencere, başlık)], görev çubuğunda görünenlerle aynı kural."""
    out: dict[str, list] = {}
    alive = set()

    def each(hwnd, _param):
        if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, 4):
            return True
        style = user32.GetWindowLongW(hwnd, -20)
        if style & 0x80 or (style & 0x08000000 and not style & 0x40000):
            return True
        hidden = wintypes.DWORD()
        _dwm(hwnd, 14, ctypes.byref(hidden), 4)
        title = ctypes.create_unicode_buffer(200)
        user32.GetWindowTextW(hwnd, title, 200)
        if hidden.value or not title.value or yuzey.sinif(hwnd) in yuzey.KABUK:
            return True
        # Mağaza uygulamalarında dış çerçeve ortaktır; asıl program içteki penceredir.
        inner = hwnd
        if yuzey.sinif(hwnd) == "ApplicationFrameWindow":
            inner = user32.FindWindowExW(hwnd, None, "Windows.UI.Core.CoreWindow", None) or hwnd
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(inner, ctypes.byref(pid))
        alive.add(pid.value)
        path = _exe(pid.value)
        if path and pid.value != os.getpid() and not (inner == hwnd and path.lower().endswith("applicationframehost.exe")):
            out.setdefault(path, []).append((hwnd, title.value))
        return True

    user32.EnumWindows(bellek.ENUM(each), 0)
    for pid in set(_yollar) - alive:
        del _yollar[pid]
    return out


def one_getir(hwnd: int) -> None:
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)
    user32.SetForegroundWindow(hwnd)


# --- Simgeler --------------------------------------------------------------------------------


def _magaza_simgesi(path: str) -> QPixmap:
    """Mağaza uygulamasının kendi paketindeki logosu."""
    for folder in list(Path(path).parents)[:3]:
        try:
            text = (folder / "AppxManifest.xml").read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        found = re.search(r'Square44x44Logo="([^"]+)"', text)
        if found:
            logo = folder / found[1].replace("\\", "/")
            try:
                images = [f for f in logo.parent.glob(logo.stem + "*.png") if "contrast" not in f.name]
            except OSError:
                break
            images.sort(key=lambda f: ("unplated" in f.name, f.stat().st_size))
            if images:
                return QPixmap(str(images[-1]))
        break
    return QPixmap()


def exe_simgesi(path: str) -> QPixmap:
    pixmap = _magaza_simgesi(path) if "\\WindowsApps\\" in path or "\\SystemApps\\" in path else QPixmap()
    if pixmap.isNull():
        pixmap = QFileIconProvider().icon(QFileInfo(path)).pixmap(QSize(96, 96))
    # Küçük simgeyi Windows büyük boş zeminin köşesine koyar; boşluk kesilir.
    image = pixmap.toImage()
    box = QRegion(QBitmap.fromImage(image.createAlphaMask())).boundingRect() if not image.isNull() else QRect()
    side = max(box.width(), box.height())
    if 0 < side < image.width() * 0.75:
        middle = box.center()
        pixmap = pixmap.copy(middle.x() - side // 2, middle.y() - side // 2, side + 1, side + 1)
    return pixmap


def windows_sabitleri() -> list[str]:
    """Windows başlat çubuğuna sabitlenmiş programlar; ilk açılışta aynıları gelir."""
    folder = Path(os.environ.get("APPDATA", "")) / r"Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar"
    out = []
    for link in sorted(folder.glob("*.lnk")):
        target = QFileInfo(str(link)).symLinkTarget()
        path = str(Path(target)) if target else ""
        if link.stem == "File Explorer" or path.lower().endswith(r"\explorer.exe"):
            path = str(Path(os.environ.get("WINDIR", r"C:\Windows")) / "explorer.exe")
        if path.lower().endswith(".exe") and os.path.isfile(path) and path.lower() not in (p.lower() for p in out):
            out.append(path)
    return out[:12]


MENU = """QMenu { background: transparent; color: rgb(INK); border: none; padding: 14px; font-size: 13px; }
QMenu::item { padding: 8px 22px 8px 14px; border-radius: 9px; } QMenu::item:selected { background: rgba(INK,0.16); }
QMenu::separator { height: 1px; background: rgba(INK,0.2); margin: 5px 8px; }"""


class CamMenu(QMenu):
    """Sağ tık menüsü; o da aynı camdan."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.arka, self.tema = cam.Backdrop(), cam.Theme()
        self.setStyleSheet(MENU.replace("INK", "255,255,255"))

    def ac(self, x, bottom):
        size = self.sizeHint()
        area = QGuiApplication.primaryScreen().geometry()
        x = max(area.left(), min(x - size.width() // 2, area.right() - size.width()))
        spot = QRect(QPoint(x, bottom - size.height()), size)
        self.arka.grab(spot)
        self.tema.follow(self.arka.light)
        self.tema.t.jump(self.tema.t.to)
        ink = self.tema.text
        self.setStyleSheet(MENU.replace("INK", f"{ink.red()},{ink.green()},{ink.blue()}"))
        self.exec(spot.topLeft())

    def paintEvent(self, event):
        p, box = QPainter(self), QRectF(self.rect()).adjusted(8, 8, -8, -8)
        cam.draw_glass(p, [(0, cam.rounded(box, 16), box)], self.arka, self.tema, 0.16)
        p.end()
        super().paintEvent(event)


ADIM, BOY, UST = 50, 62, 44  # Simge aralığı, çubuk boyu, üstte büyüme payı.


class Dok(Yuzey):
    def __init__(self, ada):
        super().__init__()
        self.ada, self.host = ada, ada.host
        if ada.ayar["sabit"] is None:
            ada.ayar["sabit"] = windows_sabitleri()
            ada.kaydet()
        self.acik_pencere: dict = {}
        self.simgeler: dict[str, QPixmap] = {}
        self.adlar: dict[str, str] = {}
        self.ogeler: list = []
        self.gel = cam.Spring(0, 380, 36)
        self.gel.to = 1
        self.fare = -999.0
        self.kenar = 0.0
        self.selam = time.monotonic() + 3
        self.son = time.perf_counter()
        self.menu, self.hareket = None, False
        self.listele()
        self.kare = QTimer(self, interval=60, timeout=self._kare)
        self.kare.start()
        self.tara = QTimer(self, interval=1000, timeout=self.listele)
        self.tara.start()
        screen = QGuiApplication.primaryScreen()
        screen.availableGeometryChanged.connect(self.yerles)

    def bitir(self):
        self.kare.stop()
        self.tara.stop()
        self.arka.stop()
        self.hide()
        self.deleteLater()

    def yerles(self, *_a):
        screen = QGuiApplication.primaryScreen()
        full, free = screen.geometry(), screen.availableGeometry()
        self.alt = full.bottom() if self.ada.ayar["baslat"] else free.bottom()
        width = int(len(self.ogeler) * ADIM + 60)
        self.setGeometry(full.center().x() - width // 2, self.alt + 1 - BOY - UST - 8, width, BOY + UST + 8)
        self.update()

    def listele(self):
        if self.ada.oyun:
            return
        self.acik_pencere = found = pencereler()
        pinned = self.ada.ayar["sabit"]
        lower = {p.lower(): p for p in found}
        apps = [(path, found.get(lower.get(path.lower(), ""), [])) for path in pinned]
        known = {p.lower() for p in pinned}
        apps += [(path, windows) for path, windows in found.items() if path.lower() not in known]
        items = [("baslat", None), ("toolbox", None), ("ara", None), *(("app", a) for a in apps[:22]), ("bildirim", None), ("masa", None)]
        if items != self.ogeler:
            grew = len(items) != len(self.ogeler)
            self.ogeler = items
            for path, _w in apps:
                if path not in self.simgeler:
                    self.simgeler[path] = exe_simgesi(path)
                    self.adlar[path] = bellek._title(path)
            if grew:
                self.yerles()
            self.update()

    def _kare(self):
        if self.ada.oyun:
            return
        now = time.perf_counter()
        dt, self.son = min(0.05, now - self.son), now
        here = self.mapFromGlobal(QCursor.pos())
        inside = 0 <= here.x() < self.width() and UST - 6 <= here.y() <= self.height() + 2
        mode, hide = self.ada.ayar["dok"], False
        if mode == "gizli":
            hide = True
        elif mode == "akilli":
            front = yuzey.ondeki()
            hide = front is not None and front.intersects(QRectF(self.x(), self.y() + UST, self.width(), BOY))
        at_edge = 0 <= here.x() < self.width() and -3 <= here.y() - self.height() <= 3
        if not at_edge:
            self.kenar = 0.0
        elif not self.kenar:
            self.kenar = now
        # Windows çubuğu alttayken üstünden geçmek yetmesin, biraz beklensin.
        waited = self.kenar and now - self.kenar > (0.05 if self.ada.ayar["baslat"] else 0.25)
        stay = (inside and self.gel.x > 0.5) or waited or self.menu is not None or time.monotonic() < self.selam
        self.gel.to = 1 if not hide or stay else 0
        mouse = float(here.x()) if inside and self.gel.x > 0.5 else -999.0
        moving = self.gel.step(dt)
        fresh = False
        if self.gel.x > 0.01 or self.gel.to:
            fresh = self.cam_tazele(time.monotonic(), inside or moving, QRectF(8, UST, self.width() - 16, BOY))
            fresh |= self.tema.t.step(dt)
        if moving or fresh or mouse != self.fare or moving != self.hareket:
            self.fare, self.hareket = mouse, moving
            self.update()
        want = 15 if moving or inside else 60
        if self.kare.interval() != want:
            self.kare.setInterval(want)

    def ciz(self, p):
        if self.gel.x < 0.01:
            return
        drop = (1 - self.gel.x) * (BOY + 26)
        r = QRectF(8, UST + drop, self.width() - 16, BOY - 2)
        self.cam_ciz(cam.rounded(r, 22), r, self.hareket, 0.0)
        mevsim.sus(p, r.x() + 14, r.right() - 14, r.y() + 1, -1, self.ada.mevsim, 11)
        front = user32.GetForegroundWindow()
        base = r.center().y() - 1
        for i, (kind, app) in enumerate(self.ogeler):
            x = 30 + ADIM * (i + 0.5)
            grow = math.exp(-(((self.fare - x) / 52) ** 2))
            size = 34 + 13 * grow
            y = base - 9 * grow
            box = QRectF(x - size / 2, y - size / 2, size, size)
            cell = QRectF(x - ADIM / 2, r.y(), ADIM, r.height())
            if kind != "app":
                glyph, name, fn = {
                    "baslat": ("\ue782", tr("Başlat"), lambda: araclar.win_key()),
                    "toolbox": ("", "Toolbox", self.host.show_now),
                    "ara": ("\ue721", tr("Ara"), self.host.spotlight),
                    "bildirim": ("\uea8f", tr("Bildirimler"), lambda: araclar.win_key(0x4E)),
                    "masa": ("\ue7f4", tr("Masaüstü"), islem.show_desktop),
                }[kind]
                hot = self.alan(cell, kind, fn, sag=self.genel_menu, ipucu=name)
                self.kutu(box, QColor(255, 255, 255, 44 if hot else 24), size * 0.3)
                if kind == "baslat":
                    yuzey.pencere_ciz(p, x, y, size * 0.44, self.ton(BEYAZ))
                elif kind == "toolbox":
                    icon = self.host.windowIcon().pixmap(96, 96)
                    p.drawPixmap(box, icon, QRectF(icon.rect()))
                else:
                    self.simge(x, y, glyph, size * 0.5)
                continue
            path, windows = app
            self.alan(cell, path, lambda a=app: self.tikla(a), sag=lambda a=app: self.app_menu(a), ipucu=self.ad(app))
            icon = self.simgeler.get(path)
            if icon and not icon.isNull():
                p.drawPixmap(box, icon, QRectF(icon.rect()))
            else:
                self.kutu(box, yuzey.vurgu(), size * 0.3)
                self.yazi(box, Path(path).stem[:1].upper(), size * 0.5, yuzey.AK, KALIN)
            if windows:
                active = any(hwnd == front for hwnd, _t in windows)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(yuzey.vurgu() if active else self.ton(QColor(255, 255, 255, 190)))
                wide = 14 if active else 5
                p.drawRoundedRect(QRectF(x - wide / 2, r.bottom() - 7, wide, 4), 2, 2)

    def ad(self, app) -> str:
        path, windows = app
        return self.adlar.get(path) or (windows[0][1] if windows else Path(path).stem)

    # --- Tıklama ----------------------------------------------------------------------------

    def tikla(self, app):
        path, windows = app
        if not windows:
            self.calistir(path)
            return
        front = user32.GetForegroundWindow()
        order = sorted(hwnd for hwnd, _t in windows)
        if front in order:
            if len(order) == 1:
                user32.ShowWindow(front, 6)
            else:
                one_getir(order[(order.index(front) + 1) % len(order)])
        else:
            one_getir(windows[0][0])

    def calistir(self, path):
        try:
            os.startfile(path)
        except OSError as exc:
            self.host.isler.fail(tr("Açılamadı: {0}", exc.strerror or path))

    def _menu(self) -> QMenu:
        return CamMenu(self)

    def _goster(self, menu):
        self.menu = menu
        try:
            menu.ac(QCursor.pos().x(), self.y() + UST)
        finally:
            self.menu = None
            menu.deleteLater()

    def app_menu(self, app):
        path, windows = app
        menu, pinned = self._menu(), self.ada.ayar["sabit"]
        for hwnd, title in windows[:8]:
            menu.addAction(title[:48].replace("&", "&&"), lambda h=hwnd: one_getir(h))
        if windows:
            menu.addSeparator()
        menu.addAction(tr("Yeni pencere") if windows else tr("Aç#program"), lambda: self.calistir(path))
        if path in pinned:
            index = pinned.index(path)
            menu.addAction(tr("Sabitlemeyi kaldır"), lambda: self._sabit(pinned[:index] + pinned[index + 1:]))
            if index:
                menu.addAction(tr("Sola taşı"), lambda: self._sabit(pinned[:index - 1] + [path, pinned[index - 1]] + pinned[index + 1:]))
            if index < len(pinned) - 1:
                menu.addAction(tr("Sağa taşı"), lambda: self._sabit(pinned[:index] + [pinned[index + 1], path] + pinned[index + 2:]))
        else:
            menu.addAction(tr("Çubuğa sabitle"), lambda: self._sabit([*pinned, path]))
        if windows:
            menu.addSeparator()
            menu.addAction(tr("Pencereyi kapat") if len(windows) == 1 else tr("Hepsini kapat"), lambda: self.kapat_hepsi(windows))
        self._goster(menu)

    def kapat_hepsi(self, windows):
        """Kapat düğmesine basmakla aynı; kaydedilmemiş iş varsa program sorar."""
        for hwnd, _title in windows:
            user32.PostMessageW(hwnd, 0x10, 0, 0)

    def _sabit(self, pins):
        self.ada.ayar["sabit"] = pins
        self.ada.kaydet()
        self.listele()

    def genel_menu(self):
        menu = self._menu()
        menu.addAction(tr("Uygulama ekle…"), self.ekle)
        menu.addAction(tr("Görev Yöneticisi"), lambda: islem.launch("taskmgr.exe"))
        menu.addAction(tr("Ada ayarları"), lambda: self.ada.centik.ac("ayar"))
        menu.addSeparator()
        menu.addAction(
            tr("Orijinal başlat çubuğuna dön") if self.ada.ayar["baslat"] else tr("Windows başlat çubuğunun yerine geç"),
            self.ada.baslat_degis,
        )
        # Nesne kendini kapatacağı için menü bittikten sonra çalışır.
        menu.addAction(tr("Ada'yı kapat"), lambda: QTimer.singleShot(50, self.ada.ac_kapa))
        self._goster(menu)

    def ekle(self):
        start = os.path.join(os.environ.get("PROGRAMDATA", ""), r"Microsoft\Windows\Start Menu\Programs")
        path, _kind = QFileDialog.getOpenFileName(None, tr("Uygulama ekle"), start, tr("Programlar") + " (*.exe *.lnk)")
        if path:
            target = QFileInfo(path).symLinkTarget() or path
            path = str(Path(target if target.lower().endswith(".exe") else path))
            if path not in self.ada.ayar["sabit"]:
                self._sabit([*self.ada.ayar["sabit"], path])
