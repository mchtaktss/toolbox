"""Yeni araçlar: metin tanıma, PDF şifreleme, pencere yönetimi, arama, hesap."""

from __future__ import annotations

import ast
import ctypes
import json
import math
import operator
import os
import re
import secrets
import shutil
import subprocess
import winreg
from ctypes import wintypes
from pathlib import Path

import psutil
import pymupdf

import dil
import islem
from dil import tr
from islem import beside, ok, open_image, run_ps, unique

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [ctypes.c_uint]
user32.SetLayeredWindowAttributes.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_ubyte, wintypes.DWORD]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.IsZoomed.argtypes = [wintypes.HWND]
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]

OCR = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics,ContentType=WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
  $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, $type) {
  $task = $asTask.MakeGenericMethod($type).Invoke($null, @($op))
  $null = $task.Wait(-1); $task.Result
}
$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($env:CAM_IN)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) { throw 'Windows metin tanima dili yuklu degil.' }
$result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
$stream.Dispose()
$text = ($result.Lines | ForEach-Object { $_.Text }) -join "`n"
[IO.File]::WriteAllText($env:CAM_OUT, $text, [Text.UTF8Encoding]::new($false))
"""


def read_text_from_image(path) -> str:
    """Windows'un kendi metin tanıması; görsel bilgisayardan çıkmaz."""
    folder = islem.app_data()
    source = folder / f"ocr-{secrets.token_hex(4)}.png"
    target = source.with_suffix(".txt")
    try:
        image = islem.flatten(open_image(path))
        longest = max(image.size)
        scale = min(3.0, 2400 / longest) if longest < 1200 else min(1.0, 4000 / longest)
        if scale != 1.0:
            image = image.resize((max(40, round(image.width * scale)), max(40, round(image.height * scale))))
        image.save(source)
        run_ps(OCR, {"CAM_IN": str(source), "CAM_OUT": str(target)}, 60)
        return target.read_text(encoding="utf-8").strip()
    finally:
        source.unlink(missing_ok=True)
        target.unlink(missing_ok=True)


def images_text(paths):
    parts = [read_text_from_image(path) for path in paths]
    text = "\n\n".join(part for part in parts if part)
    if not text:
        raise RuntimeError(tr("Görselde okunabilir yazı bulunamadı."))
    return ok(text=text, title=tr("Görseldeki yazı"))


SONG = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
  $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, $type) {
  $task = $asTask.MakeGenericMethod($type).Invoke($null, @($op))
  $null = $task.Wait(-1); $task.Result
}
$manager = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime]
$props = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties,Windows.Media.Control,ContentType=WindowsRuntime]
$session = (Await ($manager::RequestAsync()) $manager).GetCurrentSession()
$text = ''
if ($null -ne $session) {
  $info = Await ($session.TryGetMediaPropertiesAsync()) $props
  $text = $info.Title + "`n" + $info.Artist
}
[Console]::Write($text)
"""


def now_playing() -> str:
    """Spotify, tarayıcı gibi programların Windows'a bildirdiği parça adı."""
    title, _sep, artist = run_ps(SONG, timeout=15).strip().partition("\n")
    title = title if len(title) <= 40 else title[:39] + "…"
    return f"{title}\n{artist[:24]}".strip()


def argus_path() -> str:
    """Kurulu Argus'un yolu (github.com/Ray-lea/Argus); kurulu değilse boş."""
    folders = [os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Argus")]
    base = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, base) as root:
                for index in range(winreg.QueryInfoKey(root)[0]):
                    try:
                        with winreg.OpenKey(root, winreg.EnumKey(root, index)) as key:
                            if winreg.QueryValueEx(key, "DisplayName")[0] == "Argus":
                                folders.append(winreg.QueryValueEx(key, "InstallLocation")[0].strip('"'))
                    except OSError:
                        continue
        except OSError:
            continue
    for folder in folders:
        path = os.path.join(folder, "argus.exe")
        if os.path.isfile(path):
            return path
    return ""


def argus_install() -> bool:
    """Kurulumu kullanıcının gördüğü bir pencerede başlatır; winget yoksa False."""
    if not shutil.which("winget"):
        return False
    command = "winget install --id Ray-lea.Argus --exact --source winget"
    subprocess.Popen(["cmd", "/k", command], creationflags=subprocess.CREATE_NEW_CONSOLE)
    return True


def pdf_protect(paths, password: str):
    outs = []
    for raw in paths:
        with pymupdf.open(raw) as document:
            if document.needs_pass:
                raise RuntimeError(tr("{0} zaten parolalı.", Path(raw).name))
            dest = beside(raw, ".pdf", tr("parolali"))
            document.save(
                str(dest), encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=password, owner_pw=password
            )
        outs.append(dest)
    return ok(outs)


def pdf_unlock(paths, password: str):
    outs = []
    for raw in paths:
        with pymupdf.open(raw) as document:
            if document.needs_pass and not document.authenticate(password):
                raise RuntimeError(tr("{0}: parola yanlış.", Path(raw).name))
            dest = beside(raw, ".pdf", tr("parolasiz"))
            document.save(str(dest), encryption=pymupdf.PDF_ENCRYPT_NONE)
        outs.append(dest)
    return ok(outs)


def pdf_shrink(paths):
    outs, notes = [], []
    for raw in paths:
        before = Path(raw).stat().st_size
        dest = beside(raw, ".pdf", tr("kucuk"))
        with pymupdf.open(raw) as document:
            document.rewrite_images(dpi_threshold=160, dpi_target=130, quality=72)
            document.save(str(dest), garbage=4, deflate=True, clean=True)
        after = dest.stat().st_size
        if after >= before:
            dest.unlink()
            notes.append(tr("{0} zaten küçük.", Path(raw).name))
            continue
        notes.append(f"{islem.fmt_size(before)} → {islem.fmt_size(after)}")
        outs.append(dest)
    return ok(outs, notes)


def pdf_rotate(paths):
    outs = []
    for raw in paths:
        with pymupdf.open(raw) as document:
            for page in document:
                page.set_rotation((page.rotation + 90) % 360)
            dest = beside(raw, ".pdf", tr("dondurulmus"))
            document.save(str(dest))
        outs.append(dest)
    return ok(outs)


def bulk_rename(paths, pattern: str):
    pattern = pattern.strip()
    if not pattern:
        raise RuntimeError(tr("Ad boş olamaz."))
    if "#" not in pattern:
        pattern += " #"
    digits = max(2, len(str(len(paths))))
    # Bir dosya bozuksa hiçbirine dokunmamak için adlar önce denetlenir.
    if any(char in pattern for char in '<>:"/\\|?*'):
        raise RuntimeError(tr("Adında kullanılamayan karakter var."))
    outs = []
    for number, raw in enumerate(paths, 1):
        src = Path(raw)
        dest = src.with_name(pattern.replace("#", str(number).zfill(digits)) + src.suffix)
        if dest != src:
            dest = unique(dest)
            src.rename(dest)
        outs.append(dest)
    return ok(outs)


def password(length: int = 18) -> str:
    groups = ("abcdefghijkmnopqrstuvwxyz", "ABCDEFGHJKLMNPQRSTUVWXYZ", "23456789", "!@#$%*-_+?")
    chars = [secrets.choice(group) for group in groups]
    chars += [secrets.choice("".join(groups)) for _ in range(length - len(chars))]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def calculate(text: str) -> str | None:
    """1.250,50 * 20% gibi yazımı da anlar (İngilizcede 1,250.50); hesap değilse None döner."""
    source = text.strip().rstrip("=").replace("x", "*").replace("×", "*").replace("÷", "/")
    if not any(ch.isdigit() for ch in source) or not any(op in source for op in "+-*/%^"):
        return None
    if dil.KOD == "en":
        source = source.replace(",", "")
    elif "," in source:
        source = source.replace(".", "").replace(",", ".")
    else:
        # 1.250 gibi binlik ayraçlar nokta sayılmaz.
        source = re.sub(r"(?<![\d.])\d{1,3}(?:\.\d{3})+(?![\d.])", lambda m: m.group().replace(".", ""), source)
    source = source.replace("^", "**").replace("%", "/100")

    def walk(node):
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return node.value
        if isinstance(node, ast.UnaryOp) and type(node.op) in OPS:
            return OPS[type(node.op)](walk(node.operand))
        if isinstance(node, ast.BinOp):
            left, right = walk(node.left), walk(node.right)
            if isinstance(node.op, ast.Pow):
                if abs(right) > 64 or abs(left) > 1e6:
                    raise ValueError
                return left**right
            if type(node.op) in OPS:
                return OPS[type(node.op)](left, right)
        raise ValueError

    try:
        value = walk(ast.parse(source, mode="eval"))
        if isinstance(value, complex) or not math.isfinite(value):
            return None
    except (ValueError, SyntaxError, ZeroDivisionError, OverflowError, RecursionError, MemoryError):
        return None
    shown = f"{value:,.6f}".rstrip("0").rstrip(".")
    if dil.KOD == "en":
        return shown
    return shown.replace(",", "\0").replace(".", ",").replace("\0", ".")


def pretty_json(text: str) -> str:
    try:
        return json.dumps(json.loads(text), ensure_ascii=False, indent=2)
    except ValueError as exc:
        raise RuntimeError(tr("Panodaki metin geçerli JSON değil.")) from exc


# --- Öndeki pencere -------------------------------------------------------


def front_window() -> int:
    hwnd = user32.GetForegroundWindow()
    name = ctypes.create_unicode_buffer(64)
    if hwnd:
        user32.GetClassNameW(hwnd, name, 64)
    if not hwnd or name.value in {"Progman", "WorkerW", "Shell_TrayWnd"}:
        raise RuntimeError(tr("Önce bir pencereye tıkla, sonra dene."))
    return hwnd


def toggle_topmost() -> bool:
    hwnd = front_window()
    on = not (user32.GetWindowLongPtrW(hwnd, -20) & 0x8)
    if not user32.SetWindowPos(hwnd, -1 if on else -2, 0, 0, 0, 0, 0x13):
        raise RuntimeError(tr("Bu pencere yönetici yetkisiyle çalışıyor, değiştirilemedi."))
    return on


def toggle_ghost() -> bool:
    hwnd = front_window()
    style = user32.GetWindowLongPtrW(hwnd, -20)
    alpha = ctypes.c_ubyte(255)
    if style & 0x80000:
        user32.GetLayeredWindowAttributes(wintypes.HWND(hwnd), None, ctypes.byref(alpha), None)
    ghost = alpha.value > 250
    user32.SetWindowLongPtrW(hwnd, -20, style | 0x80000)
    if not user32.SetLayeredWindowAttributes(hwnd, 0, 200 if ghost else 255, 2):
        raise RuntimeError(tr("Bu pencere saydamlaştırılamadı."))
    return ghost


def toggle_maximize() -> None:
    hwnd = front_window()
    user32.ShowWindow(hwnd, 9 if user32.IsZoomed(hwnd) else 3)


def minimize() -> None:
    user32.ShowWindow(front_window(), 6)


def win_key(*keys) -> None:
    islem.chord((0x5B, *keys))


def fullscreen_running() -> bool:
    state = ctypes.c_int(0)
    ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state))
    return state.value in (2, 3, 4)


# --- Sistem ---------------------------------------------------------------


def keep_awake(on: bool) -> None:
    ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(0x80000003 if on else 0x80000000))


def toggle_dark() -> str:
    import winreg

    path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_READ | winreg.KEY_WRITE) as key:
        light = winreg.QueryValueEx(key, "AppsUseLightTheme")[0]
        for name in ("AppsUseLightTheme", "SystemUsesLightTheme"):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, 0 if light else 1)
    result = ctypes.c_size_t()
    user32.SendMessageTimeoutW(0xFFFF, 0x1A, 0, "ImmersiveColorSet", 2, 300, ctypes.byref(result))
    return tr("Koyu görünüm açık.") if light else tr("Açık görünüm açık.")


def brightness(delta: int):
    return brightness_set(f"([int]$b+({delta}))")


def brightness_set(value):
    """value: yüzde ya da $b (şimdiki parlaklık) kullanan PowerShell ifadesi."""
    try:
        run_ps(
            "$ErrorActionPreference='Stop'\n"
            "$b=(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness).CurrentBrightness\n"
            f"$n=[Math]::Max(5,[Math]::Min(100,{value}))\n"
            "$m=Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods\n"
            "$null=Invoke-CimMethod -InputObject $m -MethodName WmiSetBrightness "
            "-Arguments @{Timeout=[uint32]0;Brightness=[byte]$n}",
            timeout=15,
        )
    except RuntimeError as exc:
        raise RuntimeError(tr("Bu ekranın parlaklığı Windows'tan ayarlanamıyor.")) from exc
    return ok()


def live_stats() -> str:
    text = tr("İşlemci %{0}  ·  Bellek %{1}", f'{psutil.cpu_percent():.0f}', f'{psutil.virtual_memory().percent:.0f}')
    battery = psutil.sensors_battery()
    if battery:
        text += tr("\nPil %{0}", f'{battery.percent:.0f}') + (tr(" (şarjda)") if battery.power_plugged else "")
    return text


def installed_apps() -> list[tuple[str, str]]:
    """Başlat menüsündeki kısayollar: (ad, yol)."""
    found = {}
    for root in (os.environ.get("PROGRAMDATA"), os.environ.get("APPDATA")):
        if not root:
            continue
        for link in (Path(root) / "Microsoft/Windows/Start Menu/Programs").rglob("*.lnk"):
            if "uninstall" not in link.stem.lower() and "kaldır" not in link.stem.lower():
                found.setdefault(link.stem, str(link))
    return sorted(found.items())
