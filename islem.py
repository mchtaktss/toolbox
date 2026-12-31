"""Dosya dönüştürme ve Windows kısayolları."""

from __future__ import annotations

import csv
import ctypes
import hashlib
import io
import json
import os
import re
import socket
import subprocess
import zipfile
from datetime import datetime
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw, ImageFont, ImageOps
from docx import Document
from openpyxl import Workbook, load_workbook
from send2trash import send2trash

import dil
from dil import tr

NOWINDOW = 0x08000000
Image.MAX_IMAGE_PIXELS = 250_000_000

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".jfif", ".webp", ".bmp", ".gif", ".tif", ".tiff"}
WORD_EXT = {".doc", ".docx"}
EXCEL_EXT = {".xls", ".xlsx"}

TUM = tr("Tüm dosyalar") + " (*.*)"
FILTERS = {
    "image": f"{tr(tr(tr('Görseller')))} (*.png *.jpg *.jpeg *.jfif *.webp *.bmp *.gif *.tif *.tiff);;{TUM}",
    "pdf": f"PDF (*.pdf);;{TUM}",
    "zip": f"ZIP (*.zip);;{TUM}",
    "word": f"Word (*.docx *.doc);;{TUM}",
    "excel": f"Excel (*.xlsx *.xls);;{TUM}",
    "xlsx": f"Excel (*.xlsx);;{TUM}",
    "csv": f"CSV (*.csv *.txt);;{TUM}",
    "any": TUM,
}

WORD_PDF = r"""
$ErrorActionPreference = 'Stop'
$doc = $null
$app = $null
try {
  $app = New-Object -ComObject Word.Application
  $app.Visible = $false
  $app.DisplayAlerts = 0
  $doc = $app.Documents.Open($env:CAM_IN, $false, $true)
  $null = $doc.SaveAs2($env:CAM_OUT, 17)
} finally {
  if ($null -ne $doc) { $doc.Close($false) }
  if ($null -ne $app) { $app.Quit() }
}
"""

EXCEL_PDF = r"""
$ErrorActionPreference = 'Stop'
$wb = $null
$app = $null
try {
  $app = New-Object -ComObject Excel.Application
  $app.Visible = $false
  $app.DisplayAlerts = $false
  $wb = $app.Workbooks.Open($env:CAM_IN, 0, $true)
  $wb.ExportAsFixedFormat(0, $env:CAM_OUT)
} finally {
  if ($null -ne $wb) { $wb.Close($false) }
  if ($null -ne $app) { $app.Quit() }
}
"""


def ok(paths=None, warnings=None, text=None, title=tr("Sonuç")):
    return {
        "paths": [Path(p) for p in (paths or [])],
        "warnings": list(warnings or []),
        "text": text,
        "title": title,
    }


def matches(path, kind: str) -> bool:
    item = Path(path)
    if not item.exists():
        return False
    if kind == "any":
        return True
    suffix = item.suffix.lower()
    if kind == "image":
        return item.is_file() and suffix in IMAGE_EXT
    if kind == "pdf":
        return item.is_file() and suffix == ".pdf"
    if kind == "zip":
        return item.is_file() and suffix == ".zip"
    if kind == "word":
        return item.is_file() and suffix in WORD_EXT
    if kind == "excel":
        return item.is_file() and suffix in EXCEL_EXT
    if kind == "xlsx":
        return item.is_file() and suffix == ".xlsx"
    if kind == "csv":
        return item.is_file() and suffix in {".csv", ".txt"}
    return False


def unique(path: Path) -> Path:
    path = Path(path)
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    number = 2
    while True:
        candidate = path.with_name(f"{stem} ({number}){suffix}")
        if not candidate.exists():
            return candidate
        number += 1


def unique_dir(path: Path) -> Path:
    path = Path(path)
    if not path.exists():
        return path
    number = 2
    while True:
        candidate = path.with_name(f"{path.name} ({number})")
        if not candidate.exists():
            return candidate
        number += 1


def beside(src, suffix: str, extra: str = "") -> Path:
    src = Path(src)
    name = src.stem + (f" {extra}" if extra else "") + suffix
    return unique(src.with_name(name))


def app_data() -> Path:
    folder = Path(os.environ.get("APPDATA", str(Path.home()))) / "Toolbox"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def known_folder(guid: str) -> Path:
    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", ctypes.c_ulong),
            ("Data2", ctypes.c_ushort),
            ("Data3", ctypes.c_ushort),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    handle = GUID()
    ole32 = ctypes.WinDLL("ole32")
    shell32 = ctypes.WinDLL("shell32")
    ole32.CLSIDFromString.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p]
    ole32.CLSIDFromString.restype = ctypes.c_long
    if ole32.CLSIDFromString(guid, ctypes.byref(handle)) != 0:
        raise OSError("klasör kimliği okunamadı")
    shell32.SHGetKnownFolderPath.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    shell32.SHGetKnownFolderPath.restype = ctypes.c_long
    pointer = ctypes.c_void_p()
    if shell32.SHGetKnownFolderPath(ctypes.byref(handle), 0, None, ctypes.byref(pointer)) != 0:
        raise OSError("klasör bulunamadı")
    try:
        return Path(ctypes.wstring_at(pointer))
    finally:
        ole32.CoTaskMemFree(pointer)


def documents_dir() -> Path:
    try:
        return known_folder("{FDD39AD0-238F-46AF-ADB4-6C85480369C7}")
    except OSError:
        fallback = Path.home() / "Documents"
        return fallback if fallback.exists() else Path.home()


def pictures_dir() -> Path:
    try:
        return known_folder("{33E28130-4E1E-4676-835A-98395C3BC3BB}")
    except OSError:
        fallback = Path.home() / "Pictures"
        fallback.mkdir(exist_ok=True)
        return fallback


def desktop_dir() -> Path:
    try:
        return known_folder("{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}")
    except OSError:
        fallback = Path.home() / "Desktop"
        return fallback if fallback.exists() else Path.home()


def output_dir() -> Path:
    folder = pictures_dir() / "Toolbox"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def notes_file() -> Path:
    folder = documents_dir() / "Toolbox"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "notlar.txt"


def stamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def run_ps(script: str, extra: dict | None = None, timeout: int = 180) -> str:
    script = (
        "[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)\n"
        "try {\n" + script + "\n} catch {\n"
        "  [Console]::Error.WriteLine($_.Exception.Message)\n  exit 1\n}"
    )
    env = os.environ.copy()
    if extra:
        env.update(extra)
    try:
        completed = subprocess.run(
            ["powershell", "-NoProfile", "-STA", "-Command", script],
            env=env,
            creationflags=NOWINDOW,
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(tr("İşlem çok uzun sürdü ve durduruldu.")) from exc
    if completed.returncode != 0:
        message = (completed.stderr or completed.stdout or tr("Bilinmeyen hata")).strip()
        raise RuntimeError(" ".join(message.split())[:500])
    return completed.stdout


def friendly_office(message: str, app_name: str) -> str:
    lowered = message.lower()
    needles = (
        "80040154",
        "clsid",
        "class not registered",
        "regdb",
        "invalid class",
        "oluşturulamadı",
        "cannot create",
        "not registered",
        "com type",
    )
    if any(needle in lowered for needle in needles):
        return tr("{0} yüklü değil.", app_name)
    return message


def launch(target: str) -> None:
    try:
        os.startfile(target)
    except OSError as exc:
        raise RuntimeError(tr("Açılamadı: {0}", target)) from exc


def powershell(command: str) -> None:
    subprocess.Popen(
        ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", command],
        creationflags=NOWINDOW,
    )


def reveal(path) -> None:
    path = Path(path)
    if path.is_dir():
        os.startfile(path)
        return
    subprocess.Popen(["explorer", "/select,", str(path)])


def chord(keys) -> None:
    user = ctypes.windll.user32
    for key in keys:
        user.keybd_event(key, 0, 0, 0)
    for key in reversed(keys):
        user.keybd_event(key, 0, 2, 0)


def open_image(path):
    source = Image.open(path)
    frames = getattr(source, "n_frames", 1)
    image = ImageOps.exif_transpose(source)
    image.info["cam_frames"] = frames
    return image


def flatten(image: Image.Image) -> Image.Image:
    rgba = image.convert("RGBA")
    background = Image.new("RGB", rgba.size, (255, 255, 255))
    background.paste(rgba, mask=rgba.split()[-1])
    return background


def save_image(image: Image.Image, dest: Path, kind: str) -> None:
    if kind in {"JPEG", "BMP"}:
        flat = flatten(image)
        if kind == "JPEG":
            flat.save(dest, "JPEG", quality=92, optimize=True)
        else:
            flat.save(dest, "BMP")
        return
    if kind == "WEBP":
        image.convert("RGBA").save(dest, "WEBP", quality=90)
        return
    image.convert("RGBA").save(dest, "PNG", optimize=True)


def images_to(paths, kind: str):
    suffix = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "BMP": ".bmp"}[kind]
    outs = []
    warnings = []
    animated = False
    for raw in paths:
        src = Path(raw)
        try:
            image = open_image(src)
        except Exception as exc:
            warnings.append(tr("{0} açılamadı.", src.name))
            continue
        if image.info.get("cam_frames", 1) > 1:
            animated = True
        same = src.suffix.lower() == suffix or (
            suffix == ".jpg" and src.suffix.lower() in {".jpg", ".jpeg", ".jfif"}
        )
        dest = beside(src, suffix, "kopya" if same else "")
        save_image(image, dest, kind)
        image.close()
        outs.append(dest)
    if animated:
        warnings.append(tr("Hareketli görselin ilk karesi alındı."))
    if not outs:
        detail = " ".join(warnings)
        raise RuntimeError(detail or tr("Çevrilecek görsel yok."))
    return ok(outs, warnings)


def images_to_pdf(paths):
    frames = []
    warnings = []
    animated = False
    for raw in paths:
        image = open_image(raw)
        if image.info.get("cam_frames", 1) > 1:
            animated = True
        frames.append(flatten(image))
        image.close()
    if not frames:
        raise RuntimeError(tr("PDF için görsel yok."))
    dest = beside(paths[0], ".pdf")
    frames[0].save(dest, "PDF", save_all=True, append_images=frames[1:], resolution=144)
    if animated:
        warnings.append(tr("Hareketli görselin ilk karesi alındı."))
    return ok([dest], warnings)


def pdf_to_images(paths, kind: str):
    suffix = ".jpg" if kind == "JPEG" else ".png"
    outs = []
    for raw in paths:
        src = Path(raw)
        document = pymupdf.open(src)
        try:
            if document.page_count == 0:
                continue
            folder = unique_dir(src.with_name(tr("{0} sayfalar", src.stem)))
            folder.mkdir(parents=True)
            for index, page in enumerate(document, start=1):
                pixmap = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
                dest = folder / tr("sayfa-{0}{1}", f'{index:03d}', suffix)
                pixmap.save(str(dest))
                outs.append(dest)
        finally:
            document.close()
    if not outs:
        raise RuntimeError(tr("PDF sayfası çıkmadı."))
    return ok(outs)


def pdf_to_docx(paths):
    outs = []
    warnings = []
    for raw in paths:
        src = Path(raw)
        document = pymupdf.open(src)
        word = Document()
        found = False
        try:
            for index, page in enumerate(document):
                if index:
                    word.add_page_break()
                text = page.get_text("text").strip()
                if text:
                    found = True
                    for line in text.splitlines():
                        word.add_paragraph(line)
                else:
                    word.add_paragraph(tr("[Bu sayfada metin yok]"))
        finally:
            document.close()
        dest = beside(src, ".docx")
        word.save(str(dest))
        outs.append(dest)
        if not found:
            warnings.append(tr("{0} içinde metin yok. Taranmış olabilir; sayfaları PNG al.", src.name))
    return ok(outs, warnings)


def pdf_to_txt(paths):
    outs = []
    warnings = []
    for raw in paths:
        src = Path(raw)
        document = pymupdf.open(src)
        try:
            parts = [page.get_text("text").strip() for page in document]
        finally:
            document.close()
        dest = beside(src, ".txt")
        dest.write_text("\n\n".join(parts), encoding="utf-8")
        outs.append(dest)
        if not any(parts):
            warnings.append(tr("{0} içinde metin yok.", src.name))
    return ok(outs, warnings)


def fit_columns(sheet) -> None:
    for column in sheet.columns:
        letter = column[0].column_letter
        width = 10
        for cell in column[:80]:
            width = max(width, min(48, len(str(cell.value or "")) + 2))
        sheet.column_dimensions[letter].width = width


def clean_sheet_name(base: str, used: set[str]) -> str:
    forbidden = set("\\/*?:[]")
    cleaned = "".join(ch for ch in base if ch not in forbidden).strip() or tr("Sayfa")
    cleaned = cleaned[:31]
    name = cleaned
    number = 2
    while name in used:
        suffix = f" {number}"
        name = cleaned[: 31 - len(suffix)] + suffix
        number += 1
    used.add(name)
    return name


def write_rows(sheet, rows) -> None:
    for row_index, row in enumerate(rows, start=1):
        for col_index, value in enumerate(row, start=1):
            sheet.cell(row_index, col_index, "" if value is None else value)
    fit_columns(sheet)


def drop_empty_columns(rows):
    rows = rows or []
    width = max((len(row) for row in rows), default=0)
    keep = [i for i in range(width) if any(i < len(row) and row[i] for row in rows)]
    return [[row[i] if i < len(row) else None for i in keep] for row in rows]


def pdf_to_xlsx(paths):
    outs = []
    warnings = []
    for raw in paths:
        src = Path(raw)
        document = pymupdf.open(src)
        book = Workbook()
        default = book.active
        used = set()
        table_count = 0
        try:
            for page_number, page in enumerate(document, start=1):
                tables = []
                try:
                    tables = list(page.find_tables())
                except Exception:
                    tables = []
                if tables:
                    for table in tables:
                        table_count += 1
                        sheet = book.create_sheet(clean_sheet_name(f"S{page_number} T{table_count}", used))
                        write_rows(sheet, drop_empty_columns(table.extract()) or [[]])
                    continue
                lines = [line for line in page.get_text("text").splitlines() if line.strip()]
                if lines:
                    sheet = book.create_sheet(clean_sheet_name(tr("Sayfa {0}", page_number), used))
                    write_rows(sheet, [[line] for line in lines])
        finally:
            document.close()
        if default.title not in used and len(book.sheetnames) > 1:
            book.remove(default)
        elif default.title == "Sheet" and book.sheetnames == ["Sheet"]:
            default["A1"] = tr("Bu PDF içinde aktarılacak içerik bulunamadı.")
        dest = beside(src, ".xlsx")
        book.save(str(dest))
        outs.append(dest)
        if table_count == 0:
            warnings.append(tr("Tablo seçilemedi; satırlar A sütununa yazıldı."))
    return ok(outs, warnings)


def pdf_merge(paths):
    if len(list(paths)) < 2:
        raise RuntimeError(tr("Birleştirmek için en az iki PDF gerekir."))
    output = pymupdf.open()
    try:
        for raw in paths:
            source = pymupdf.open(raw)
            try:
                output.insert_pdf(source)
            finally:
                source.close()
        dest = beside(paths[0], ".pdf", tr("birlesik"))
        output.save(str(dest))
    finally:
        output.close()
    return ok([dest])


def parse_pages(spec: str, count: int) -> list[int]:
    compact = spec.replace(" ", "")
    if not compact:
        raise RuntimeError(tr("Sayfa aralığı boş. Örnek: 1-3,5"))
    found = []
    seen = set()
    try:
        for part in compact.split(","):
            if not part:
                continue
            if "-" in part:
                start_text, end_text = part.split("-", 1)
                start, end = int(start_text), int(end_text)
                if start > end:
                    start, end = end, start
                numbers = range(start, end + 1)
            else:
                numbers = [int(part)]
            for number in numbers:
                if number < 1 or number > count:
                    raise RuntimeError(tr("Sayfa {0} yok. Bu dosyada {1} sayfa var.", number, count))
                if number not in seen:
                    seen.add(number)
                    found.append(number)
    except ValueError as exc:
        raise RuntimeError(tr("Aralık anlaşılmadı. Örnek: 1-3,5")) from exc
    return found


def pdf_split_all(paths):
    outs = []
    for raw in paths:
        src = Path(raw)
        document = pymupdf.open(src)
        try:
            folder = unique_dir(src.with_name(tr("{0} bolundu", src.stem)))
            folder.mkdir(parents=True)
            for index in range(document.page_count):
                single = pymupdf.open()
                try:
                    single.insert_pdf(document, from_page=index, to_page=index)
                    dest = folder / tr("sayfa-{0}.pdf", f'{index + 1:03d}')
                    single.save(str(dest))
                    outs.append(dest)
                finally:
                    single.close()
        finally:
            document.close()
    if not outs:
        raise RuntimeError(tr("Bölünecek sayfa yok."))
    return ok(outs)


def pdf_extract(paths, spec: str):
    outs = []
    for raw in paths:
        src = Path(raw)
        document = pymupdf.open(src)
        try:
            pages = parse_pages(spec, document.page_count)
            single = pymupdf.open()
            try:
                for page in pages:
                    single.insert_pdf(document, from_page=page - 1, to_page=page - 1)
                dest = beside(src, ".pdf", tr("secilen"))
                single.save(str(dest))
                outs.append(dest)
            finally:
                single.close()
        finally:
            document.close()
    if not outs:
        raise RuntimeError(tr("Seçilen sayfa bulunamadı."))
    return ok(outs)


def compress_images(paths, quality: int):
    outs = []
    for raw in paths:
        image = open_image(raw)
        dest = beside(raw, ".jpg", "sikistirilmis")
        flatten(image).save(dest, "JPEG", quality=int(quality), optimize=True)
        image.close()
        outs.append(dest)
    return ok(outs, [tr("JPEG kalitesi {0}.", quality)])


def resize_images(paths, width: int):
    outs = []
    width = int(width)
    for raw in paths:
        image = open_image(raw)
        height = max(1, round(image.height * (width / image.width)))
        resized = image.convert("RGBA").resize((width, height), Image.Resampling.LANCZOS)
        dest = beside(raw, ".png", f"{width}px")
        resized.save(dest, "PNG", optimize=True)
        image.close()
        outs.append(dest)
    return ok(outs)


def rotate_images(paths, degrees: int):
    outs = []
    for raw in paths:
        image = open_image(raw)
        turned = image.convert("RGBA").rotate(int(degrees), expand=True)
        dest = beside(raw, ".png", "cevir")
        turned.save(dest, "PNG", optimize=True)
        image.close()
        outs.append(dest)
    return ok(outs)


def make_zip(paths):
    items = [Path(raw) for raw in paths]
    if not items:
        raise RuntimeError(tr("Ziplemek için dosya yok."))
    if len(items) == 1 and items[0].is_dir():
        base = items[0]
        dest = unique(base.with_name(base.name + ".zip"))
        with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for file in base.rglob("*"):
                if file.is_file():
                    archive.write(file, file.relative_to(base.parent).as_posix())
        return ok([dest])
    dest = unique(items[0].with_name(f"{items[0].stem}.zip"))
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for item in items:
            if item.is_dir():
                for file in item.rglob("*"):
                    if file.is_file():
                        archive.write(file, Path(item.name, file.relative_to(item)).as_posix())
            elif item.is_file():
                archive.write(item, item.name)
    return ok([dest])


def safe_extract(archive: zipfile.ZipFile, dest: Path) -> None:
    root = dest.resolve()
    for info in archive.infolist():
        target = (root / info.filename).resolve()
        if target != root and root not in target.parents:
            raise RuntimeError(tr("ZIP içinde güvenli olmayan bir yol var, açılmadı."))
    archive.extractall(root)


def unzip(paths):
    outs = []
    for raw in paths:
        src = Path(raw)
        dest = unique_dir(src.with_suffix(""))
        dest.mkdir(parents=True)
        try:
            with zipfile.ZipFile(src) as archive:
                safe_extract(archive, dest)
        except zipfile.BadZipFile as exc:
            raise RuntimeError(tr("{0} geçerli bir ZIP değil.", src.name)) from exc
        outs.append(dest)
    return ok(outs)


def fmt_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            if unit == "B":
                return f"{int(value)} {unit}"
            return dil.sayi(f"{value:.1f}") + f" {unit}"
        value /= 1024
    return f"{size} B"


def summary_text(paths) -> str:
    lines = []
    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            lines.append(tr("{0}/\nklasör", path.name))
            continue
        kind = path.suffix.lower() or tr("uzantısız")
        lines.append(f"{path.name}\n{fmt_size(path.stat().st_size)}  ·  {kind}")
    return "\n\n".join(lines) or tr("Dosya yok.")


def file_summary(paths):
    return ok(text=summary_text(paths), title=tr("Dosya özeti"))


def hash_text(paths) -> str:
    blocks = []
    for raw in paths:
        path = Path(raw)
        if not path.is_file():
            blocks.append(tr("{0}\nDosya değil, atlandı.", path.name))
            continue
        md5 = hashlib.md5()
        sha = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                md5.update(chunk)
                sha.update(chunk)
        blocks.append(f"{path.name}\nMD5    {md5.hexdigest()}\nSHA256 {sha.hexdigest()}")
    return "\n\n".join(blocks) or tr("Dosya yok.")


def file_hashes(paths):
    return ok(text=hash_text(paths), title=tr("Sağlama"))


def rename_path(path, new_name: str) -> Path:
    path = Path(path)
    new_name = new_name.strip()
    if not new_name or new_name in {".", ".."}:
        raise RuntimeError(tr("Ad boş olamaz."))
    if any(char in new_name for char in '<>:"/\\|?*'):
        raise RuntimeError(tr("Adında kullanılamayan karakter var."))
    if Path(new_name).suffix == "":
        new_name += path.suffix
    dest = path.with_name(new_name)
    if dest.exists() and dest != path:
        dest = unique(dest)
    path.rename(dest)
    return dest


def trash(paths) -> None:
    for raw in paths:
        send2trash(str(raw))


def read_text_file(path) -> str:
    raw = Path(path).read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "cp1254"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace")


def detect_delimiter(sample: str) -> str:
    first = "\n".join(sample.splitlines()[:5])
    return ";" if first.count(";") > first.count(",") else ","


def csv_to_xlsx(paths):
    outs = []
    for raw in paths:
        src = Path(raw)
        text = read_text_file(src).replace("\r\n", "\n")
        delimiter = detect_delimiter(text)
        rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
        book = Workbook()
        write_rows(book.active, rows or [[]])
        dest = beside(src, ".xlsx")
        book.save(str(dest))
        outs.append(dest)
    return ok(outs)


def xlsx_to_csv(paths):
    outs = []
    for raw in paths:
        src = Path(raw)
        book = load_workbook(src, data_only=True, read_only=True)
        try:
            sheet = book.active
            dest = beside(src, ".csv")
            with dest.open("w", newline="", encoding="utf-8-sig") as handle:
                writer = csv.writer(handle, delimiter=";")
                for row in sheet.iter_rows(values_only=True):
                    writer.writerow(["" if value is None else value for value in row])
            outs.append(dest)
        finally:
            book.close()
    return ok(outs, [tr("Ayraç olarak noktalı virgül kullanıldı.")])


def word_to_pdf(paths):
    outs = []
    for raw in paths:
        src = Path(raw)
        dest = beside(src, ".pdf")
        try:
            run_ps(WORD_PDF, {"CAM_IN": str(src.resolve()), "CAM_OUT": str(dest.resolve())})
        except RuntimeError as exc:
            raise RuntimeError(friendly_office(str(exc), "Microsoft Word")) from exc
        outs.append(dest)
    return ok(outs)


def excel_to_pdf(paths):
    outs = []
    for raw in paths:
        src = Path(raw)
        dest = beside(src, ".pdf")
        try:
            run_ps(EXCEL_PDF, {"CAM_IN": str(src.resolve()), "CAM_OUT": str(dest.resolve())})
        except RuntimeError as exc:
            raise RuntimeError(friendly_office(str(exc), "Microsoft Excel")) from exc
        outs.append(dest)
    return ok(outs)


def text_to_docx(text: str, dest: Path):
    document = Document()
    for line in text.splitlines() or [""]:
        document.add_paragraph(line)
    dest = unique(dest)
    document.save(str(dest))
    return ok([dest])


def save_text(text: str, dest: Path):
    dest = unique(dest)
    dest.write_text(text, encoding="utf-8")
    return ok([dest])


def append_note(text: str) -> Path:
    path = notes_file()
    block = f"\n--- {datetime.now().strftime('%d.%m.%Y %H:%M')} ---\n{text.strip()}\n"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(block)
    return path


def transform(text: str, mode: str) -> str:
    if dil.KOD != "tr" and mode in ("upper", "lower"):
        return text.upper() if mode == "upper" else text.lower()
    if mode == "upper":
        return text.replace("i", "İ").replace("ı", "I").upper()
    if mode == "lower":
        return text.replace("İ", "i").replace("I", "ı").lower()
    if mode == "title":
        return "".join(
            transform(part[:1], "upper") + transform(part[1:], "lower")
            for part in re.split(r"(\s+)", text)
        )
    if mode == "space":
        return "\n".join(" ".join(line.split()) for line in text.splitlines()).strip()
    raise RuntimeError("Bilinmeyen metin işlemi.")


def count_text(text: str) -> str:
    words = text.split()
    gapless = text.replace(" ", "").replace("\n", "").replace("\t", "")
    lines = text.splitlines()
    return (
        tr("Karakter: {0}\nBoşluksuz: {1}\nKelime: {2}\nSatır: {3}", len(text), len(gapless), len(words), len(lines))
    )


def qr_png(text: str, dest: Path):
    import qrcode

    try:
        image = qrcode.make(text)
    except Exception as exc:
        raise RuntimeError(tr("Bu metin QR koduna sığmadı.")) from exc
    dest = unique(dest)
    image.save(dest)
    return ok([dest])


NETWORK = r"""
$ErrorActionPreference = 'Stop'
$ayar = @{}
Get-CimInstance Win32_NetworkAdapterConfiguration | ForEach-Object { $ayar[[int]$_.Index] = $_ }
$liste = Get-CimInstance Win32_NetworkAdapter | Where-Object { $_.NetConnectionID -or $ayar[[int]$_.Index].IPEnabled } | ForEach-Object {
  $c = $ayar[[int]$_.Index]
  $kira = if ($c.DHCPLeaseExpires) { $c.DHCPLeaseExpires.ToString('dd.MM.yyyy HH:mm') } else { '' }
  [pscustomobject]@{
    ad = "$($_.NetConnectionID)"; aygit = "$($_.Name)"; mac = "$($_.MACAddress)"; hiz = "$($_.Speed)"
    acik = [bool]$c.IPEnabled; dhcp = [bool]$c.DHCPEnabled; sunucu = "$($c.DHCPServer)"; kira = $kira
    ip = @($c.IPAddress | Where-Object { $_ }); maske = @($c.IPSubnet | Where-Object { $_ })
    gecit = @($c.DefaultIPGateway | Where-Object { $_ }); dns = @($c.DNSServerSearchOrder | Where-Object { $_ })
    metrik = [int]$c.IPConnectionMetric
  }
}
$pc = Get-CimInstance Win32_ComputerSystem
$grup = if ($pc.PartOfDomain) { "$($pc.Domain)" } else { "$($pc.Workgroup)" }
ConvertTo-Json -Depth 4 -Compress @{ etki = [bool]$pc.PartOfDomain; grup = $grup; kartlar = @($liste) }
"""


def network_lines(data: dict, host: str) -> str:
    grup = tr("Etki alanı: {0}", data['grup']) if data["etki"] else tr("Çalışma grubu: {0}", data['grup'])
    lines = [tr("Bilgisayar: {0}", host), grup]
    cards = data["kartlar"]
    # İnternete çıkan kart (ağ geçidi olan) önce gelir.
    for card in sorted((c for c in cards if c["acik"]), key=lambda c: (not c["gecit"], c["metrik"])):
        lines += ["", tr("— {0} (bağlı) —", card['ad'] or card['aygit'])]
        for address, mask in zip(card["ip"], card["maske"]):
            if ":" in address:
                lines.append(f"IPv6: {address} /{mask}")
            else:
                lines += [tr("IP adresi: {0}", address), tr("Alt ağ maskesi: {0}", mask)]
        lines.append(tr("IP türü: ") + (tr("Dinamik (DHCP, otomatik)") if card["dhcp"] else tr("Statik (elle girilmiş)")))
        speed = int(card["hiz"] or 0)
        rows = [
            (tr("Ağ geçidi"), ", ".join(card["gecit"])),
            ("DNS", ", ".join(dict.fromkeys(card["dns"]))),
            (tr("MAC adresi"), card["mac"]),
            (tr("DHCP sunucusu"), card["sunucu"] if card["dhcp"] else ""),
            (tr("IP yenilenme"), card["kira"] if card["dhcp"] else ""),
            (tr("Hız"), tr("{0} Mbit/sn", f'{speed / 1000000.0:.0f}') if 0 < speed < 1e12 else ""),
            (tr("Kart"), card["aygit"]),
        ]
        lines += [f"{name}: {value}" for name, value in rows if value]
    if not any(c["acik"] for c in cards):
        lines += ["", tr("Şu an bağlı ağ yok.")]
    idle = [c for c in cards if not c["acik"] and c["mac"]]
    if idle:
        lines += ["", tr("— Bağlı olmayan kartlar —")]
        lines += [f"{c['ad']}: {c['mac']}  ({c['aygit']})" for c in idle]
    return "\n".join(lines)


def network_info():
    data = json.loads(run_ps(NETWORK, timeout=30))
    return ok(text=network_lines(data, socket.gethostname()), title=tr("Ağ bilgileri"))


def lock_workstation() -> None:
    ctypes.windll.user32.LockWorkStation()


def sleep_pc() -> None:
    powrprof = ctypes.WinDLL("powrprof")
    powrprof.SetSuspendState.restype = ctypes.c_int
    if not powrprof.SetSuspendState(0, 1, 0):
        raise RuntimeError(tr("Uyku moduna geçilemedi."))


def monitor_off() -> None:
    ctypes.windll.user32.PostMessageW(0xFFFF, 0x0112, 0xF170, 2)


def show_desktop() -> None:
    powershell("(New-Object -ComObject Shell.Application).ToggleDesktop()")


def file_run() -> None:
    powershell("(New-Object -ComObject Shell.Application).FileRun()")


def volume(action: str) -> None:
    keys = {"mute": 0xAD, "down": 0xAE, "up": 0xAF}
    chord([keys[action]])


def empty_recycle() -> None:
    flags = 0x00000001 | 0x00000002 | 0x00000004
    ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, flags)


def shutdown(kind: str) -> None:
    # /l, /t ile birlikte kabul edilmez.
    args = {"poweroff": ["/s", "/t", "0"], "restart": ["/r", "/t", "0"], "logoff": ["/l"]}[kind]
    subprocess.Popen(["shutdown", *args], creationflags=NOWINDOW)


def startup_link() -> Path:
    return (
        Path(os.environ["APPDATA"])
        / "Microsoft"
        / "Windows"
        / "Start Menu"
        / "Programs"
        / "Startup"
        / "Toolbox.lnk"
    )


def startup_enabled() -> bool:
    return startup_link().exists()


def write_shortcut(link: Path, pythonw: str, script: str, icon: str) -> None:
    link.parent.mkdir(parents=True, exist_ok=True)
    # Kurulu sürümde script boştur, kısayol doğrudan Toolbox.exe'yi açar.
    argument = '"' + script + '"' if script else ""
    folder = Path(script or pythonw).parent
    script_text = f"""
$s = (New-Object -ComObject WScript.Shell).CreateShortcut({ps_quote(str(link))})
$s.TargetPath = {ps_quote(pythonw)}
$s.Arguments = {ps_quote(argument)}
$s.WorkingDirectory = {ps_quote(str(folder))}
$s.WindowStyle = 7
$s.IconLocation = {ps_quote(icon)}
$s.Description = 'Toolbox'
$s.Save()
"""
    run_ps(script_text)


def set_startup(enabled: bool, pythonw: str, script: str, icon: str) -> None:
    link = startup_link()
    if not enabled:
        if link.exists():
            link.unlink()
        return
    write_shortcut(link, pythonw, script, icon)


def ensure_icon(path: Path) -> None:
    if path.exists():
        return
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((2, 2, 61, 61), radius=16, fill=(159, 208, 255, 255))
    font = None
    try:
        font = ImageFont.truetype(r"C:\Windows\Fonts\segoeuib.ttf", 34)
    except OSError:
        font = ImageFont.load_default()
    draw.text((20, 12), "T", font=font, fill=(16, 32, 51, 255))
    image.save(path, format="ICO", sizes=[(64, 64), (32, 32), (16, 16)])


def ensure_desktop_shortcut(pythonw: str, script: str, icon: str) -> None:
    ensure_icon(Path(icon))
    link = desktop_dir() / "Toolbox.lnk"
    if link.exists():
        return
    write_shortcut(link, pythonw, script, icon)
