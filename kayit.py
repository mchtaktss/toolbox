"""Ekran kaydı: tam ekran ya da seçilen alan, bilgisayar sesi ve mikrofonla MP4."""

from __future__ import annotations

import audioop
import ctypes
import threading
import time
from ctypes import wintypes
from pathlib import Path

from PySide6.QtCore import QByteArray, QEventLoop, QObject, QPointF, QRect, QRectF, Qt, QThread, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter
from PySide6.QtMultimedia import (
    QAudioBuffer,
    QAudioBufferInput,
    QAudioFormat,
    QMediaCaptureSession,
    QMediaFormat,
    QMediaRecorder,
    QScreenCapture,
    QVideoFrame,
    QVideoFrameInput,
    QVideoSink,
)

import cam
import islem
import yuzey
from dil import tr

HIZ = 48000  # Kayıttaki ses: saniyede 48000 örnek, iki kanal, 16 bit.
KARE = 30
PARCA = 0.04  # Sesin karıştırılma aralığı, saniye.


class _Kaynak:
    """Tek ses kaynağı. Gelen sesi 48 kHz iki kanala çevirip biriktirir."""

    def __init__(self, audio, info):
        import pyaudiowpatch as pa

        self.channels = max(1, min(2, int(info["maxInputChannels"])))
        self.all_channels = int(info["maxInputChannels"]) if info.get("isLoopbackDevice") else self.channels
        self.rate = int(info["defaultSampleRate"])
        self.data, self.state = bytearray(), None
        self.lock = threading.Lock()
        self.stream = audio.open(
            format=pa.paInt16, channels=self.all_channels, rate=self.rate, input=True,
            input_device_index=info["index"], frames_per_buffer=int(self.rate * 0.02),
            stream_callback=self._geldi,
        )
        self.go_on = pa.paContinue

    def _geldi(self, data, _count, _when, _status):
        if self.all_channels > 2:  # 5.1 gibi düzende ilk iki kanal ön sol ve sağdır.
            step = self.all_channels * 2
            data = b"".join(data[i:i + 4] for i in range(0, len(data), step))
        elif self.all_channels == 1:
            data = audioop.tostereo(data, 2, 1, 1)
        if self.rate != HIZ:
            data, self.state = audioop.ratecv(data, 2, 2, self.rate, HIZ, self.state)
        with self.lock:
            self.data += data
            # Saatler birbirinden kayarsa birikme olmasın.
            if len(self.data) > HIZ * 4:
                del self.data[: len(self.data) - HIZ * 2]
        return None, self.go_on

    def al(self, size: int) -> bytes:
        """İstenen kadar ses; çalan bir şey yoksa sessizlikle tamamlar."""
        with self.lock:
            part = bytes(self.data[:size])
            del self.data[:size]
        return part.ljust(size, b"\0")

    def bosalt(self):
        with self.lock:
            self.data.clear()

    def kapat(self):
        try:
            self.stream.stop_stream()
            self.stream.close()
        except OSError:
            pass


class Ses(QObject):
    """Bilgisayar sesi ile mikrofonu karıştırır; duraklatınca zaman da durur."""

    parca = Signal(bytes)

    def __init__(self, sistem: bool, mikrofon: bool):
        super().__init__()
        import pyaudiowpatch as pa

        self.audio = pa.PyAudio()
        self.kaynaklar, self.eksik = [], []
        for on, find, name in (
            (sistem, self.audio.get_default_wasapi_loopback, tr("bilgisayar sesi")),
            (mikrofon, self._mikrofon, tr("mikrofon")),
        ):
            if on:
                try:
                    self.kaynaklar.append(_Kaynak(self.audio, find()))
                except (OSError, LookupError, ValueError):
                    self.eksik.append(name)
        self.dur = threading.Event()
        self.bekle = False
        self.is_ = None

    def _mikrofon(self):
        import pyaudiowpatch as pa

        api = self.audio.get_host_api_info_by_type(pa.paWASAPI)
        if api["defaultInputDevice"] < 0:
            raise LookupError
        return self.audio.get_device_info_by_index(api["defaultInputDevice"])

    def basla(self):
        self.is_ = threading.Thread(target=self._dongu, daemon=True)
        self.is_.start()

    def _dongu(self):
        for kaynak in self.kaynaklar:
            kaynak.bosalt()
        start, sent = time.perf_counter(), 0
        while not self.dur.wait(PARCA):
            now = time.perf_counter()
            if self.bekle:
                for kaynak in self.kaynaklar:
                    kaynak.bosalt()
                start = now - sent / HIZ
                continue
            count = int((now - start) * HIZ) - sent
            sent += count
            parts = [k.al(count * 4) for k in self.kaynaklar]
            mixed = parts[0]
            for part in parts[1:]:
                mixed = audioop.add(mixed, part, 2)
            self.parca.emit(mixed)

    def bitir(self):
        self.dur.set()
        if self.is_:
            self.is_.join(1)
        for kaynak in self.kaynaklar:
            kaynak.kapat()
        self.audio.terminate()


class _ImlecBilgi(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("flags", wintypes.DWORD), ("cursor", wintypes.HANDLE), ("pos", wintypes.POINT)]


class _SimgeBilgi(ctypes.Structure):
    _fields_ = [("icon", wintypes.BOOL), ("x", wintypes.DWORD), ("y", wintypes.DWORD), ("mask", wintypes.HANDLE), ("color", wintypes.HANDLE)]


class _Imlec:
    """Fare imlecini kareye çizer; Windows'un verdiği ekran görüntüsünde imleç bulunmaz."""

    BOY = 192  # Büyütülmüş imleçler de sığsın.

    def __init__(self, origin):
        self.origin = origin
        self.user, self.gdi = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
        self.user.GetIconInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
        self.user.DrawIconEx.argtypes = [
            wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.HANDLE, ctypes.c_int, ctypes.c_int, wintypes.UINT, wintypes.HANDLE, wintypes.UINT,
        ]
        self.gdi.CreateCompatibleDC.restype = wintypes.HDC
        self.gdi.CreateDIBSection.restype = self.gdi.SelectObject.restype = wintypes.HANDLE
        self.gdi.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.UINT, ctypes.c_void_p, wintypes.HANDLE, wintypes.DWORD]
        self.gdi.SelectObject.argtypes = [wintypes.HDC, wintypes.HANDLE]
        self.gdi.DeleteObject.argtypes = [wintypes.HANDLE]
        self.gdi.DeleteDC.argtypes = [wintypes.HDC]
        head = (ctypes.c_uint32 * 11)(40, self.BOY, (1 << 32) - self.BOY, 1 | 32 << 16)
        bits = ctypes.c_void_p()
        self.dc = self.gdi.CreateCompatibleDC(None)
        self.bitmap = self.gdi.CreateDIBSection(self.dc, head, 0, ctypes.byref(bits), None, 0)
        self.old = self.gdi.SelectObject(self.dc, self.bitmap)
        self.memory = (ctypes.c_ubyte * (self.BOY * self.BOY * 4)).from_address(bits.value)
        self.image = QImage(self.memory, self.BOY, self.BOY, self.BOY * 4, QImage.Format.Format_RGB32)
        self.shape, self.hot = None, (0, 0)

    def ciz(self, frame: QImage, area: QRect):
        info = _ImlecBilgi()
        info.size = ctypes.sizeof(info)
        if not self.user.GetCursorInfo(ctypes.byref(info)) or info.flags != 1:
            return  # İmleç gizli: oyunda ya da yazı yazarken.
        if info.cursor != self.shape:
            detail = _SimgeBilgi()
            if not self.user.GetIconInfo(info.cursor, ctypes.byref(detail)):
                return
            self.shape, self.hot = info.cursor, (detail.x, detail.y)
            for item in (detail.mask, detail.color):
                if item:
                    self.gdi.DeleteObject(item)
        x = info.pos.x - self.origin.x() - area.x() - self.hot[0]
        y = info.pos.y - self.origin.y() - area.y() - self.hot[1]
        if not QRect(x, y, self.BOY, self.BOY).intersects(frame.rect()):
            return
        # Yazı imleci altındaki rengi ters çevirir; bu yüzden önce zemin kopyalanır.
        painter = QPainter(self.image)
        painter.fillRect(self.image.rect(), QColor("black"))
        painter.drawImage(0, 0, frame, x, y, self.BOY, self.BOY)
        painter.end()
        self.user.DrawIconEx(self.dc, 0, 0, info.cursor, 0, 0, 0, None, 3)
        self.gdi.GdiFlush()
        painter = QPainter(frame)
        painter.drawImage(x, y, self.image)
        painter.end()

    def kapat(self):
        self.image = None
        self.gdi.SelectObject(self.dc, self.old)
        self.gdi.DeleteObject(self.bitmap)
        self.gdi.DeleteDC(self.dc)


class _Kirp(QObject):
    """Kareyi ayrı iş parçacığında keser ve imleci ekler; arayüz takılmaz."""

    hazir = Signal(object)

    def __init__(self, area: QRect | None, origin):
        super().__init__()
        self.area = area  # None: bütün ekran.
        self.imlec = _Imlec(origin)
        self.last = 0.0

    @Slot(object)
    def kes(self, frame):
        now = time.perf_counter()
        if now - self.last < 0.8 / KARE or not frame.isValid():
            return
        self.last = now
        if not frame.map(QVideoFrame.MapMode.ReadOnly):
            return
        stride = frame.bytesPerLine(0)
        a = self.area or QRect(0, 0, frame.width() // 2 * 2, frame.height() // 2 * 2)
        whole = QImage(frame.bits(0), frame.width(), frame.height(), stride, QImage.Format.Format_RGB32)
        part = whole.copy(a)
        frame.unmap()
        self.imlec.ciz(part, a)
        out = QVideoFrame(part)
        out.setStartTime(frame.startTime())
        out.setEndTime(frame.endTime())
        self.hazir.emit(out)


class Kayit(QObject):
    """Tek kayıt. basla() ile başlar; bitti(yol, hata) ile sonuçlanır."""

    bitti = Signal(str, str)
    _kare = Signal(object)

    def __init__(self, dest: Path, screen, area: QRect | None, sistem: bool, mikrofon: bool):
        super().__init__()
        self.dest, self.hata, self.done = dest, "", False
        self.start_at, self.total, self.paused = 0.0, 0.0, False
        self.ses = Ses(sistem, mikrofon) if sistem or mikrofon else None
        self.uyari = self.ses.eksik if self.ses else []
        if self.ses and not self.ses.kaynaklar:
            self.ses.bitir()
            self.ses = None

        self.cap = QScreenCapture()
        self.cap.setScreen(screen)
        self.cap.errorOccurred.connect(lambda _e, text: self._bozuldu(text))
        self.session = QMediaCaptureSession()
        self.rec = QMediaRecorder()
        kind = QMediaFormat(QMediaFormat.FileFormat.MPEG4)
        kind.setVideoCodec(QMediaFormat.VideoCodec.H264)
        kind.setAudioCodec(QMediaFormat.AudioCodec.AAC)
        self.rec.setMediaFormat(kind)
        # Kalite kipinde Windows'un AAC kodlayıcısı sesi 16 kb/s'ye indirip boğuyor; hızlar elle verilir.
        size = area.size() if area else screen.size() * screen.devicePixelRatio()
        self.rec.setEncodingMode(QMediaRecorder.EncodingMode.AverageBitRateEncoding)
        self.rec.setVideoBitRate(max(1_500_000, min(20_000_000, int(size.width() * size.height() * KARE * 0.13))))
        self.rec.setAudioBitRate(192_000)
        self.rec.setVideoFrameRate(KARE)
        self.rec.setAudioSampleRate(HIZ)
        self.rec.setAudioChannelCount(2)
        self.rec.setOutputLocation(QUrl.fromLocalFile(str(dest)))
        self.rec.recorderStateChanged.connect(self._durum)
        self.rec.errorOccurred.connect(lambda _e, text: self._bozuldu(text))
        self.session.setRecorder(self.rec)

        # Ekran ayrı alınır, kesilir, imleç eklenir, kaydediciye kare kare verilir.
        self.take, self.sink = QMediaCaptureSession(), QVideoSink()
        self.take.setScreenCapture(self.cap)
        self.take.setVideoSink(self.sink)
        self.frames = QVideoFrameInput()
        self.session.setVideoFrameInput(self.frames)
        self.kirp, self.thread_ = _Kirp(area, screen.geometry().topLeft()), QThread()
        self.kirp.moveToThread(self.thread_)
        self.sink.videoFrameChanged.connect(self._gelen)
        self._kare.connect(self.kirp.kes)
        self.kirp.hazir.connect(self._gonder)
        self.pending = 0
        self.thread_.start()
        if self.ses:
            self.format = QAudioFormat()
            self.format.setSampleRate(HIZ)
            self.format.setChannelCount(2)
            self.format.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            self.sound = QAudioBufferInput(self.format)
            self.session.setAudioBufferInput(self.sound)
            self.ses.parca.connect(self._ses)

    def basla(self):
        self.cap.start()
        self.rec.record()
        self.start_at = time.perf_counter()
        if self.ses:
            self.ses.basla()

    def _gelen(self, frame):
        # Bilgisayar yetişemezse kare atlanır, kuyruk büyümez.
        now = time.perf_counter()
        if now - self.pending > 0.8 / KARE and not self.paused:
            self.pending = now
            self._kare.emit(frame)

    def _gonder(self, frame):
        if not self.paused and not self.done:
            self.frames.sendVideoFrame(frame)

    def _ses(self, data):
        if not self.paused and not self.done and data:
            self.sound.sendAudioBuffer(QAudioBuffer(QByteArray(data), self.format))

    @property
    def sure(self) -> float:
        return self.total + (0 if self.paused or not self.start_at else time.perf_counter() - self.start_at)

    def duraklat(self):
        if self.paused:
            self.paused, self.start_at = False, time.perf_counter()
            self.rec.record()
        else:
            self.total, self.paused = self.sure, True
            self.rec.pause()
        if self.ses:
            self.ses.bekle = self.paused

    def dur(self):
        if self.ses:
            self.ses.bitir()
            self.ses = None
        if self.rec.recorderState() == QMediaRecorder.RecorderState.StoppedState:
            self._durum(QMediaRecorder.RecorderState.StoppedState)
        else:
            self.rec.stop()

    def dur_ve_bekle(self):
        """Toolbox kapanırken dosya yarım kalmasın."""
        if self.done:
            return
        loop = QEventLoop()
        self.bitti.connect(lambda *_a: loop.quit())
        QTimer.singleShot(8000, loop.quit)
        QTimer.singleShot(0, self.dur)
        loop.exec()

    def _bozuldu(self, text):
        self.hata = self.hata or text or tr("Bilinmeyen hata")
        QTimer.singleShot(0, self.dur)

    def _durum(self, state):
        if state != QMediaRecorder.RecorderState.StoppedState or self.done:
            return
        self.done = True
        if self.ses:
            self.ses.bitir()
            self.ses = None
        self.cap.stop()
        self.thread_.quit()
        if self.thread_.wait(2000):
            self.kirp.imlec.kapat()
        ok = self.dest.exists() and self.dest.stat().st_size > 1000
        self.bitti.emit(str(self.dest) if ok else "", "" if ok else self.hata or tr("Kayıt oluşturulamadı."))


def fiziksel(rect: QRect, screen) -> QRect:
    """Ekran içindeki alanı gerçek piksele çevirir; video için kenarlar çift sayı olur."""
    k = screen.devicePixelRatio()
    x, y = int(rect.x() * k), int(rect.y() * k)
    size = screen.size() * k
    w, h = min(int(rect.width() * k), size.width() - x), min(int(rect.height() * k), size.height() - y)
    return QRect(x, y, w // 2 * 2, h // 2 * 2)


class KayitCubugu(yuzey.Yuzey):
    """Kayıt sürerken üstte duran küçük kumanda. Kayda girmez."""

    def __init__(self, kayit: Kayit, screen, area: QRect | None):
        super().__init__()
        self.kayit, self.tut = kayit, None
        self.setFixedSize(212, 66)
        g = screen.availableGeometry()
        # Ada'nın alt çubuğunun üstünde kalır.
        self.move(g.center().x() - self.width() // 2, g.bottom() - self.height() - 72)
        self.timer = QTimer(self, interval=250, timeout=self._tazele)
        self.timer.start()

    def cekimde(self, _gorunur):
        super().cekimde(False)

    def closeEvent(self, event):
        self.arka.stop()
        super().closeEvent(event)

    def _tazele(self):
        self.cam_tazele(time.monotonic(), self.tut is not None)
        self.tema.t.step(0.25)
        self.update()

    def ciz(self, p):
        r = QRectF(self.rect()).adjusted(8, 8, -8, -8)
        self.cam_ciz(cam.rounded(r, 25), r)
        blink = self.kayit.paused or int(time.time() * 2) % 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#FFB020") if self.kayit.paused else QColor(255, 69, 88, 255 if blink else 110))
        p.drawEllipse(QPointF(32, 33), 6, 6)
        self.yazi(QRectF(46, 9, 72, 48), sure_yaz(self.kayit.sure), 15, yuzey.BEYAZ, yuzey.KALIN, yuzey.SOLA)
        self.daire(136, 33, 16, "\ue768" if self.kayit.paused else "\ue769", "ara", self.kayit.duraklat, boy=13)
        self.daire(176, 33, 16, "\ue71a", "dur", self.kayit.dur, renk="#FF4558", boy=13)

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        if not self.kayan:
            self.tut = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event):
        if self.tut is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self.tut)
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self.tut = None
        super().mouseReleaseEvent(event)


def sure_yaz(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600}:{s // 60 % 60:02}:{s % 60:02}" if s >= 3600 else f"{s // 60:02}:{s % 60:02}"


def hedef() -> Path:
    folder = islem.known_folder("{18989B1D-99B5-455B-841C-AB7C74E4DDFC}") / "Toolbox"
    folder.mkdir(parents=True, exist_ok=True)
    return islem.unique(folder / tr("kayit-{0}.mp4", islem.stamp()))


def dene(folder: Path) -> None:
    """Paket denetimi: iki saniyelik sesli kayıt gerçekten oluşuyor mu?"""
    item = Kayit(folder / "deneme.mp4", QGuiApplication.primaryScreen(), None, True, False)
    out = []
    item.bitti.connect(lambda path, error: out.append(error or path))
    item.basla()
    loop = QEventLoop()
    QTimer.singleShot(2000, loop.quit)
    loop.exec()
    item.dur_ve_bekle()
    if not out or not out[0].endswith(".mp4"):
        raise RuntimeError(out)
