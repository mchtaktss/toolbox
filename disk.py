"""Disk durumu: her sürücünün ayrıntısı ve en büyük dosyaları."""

from __future__ import annotations

import ctypes
import heapq
import json
import os
import shutil
import string
import threading
import time
from datetime import datetime

from PySide6.QtCore import QRectF, QSize, Qt, QThread, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QProgressBar, QPushButton, QStyledItemDelegate, QStyle

import cam
import dil
import islem
import pencereler as pen
from bellek import _Is, boyut
from dil import tr

RENK = "#4C8DFF"
ADET = 100
TUR = {2: tr("Çıkarılabilir"), 3: tr("Yerel disk"), 4: tr("Ağ sürücüsü")}

FIZIKSEL = r"""
$ErrorActionPreference = 'Stop'
$diskler = @{}
Get-PhysicalDisk | ForEach-Object { $diskler["$($_.DeviceId)"] = $_ }
$liste = Get-Partition | Where-Object { [int]$_.DriveLetter } | ForEach-Object {
  $d = $diskler["$($_.DiskNumber)"]
  [pscustomobject]@{ harf = "$($_.DriveLetter)"; model = "$($d.FriendlyName)"; tip = "$($d.MediaType)"; yol = "$($d.BusType)"; saglik = "$($d.HealthStatus)" }
}
ConvertTo-Json -Compress @($liste)
"""
SAGLIK = {"Healthy": tr("sağlam"), "Warning": tr("uyarı veriyor"), "Unhealthy": tr("arızalı")}


def suruculer() -> list[dict]:
    kernel32 = ctypes.windll.kernel32
    out = []
    for letter in string.ascii_uppercase:
        root = f"{letter}:\\"
        kind = kernel32.GetDriveTypeW(root)
        if kind not in TUR:
            continue
        try:
            usage = shutil.disk_usage(root)
        except OSError:
            continue
        name, system = ctypes.create_unicode_buffer(261), ctypes.create_unicode_buffer(261)
        kernel32.GetVolumeInformationW(root, name, 261, None, None, None, system, 261)
        out.append(dict(harf=letter, kok=root, tur=TUR[kind], ad=name.value, sistem=system.value,
                        toplam=usage.total, bos=usage.free, dolu=usage.total - usage.free, fiziksel=""))
    try:
        rows = json.loads(islem.run_ps(FIZIKSEL, timeout=20) or "[]")
    except (RuntimeError, ValueError):
        rows = []  # Model bilgisi okunamasa da doluluk gösterilir.
    for row in rows:
        kind = row["tip"] if row["tip"] in ("SSD", "HDD") else ""
        parts = [row["model"], " ".join(p for p in (row["yol"], kind) if p)]
        if row["saglik"] in SAGLIK:
            parts.append(tr("disk ") + SAGLIK[row["saglik"]])
        for drive in out:
            if drive["harf"] == row["harf"]:
                drive["fiziksel"] = "  ·  ".join(p for p in parts if p)
    return out


class Tarama(QThread):
    """Sürücüyü gezer, en büyük dosyaları bulur. ilerleme: (sonuç, bitti mi)"""

    ilerleme = Signal(object, bool)

    def __init__(self, root: str, count: int = ADET, workers: int = 8):
        super().__init__()
        self.root, self.count, self.workers, self.stop = root, count, workers, False
        self.lock = threading.Lock()
        self.stack = [root]
        self.busy = self.files = self.closed = 0
        self.heap: list[tuple] = []
        self.seen: set[tuple] = set()

    def result(self) -> dict:
        with self.lock:
            rows = [dict(yol=p, boyut=s, tarih=t) for s, p, t in sorted(self.heap, reverse=True)]
            return dict(dosyalar=rows, sayi=self.files, kapali=self.closed)

    def run(self):
        threads = [threading.Thread(target=self._work, daemon=True) for _ in range(self.workers)]
        for thread in threads:
            thread.start()
        told = time.monotonic()
        while any(thread.is_alive() for thread in threads):
            time.sleep(0.05)
            if not self.stop and time.monotonic() - told > 1:
                told = time.monotonic()
                self.ilerleme.emit(self.result(), False)
        if not self.stop:
            self.ilerleme.emit(self.result(), True)

    def _work(self):
        while not self.stop:
            with self.lock:
                folder = self.stack.pop() if self.stack else None
                if folder is None and not self.busy:
                    return
                self.busy += folder is not None
            if folder is None:
                time.sleep(0.003)  # Başka iş parçacığı yeni klasör bulabilir.
                continue
            folders, files, closed = [], 0, 0
            try:
                with os.scandir(folder) as entries:
                    for entry in entries:
                        try:
                            info = entry.stat(follow_symlinks=False)
                            if entry.is_dir(follow_symlinks=False):
                                # Bağlantı klasörleri izlenmez, yoksa aynı dosya iki kez sayılır.
                                if info.st_reparse_tag not in (0xA0000003, 0xA000000C):
                                    folders.append(entry.path)
                                continue
                        except OSError:
                            continue
                        files += 1
                        if len(self.heap) < self.count or info.st_size > self.heap[0][0]:
                            self._offer(entry.path, info)
            except OSError:
                closed = 1
            with self.lock:
                self.stack.extend(folders)
                self.files += files
                self.closed += closed
                self.busy -= 1

    def _offer(self, path, info):
        # Yalnız bulutta duran (OneDrive) dosya diskte yer kaplamaz.
        if not info.st_size or info.st_file_attributes & (0x400000 | 0x1000):
            return
        key = None
        try:
            real = os.stat(path, follow_symlinks=False)
            if real.st_nlink > 1:
                key = (real.st_dev, real.st_ino)
        except OSError:
            pass  # pagefile.sys gibi kilitli dosyalar yine listelenir.
        with self.lock:
            if key in self.seen:
                return
            if key:
                self.seen.add(key)
            item = (info.st_size, path, info.st_mtime)
            if len(self.heap) < self.count:
                heapq.heappush(self.heap, item)
            elif item > self.heap[0]:
                heapq.heapreplace(self.heap, item)


class _Satir(QStyledItemDelegate):
    def __init__(self, dark):
        super().__init__()
        self.ink = QColor(255, 255, 255) if dark else QColor(18, 22, 32)

    def sizeHint(self, _option, _index):
        return QSize(100, 46)

    def paint(self, p, option, index):
        row = index.data(Qt.ItemDataRole.UserRole)
        r = QRectF(option.rect).adjusted(2, 2, -8, -2)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if option.state & QStyle.StateFlag.State_MouseOver:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(cam.with_alpha(QColor(RENK), 0.3))
            p.drawRoundedRect(r, 11, 11)
        folder, name = os.path.split(row["yol"])
        width = int(r.width() - 120)
        p.setPen(self.ink)
        p.setFont(cam.text_font(13.5, QFont.Weight.DemiBold))
        p.drawText(r.adjusted(12, 4, -100, -20), Qt.AlignmentFlag.AlignVCenter,
                   p.fontMetrics().elidedText(name, Qt.TextElideMode.ElideMiddle, width))
        p.drawText(r.adjusted(0, 4, -12, -20), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, boyut(row["boyut"]))
        p.setPen(cam.with_alpha(self.ink, 0.68))
        p.setFont(cam.text_font(11.5))
        p.drawText(r.adjusted(12, 21, -100, -3), Qt.AlignmentFlag.AlignVCenter,
                   p.fontMetrics().elidedText(folder, Qt.TextElideMode.ElideMiddle, width))
        try:
            date = datetime.fromtimestamp(row["tarih"]).strftime(tr("%d.%m.%Y"))
        except (OSError, ValueError, OverflowError):
            date = ""
        p.drawText(r.adjusted(0, 21, -12, -3), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, date)
        p.restore()


class DiskPenceresi(pen.GlassDialog):
    def __init__(self):
        super().__init__(600, 560, accent=RENK, ustte=False)
        self.scan = None
        self.drive = None
        self.found = {}  # Bitmiş taramalar: sürücü harfi -> sonuç.
        self.heading(tr("Disk durumu"))
        self.tabs = QHBoxLayout()
        self.box.addLayout(self.tabs)
        self.durum = QLabel(tr("Sürücüler okunuyor…"))
        self.box.addWidget(self.durum)
        self.cubuk = QProgressBar()
        self.cubuk.setTextVisible(False)
        self.cubuk.setFixedHeight(10)
        self.box.addWidget(self.cubuk)
        self.ayrinti = QLabel()
        self.ayrinti.setObjectName("alt")
        self.ayrinti.setWordWrap(True)
        self.box.addWidget(self.ayrinti)
        self.bilgi = QLabel()
        self.bilgi.setWordWrap(True)
        self.box.addWidget(self.bilgi)
        self.liste = QListWidget()
        self.liste.setItemDelegate(_Satir(self.dark))
        self.liste.setMouseTracking(True)
        self.liste.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.liste.itemClicked.connect(self._goster)
        self.box.addWidget(self.liste, 1)
        self.buttons((tr("Yeniden tara"), self.yenile, False), (tr("Kapat"), self.accept, True))
        self.job = _Is(suruculer)
        self.job.done.connect(self._geldi)
        self.job.start()

    def _geldi(self, drives, error):
        if error or not drives:
            self.durum.setText(error or tr("Sürücü bulunamadı."))
            return
        for drive in drives if len(drives) > 1 else []:
            button = QPushButton(f"{drive['harf']}:")
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.setAutoDefault(False)
            button.setStyleSheet(f"QPushButton:checked {{ background: {RENK}; color: white; }}")
            button.setChecked(drive is drives[0])
            button.clicked.connect(lambda _c=False, d=drive: self.sec(d))
            self.tabs.addWidget(button)
        self.tabs.addStretch(1)
        self.sec(drives[0])

    def sec(self, drive):
        self.drive = drive
        percent = 100 * drive["dolu"] / max(1, drive["toplam"])
        color = "#FF5A5F" if percent >= 90 else "#FFB020" if percent >= 75 else RENK
        ink = "255,255,255" if self.dark else "18,22,32"
        self.cubuk.setStyleSheet(
            f"QProgressBar {{ background: rgba({ink},0.14); border: none; border-radius: 5px; }}"
            f"QProgressBar::chunk {{ background: {color}; border-radius: 5px; }}"
        )
        self.cubuk.setValue(round(percent))
        self.durum.setText(
            tr("{0}:   %{1} dolu   ·   {2} kullanılan   ·   {3} boş   ·   toplam {4}", drive['harf'], f'{percent:.0f}', boyut(drive['dolu']), boyut(drive['bos']), boyut(drive['toplam']))
        )
        self.ayrinti.setText("  ·  ".join(x for x in (drive["ad"], drive["tur"], drive["sistem"], drive["fiziksel"]) if x))
        self._dur()
        self.liste.clear()
        if drive["harf"] in self.found:
            self._yaz(self.found[drive["harf"]], True)
            return
        self.bilgi.setText(tr("En büyük dosyalar aranıyor…"))
        self.scan = Tarama(drive["kok"], workers=8 if "SSD" in drive["fiziksel"] else 3)
        self.scan.ilerleme.connect(self._yaz)
        self.scan.start()

    def _dur(self):
        if self.scan is not None:
            self.scan.ilerleme.disconnect(self._yaz)
            self.scan.stop = True
            self.scan.wait()
            self.scan = None

    def yenile(self):
        if self.drive is not None:
            self.found.pop(self.drive["harf"], None)
            usage = shutil.disk_usage(self.drive["kok"])
            self.drive.update(toplam=usage.total, bos=usage.free, dolu=usage.total - usage.free)
            self.sec(self.drive)

    def _yaz(self, result, finished):
        count = f"{result['sayi']:,}".replace(",", dil.BINLIK)
        if finished:
            self.found[self.drive["harf"]] = result
            text = tr("En büyük {0} dosya  ({1} dosya tarandı). Tıklayınca klasöründe gösterir.", len(result['dosyalar']), count)
            if result["kapali"]:
                text += tr(" Yönetici izni isteyen {0} klasöre bakılamadı.", result['kapali'])
        else:
            text = tr("Taranıyor… {0} dosyaya bakıldı.", count)
        self.bilgi.setText(text)
        place = self.liste.verticalScrollBar().value()
        self.liste.clear()
        for row in result["dosyalar"]:
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, row)
            item.setToolTip(row["yol"])
            self.liste.addItem(item)
        self.liste.verticalScrollBar().setValue(place)

    def _goster(self, item):
        islem.reveal(item.data(Qt.ItemDataRole.UserRole)["yol"])

    def done(self, code):
        # Süren iş bitmeden pencere silinirse Qt uygulamayı kapatır.
        self.hide()
        self._dur()
        self.job.wait()
        super().done(code)
