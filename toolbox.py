"""Toolbox — sağ kenardan çıkan sıvı cam araç çubuğu ve yuvarlak işlem halkası."""

from __future__ import annotations

import atexit
import ctypes
import json
import math
import os
import subprocess
import sys
import threading
import time
import traceback
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QGuiApplication,
    QIcon,
    QPainter,
    QPainterPath,
    QPixmap,
)
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

import ada
import araclar
import bellek
import cam
import dil
import disk
import dok
import islem
import kayit
import pencereler as pen
import sistem
from dil import tr
from eylemler import Bolum, Eylem, Islemler

SERVER = "Toolbox-" + os.environ.get("USERNAME", "user")

WIDTH = 500
BAR = 62  # Çubuğun genişliği.
GAP = 10  # Ekran kenarına uzaklık.
EDGE = 58  # İlk simgenin çubuğun ucuna uzaklığı.
BEAD = 22
SOCKET = 27
SHOULDER = 12
PAD = 26  # Pencerede çubuğun üstünde ve altında kalan boşluk.
R_IN, R_OUT, R_MID, R_HUB = 100, 178, 139, 90
PAGE = 10

ILK_HIZLI = ["not_yaz", "hatirlat", "cal", "alan", "ekran_oku", "png", "img_pdf", "renk", "ses_ac"]


def log(message: str) -> None:
    try:
        path = islem.app_data() / "gunluk.log"
        if path.exists() and path.stat().st_size > 500_000:
            path.unlink()
        with path.open("a", encoding="utf-8") as handle:
            handle.write(f"{datetime.now().isoformat(timespec='seconds')} {message}\n")
    except OSError:
        pass


KURULU = bool(getattr(sys, "frozen", False))
SURUM = "1.4.1"


def pythonw_path() -> str:
    if KURULU:
        return sys.executable
    exe = Path(sys.executable)
    quiet = exe.with_name("pythonw.exe")
    return str(quiet if quiet.exists() else exe)


def script_path() -> str:
    return "" if KURULU else str(Path(__file__).resolve())


def icon_path() -> str:
    return str(Path(__file__).resolve().with_name("toolbox.ico"))


class Cubuk(QWidget):
    hotkey = Signal()
    kayit_tusu = Signal()

    def __init__(self):
        super().__init__(None)
        self.setWindowTitle("Toolbox")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAcceptDrops(True)

        self.log = log
        self.restart = False
        self.files: list[str] = []
        self.state = {"sabit": False, "y": None, "buzlu": False, "gorunur": False, "tema": "oto", "renk": "yok", "say": {}}
        self._load()
        self.toast = pen.Toast()
        self.isler = Islemler(self)
        self.ada = ada.Ada(self)
        self.key_name = ""
        self.hizli = Bolum(tr("Hızlı"), "\ue735", "#4C8DFF")
        self.ayarlar = Bolum(tr("Ayarlar"), "\ue713", "#8E9AAF")
        self.cats = [self.hizli, *self.isler.bolumler]
        self._fill_quick()
        self._fill_settings()

        # Yaylar: her hareket buradan geçer, hiçbir şey ışınlanmaz.
        self.slide = cam.Spring(0, 620, 46)
        self.bead_y = cam.Spring(0, 780, 44)
        self.bead_k = cam.Spring(0, 620, 40)
        self.ring = cam.Spring(0, 520, 41)
        self.ring_y = cam.Spring(0, 780, 54)
        self.pick_a = cam.Spring(0, 700, 42)
        self.pick_k = cam.Spring(0, 700, 44)
        self.press = cam.Spring(0, 500, 26)
        self.springs = [self.slide, self.bead_y, self.bead_k, self.ring, self.ring_y, self.pick_a, self.pick_k, self.press]

        self.cat = 1
        self.shown: Bolum = self.cats[1]
        self.page = 0
        self.hover_cat = -1
        self.hover_item = -1
        self.hover_since = 0.0
        self.edge_since = 0.0
        self.away_since = 0.0
        self.mouse = QPointF(-999, -999)
        self.open = False
        self.ring_on = False
        self.blocked = 0.0
        self.live = ""
        self.song = ""
        self.song_at = 0.0
        self.clock = ""
        self.drag = None
        self.dragging_files = False
        self.wheel = 0
        self.last_grab = 0.0
        self.gliding = False
        self.greet = 0.0
        self.last_step = time.perf_counter()

        self.back, self.theme, self.glass = cam.Backdrop(), cam.Theme(), {}
        self._place()
        self.frame = QTimer(self, timeout=self._frame)
        self.frame.setTimerType(Qt.TimerType.PreciseTimer)
        # Ekranın yenileme hızına uyar; 60 Hz'te 16, 144 Hz'te 7 ms.
        rate = QGuiApplication.primaryScreen().refreshRate() or 60
        self.beat = max(7, min(16, int(1000 / rate)))
        self.frame.start(40)
        self.second = QTimer(self, interval=1000, timeout=self._second)
        self.second.start()
        self._second()
        self._tray()
        QGuiApplication.primaryScreen().availableGeometryChanged.connect(lambda _g: self._place())
        self.hotkey.connect(self.spotlight)
        self.kayit_tusu.connect(lambda: self.ayar_bas("kayit"))
        threading.Thread(target=self._hotkey_loop, daemon=True).start()

    # --- Durum ---------------------------------------------------------------

    def _load(self):
        path = islem.app_data() / "cam.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        except (OSError, ValueError):
            data = {}
        self.state.update({k: v for k, v in data.items() if k in self.state})
        for key, options in (("tema", cam.TEMALAR), ("renk", cam.RENKLER)):
            if self.state[key] not in options:
                self.state[key] = next(iter(options))
            cam.AYAR[key] = self.state[key]
        cam.AYAR["buzlu"] = self.state["buzlu"]
        cam.AYAR["gorunur"] = self.state["gorunur"] or bool(os.environ.get("CAM_GORUNUR"))

    def _save(self):
        try:
            (islem.app_data() / "cam.json").write_text(json.dumps(self.state), encoding="utf-8")
        except OSError as exc:
            log(str(exc))

    def favorites(self) -> list[str]:
        """Sık ve yakın zamanda kullanılanlar; henüz azsa hazır seçkiyle tamamlanır."""
        used = sorted((i for i in self.state["say"] if self.isler.bul(i)), key=lambda i: -self._score(i))
        return list(dict.fromkeys(used + ILK_HIZLI))[:9]

    def _score(self, ident) -> float:
        """Her kullanım 1 puan; puan haftada bir yarıya iner, eski alışkanlık silinir."""
        entry = self.state["say"].get(ident, 0)
        points, when = entry if isinstance(entry, list) else (entry, time.time())
        return points * 0.5 ** (max(0.0, time.time() - when) / (7 * 86400))

    def _fill_quick(self):
        find = Eylem("ara", tr("Ara"), "\ue721", tr("İşlem, uygulama, hesap.\n{0}", self.key_name), self.spotlight)
        self.hizli.eylemler = [find] + [self.isler.bul(i)[0] for i in self.favorites()]

    def _fill_settings(self):
        def flip(key, apply=None):
            def go():
                self.state[key] = not self.state[key]
                self._save()
                if apply:
                    apply()
            return go

        def glass():
            cam.AYAR["buzlu"] = self.state["buzlu"]

        def visible():
            cam.AYAR["gorunur"] = self.state["gorunur"]
            cam.exclude_from_capture(self, not self.state["gorunur"])
            for window in self.ada.pencereler():
                if window is not None:
                    window.cekimde(self.state["gorunur"])

        def startup():
            on = not islem.startup_enabled()
            islem.set_startup(on, pythonw_path(), script_path(), icon_path())
            self.toast.say(tr("Bilgisayarla birlikte açılacak.") if on else tr("Açılışta başlamayacak."))

        def look(key, options):
            """Basıldıkça sıradaki seçeneğe geçer."""
            def go():
                order = list(options)
                self.state[key] = order[(order.index(self.state[key]) + 1) % len(order)]
                cam.AYAR[key] = self.state[key]
                self._save()
                names()
                self.theme.follow(self.theme.light)
                for window in QApplication.topLevelWidgets():
                    if isinstance(window, pen.GlassDialog) and window.isVisible():
                        window.retheme()
                self._wake()
                self.update()
            return go

        def names():
            tema.ad = tr("Tema: {0}", cam.TEMALAR[self.state['tema']])
            renk.ad = tr("Renk: {0}", cam.RENKLER[self.state['renk']][0])

        def language():
            names_ = dil.diller()
            codes = ["", *names_]
            labels = [tr("Bilgisayarın dili ({0})", names_[dil.pc_dili()]), *names_.values()]
            row = pen.pick(tr("Dil seç"), tr("Toolbox seçtiğin dille yeniden açılır."), labels, codes.index(dil.secili()))
            if row is None or codes[row] == dil.secili():
                return
            dil.sec(codes[row])
            if (codes[row] or dil.pc_dili()) != dil.KOD:
                self.restart = True
                self.quit_app()

        tema = Eylem("a_tema", "", "\ue793", tr("Bastıkça Otomatik, Açık, Koyu arasında geçer."), look("tema", cam.TEMALAR), kal=True, acik=lambda: self.state["tema"] != "oto")
        renk = Eylem("a_renk", "", "\ue771", tr("Bastıkça camın rengi değişir."), look("renk", cam.RENKLER), kal=True, acik=lambda: self.state["renk"] != "yok")
        names()
        self.ayarlar.eylemler = [
            tema,
            renk,
            Eylem("a_ada", "Ada", "\ue78b", tr("Üstteki çentiği, alt çubuğu ve kartları açar ya da kapatır."), self.ada.ac_kapa, kal=True, acik=lambda: self.ada.ayar["acik"]),
            Eylem("a_baslat", tr("Başlat çubuğu"), "\ue8fc", tr("Windows'unki ile Ada'nınki arasında geçer. Yine bas, eskiye döner."), self.ada.baslat_degis, kal=True, acik=lambda: self.ada.ayar["baslat"]),
            Eylem("a_dil", tr("Dil: {0}", dil.diller()[dil.KOD]), "\ue774", tr("Toolbox'ın dilini değiştirir."), language),
            Eylem("a_sabit", tr("Hep açık"), "\ue718", tr("Çubuk kenara gizlenmez."), flip("sabit"), kal=True, acik=lambda: self.state["sabit"]),
            Eylem("a_buzlu", tr("Buzlu cam"), "\ue790", tr("Berrak yerine buğulu cam kullanır."), flip("buzlu", glass), kal=True, acik=lambda: self.state["buzlu"]),
            Eylem("a_gorun", tr("Çekimde görün"), "\ue722", tr("Ekran görüntüsünde çıkar, ama cam arkasını canlı göstermez."), flip("gorunur", visible), kal=True, acik=lambda: self.state["gorunur"]),
            Eylem("a_acilis", tr("Açılışta başlat"), "\ue7b5", tr("Bilgisayar açılınca gelir."), startup, kal=True, acik=islem.startup_enabled),
            Eylem("a_cikis", tr("Çıkış"), "\ue711", tr("Toolbox'ı kapatır."), self.quit_app, tehlike=True),
        ]

    def ayar_bas(self, ident):
        """Ayar ya da işlem düğmesine kısayoldan ve Ada'dan basar."""
        found = next((e for e in self.ayarlar.eylemler if e.id == ident), None)
        self.isler.run(found or self.isler.bul(ident)[0])

    def files_changed(self):
        self.files[:] = [f for f in self.files if os.path.exists(f)]
        self.update()

    def add_files(self, paths):
        for raw in paths:
            path = str(Path(raw)) if raw else ""
            if path and os.path.exists(path) and path not in self.files:
                self.files.append(path)
        self.files_changed()
        if self.files:
            suffixes = {Path(f).suffix.lower() for f in self.files}
            name = tr("Görsel") if suffixes <= islem.IMAGE_EXT else (
                tr("PDF ve Ofis") if suffixes <= {".pdf", ".csv", *islem.WORD_EXT, *islem.EXCEL_EXT} else tr("Dosya")
            )
            index = next(i for i, c in enumerate(self.cats) if c.ad == name)
            self.show_now()
            self._select(index)

    # --- Yerleşim --------------------------------------------------------------

    def _place(self):
        area = QGuiApplication.primaryScreen().availableGeometry()
        n = len(self.cats)
        self.pitch = min(46.0, (area.height() - 2 * PAD - 2 * EDGE - 8) / (n - 1))
        self.bar_h = 2 * EDGE + self.pitch * (n - 1)
        height = int(self.bar_h + 2 * PAD)
        y = self.state["y"]
        if y is None:
            y = area.top() + (area.height() - height) // 2
        y = max(area.top(), min(int(y), area.bottom() + 1 - height))
        self.setGeometry(area.right() + 1 - WIDTH, y, WIDTH, height)
        self.left = WIDTH - GAP - BAR
        self.ring_x = self.left - 30 - R_OUT
        self.bead_y.jump(self._cat_y(self.cat))
        self.ring_y.jump(self._ring_target(self.cat))
        self.back.stop()
        self.back = cam.Backdrop()

    def _cat_y(self, index) -> float:
        return PAD + EDGE + self.pitch * index

    def _ring_target(self, index) -> float:
        low, high = R_OUT + 14, self.height() - R_OUT - 14
        return min(max(self._cat_y(index), low), high)

    def items(self) -> list[Eylem]:
        # Sayfalar eşit bölünür; son sayfada tek başına düğme kalmaz.
        size = math.ceil(len(self.shown.eylemler) / self.pages())
        return self.shown.eylemler[self.page * size:(self.page + 1) * size]

    def pages(self) -> int:
        return max(1, math.ceil(len(self.shown.eylemler) / PAGE))

    def _angle(self, index) -> float:
        return -90 + 360 * index / max(1, len(self.items()))

    # --- Açma, kapama, seçme -------------------------------------------------------

    def show_now(self):
        if not self.open:
            # Görüntü fare yaklaşırken hazırlanmıştır; yoksa bir kez beklenir.
            if not self.back.poll() and (self.back.soft.isNull() or cam.AYAR["gorunur"]):
                self.back.grab(self.geometry())
            if self.slide.x < 0.05:
                # Renk gizliyken seçilir; açılırken koyudan açığa dönmez.
                self.theme.follow(self.back.light_in(QRectF(self.left, PAD, BAR, self.bar_h)))
                self.theme.t.jump(self.theme.t.to)
            self.open = True
            self.slide.to = 1
            self.raise_()
        self.away_since = 0.0
        self._wake()

    def hide_now(self):
        self.open = self.ring_on = False
        self.slide.to = self.ring.to = self.bead_k.to = self.pick_k.to = 0
        self.hover_cat = self.hover_item = -1
        self.blocked = time.perf_counter() + 0.7
        self._wake()

    def _wake(self):
        if self.frame.interval() != self.beat:
            self.last_step = time.perf_counter()
            self.frame.start(self.beat)

    def _select(self, index):
        """Boncuk o bölüme kayar, halka yeniden açılır."""
        if index == 0:
            self._fill_quick()
        self.cat = index
        self._show_ring(self.cats[index])
        self.bead_y.to = self._cat_y(index)
        self.ring_y.to = self._ring_target(index)
        if self.bead_k.x < 0.05:
            self.bead_y.jump(self.bead_y.to)
            self.ring_y.jump(self.ring_y.to)
        self.bead_k.to = 1
        if self.cats[index].ad == tr("Müzik"):
            self._ask_song()

    def _show_ring(self, bolum):
        self.shown, self.page = bolum, 0
        self.ring.jump(0.12 if self.ring.x > 0.3 else 0)
        self.ring.to = 1
        self.ring_on = True
        self.hover_item = -1
        self.pick_k.jump(0)
        self._second()
        self._wake()

    def _turn(self, step):
        count = self.pages()
        if count > 1:
            self.page = (self.page + step) % count
            self.ring.jump(0.12)
            self.ring.to = 1
            self.hover_item = -1
            self.pick_k.jump(0)
            self._wake()

    def launch(self, eylem: Eylem):
        if not eylem.id.startswith(("a_", "ara")):
            self.state["say"][eylem.id] = [self._score(eylem.id) + 1, time.time()]
            self._save()
        if not eylem.kal and not self.state["sabit"]:
            self.hide_now()
        elif not eylem.kal:
            self.ring_on, self.ring.to, self.pick_k.to = False, 0, 0
            self.blocked = time.perf_counter() + 0.7
            self._wake()
        # Tıklama olayı bitsin, sonra çalışsın; pencere açan işler takılmasın.
        QTimer.singleShot(30, lambda: self.isler.run(eylem))

    def spotlight(self):
        if getattr(self, "_searching", False):
            return
        self._searching = True
        try:
            self.hide_now()
            box = pen.Spotlight(self.isler.search)
            box.exec()
            chosen = box.chosen
        finally:
            self._searching = False
        if chosen:
            try:
                chosen["git"]()
            except Exception as exc:
                self.isler.fail(str(exc))

    # --- Fare --------------------------------------------------------------------------

    def _hit(self, pos: QPointF):
        """('bolum', i) / ('islem', i) / ('gobek', 0) / ('cubuk', 0) / None"""
        x, y = pos.x(), pos.y()
        if self.ring_on:
            dx, dy = x - self.ring_x, y - self.ring_y.x
            distance = math.hypot(dx, dy)
            count = len(self.items())
            if R_IN - 4 <= distance <= R_OUT + 4 and count and self.ring.x > 0.5:
                step = 360 / count
                angle = math.degrees(math.atan2(dy, dx)) + 90
                return "islem", int(((angle + step / 2) % 360) // step)
            if distance < R_IN - 4:
                return "gobek", 0
        if x >= self.left - 26 and PAD <= y <= PAD + self.bar_h:
            index = round((y - PAD - EDGE) / self.pitch)
            if 0 <= index < len(self.cats) and abs(self._cat_y(index) - y) <= self.pitch / 2:
                return "bolum", index
            if x >= self.left:
                return "cubuk", 0
        return None

    def _near(self, pos: QPointF) -> bool:
        x, y = pos.x(), pos.y()
        if x >= self.left - 34 and PAD - 20 <= y <= PAD + self.bar_h + 20:
            return True
        if not self.ring_on:
            return False
        if math.hypot(x - self.ring_x, y - self.ring_y.x) <= R_OUT + 26:
            return True
        # Halkadan çubuğa geçerken aradaki boşluk da içeri sayılır.
        return x > self.ring_x and abs(y - self.ring_y.x) < R_OUT

    def _frame(self):
        now = time.perf_counter()
        dt = min(0.05, now - self.last_step)
        self.last_step = now
        here = QCursor.pos()
        before, self.mouse = self.mouse, QPointF(self.mapFromGlobal(here))
        if self.drag is None:
            self._follow(here, now)

        moving = False
        for spring in self.springs:
            moving |= spring.step(dt)
        glide = any(s.v for s in self.springs[:5])
        settled = self.gliding and not glide
        self.gliding = glide
        active = self.open or self.slide.x > 0.002

        fresh = False
        if active and not glide and not cam.AYAR["gorunur"] and now - self.last_grab > (0.2 if self.back.still else 0.066):
            self.last_grab = now
            self.back.request(self.geometry())
        if active:
            # Kareler hareketteyken yeni görüntü bekletilir, akıcılık önce gelir.
            fresh = not self.gliding and self.back.poll()
        if active:
            zone = QRectF(self.left, PAD, BAR, self.bar_h)
            if self.ring_on:
                zone = QRectF(self.ring_x - R_OUT, self.ring_y.to - R_OUT, 2 * R_OUT, 2 * R_OUT)
            if fresh or moving:
                self.theme.follow(self.back.light_in(zone))
            moving |= self.theme.t.step(dt)
        near = self.open and before != self.mouse and max(before.x(), self.mouse.x()) > self.left - 60
        if moving or fresh or near or settled:
            self.update()
        if not active and not moving and self.frame.interval() == self.beat:
            self.frame.start(40)
            self.update()

    def _follow(self, here: QPoint, now: float):
        pos = self.mouse
        pressed = bool(ctypes.windll.user32.GetAsyncKeyState(1) & 0x8000)
        if not self.open:
            g = self.geometry()
            coming = here.x() >= g.right() - 260 and g.top() - 60 <= here.y() <= g.bottom() + 60
            if coming and not cam.AYAR["gorunur"] and now - self.last_grab > 0.25:
                self.last_grab = now
                self.back.request(g)
            at_edge = here.x() >= g.right() - 2 and abs(here.y() - g.center().y()) <= self.bar_h / 2
            if not at_edge or pressed or now < self.blocked:
                self.edge_since = 0.0
            elif not self.edge_since:
                self.edge_since = now
            elif now - self.edge_since > 0.07:
                self.edge_since = 0.0
                # Tam ekran film ya da oyunda araya girmez.
                if araclar.fullscreen_running():
                    self.blocked = now + 1.5
                else:
                    self.show_now()
            return

        hit = self._hit(pos) if now > self.blocked else None
        if hit and hit[0] == "bolum":
            if hit[1] != self.hover_cat:
                self.hover_cat, self.hover_since = hit[1], now
            # Halkaya giderken komşu simgeye değmek bölümü değiştirmesin.
            wait = 0.035 if self.ring_on else 0.0
            ring_open_here = self.ring_on and self.shown is self.cats[hit[1]]
            settings = self.shown is self.ayarlar and self.ring_on and hit[1] == self.cat
            if now - self.hover_since > wait and not ring_open_here and not settings:
                self._select(hit[1])
        else:
            self.hover_cat = -1

        item = hit[1] if hit and hit[0] == "islem" else -1
        if item != self.hover_item:
            if item >= 0:
                angle = self._angle(item)
                if self.pick_k.x < 0.1:
                    self.pick_a.jump(angle)
                else:
                    # En kısa yönden döner.
                    self.pick_a.to = self.pick_a.x + (angle - self.pick_a.x + 180) % 360 - 180
            self.pick_k.to = 1 if item >= 0 else 0
            self.hover_item = item
        clickable = hit is not None and hit[0] in ("bolum", "islem")
        self.setCursor(Qt.CursorShape.PointingHandCursor if clickable else Qt.CursorShape.ArrowCursor)

        if self._near(pos) or self.dragging_files:
            self.away_since = 0.0
        elif not self.away_since:
            self.away_since = now
        elif now - self.away_since > 0.45 and now > self.greet:
            if self.state["sabit"]:
                if self.ring_on:
                    self.ring_on, self.ring.to, self.pick_k.to = False, 0, 0
            else:
                self.hide_now()
                self.blocked = 0.0

    def mousePressEvent(self, event):
        hit = self._hit(event.position())
        if event.button() == Qt.MouseButton.RightButton:
            if self.shown is self.ayarlar and self.ring_on:
                self._select(self.cat)
            else:
                self._show_ring(self.ayarlar)
                self.bead_k.to = 1
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self.press.v = 9
        self._wake()
        if hit is None and not self.open:
            self.show_now()
        elif hit and hit[0] == "islem" and hit[1] < len(self.items()):
            self.launch(self.items()[hit[1]])
        elif hit and hit[0] == "gobek":
            self._turn(1)
        elif hit and hit[0] in ("bolum", "cubuk"):
            self.drag = (event.globalPosition().toPoint(), self.y(), hit)

    def mouseMoveEvent(self, event):
        if self.drag is None:
            return
        start, top, _hit = self.drag
        moved = event.globalPosition().toPoint().y() - start.y()
        if abs(moved) > 8 or self.state["y"] == self.y():
            area = QGuiApplication.primaryScreen().availableGeometry()
            self.ring_on, self.ring.to = False, 0
            self.state["y"] = max(area.top(), min(top + moved, area.bottom() + 1 - self.height()))
            self.move(self.x(), self.state["y"])

    def mouseReleaseEvent(self, _event):
        if self.drag is None:
            return
        _start, top, hit = self.drag
        self.drag = None
        if self.y() != top:
            self._save()
        elif hit[0] == "bolum":
            if hit[1] == 0:
                self.spotlight()
            else:
                self._select(hit[1])

    def wheelEvent(self, event):
        self.wheel += event.angleDelta().y()
        if abs(self.wheel) >= 120:
            step = -1 if self.wheel > 0 else 1
            self.wheel = 0
            if self.shown.ad == tr("Müzik") and self.pages() == 1:
                # Müzikte tekerlek sesi ayarlar.
                islem.volume("up" if step < 0 else "down")
            else:
                self._turn(step)

    # --- Dosya bırakma --------------------------------------------------------------------

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
            self.dragging_files = True
            self.show_now()

    def dragMoveEvent(self, event):
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()

    def dragLeaveEvent(self, _event):
        self.dragging_files = False

    def dropEvent(self, event):
        self.dragging_files = False
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        hit = self._hit(event.position())
        if hit and hit[0] == "islem" and hit[1] < len(self.items()):
            # Dosyayı doğrudan işlemin üstüne bırakınca hemen yapar.
            action = self.items()[hit[1]]
            self.files[:] = [str(Path(p)) for p in paths if os.path.exists(p)]
            self.launch(action)
        else:
            self.add_files(paths)

    # --- Saniyelik bilgiler ------------------------------------------------------------------

    def _second(self):
        left = self.isler.check_timer()
        self.isler.reminders.check()
        clock = left or datetime.now().strftime("%H:%M")
        name, live = self.shown.ad, ""
        if name == tr("Sistem"):
            live = araclar.live_stats()
        elif name == tr("Notlar"):
            live = self.isler.reminders.next_text() or tr("Hatırlatıcı yok")
        elif name == tr("Müzik"):
            live = self.song or tr("Tekerlek sesi ayarlar")
            if self.open and self.ring_on:
                self._ask_song()
        elif name == tr("Hızlı"):
            live = tr("Kullandıkça sana\ngöre değişir")
        elif name == tr("Pencere"):
            live = tr("Öndeki pencereye uygulanır")
        elif name in (tr("Görsel"), tr("PDF ve Ofis"), tr("Dosya")):
            live = tr("{0} dosya seçili", len(self.files)) if self.files else tr("Dosyayı buraya\nsürükleyebilirsin")
        if (clock, live) != (self.clock, self.live):
            self.clock, self.live = clock, live
            if self.open:
                self.update()

    def _ask_song(self):
        """Çalan parçayı arka planda sorar; en çok 5 saniyede bir."""
        now = time.perf_counter()
        if now - self.song_at < 5:
            return
        self.song_at = now

        def ask():
            try:
                self.song = araclar.now_playing()
            except Exception as exc:
                log(f"Şarkı adı alınamadı: {exc}")

        threading.Thread(target=ask, daemon=True).start()

    # --- Çizim ---------------------------------------------------------------------------------

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        slide = self.slide.x
        if slide < 0.6:
            self._paint_handle(p, 1 - slide / 0.6)
        if slide <= 0.002:
            return
        shift = (1 - slide) * (BAR + GAP + 30)
        accent = QColor(self.shown.renk)
        by, speed = self.bead_y.x, self.bead_y.v
        lean = max(-1.0, min(1.0, speed / 900))
        # Hareket ederken arkada kalan omuz uzar: sıvı izi.
        bar, bead_x = cam.dock_path(
            self.left + shift, PAD, self.left + BAR + shift, PAD + self.bar_h, 25,
            by, self.bead_k.x, SOCKET, SHOULDER + max(0, lean) * 9, SHOULDER + max(0, -lean) * 9,
        )
        key = (round(shift, 1), round(by, 1), round(self.bead_k.x, 3), round(lean, 2))
        shapes = [(key, bar, QRectF(self.left + shift, PAD, BAR, self.bar_h))]

        cx, cy, open_ = self.ring_x, self.ring_y.x, max(0.0, self.ring.x)
        grow = 0.55 + 0.45 * min(1.06, open_)
        rx = cx + (1 - min(1.0, open_)) * 120
        sweep = min(180.0, 190 * open_)
        if open_ > 0.02:
            box = QRectF(rx - R_OUT * grow, cy - R_OUT * grow, 2 * R_OUT * grow, 2 * R_OUT * grow)
            key = (round(rx, 1), round(cy, 1), round(grow, 4), round(sweep, 1))
            shapes.append((key, cam.ring_path(rx, cy, R_IN * grow, R_OUT * grow, sweep), box))
            hub = QPainterPath()
            r = R_HUB * min(1.0, max(0.0, open_ * 1.3 - 0.3)) * (1 - 0.02 * self.press.x)
            if r > 2:
                hub.addEllipse(QPointF(rx, cy), r, r)
                shapes.append(((round(rx, 1), round(cy, 1), round(r, 1)), hub, QRectF(rx - r, cy - r, 2 * r, 2 * r)))
        cam.draw_glass(p, shapes, self.back, self.theme, cache=self.glass, fast=self.gliding)

        ink = self.theme.text
        cam.draw_bead(
            p, bead_x, by, BEAD * max(0.0, min(1.1, self.bead_k.x)), min(1.2, abs(speed) / 700), accent
        )
        self._paint_bar(p, shift, bead_x, ink)
        if open_ > 0.02:
            self._paint_ring(p, rx, cy, grow, sweep, open_, accent, ink)

    def _paint_handle(self, p, alpha):
        """Gizliyken kenarda kalan ince cam çizgi."""
        h = 104
        r = QRectF(WIDTH - 6, self.height() / 2 - h / 2, 12, h)
        p.save()
        p.setOpacity(max(0.0, min(1.0, alpha)))
        p.setPen(QColor(0, 0, 0, 70))
        p.setBrush(cam.with_alpha(cam.mix(QColor(self.shown.renk), QColor("white"), 0.45), 0.85))
        p.drawRoundedRect(r, 5, 5)
        p.restore()

    def _paint_bar(self, p, shift, bead_x, ink):
        mid = self.left + BAR / 2 + shift
        for index, bolum in enumerate(self.cats):
            y = self._cat_y(index)
            closeness = 0.0
            if self.open and self.mouse.x() > self.left - 40:
                closeness = math.exp(-(((self.mouse.y() - y) / 44) ** 2))
            # Boncuk yaklaştıkça simge yuvaya kayar ve beyazlar.
            inside = max(0.0, 1 - abs(self.bead_y.x - y) / (self.pitch * 0.7)) * min(1.0, self.bead_k.x)
            x = mid + (bead_x - mid) * inside
            size = 19 + 6 * closeness * (1 - inside) + 1.5 * inside
            color = cam.mix(cam.with_alpha(ink, 0.92), QColor("white"), inside)
            cam.draw_icon(p, x, y, bolum.simge, size, color)
        p.setFont(cam.text_font(12, QFont.Weight.DemiBold))
        cam.draw_text(p, QRectF(mid - 31, PAD + 9, 62, 18), Qt.AlignmentFlag.AlignCenter, self.clock, ink)
        foot = tr("{0} dosya", len(self.files)) if self.files else tr("Uyanık") if self.isler.awake else ""
        if foot:
            p.setFont(cam.text_font(10.5, QFont.Weight.DemiBold))
            cam.draw_text(p, QRectF(mid - 31, PAD + self.bar_h - 27, 62, 18), Qt.AlignmentFlag.AlignCenter, foot, ink)

    def _paint_ring(self, p, cx, cy, grow, sweep, open_, accent, ink):
        items = self.items()
        mid = R_MID * grow
        if self.pick_k.x > 0.02:
            a = math.radians(self.pick_a.x)
            cam.draw_bead(
                p, cx + mid * math.cos(a), cy + mid * math.sin(a),
                34 * min(1.08, self.pick_k.x), min(1.0, abs(self.pick_a.v) / 900), accent, 0.7,
            )
        for index, eylem in enumerate(items):
            angle = self._angle(index)
            away = abs((angle + 180) % 360 - 180)
            shown = max(0.0, min(1.0, (sweep - away) / 26 + 0.15)) if sweep < 180 else 1.0
            if shown <= 0:
                continue
            a = math.radians(angle)
            x, y = cx + mid * math.cos(a), cy + mid * math.sin(a)
            hot = self.pick_k.x if index == self.hover_item else 0.0
            color = QColor("#FF5A5F") if eylem.tehlike else ink
            color = cam.mix(color, QColor("white"), hot)
            p.save()
            p.setOpacity(shown)
            if eylem.acik is not None and eylem.acik():
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor("#34C779"))
                p.drawEllipse(QPointF(x + 15, y - 19), 4, 4)
            cam.draw_icon(p, x, y - 8, eylem.simge, (21 + 3 * hot) * (0.6 + 0.4 * shown), color)
            p.setFont(cam.text_font(11, QFont.Weight.DemiBold))
            cam.draw_text(p, QRectF(x - 39, y + 5, 78, 34), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap, eylem.ad, color)
            p.restore()

        fade = max(0.0, min(1.0, (open_ - 0.55) / 0.35))
        if fade <= 0:
            return
        p.save()
        p.setOpacity(fade)
        hovered = items[self.hover_item] if 0 <= self.hover_item < len(items) else None
        title = hovered.ad if hovered else self.shown.ad
        sub = hovered.aciklama if hovered else self.live
        # Bazı dillerde ad uzundur; daireye sığana kadar küçülür.
        for size in (16, 14.5, 13, 12, 11):
            p.setFont(cam.text_font(size, QFont.Weight.DemiBold))
            if p.fontMetrics().horizontalAdvance(title) <= 154:
                break
        cam.draw_text(p, QRectF(cx - 78, cy - 40, 156, 26), Qt.AlignmentFlag.AlignCenter, title, ink)
        p.setFont(cam.text_font(12))
        cam.draw_text(p, QRectF(cx - 70, cy - 11, 140, 52), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap, sub, ink)
        count = self.pages()
        if count > 1:
            p.setPen(Qt.PenStyle.NoPen)
            for i in range(count):
                p.setBrush(cam.with_alpha(ink, 0.95 if i == self.page else 0.32))
                p.drawEllipse(QPointF(cx + (i - (count - 1) / 2) * 13, cy + 58), 3.4, 3.4)
        p.restore()

    # --- Simge, kısayol, kapanış ------------------------------------------------------------------

    def _tray(self):
        self.tray = QSystemTrayIcon(QIcon(icon_path()), self)
        self.tray.setToolTip("Toolbox")
        self.menu = QMenu()
        self.menu.addAction(tr("Göster"), self.show_now)
        self.menu.addAction(tr("Ara"), self.spotlight)
        self.menu.addAction(tr("Ada: aç / kapat"), self.ada.ac_kapa)
        self.menu.addAction(tr("Başlat çubuğu: Orijinal / Ada"), self.ada.baslat_degis)
        self.menu.addSeparator()
        self.menu.addAction(tr("Çıkış"), self.quit_app)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(
            lambda reason: self.show_now() if reason == QSystemTrayIcon.ActivationReason.Trigger else None
        )
        self.tray.show()

    def _hotkey_loop(self):
        user = ctypes.windll.user32
        # 0x4000: basılı tutunca tekrar etmesin. İlk boşta olan kısayol alınır.
        for mods, name in ((0x4003, "Ctrl+Alt+" + tr("Boşluk")), (0x4006, "Ctrl+Shift+" + tr("Boşluk")), (0x4005, "Alt+Shift+" + tr("Boşluk"))):
            if user.RegisterHotKey(None, 1, mods, 0x20):
                self.key_name = name
                break
        else:
            log("Arama kısayolu alınamadı, hepsi başka programlarda.")
        if not user.RegisterHotKey(None, 2, 0x4003, 0x52):
            log("Kayıt kısayolu (Ctrl+Alt+R) başka programda.")
        message = wintypes.MSG()
        while user.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == 0x0312:
                (self.kayit_tusu if message.wParam == 2 else self.hotkey).emit()

    def showEvent(self, event):
        super().showEvent(event)
        cam.exclude_from_capture(self, not cam.AYAR["gorunur"])

    def quit_app(self):
        self._save()
        try:
            if self.isler.kayit is not None:
                self.isler.kayit.dur_ve_bekle()
            self.ada.kapat()
            self.isler.araclari_kapat()
        except Exception as exc:  # Ada'daki bir aksaklık kapanmayı engellemesin.
            log(f"Ada kapanırken: {exc!r}")
            dok.baslat_geri()
        if self.isler.note_panel is not None:
            self.isler.note_panel.save()
        araclar.keep_awake(False)
        self.tray.hide()
        QApplication.quit()


def close_running() -> int:
    """Kurulum ve kaldırma öncesi çalışan kopyayı düzgünce kapatır."""
    socket = QLocalSocket()
    socket.connectToServer(SERVER)
    if socket.waitForConnected(500):
        socket.write(b"quit")
        socket.waitForBytesWritten(500)
        socket.waitForDisconnected(4000)
    return 0


def self_check(report: str) -> int:
    """Paketin içinde eksik parça var mı diye temel işleri dener."""
    import tempfile
    from concurrent.futures import ThreadPoolExecutor

    from PIL import Image, ImageDraw

    def apart(fn):
        # Ada bunları arka planda sorar; denetim de aynı yoldan geçer.
        with ThreadPoolExecutor(1) as pool:
            return pool.submit(fn).result(30)

    lines = []
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "deneme.png"
        image = Image.new("RGB", (640, 120), "white")
        ImageDraw.Draw(image).text((20, 20), "Toolbox 123", fill="black", font_size=48)
        image.save(source)
        pdf = Path(folder) / "deneme.pdf"
        steps = [
            ("pdf", lambda: islem.images_to_pdf([source])),
            ("webp", lambda: islem.images_to([source], "WEBP")),
            ("sayfa", lambda: islem.pdf_to_images([pdf], "PNG")),
            ("word", lambda: islem.pdf_to_docx([pdf])),
            ("excel", lambda: islem.pdf_to_xlsx([pdf])),
            ("parola", lambda: araclar.pdf_protect([pdf], "a1")),
            ("qr", lambda: islem.qr_png("toolbox", Path(folder) / "qr.png")),
            ("ocr", lambda: araclar.images_text([source])["text"].index("123")),
            ("durum", araclar.live_stats),
            ("ag", lambda: islem.network_info()["text"].index("MAC")),
            ("ram", bellek.uygulamalar),
            ("disk", lambda: disk.suruculer()[0]),
            ("ses", lambda: apart(sistem.ses_oku)),
            ("muzik", lambda: apart(lambda: sistem.muzik_oku({}))),
            ("radyo", lambda: apart(sistem.radyo_oku)),
            ("kayit", lambda: kayit.dene(Path(folder))),
            ("dil", lambda: [json.loads((dil.KLASOR / f"{k}.json").read_text(encoding="utf-8"))["Kapat"] for k in ("en", "de", "fr", "es", "ru")]),
            ("simge", lambda: Path(icon_path()).stat()),
        ]
        for name, step in steps:
            try:
                step()
                lines.append(f"OK {name}")
            except Exception as exc:
                lines.append(f"HATA {name}: {exc!r}")
    Path(report).write_text("\n".join(lines), encoding="utf-8")
    return int(any(line.startswith("HATA") for line in lines))


def claim_single():
    socket = QLocalSocket()
    socket.connectToServer(SERVER)
    if socket.waitForConnected(200):
        socket.write(b"show")
        socket.flush()
        socket.waitForBytesWritten(200)
        return None
    server = QLocalServer()
    QLocalServer.removeServer(SERVER)
    server.listen(SERVER)
    return server


def main():
    sys.excepthook = lambda kind, exc, tb: log("".join(traceback.format_exception(kind, exc, tb)))
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Toolbox.App")
    app = QApplication(sys.argv)
    if "--kapat" in sys.argv:
        return close_running()
    if "--denetle" in sys.argv:
        return self_check(sys.argv[-1])
    app.setQuitOnLastWindowClosed(False)
    server = claim_single()
    if server is None:
        return 0
    try:
        if not KURULU:  # Kurulu sürümde kısayolu kurulum programı koyar.
            islem.ensure_icon(Path(icon_path()))
            islem.ensure_desktop_shortcut(pythonw_path(), script_path(), icon_path())
    except Exception:
        log(traceback.format_exc())
    bar = Cubuk()

    def wake():
        socket = server.nextPendingConnection()
        order = b""
        if socket is not None:
            socket.waitForReadyRead(300)
            order = bytes(socket.readAll())
            socket.disconnectFromServer()
        if order == b"quit":
            bar.quit_app()
        else:
            bar.show_now()

    server.newConnection.connect(wake)
    bar.show()
    # Beklenmeyen kapanışta da Windows başlat çubuğu geri gelir.
    atexit.register(dok.baslat_geri)
    app.commitDataRequest.connect(lambda _m: dok.baslat_geri())
    bar.ada.basla()
    # İlk açılışta kendini tanıtsın.
    bar.greet = time.perf_counter() + 5
    QTimer.singleShot(500, bar.show_now)
    QTimer.singleShot(900, lambda: bar._select(0))
    code = app.exec()
    if bar.restart:
        # Yeni kopya açılırken bu kopya kapıyı tutmasın, yoksa yenisi hemen kapanır.
        server.close()
        command = [sys.executable] if KURULU else [pythonw_path(), script_path()]
        subprocess.Popen(command, env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}, close_fds=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
