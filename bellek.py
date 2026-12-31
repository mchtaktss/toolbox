"""RAM boşaltma: ölçüm, boşta duran belleği geri alma, uygulama kapatma ve penceresi."""

from __future__ import annotations

import ctypes
import os
import time
from ctypes import wintypes

import psutil
from PySide6.QtCore import QRectF, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QLabel, QListWidget, QListWidgetItem, QProgressBar, QStyle, QStyledItemDelegate

import cam
import dil
import pencereler as pen
from dil import tr

MB = 1024 * 1024
RENK = "#2FD08A"
# Windows'un kendi kabuğu; listede görünmez ve kapatılmaz.
KABUK = {
    "explorer.exe", "applicationframehost.exe", "textinputhost.exe", "shellexperiencehost.exe",
    "startmenuexperiencehost.exe", "searchhost.exe", "lockapp.exe", "toolbox.exe",
}

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")
version = ctypes.WinDLL("version")

ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [ENUM, wintypes.LPARAM]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetForegroundWindow.restype = wintypes.HWND
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
psapi.EmptyWorkingSet.argtypes = [wintypes.HANDLE]
dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
version.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.c_void_p]
version.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
version.VerQueryValueW.argtypes = [
    ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.UINT)
]


def boyut(value: float) -> str:
    text = f"{value / MB / 1024:.1f} GB" if value >= 1000 * MB else f"{value / MB:.0f} MB"
    return dil.sayi(text)


def _pid(hwnd) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def _windows() -> dict[int, list[int]]:
    """Kullanıcının gördüğü pencereler: süreç no -> pencereler."""
    found: dict[int, list[int]] = {}

    def each(hwnd, _param):
        if user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd):
            cloaked = wintypes.DWORD()
            dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), 4)
            if not cloaked.value:
                found.setdefault(_pid(hwnd), []).append(hwnd)
        return True

    user32.EnumWindows(ENUM(each), 0)
    return found


def _title(path: str) -> str:
    """Programın kendi adı (chrome.exe yerine Google Chrome)."""
    plain = os.path.splitext(os.path.basename(path))[0]
    size = version.GetFileVersionInfoSizeW(path, None)
    if not size:
        return plain
    data = ctypes.create_string_buffer(size)
    where, length = ctypes.c_void_p(), wintypes.UINT()
    if not version.GetFileVersionInfoW(path, 0, size, data):
        return plain
    if not version.VerQueryValueW(data, r"\VarFileInfo\Translation", ctypes.byref(where), ctypes.byref(length)) or length.value < 4:
        return plain
    lang, page = ctypes.cast(where, ctypes.POINTER(wintypes.WORD))[0:2]
    key = f"\\StringFileInfo\\{lang:04x}{page:04x}\\FileDescription"
    if not version.VerQueryValueW(data, key, ctypes.byref(where), ctypes.byref(length)) or not length.value:
        return plain
    return ctypes.wstring_at(where).strip() or plain


def _same_exe(path: str) -> list[psutil.Process]:
    out = []
    for process in psutil.process_iter(["exe"]):
        if (process.info["exe"] or "").lower() == path.lower():
            out.append(process)
    return out


def uygulamalar() -> list[dict]:
    """Açık penceresi olan programlar, en çok RAM kullanandan başlayarak."""
    paths = {}
    for pid in _windows():
        try:
            path = psutil.Process(pid).exe()
        except psutil.Error:
            continue
        if pid != os.getpid() and os.path.basename(path).lower() not in KABUK:
            paths[path.lower()] = path
    totals = dict.fromkeys(paths, 0)
    for process in psutil.process_iter(["exe"]):
        key = (process.info["exe"] or "").lower()
        if key in totals:
            try:
                # uss: yalnız o programa ait olan, kapanınca gerçekten boşalan bellek.
                totals[key] += process.memory_full_info().uss
            except psutil.Error:
                pass
    out = [dict(yol=paths[key], ad=_title(paths[key]), bellek=total) for key, total in totals.items() if total]
    return sorted(out, key=lambda a: -a["bellek"])


def kapat(paths: list[str], bekle: float = 4) -> dict:
    """Önce normal kapanma isteği gönderir; süre bitince açık kalanı zorla sonlandırır."""
    before = psutil.virtual_memory().available
    wanted = {p.lower() for p in paths if os.path.basename(p).lower() not in KABUK}
    for pid, handles in _windows().items():
        try:
            path = psutil.Process(pid).exe().lower()
        except psutil.Error:
            continue
        if path in wanted:
            for hwnd in handles:
                user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
    left, end = [p for p in paths if p.lower() in wanted], time.monotonic() + bekle
    while left and time.monotonic() < end:
        time.sleep(0.25)
        left = [p for p in left if _same_exe(p)]
    forced = [process for path in left for process in _same_exe(path) if process.pid != os.getpid()]
    for process in forced:
        try:
            process.kill()
        except psutil.Error:
            pass  # Yönetici olarak açılmış program; aşağıda bildirilir.
    psutil.wait_procs(forced, timeout=3)
    time.sleep(0.3)
    return dict(once=before, sonra=psutil.virtual_memory().available, kalan=[_title(p) for p in left if _same_exe(p)])


def bosalt() -> dict:
    """Arka plandaki programların o an kullanmadığı belleği Windows'a geri verir.

    Öndeki programa dokunulmaz, yoksa kullanıcının işi takılır.
    """
    before = psutil.virtual_memory().available
    skip = {os.getpid()}
    # Öndeki pencere Toolbox'ın kendisidir; korunacak olan onun hemen arkasındaki programdır.
    for pid in _windows():
        try:
            front = psutil.Process(pid).exe()
        except psutil.Error:
            continue
        if pid != os.getpid() and os.path.basename(front).lower() not in KABUK:
            skip.update(p.pid for p in _same_exe(front))
            break
    count = 0
    for process in psutil.process_iter(["name", "memory_info"]):
        info = process.info["memory_info"]
        # Başlat çubuğu ve gezgin boşaltılırsa masaüstü birkaç saniye takılır.
        if process.pid in skip or info is None or info.rss < 15 * MB or (process.info["name"] or "").lower() in KABUK:
            continue
        handle = kernel32.OpenProcess(0x0100 | 0x1000, False, process.pid)
        if handle:
            count += bool(psapi.EmptyWorkingSet(handle))
            kernel32.CloseHandle(handle)
    # Programlar gereken kısmı hemen geri alır; ölçüm ondan sonra yapılır ki rakam gerçek olsun.
    time.sleep(3)
    return dict(once=before, sonra=psutil.virtual_memory().available, sayi=count)


class _Is(QThread):
    done = Signal(object, str)

    def __init__(self, fn):
        super().__init__()
        self._fn = fn

    def run(self):
        try:
            self.done.emit(self._fn(), "")
        except Exception as exc:
            self.done.emit(None, str(exc) or exc.__class__.__name__)


class _Satir(QStyledItemDelegate):
    """Yuvarlak onay işareti, program adı ve kullandığı RAM."""

    def __init__(self, dark):
        super().__init__()
        self.ink = QColor(255, 255, 255) if dark else QColor(18, 22, 32)

    def sizeHint(self, _option, _index):
        return QSize(100, 36)

    def paint(self, p, option, index):
        app = index.data(Qt.ItemDataRole.UserRole)
        # Qt burada sayı verir; doğrudan CheckState ile karşılaştırılınca hep "seçili değil" çıkıyordu.
        on = Qt.CheckState(index.data(Qt.ItemDataRole.CheckStateRole)) == Qt.CheckState.Checked
        over = bool(option.state & QStyle.StateFlag.State_MouseOver)
        r = QRectF(option.rect).adjusted(2, 2, -8, -2)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if on or over:
            p.setPen(QPen(QColor(RENK), 1.6) if on else Qt.PenStyle.NoPen)
            p.setBrush(cam.with_alpha(QColor(RENK), 0.38) if on else cam.with_alpha(self.ink, 0.08))
            p.drawRoundedRect(r, 11, 11)
        dot = QRectF(r.x() + 9, r.center().y() - 10, 20, 20)
        p.setPen(QPen(QColor(RENK) if on else cam.with_alpha(self.ink, 0.45), 1.5))
        p.setBrush(QColor(RENK) if on else Qt.BrushStyle.NoBrush)
        p.drawEllipse(dot)
        if on:
            cam.draw_icon(p, dot.center().x(), dot.center().y(), "\ue73e", 13, QColor("white"))
        p.setPen(self.ink)
        p.setFont(cam.text_font(13.5, QFont.Weight.DemiBold))
        name = p.fontMetrics().elidedText(app["ad"], Qt.TextElideMode.ElideRight, int(r.width() - 130))
        p.drawText(r.adjusted(38, 0, -90, 0), Qt.AlignmentFlag.AlignVCenter, name)
        p.drawText(r.adjusted(0, 0, -12, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, boyut(app["bellek"]))
        p.restore()


class BellekPenceresi(pen.GlassDialog):
    def __init__(self):
        super().__init__(480, 430, accent=RENK, ustte=False)  # Programların "kaydedilsin mi?" sorusunu örtmesin.
        self.job = None
        self.heading(tr("RAM boşalt"))
        self.durum = QLabel()
        self.box.addWidget(self.durum)
        self.cubuk = QProgressBar()
        self.cubuk.setTextVisible(False)
        self.cubuk.setFixedHeight(10)
        ink = "255,255,255" if self.dark else "18,22,32"
        self.cubuk.setStyleSheet(
            f"QProgressBar {{ background: rgba({ink},0.14); border: none; border-radius: 5px; }}"
            f"QProgressBar::chunk {{ background: {RENK}; border-radius: 5px; }}"
        )
        self.box.addWidget(self.cubuk)
        self.bilgi = QLabel(tr("En çok RAM kullanan açık programlar. Kapatmak istediğini işaretle."))
        self.bilgi.setObjectName("alt")
        self.bilgi.setWordWrap(True)
        self.box.addWidget(self.bilgi)
        self.liste = QListWidget()
        self.liste.setItemDelegate(_Satir(self.dark))
        self.liste.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.liste.setMouseTracking(True)
        self.liste.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
        self.liste.itemClicked.connect(self._isaretle)
        self.box.addWidget(self.liste, 1)
        _kapat, *self.islemler = self.buttons((tr("Kapat"), self.reject, False), (tr("Seçilenleri kapat"), self.sec_kapat, False), (tr("RAM'i boşalt"), self.temizle, True))
        self.saat = QTimer(self, interval=1500, timeout=self.olc)
        self.olc()
        self.yenile()

    def showEvent(self, event):
        super().showEvent(event)
        self.saat.start()

    def olc(self):
        ram = psutil.virtual_memory()
        self.cubuk.setValue(round(ram.percent))
        self.durum.setText(tr("%{0} dolu   ·   {1} boş   ·   toplam {2}", f'{ram.percent:.0f}', boyut(ram.available), boyut(ram.total)))

    def _isaretle(self, item):
        on = item.checkState() == Qt.CheckState.Checked
        item.setCheckState(Qt.CheckState.Unchecked if on else Qt.CheckState.Checked)
        self._say()

    def _secilen(self) -> list[dict]:
        items = [self.liste.item(i) for i in range(self.liste.count())]
        return [i.data(Qt.ItemDataRole.UserRole) for i in items if i.checkState() == Qt.CheckState.Checked]

    def _say(self):
        """Kaç programın seçili olduğu düğmede yazar."""
        count = len(self._secilen())
        self.islemler[0].setText(tr("Seçilenleri kapat") + (f" ({count})" if count else ""))

    def _calis(self, fn, sonra):
        if self.job is not None:
            return

        def bitti(result, error):
            self.job.wait()
            self.job = None
            for button in self.islemler:
                button.setEnabled(True)
            self.olc()
            self.bilgi.setText(error) if error else sonra(result)

        # İş sürerken düğmeler sönük durur; basıp yanıt alamamak "dondu" sanılıyordu.
        for button in self.islemler:
            button.setEnabled(False)
        self.job = _Is(fn)
        self.job.done.connect(bitti, Qt.ConnectionType.QueuedConnection)
        self.job.start()

    def yenile(self):
        self._calis(uygulamalar, self._doldur)

    def _doldur(self, apps):
        marked = {app["yol"] for app in self._secilen()}
        place = self.liste.verticalScrollBar().value()
        self.liste.clear()
        for app in apps:
            item = QListWidgetItem()
            item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            item.setData(Qt.ItemDataRole.UserRole, app)
            item.setCheckState(Qt.CheckState.Checked if app["yol"] in marked else Qt.CheckState.Unchecked)
            self.liste.addItem(item)
        self.liste.verticalScrollBar().setValue(place)
        self._say()

    @staticmethod
    def _fark(result) -> str:
        gain = result["sonra"] - result["once"]
        if gain < 50 * MB:
            return tr("Boşaltılacak kayda değer bir şey yoktu.")
        return tr("{0} boşaldı. Boş RAM {1} → {2}.", boyut(gain), boyut(result['once']), boyut(result['sonra']))

    def temizle(self):
        if self.job is None:
            self.bilgi.setText(tr("Boşaltılıyor…"))
            self._calis(bosalt, lambda r: (self.bilgi.setText(self._fark(r)), self.yenile()))

    def sec_kapat(self):
        apps = self._secilen()
        if self.job is not None:
            return
        if not apps:
            self.bilgi.setText(tr("Önce listeden kapatmak istediğin programı işaretle."))
            return
        names = ", ".join(a["ad"] for a in apps)
        if not pen.confirm(tr("Programlar kapatılsın mı?"), tr("{0}\nKapanmayan zorla kapatılır, kaydedilmemiş iş kaybolur.", names), tr("Kapat"), sahip=self):
            return

        def bitti(result):
            text = tr("{0} kapatıldı.", names)
            if result["sonra"] - result["once"] >= 50 * MB:
                text += " " + self._fark(result)
            if result["kalan"]:
                text = tr("{0} kapatılamadı; yönetici olarak açılmış olabilir.", ", ".join(result["kalan"]))
            self.bilgi.setText(text)
            self.yenile()

        self.bilgi.setText(tr("Kapatılıyor…"))
        self._calis(lambda: kapat([a["yol"] for a in apps]), bitti)

    def done(self, code):
        # Süren iş arkada biter; pencereyi o zamana dek Islemler.arac_ac tutar.
        self.saat.stop()
        super().done(code)
