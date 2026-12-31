"""Çoklu dil. Koddaki Türkçe yazı anahtardır, karşılığı diller/<kod>.json içindedir.

Yeni dil eklemek için diller klasörüne bir JSON daha koymak yeter; listede kendiliğinden çıkar.
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import unicodedata
from pathlib import Path

KLASOR = Path(__file__).resolve().parent / "diller"
SECIM = Path(os.environ.get("APPDATA") or Path.home()) / "Toolbox" / "dil.txt"


def diller() -> dict[str, str]:
    """Kod -> dilin kendi adı."""
    out = {"tr": "Türkçe"}
    for path in sorted(KLASOR.glob("*.json")):
        try:
            out[path.stem] = json.loads(path.read_text(encoding="utf-8"))["_ad"]
        except (OSError, ValueError, KeyError):
            continue
    return out


def pc_dili() -> str:
    """Windows'un görüntü dili; Toolbox'ta yoksa İngilizce."""
    name = ctypes.create_unicode_buffer(85)
    ctypes.windll.kernel32.LCIDToLocaleName(ctypes.windll.kernel32.GetUserDefaultUILanguage(), name, 85, 0)
    code = name.value.split("-")[0].lower()
    return code if code in diller() else "en"


def secili() -> str:
    """Kullanıcının seçtiği dil; seçmediyse boş."""
    try:
        code = SECIM.read_text(encoding="utf-8-sig").strip().lower()
    except (OSError, ValueError):
        return ""
    return code if code in diller() else ""


def sec(code: str) -> None:
    """Boş kod: yine bilgisayarın diline uy. Toolbox yeniden açılınca geçerli olur."""
    if code:
        SECIM.parent.mkdir(parents=True, exist_ok=True)
        SECIM.write_text(code, encoding="utf-8")
    else:
        SECIM.unlink(missing_ok=True)


KOD = secili() or pc_dili()
# Türkçesi aynı, başka dilde ayrı olan yazılar "#" ile ayrılır.
_metin: dict = {"Küçült#pencere": "Küçült", "Kapat#sistem": "Kapat", "Açık#durum": "Açık", "Açık#hava": "Açık", "Aç#program": "Aç"}
BINLIK = {"en": ",", "fr": "\u202f", "ru": "\u202f"}.get(KOD, ".")
if KOD != "tr":
    _metin = json.loads((KLASOR / f"{KOD}.json").read_text(encoding="utf-8"))


def tr(text: str, *args) -> str:
    text = _metin.get(text, text)
    return text.format(*args) if args else text


def sayi(text: str) -> str:
    """12.5 -> 12,5 (ondalığı virgülle yazan dillerde)."""
    return text if KOD == "en" else text.replace(".", ",")


# --- Hatırlatıcı cümleleri ------------------------------------------------------

# once/sonra: sürenin önündeki ya da arkasındaki söz ("in 20 min", "20 dk sonra").
# on: günün önündeki söz ("on friday"). her: her gün, her sabah, her akşam. gunler pazartesiden başlar.
ZAMAN = {
    "tr": dict(
        sayi={"yarım": 0.5, "bir": 1}, once=[], sonra=["sonraya", "sonra"],
        minutes=["dakika", "dk"], hours=["saat", "sa"], days=["gün"], weeks=["hafta"],
        her=[["her gün"], ["her sabah"], ["her akşam"]], bugun=["bugün"], yarin=["yarın"],
        gunler=["pazartesi", "salı", "çarşamba", "perşembe", "cuma", "cumartesi", "pazar"], on=[], ek=["günü"],
        ogun={"sabah": 9, "öğle": 12, "akşam": 19, "gece": 22}, saat=["saat"],
    ),
    "en": dict(
        sayi={"half an": 0.5, "half": 0.5, "an": 1, "a": 1, "one": 1}, once=["in", "after"], sonra=["from now", "later"],
        minutes=["minutes", "minute", "mins", "min"], hours=["hours", "hour", "hrs", "hr", "h"], days=["days", "day"], weeks=["weeks", "week"],
        her=[["every day", "daily"], ["every morning"], ["every evening", "every night"]], bugun=["today"], yarin=["tomorrow"],
        gunler=["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"], on=["on"], ek=[],
        ogun={"morning": 9, "noon": 12, "evening": 19, "tonight": 20, "night": 22}, saat=["at"],
    ),
    "de": dict(
        sayi={"einer halben": 0.5, "halbe": 0.5, "halben": 0.5, "einer": 1, "einem": 1, "eine": 1, "ein": 1}, once=["in"], sonra=[],
        minutes=["minuten", "minute", "min"], hours=["stunden", "stunde", "std"], days=["tagen", "tage", "tag"], weeks=["wochen", "woche"],
        her=[["jeden tag", "täglich"], ["jeden morgen"], ["jeden abend"]], bugun=["heute"], yarin=["morgen"],
        gunler=["montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag"], on=["am"], ek=[],
        ogun={"früh": 9, "vormittag": 9, "mittag": 12, "abend": 19, "nacht": 22}, saat=["um"],
    ),
    "fr": dict(
        sayi={"une demi": 0.5, "demi": 0.5, "une": 1, "un": 1}, once=["dans"], sonra=[],
        minutes=["minutes", "minute", "min"], hours=["heures", "heure"], days=["jours", "jour"], weeks=["semaines", "semaine"],
        her=[["tous les jours", "chaque jour"], ["tous les matins", "chaque matin"], ["tous les soirs", "chaque soir"]], bugun=["aujourd'hui"], yarin=["demain"],
        gunler=["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"], on=["le"], ek=[],
        ogun={"matin": 9, "midi": 12, "soir": 19, "nuit": 22}, saat=["à"],
    ),
    "es": dict(
        sayi={"media": 0.5, "medio": 0.5, "una": 1, "un": 1}, once=["dentro de", "en"], sonra=[],
        minutes=["minutos", "minuto", "min"], hours=["horas", "hora"], days=["días", "día"], weeks=["semanas", "semana"],
        her=[["todos los días", "cada día"], ["todas las mañanas", "cada mañana"], ["todas las noches", "cada noche"]], bugun=["hoy"], yarin=["mañana"],
        gunler=["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"], on=["el"], ek=[],
        ogun={"por la mañana": 9, "mediodía": 12, "por la tarde": 17, "por la noche": 21}, saat=["a las", "a la"],
    ),
    "ru": dict(
        sayi={"полчаса": 0.5, "один": 1, "одну": 1}, once=["через"], sonra=[],
        minutes=["минуты", "минуту", "минут", "мин"], hours=["часов", "часа", "час", "ч"], days=["дней", "дня", "день"], weeks=["недели", "неделю", "недель"],
        her=[["каждый день", "ежедневно"], ["каждое утро"], ["каждый вечер"]], bugun=["сегодня"], yarin=["завтра"],
        gunler=["понедельник", "вторник", "среду|среда", "четверг", "пятницу|пятница", "субботу|суббота", "воскресенье"], on=["в", "во"], ek=[],
        ogun={"утром": 9, "днём": 13, "вечером": 19, "ночью": 22}, saat=["в", "во"],
    ),
}


def sade(text: str) -> str:
    """Küçük harfe çevirip aksanları atar; harf sayısı değişmez."""
    text = text.replace("İ", "i").replace("I", "i").replace("ı", "i").replace("’", "'")
    return "".join(unicodedata.normalize("NFD", ch.lower()[:1] or ch)[0] for ch in text)


def secenek(words) -> str:
    """Sözlerden, uzunu önce deneyen düzenli ifade parçası."""
    flat = [sade(part) for word in words for part in word.split("|")]
    return "|".join(re.escape(w).replace(r"\ ", r"\s+") for w in sorted(flat, key=len, reverse=True)) or r"(?!)"
