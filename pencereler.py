"""Cam pencereler: soru kutuları, arama, bildirim, bölge seçme, iğnelenen görsel."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetrics, QGuiApplication, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

import cam
from dil import tr

MARGIN = 22


def style(dark: bool, accent: str) -> str:
    ink = "255,255,255" if dark else "18,22,32"
    return f"""
    * {{ font-family: "Segoe UI Variable Text"; font-size: 13px; color: rgb({ink}); }}
    QLabel {{ background: transparent; }}
    QLabel#baslik {{ font-size: 16px; font-weight: 600; }}
    QLabel#alt {{ color: rgba({ink},0.72); }}
    QLineEdit, QSpinBox, QPlainTextEdit {{
        background: rgba({ink},0.09); border: 1px solid rgba({ink},0.16);
        border-radius: 12px; padding: 9px 12px; selection-background-color: {accent};
    }}
    QLineEdit:focus, QSpinBox:focus, QPlainTextEdit:focus {{ border-color: {accent}; }}
    QLineEdit#ara {{ background: transparent; border: none; font-size: 21px; padding: 4px; }}
    QSpinBox::up-button, QSpinBox::down-button {{ width: 0; }}
    QPushButton {{
        background: rgba({ink},0.12); border: 1px solid rgba({ink},0.14);
        border-radius: 15px; padding: 6px 18px; min-height: 16px;
    }}
    QPushButton:hover {{ background: rgba({ink},0.22); }}
    QPushButton:disabled {{ background: rgba({ink},0.05); color: rgba({ink},0.35); }}
    QPushButton[ana="true"] {{ background: {accent}; border-color: rgba(255,255,255,0.35); color: white; font-weight: 600; }}
    QPushButton[ana="true"]:disabled {{ background: rgba({ink},0.10); color: rgba({ink},0.45); }}
    QListWidget {{ background: transparent; border: none; outline: 0; }}
    QScrollBar:vertical {{ width: 7px; background: transparent; }}
    QScrollBar::handle:vertical {{ background: rgba({ink},0.28); border-radius: 3px; min-height: 26px; }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; height: 0; }}
    """


def active_area() -> QRect:
    screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
    return screen.availableGeometry()


class GlassDialog(QDialog):
    """Çerçevesiz, sürüklenebilir, ekranın ortasında açılan cam pencere."""

    def __init__(self, width: int, height: int, accent="#3D8BFF", lift=0, sahip=None, ustte=True):
        """sahip: soruyu soran pencere. Windows sahipli pencereyi hep sahibinin önünde tutar."""
        if sahip is None:
            front = QApplication.activeWindow()
            sahip = front if isinstance(front, GlassDialog) and front.isVisible() else None
        super().__init__(sahip)
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.NoDropShadowWindowHint
        self.setWindowFlags(flags | Qt.WindowType.WindowStaysOnTopHint if ustte else flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(width + 2 * MARGIN, height + 2 * MARGIN)
        self.move(active_area().center() - QPoint(self.width() // 2, self.height() // 2 + lift))
        self.back, self.theme = cam.Backdrop(), cam.Theme()
        # Arka plan pencere görünmeden alınır, yoksa cam kendini çeker.
        self.back.grab(self.geometry())
        self.glass = {}
        self.accent = accent
        self.retheme()
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(MARGIN + 22, MARGIN + 18, MARGIN + 22, MARGIN + 18)
        self.box.setSpacing(12)
        self._grab = None

    def exec(self):
        """Yalnız sahibini bekletir; Toolbox ve Ada çalışmayı sürdürür."""
        for other in QApplication.topLevelWidgets():
            if isinstance(other, GlassDialog) and other is not self and other.isVisible() and other.isModal() and not other.isAncestorOf(self) and other is not self.parent():
                # Yanıt bekleyen bir soru varken ikincisi açılmaz, bekleyen öne gelir.
                other.raise_()
                other.activateWindow()
                return QDialog.DialogCode.Rejected
        self.setWindowModality(Qt.WindowModality.WindowModal)
        try:
            return super().exec()
        finally:
            if self.parent() is not None:
                self.deleteLater()

    def retheme(self):
        """Tema seçimini uygular; ayar değişince açık pencereler için de çağrılır."""
        self.theme.follow(self.back.light)
        self.theme.t.jump(self.theme.t.to)
        self.dark = self.theme.t.x < 0.5
        self.setStyleSheet(style(self.dark, self.accent))
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(MARGIN, MARGIN, -MARGIN, -MARGIN)
        cam.draw_glass(p, [(0, cam.rounded(rect, 26), rect)], self.back, self.theme, 0.24, self.glass)

    def showEvent(self, event):
        super().showEvent(event)
        self.raise_()
        self.activateWindow()

    def mousePressEvent(self, event):
        self._grab = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event):
        # Arka plan sabit çekildiği için pencere taşınırken yeniden alınır.
        if self._grab is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._grab)

    def mouseReleaseEvent(self, _event):
        self._grab = None

    def heading(self, title: str, sub: str = ""):
        label = QLabel(title)
        label.setObjectName("baslik")
        self.box.addWidget(label)
        if sub:
            small = QLabel(sub)
            small.setObjectName("alt")
            small.setWordWrap(True)
            self.box.addWidget(small)

    def buttons(self, *items):
        """items: (yazı, işlev, ana mı)"""
        row, made = QHBoxLayout(), []
        row.addStretch(1)
        for text, action, main in items:
            button = QPushButton(text.replace("\u00ad", ""))
            button.setProperty("ana", bool(main))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAutoDefault(False)
            button.setDefault(bool(main))
            button.clicked.connect(lambda _c=False, a=action: a())
            row.addWidget(button)
            made.append(button)
        self.box.addLayout(row)
        return made


def ask_text(title, sub="", text="", placeholder="", secret=False):
    d = GlassDialog(400, 172 if sub else 150)
    d.heading(title, sub)
    edit = QLineEdit(text)
    edit.setPlaceholderText(placeholder)
    if secret:
        edit.setEchoMode(QLineEdit.EchoMode.Password)
    d.box.addWidget(edit)
    d.buttons((tr("Vazgeç"), d.reject, False), (tr("Tamam"), d.accept, True))
    edit.setFocus()
    if text:
        dot = text.rfind(".")
        edit.setSelection(0, dot if dot > 0 else len(text))
    return edit.text() if d.exec() == QDialog.DialogCode.Accepted else None


def ask_int(title, value, low, high, suffix="", sub=""):
    d = GlassDialog(360, 172 if sub else 150)
    d.heading(title, sub)
    spin = QSpinBox()
    spin.setRange(low, high)
    spin.setValue(value)
    spin.setSuffix(suffix)
    d.box.addWidget(spin)
    d.buttons((tr("Vazgeç"), d.reject, False), (tr("Tamam"), d.accept, True))
    spin.setFocus()
    spin.selectAll()
    return spin.value() if d.exec() == QDialog.DialogCode.Accepted else None


def ask_long(title, sub=""):
    d = GlassDialog(460, 300)
    d.heading(title, sub)
    edit = QPlainTextEdit()
    d.box.addWidget(edit, 1)
    d.buttons((tr("Vazgeç"), d.reject, False), (tr("Kaydet"), d.accept, True))
    edit.setFocus()
    return edit.toPlainText() if d.exec() == QDialog.DialogCode.Accepted else None


def choose(title, sub, *options, sahip=None):
    """Seçilen düğmenin yazısını, vazgeçilirse None döndürür."""
    d = GlassDialog(430, 134 + 18 * sub.count("\n") + 18 * (len(sub) // 62), sahip=sahip)
    d.heading(title, sub)
    d.box.addStretch(1)
    picked = []

    def pick(text):
        picked.append(text)
        d.accept()

    d.buttons(
        (tr("Vazgeç"), d.reject, False),
        *((text, (lambda t=text: pick(t)), i == len(options) - 1) for i, text in enumerate(options)),
    )
    d.exec()
    return picked[0] if picked else None


def pick(title, sub, options, current=0):
    """Listeden seçtirir; seçilenin sırasını, vazgeçilirse None döndürür."""
    d = GlassDialog(380, min(640, 160 + 50 * len(options)))
    d.heading(title, sub)
    box = QListWidget()
    box.setStyleSheet(
        "QListWidget::item { padding: 9px 12px; border-radius: 10px; }"
        f"QListWidget::item:selected {{ background: {d.accent}; color: white; }}"
    )
    box.addItems(options)
    box.setCurrentRow(current)
    box.itemDoubleClicked.connect(lambda _item: d.accept())
    d.box.addWidget(box, 1)
    d.buttons((tr("Vazgeç"), d.reject, False), (tr("Tamam"), d.accept, True))
    box.setFocus()
    return box.currentRow() if d.exec() == QDialog.DialogCode.Accepted else None


def confirm(title, sub, yes=tr("Evet"), sahip=None) -> bool:
    return choose(title, sub, yes, sahip=sahip) == yes


def show_text(title, text):
    # Uzun metinde pencere büyür, ekrana sığmayanı kaydırılır.
    d = GlassDialog(500, max(340, min(560, 130 + 19 * (text.count("\n") + 1))))
    d.heading(title)
    edit = QPlainTextEdit(text)
    edit.setReadOnly(True)
    d.box.addWidget(edit, 1)

    def copy():
        QApplication.clipboard().setText(text)
        d.accept()

    d.buttons((tr("Kopyala"), copy, False), (tr("Kapat"), d.accept, True))
    d.exec()


class Row(QStyledItemDelegate):
    def __init__(self, dark):
        super().__init__()
        self.ink = QColor(255, 255, 255) if dark else QColor(18, 22, 32)

    def sizeHint(self, _option, _index):
        return QSize(100, 46)

    def paint(self, p, option, index):
        entry = index.data(Qt.ItemDataRole.UserRole)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(option.rect).adjusted(2, 2, -6, -2)
        if option.state & QStyle.StateFlag.State_Selected:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(cam.with_alpha(QColor(entry["renk"]), 0.55))
            p.drawRoundedRect(r, 12, 12)
        cam.draw_icon(p, r.x() + 24, r.center().y(), entry["simge"], 18, self.ink)
        p.setPen(self.ink)
        p.setFont(cam.text_font(14, QFont.Weight.DemiBold))
        p.drawText(r.adjusted(50, 4, -10, -20), Qt.AlignmentFlag.AlignVCenter, entry["ad"])
        p.setPen(cam.with_alpha(self.ink, 0.68))
        p.setFont(cam.text_font(11.5))
        metrics = p.fontMetrics()
        sub = metrics.elidedText(entry["alt"], Qt.TextElideMode.ElideRight, int(r.width() - 64))
        p.drawText(r.adjusted(50, 21, -10, -3), Qt.AlignmentFlag.AlignVCenter, sub)
        p.restore()


class Spotlight(GlassDialog):
    """Mac'teki gibi ortadan arama: işlem, uygulama, hesap, internet."""

    def __init__(self, search):
        super().__init__(620, 430, lift=60)
        self.search = search
        self.chosen = None
        row = QHBoxLayout()
        lens = QLabel("\ue721")
        lens.setStyleSheet(f"font-family: '{cam.ICON_FONT}'; font-size: 20px;")
        self.edit = QLineEdit()
        self.edit.setObjectName("ara")
        self.edit.setPlaceholderText(tr("Ara: işlem, uygulama ya da 1250*1,2"))
        self.edit.textChanged.connect(self.fill)
        self.edit.returnPressed.connect(self.go)
        self.edit.installEventFilter(self)
        row.addWidget(lens)
        row.addWidget(self.edit, 1)
        self.box.addLayout(row)
        self.list = QListWidget()
        self.list.setItemDelegate(Row(self.dark))
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.itemClicked.connect(lambda _item: self.go())
        self.box.addWidget(self.list, 1)
        self.fill("")
        self.edit.setFocus()

    def fill(self, text):
        self.list.clear()
        for entry in self.search(text):
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, entry)
            self.list.addItem(item)
        self.list.setCurrentRow(0)

    def eventFilter(self, _obj, event):
        if event.type() == event.Type.KeyPress and event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            count = self.list.count()
            if count:
                step = 1 if event.key() == Qt.Key.Key_Down else -1
                self.list.setCurrentRow((self.list.currentRow() + step) % count)
            return True
        return False

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == event.Type.ActivationChange and self.isVisible() and not self.isActiveWindow():
            self.reject()

    def go(self):
        item = self.list.currentItem()
        if item is not None:
            self.chosen = item.data(Qt.ItemDataRole.UserRole)
            self.accept()


class Toast(QWidget):
    """Sağ üstten süzülen bildirim; dosya çıktıysa tıklayınca klasörde gösterir."""

    def __init__(self):
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.back, self.theme = cam.Backdrop(), cam.Theme()
        self.glass = {}
        self.rise = cam.Spring(0, 240, 24)
        self.text, self.icon, self.color, self.action = "", "", QColor("#3D8BFF"), None
        self.spin = 0
        self.busy = False
        self.timer = QTimer(self, interval=16, timeout=self._tick)
        self.life = QTimer(self, singleShot=True, timeout=self.dismiss)

    def say(self, text, icon="\ue73e", color="#34C779", action=None, busy=False, ms=4200):
        self.text, self.icon, self.color = text, icon, QColor(color)
        self.action, self.busy = action, busy
        self.setCursor(Qt.CursorShape.PointingHandCursor if action else Qt.CursorShape.ArrowCursor)
        metrics_font = cam.text_font(13.5, QFont.Weight.Medium)
        bounds = QFontMetrics(metrics_font).boundingRect(
            QRect(0, 0, 330, 400), Qt.TextFlag.TextWordWrap, text
        )
        width = max(200, min(330, bounds.width() + 4) + 84)
        height = max(54, bounds.height() + 30)
        area = QGuiApplication.primaryScreen().availableGeometry()
        was_visible = self.isVisible()
        self.setFixedSize(width + 2 * MARGIN, height + 2 * MARGIN)
        self.move(area.right() - self.width() + MARGIN - 14, area.top() + 14 - MARGIN)
        if not was_visible:
            self.back.grab(self.geometry())
            self.theme.follow(self.back.light)
            self.theme.t.jump(self.theme.t.to)
            self.rise.jump(0)
            self.show()
        self.raise_()
        self.rise.to = 1
        self.timer.start()
        if busy:
            self.life.stop()
        else:
            self.life.start(ms)
        self.update()

    def dismiss(self):
        self.rise.to = 0
        self.timer.start()

    def _tick(self):
        moving = self.rise.step(0.016)
        self.spin = (self.spin + 6) % 360
        self.update()
        if not moving:
            if self.rise.to == 0:
                self.hide()
                self.timer.stop()
            elif not self.busy:
                self.timer.stop()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        shown = max(0.0, min(1.0, self.rise.x))
        p.setOpacity(shown)
        rect = QRectF(self.rect()).adjusted(MARGIN, MARGIN, -MARGIN, -MARGIN)
        rect.translate((1 - self.rise.x) * 40, 0)
        shape = cam.rounded(rect, min(26, rect.height() / 2))
        cam.draw_glass(p, [((rect.x(), rect.width(), rect.height()), shape, rect)], self.back, self.theme, 0.2, self.glass)
        x, y = rect.x() + 32, rect.center().y()
        if self.busy:
            p.setPen(QPen(cam.with_alpha(self.theme.text, 0.2), 3))
            p.drawEllipse(QPointF(x, y), 11, 11)
            p.setPen(QPen(self.color, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(QRectF(x - 11, y - 11, 22, 22), -self.spin * 16, 100 * 16)
        else:
            cam.draw_bead(p, x, y, 14, 0, self.color, 0.6)
            cam.draw_icon(p, x, y, self.icon, 14, QColor("white"))
        p.setPen(self.theme.text)
        p.setFont(cam.text_font(13.5, QFont.Weight.Medium))
        p.drawText(
            rect.adjusted(60, 6, -20, -6),
            Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap,
            self.text,
        )

    def mousePressEvent(self, _event):
        action, self.action = self.action, None
        self.dismiss()
        if action:
            action()


class RegionPicker(QWidget):
    """Donmuş ekran üzerinde alan (mode='alan') ya da renk (mode='renk') seçtirir."""

    region = Signal(QPixmap)
    yer = Signal(QRect)  # Seçilen alanın ekran içindeki yeri.
    color = Signal(QColor)
    gone = Signal()

    def __init__(self, mode="alan", hint=""):
        super().__init__(None)
        self.mode, self.hint = mode, hint
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        self.screen_ = screen
        self.setGeometry(screen.geometry())
        self.shot = screen.grabWindow(0)
        self.image = self.shot.toImage()
        self.ratio = self.shot.width() / max(1, self.width())
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)
        self.start = None
        self.pos_now = self.mapFromGlobal(QCursor.pos())

    def showEvent(self, event):
        super().showEvent(event)
        self.raise_()
        self.activateWindow()

    def _pixel(self) -> QColor:
        x = min(self.image.width() - 1, max(0, int(self.pos_now.x() * self.ratio)))
        y = min(self.image.height() - 1, max(0, int(self.pos_now.y() * self.ratio)))
        return self.image.pixelColor(x, y)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.drawPixmap(self.rect(), self.shot)
        if self.mode == "renk":
            self._loupe(p)
        else:
            p.fillRect(self.rect(), QColor(8, 10, 18, 105))
            if self.start is not None:
                r = QRect(self.start, self.pos_now).normalized()
                src = QRectF(r.x() * self.ratio, r.y() * self.ratio, r.width() * self.ratio, r.height() * self.ratio)
                p.drawPixmap(QRectF(r), self.shot, src)
                p.setPen(QPen(QColor(255, 255, 255, 230), 1.6))
                p.drawRoundedRect(QRectF(r), 3, 3)
                self._pill(p, f"{int(src.width())} × {int(src.height())}", r.center().x(), r.bottom() + 22)
        if self.start is None:
            self._pill(p, self.hint + tr("    Esc: vazgeç"), self.width() / 2, 60)

    def _pill(self, p, text, x, y):
        p.setFont(cam.text_font(13.5, QFont.Weight.Medium))
        width = p.fontMetrics().horizontalAdvance(text) + 34
        r = QRectF(x - width / 2, y - 16, width, 32)
        p.setPen(QPen(QColor(255, 255, 255, 90), 1))
        p.setBrush(QColor(16, 19, 30, 215))
        p.drawRoundedRect(r, 16, 16)
        p.setPen(QColor("white"))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)
        p.setBrush(Qt.BrushStyle.NoBrush)

    def _loupe(self, p):
        c = QPointF(self.pos_now)
        radius = 62
        path = cam.QPainterPath()
        path.addEllipse(c, radius, radius)
        p.save()
        p.setClipPath(path)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        span = 13
        src = QRectF(c.x() * self.ratio - span / 2, c.y() * self.ratio - span / 2, span, span)
        p.drawPixmap(QRectF(c.x() - radius, c.y() - radius, 2 * radius, 2 * radius), self.shot, src)
        p.restore()
        color = self._pixel()
        p.setPen(QPen(color, 7))
        p.drawEllipse(c, radius, radius)
        p.setPen(QPen(QColor(255, 255, 255, 220), 1.5))
        p.drawEllipse(c, radius + 4, radius + 4)
        p.drawRect(QRectF(c.x() - 5, c.y() - 5, 10, 10))
        below = c.y() + radius + 28 < self.height() - 20
        self._pill(p, color.name().upper(), c.x(), c.y() + (radius + 28 if below else -radius - 28))

    def mouseMoveEvent(self, event):
        self.pos_now = event.position().toPoint()
        self.update()

    def mousePressEvent(self, event):
        self.pos_now = event.position().toPoint()
        if event.button() != Qt.MouseButton.LeftButton:
            self.close()
        elif self.mode == "renk":
            color = self._pixel()
            self.close()
            self.color.emit(color)
        else:
            self.start = self.pos_now

    def mouseReleaseEvent(self, event):
        if self.mode != "alan" or self.start is None:
            return
        r = QRect(self.start, event.position().toPoint()).normalized()
        if r.width() < 6 or r.height() < 6:
            self.start = None
            self.update()
            return
        crop = self.shot.copy(
            QRect(int(r.x() * self.ratio), int(r.y() * self.ratio), int(r.width() * self.ratio), int(r.height() * self.ratio))
        )
        self.close()
        self.region.emit(crop)
        self.yer.emit(r)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()

    def closeEvent(self, event):
        super().closeEvent(event)
        self.gone.emit()


class PinnedImage(QWidget):
    """Ekranda üstte duran görsel. Sürükle: taşı, tekerlek: boyut, çift tık: kapat."""

    def __init__(self, pixmap: QPixmap):
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setToolTip(tr("Sürükle: taşı   Tekerlek: boyut   Çift tık: kapat"))
        self.pixmap, self.scale, self._grab = pixmap, 1.0, None
        area = active_area()
        self.scale = min(1.0, area.width() * 0.6 / pixmap.width(), area.height() * 0.6 / pixmap.height())
        self._fit()
        self.move(area.center() - QPoint(self.width() // 2, self.height() // 2))

    def _fit(self):
        self.resize(int(self.pixmap.width() * self.scale) + 8, int(self.pixmap.height() * self.scale) + 8)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        path = cam.rounded(r, 10)
        p.setClipPath(path)
        p.drawPixmap(r, self.pixmap, QRectF(self.pixmap.rect()))
        p.setClipping(False)
        p.setPen(QPen(QColor(0, 0, 0, 60), 5))
        p.drawPath(path)
        p.setPen(QPen(QColor(255, 255, 255, 200), 1.6))
        p.drawPath(path)

    def wheelEvent(self, event):
        center = self.geometry().center()
        self.scale = max(0.1, min(4.0, self.scale * (1.1 if event.angleDelta().y() > 0 else 1 / 1.1)))
        self._fit()
        self.move(center - QPoint(self.width() // 2, self.height() // 2))

    def mousePressEvent(self, event):
        self._grab = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event):
        if self._grab is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._grab)

    def mouseDoubleClickEvent(self, _event):
        self.close()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()
