"""Telefona aktarım: aynı Wi-Fi'da QR ile açılan geçici sayfa. İnternete hiçbir şey gitmez.

Adresin içinde her açılışta değişen gizli bir anahtar vardır; onu bilmeyen hiçbir şey göremez.
"""

from __future__ import annotations

import html
import ipaddress
import json
import mimetypes
import os
import re
import secrets
import shutil
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote

import psutil
from PySide6.QtCore import QObject, Signal

import islem
from dil import KOD, tr

EN_BUYUK = 4 * 1024**3
BOS_SURE = 15 * 60  # Kullanılmazsa kendiliğinden kapanır.
SANAL = re.compile(r"vpn|tap|tun|virtual|vethernet|vmware|vbox|hyper|loopback|bluetooth|wsl|zerotier|tailscale|fort|sophos", re.I)


def adresler() -> list[str]:
    """Telefonun ulaşabileceği yerel adresler; önce gerçek ağ kartları, VPN'ler sonda."""
    stats, out = psutil.net_if_stats(), []
    for name, items in psutil.net_if_addrs().items():
        if name not in stats or not stats[name].isup:
            continue
        for item in items:
            if item.family == socket.AF_INET:
                ip = ipaddress.ip_address(item.address)
                if ip.is_private and not ip.is_loopback and not ip.is_link_local:
                    wifi = bool(re.search(r"wi-?fi|wlan|kablosuz|wireless", name, re.I))
                    out.append((bool(SANAL.search(name)), not wifi, item.address))
    return [ip for *_order, ip in sorted(out)]


def temiz_ad(name: str) -> str:
    """Telefondan gelen ad yalnız dosya adı olabilir; klasör ya da aygıt adı olamaz."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name.replace("\\", "/").split("/")[-1]).strip(". ")[:120]
    if not name or re.fullmatch(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", name, re.I):
        name = "dosya-" + name.replace(".", "_", 1) if name else "dosya"
    return name


SAYFA = """<!doctype html><html lang="{dil}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer"><title>Toolbox</title><style>
*{{box-sizing:border-box}}body{{margin:0;background:#0b0d14;color:#fff;font:16px system-ui;padding:20px;max-width:560px;margin:auto}}
h1{{font-size:20px;margin:6px 0 18px}}h2{{font-size:14px;color:#9aa3b5;margin:26px 0 8px;font-weight:600}}
.b{{display:block;width:100%;padding:16px;border:0;border-radius:14px;background:#3d8bff;color:#fff;font:600 16px system-ui;text-align:center;margin:8px 0}}
.i{{background:#1b1f2c}}a.f{{display:flex;justify-content:space-between;gap:12px;padding:14px;border-radius:12px;background:#151926;color:#fff;text-decoration:none;margin:6px 0}}
a.f span:first-child{{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}}small{{color:#9aa3b5;white-space:nowrap}}
textarea{{width:100%;height:90px;border-radius:12px;border:1px solid #2a3042;background:#151926;color:#fff;font:16px system-ui;padding:12px}}
progress{{width:100%;height:8px;accent-color:#3d8bff}}pre{{white-space:pre-wrap;word-break:break-word;background:#151926;border-radius:12px;padding:12px;margin:0}}</style>
<h1>Toolbox</h1><input type="file" id="d" multiple hidden><button class="b" onclick="d.click()">{gonder}</button>
<progress id="p" max="1" value="0" hidden></progress><div id="s"></div>
<h2>{metin}</h2><textarea id="t"></textarea><button class="b i" onclick="yolla()">{metin_gonder}</button>
<h2>{pc}</h2><div id="l"></div><script>
const S={yazilar};const el=(t,c,x)=>{{const e=document.createElement(t);if(c)e.className=c;if(x!==undefined)e.textContent=x;return e}};
d.onchange=async()=>{{p.hidden=false;let ok=0;for(const f of d.files){{s.textContent=f.name;try{{await new Promise((r,j)=>{{const x=new XMLHttpRequest();
x.open('PUT','yukle/'+encodeURIComponent(f.name));x.upload.onprogress=e=>p.value=e.loaded/e.total;x.onload=()=>x.status==200?r():j();x.onerror=j;x.send(f)}});ok++}}
catch(e){{s.textContent=S.hata;p.hidden=true;return}}}}s.textContent=S.tamam;p.hidden=true;d.value=''}};
async function yolla(){{if(!t.value.trim())return;const r=await fetch('metin',{{method:'PUT',body:t.value}});s.textContent=r.ok?S.tamam:S.hata;if(r.ok)t.value=''}}
let eski='';async function liste(){{try{{const r=await fetch('liste');const y=await r.text();if(y!==eski){{eski=y;const v=JSON.parse(y);l.replaceChildren();
if(v.metin){{l.append(el('pre','',v.metin))}}for(const f of v.dosya){{const a=el('a','f');a.href='indir/'+f.no;a.append(el('span','',f.ad),el('small','',f.boy));l.append(a)}}
if(!v.metin&&!v.dosya.length)l.append(el('small','',S.bos))}}}}catch(e){{l.textContent=S.kapandi}}}}liste();setInterval(liste,2500)</script></html>"""


class Telefon(QObject):
    geldi = Signal(str)   # Kaydedilen dosyanın yolu.
    metin = Signal(str)
    kapandi = Signal()

    def __init__(self):
        super().__init__()
        self.sunucu = None
        self.anahtar = ""
        self.adres = ""
        self.dosyalar: list[str] = []
        self.pano = ""
        self.gelen: list[str] = []
        self.son = 0.0
        self.bagli = False

    @property
    def url(self) -> str:
        return f"http://{self.adres}:{self.sunucu.server_port}/{self.anahtar}/" if self.sunucu else ""

    def ac(self, adres=""):
        self.kapat()
        found = adresler()
        if not found:
            raise RuntimeError(tr("Bağlı yerel ağ yok. Bilgisayarı Wi-Fi'ya bağla."))
        self.adres = adres if adres in found else found[0]
        self.anahtar, self.bagli, self.son = secrets.token_urlsafe(16), False, time.monotonic()
        host = self

        class Istek(_Istek):
            telefon = host

        # Yalnız seçilen ağ kartını dinler.
        self.sunucu = ThreadingHTTPServer((self.adres, 0), Istek)
        self.sunucu.daemon_threads = True
        threading.Thread(target=self.sunucu.serve_forever, kwargs={"poll_interval": 0.3}, daemon=True).start()

    def kapat(self):
        server, self.sunucu = self.sunucu, None
        if server:
            server.shutdown()
            server.server_close()
            self.pano = ""
            self.kapandi.emit()

    def yokla(self):
        """Saniyede bir çağrılır."""
        if self.sunucu and time.monotonic() - self.son > BOS_SURE:
            self.kapat()

    def siradaki_adres(self):
        found = adresler()
        if len(found) > 1:
            self.ac(found[(found.index(self.adres) + 1) % len(found)] if self.adres in found else found[0])


def gelen_klasor() -> Path:
    try:
        folder = islem.known_folder("{374DE290-123F-4565-9164-39C4925E467B}") / "Toolbox"
    except OSError:
        folder = Path.home() / "Downloads" / "Toolbox"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


class _Istek(BaseHTTPRequestHandler):
    telefon: Telefon
    server_version, sys_version = "Toolbox", ""
    timeout = 60
    protocol_version = "HTTP/1.1"

    def log_message(self, *_args):
        pass

    def _cevap(self, code, body=b"", kind="text/plain; charset=utf-8", **headers):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if code != 200:
            self.send_header("Connection", "close")
            self.close_connection = True
        for key, value in headers.items():
            self.send_header(key.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(body)

    def _yol(self):
        """Anahtar doğruysa kalan yolu, değilse None döndürür."""
        parts = self.path.split("?")[0].split("/", 2)
        if len(parts) < 3 or not secrets.compare_digest(parts[1].encode(), self.telefon.anahtar.encode()):
            self._cevap(404)
            return None
        self.telefon.son, self.telefon.bagli = time.monotonic(), True
        return parts[2]

    def do_GET(self):
        path = self._yol()
        if path is None:
            return
        if path == "":
            words = {"hata": tr("Olmadı, tekrar dene."), "tamam": tr("Gönderildi."), "bos": tr("Bilgisayardan eklenen bir şey yok."), "kapandi": tr("Bağlantı kapandı.")}
            page = SAYFA.format(
                dil=KOD, gonder=html.escape(tr("Bilgisayara dosya gönder")), metin=html.escape(tr("Metin")),
                metin_gonder=html.escape(tr("Metni bilgisayara gönder")), pc=html.escape(tr("Bilgisayardan gelenler")),
                yazilar=json.dumps(words, ensure_ascii=False).replace("<", "\\u003c"),
            )
            self._cevap(200, page.encode(), "text/html; charset=utf-8")
        elif path == "liste":
            files = [
                {"no": i, "ad": Path(f).name, "boy": islem.fmt_size(os.path.getsize(f))}
                for i, f in enumerate(self.telefon.dosyalar) if os.path.isfile(f)
            ]
            self._cevap(200, json.dumps({"dosya": files, "metin": self.telefon.pano}).encode(), "application/json")
        elif path.startswith("indir/") and path[6:].isdigit() and int(path[6:]) < len(self.telefon.dosyalar):
            self._indir(self.telefon.dosyalar[int(path[6:])])
        else:
            self._cevap(404)

    def _indir(self, name):
        try:
            handle = open(name, "rb")
        except OSError:
            self._cevap(404)
            return
        with handle:
            self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(name)[0] or "application/octet-stream")
            self.send_header("Content-Length", str(os.fstat(handle.fileno()).st_size))
            self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(Path(name).name)}")
            self.end_headers()
            shutil.copyfileobj(handle, self.wfile, 1 << 20)

    def do_PUT(self):
        path = self._yol()
        if path is None:
            return
        try:
            size = int(self.headers.get("Content-Length", ""))
        except ValueError:
            self._cevap(411)
            return
        if path == "metin":
            if not 0 < size <= 200_000:
                self._cevap(413)
                return
            self.telefon.metin.emit(self.rfile.read(size).decode("utf-8", "replace"))
            self._cevap(200)
        elif path.startswith("yukle/"):
            folder = gelen_klasor()
            if not 0 <= size <= EN_BUYUK or size > shutil.disk_usage(folder).free - 500_000_000:
                self._cevap(413)
                return
            self._kaydet(folder, temiz_ad(unquote(path[6:])), size)
        else:
            self._cevap(404)

    def _kaydet(self, folder, name, size):
        part = folder / f".{secrets.token_hex(6)}.yarim"
        try:
            with part.open("wb") as out:
                left = size
                while left:
                    data = self.rfile.read(min(left, 1 << 20))
                    if not data:
                        raise OSError("yarim")
                    out.write(data)
                    left -= len(data)
                    self.telefon.son = time.monotonic()
            dest = islem.unique(folder / name)
            part.rename(dest)
        except OSError:
            part.unlink(missing_ok=True)
            self.close_connection = True
            return
        self.telefon.gelen.append(str(dest))
        self.telefon.geldi.emit(str(dest))
        self._cevap(200)
