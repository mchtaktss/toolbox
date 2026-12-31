"""Ada'nın gösterdiği bilgiler: ses, parlaklık, müzik, Wi-Fi/Bluetooth, hava, işlemci."""

from __future__ import annotations

import asyncio
import ctypes
import json
import threading
import time
import urllib.parse
import urllib.request
import uuid
from ctypes import wintypes

import psutil
from PySide6.QtCore import QObject, Signal

import araclar
import dil
import islem
from dil import tr

# --- Ses düzeyi (Windows Core Audio) ----------------------------------------------


def _guid(text: str):
    return (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


def _call(this, index, *args, types=()):
    """COM nesnesinin sıradaki işlevini çağırır; hata kodunda OSError verir."""
    table = ctypes.cast(this, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    proto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)
    code = proto(table[index])(this, *args)
    if code < 0:
        raise OSError(code)


def _calistir(work):
    """Windows'a sorulan iş; yanıt vermeyen bir oynatıcı bütün bilgileri durdurmasın."""

    async def limited():
        return await asyncio.wait_for(work, 6)

    try:
        return asyncio.run(limited())
    except asyncio.TimeoutError:
        raise OSError(tr("Olmadı, tekrar dene.")) from None


def _ses_nesnesi(fn):
    ole = ctypes.WinDLL("ole32")
    # Bu parçacıkta COM'u başkası (Qt) açtıysa kapatmak da onun işidir.
    mine = ole.CoInitializeEx(None, 0) >= 0
    V, P = ctypes.c_void_p, ctypes.byref
    held = []
    try:
        enum, device, volume = V(), V(), V()
        if ole.CoCreateInstance(
            _guid("BCDE0395-E52F-467C-8E3D-C4579291692E"), None, 1, _guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), P(enum)
        ) < 0:
            raise OSError("ses")
        held.append(enum)
        _call(enum, 4, 0, 1, P(device), types=(ctypes.c_int, ctypes.c_int, V))
        held.append(device)
        _call(device, 3, _guid("5CDF2C82-841E-4546-9722-0CF74078229A"), 1, None, P(volume), types=(V, ctypes.c_uint, V, V))
        held.append(volume)
        return fn(volume)
    finally:
        for item in reversed(held):
            _call(item, 2)
        if mine:
            ole.CoUninitialize()


def ses_oku() -> tuple[float, bool]:
    def read(volume):
        level, mute = ctypes.c_float(), ctypes.c_int()
        _call(volume, 9, ctypes.byref(level), types=(ctypes.c_void_p,))
        _call(volume, 15, ctypes.byref(mute), types=(ctypes.c_void_p,))
        return level.value, bool(mute.value)

    return _ses_nesnesi(read)


def ses_yaz(level: float) -> None:
    level = max(0.0, min(1.0, level))
    _ses_nesnesi(lambda v: _call(v, 7, level, None, types=(ctypes.c_float, ctypes.c_void_p)))


def ses_sustur(on: bool) -> None:
    _ses_nesnesi(lambda v: _call(v, 14, int(on), None, types=(ctypes.c_int, ctypes.c_void_p)))


# --- Parlaklık: önce monitörün kendisi (DDC/CI), olmazsa dizüstü ekranı (WMI) ---------


class _Monitor(ctypes.Structure):
    _fields_ = [("handle", wintypes.HANDLE), ("name", wintypes.WCHAR * 128)]


def _monitor(fn):
    user, dx = ctypes.WinDLL("user32"), ctypes.WinDLL("dxva2")
    user.MonitorFromPoint.restype = ctypes.c_void_p
    main, count = ctypes.c_void_p(user.MonitorFromPoint(wintypes.POINT(0, 0), 1)), wintypes.DWORD()
    if not dx.GetNumberOfPhysicalMonitorsFromHMONITOR(main, ctypes.byref(count)) or not count.value:
        return None
    items = (_Monitor * count.value)()
    if not dx.GetPhysicalMonitorsFromHMONITOR(main, count, items):
        return None
    try:
        return fn(dx, wintypes.HANDLE(items[0].handle))
    finally:
        dx.DestroyPhysicalMonitors(count, items)


def _ddc_oku(dx, handle):
    low, now, high = wintypes.DWORD(), wintypes.DWORD(), wintypes.DWORD()
    if not dx.GetMonitorBrightness(handle, ctypes.byref(low), ctypes.byref(now), ctypes.byref(high)):
        return None
    return low.value, now.value, max(high.value, low.value + 1)


def parlak_oku() -> float | None:
    """0..1; ekran desteklemiyorsa None."""
    got = _monitor(_ddc_oku)
    if got:
        return (got[1] - got[0]) / (got[2] - got[0])
    try:
        text = islem.run_ps(
            "$ErrorActionPreference='Stop'\n(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness).CurrentBrightness",
            timeout=15,
        )
        return int(text.split()[0]) / 100
    except (RuntimeError, ValueError, IndexError):
        return None


def parlak_yaz(level: float) -> None:
    level = max(0.05, min(1.0, level))

    def put(dx, handle):
        got = _ddc_oku(dx, handle)
        return bool(got and dx.SetMonitorBrightness(handle, wintypes.DWORD(round(got[0] + level * (got[2] - got[0])))))

    if not _monitor(put):
        araclar.brightness_set(round(level * 100))


# --- Müzik -------------------------------------------------------------------------


async def _oturum():
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager

    return (await Manager.request_async()).get_current_session()


async def _muzik(old: dict) -> dict:
    session = await _oturum()
    if session is None:
        return {}
    info = await session.try_get_media_properties_async()
    out = {"ad": info.title or "", "kisi": info.artist or "", "caliyor": int(session.get_playback_info().playback_status) == 4}
    if not out["ad"]:
        return {}
    line = session.get_timeline_properties()
    out["konum"], out["sure"] = line.position.total_seconds(), line.end_time.total_seconds()
    out["an"] = line.last_updated_time.timestamp()
    if (out["ad"], out["kisi"]) == (old.get("ad"), old.get("kisi")) and old.get("kapak"):
        out["kapak"] = old["kapak"]
    elif info.thumbnail is not None:
        from winrt.windows.storage.streams import Buffer, InputStreamOptions

        stream = await info.thumbnail.open_read_async()
        size = min(int(stream.size), 4_000_000)
        buffer = await stream.read_async(Buffer(size), size, InputStreamOptions.NONE)
        out["kapak"] = bytes(memoryview(buffer))
        stream.close()
    return out


def muzik_oku(old: dict) -> dict:
    return _calistir(_muzik(old))


def muzik_komut(name: str) -> None:
    """name: try_toggle_play_pause_async, try_skip_next_async, try_skip_previous_async"""

    async def go():
        session = await _oturum()
        if session is not None:
            await getattr(session, name)()

    _calistir(go())


# --- Wi-Fi ve Bluetooth -----------------------------------------------------------------


async def _radyolar():
    from winrt.windows.devices.radios import Radio

    return {int(radio.kind): radio for radio in await Radio.get_radios_async()}


RADYO = {"wifi": 1, "bt": 3}


def radyo_oku() -> dict[str, bool]:
    """Bilgisayarda olmayan radyo sözlükte yer almaz."""

    async def go():
        found = await _radyolar()
        return {name: int(found[kind].state) == 1 for name, kind in RADYO.items() if kind in found}

    return _calistir(go())


def radyo_yaz(name: str, on: bool) -> None:
    from winrt.windows.devices.radios import RadioState

    async def go():
        radio = (await _radyolar()).get(RADYO[name])
        if radio is not None:
            await radio.set_state_async(RadioState.ON if on else RadioState.OFF)

    _calistir(go())


# --- Hava (open-meteo.com; yalnız seçilen şehrin adı ve konumu gider) ----------------------


def _json(url: str, **params) -> dict:
    request = urllib.request.Request(url + "?" + urllib.parse.urlencode(params), headers={"User-Agent": "Toolbox"})
    with urllib.request.urlopen(request, timeout=12) as answer:
        return json.loads(answer.read(200_000))


def sehir_bul(name: str) -> dict:
    try:
        found = _json("https://geocoding-api.open-meteo.com/v1/search", name=name, count=1, language=dil.KOD, format="json")
    except OSError as exc:
        raise RuntimeError(tr("Hava bilgisi alınamadı, interneti denetle.")) from exc
    if not found.get("results"):
        raise RuntimeError(tr("{0} bulunamadı.", name))
    first = found["results"][0]
    return {"ad": first["name"], "lat": round(first["latitude"], 2), "lon": round(first["longitude"], 2)}


def hava_oku(place: dict) -> dict:
    now = _json(
        "https://api.open-meteo.com/v1/forecast", latitude=place["lat"], longitude=place["lon"],
        current="temperature_2m,weather_code,is_day", daily="temperature_2m_max,temperature_2m_min",
        timezone="auto", forecast_days=1,
    )
    code, day = now["current"]["weather_code"], now["current"]["is_day"]
    kinds = (
        (0, tr("Açık#hava"), "gunes" if day else "ay"), (2, tr("Az bulutlu"), "parcali" if day else "bulut"), (3, tr("Bulutlu"), "bulut"),
        (48, tr("Sisli"), "sis"), (67, tr("Yağmurlu"), "yagmur"), (77, tr("Karlı"), "kar"),
        (82, tr("Sağanak"), "yagmur"), (86, tr("Karlı"), "kar"), (99, tr("Fırtına"), "firtina"),
    )
    _top, text, icon = next(k for k in kinds if code <= k[0])
    return {
        "derece": round(now["current"]["temperature_2m"]), "yazi": text, "simge": icon,
        "ust": round(now["daily"]["temperature_2m_max"][0]), "alt": round(now["daily"]["temperature_2m_min"][0]),
    }


# --- Hepsini arka planda tazeleyen iş ------------------------------------------------------


class Veri(QObject):
    """Arayüz hiç beklemez: okuma ve yazma tek iş parçacığında, sonuç degisti ile gelir."""

    degisti = Signal()
    hata = Signal(str)

    def __init__(self, log=print):
        super().__init__()
        self.log = log
        self.cpu = self.ram = 0
        self.pil, self.sarj = None, False
        self.inen = self.giden = self.bos = 0
        self.ses, self.sessiz = 0.0, False
        self.parlak = None
        self.muzik: dict = {}
        self.radyo: dict = {}
        self.hava: dict = {}
        self.sehir: dict = {}
        self.acik = False  # Panel açıkken daha sık bakılır.
        self.uyku = False  # Oyunda hiçbir şey sorulmaz.
        self._jobs: dict = {}
        self._due: dict = {}
        self._said: set = set()
        self._wake, self._stop = threading.Event(), False
        self._net = None
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def basla(self):
        self._thread.start()

    def bitir(self):
        self._stop = True
        self._wake.set()
        # Süren Windows çağrısı yarıda kesilirse kapanış çöker; bitmesi beklenir.
        self._thread.join(2)

    def yap(self, name: str, fn, *again):
        """Yazma işi; aynı ad beklerken gelirse yalnız sonuncusu yapılır (kaydırma çubuğu)."""
        self._jobs[name] = fn
        for key in again:
            self._due[key] = 0
        self._wake.set()

    def tazele(self, *names):
        for name in names:
            self._due[name] = 0
        self._wake.set()

    def _loop(self):
        steps = {
            "sistem": (self._sistem, 2, 2), "muzik": (self._muzik, 1, 3), "ses": (self._ses, 1, 5),
            "radyo": (self._radyo, 4, 60), "parlak": (self._parlak, 30, 600), "hava": (self._hava, 1200, 1200),
        }
        while not self._stop:
            while self._jobs:
                name = next(iter(self._jobs))
                self._try(name, self._jobs.pop(name), loud=True)
            if not self.uyku:
                for name, (fn, quick, slow) in steps.items():
                    if self._jobs or self._stop:
                        break
                    if time.monotonic() >= self._due.get(name, 0):
                        self._due[name] = time.monotonic() + (quick if self.acik else slow)
                        self._try(name, fn)
                self.degisti.emit()
            self._wake.wait(0.5 if self.acik else 1)
            self._wake.clear()

    def _try(self, name, fn, loud=False):
        try:
            fn()
        except Exception as exc:
            if name not in self._said:  # Aynı hata günlüğü doldurmasın.
                self._said.add(name)
                self.log(f"Ada {name}: {exc!r}")
            if loud:
                self.hata.emit(str(exc))

    def _sistem(self):
        self.cpu, self.ram = round(psutil.cpu_percent()), round(psutil.virtual_memory().percent)
        battery = psutil.sensors_battery()
        self.pil, self.sarj = (round(battery.percent), bool(battery.power_plugged)) if battery else (None, False)
        now, net = time.monotonic(), psutil.net_io_counters()
        if self._net:
            span = max(0.1, now - self._net[0])
            self.inen, self.giden = (net.bytes_recv - self._net[1]) / span, (net.bytes_sent - self._net[2]) / span
        self._net = (now, net.bytes_recv, net.bytes_sent)
        self.bos = psutil.disk_usage("C:\\").free

    def _ses(self):
        self.ses, self.sessiz = ses_oku()

    def _parlak(self):
        self.parlak = parlak_oku()

    def _muzik(self):
        self.muzik = muzik_oku(self.muzik)

    def _radyo(self):
        self.radyo = radyo_oku()

    def _hava(self):
        self.hava = hava_oku(self.sehir) if self.sehir else {}
