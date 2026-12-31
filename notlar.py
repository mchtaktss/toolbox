"""Cam not paneli ve hatırlatıcılar. Not Defteri açılmaz, her şey burada durur."""

from __future__ import annotations

import json
import os
import re
import secrets
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
)

import dil
import islem
import pencereler as pen
from dil import tr

AYLAR = tr("Oca Şub Mar Nis May Haz Tem Ağu Eyl Eki Kas Ara").split()


def save_json(path: Path, data) -> None:
    """Yarım yazılmış dosya kalmasın diye önce yanına yazıp yer değiştirir."""
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temp, path)


def load_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        # Bozuk dosyanın üstüne yazılmaz, kenara alınır.
        path.replace(path.with_name(f"{path.stem}-bozuk-{islem.stamp()}.json"))
        return default


def parse_reminder(text: str, now: datetime | None = None):
    """'20 dk sonra çay', 'yarın 09:30 toplantı', 'her gün 18:00 ilaç' → (zaman, metin, tekrar)."""
    now = now or datetime.now()
    left = text.strip()
    z = dil.ZAMAN.get(dil.KOD, dil.ZAMAN["en"])
    sec = dil.secenek

    def cut(match):
        nonlocal left
        left = left[: match.start()] + " " + left[match.end():]

    def find(pattern):
        return re.search(pattern, dil.sade(left))

    amounts = {dil.sade(word): value for word, value in z["sayi"].items()}
    units = {dil.sade(word): unit for unit in ("minutes", "hours", "days", "weeks") for word in z[unit]}
    count = rf"\d+(?:[.,]\d+)?|(?:{sec(amounts)})\b"
    before = sec(z["once"])
    span = timedelta()
    while True:
        # Sayı söylenmeden de olur: "через час".
        match = find(
            rf"\b(?:(?:{before})\s+)?({count})[\s-]*({sec(units)})\b(?!\s*:)(?:\s*(?:{sec(z['sonra'])})\b)?"
        ) or find(rf"\b(?:{before})\s+()({sec(units)})\b(?!\s*:)") or find(rf"\b(?:{before})\s+(полчаса)()\b")
        if not match:
            break
        raw = " ".join(match.group(1).split())
        amount = amounts.get(raw) or (float(raw.replace(",", ".")) if raw else 1.0)
        unit = units.get(match.group(2), "hours")
        span += timedelta(**{unit: amount})
        cut(match)

    repeat = ""
    default_hour = 9
    for words, hour in zip(z["her"], (9, 9, 19)):
        match = find(rf"\b(?:{sec(words)})\b")
        if match:
            repeat, default_hour = "gun", hour
            cut(match)
            break

    day = None
    weekday = None
    if not repeat:
        tail = rf"(?:\s+(?:{sec(z['ek'])}))?\b"
        lead = rf"(?:(?:{sec(z['on'])})\s+)?"
        choices = [("bugun", z["bugun"]), ("yarin", z["yarin"]), *enumerate([w] for w in z["gunler"])]
        hits = [(m.start(), key, m) for key, words in choices if (m := find(rf"\b{lead}(?:{sec(words)}){tail}"))]
        if hits:
            _start, key, match = min(hits, key=lambda hit: hit[0])
            if key == "bugun":
                day = now.date()
            elif key == "yarin":
                day = now.date() + timedelta(days=1)
            else:
                weekday = key
                day = now.date() + timedelta(days=(weekday - now.weekday()) % 7)
            cut(match)
    parts = {dil.sade(word): hour for word, hour in z["ogun"].items()}
    match = find(rf"\b({sec(parts)})\b") if (day or repeat) else None
    if match:
        default_hour = parts[" ".join(match.group(1).split())]

    clock = None
    at = rf"(?:\b(?:{sec(z['saat'])})\s*)?"
    match = find(at + r"\b(1[0-2]|0?[1-9])(?:[:.]([0-5]\d))?\s*(am|pm)\b") if dil.KOD == "en" else None
    if match:
        clock = (int(match.group(1)) % 12 + (12 if match.group(3) == "pm" else 0), int(match.group(2) or 0))
    else:
        match = find(at + r"\b([01]?\d|2[0-3])[:.]([0-5]\d)(\s*'?\s*(de|da|te|ta|uhr))?\b")
        if match:
            clock = (int(match.group(1)), int(match.group(2)))
    if match:
        cut(match)

    if span:
        when = now + span
        if clock:
            when = when.replace(hour=clock[0], minute=clock[1], second=0, microsecond=0)
    elif day or clock or repeat:
        hour, minute = clock or (default_hour, 0)
        base = day or now.date()
        when = datetime(base.year, base.month, base.day, hour, minute)
        if when <= now:
            if day == now.date() and weekday is None:
                raise RuntimeError(tr("Bu saat geçti. İleri bir saat yaz."))
            when += timedelta(days=7 if weekday is not None else 1)
    else:
        raise RuntimeError(tr("Zamanı anlayamadım. Örnek: 20 dk sonra çay  ya da  yarın 09:30 toplantı"))
    message = " ".join(left.split()).strip(" -,") or tr("Hatırlatma")
    return when, islem.transform(message[:1], "upper") + message[1:], repeat


def when_text(stamp: float, repeat: str = "") -> str:
    when, today = datetime.fromtimestamp(stamp), datetime.now().date()
    clock = when.strftime("%H:%M")
    if repeat:
        return tr("Her gün {0}", clock)
    days = (when.date() - today).days
    if days == 0:
        return tr("Bugün {0}", clock)
    if days == 1:
        return tr("Yarın {0}", clock)
    return f"{when.day} {AYLAR[when.month - 1]} {clock}"


class Reminders(QObject):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.path = islem.app_data() / "hatirlaticilar.json"
        self.items = load_json(self.path, [])
        self.popups = {}

    def save(self):
        self.items.sort(key=lambda r: r["zaman"])
        save_json(self.path, self.items)
        self.changed.emit()

    def add(self, text: str) -> dict:
        when, message, repeat = parse_reminder(text)
        item = dict(id=secrets.token_hex(4), zaman=when.timestamp(), metin=message, tekrar=repeat)
        self.items.append(item)
        self.save()
        return item

    def remove(self, ident: str):
        self.items = [r for r in self.items if r["id"] != ident]
        self.save()

    def next_text(self) -> str:
        if not self.items:
            return ""
        first = self.items[0]
        return f"{when_text(first['zaman'], first['tekrar'])}\n{first['metin']}"

    def check(self):
        """Her saniye çağrılır. Program kapalıyken geçenler açılışta gösterilir."""
        now = datetime.now()
        due = [r for r in self.items if r["zaman"] <= now.timestamp()]
        if not due:
            return
        for item in due:
            if item["tekrar"]:
                when = datetime.fromtimestamp(item["zaman"])
                while when <= now:
                    when += timedelta(days=1)
                item["zaman"] = when.timestamp()
            else:
                self.items.remove(item)
            self._popup(dict(item))
        self.save()

    def _popup(self, item):
        old = self.popups.pop(item["id"], None)
        if old:
            old.close()
        used = {p.slot for p in self.popups.values()}
        slot = next(i for i in range(len(used) + 1) if i not in used)
        popup = ReminderPopup(item, slot)
        popup.snoozed.connect(self._snooze)
        popup.finished.connect(lambda _r, i=item["id"]: self.popups.pop(i, None))
        self.popups[item["id"]] = popup
        popup.show()
        QApplication.beep()

    def _snooze(self, item, minutes):
        when = (datetime.now() + timedelta(minutes=minutes)).timestamp()
        self.items.append(dict(item, id=secrets.token_hex(4), zaman=when, tekrar=""))
        self.save()


class ReminderPopup(pen.GlassDialog):
    """Kapatılana kadar sağ üstte bekler, yazı yazarken araya girmez."""

    snoozed = Signal(dict, int)

    def __init__(self, item, index):
        super().__init__(360, 150, "#FFB020")
        self.slot = index
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.move(
            area.right() - self.width() + pen.MARGIN - 14,
            area.top() + 14 - pen.MARGIN + (index % 4) * 164,
        )
        self.back.grab(self.geometry())
        self.heading(tr("Hatırlatıcı"), item["metin"])
        self.box.addStretch(1)

        def snooze():
            self.snoozed.emit(item, 10)
            self.accept()

        self.buttons((tr("10 dk ertele"), snooze, False), (tr("Tamam"), self.accept, True))

    def showEvent(self, event):
        # Üst sınıf pencereyi öne alıp klavyeyi kaptırırdı; burada yalnız gösterilir.
        pen.QDialog.showEvent(self, event)
        self.raise_()


class Panel(pen.GlassDialog):
    """Çubuğun solunda duran, açık kalan cam panel."""

    def __init__(self, width, height, accent):
        super().__init__(width, height, accent)
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.move(area.right() - self.width() - 90, area.center().y() - self.height() // 2)
        self.back.grab(self.geometry())
        self.moved = QTimer(self, singleShot=True, interval=30, timeout=self._refresh)

    def _refresh(self):
        self.hide()
        QTimer.singleShot(60, self._reshow)

    def _reshow(self):
        self.back.grab(self.geometry())
        self.show()

    def mouseReleaseEvent(self, event):
        # Taşınınca camın arkasındaki görüntü yeni yere göre alınır.
        dragged = self._grab is not None and getattr(self, "_from", None) not in (None, self.pos())
        super().mouseReleaseEvent(event)
        if dragged:
            self.moved.start()

    def mousePressEvent(self, event):
        self._from = QPoint(self.pos())
        super().mousePressEvent(event)


class NotePanel(Panel):
    def __init__(self):
        super().__init__(560, 400, "#FFB020")
        self.path = islem.app_data() / "notlar.json"
        self.notes = load_json(self.path, [])
        self.current = None
        self.undo = None
        self.heading(tr("Notlar"))
        row = QHBoxLayout()
        row.setSpacing(14)
        self.list = QListWidget()
        self.list.setFixedWidth(170)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setStyleSheet(
            "QListWidget::item { padding: 8px 10px; border-radius: 10px; }"
            "QListWidget::item:selected { background: rgba(255,176,32,0.55); }"
        )
        self.list.currentItemChanged.connect(self._select)
        self.edit = QPlainTextEdit()
        self.edit.setPlaceholderText(tr("Yazmaya başla, kendiliğinden kaydedilir."))
        self.edit.textChanged.connect(self._typed)
        row.addWidget(self.list)
        row.addWidget(self.edit, 1)
        self.box.addLayout(row, 1)
        self.info = QLabel("")
        self.info.setObjectName("alt")
        self.box.addWidget(self.info)
        self.buttons(
            (tr("Sil"), self.delete, False), (tr("Yeni not"), self.new, False), (tr("Kapat"), self.close, True)
        )
        self.saver = QTimer(self, singleShot=True, interval=400, timeout=self.save)
        self._fill()

    @staticmethod
    def _title(note):
        first = next((line.strip() for line in note["metin"].splitlines() if line.strip()), "")
        return first[:24] or tr("Boş not")

    def _fill(self, ident=None):
        self.list.blockSignals(True)
        self.list.clear()
        for note in self.notes:
            item = QListWidgetItem(self._title(note))
            item.setData(Qt.ItemDataRole.UserRole, note["id"])
            item.setSizeHint(QSize(100, 36))
            self.list.addItem(item)
        self.list.blockSignals(False)
        ids = [note["id"] for note in self.notes]
        self.list.setCurrentRow(ids.index(ident) if ident in ids else 0 if ids else -1)
        self._select()

    def _select(self, *_args):
        item = self.list.currentItem()
        ident = item.data(Qt.ItemDataRole.UserRole) if item else None
        self.current = next((n for n in self.notes if n["id"] == ident), None)
        self.edit.blockSignals(True)
        self.edit.setPlainText(self.current["metin"] if self.current else "")
        self.edit.blockSignals(False)
        self._status()

    def _status(self):
        if self.current:
            when = datetime.fromtimestamp(self.current["zaman"])
            self.info.setText(tr("Kaydedildi  ·  {0} {1} {2}", when.day, AYLAR[when.month - 1], f'{when:%H:%M}'))
        else:
            self.info.setText("")

    def _typed(self):
        text = self.edit.toPlainText()
        if self.current is None:
            if not text:
                return
            self.current = dict(id=secrets.token_hex(4), metin="", zaman=0)
            self.notes.insert(0, self.current)
            item = QListWidgetItem("")
            item.setData(Qt.ItemDataRole.UserRole, self.current["id"])
            item.setSizeHint(QSize(100, 36))
            self.list.blockSignals(True)
            self.list.insertItem(0, item)
            self.list.setCurrentRow(0)
            self.list.blockSignals(False)
        self.current["metin"] = text
        self.current["zaman"] = datetime.now().timestamp()
        self.list.currentItem().setText(self._title(self.current))
        self.info.setText(tr("Yazılıyor…"))
        self.saver.start()

    def save(self):
        save_json(self.path, [n for n in self.notes if n["metin"].strip()])
        self._status()

    def new(self, text=""):
        if not text and self.notes and not self.notes[0]["metin"].strip():
            self._fill(self.notes[0]["id"])
        else:
            note = dict(id=secrets.token_hex(4), metin=text, zaman=datetime.now().timestamp())
            self.notes.insert(0, note)
            self._fill(note["id"])
            self.save()
        self.edit.setFocus()

    def delete(self):
        if self.current and (
            not self.current["metin"].strip()
            or pen.confirm(tr("Not silinsin mi?"), self._title(self.current), tr("Sil"))
        ):
            self.notes.remove(self.current)
            self._fill()
            self.save()

    def reject(self):
        # Kapat düğmesi, Esc ve pencere kapatma hep buraya gelir. Burada close()
        # çağırmak kapanışı iptal eder; pencereyi üst sınıf gizler.
        self.saver.stop()
        self.save()
        super().reject()


class ReminderPanel(Panel):
    def __init__(self, store: Reminders):
        super().__init__(440, 400, "#FFB020")
        self.store = store
        self.heading(tr("Hatırlatıcılar"), tr("Ne zaman, ne: “20 dk sonra çay”, “yarın 09:30 toplantı”, “her gün 18:00 ilaç”"))
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(tr("Hatırlatmamı istediğin şey…"))
        self.edit.returnPressed.connect(self.add)
        self.box.addWidget(self.edit)
        self.info = QLabel("")
        self.info.setObjectName("alt")
        self.info.setWordWrap(True)
        self.edit.textChanged.connect(self._preview)
        self.box.addWidget(self.info)
        self.list = QListWidget()
        self.list.setStyleSheet(
            "QListWidget::item { padding: 8px 10px; border-radius: 10px; }"
            "QListWidget::item:selected { background: rgba(255,176,32,0.55); }"
        )
        self.box.addWidget(self.list, 1)
        self.buttons(
            (tr("Seçileni sil"), self.delete, False), (tr("Kapat"), self.close, False), (tr("Ekle"), self.add, True)
        )
        store.changed.connect(self.fill)
        self.fill()
        self.edit.setFocus()

    def _preview(self, text):
        if not text.strip():
            self.info.setText("")
            return
        try:
            when, message, repeat = parse_reminder(text)
            self.info.setText(f"{when_text(when.timestamp(), repeat)}  →  {message}")
        except RuntimeError as exc:
            self.info.setText(str(exc))

    def fill(self):
        self.list.clear()
        for r in self.store.items:
            item = QListWidgetItem(f"{when_text(r['zaman'], r['tekrar'])}   {r['metin']}")
            item.setData(Qt.ItemDataRole.UserRole, r["id"])
            self.list.addItem(item)

    def add(self):
        if not self.edit.text().strip():
            return
        try:
            item = self.store.add(self.edit.text())
        except RuntimeError as exc:
            self.info.setText(str(exc))
            return
        self.edit.clear()
        self.info.setText(tr("Kuruldu: {0}", when_text(item['zaman'], item['tekrar'])))

    def delete(self):
        item = self.list.currentItem()
        if item:
            self.store.remove(item.data(Qt.ItemDataRole.UserRole))
